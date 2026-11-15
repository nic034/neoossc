"""Deterministic synthetic tests; never authenticate a real M9K candidate."""
import json
import hashlib
import lzma
import pathlib
import random
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'research'/'ep4ce15_m9k'))
import main_entry_oracle as m

PATTERNS = (
    ((0,0),(1,0),(1,1),(0,1),(1,2),(0,2),(1,3),(0,3)),
    ((0,0),(1,0),(1,1),(1,2),(0,1),(0,2),(1,3),(0,3)),
    ((0,0),(1,0),(1,1),(0,1),(1,2),(0,2),(1,3),(0,3)),
    ((0,0),(0,1),(1,0),(0,2),(1,1),(1,2),(0,3),(1,3)),
)
PAIRS = [[24,25],[26,27],[28,29],[30,31]]
ALT = [[32,33],[34,35],[36,37],[38,39]]
TEMPLATE = [[[a,b] for a,b in grp] for grp in PATTERNS]
OCCUPIED = {(bank,lane) for bank in range(24) for lane in range(4)}


def sample_startup():
    block=bytearray(m.m9k.BLOCK_SIZE)
    struct.pack_into('<I',block,0x80,0x0100006f)
    struct.pack_into('<I',block,0xd6,0x004000ef)
    struct.pack_into('<I',block,0xfa,0x06d0406f)
    return bytes(block)


def main_block():
    block=bytearray(m.m9k.BLOCK_SIZE)
    # Actual entry PC is at .bin offset 0x966, i.e., upper halfword of row 601.
    code=struct.pack('<IIIHI',0xfe010113, 0x00112e23, 0x004000ef, 0x0001, 0x00100513)
    block[m.MAIN_PC-m.BLOCK_START:m.MAIN_PC-m.BLOCK_START+len(code)]=code
    return bytes(block)


def encode_banks(block):
    arr=[bytearray(m.m9k.WORDS_PER_BANK) for _ in range(56)]
    for row in range(m.m9k.WORDS_PER_BANK):
        for group,pair in enumerate(PAIRS):
            b=block[row*4+group]
            for bit,(bankix,lane) in enumerate(PATTERNS[group]):
                if b>>bit&1:
                    arr[pair[bankix]][row]|=1<<lane
    return list(map(bytes,arr))


class Tests(unittest.TestCase):
    def test_01_known_call_to_main(self):
        p=m.prove_startup(sample_startup(),require_sha256=False)
        self.assertEqual(p['main_address'],'0x14966')
        self.assertEqual(p['main_word_row'],601)
        self.assertEqual(p['control_flow'][-1],{
            'pc':'0x100fa','instruction':'0x06d0406f','rd':0,'target':'0x14966'})
        self.assertFalse(p['main_first_bytes_extracted'])

    def test_02_known_sha_required_in_production(self):
        with self.assertRaisesRegex(m.MainEntryEvidenceError,'SHA256'):
            m.prove_startup(sample_startup())

    def test_03_source_corruption_detected_independent_of_hash(self):
        source=bytearray(sample_startup());source[0xfa]^=1
        with self.assertRaisesRegex(m.MainEntryEvidenceError,'Source opcode'):
            m.prove_startup(bytes(source),require_sha256=False)

    def test_04_decode_jal_signed_and_destination_reg(self):
        self.assertEqual(m.decode_jal(0x100fa,0x06d0406f),(0,0x14966))
        self.assertEqual(m.decode_jal(0x100d6,0x004000ef),(1,0x100da))
        with self.assertRaisesRegex(m.MainEntryEvidenceError,'Not an RV32 JAL'):
            m.decode_jal(0x100fa,0x00000013)
        with self.assertRaisesRegex(m.MainEntryEvidenceError,'Illegal RV32E'):
            m.decode_jal(0x100fa,0x0000086f)

    def test_05_upper_halfword_32bit_straddle(self):
        info=m.decode_linear_prefix(main_block(),count=10)
        self.assertTrue(info['starts_in_upper_halfword'])
        self.assertEqual(info['linear_legal_instructions'],5)
        self.assertEqual(info['legal_bytes'],18)
        self.assertEqual(info['first_opcode'],'0xfe010113')
        self.assertEqual([x['size'] for x in info['first_instructions']],[4,4,4,2,4])
        self.assertFalse(info['verified'])

    def test_06_wrong_low_halfword_start_is_not_main(self):
        # PC - 2 is a zero (illegal compressed) in this crafted candidate.
        bad=m.decode_linear_prefix(main_block(),pc=m.MAIN_PC-2)
        good=m.decode_linear_prefix(main_block(),pc=m.MAIN_PC)
        self.assertEqual(bad['linear_legal_instructions'],0)
        self.assertGreater(good['linear_legal_instructions'],0)

    def test_07_synthetic_main_candidate_ranks_over_empty(self):
        banks=encode_banks(main_block())
        candidates=[{'physical_bank_pairs':ALT,'score':500},
                    {'physical_bank_pairs':PAIRS,'score':400}]
        ranked=m.rerank_candidates(banks,OCCUPIED,TEMPLATE,candidates)
        self.assertEqual(ranked[0]['source_candidate_index'],1)
        self.assertEqual(ranked[0]['main_entry_linear_score'],5)
        self.assertEqual(ranked[1]['main_entry_linear_score'],0)
        self.assertTrue(all(not c['reconstructed_main'] and not c['verified']
                            and not c['flash_permission'] for c in ranked))

    def test_08_duplicate_and_out_of_bounds_banks_refused(self):
        for pairs in [[[24,24]]+PAIRS[1:],[[24,25],[24,27]]+PAIRS[2:],
                      [[100,25]]+PAIRS[1:],[[1,25]]+PAIRS[1:]]:
            with self.assertRaises(m.MainEntryEvidenceError):
                m.validate_pairs(pairs,TEMPLATE,OCCUPIED,56)

    def test_09_invalid_candidate_input_refused(self):
        banks=encode_banks(main_block())
        for bad in ([],[{}]*101,[{'physical_bank_pairs':PAIRS[:3]}]):
            with self.assertRaises(m.MainEntryEvidenceError):
                m.rerank_candidates(banks,OCCUPIED,TEMPLATE,bad)
        with self.assertRaises(m.MainEntryEvidenceError):
            m.decode_linear_prefix(main_block(),pc=m.MAIN_PC+1)

    def test_10_crosscheck_pair_template_exact(self):
        banks=encode_banks(main_block())
        mapping=m.validate_pairs(PAIRS,TEMPLATE,OCCUPIED,len(banks))
        self.assertEqual(m.m9k.assemble_block(banks,mapping),main_block())
        self.assertEqual(m.MAIN_HALFWORD,1)

    def test_11_linear_score_not_an_authenticity_certificate(self):
        blocks=[main_block(),bytes(m.m9k.BLOCK_SIZE)]
        for block in blocks:
            r=m.decode_linear_prefix(block)
            self.assertEqual(r['classification'],'HEURISTIC_LINEAR_ISA_CHECK_NOT_DECOMPILED_MAIN')
            self.assertFalse(r['verified'])
            self.assertNotIn('booted',r)

    def test_12_report_hash_and_template_invariant(self):
        # Integration requires a correct calibrated region, not JSON claims.
        bad={'schema':'NEOOSSC_V22_M9K_FIXED_INTERLEAVE',
             'source_region_sha256':'f'*64,
             'template_verified_in_three_independent_blocks':True,
             'mapped_bitplanes_checked':96}
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            v=root/'validation'/'m9k_v19';v.mkdir(parents=True)
            (v/'candidate_000.bin').write_bytes(sample_startup())
            # Authenticate the *fixture* only, to reach report validation.
            with patch.object(m,'SAMPLE_BLOCK_SHA256',hashlib.sha256(sample_startup()).hexdigest()):
                with patch.object(m.rank,'prove_template',return_value=(TEMPLATE,[])):
                    with self.assertRaisesRegex(m.MainEntryEvidenceError,'another FPGA configuration'):
                        m.analyze(root,bad)

    def test_13_correctly_phased_beam_with_56_synthetic_banks(self):
        rng=random.Random(20261115)
        banks=[rng.randbytes(m.m9k.WORDS_PER_BANK) for _ in range(56)]
        # Zero the 8 designated code banks, then set a real synthetic sequence.
        crafted=encode_banks(main_block())
        for group in PAIRS:
            for bank in group:
                banks[bank]=crafted[bank]
        result=m.upper_halfword_seed(banks,OCCUPIED,TEMPLATE,words=16,
                                     first_pairs=2,low_halves=2,
                                     upper_first_pairs=2,max_hypotheses=3)
        self.assertEqual(result['search_mode'],
                         'PHASE_CORRECTED_UPPER_HALFWORD_BEAM_NON_EXHAUSTIVE')
        self.assertEqual(result['actual_guest_entry'],'0x14966')
        self.assertEqual(result['low_byte_group_first'],2)
        self.assertEqual(result['halfword_offset'],2)
        self.assertFalse(result['all_combinations_exhausted'])
        self.assertTrue(result['candidates'])
        for cand in result['candidates']:
            self.assertEqual(len(cand['physical_bank_pairs']),4)
            self.assertEqual(len(set(sum(cand['physical_bank_pairs'],[]))),8)
            self.assertFalse(cand['verified'] or cand['flash_permission'])

    def test_14_bad_upper_seed_budget_refused(self):
        banks=encode_banks(main_block())
        with self.assertRaisesRegex(m.MainEntryEvidenceError,'budget'):
            m.upper_halfword_seed(banks,OCCUPIED,TEMPLATE,words=0)

    def test_15_end_to_end_fake_calibration_and_upper_ranking(self):
        """Authentic parser/geometry pipeline, but entirely synthetic FPGA data."""
        with tempfile.TemporaryDirectory() as directory:
            root=pathlib.Path(directory)
            v=root/'validation'/'m9k_v19';v.mkdir(parents=True)
            cal=v/'calibration';cal.mkdir()
            cfg=root/'validation'/'jic_v18'/'extracted';cfg.mkdir(parents=True)
            region=bytearray(501330)
            # Identity mapping: 56 x 2048 x 4 physical cells in decoded region.
            mapping=b''.join(struct.pack('<I',i) for i in range(m.m9k.CALIBRATED_BITS))
            polarity=bytes(m.m9k.CALIBRATED_BITS//8)
            used_pairs=[
               [[21,20],[26,27],[51,44],[32,46]],
               [[22,38],[2,16],[54,42],[45,48]],
               [[40,35],[6,24],[49,30],[28,25]],
            ]
            filenames=['candidate_000.bin','mode_table_block.bin','menu_data_block.bin']
            mapfiles=['candidate_results.json','mode_table_block_map.json','menu_data_block_map.json']
            source=sample_startup()
            source_blocks=[source,bytes(8192),bytes(8192)]
            specs=[]
            for index,(pairs,filename,mapfile,raw) in enumerate(zip(
                    used_pairs,filenames,mapfiles,source_blocks)):
                mapped={}
                for group,pair in enumerate(pairs):
                    for bit,(which,lane) in enumerate(PATTERNS[group]):
                        bank=pair[which]
                        mapped[str(group*8+bit)]=[bank,lane]
                        for row in range(2048):
                            if raw[row*4+group]&(1<<bit):
                                physical_bit=(bank*2048+row)*4+lane
                                region[physical_bit//8]|=1<<(physical_bit%8)
                (v/filename).write_bytes(raw)
                (v/mapfile).write_text(json.dumps(
                     [{'candidate':'candidate_000','mapping':mapped}] if index==0 else mapped))
                specs.append((0x10000 if index==0 else 0x16000 if index==1 else 0x18000,
                              filename,hashlib.sha256(raw).hexdigest(),mapfile))
            rsha=hashlib.sha256(region).hexdigest()
            (cfg/'partial_configuration_crc_region.bin.xz').write_bytes(lzma.compress(bytes(region)))
            (cal/'physical_bits.u32le.xz').write_bytes(lzma.compress(mapping))
            (cal/'zero_polarity.bits.xz').write_bytes(lzma.compress(polarity))
            report={'full_mapping':True,'device':'EP4CE15E22C8','mode':'SP_4x2048',
                    'logical_bits':m.m9k.CALIBRATED_BITS,'missing_bits':0,
                    'ambiguous_bits':0,'held_out_patterns':16,'region_bytes':501330,
                    'mapping_sha256':hashlib.sha256(mapping).hexdigest(),
                    'polarity_sha256':hashlib.sha256(polarity).hexdigest()}
            (cal/'report.json').write_text(json.dumps(report))
            with patch.object(m.m9k,'KNOWN',tuple(specs)), \
                 patch.object(m.m9k,'EXPECTED_REGION_SHA256',rsha), \
                 patch.object(m,'SAMPLE_BLOCK_SHA256',hashlib.sha256(source).hexdigest()):
                result=m.analyze(root,words=16,first_pairs=2,
                         low_halves=2,upper_first_pairs=2,max_hypotheses=2)
            self.assertEqual(result['source_evidence']['main_address'],'0x14966')
            self.assertEqual(result['candidate_search'],
                             'PHASE_CORRECTED_UPPER_HALFWORD_BEAM_NON_EXHAUSTIVE')
            self.assertFalse(result['reconstructed_main'])
            self.assertFalse(result['flash_permission'])
            self.assertTrue(result['ranked_candidates'])
            self.assertFalse(list(root.rglob('*.block.bin')))

if __name__=='__main__':unittest.main(verbosity=2)
