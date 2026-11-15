"""Synthetic, offline tests of the strict v0.21 EP4CE15 M9K reconstruction.

IMPORTANT: Generated test data is not the genuine OSSC 1.12 FPGA bitstream.
"""
from __future__ import annotations

import importlib.util
import hashlib
import contextlib
import io
import json
import lzma
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / 'research' / 'ep4ce15_m9k' / 'solve_missing.py'
spec = importlib.util.spec_from_file_location('m9k_v21_solver',SCRIPT)
solver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(solver)


class M9kSolverTests(unittest.TestCase):
    def test_small_map_physical_bits_with_nonzero_polarity(self):
        rng=random.Random(911)
        bank_count, words=3, 24
        count=bank_count*words*4
        physical=list(range(count))
        rng.shuffle(physical)
        raw=bytes(rng.getrandbits(8) for _ in range((count+7)//8))
        polarization=bytes(rng.getrandbits(8) for _ in range((count+7)//8))
        mapped=b''.join(struct.pack('<I', x) for x in physical)
        decoded=solver.decode_banks(mapped,polarization,raw,bank_count=bank_count,words=words)
        for bank in range(bank_count):
            for word in range(words):
                expected=0
                for lane in range(4):
                    i=(bank*words+word)*4+lane
                    addr=physical[i]
                    bit=((raw[addr//8]>>(addr%8))&1)^((polarization[i//8]>>(i%8))&1)
                    expected |= bit<<lane
                self.assertEqual(decoded[bank][word],expected)

    def test_duplicate_physical_cell_and_invalid_shape_blocked(self):
        positions=[0]*8
        with self.assertRaisesRegex(solver.EvidenceError,'share same physical'):
            solver.decode_banks(b''.join(struct.pack('<I',i) for i in positions),b'\0',b'\0',bank_count=1,words=2)
        with self.assertRaisesRegex(solver.EvidenceError,'length invalid'):
            solver.decode_banks(b'\0'*12,b'\0',b'\0',bank_count=1,words=2)

    def test_mapping_rejects_gaps_and_duplicates(self):
        mapping={str(i):[i//4,i%4] for i in range(32)}
        self.assertEqual(len(solver.mapping_items(mapping,56)),32)
        duplicate=dict(mapping);duplicate['31']=duplicate['30']
        with self.assertRaisesRegex(solver.EvidenceError,'Duplicate'):
            solver.mapping_items(duplicate,56)
        incomplete=dict(mapping);del incomplete['0']
        with self.assertRaisesRegex(solver.EvidenceError,'cover'):
            solver.mapping_items(incomplete,56)

    def test_full_oracle_finds_exact_unknown_planes(self):
        rng=random.Random(20261115)
        banks=[bytes(rng.getrandbits(4) for _ in range(128)) for _ in range(16)]
        occupied={(i,j) for i in range(8) for j in range(4)}
        new_map=[(8+i//4,i%4) for i in range(32)]
        expected=solver.assemble_block(banks,new_map)
        hits=solver.candidates_from_masked_oracle(banks,occupied,expected,bytes([255])*len(expected),sample_words=128)
        self.assertTrue(all(len(options)==1 for options in hits))
        self.assertEqual([x[0] for x in hits],new_map)
        no_evidence=solver.candidates_from_masked_oracle(banks,occupied,expected,bytes(len(expected)),sample_words=128)
        self.assertTrue(all(len(options)==0 for options in no_evidence))
        self.assertFalse(all(len(options)==1 for options in no_evidence))

    def test_xz_bounded_and_trailing_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'test.xz';p.write_bytes(lzma.compress(b'A'*100))
            self.assertEqual(solver.load_blob(p,100),b'A'*100)
            with self.assertRaises(solver.EvidenceError):solver.load_blob(p,99)
            p.write_bytes(lzma.compress(b'A'*100)+b'garbage')
            with self.assertRaises(solver.EvidenceError):solver.load_blob(p,100)

    def test_end_to_end_synthetic_image_fail_closed_and_unique_oracle(self):
        rng=random.Random(1346)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);v=root/'validation'/'m9k_v19';v.mkdir(parents=True)
            c=v/'calibration';c.mkdir()
            j=root/'validation'/'jic_v18'/'extracted';j.mkdir(parents=True)
            config=rng.randbytes(501330)
            region_sha=hashlib.sha256(config).hexdigest()
            # Use whole physical bit sequence as an artificial identity map.
            positions=b''.join(struct.pack('<I',i) for i in range(solver.CALIBRATED_BITS))
            polarity=bytes(solver.CALIBRATED_BITS//8)
            (c/'physical_bits.u32le.xz').write_bytes(lzma.compress(positions))
            (c/'zero_polarity.bits.xz').write_bytes(lzma.compress(polarity))
            (j/'partial_configuration_crc_region.bin.xz').write_bytes(lzma.compress(config))
            report={'full_mapping':True,'device':'EP4CE15E22C8','mode':'SP_4x2048',
                'logical_bits':solver.CALIBRATED_BITS,'missing_bits':0,'ambiguous_bits':0,
                'held_out_patterns':16,'region_bytes':501330,'mapping_sha256':hashlib.sha256(positions).hexdigest(),
                'polarity_sha256':hashlib.sha256(polarity).hexdigest()}
            (c/'report.json').write_text(json.dumps(report))
            banks=solver.decode_banks(positions,polarity,config)
            specs=[]
            for block_idx,base in enumerate((0x10000,0x16000,0x18000)):
                bit_map={str(i):[block_idx*8+i//4,i%4] for i in range(32)}
                block=solver.assemble_block(banks,solver.mapping_items(bit_map,56))
                file=f'test{block_idx}.bin'
                (v/file).write_bytes(block)
                desc='candidate_results.json' if block_idx==0 else f'block{block_idx}_map.json'
                if block_idx==0:(v/desc).write_text(json.dumps([{'candidate':'candidate_000','mapping':bit_map}]))
                else:(v/desc).write_text(json.dumps(bit_map))
                specs.append((base,file,hashlib.sha256(block).hexdigest(),desc))
            original_known,original_region=solver.KNOWN,solver.EXPECTED_REGION_SHA256
            solver.KNOWN,solver.EXPECTED_REGION_SHA256=tuple(specs),region_sha
            try:
                outfile=root/'report.json'
                with contextlib.redirect_stdout(io.StringIO()):
                    solver.main(['--repo',str(root),'--output',str(outfile)])
                result=json.loads(outfile.read_text())
                self.assertEqual(result['used_bank_count'],24)
                self.assertEqual(result['unmapped_bank_count'],32)
                self.assertEqual(result['target_word'],601)
                self.assertFalse(result['reconstructed_missing_block'])
                self.assertFalse(result['firmware_booted'])
                self.assertFalse(result['flash_permission'])
                self.assertEqual(len(result['verified_blocks']),3)
                self.assertFalse((root/'report.block.bin').exists())
                # Exact 8 KiB known by an independent oracle, all bits confirmed.
                second_map=[(24+i//4,i%4) for i in range(32)]
                independent=solver.assemble_block(banks,second_map)
                oracle=root/'oracle.bin';oracle.write_bytes(independent)
                mask=root/'mask.bin';mask.write_bytes(bytes([255])*len(independent))
                with contextlib.redirect_stdout(io.StringIO()):
                    solver.main(['--repo',str(root),'--output',str(outfile),'--oracle',str(oracle),'--oracle-mask',str(mask)])
                result=json.loads(outfile.read_text())
                self.assertTrue(result['reconstructed_missing_block'])
                self.assertEqual(Path(result['new_block_file']).read_bytes(),independent)
                self.assertEqual(result['oracle']['mapping'],{str(i):list(v) for i,v in enumerate(second_map)})
                # Not enough independently known bits: refuse to create new block.
                mask.write_bytes(bytes(len(independent)))
                # Old SHA-addressed artifact may remain, but is NEVER referenced as new evidence.
                with contextlib.redirect_stdout(io.StringIO()):
                    solver.main(['--repo',str(root),'--output',str(outfile),'--oracle',str(oracle),'--oracle-mask',str(mask)])
                result=json.loads(outfile.read_text())
                self.assertFalse(result['reconstructed_missing_block'])
                self.assertNotIn('new_block_file',result)
                # Tamper an attested region byte; integrity must reject it.
                corrupt=bytearray(config);corrupt[12]^=1
                (j/'partial_configuration_crc_region.bin.xz').write_bytes(lzma.compress(corrupt))
                with self.assertRaisesRegex(solver.EvidenceError,'SHA256/size invalid'):
                    solver.main(['--repo',str(root),'--output',str(outfile)])
            finally:
                solver.KNOWN,solver.EXPECTED_REGION_SHA256=original_known,original_region


if __name__=='__main__':
    unittest.main(verbosity=2)