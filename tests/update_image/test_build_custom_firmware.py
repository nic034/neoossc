#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the build CLI and real image packer with synthetic tool outputs."""

from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
DEVICE = "EP4CE15E22C8"

FAKE_TOOL = r'''#!/usr/bin/env python3
import os
from pathlib import Path
import struct
import sys

name = Path(sys.argv[0]).name
args = sys.argv[1:]
scenario = os.environ["NEOOSSC_BUILD_FIXTURE"]
if name.startswith("riscv64-"):
    assert args == ["--version"]
    print("riscv64-unknown-elf-gcc test fixture")
elif name == "qsys-generate":
    assert args == ["sys.qsys", "--synthesis=VERILOG"]
    assert not Path("sys").exists()
    directory = Path("sys/synthesis/submodules")
    directory.mkdir(parents=True)
    (directory.parent / "sys.qip").write_text("# generated\n")
    (directory / "sys_master_0.v").write_text("start\n.FIFO_DEPTH (64)\nend\n")
elif name == "make":
    assert args[0] == "-j2" and args[1].endswith("riscv64-unknown-elf-gcc-ar")
    assert args[2:] == ["mem_init_generate_new"]
    assert Path("../sys_controller_bsp/bsp_timestamp").is_file()
    assert not Path("mem_init/flash.bin").exists()
    makefile = Path("Makefile").read_text()
    assert "--specs=picolibc.specs" not in makefile
    assert "picolibc.specs" in makefile
    cpu = bytearray(0x90)
    if scenario != "invalid-reset":
        struct.pack_into("<I", cpu, 0x80, 0x0080006f)
    if scenario == "fit-info":
        cpu.extend(b"NEOFIT1\0" + bytes(4))
    Path("mem_init/flash.bin").write_bytes(cpu)
    elf = bytearray(52)
    elf[:6] = b"\x7fELF\x01\x01"
    struct.pack_into("<HHII", elf, 16, 2, 243, 1, 0x02050088)
    Path("sys_controller.elf").write_bytes(elf)
elif args == ["--version"]:
    print("Quartus Prime Shell\nVersion 24.1std.0 Build 1077 SC Lite Edition")
else:
    assert name == "quartus_sh"
    assert args == ["--flow", "compile", "ossc", "-c", "ossc"]
    assert ".FIFO_DEPTH (1024)" in Path("sys/synthesis/submodules/sys_master_0.v").read_text()
    if scenario == "patch":
        assert Path("rtl/private_extension.v").is_file()
    output = Path("output_files")
    output.mkdir()
    rbf = bytearray(range(96))
    if scenario != "invalid-rbf":
        rbf[0x20:0x24] = b"\x6a\xf7\xf7\xf7"
    (output / "ossc.rbf").write_bytes(rbf)
    if scenario == "fitter-error":
        print("Error (170040): Can't place all RAM cells in design")
        sys.exit(3)
    (output / "ossc.fit.summary").write_text(
        "Fitter Status : Successful\nDevice : EP4CE15E22C8\n"
    )
    if scenario == "conflicting-labs":
        with (output / "ossc.fit.summary").open("a") as summary:
            summary.write("Total LABs : 963 / 963\n")
    if scenario == "fit-info":
        with (output / "ossc.fit.summary").open("a") as summary:
            summary.write("Total logic elements : 14,900 / 15,408 (97%)\n")
    (output / "ossc.fit.rpt").write_text(
        "; Fitter Resource Usage Summary ;\n"
        "; Total LABs: partially or completely used ; 962 / 963 (100%) ;\n"
    )
    print("Info: Running Quartus Prime Timing Analyzer")
    print("Info (332146): Worst-case setup slack is 1.750")
    print("Info (332146): Worst-case hold slack is 0.104")
    print("Info (332146): Worst-case setup slack is",
          "-0.200" if scenario == "negative-timing" else "0.900")
'''


class FirmwareBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sources = self.root / "ossc-sources"
        self.output = self.root / "builds"
        self.quartus_root = self.root / "24.1std"
        self.picolibc = self.root / "picolibc"
        (self.picolibc / "include").mkdir(parents=True)
        (self.picolibc / "picolibc.specs").write_text("# fixture\n")
        self.files = {
            "ossc.qpf": "PROJECT_REVISION = ossc\n",
            "ossc.qsf": f"set_global_assignment -name DEVICE {DEVICE}\n",
            "sys.qsys": "<system/>\n",
            "software/sys_controller/inc/firmware.h": (
                '#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "n3"\n'
            ),
            "software/sys_controller/Makefile": "APP_LDFLAGS := --specs=picolibc.specs\n",
            "software/sys_controller_bsp/Makefile": "# BSP fixture\n",
            "software/sys_controller/mem_init/flash.bin": "stale CPU\n",
            "sys/synthesis/sys.qip": "stale Qsys\n",
            "output_files/ossc.rbf": "stale bitstream\n",
            "ip/ibex_qsys/ibex/rtl/ibex_top.sv": "# Ibex fixture\n",
            "ip/ibex_qsys/riscv-dbg/src/dm_top.sv": "# Debug fixture\n",
            "scripts/qsys.patch": (
                "--- sys/synthesis/submodules/sys_master_0.v\n"
                "+++ sys/synthesis/submodules/sys_master_0.v\n"
                "@@ -1,3 +1,3 @@\n start\n-.FIFO_DEPTH (64)\n+.FIFO_DEPTH (1024)\n end\n"
            ),
        }
        for path, value in self.files.items():
            destination = self.sources / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(value)
        packer = self.sources / "tools/create_fw_img.c"
        packer.parent.mkdir()
        shutil.copyfile(ROOT / "tools/create_fw_img.c", packer)

        fake = self.root / "fake-tool"
        fake.write_text(FAKE_TOOL)
        fake.chmod(0o755)
        self.bin_dir = self.root / "bin"
        for path in (
            self.bin_dir / "make",
            self.bin_dir / "riscv64-unknown-elf-gcc",
            self.bin_dir / "riscv64-unknown-elf-gcc-ar",
            self.bin_dir / "riscv64-unknown-elf-objcopy",
            self.quartus_root / "quartus/bin/quartus_sh",
            self.quartus_root / "quartus/sopc_builder/bin/qsys-generate",
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(fake)

    def run_build(self, case, *extra):
        existing = set(self.output.glob("build-*"))
        command = [
            sys.executable, ROOT / "tools/build_custom_firmware.py",
            "--sources", self.sources, "--output", self.output,
            "--quartus-root", self.quartus_root, "--picolibc", self.picolibc, "--jobs", "2", *extra,
        ]
        env = dict(os.environ, PATH=f"{self.bin_dir}{os.pathsep}{os.environ['PATH']}",
                   NEOOSSC_BUILD_FIXTURE=case)
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
        directory, = set(self.output.glob("build-*")) - existing
        data = json.loads((directory / "build.json").read_text())
        return result, directory, data

    def test_pack_and_verify_private_source_in_isolation(self):
        diff = self.root / "private.patch"
        diff.write_text(
            "diff --git a/rtl/private_extension.v b/rtl/private_extension.v\n"
            "new file mode 100644\n--- /dev/null\n+++ b/rtl/private_extension.v\n"
            "@@ -0,0 +1 @@\n+module private_extension; endmodule\n"
        )
        result, directory, report = self.run_build("patch", "--patch", diff)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[100%]", result.stdout)
        self.assertEqual(report["status"], "candidate")
        self.assertEqual(report["firmware"], "1.22n3")
        self.assertEqual(report["worst_slack_ns"], {"setup": 0.9, "hold": 0.104})
        self.assertEqual(report["quartus_resources"]["fitted_resources"]["labs"]["used"], 962)
        self.assertFalse(report["hardware_qualified"])
        self.assertFalse(report["flash_release_allowed"])
        self.assertEqual(report["sd"]["reset_target"], 0x02050088)
        self.assertEqual(report["source_firmware"], "1.22-aud")
        self.assertEqual(report["sd"]["update_media"], "fat32_or_exfat_fw_directory")
        self.assertFalse(report["sd"]["migration_boot_validated"])
        completed_at = datetime.fromisoformat(report["built_at_utc"])
        self.assertEqual(completed_at.utcoffset(), timedelta(0))
        self.assertEqual(report["image"], completed_at.strftime("%Y%m%d-%H%M%SZ") +
                         "_NeoOSSC_1.22-n3_PCB18_candidat.bin")
        self.assertTrue((directory / report["image"]).is_file())
        self.assertFalse((self.sources / "rtl/private_extension.v").exists())
        for relative, text in self.files.items():
            self.assertEqual((self.sources / relative).read_text(), text)
        self.assertTrue(all((directory / name).is_file() for name in report["logs"]))

    def test_packager_includes_fitted_logic_counts_in_cpu_payload(self):
        result, directory, report = self.run_build("fit-info")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report["fpga"]["logic_elements"], {"used": 14900, "capacity": 15408, "free": 508})
        image = (directory / report["image"]).read_bytes()
        # The SD packer stores the CPU bytes in flash bit order.
        cpu = bytes(int(f"{byte:08b}"[::-1], 2) for byte in image[512 + 0x50000:])
        self.assertTrue(cpu.endswith(b"NEOFIT1\0" + struct.pack("<HH", 14900, 15408)))
        self.assertEqual(report["cpu"]["sha256"], hashlib.sha256(cpu).hexdigest())
        self.assertNotEqual(report["cpu"]["sha256"], report["cpu"]["linked_sha256"])

    def test_default_n3r_patch_is_isolated_and_can_be_skipped(self):
        header = self.sources / "software/sys_controller/inc/firmware.h"
        header.write_text(
            '#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n'
            '#ifdef FW_JAPANESE\n#define FW_SUFFIX "n3rj"\n'
            '#else\n#define FW_SUFFIX "n3r"\n#endif\n'
        )
        patch = self.sources / "tools/firstfit/neoossc-1.22n3r-crt-timing.patch"
        patch.parent.mkdir()
        patch.write_text(
            "diff --git a/rtl/private_extension.v b/rtl/private_extension.v\n"
            "new file mode 100644\n--- /dev/null\n+++ b/rtl/private_extension.v\n"
            "@@ -0,0 +1 @@\n+module private_extension; endmodule\n"
        )

        result, directory, report = self.run_build("patch")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report["firmware"], "1.22n3r")
        self.assertEqual(report["patch_sha256"], hashlib.sha256(patch.read_bytes()).hexdigest())
        self.assertTrue((directory / "sources/rtl/private_extension.v").is_file())
        self.assertFalse((self.sources / "rtl/private_extension.v").exists())

        result, directory, report = self.run_build("baseline", "--without-repository-patch")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("patch_sha256", report)
        self.assertFalse((directory / "sources/rtl/private_extension.v").exists())

    def test_hardware_failures_prevent_candidate(self):
        for case, message in (("fitter-error", "Can't place all RAM"), ("negative-timing", "-0.200 ns"),
                              ("invalid-rbf", "Empreinte FPGA OSSC"), ("invalid-reset", "JAL x0"),
                              ("conflicting-labs", "Conflicting fitted LAB totals")):
            with self.subTest(case=case):
                result, directory, report = self.run_build(case)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(message, report["error"])
                self.assertEqual(report["status"], "failed")
                self.assertFalse(report["flash_release_allowed"])
                self.assertFalse(list(directory.glob("*.bin")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
