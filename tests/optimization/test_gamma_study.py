#!/usr/bin/env python3
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from gamma_rom_study import prepare, integrate

class TestStudy(unittest.TestCase):
    def test_isolated(self):
        path=ROOT/'rtl/scanconverter.v'
        original=path.read_bytes()
        with tempfile.TemporaryDirectory() as d:
            result=prepare(ROOT,d)
            self.assertEqual(len(result),3)
            modified=result[0].read_text()
            self.assertIn("neogeo_pixel_rom_candidate",modified)
            self.assertIn("R_pp[PP_SRCSEL_END+1] <= R_ng",modified)
            self.assertNotIn("R_pp[PP_SRCSEL_END] <=",modified)
            self.assertTrue((Path(d)/'rtl/neogeo_gamma_study.hex').is_file())
        self.assertEqual(path.read_bytes(),original)
    def test_anchors(self):
        source=(ROOT/'rtl/scanconverter.v').read_text()
        with self.assertRaises(ValueError):integrate(source.replace("neogeo_pixel neogeo_pixel_u (","unknown inst ("))
        with self.assertRaises(ValueError):integrate(integrate(source))
    def test_checkout_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'.git').mkdir()
            with self.assertRaises(ValueError):prepare(ROOT,d)
if __name__=='__main__':unittest.main()
