"""Compare the official Ibex RTL and the NeoOSSC interpreter at first GSFI access."""

import argparse
from pathlib import Path
import os
import re
import runpy
import shlex
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE_COMMITS = {
    ".": "e800f095dee6954a38f652b0bd08e6915eab100a",
    "ip/ibex_qsys": "79c0da70116a3a10c73a14c91652e81acd3fc9a9",
    "ip/ibex_qsys/ibex": "cf442cb77d99880d8e02fd7e8e5477a9899b81d5",
    "ip/ibex_qsys/riscv-dbg": "1f38f6a6163cca08953f26711fb547b1961a7439",
}


def read_fileset(upstream):
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for path, expected_commit in SOURCE_COMMITS.items():
        folder = upstream / path
        commit = subprocess.check_output(["git", "-C", str(folder), "rev-parse", "HEAD"],
                                         text=True, creationflags=creation_flags).strip()
        diff = subprocess.run(["git", "-C", str(folder), "diff", "--no-ext-diff", "--quiet", "HEAD", "--"],
                              check=False, creationflags=creation_flags)
        if commit != expected_commit or diff.returncode:
            raise ValueError(f"Unexpected Ibex source state at {folder}")
    qsys = upstream / "ip/ibex_qsys"
    text = (qsys / "ibex_hw.tcl").read_text()
    synthesis = text.split("add_fileset sim_verilog", 1)[0]
    sources = re.findall(r"^add_fileset_file \S+ SYSTEM_VERILOG PATH (\S+)", synthesis, re.M)
    if len(sources) < 40 or sources[-1] != "ibex_integration.sv":
        raise ValueError("Unexpected Ibex Qsys synthesis file set")
    # Quartus resolves packages automatically. Verilator needs declarations
    # before implementation modules that import them.
    sources.sort(key=lambda name: not name.endswith("_pkg.sv"))
    # The debug masters are held inactive in this probe. Use the idle
    # sentinel in place of the vendor DCFIFO and Ibex's own generic cache RAM.
    sources = [str(HERE / "idle_debug_fifo.sv") if name == "rtl_extra/fifo_v2.sv"
               else str(qsys / name) for name in sources]
    return qsys, sources


def compare(upstream, firmware, log):
    qsys, sources = read_fileset(upstream.resolve())
    bench = runpy.run_path(str(ROOT / "tools/neoossc_riscv_bench.pyw"))
    cpu = bench["load_ossc122_cpu"](firmware)
    checkpoint = cpu.run_until(100_000, (0x00010016,))
    if checkpoint["status"] != "BREAKPOINT":
        raise RuntimeError(f"Python engine stopped before the GSFI checkpoint: {checkpoint['blocked_reason']}")
    ram_size = bench["FW122_RAM_SIZE"]
    expected = bytes(cpu.bus.ram[:ram_size]) + bytes(cpu.bus.known[:ram_size])
    with tempfile.TemporaryDirectory(prefix="neoossc-ibex-122-") as tmp, log.open("x", encoding="utf-8") as out:
        scratch = Path(tmp)
        flash = scratch / "flash.bin"
        flash.write_bytes(cpu.bus.flash)
        command = [*shlex.split(os.environ.get("VERILATOR", "verilator")), "--cc", "--exe", "--build",
                   "+define+GENERIC_RAM",
                   "-j", "2", "-Wno-fatal", "--top-module", "ibex_integration",
                   "--Mdir", str(scratch / "obj"), "-I" + str(qsys / "rtl_extra"),
                   *sources, str(HERE / "ibex_boot_probe.cpp")]
        subprocess.run(command, check=True, stdout=out, stderr=subprocess.STDOUT, timeout=180)
        ram_dump = scratch / "bram.bin"
        subprocess.run([str(scratch / "obj/Vibex_integration"), str(flash), str(ram_dump)],
                       check=True, stdout=out, stderr=subprocess.STDOUT, timeout=30)
        actual = ram_dump.read_bytes()
        if actual != expected:
            differing = [i for i, (a, b) in enumerate(zip(actual, expected)) if a != b]
            raise ValueError(f"Ibex RTL / Python BRAM mismatch: {len(differing)} bytes; first offsets {differing[:8]}")
        print(f"PASS official Ibex RTL / Python: {sum(cpu.bus.known[:ram_size])} initialized BRAM bytes match; "
              f"{cpu.steps} Python instructions to first GSFI write.", file=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="OSSC v1.22 source and nested Ibex submodules")
    parser.add_argument("firmware", type=Path, help="Official v1.22-aud BIN or JIC")
    parser.add_argument("log", type=Path, help="New log file")
    args = parser.parse_args()
    compare(args.upstream, args.firmware, args.log)
