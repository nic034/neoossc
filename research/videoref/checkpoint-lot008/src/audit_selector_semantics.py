"""Audit configured programmable inverters in the two VIDEOREF bitstreams.

The semantic boundary is deliberately narrow: Mistral calls the stored boolean
inv_setting_t.value the active state of a programmable inverter. The audit
therefore resolves configured parity inside that pinned software model. It
does not claim that the model has been electrically verified on Cyclone V.
"""
import collections
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "selectors"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def semantic_evidence():
    header = (ROOT / "reference" / "cyclonev.h").read_text()
    inv = (ROOT / "reference" / "polarity" / "cv-inv.cc").read_text()
    main = (ROOT / "reference" / "mistral_main_original.cc").read_text()
    nextpnr = (ROOT / "reference" / "polarity" / "nextpnr_bitstream.cc").read_text()
    required = {
        "header_active_default_contract": "Returns (active, default) pairs" in header,
        "inv_get_reads_cram_bit_as_value": "bool value = (cram[pos >> 3]" in inv and "inv_setting_t{inf.node, value" in inv,
        "inv_set_writes_same_cram_bit": "bool mistral::CycloneV::inv_set" in inv and "cram[pos >> 3] |= 1 << (pos & 7)" in inv,
        "cli_i_record_calls_inv_set": "model->inv_set(s, value)" in main,
        "nextpnr_uses_inv_set_for_oe_polarity": "OEIN.0 inverted for outputs" in nextpnr and "cv->inv_set" in nextpnr,
    }
    if not all(required.values()):
        raise AssertionError(required)
    return {
        "checks": required,
        "files": {
            "cyclonev.h": digest(ROOT / "reference" / "cyclonev.h"),
            "cv-inv.cc": digest(ROOT / "reference" / "polarity" / "cv-inv.cc"),
            "mistral_main_original.cc": digest(ROOT / "reference" / "mistral_main_original.cc"),
            "nextpnr_bitstream.cc": digest(ROOT / "reference" / "polarity" / "nextpnr_bitstream.cc"),
        },
        "conclusion": "bit 1 means active programmable inversion within pinned Mistral; bit 0 means inactive",
        "hardware_verified": False,
    }


def signature(node):
    block, port = node.split(":", 1)
    return block.split(".", 1)[0] + ":" + port


def audit_variant(key):
    selector_rows = {
        row["raw_node"]: row
        for row in csv.DictReader((ROOT / "results" / "polarity" / f"{key}_selector_bits.csv").open())
    }
    node_rows = list(csv.DictReader((ROOT / "results" / "routes_polarity" / f"{key}_nodes.csv").open()))
    used = {row["node"]: row for row in node_rows if row["status"] == "programmable_configured"}
    if len(used) != 465:
        raise AssertionError((key, len(used)))

    pred = {}
    with (ROOT / "results" / "routing" / f"{key}.bt").open() as stream:
        for line in stream:
            if line.startswith("r "):
                _, source, destination = line.split(";", 1)[0].split()
                pred[destination] = source

    records = []
    with (ROOT / "results" / "routes_polarity" / f"{key}_paths.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["status"] != "configured_known_within_mistral":
                continue
            current = row["destination"]
            chain = []
            while current != row["resolved_source"]:
                chain.append(current)
                current = pred[current]
            selected = [node for node in chain if node in used]
            if len(selected) != 1:
                raise AssertionError((key, row["frontier_line"], selected))
            node = selected[0]
            raw = used[node]["raw_node"]
            setting = selector_rows[raw]
            records.append({
                "frontier_line": row["frontier_line"],
                "source": row["resolved_source"],
                "destination": row["destination"],
                "node": node,
                "raw_node": raw,
                "logical_signature": signature(node),
                "selection_bit": setting["selection_bit"],
                "cram_x": setting["cram_x"],
                "cram_y": setting["cram_y"],
                "explicit_in_bt": setting["explicit_in_bt"],
                "configured_parity": row["fixed_parity"],
            })
    if len(records) != 465 or {row["selection_bit"] for row in records} != {"0"}:
        raise AssertionError((key, len(records), collections.Counter(row["selection_bit"] for row in records)))
    if len({row["raw_node"] for row in records}) != 465:
        raise AssertionError((key, "selector reused by multiple frontier paths"))

    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / f"{key}_used_selectors.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    return {
        "configured_paths": len(records),
        "unique_used_selectors": len({row["raw_node"] for row in records}),
        "selection_bits": dict(collections.Counter(row["selection_bit"] for row in records)),
        "explicit_bt_records": sum(row["explicit_in_bt"] == "1" for row in records),
        "node_types": dict(collections.Counter(row["raw_node"].split(".", 1)[0] for row in records)),
        "block_types": dict(collections.Counter(row["node"].split(".", 1)[0] for row in records)),
        "logical_signatures": dict(sorted(collections.Counter(row["logical_signature"] for row in records).items())),
        "one_selector_per_configured_path": True,
        "selector_reused_by_multiple_frontier_paths": False,
    }


def main():
    result = {
        "semantic_evidence": semantic_evidence(),
        "variants": {key: audit_variant(key) for key in ("ce", "pro")},
        "scope": "configured polarity in pinned Mistral model only",
        "application_function_identified": False,
        "hardware_verified": False,
    }
    if result["variants"]["ce"]["logical_signatures"] != result["variants"]["pro"]["logical_signatures"]:
        raise AssertionError("A5/A7 logical selector multisets differ")
    result["cross_variant_logical_signature_multiset_equal"] = True
    (OUT / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
