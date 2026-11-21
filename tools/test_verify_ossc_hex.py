#!/usr/bin/env python3
"""Synthetic-only regression for OSSC Intel HEX decoder; never firmware."""
import unittest
from verify_ossc_hex import decode

def record(addr, data, kind=0):
    body = bytes([len(data), (addr >> 8) & 255, addr & 255, kind]) + data
    return ':' + (body + bytes([(-sum(body)) & 255])).hex().upper()

class OSSCHexTests(unittest.TestCase):
    def test_roundtrip_two_words(self):
        payload = bytes.fromhex('01020304AABBCCDD')
        text = '\n'.join([record(0, payload[:4][::-1]), record(1, payload[4:][::-1]), ':00000001FF'])
        self.assertEqual(decode(text), payload)

    def test_checksum_rejected(self):
        with self.assertRaisesRegex(ValueError, 'checksum'):
            decode(':040000000403020100\n:00000001FF')

    def test_empty_eof_only_rejected(self):
        with self.assertRaisesRegex(ValueError, 'empty firmware image'):
            decode(':00000001FF')

    def test_missing_eof(self):
        with self.assertRaisesRegex(ValueError, 'missing EOF'):
            decode(record(0, bytes(4)))

    def test_word_gap_rejected(self):
        with self.assertRaisesRegex(ValueError, 'word address'):
            decode(record(1, bytes(4)) + '\n:00000001FF')

    def test_extra_record_after_eof(self):
        with self.assertRaisesRegex(ValueError, 'after EOF'):
            decode(':00000001FF\n' + record(0, bytes(4)))

    def test_duplicate_eof_rejected(self):
        with self.assertRaisesRegex(ValueError, 'after EOF'):
            decode(':00000001FF\n:00000001FF')

    def test_extended_address_rejected(self):
        with self.assertRaisesRegex(ValueError, 'word address'):
            decode(record(0, bytes.fromhex('0001'), 4) + '\n:00000001FF')


# Synthetic boundary: the OSSC word-address format must not wrap at 0x10000.
class OSSCHexAddressBoundaryTests(unittest.TestCase):
    def test_maximum_16_bit_word_address_and_reject_wrap(self):
        records = [record(i, bytes(4)) for i in range(65536)]
        self.assertEqual(len(decode('\n'.join(records) + '\n:00000001FF')), 65536 * 4)
        with self.assertRaisesRegex(ValueError, 'word address'):
            decode('\n'.join(records + [record(0, bytes(4)), ':00000001FF']))

if __name__ == '__main__':
    unittest.main()
