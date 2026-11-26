#!/usr/bin/env python3
"""Exhaustive integer test of the threshold reduction, not scanconverter cosim."""
from pathlib import Path
src=(Path(__file__).resolve().parents[2]/"rtl/scanconverter.v").read_text()
assert "sl_str_thold <= {sl_str, 4'hf};" in src
for s in range(16):
    assert ((((s+1)<<4)-1)&255)==((s<<4)|15)
print("PASS all 16 scanline thresholds; no change in width or rounding")
