"""Conservative v0.22 structural search for missing OSSC v1.12 CPU M9K blocks.

Separates three distinct claims:
  1. Existing v0.19 decoded bitplane mappings share an identical template.
  2. A ranked unknown-bank combination could be compatible with RV32EMC code.
  3. Only an independent masked oracle (v0.21) can attest the new image.

A score NEVER authorizes loading executable bytes, a flash, or claiming a boot.
This tool emits JSON hypotheses only, no .bin image.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

try:
    from . import solve_missing as m9k
except ImportError:
    import solve_missing as m9k

# Zero-based M9K bank index and each physical bank's lane are distinct.
KNOWN_MAPS = (
    (0x10000, "candidate_results.json"),
    (0x16000, "mode_table_block_map.json"),
    (0x18000, "menu_data_block_map.json"),
)
ALLOWED_OPCODES = {0x03, 0x0F, 0x13, 0x17, 0x23, 0x33, 0x37,
                   0x63, 0x67, 0x6F, 0x73}
TARGET_INDEX = (m9k.TARGET_ADDRESS - m9k.TARGET_BLOCK_START) // 4


class LayoutError(m9k.EvidenceError):
    pass


def normalize_mapping(raw):
    """Return per-byte pair pattern, plus the two ordered physical bank IDs."""
    raw_map = m9k.mapping_items(raw, 56)
    result = []
    for block in range(4):
        planes = raw_map[8*block:8*(block+1)]
        names = list(dict.fromkeys(bank for bank, lane in planes))
        if len(names) != 2 or sorted(lane for bank, lane in planes if bank == names[0]) != [0, 1, 2, 3] or sorted(lane for bank, lane in planes if bank == names[1]) != [0, 1, 2, 3]:
            raise LayoutError('Each byte must draw exactly four lanes from two distinct M9K banks')
        result.append(dict(banks=names, pattern=[(names.index(bank), lane) for bank, lane in planes]))
    return result


def read_block_map(validation_dir: Path, base: int, filename: str):
    raw = json.loads((validation_dir / filename).read_text(encoding='utf-8'))
    if base == 0x10000:
        exact = [r for r in raw if r.get('candidate') == 'candidate_000']
        if len(exact) != 1:
            raise LayoutError('candidate_000 must have a unique map')
        return exact[0]['mapping']
    return raw


def prove_template(validation_dir: Path):
    records = []
    for base, filename in KNOWN_MAPS:
        layout = normalize_mapping(read_block_map(validation_dir, base, filename))
        records.append(dict(base=f'0x{base:05x}', pairs=[entry['banks'] for entry in layout],
                            pattern=[entry['pattern'] for entry in layout]))
    if not all(r['pattern'] == records[0]['pattern'] for r in records[1:]):
        raise LayoutError('The global bit-lane template hypothesis is REFUTED by the checkpoint')
    return records[0]['pattern'], records


def byte_from_pair(banks: list[bytes], pair: tuple[int, int], pattern: list[tuple[int, int]], row: int) -> int:
    a, b = pair
    if a == b:
        raise ValueError('Cannot use the same M9K bank twice')
    raw = (banks[a][row], banks[b][row])
    return sum(((raw[bank] >> lane) & 1) << bit for bit, (bank, lane) in enumerate(pattern))


def _reg16(n):
    return 0 <= n < 16


def legal_compressed(half: int) -> bool:
    """Conservative RV32EMC structural legality (not an architectural oracle)."""
    q = half & 3
    funct = (half >> 13) & 7
    rd = (half >> 7) & 31
    rs2 = (half >> 2) & 31
    if q == 3:
        return False
    if q == 0:
        if funct == 0:  # c.addi4spn, nonzero nzuimm
            nz = (((half >> 7) & 15) << 6 | ((half >> 11) & 3) << 4 |
                  ((half >> 5) & 1) << 3 | ((half >> 6) & 1) << 2)
            return nz != 0
        return funct in (2, 6)  # c.lw / c.sw
    if q == 1:
        if funct in (0, 2):
            return _reg16(rd)  # c.addi, c.li
        if funct == 1:
            return True  # c.jal (RV32)
        if funct == 3:  # c.addi16sp / c.lui
            if not _reg16(rd) or rd == 0:
                return False
            if rd == 2:
                value = (((half >> 12) & 1) << 9 | ((half >> 6) & 1) << 4 |
                         ((half >> 5) & 1) << 6 | ((half >> 3) & 3) << 7 |
                         ((half >> 2) & 1) << 5)
                return value != 0
            return bool(((half >> 12) & 1) or ((half >> 2) & 31))
        if funct == 4:  # 3-bit register operands are x8..x15
            sub = (half >> 10) & 3
            if sub in (0, 1):
                return (half & 0x1000) == 0  # RV32 reserved shamt[5]
            if sub == 2:
                return True
            return not (half & 0x1000)  # RV64/RV128 ALU reserved
        return funct in (5, 6, 7)  # c.j, c.beqz, c.bnez
    if funct == 0:  # c.slli; rd must be RV32E, shamt[5] reserved
        return _reg16(rd) and (half & 0x1000) == 0
    if funct == 2:  # c.lwsp
        return 0 < rd < 16
    if funct == 6:  # c.swsp
        return _reg16(rs2)
    if funct == 4:
        if half & 0x1000:
            if rd == 0 and rs2 == 0:  # c.ebreak, actual trap not modeled
                return True
            return _reg16(rd) and _reg16(rs2)
        return _reg16(rd) and _reg16(rs2) and rd != 0
    return False


def legal_low_byte(value):
    return (value & 3) != 3 or (value & 0x7f) in ALLOWED_OPCODES


def legal_32(word: int) -> bool:
    """Subset legality only: rejects obvious RV32E/x16+ and opcode errors."""
    op = word & 0x7f
    if op not in ALLOWED_OPCODES:
        return False
    rd, rs1, rs2 = (word >> 7) & 31, (word >> 15) & 31, (word >> 20) & 31
    f3, f7 = (word >> 12) & 7, (word >> 25) & 127
    if op not in (0x23, 0x63) and rd >= 16:
        return False
    if (op in (0x03, 0x13, 0x23, 0x33, 0x63, 0x67) or
            (op == 0x73 and f3 not in (5, 6, 7))) and rs1 >= 16:
        return False
    if op in (0x23, 0x33, 0x63) and rs2 >= 16:
        return False
    if op == 0x03 and f3 not in (0, 1, 2, 4, 5):
        return False
    if op == 0x23 and f3 not in (0, 1, 2):
        return False
    if op == 0x63 and f3 not in (0, 1, 4, 5, 6, 7):
        return False
    if op == 0x67 and f3 != 0:
        return False
    if op == 0x0F and f3 not in (0, 1):
        return False
    if op == 0x13 and f3 in (1, 5):
        return f7 == 0 if f3 == 1 else f7 in (0, 0x20)
    if op == 0x33 and f7 not in (0, 1, 0x20):
        return False
    if op == 0x33 and f7 == 0x20 and f3 not in (0, 5):
        return False
    if op == 0x73 and f3 == 4:
        return False
    return True


def halfword_grade(half):
    if (half & 3) == 3:
        return int((half & 0x7f) in ALLOWED_OPCODES)
    return int(legal_compressed(half))


def score_low_pair(b0: bytes, b1: bytes):
    """Number of permitted RV32E/RVC low 16-bit patterns."""
    return sum(halfword_grade(lo | (hi << 8)) for lo, hi in zip(b0, b1))


def generate_pair_bytes(banks: list[bytes], pattern, available, rows):
    out = {}
    for a in available:
        for b in available:
            if a != b:
                out[(a, b)] = bytes(byte_from_pair(banks, (a, b), pattern, r) for r in rows)
    return out


def structural_ranking(banks, used, template, *, words=256, first_pairs=10, low_halves=6, upper_first_pairs=6, max_hypotheses=6):
    """Bounded beam-screen, never claims uniqueness or authentic CPU RAM."""
    for bank in range(len(banks)):
        present = sum((bank, lane) in used for lane in range(4))
        if present not in (0, 4):
            raise LayoutError('Partially occupied M9K bank: ' + str(bank))
    available = [bank for bank in range(len(banks)) if (bank, 0) not in used]
    if len(available) != 32 or len(set(available)) != 32:
        raise LayoutError('Expected exactly 32 wholly unused M9K banks for v0.19')
    if not 16 <= words <= m9k.WORDS_PER_BANK:
        raise ValueError('Invalid code-window length')
    if not 1 <= first_pairs <= 32 or not 1 <= low_halves <= 24 or not 1 <= upper_first_pairs <= 24 or not 1 <= max_hypotheses <= 30:
        raise ValueError('Search beam budgets exceed safe bounded limits')
    lo = max(0, TARGET_INDEX - words // 2)
    hi = min(m9k.WORDS_PER_BANK, lo + words)
    rows = list(range(lo, hi))
    group_bytes = [generate_pair_bytes(banks, pattern, available, rows) for pattern in template]
    low = []
    for pair, b0 in group_bytes[0].items():
        score = sum(legal_low_byte(x) for x in b0)
        low.append((score, pair))
    low.sort(key=lambda x: (-x[0], x[1]))
    lo_candidate_pairs = low[:first_pairs]
    half = []
    for _, p0 in lo_candidate_pairs:
        b0 = group_bytes[0][p0]
        for p1, b1 in group_bytes[1].items():
            if len(set(p0+p1)) < 4:
                continue
            score = score_low_pair(b0, b1)
            half.append((score, p0, p1))
    half.sort(key=lambda x: (-x[0], x[1], x[2]))
    half = half[:low_halves]
    # High halfwords only start a new instruction when the lower is compressed.
    # For full 32-bit lower instructions, upper bytes are immediate/operand bits;
    # a complete 32-bit consistency test occurs in the last stage.
    high_candidates = []
    for l_score, p0, p1 in half:
        b0, b1 = group_bytes[0][p0], group_bytes[1][p1]
        compressed_mask = [i for i, x in enumerate(b0) if (x & 3) != 3]
        best_high = []
        for p2, b2 in group_bytes[2].items():
            if len(set(p0+p1+p2)) != 6:
                continue
            # Heuristic only. q2 may be data if a 32-bit instruction in lower half.
            validity = sum(legal_low_byte(b2[i]) for i in compressed_mask)
            best_high.append((validity, p2))
        best_high.sort(key=lambda x: (-x[0], x[1]))
        for _, p2 in best_high[:upper_first_pairs]:
            b2 = group_bytes[2][p2]
            for p3, b3 in group_bytes[3].items():
                if len(set(p0+p1+p2+p3)) != 8:
                    continue
                structural = 0
                legal_low = 0
                legal_high = 0
                for b_0, b_1, b_2, b_3 in zip(b0, b1, b2, b3):
                    lowh = b_0 | b_1 << 8
                    highh = b_2 | b_3 << 8
                    if lowh & 3 == 3:
                        if legal_32(lowh | highh << 16):
                            structural += 2
                            legal_low += 1
                    else:
                        if legal_compressed(lowh):
                            structural += 1
                            legal_low += 1
                        if halfword_grade(highh):
                            structural += 1
                            legal_high += 1
                high_candidates.append((structural, legal_low, legal_high, p0, p1, p2, p3))
    high_candidates.sort(key=lambda x: (-x[0], -x[1], -x[2], x[3:]))
    result = []
    for score, cl, ch, p0, p1, p2, p3 in high_candidates[:max_hypotheses]:
        result.append(dict(score=score, score_max=2*len(rows),
                           low_half_legal=cl, upper_half_legal_given_compressed=ch,
                           physical_bank_pairs=[list(p) for p in (p0,p1,p2,p3)],
                           target_bytes_unknown_provenance=True,
                           verified=False,
                           status='HEURISTIC_BANK_ORDER_ONLY_NOT_CPU_IMAGE'))
    return dict(rows_start=lo, rows_end_exclusive=hi, rows_evaluated=len(rows),
                search_mode='PRUNED_BEAM_NON_EXHAUSTIVE',
                total_first_group_ordered_pairs=len(low),first_group_considered=len(lo_candidate_pairs),
                low_half_combinations_considered=len(lo_candidate_pairs)*((len(available)-2)*(len(available)-3)),
                low_half_kept=len(half),upper_first_pair_cap=upper_first_pairs,
                candidates=result)


def inspect(repo: Path, *, skip_search=False, words=256, first_pairs=10, low_halves=6, upper_first_pairs=6, max_hypotheses=6):
    validation = repo/'validation'/'m9k_v19'
    template, records = prove_template(validation)
    # Cryptographic verification before any decoding/candidate analysis.
    region_path = repo/'validation'/'jic_v18'/'extracted'/'partial_configuration_crc_region.bin.xz'
    if not region_path.exists():
        region_path = region_path.with_suffix('')
    map_bytes, polarity, region, calibration = m9k.get_calibration(
        validation/'calibration', region_path)
    banks = m9k.decode_banks(map_bytes, polarity, region)
    known, occupied = m9k.inspect_known(banks,validation)
    result = dict(schema='NEOOSSC_V22_M9K_FIXED_INTERLEAVE',
                  source_region_sha256=m9k.sha256(region),
                  physical_mapping_sha256=m9k.sha256(map_bytes),
                  template_verified_in_three_independent_blocks=True,
                  mapped_bitplanes_checked=96,
                  template=[[[int(p),int(lane)] for p,lane in pattern] for pattern in template],
                  control_maps=records,known_blocks=known,
                  used_bank_count=24,remaining_bank_count=32,
                  remaining_banks=sorted(bank for bank in range(56) if (bank,0) not in occupied),
                  instruction_target='0x14966',
                  reconstructed_missing_block=False,official_booted=False,
                  provenance_level='HEURISTIC_NO_INDEPENDENT_CODE_ORACLE',
                  flash_permission=False,qualification='NOT_QUALIFIED')
    if not skip_search:
        result['search']=structural_ranking(banks,occupied,template,words=words,
                         first_pairs=first_pairs,low_halves=low_halves,
                         upper_first_pairs=upper_first_pairs,max_hypotheses=max_hypotheses)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--skip-ranking',action='store_true')
    p.add_argument('--words',type=int,default=256)
    p.add_argument('--first-pairs',type=int,default=10)
    p.add_argument('--low-halves',type=int,default=6)
    p.add_argument('--upper-first-pairs',type=int,default=6)
    p.add_argument('--max-hypotheses',type=int,default=6)
    args=p.parse_args(argv)
    result=inspect(args.repo,skip_search=args.skip_ranking,words=args.words,
                    first_pairs=args.first_pairs,low_halves=args.low_halves,
                    upper_first_pairs=args.upper_first_pairs,max_hypotheses=args.max_hypotheses)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('control_maps','known_blocks','template')},
                     indent=2,ensure_ascii=False))
    return 0

if __name__=='__main__':
    raise SystemExit(main())