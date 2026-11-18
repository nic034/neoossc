"""Synthetic dual-block provenance tests; not an authentic firmware recovery."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research" / "ep4ce15_m9k"))
import dual_oracle as d


def fixture():
    # 24 known physical banks, 16 missing-code banks, 16 unrelated banks.
    # Each lane carries a unique deterministic 2048-bit sequence.
    banks = []
    for bank in range(56):
        sequence = bytearray(2048)
        for row in range(2048):
            for lane in range(4):
                seed = ((bank * 4 + lane + 1) * 0x9e3779b1) & 0xffffffff
                x = (row * 0x45d9f3b + seed) & 0xffffffff
                x ^= x >> 13
                x = (x * 0x119de1f3) & 0xffffffff
                sequence[row] |= ((x >> 19) & 1) << lane
        banks.append(bytes(sequence))
    occupied = {(b, lane) for b in range(24) for lane in range(4)}
    first = [(b, lane) for b in range(24, 32) for lane in range(4)]
    second = [(b, lane) for b in range(32, 40) for lane in range(4)]
    evidence = {0x12000: (d.core.assemble_block(banks, first), b'\xff' * 8192),
                0x14000: (d.core.assemble_block(banks, second), b'\xff' * 8192)}
    return banks, occupied, evidence


class Tests(unittest.TestCase):
    def test_two_distinct_blocks(self):
        banks, used, evidence = fixture()
        result, mappings = d.attest_two_blocks(banks, used, evidence)
        self.assertEqual(result[0x12000], evidence[0x12000][0])
        self.assertEqual(result[0x14000], evidence[0x14000][0])
        self.assertFalse(set(mappings[0x12000]) & set(mappings[0x14000]))

    def test_no_missing_oracle(self):
        banks, used, evidence = fixture()
        evidence.pop(0x12000)
        with self.assertRaises(d.core.EvidenceError):
            d.attest_two_blocks(banks, used, evidence)

    def test_reused_banks_rejected(self):
        banks, used, evidence = fixture()
        evidence[0x14000] = evidence[0x12000]
        with self.assertRaises(d.core.EvidenceError):
            d.attest_two_blocks(banks, used, evidence)

    def test_unattested_mask_rejected(self):
        banks, used, evidence = fixture()
        image, _ = evidence[0x14000]
        evidence[0x14000] = (image, bytes(8192))
        with self.assertRaises(d.core.EvidenceError):
            d.attest_two_blocks(banks, used, evidence)

    def test_oracle_contradiction_rejected(self):
        banks, used, evidence = fixture()
        image, mask = evidence[0x14000]
        evidence[0x14000] = (bytes([image[0] ^ 1]) + image[1:], mask)
        with self.assertRaises(d.core.EvidenceError):
            d.attest_two_blocks(banks, used, evidence)


if __name__ == "__main__":
    unittest.main()
