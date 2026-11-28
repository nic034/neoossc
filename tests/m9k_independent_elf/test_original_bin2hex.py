"""Run original marqs85/ossc tools/bin2hex.c against Python P0 HEX oracle.

This verifies an actual upstream C encoder, NOT a stock 1.12 image.
Git blob SHA 6cee25ec2c1389027ea3be297f817bafb5e4ffa4 is identical
between nic034/neoossc/tools/bin2hex.c and pinned marqs85/ossc.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT / "research" / "ep4ce15_m9k"))
import independent_elf_oracle as oracle

C_SOURCE = ROOT / "tools" / "bin2hex.c"


class OriginalConverterRoundtrip(unittest.TestCase):
    def test_upstream_exact_width4_converter_and_m9k_anchors(self):
        source = C_SOURCE.read_bytes()
        digest = hashlib.sha1(f"blob {len(source)}\0".encode() + source).hexdigest()
        self.assertEqual(digest, "6cee25ec2c1389027ea3be297f817bafb5e4ffa4")
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        if not cc:
            self.skipTest("Real native C compiler unavailable; not a PASS")
        raw = bytearray((i*31+(i>>5)+17)&255 for i in range(0xA000))
        raw[0x80:0x84] = (0x0100006f).to_bytes(4,"little")
        with tempfile.TemporaryDirectory(prefix="ossc-p0-bin2hex-") as d:
            base=Path(d)
            binary=base/"ossc_synthetic.bin"
            image=base/"ossc_synthetic.hex"
            windows = sys.platform.startswith("win")
            exe=base/("upstream_bin2hex.exe" if windows else "upstream_bin2hex")
            binary.write_bytes(raw)
            sources = [str(C_SOURCE)]
            if windows:
                # Preserve the POSIX byte stream when the upstream open() omits O_BINARY.
                shim = base / "bin2hex_windows.c"
                shim.write_text(
                    '#include <fcntl.h>\n'
                    '#include <stdlib.h>\n'
                    '#define main upstream_bin2hex\n'
                    '#include "bin2hex.c"\n'
                    '#undef main\n'
                    'int main(int argc, char **argv) {\n'
                    '    _fmode = _O_BINARY;\n'
                    '    return upstream_bin2hex(argc, argv);\n'
                    '}\n',
                    encoding="ascii",
                )
                sources = ["-I", str(C_SOURCE.parent), str(shim)]
            subprocess.run([cc,*sources,"-O2","-o",str(exe)],
                           cwd=base,check=True,capture_output=True,text=True,timeout=60)
            subprocess.run([str(exe),"4",str(binary),str(image)],
                           cwd=base,check=True,capture_output=True,text=True,timeout=60)
            encoded=image.read_bytes()
        rows=encoded.splitlines()
        self.assertEqual(rows[0x80//4],b":040020000100006F6C")
        self.assertEqual(rows[-1],b":00000001FF")
        restored,bitmask,meta=oracle.read_stock_ossc_word_hex(encoded)
        self.assertEqual(restored[:len(raw)],bytes(raw))
        self.assertEqual(bitmask[:len(raw)],bytes((255,))*len(raw))
        self.assertEqual(bitmask[len(raw):],bytes(oracle.RAM_SIZE-len(raw)))
        expected={base:bytes(raw[base-oracle.RAM_START:base-oracle.RAM_START+8192])
                  for base in (0x10000,0x16000,0x18000)}
        report,evidence=oracle.analyze_stock_hex(encoded,expected)
        self.assertEqual(report["anchors"]["matched_known_bytes"],24576)
        self.assertEqual(report["target_coverage"]["0x14000"],8192)
        self.assertEqual(evidence[0x14000][0],bytes(raw[0x4000:0x6000]))
        self.assertFalse(report["source_build_provenance_verified"])
        self.assertFalse(report["firmware_booted"])
        self.assertFalse(report["flash_permission"])


if __name__=="__main__":
    unittest.main()
