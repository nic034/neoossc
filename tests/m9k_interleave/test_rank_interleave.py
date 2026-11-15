"""Synthetic negative/positive structural checks. They do not certify real RAM."""
from __future__ import annotations
import json
import hashlib
import lzma
import struct
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'research'/'ep4ce15_m9k'))
import rank_interleave as r

PATTERNS = (
    ((0,0),(1,0),(1,1),(0,1),(1,2),(0,2),(1,3),(0,3)),
    ((0,0),(1,0),(1,1),(1,2),(0,1),(0,2),(1,3),(0,3)),
    ((0,0),(1,0),(1,1),(0,1),(1,2),(0,2),(1,3),(0,3)),
    ((0,0),(0,1),(1,0),(0,2),(1,1),(1,2),(0,3),(1,3)),
)
PAIRS = (
    ((21,20),(26,27),(51,44),(32,46)),
    ((22,38),(2,16),(54,42),(45,48)),
    ((40,35),(6,24),(49,30),(28,25)),
)


def raw_map(pairs):
    mapping = {}
    for group, group_pair in enumerate(pairs):
        for bit, (ix,lane) in enumerate(PATTERNS[group]):
            mapping[str(group*8+bit)] = [group_pair[ix],lane]
    return mapping


class Tests(unittest.TestCase):
    def test_01_exact_v19_global_template_96_planes(self):
        patterns=[]
        for pairs in PAIRS:
            normalized=r.normalize_mapping(raw_map(pairs))
            patterns.append([x['pattern'] for x in normalized])
            self.assertEqual([x['banks'] for x in normalized], [list(x) for x in pairs])
        self.assertEqual(patterns[0],patterns[1]);self.assertEqual(patterns[1],patterns[2])
        self.assertEqual(sum(len(q) for q in patterns[0])*3,96)

    def test_02_checkpoint_map_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            for base,pairs in zip((0x10000,0x16000,0x18000),PAIRS):
                raw=raw_map(pairs)
                file=next(fn for addr,fn in r.KNOWN_MAPS if addr==base)
                if base==0x10000:
                    (directory/file).write_text(json.dumps([{'candidate':'candidate_000','mapping':raw}]))
                else:
                    if base==0x16000:raw['11'],raw['12']=raw['12'],raw['11']
                    (directory/file).write_text(json.dumps(raw))
            with self.assertRaisesRegex(r.LayoutError,'REFUTED'):
                r.prove_template(directory)

    def test_03_duplicate_or_unequal_bank_lanes_refused(self):
        raw=raw_map(PAIRS[0]);raw['2']=[21,0]
        with self.assertRaisesRegex(r.m9k.EvidenceError,'Duplicate bitplane'):
            r.normalize_mapping(raw)
        raw=raw_map(PAIRS[0]);raw['0']=[21,4]
        with self.assertRaisesRegex(r.m9k.EvidenceError,'outside geometry'):
            r.normalize_mapping(raw)

    def test_04_32bit_opcode_accepts_real_rv32e_guest(self):
        for word in (0x00020737,0x10872783,0x00108093,0x00008067,0x02f685b3):
            self.assertTrue(r.legal_32(word),hex(word))
        # Illegal rd x16, rs1 x16, rs2 x16, invalid opcode and invalid shift.
        for word in (0x00000837, 0x000800b3, 0x010080b3, 0xffffffff,0x40109093):
            self.assertFalse(r.legal_32(word),hex(word))

    def test_05_rvc_legal_and_illegal_examples(self):
        self.assertTrue(r.legal_compressed(0x4718)) # stock RDID c.lw
        self.assertTrue(r.legal_compressed(0x0001)) # c.nop
        self.assertFalse(r.legal_compressed(0x0000)) # illegal c.addi4spn 0
        self.assertFalse(r.legal_compressed(0xffff)) # quadrant 3
        # RV32E x16: c.li encoding: funct 010, rd 16
        self.assertFalse(r.legal_compressed((2<<13)|(16<<7)|1))

    def test_06_byte_pair_exact_inverse_of_template(self):
        banks=[bytes([0,0x5,0xa,0xf])]*56
        for group,pattern in enumerate(PATTERNS):
            p=PAIRS[0][group]
            for index in range(4):
                got=r.byte_from_pair(banks,p,list(pattern),index)
                expected=sum(((banks[p[ix]][index] >> lane) & 1) << bit for bit,(ix,lane) in enumerate(pattern))
                self.assertEqual(got,expected)

    def test_07_ranking_is_bounded_heuristic_not_image(self):
        rng=random.Random(42)
        banks=[rng.randbytes(2048) for _ in range(56)]
        occupied={(j,lane) for j in range(24) for lane in range(4)}
        result=r.structural_ranking(banks,occupied,[list(x) for x in PATTERNS],
                                    words=32,first_pairs=3,low_halves=2,
                                    upper_first_pairs=2,max_hypotheses=3)
        self.assertEqual(result['rows_evaluated'],32)
        self.assertTrue(result['search_mode'].endswith('NON_EXHAUSTIVE'))
        self.assertLessEqual(len(result['candidates']),3)
        for candidate in result['candidates']:
            self.assertFalse(candidate['verified'])
            self.assertEqual(len(set(sum(candidate['physical_bank_pairs'],[]))),8)
            self.assertNotIn('firmware_booted',candidate)

    def test_08_partial_unknown_bank_occupancy_refused(self):
        rng=random.Random(7)
        banks=[rng.randbytes(2048) for _ in range(56)]
        occupied={(j,lane) for j in range(24) for lane in range(4)}
        occupied.remove((1,3))
        with self.assertRaisesRegex(r.LayoutError,'Partially occupied'):
            r.structural_ranking(banks,occupied,[list(x) for x in PATTERNS],words=32)

    def test_09_bad_budget_refused(self):
        rng=random.Random(7)
        banks=[rng.randbytes(2048) for _ in range(56)]
        occupied={(j,lane) for j in range(24) for lane in range(4)}
        with self.assertRaisesRegex(ValueError,'window length'):
            r.structural_ranking(banks,occupied,[list(x) for x in PATTERNS],words=0)

    def test_10_known_template_fixture_reading(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            for base,pairs in zip((0x10000,0x16000,0x18000),PAIRS):
                file=next(fn for addr,fn in r.KNOWN_MAPS if addr==base)
                raw=raw_map(pairs)
                if base==0x10000:
                    (directory/file).write_text(json.dumps([{'candidate':'candidate_000','mapping':raw}]))
                else:(directory/file).write_text(json.dumps(raw))
            pattern,records=r.prove_template(directory)
            self.assertEqual(pattern,[list(x) for x in PATTERNS])
            self.assertEqual(records[0]['base'],'0x10000')
            self.assertEqual(records[2]['base'],'0x18000')

    def test_11_full_synthetic_56_bank_decode_and_rank(self):
        """Exercise real pipeline with a local fake JIC config, not OSSC bytes."""
        rng=random.Random(2211)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            val=root/'validation'/'m9k_v19';val.mkdir(parents=True)
            cal=val/'calibration';cal.mkdir()
            region_dir=root/'validation'/'jic_v18'/'extracted';region_dir.mkdir(parents=True)
            region=rng.randbytes(501330)
            addresses=b''.join(struct.pack('<I',i) for i in range(r.m9k.CALIBRATED_BITS))
            polarity=bytes(r.m9k.CALIBRATED_BITS//8)
            (cal/'physical_bits.u32le.xz').write_bytes(lzma.compress(addresses))
            (cal/'zero_polarity.bits.xz').write_bytes(lzma.compress(polarity))
            (region_dir/'partial_configuration_crc_region.bin.xz').write_bytes(lzma.compress(region))
            report=dict(full_mapping=True,device='EP4CE15E22C8',mode='SP_4x2048',
                logical_bits=r.m9k.CALIBRATED_BITS,missing_bits=0,ambiguous_bits=0,
                held_out_patterns=16,region_bytes=501330,
                mapping_sha256=hashlib.sha256(addresses).hexdigest(),
                polarity_sha256=hashlib.sha256(polarity).hexdigest())
            (cal/'report.json').write_text(json.dumps(report))
            banks=r.m9k.decode_banks(addresses,polarity,region)
            specs=[]
            for j,(base,pairs) in enumerate(zip((0x10000,0x16000,0x18000),PAIRS)):
                src=raw_map(pairs)
                filepath=f'known{j}.bin'
                block=r.m9k.assemble_block(banks,r.m9k.mapping_items(src,56))
                (val/filepath).write_bytes(block)
                mapfile=next(fn for address,fn in r.KNOWN_MAPS if address==base)
                (val/mapfile).write_text(json.dumps([{'candidate':'candidate_000','mapping':src}] if j==0 else src))
                specs.append((base,filepath,hashlib.sha256(block).hexdigest(),mapfile))
            prior_specs,prior_region=r.m9k.KNOWN,r.m9k.EXPECTED_REGION_SHA256
            r.m9k.KNOWN=tuple(specs)
            r.m9k.EXPECTED_REGION_SHA256=hashlib.sha256(region).hexdigest()
            try:
                result=r.inspect(root,words=32,first_pairs=3,low_halves=2,upper_first_pairs=2,max_hypotheses=2)
                self.assertTrue(result['template_verified_in_three_independent_blocks'])
                self.assertEqual(result['mapped_bitplanes_checked'],96)
                self.assertEqual(result['used_bank_count'],24)
                self.assertEqual(result['remaining_bank_count'],32)
                self.assertEqual(len(result['known_blocks']),3)
                self.assertFalse(result['reconstructed_missing_block'])
                self.assertFalse(result['flash_permission'])
                self.assertFalse(result['official_booted'])
                self.assertLessEqual(len(result['search']['candidates']),2)
                self.assertEqual(list(root.rglob('*.block.bin')),[])
            finally:
                r.m9k.KNOWN,r.m9k.EXPECTED_REGION_SHA256=prior_specs,prior_region

if __name__=='__main__': unittest.main(verbosity=2)