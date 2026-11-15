"""OSSC stock v1.12 main() entry-point evidence and *alignment-aware* M9K ranking.

SAFETY: This tool never writes recovered CPU bytes/firmware, never flashes,
never fabricates a missing bitplane. A plausible RV32E instruction prefix is
NOT an independent oracle or a recovered authentic main() image.

Source anchors (OSSC v1.12, 429b0f720178f98e96b7ab63ff79934ed6026536):
  software/sys_controller/crt0.boot_E.S     reset -> alt_main
  software/sys_controller_bsp/HAL/src/alt_main.c   alt_main -> main
  software/sys_controller/ossc/av_controller.c     int main()

Validated from JIC-derived v0.19 candidate_000.bin:
  0x10080: 0x0100006f  jal x0, 0x10090
  0x100d6: 0x004000ef  jal ra, 0x100da     [alt_main]
  0x100fa: 0x06d0406f  jal x0, 0x14966   [tail call to main()]
The target 0x14966 lies at offset +2 within a four-byte memory word.
The earlier v0.22 structural heuristic prioritizes lower halfwords; at main()
entry the starting opcode lies in the UPPER halfword and may straddle rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

try:
    from . import solve_missing as m9k
    from . import rank_interleave as rank
except ImportError:
    import solve_missing as m9k
    import rank_interleave as rank

UPSTREAM_COMMIT = '429b0f720178f98e96b7ab63ff79934ed6026536'
STARTUP_ADDRESS = 0x10000
RESET_PC = 0x10080
ALT_MAIN_CALL = 0x100d6
MAIN_TAIL_JUMP = 0x100fa
MAIN_PC = 0x14966
BLOCK_START = 0x14000
MAIN_HALFWORD = (MAIN_PC - BLOCK_START) % 4 // 2
MAIN_WORD_ROW = (MAIN_PC - BLOCK_START) // 4
SAMPLE_BLOCK_SHA256 = m9k.KNOWN[0][2]


class MainEntryEvidenceError(m9k.EvidenceError):
    pass


def decode_jal(pc: int, word: int) -> tuple[int, int]:
    """Return (rd,target) for an RV32 JAL, validating actual opcode bits."""
    if word & 0x7f != 0x6f:
        raise MainEntryEvidenceError('Not an RV32 JAL instruction')
    rd = (word >> 7) & 31
    if rd >= 16:
        raise MainEntryEvidenceError('Illegal RV32E destination register')
    imm = (((word >> 31) & 1) << 20 |
           ((word >> 12) & 255) << 12 |
           ((word >> 20) & 1) << 11 |
           ((word >> 21) & 1023) << 1)
    if imm & (1 << 20):
        imm -= 1 << 21
    return rd, (pc + imm) & 0xffffffff


def prove_startup(candidate: bytes, *, require_sha256: bool = True) -> dict:
    """Cryptographic + instruction-level provenance for the *source* of main().

    This does not authenticate the destination bytes or prove that the CPU
    reached it. It proves that the known on-chip block has a direct JAL there.
    """
    if not isinstance(candidate, bytes) or len(candidate) != m9k.BLOCK_SIZE:
        raise MainEntryEvidenceError('Expected 8192-byte v0.19 source block')
    digest = hashlib.sha256(candidate).hexdigest()
    if require_sha256 and digest != SAMPLE_BLOCK_SHA256:
        raise MainEntryEvidenceError('v0.19 source block SHA256 mismatch')
    vectors = (
        (RESET_PC, 0x0100006f, 0, 0x10090),
        (ALT_MAIN_CALL, 0x004000ef, 1, 0x100da),
        (MAIN_TAIL_JUMP, 0x06d0406f, 0, MAIN_PC),
    )
    results = []
    for pc, expected, expected_rd, target in vectors:
        off = pc - STARTUP_ADDRESS
        word = struct.unpack_from('<I', candidate, off)[0]
        if word != expected:
            raise MainEntryEvidenceError('Source opcode mismatch at 0x%05x' % pc)
        rd, actual = decode_jal(pc, word)
        if rd != expected_rd or actual != target:
            raise MainEntryEvidenceError('RV32E JAL target mismatch at 0x%05x' % pc)
        results.append({'pc':f'0x{pc:05x}', 'instruction':f'0x{word:08x}',
                        'rd':rd, 'target':f'0x{target:05x}'})
    if MAIN_HALFWORD != 1 or MAIN_WORD_ROW != 601:
        raise MainEntryEvidenceError('Wrong M9K word/halfword geometry')
    return {
        'source_sha256':digest,
        'source_sha256_verified':require_sha256,
        'source_start':'0x10000',
        'control_flow':results,
        'inferred_symbol':'main',
        'symbol_evidence':'OSSC_v1.12_HAL_ALT_MAIN_TAIL_CALL_TO_OSSC_MAIN',
        'upstream_commit':UPSTREAM_COMMIT,
        'main_address':f'0x{MAIN_PC:05x}',
        'main_word_row':MAIN_WORD_ROW,
        'main_first_halfword':'UPPER_16_BITS_AT_WORD_OFFSET_PLUS_2',
        'main_first_bytes_extracted':False,
        'firmware_booted':False,
        'flash_permission':False,
    }


def decode_linear_prefix(block: bytes, *, pc: int = MAIN_PC, count: int = 32) -> dict:
    """Structural *linear* decode from the exact halfword-aligned entry point.

    Branches are not followed. Compressed/32-bit instruction boundaries ARE
    followed. This measures plausibility, not program semantics or provenance.
    """
    if not isinstance(block, bytes) or len(block) != m9k.BLOCK_SIZE:
        raise MainEntryEvidenceError('Unverified candidate block length')
    if not isinstance(count, int) or not 1 <= count <= 128:
        raise MainEntryEvidenceError('Prefix instruction budget invalid')
    if pc & 1 or pc < BLOCK_START or pc >= BLOCK_START + m9k.BLOCK_SIZE:
        raise MainEntryEvidenceError('PC outside unknown block or unaligned')
    offset = pc - BLOCK_START
    original = offset
    records = []
    first_bad = None
    for _ in range(count):
        if offset + 2 > len(block):
            first_bad = f'0x{BLOCK_START+offset:05x}'
            break
        low = int.from_bytes(block[offset:offset+2], 'little')
        size = 2 if low & 3 != 3 else 4
        if offset + size > len(block):
            first_bad = f'0x{BLOCK_START+offset:05x}'
            break
        word = int.from_bytes(block[offset:offset+size], 'little')
        is_legal = (rank.legal_compressed(low) if size == 2 else rank.legal_32(word))
        if not is_legal:
            first_bad = f'0x{BLOCK_START+offset:05x}'
            break
        records.append({'pc':f'0x{BLOCK_START+offset:05x}',
                        'opcode':f'0x{word:0{size*2}x}',
                        'size':size})
        offset += size
    return {
        'begin':f'0x{pc:05x}',
        'starts_in_upper_halfword':(pc - BLOCK_START) % 4 == 2,
        'linear_legal_instructions':len(records),
        'legal_bytes':offset-original,
        'first_unclassified_pc':first_bad,
        'first_opcode':records[0]['opcode'] if records else None,
        'first_instructions':records[:min(8,len(records))],
        'max_instructions':count,
        'verified':False,
        'classification':'HEURISTIC_LINEAR_ISA_CHECK_NOT_DECOMPILED_MAIN',
    }


def validate_pairs(pairs, template, occupied: set[tuple[int,int]], bank_count: int) -> list[tuple[int,int]]:
    """Reject reused/invalid physical bitplanes before assembling any candidate."""
    if not isinstance(pairs, list) or len(pairs) != 4 or not isinstance(template, list) or len(template) != 4:
        raise MainEntryEvidenceError('Expected exactly four per-byte bank pairs and 4 templates')
    mapping: dict[str, list[int]] = {}
    allbanks = []
    for group,(pair,pattern) in enumerate(zip(pairs,template)):
        if not isinstance(pair, (list,tuple)) or len(pair) != 2 or not all(type(x) is int for x in pair):
            raise MainEntryEvidenceError('Invalid physical bank pair')
        a,b = pair
        if not 0 <= a < bank_count or not 0 <= b < bank_count or a==b:
            raise MainEntryEvidenceError('Duplicate/out-of-bounds bank in candidate')
        allbanks.extend(pair)
        if not isinstance(pattern,list) or len(pattern)!=8:
            raise MainEntryEvidenceError('Invalid physical interleave template')
        for bit,p in enumerate(pattern):
            if (not isinstance(p,(list,tuple)) or len(p)!=2 or
                    type(p[0]) is not int or type(p[1]) is not int or
                    p[0] not in (0,1) or not 0 <= p[1] < 4):
                raise MainEntryEvidenceError('Interleave lane outside 4x2048 geometry')
            mapping[str(group*8+bit)] = [pair[p[0]],p[1]]
    if len(set(allbanks)) != 8:
        raise MainEntryEvidenceError('Candidate reuses a physical bank')
    mapped = m9k.mapping_items(mapping,bank_count)
    if set(mapped) & occupied:
        raise MainEntryEvidenceError('Candidate overlaps a validated v0.19 bitplane')
    return mapped


def rerank_candidates(banks: list[bytes], occupied, template, hypotheses: list[dict],
                     *, instructions: int = 32) -> list[dict]:
    """Rerank *existing* beam candidates anchored to main(), never output binaries."""
    if not isinstance(hypotheses,list) or not 1 <= len(hypotheses) <= 100:
        raise MainEntryEvidenceError('Candidate hypothesis list size outside bounds')
    if not isinstance(banks,list) or len(banks)!=56 or any(len(v)!=2048 for v in banks):
        raise MainEntryEvidenceError('Expected 56 mapped M9K 4x2048 banks')
    results=[]
    for number,candidate in enumerate(hypotheses):
        if not isinstance(candidate,dict):
            raise MainEntryEvidenceError('Invalid candidate record')
        mapping=validate_pairs(candidate.get('physical_bank_pairs'),template,occupied,len(banks))
        raw=m9k.assemble_block(banks,mapping)
        diagnostic=decode_linear_prefix(raw,count=instructions)
        results.append({
            'source_candidate_index':number,
            'physical_bank_pairs':candidate['physical_bank_pairs'],
            'preliminary_score_v22':candidate.get('score'),
            'main_entry_linear_score':diagnostic['linear_legal_instructions'],
            'main_entry_first_opcode':diagnostic['first_opcode'],
            'main_entry_first_8_instructions':diagnostic['first_instructions'],
            'main_entry_first_failure':diagnostic['first_unclassified_pc'],
            'main_entry_starts_in_upper_halfword':diagnostic['starts_in_upper_halfword'],
            'candidate_block_sha256':hashlib.sha256(raw).hexdigest(),
            'reconstructed_main':False,'verified':False,
            'qualification':'NOT_QUALIFIED', 'flash_permission':False,
        })
    results.sort(key=lambda x:(-x['main_entry_linear_score'],
                               -(x['preliminary_score_v22'] if isinstance(x['preliminary_score_v22'],int) else -1),
                               x['source_candidate_index']))
    return results



def upper_halfword_seed(banks, occupied, template, *, words=128,
                        first_pairs=12, low_halves=6, upper_first_pairs=5,
                        max_hypotheses=20) -> dict:
    """Pruned search whose FIRST opcode is at the upper M9K halfword.

    Compare the 32-bit candidate stream in these logical byte positions:
        [group2(row), group3(row), group0(row+1), group1(row+1)]
    so a 32-bit instruction at 0x14966 straddles two M9K 32-bit words.

    This fixes the v0.22 bias toward group0/1 lower halfword starts. It is
    still a HEURISTIC and is not an independent matching oracle.
    """
    if not isinstance(banks,list) or len(banks)!=56 or any(len(b)!=2048 for b in banks):
        raise MainEntryEvidenceError('Expected 56 complete banks')
    if not isinstance(occupied,set) or any(sum((bank,lane) in occupied for lane in range(4)) not in (0,4) for bank in range(56)):
        raise MainEntryEvidenceError('Partially occupied physical M9K')
    available=[i for i in range(56) if (i,0) not in occupied]
    if len(available)!=32:
        raise MainEntryEvidenceError('Exactly 32 unused banks required')
    if not (16<=words<=512 and 1<=first_pairs<=32 and
            1<=low_halves<=24 and 1<=upper_first_pairs<=20 and
            1<=max_hypotheses<=100):
        raise MainEntryEvidenceError('Upper-half ranking budget invalid')
    begin=max(0,MAIN_WORD_ROW-words//2)
    end=min(2047,begin+words)
    rows=list(range(begin,end))
    # Permuted 4-group order to align the byte stream at 0x14966.
    # Both low and high halves are evaluated at the same *guest* PC phase.
    idx=(2,3,0,1)
    groups=[]
    for step,group in enumerate(idx):
        shifted=[row+(1 if step>=2 else 0) for row in rows]
        groups.append(rank.generate_pair_bytes(banks,template[group],available,shifted))
    lows=[]
    for pair,b0 in groups[0].items():
        score=sum(rank.legal_low_byte(b) for b in b0)
        lows.append((score,pair))
    lows.sort(key=lambda x:(-x[0],x[1]))
    halves=[]
    for _,p0 in lows[:first_pairs]:
        b0=groups[0][p0]
        for p1,b1 in groups[1].items():
            if len(set(p0+p1))!=4:
                continue
            sc=rank.score_low_pair(b0,b1)
            halves.append((sc,p0,p1))
    halves.sort(key=lambda x:(-x[0],x[1],x[2]))
    halves=halves[:low_halves]
    ranked=[]
    for hscore,p0,p1 in halves:
        b0,b1=groups[0][p0],groups[1][p1]
        cmask=[i for i,b in enumerate(b0) if b & 3 != 3]
        high=[]
        for p2,b2 in groups[2].items():
            if len(set(p0+p1+p2))!=6:
                continue
            sc=sum(rank.legal_low_byte(b2[i]) for i in cmask)
            high.append((sc,p2))
        high.sort(key=lambda x:(-x[0],x[1]))
        for _,p2 in high[:upper_first_pairs]:
            b2=groups[2][p2]
            for p3,b3 in groups[3].items():
                if len(set(p0+p1+p2+p3))!=8:
                    continue
                legal=0
                for a,b,c,d in zip(b0,b1,b2,b3):
                    lh=a|(b<<8)
                    legal += int(rank.legal_compressed(lh)) if lh&3!=3 else (
                        2*int(rank.legal_32(lh|(c<<16)|(d<<24))))
                # Return the actual [g0,g1,g2,g3] physical bank order.
                actual=[list(p2),list(p3),list(p0),list(p1)]
                ranked.append((legal,actual))
    ranked.sort(key=lambda x:(-x[0],x[1]))
    candidates=[{'score':sc,'score_max':2*len(rows),
                 'physical_bank_pairs':pairs,
                 'phase':'MAIN_UPPER_HALFWORD_STRADDLING_NEXT_ROW',
                 'verified':False,'reconstructed_main':False,
                 'flash_permission':False,
                 'status':'HEURISTIC_UNVERIFIED_CPU_IMAGE'}
                for sc,pairs in ranked[:max_hypotheses]]
    return {'search_mode':'PHASE_CORRECTED_UPPER_HALFWORD_BEAM_NON_EXHAUSTIVE',
            'word_rows':len(rows),'first_row':begin,'last_row_exclusive':end,
            'actual_guest_entry':'0x14966',
            'low_byte_group_first':2,
            'halfword_offset':2,
            'all_combinations_exhausted':False,
            'candidates':candidates}


def analyze(repo: Path, hypothesis_report: dict | None = None, *, instructions=32,
            words=128, first_pairs=12, low_halves=6,
            upper_first_pairs=5, max_hypotheses=20) -> dict:
    """Use the true M9K mapping and the fully CRC-checked v0.19 region."""
    repo=Path(repo)
    v=repo/'validation'/'m9k_v19'
    oracle=prove_startup((v/'candidate_000.bin').read_bytes())
    template,records=rank.prove_template(v)
    expected_templates=[[[int(a),int(b)] for a,b in group] for group in template]
    if hypothesis_report is not None:
        if hypothesis_report.get('schema')!='NEOOSSC_V22_M9K_FIXED_INTERLEAVE':
            raise MainEntryEvidenceError('Not a v0.22 source hypothesis report')
        if hypothesis_report.get('source_region_sha256')!=m9k.EXPECTED_REGION_SHA256:
            raise MainEntryEvidenceError('v0.22 report from another FPGA configuration')
        if hypothesis_report.get('template_verified_in_three_independent_blocks') is not True:
            raise MainEntryEvidenceError('v0.22 report lacks three known template controls')
        if hypothesis_report.get('mapped_bitplanes_checked')!=96:
            raise MainEntryEvidenceError('v0.22 report bitplane evidence incomplete')
        if hypothesis_report.get('template')!=expected_templates:
            raise MainEntryEvidenceError('v0.22 report bitlane template differs from checkpoint')
    region_path=repo/'validation'/'jic_v18'/'extracted'/'partial_configuration_crc_region.bin.xz'
    if not region_path.exists():
        region_path=region_path.with_suffix('')
    map_bytes,polarity,region,_=m9k.get_calibration(v/'calibration',region_path)
    if (hypothesis_report is not None and
            hypothesis_report.get('physical_mapping_sha256')!=m9k.sha256(map_bytes)):
        raise MainEntryEvidenceError('v0.22 report does not match physical M9K mapping')
    banks=m9k.decode_banks(map_bytes,polarity,region)
    control,occupied=m9k.inspect_known(banks,v)
    if len(control)!=3 or len(occupied)!=96:
        raise MainEntryEvidenceError('v0.19 control validation did not recover three blocks')
    if hypothesis_report is None:
        hypotheses=upper_halfword_seed(banks,occupied,expected_templates,words=words,
                     first_pairs=first_pairs,low_halves=low_halves,
                     upper_first_pairs=upper_first_pairs,max_hypotheses=max_hypotheses)
    else:
        hypotheses=hypothesis_report.get('search',{})
    candidates=hypotheses.get('candidates')
    results=rerank_candidates(banks,occupied,expected_templates,candidates,instructions=instructions)
    return {
        'schema':'NEOOSSC_V25_MAIN_ENTRY_RANKING',
        'official_reference_commit':UPSTREAM_COMMIT,
        'source_evidence':oracle,
        'block':'0x14000..0x15fff',
        'main_address':'0x14966',
        'main_word_row':MAIN_WORD_ROW,
        'main_halfword_offset_in_32bit_word':2,
        'v22_beam_exhaustive':False,
        'candidate_search':hypotheses.get('search_mode'),
        'ranked_candidates':results,
        'independent_main_body_oracle_available':False,
        'reconstructed_main':False,
        'firmware_booted':False,
        'full_fpga_hdmi':False,
        'flash_permission':False,
        'qualification':'NOT_QUALIFIED',
    }


def main(argv=None) -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    p.add_argument('--hypotheses',type=Path,help='v0.22 hypotheses.json; otherwise generate bounded v0.22 beam')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--instructions',type=int,default=32)
    p.add_argument('--words',type=int,default=256)
    p.add_argument('--first-pairs',type=int,default=10)
    p.add_argument('--low-halves',type=int,default=6)
    p.add_argument('--upper-first-pairs',type=int,default=6)
    p.add_argument('--max-hypotheses',type=int,default=20)
    a=p.parse_args(argv)
    if not 1<=a.instructions<=128:
        raise MainEntryEvidenceError('Invalid number of instructions')
    if a.hypotheses:
        raw=json.loads(a.hypotheses.read_text(encoding='utf-8'))
    else:
        raw=None  # Default: phase-corrected upper-halfword beam, NOT v0.22.
    result=analyze(a.repo,raw,instructions=a.instructions,words=a.words,
                   first_pairs=a.first_pairs,low_halves=a.low_halves,
                   upper_first_pairs=a.upper_first_pairs,
                   max_hypotheses=a.max_hypotheses)
    dest=a.output
    if dest.suffix.lower()!='.json':
        raise MainEntryEvidenceError('Refuse a binary output: report must be .json')
    dest.parent.mkdir(parents=True,exist_ok=True)
    # No silent overwrite of an earlier evidence report.
    with dest.open('x',encoding='utf-8') as f:
        json.dump(result,f,indent=2,ensure_ascii=False)
        f.write('\n')
    print(json.dumps({'result':str(dest),'source_main_entry':result['main_address'],
                      'ranked_candidates':len(result['ranked_candidates']),
                      'firmware_booted':False,'flash_permission':False},indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
