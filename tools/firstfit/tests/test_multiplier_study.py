#!/usr/bin/env python3
"""Two-state arithmetic study of the existing LPM MSB truncation.
The counterexample models an early mux / late method switch, NOT a full RTL trace.
"""
import unittest


def reduction(value, hybrid, strength):
    first = value * hybrid >> 4
    second = ((first >> 1) * (strength << 1)) >> 4
    return max(0, ((strength + 1) << 4) - 1 - second)


def output(value, reduction_value, multiply):
    return value * (255 - reduction_value) >> 8 if multiply else max(0, value - reduction_value)


class MultiplierStudy(unittest.TestCase):
    def test_second_stage_width(self):
        # 8x5 with bit zero hard-wired, high 9 output bits, is an 8x4 product >>3.
        for a in range(256):
            for s in range(16):
                self.assertEqual((a*(s<<1))>>4,(a*s)>>3)
        print('PASS 4096 second-stage multiplier inputs; no DSP count reduction asserted')

    def test_early_shared_selection_counterexample(self):
        # Y from unmasked R=255, G=B=0; mask disabled. 5-bit hybrid=16, strength=8.
        r,y,h,s=255,63,16,8
        red= reduction(r,h,s)
        luminance = reduction(y,h,s)
        self.assertEqual((red,luminance),(16,112))
        # The shared path was selected for subtraction, but the eventual method is multiplication.
        original=output(r,luminance,True)
        proposed=output(r,red,True)
        self.assertEqual((original,proposed),(142,238))
        self.assertNotEqual(original,proposed)
        # The opposite transition fails too.
        original2=output(r,red,False)
        proposed2=output(r,luminance,False)
        self.assertEqual((original2,proposed2),(239,143))
        print('REJECT naive early Y/R lane sharing: multiplication 142 vs 238; subtraction 239 vs 143 on a method transition')

if __name__=='__main__':unittest.main(verbosity=2)
