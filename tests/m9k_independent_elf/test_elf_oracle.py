"""Strict synthetic ELF and independent-oracle gating tests; no authentic 1.12 ELF."""
import sys
import struct
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research" / "ep4ce15_m9k"))
import independent_elf_oracle as o


def elf32_ram(raw, base=o.RAM_START, *, machine=o.EM_RISCV):
    hdr = bytearray(84)
    hdr[:16] = b"\x7fELF\x01\x01\x01" + bytes(9)
    struct.pack_into("<HHIIIIIHHHHHH",hdr,16,2,machine,1,base,52,0,0,
                     52,32,1,0,0,0)
    struct.pack_into("<IIIIIIII",hdr,52,1,84,base,base,len(raw),len(raw),5,4)
    return bytes(hdr) + raw


def fixture():
    b = bytes((i * 31 + (i >> 5) + 17) & 255 for i in range(0xA000))
    reference = {address:b[address-o.RAM_START:address-o.RAM_START+8192]
                 for address in (0x10000,0x16000,0x18000)}
    return b,reference


class Tests(unittest.TestCase):
    def test_full_candidate_anchors_and_oracles(self):
        raw,reference = fixture()
        report,evidence = o.analyze(elf32_ram(raw),reference)
        self.assertEqual(report["anchors"]["matched_known_bytes"], 24576)
        self.assertEqual(report["target_coverage"]["0x14000"],8192)
        self.assertEqual(evidence[0x12000][0],raw[0x2000:0x4000])
        self.assertFalse(report["oracle_provenance_verified"])
        self.assertFalse(report["flash_permission"])

    def test_wrong_cpu_architecture(self):
        raw,reference=fixture()
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze(elf32_ram(raw,machine=113),reference)

    def test_wrong_known_block(self):
        raw,reference=fixture()
        raw=bytes([raw[0] ^ 1]) + raw[1:]
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze(elf32_ram(raw),reference)

    def test_untested_independent_source_rejected(self):
        raw,reference=fixture()
        # Only the first known region is present => no two independent anchors.
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze(elf32_ram(raw[:8192]),reference)

    def test_truncated_elf_rejected(self):
        raw,reference=fixture()
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze(elf32_ram(raw)[:-1],reference)


if __name__ == "__main__":
    unittest.main()
