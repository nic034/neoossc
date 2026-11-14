"""Cross-check lot 007 products and write a machine-readable verdict."""
import hashlib
import json
import re
import sqlite3
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import port_map


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_frontier(key):
    path = ROOT / "results" / "mistral_lot007" / f"{key}_frontier_patched.txt"
    connection = sqlite3.connect(ROOT / "results" / "ir" / f"{key}.sqlite")
    expected = connection.execute(
        "select source_name,destination_name from corrected_named_frontier order by line"
    )
    count = 0
    with path.open() as stream:
        for count, (line, pair) in enumerate(zip(stream, expected), 1):
            nodes = line.split(";", 1)[0].split()
            if len(nodes) < 2 or (nodes[0], nodes[-1]) != pair:
                raise AssertionError((key, count, nodes[:1] + nodes[-1:], pair))
        if stream.readline():
            raise AssertionError((key, "extra output"))
        if expected.fetchone() is not None:
            raise AssertionError((key, "missing output"))
    return count


def validate_oracles():
    checked = 0
    lines = 0
    for die in ("gt75f", "gt150f"):
        path = ROOT / "results" / "port_map_oracle" / f"{die}_p2ri.txt"
        for line in path.read_text().splitlines():
            lines += 1
            if line.startswith("ERROR "):
                raise AssertionError(line)
            fields = line.split()
            if len(fields) != 3:
                continue
            pnode, raw, _ = fields
            parsed = port_map.parse_pnode(pnode)
            if parsed and parsed[0] in ("LAB", "MLAB", "DSP", "M10K"):
                converted = port_map.pnode_to_raw(pnode)
                if converted is not None:
                    if converted != raw:
                        raise AssertionError((pnode, converted, raw))
                    checked += 1
    return lines, checked


def main():
    results = ROOT / "results"
    routing = json.loads((results / "routes_polarity" / "summary.json").read_text())
    oracle_lines, oracle_checked = validate_oracles()
    output = {
        "mistral_revision": "de01f8ed2fc654c8035c9c36c4672fe071ed0045",
        "full_mistral_rebuilt_with_both_patches": True,
        "cmake_available": False,
        "manual_build_fallback_used": True,
        "roundtrip": {},
        "frontier": {},
        "port_oracle_lines": oracle_lines,
        "port_oracle_mappings_checked": oracle_checked,
        "routing_summary": routing,
        "hardware_verified": False,
        "application_source_recovered": False,
    }
    test_log = (results / "tests_lot007_final.log").read_text()
    suite = re.search(r"Ran (\d+) tests in ([0-9.]+)s\n\nOK", test_log)
    if not suite:
        raise AssertionError("final unit-test verdict not found")
    output["test_suite"] = {
        "tests": int(suite.group(1)),
        "seconds": float(suite.group(2)),
        "failures": 0,
    }
    for key, original in (("ce", "videorefce_196.rbf"), ("pro", "videoref_196.rbf")):
        original_sha = sha256(ROOT / "firmware" / original)
        rebuilt_sha = sha256(results / "mistral_lot007" / f"{key}_recompiled.rbf")
        if original_sha != rebuilt_sha:
            raise AssertionError((key, original_sha, rebuilt_sha))
        output["roundtrip"][key] = {"sha256": original_sha, "byte_exact": True}
        output["frontier"][key] = {
            "paths_checked": validate_frontier(key),
            "matches_corrected_named_frontier": True,
        }
    if any("unknown_port" in item["node_classes"] for item in routing.values()):
        raise AssertionError("unknown ports remain")
    output["fixed_known_paths_within_model"] = sum(
        item["paths"]["fixed_known_within_model"] for item in routing.values()
    )
    output["unresolved_paths"] = sum(item["paths"]["unresolved"] for item in routing.values())
    (results / "lot007_validation.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
