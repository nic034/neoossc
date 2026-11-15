"""Find conservative A5/A7 LUT4 homologue candidates.

This compares configuration-derived structural fingerprints.  A match is a
candidate for later cone reconstruction, not proof of common RTL or hardware
function.
"""
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from classify_lut4_hypotheses import PERMUTATIONS, canonical, transform

ROOT = Path(__file__).resolve().parents[1]
LUT_TARGET = re.compile(r"^LAB\.(\d+)\.(\d+):LUT_MASK\.(\d+)$")
ENDPOINT = re.compile(r"^([A-Z0-9]+)\.(\d+)\.(\d+)(?:\.(\d+))?:(.+)$")
SUPPORTED_MODES = {"E_0": ("A", "B", "C", "E0"), "D_E": ("A", "B", "C", "D"), "D_F": ("A", "B", "C", "D")}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def endpoint_descriptor(name):
    match = ENDPOINT.match(name)
    if match is None:
        return {"block_type": "OTHER", "port": name.rsplit(":", 1)[-1]}
    return {"block_type": match.group(1), "port": match.group(5)}


def mapping_summary(source_mask, target_mask):
    matches = []
    for permutation in PERMUTATIONS:
        for input_xor in range(16):
            for output_xor in range(2):
                if transform(source_mask, permutation, input_xor, output_xor) == target_mask:
                    matches.append((permutation, input_xor, output_xor))
    return {
        "mapping_hypotheses": len(matches),
        "identity_mapping_present": ((0, 1, 2, 3), 0, 0) in matches,
        "distinct_permutations": len({item[0] for item in matches}),
        "distinct_input_xor_patterns": len({item[1] for item in matches}),
        "output_xor_values": sorted({item[2] for item in matches}),
    }


def _proof(path, line, value=None):
    item = {"file": path, "sha256": sha256(ROOT / path), "line": line}
    if value is not None:
        item["value"] = value
    return item


def load_variant(key):
    database = ROOT / "results/ir" / f"{key}.sqlite"
    connection = sqlite3.connect(database)
    source_rows = list(connection.execute("SELECT * FROM source"))
    sources = {path: digest for _, path, digest, _ in source_rows}
    source_paths = {source_id: path for source_id, path, _, _ in source_rows}
    configurations = {}
    lut_records = []
    for target, value, source_id, line in connection.execute(
        "SELECT target,value,source,line FROM config WHERE kind='s' AND target LIKE 'LAB.%'"
    ):
        source_path = source_paths[source_id]
        record = {"target": target, "value": value, "file": source_path, "sha256": sources[source_path], "line": line}
        configurations[target] = record
        if ":LUT_MASK." in target:
            lut_records.append(record)
    incoming = defaultdict(list)
    outgoing = defaultdict(list)
    for source, destination, provenance, line in connection.execute(
        "SELECT source_name,destination_name,provenance,line FROM named_edge WHERE kind='frontier'"
    ):
        edge = {
            "source": source,
            "destination": destination,
            "file": provenance,
            "sha256": sources[provenance],
            "line": line,
        }
        incoming[destination].append(edge)
        outgoing[source].append(edge)
    connection.close()

    counters = Counter()
    candidates = []
    canonical_cache = {}
    for lut in lut_records:
        match = LUT_TARGET.match(lut["target"])
        if match is None:
            continue
        block = f"LAB.{match.group(1)}.{match.group(2)}"
        alm = int(match.group(3))
        mode = configurations.get(f"{block}:TMODE.{alm}")
        selector = configurations.get(f"{block}:TDFF0.{alm}")
        if mode is None or mode["value"] not in SUPPORTED_MODES:
            counters["unsupported_or_missing_mode"] += 1
            continue
        if selector is None or selector["value"] != "NLUT":
            counters["output_not_nlut"] += 1
            continue
        input_edges = []
        complete = True
        for pin in SUPPORTED_MODES[mode["value"]]:
            edges = incoming[f"{block}.{alm}:{pin}"]
            if len(edges) != 1:
                complete = False
                break
            input_edges.append({"pin": pin, **edges[0], "descriptor": endpoint_descriptor(edges[0]["source"])})
        output_edges = outgoing[f"{block}.{alm}:FFT0"]
        if len(output_edges) != 1:
            complete = False
        if not complete:
            counters["incomplete_or_ambiguous_frontier"] += 1
            continue
        raw_mask = int(lut["value"].replace(".", ""), 16) & 0xffff
        if raw_mask in (0, 0xffff):
            counters["constant_low16_table"] += 1
            continue
        if raw_mask not in canonical_cache:
            canonical_cache[raw_mask] = canonical(raw_mask)
        representative, orbit_size = canonical_cache[raw_mask]
        output_edge = {**output_edges[0], "descriptor": endpoint_descriptor(output_edges[0]["destination"])}
        signature = {
            "canonical_low16": f"{representative:04x}",
            "mode": mode["value"],
            "ordered_input_descriptors": [item["descriptor"] for item in input_edges],
            "output_descriptor": output_edge["descriptor"],
        }
        candidates.append({
            "variant": key,
            "block": block,
            "alm": alm,
            "raw_low16": f"{raw_mask:04x}",
            "raw_lut_mask": lut["value"],
            "canonical_low16": f"{representative:04x}",
            "orbit_size": orbit_size,
            "mode": mode["value"],
            "signature": signature,
            "configuration_provenance": {"lut_mask": lut, "mode": mode, "output_selector": selector},
            "input_frontier": input_edges,
            "output_frontier": output_edge,
        })
        counters["qualified_nonconstant"] += 1
    candidates.sort(key=lambda item: (json.dumps(item["signature"], sort_keys=True), item["block"], item["alm"]))
    return candidates, dict(sorted(counters.items()))


def signature_key(record):
    return json.dumps(record["signature"], sort_keys=True, separators=(",", ":"))


def build():
    variants = {}
    grouped = {}
    exclusions = {}
    for key in ("ce", "pro"):
        records, exclusions[key] = load_variant(key)
        variants[key] = records
        groups = defaultdict(list)
        for record in records:
            groups[signature_key(record)].append(record)
        grouped[key] = groups

    common = sorted(set(grouped["ce"]) & set(grouped["pro"]))
    strict_pairs = []
    ambiguous_groups = []
    for signature in common:
        ce_records = grouped["ce"][signature]
        pro_records = grouped["pro"][signature]
        if len(ce_records) == len(pro_records) == 1:
            ce_record, pro_record = ce_records[0], pro_records[0]
            strict_pairs.append({
                "signature": ce_record["signature"],
                "ce": ce_record,
                "pro": pro_record,
                "mask_relation": mapping_summary(int(ce_record["raw_low16"], 16), int(pro_record["raw_low16"], 16)),
                "qualification": "unique_for_this_structural_signature_in_each_variant",
                "hardware_equivalence_proven": False,
                "common_original_rtl_proven": False,
            })
        else:
            ambiguous_groups.append({
                "signature": json.loads(signature),
                "ce": ce_records,
                "pro": pro_records,
                "pairable_minimum": min(len(ce_records), len(pro_records)),
                "qualification": "ambiguous_structural_group_no_pair_selected",
            })
    result = {
        "scope": "LAB low LUT4-A tables in supported modes with NLUT output and exactly one frontier edge per modeled port",
        "signature_definition": "canonical table under 768 hypotheses + mode + ordered source block-type/port descriptors + output block-type/port descriptor; coordinates are deliberately ignored",
        "variants": {
            key: {
                "qualified_nonconstant_records": len(variants[key]),
                "distinct_signatures": len(grouped[key]),
                "exclusions": exclusions[key],
                "ir_database": f"results/ir/{key}.sqlite",
                "ir_sha256": sha256(ROOT / "results/ir" / f"{key}.sqlite"),
            } for key in ("ce", "pro")
        },
        "common_signature_groups": len(common),
        "strict_one_to_one_pairs": strict_pairs,
        "ambiguous_groups": ambiguous_groups,
        "pairable_minimum_across_common_groups": sum(min(len(grouped["ce"][s]), len(grouped["pro"][s])) for s in common),
        "limits": [
            "The fingerprint ignores placement coordinates and source ALM indices; uniqueness is only within this declared abstraction.",
            "Canonical LUT equivalence retains all 768 input/output hypotheses and does not establish Cyclone V pin polarity.",
            "A structural candidate is not proof of common original RTL, hardware equivalence, or application/video role.",
            "Sequential state, clocks, resets, enables, upper LUT mask slices, MLAB/LUTRAM and timing are outside this lot.",
        ],
        "hardware_verified": False,
        "source_original_recovered": False,
        "video_function_identified": False,
    }
    output = ROOT / "results/lut4_homologues"
    output.mkdir(parents=True, exist_ok=True)
    (output / "matches.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, sort_keys=True))
