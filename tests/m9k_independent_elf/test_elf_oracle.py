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



def original_bin2hex_width4_fixture(raw):
    """Byte-for-byte format of marqs85/ossc tools/bin2hex.c width=4."""
    if len(raw) % 4:
        raise ValueError("Only complete words fit the upstream converter")
    lines = []
    for addr, off in enumerate(range(0, len(raw), 4)):
        wire = bytes((4, addr >> 8, addr & 255, 0)) + raw[off:off+4][::-1]
        row = wire + bytes(((-sum(wire)) & 255,))
        lines.append(b":" + row.hex().upper().encode("ascii"))
    return b"\n".join(lines) + b"\n:00000001FF\n"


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

    def test_stock_hex_word_index_and_reversed_endian(self):
        # Independent known v0.19 source JAL at 0x10080 is 0x0100006f.
        raw = bytes(0x80) + (0x0100006f).to_bytes(4,"little")
        lines = original_bin2hex_width4_fixture(raw)
        self.assertIn(b":040020000100006F6C", lines)
        image, mask, details = o.read_stock_ossc_word_hex(lines)
        self.assertEqual(image[0x80:0x84], bytes((0x6f,0,0,1)))
        self.assertEqual(mask[0x80:0x84], bytes((255,))*4)
        self.assertTrue(details[0]["word_addressed"])
        self.assertTrue(details[0]["wire_data_reversed"])

    def test_stock_hex_all_known_physical_anchors(self):
        raw, reference = fixture()
        report, evidence = o.analyze_stock_hex(
            original_bin2hex_width4_fixture(raw), reference)
        self.assertEqual(report["anchors"]["matched_known_bytes"], 24576)
        self.assertEqual(report["target_coverage"]["0x12000"],8192)
        self.assertEqual(report["target_coverage"]["0x14000"],8192)
        self.assertEqual(evidence[0x14000][0],raw[0x4000:0x6000])
        self.assertFalse(report["source_build_provenance_verified"])
        self.assertFalse(report["flash_permission"])

    def test_stock_hex_wrong_physical_anchor_rejected(self):
        raw, reference = fixture()
        bad = bytearray(raw)
        bad[0x6000] ^= 1
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze_stock_hex(original_bin2hex_width4_fixture(bad),reference)

    def test_stock_hex_truncation_not_an_independent_oracle(self):
        raw, reference = fixture()
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze_stock_hex(
                original_bin2hex_width4_fixture(raw[:0x6000]), reference)

    def test_stock_hex_checksum_and_row_order_fail_closed(self):
        raw = bytes(range(8))
        good=original_bin2hex_width4_fixture(raw)
        damaged=good.replace(b":04000000",b":04000001",1)
        with self.assertRaises(o.m9k.EvidenceError):
            o.read_stock_ossc_word_hex(damaged)
        with self.assertRaises(o.m9k.EvidenceError):
            o.read_stock_ossc_word_hex(good.splitlines()[1]+b"\n"+good.splitlines()[0]+b"\n:00000001FF\n")
        with self.assertRaises(o.m9k.EvidenceError):
            o.read_stock_ossc_word_hex(good.replace(b":00000001FF",b":00000001FE"))

    def test_stock_hex_nonofficial_word_format_rejected(self):
        # This width-4, type-0 row has a valid checksum and reverses to a RAM word.
        valid, _, _ = o.read_stock_ossc_word_hex(b":04000000ABCD000084\n:00000001FF\n")
        self.assertEqual(valid[:4], bytes.fromhex("0000CDAB"))
        for invalid in (b":020000020000FC\n:00000001FF\n",
                        b":0400000000000000FC\n:0400000000000000FC\n:00000001FF\n",
                        b":02000000ABCD86\n:00000001FF\n",
                        b"\xff\x00\n"):
            with self.assertRaises(o.m9k.EvidenceError):
                o.read_stock_ossc_word_hex(invalid)

    def test_truncated_elf_rejected(self):
        raw,reference=fixture()
        with self.assertRaises(o.m9k.EvidenceError):
            o.analyze(elf32_ram(raw)[:-1],reference)


if __name__ == "__main__":
    unittest.main()
