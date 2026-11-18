"""Cross-block M9K provenance gate for OSSC 1.12 (read-only research).

Reuses solve_missing.py's actual calibrated EP4CE15 decoder. Two independent
8192-byte oracles are required; no guessed data or bitstream is generated.
A candidate is released only if all 64 planes are uniquely mapped, their
physical bank assignments are disjoint, and each attested bit matches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

try:
    from . import solve_missing as core
except ImportError:
    import solve_missing as core

BLOCKS = (0x12000, 0x14000)


def attest_two_blocks(banks, occupied, evidence):
    """evidence: {base: (8192-byte oracle, 8192-byte bit mask)}.

    Returns block bytes only after a globally unique, disjoint assignment.
    Caller must authenticate the oracle's independent origin separately.
    """
    if set(evidence) != set(BLOCKS):
        raise core.EvidenceError("Both missing blocks require independent oracles")
    if len(banks) != core.NUMBER_BANKS or any(len(x) != core.WORDS_PER_BANK for x in banks):
        raise core.EvidenceError("Invalid physical M9K geometry")
    if len(occupied) != 96:
        raise core.EvidenceError("Expected 96 previously authenticated physical planes")
    mappings = {}
    for base in BLOCKS:
        oracle, mask = evidence[base]
        if len(oracle) != core.BLOCK_SIZE or len(mask) != core.BLOCK_SIZE:
            raise core.EvidenceError("Independent oracle and mask must be 8192 bytes each")
        matches = core.candidates_from_masked_oracle(banks, occupied, oracle, mask)
        if not all(len(options) == 1 for options in matches):
            raise core.EvidenceError("Ambiguous or insufficient bitplane evidence at 0x%x" % base)
        mapping = [options[0] for options in matches]
        if len(set(mapping)) != 32:
            raise core.EvidenceError("Bitplane reuse within 0x%x" % base)
        bank_ids = [b for b, lane in mapping]
        if len(set(bank_ids)) != 8 or any({lane for b, lane in mapping if b == bank} != set(range(4))
                                           for bank in set(bank_ids)):
            raise core.EvidenceError("Incomplete four-lane physical bank assignment")
        mappings[base] = mapping
    if set(mappings[BLOCKS[0]]) & set(mappings[BLOCKS[1]]):
        raise core.EvidenceError("Same physical M9K bitplane assigned to both missing blocks")
    outputs = {}
    for base in BLOCKS:
        oracle, mask = evidence[base]
        blob = core.assemble_block(banks, mappings[base])
        if any((a ^ b) & m for a, b, m in zip(blob, oracle, mask)):
            raise core.EvidenceError("Oracle contradiction at 0x%x" % base)
        outputs[base] = blob
    return outputs, mappings


def analyze(repo, evidence):
    repo = Path(repo)
    v = repo / "validation" / "m9k_v19"
    region = repo / "validation" / "jic_v18" / "extracted" / "partial_configuration_crc_region.bin.xz"
    if not region.is_file():
        region = region.with_suffix("")
    mapping, polarity, raw, report = core.get_calibration(v / "calibration", region)
    banks = core.decode_banks(mapping, polarity, raw)
    known, occupied = core.inspect_known(banks, v)
    blocks, assignments = attest_two_blocks(banks, occupied, evidence)
    return blocks, {
        "schema": "NEOOSSC_M9K_DUAL_ORACLE_V33",
        "fpga_region_sha256": core.sha256(raw),
        "calibration_sha256": core.sha256(mapping),
        "known_control_blocks": known,
        "independent_oracle_origin_authenticated": False,
        "blocks": [
            {"base": "0x%x" % base, "sha256": core.sha256(blocks[base]),
             "oracle_sha256": core.sha256(evidence[base][0]),
             "mask_sha256": core.sha256(evidence[base][1]),
             "known_bits": sum(x.bit_count() for x in evidence[base][1]),
             "physical_banks": sorted(set(b for b, _ in assignments[base])),
             "mapping": {str(i): list(x) for i, x in enumerate(assignments[base])}}
            for base in BLOCKS
        ],
        "firmware_booted": False,
        "full_fpga_adc_hdmi": False,
        "flash_permission": False,
        "qualification": "NOT_QUALIFIED_ORACLE_ORIGIN_REQUIRES_EXTERNAL_REVIEW",
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    p.add_argument("--oracle-12000", type=Path, required=True)
    p.add_argument("--mask-12000", type=Path, required=True)
    p.add_argument("--oracle-14000", type=Path, required=True)
    p.add_argument("--mask-14000", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    if a.output.suffix != ".json":
        raise core.EvidenceError("Only JSON research reports accepted")
    evidence = {0x12000: (a.oracle_12000.read_bytes(), a.mask_12000.read_bytes()),
                0x14000: (a.oracle_14000.read_bytes(), a.mask_14000.read_bytes())}
    blocks, result = analyze(a.repo, evidence)
    # No guest execution or flashable image. Only export decoded blocks if
    # both 32-plane assignments pass and no destination exists.
    for base in BLOCKS:
        name = a.output.with_name(a.output.stem + ".%05x.%s.block.bin" %
                                  (base, core.sha256(blocks[base])[:16]))
        if name.exists():
            raise core.EvidenceError("Refusing to overwrite existing decoded block")
        result["blocks"][BLOCKS.index(base)]["output"] = str(name)
    if a.output.exists():
        raise core.EvidenceError("Refusing to overwrite existing report")
    a.output.parent.mkdir(parents=True, exist_ok=True)
    for base in BLOCKS:
        Path(result["blocks"][BLOCKS.index(base)]["output"]).write_bytes(blocks[base])
    a.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(a.output), "status": result["qualification"],
                      "firmware_booted": False, "flash_permission": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
