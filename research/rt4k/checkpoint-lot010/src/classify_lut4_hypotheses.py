"""Inventory LUT4 tables without choosing unverified Cyclone V semantics.

The canonical value is exact only for the explicitly enumerated ambiguity
group: all 24 input permutations, 16 input XORs and 2 output polarities.
It is a matching key, not a decoded hardware function.
"""
import csv
import hashlib
import itertools
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERMUTATIONS = tuple(itertools.permutations(range(4)))


def transform(raw_mask, permutation, input_xor, output_xor):
    if not 0 <= raw_mask <= 0xffff:
        raise ValueError("raw_mask")
    if tuple(sorted(permutation)) != (0, 1, 2, 3):
        raise ValueError("permutation")
    if not 0 <= input_xor < 16 or output_xor not in (0, 1):
        raise ValueError("polarity")
    truth = 0
    for logical_index in range(16):
        raw_index = 0
        for raw_bit, logical_bit in enumerate(permutation):
            value = ((logical_index >> logical_bit) & 1) ^ ((input_xor >> raw_bit) & 1)
            raw_index |= value << raw_bit
        truth |= (((raw_mask >> raw_index) & 1) ^ output_xor) << logical_index
    return truth


def orbit(mask):
    return {transform(mask, p, x, y) for p in PERMUTATIONS for x in range(16) for y in range(2)}


def canonical(mask):
    values = orbit(mask)
    return min(values), len(values)


def anf_degree(mask):
    coefficients = [(mask >> i) & 1 for i in range(16)]
    for bit in range(4):
        for i in range(16):
            if i & (1 << bit):
                coefficients[i] ^= coefficients[i ^ (1 << bit)]
    active = [i.bit_count() for i, value in enumerate(coefficients) if value]
    return max(active, default=0)


def essential_input_count(mask):
    count = 0
    for bit in range(4):
        if any(((mask >> i) ^ (mask >> (i ^ (1 << bit)))) & 1 for i in range(16) if not i & (1 << bit)):
            count += 1
    return count


def invariant_record(mask):
    representative, size = canonical(mask)
    weight = mask.bit_count()
    return {
        "canonical_under_declared_ambiguities": f"{representative:04x}",
        "orbit_size": size,
        "weight_up_to_output_complement": min(weight, 16 - weight),
        "anf_degree": anf_degree(mask),
        "essential_input_count": essential_input_count(mask),
    }


def read_counts(key):
    path = ROOT / "results" / key / "logic_settings.csv"
    counts = Counter()
    total64 = Counter()
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            if row["field"] == "lut_mask":
                raw64 = int(row["raw_hex"], 16)
                counts[raw64 & 0xffff] += 1
                total64[raw64] += 1
    return path, counts, total64


def build():
    out_dir = ROOT / "results" / "lut4_hypotheses"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = {}
    variants = {}
    for key in ("ce", "pro"):
        path, counts, total64 = read_counts(key)
        classes = Counter()
        for mask, occurrences in counts.items():
            cache.setdefault(mask, invariant_record(mask))
            classes[cache[mask]["canonical_under_declared_ambiguities"]] += occurrences
        variants[key] = {
            "source": str(path.relative_to(ROOT)),
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "configured_lut_mask_records": sum(counts.values()),
            "distinct_raw_64bit_masks": len(total64),
            "distinct_low16_raw_tables": len(counts),
            "nonconstant_low16_occurrences": sum(n for m, n in counts.items() if m not in (0, 0xffff)),
            "equivalence_classes_under_declared_ambiguities": len(classes),
            "class_occurrences": dict(sorted(classes.items())),
        }
    ce_classes = set(variants["ce"]["class_occurrences"])
    pro_classes = set(variants["pro"]["class_occurrences"])
    fragments = json.loads((ROOT / "results/functional/fragments.json").read_text())
    fragment_records = []
    for rec in fragments:
        mask = int(rec["mask16"], 16)
        cache.setdefault(mask, invariant_record(mask))
        fragment_records.append({
            "variant": rec["variant"],
            "block": rec["block"],
            "alm": rec["alm"],
            "raw_mask": rec["mask16"],
            **cache[mask],
            "hardware_function_identified": False,
        })
    result = {
        "scope": "low 16 bits of every LUT_MASK record; records may be defaults or inactive",
        "ambiguity_group": {
            "input_permutations": 24,
            "input_xor_patterns": 16,
            "output_xor_patterns": 2,
            "hypotheses_per_raw_table": 768,
        },
        "interpretation": "Canonical classes are stable matching keys under the enumerated hypotheses, not recovered hardware truth tables.",
        "variants": variants,
        "cross_variant_classes": {
            "shared": len(ce_classes & pro_classes),
            "ce_only": len(ce_classes - pro_classes),
            "pro_only": len(pro_classes - ce_classes),
            "ce_only_representatives": sorted(ce_classes - pro_classes),
            "pro_only_representatives": sorted(pro_classes - ce_classes),
        },
        "selected_fragments": fragment_records,
        "limits": [
            "No Quartus-generated asymmetric fixture is available in this checkpoint.",
            "LUT mode, upper mask slices, output muxes, registers and timing are not decoded here.",
            "The inventory does not prove that each recorded LUT_MASK is active.",
        ],
    }
    target = out_dir / "catalog.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, sort_keys=True))
