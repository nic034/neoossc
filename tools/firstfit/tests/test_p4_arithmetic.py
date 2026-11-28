#!/usr/bin/env python3
"""Exhaustive two-state arithmetic equivalence; not an HDL simulation."""
import unittest


def original_strength(a, b):
    return 0 if a < b else (a - (b & 255)) & 255


def saturated_sub(a, b):
    delta = (a - (b & 255)) & 511
    return 0 if ((b >> 8) | (delta >> 8)) else delta & 255


def original_pixel(a, b, draw):
    return (a - b if a > b else 0) if draw else a


def gain(word, bit):
    high = (word >> bit) & 1
    return (high << 4) | ((word >> 4) & 15 if high else word & 15)


class Arithmetic(unittest.TestCase):
    def test_strength(self):
        for a in range(256):
            for b in range(512):
                assert original_strength(a, b) == saturated_sub(a, b), (a, b)
        print('PASS 131072 distinct strength operand pairs (4 paths)')

    def test_pixels(self):
        for a in range(256):
            for b in range(256):
                for draw in range(2):
                    assert original_pixel(a, b, draw) == (saturated_sub(a, b) if draw else a), (a, b, draw)
        print('PASS 131072 distinct pixel/draw combinations (3 RGB paths)')

    def test_mask(self):
        for word in range(4096):
            for bit in (8, 9, 10):
                original = 16 + ((word >> 4) & 15) if word & (1 << bit) else word & 15
                assert gain(word, bit) == original, (word, bit)
        print('PASS 12288 mask gain combinations (4096 words x 3 channels)')

if __name__ == '__main__':
    unittest.main(verbosity=2)
