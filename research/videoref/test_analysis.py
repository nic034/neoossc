#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check raw-table analysis and independently captured pre-port findings."""
import ctypes
import importlib.util
import itertools
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('videoref_audit',ROOT/'tools/analyze_videoref_reconstruction.py')
audit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)

class AnalysisTests(unittest.TestCase):
    def test_anf_reconstructs_truth_tables(self):
        # Constants, projections, every single minterm, parity and random tables.
        rng=random.Random(196008)
        masks=[0,65535,0xaaaa,0xcccc,0xf0f0,0xff00,0x6996]
        masks += [1<<i for i in range(16)]
        masks += [rng.randrange(65536) for _ in range(256)]
        for mask in masks:
            terms=audit.table_properties(mask)['anf_terms']
            for index in range(16):
                self.assertEqual(sum((index&term)==term for term in terms)%2,(mask>>index)&1)

    def test_input_dependence_and_signs(self):
        self.assertEqual(audit.table_properties(0xaaaa)['support'],['a'])
        self.assertEqual(audit.table_properties(0x5555)['monotonicity']['a'],'decreasing')
        self.assertEqual(audit.table_properties(0x6996)['algebraic_degree'],1)
        for name in ('a','b','c','ta'):
            self.assertEqual(audit.table_properties(0x6996)['influence_pairs_out_of_8'][name],8)
        for invalid in (-1,65536):
            with self.assertRaises(ValueError):audit.table_properties(invalid)

    def test_original_c_lsb_normalization(self):
        with tempfile.TemporaryDirectory() as tmp:
            libpath=Path(tmp)/'fragments.so'
            subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-shared','-fPIC',
                str(ROOT/'research/videoref/fragments.c'),'-o',str(libpath)],check=True)
            lib=ctypes.CDLL(str(libpath))
            for key,mask in [('ce',0xf5f4),('pro',0xff6a)]:
                fn=getattr(lib,f'rea_{key}_lut4a')
                fn.argtypes=[ctypes.c_uint8]*4;fn.restype=ctypes.c_uint8
                for args in itertools.product((0,1,2,255),repeat=4):
                    index=sum((value&1)<<n for n,value in enumerate(args))
                    self.assertEqual(fn(*args),(mask>>index)&1)

    def test_saved_evidence_does_not_promote_fragments_to_video(self):
        report=json.loads((ROOT/'research/videoref/analysis/reconstruction_audit.json').read_text())
        self.assertEqual(report['raw_field_crosschecks'],810)
        self.assertEqual(report['explicit_bt_crosschecks'],331)
        by_key={record['variant']:record for record in report['fragments']}
        ce,pro=by_key['ce'],by_key['pro']
        self.assertEqual(ce['arithmetic_selection'],'LUT')
        self.assertEqual(ce['self_feedback'][0]['source_selector'],'REG')
        self.assertEqual(ce['self_feedback'][0]['destination'],'LAB.002.002.4:D')
        self.assertEqual(pro['arithmetic_selection'],'ADDER')
        self.assertEqual(pro['physical_fields']['tclk_sel']['decoded'],'OFF')
        self.assertEqual(pro['physical_fields']['bclk_sel']['decoded'],'OFF')
        # An absent .bt row is backed by physical bits, not an assumed default.
        self.assertIsNone(ce['physical_fields']['arith_sel']['bt_explicit'])
        self.assertEqual(ce['physical_fields']['arith_sel']['raw_hex'],'0x6')
        for record in (ce,pro):
            qualification=record['qualification']
            self.assertFalse(qualification['integrate_into_ossc'])
            self.assertEqual(qualification['video_role'],'unidentified')
            self.assertIsNone(qualification['clock_frequency_hz'])
            for field in record['physical_fields'].values():
                self.assertTrue(field['cram_byte_bit_locations'])
        self.assertNotIn('raw_lut4a',(ROOT/'ossc.qsf').read_text())

if __name__=='__main__':unittest.main(verbosity=2)
