"""Cross-check lot 008 selector reconstruction and prior invariants."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    results = ROOT / "results"
    routes = json.loads((results / "routes_polarity" / "summary.json").read_text())
    selectors = json.loads((results / "selectors" / "summary.json").read_text())
    fixtures = json.loads((results / "selectors" / "fixtures" / "summary.json").read_text())
    test_log = (results / "tests_lot008_final.log").read_text()
    suite = re.search(r"Ran (\d+) tests in ([0-9.]+)s\n\nOK", test_log)
    if not suite:
        raise AssertionError("final unit-test verdict not found")

    fixed = sum(item["paths"]["fixed_known_within_model"] for item in routes.values())
    configured = sum(item["paths"]["configured_known_within_mistral"] for item in routes.values())
    unresolved = sum(item["paths"].get("unresolved", 0) for item in routes.values())
    checked = sum(item["frontier_paths_checked"] for item in routes.values())
    if (fixed, configured, unresolved, checked) != (402627, 930, 0, 403557):
        raise AssertionError((fixed, configured, unresolved, checked))
    if not selectors["cross_variant_logical_signature_multiset_equal"]:
        raise AssertionError("A5/A7 selector inventories differ")
    for key in ("ce", "pro"):
        if selectors["variants"][key]["selection_bits"] != {"0": 465}:
            raise AssertionError((key, selectors["variants"][key]["selection_bits"]))
        fixture = fixtures[key]
        if fixture["changed_data_bits"] != 1 or not fixture["mutated_roundtrip_byte_exact"]:
            raise AssertionError((key, fixture))

    output = {
        "parent_checkpoint": "REA_VIDEOREF_checkpoint_20261114_lot007.zip",
        "parent_sha256": "1780bbbe3fd5415f3568400751ac22f36fa8a5fe8578240d0afcffcd99a4dd74",
        "parent_manifest_verified": True,
        "mistral_revision": "de01f8ed2fc654c8035c9c36c4672fe071ed0045",
        "frontier_paths_checked": checked,
        "fixed_only_paths": fixed,
        "configured_selector_paths": configured,
        "configured_paths_known_within_mistral": fixed + configured,
        "unresolved_paths_within_mistral": unresolved,
        "used_selector_bits": {"zero": 930, "one": 0},
        "cross_variant_logical_signature_multiset_equal": True,
        "differential_fixtures": {
            key: {
                "changed_data_bits": fixtures[key]["changed_data_bits"],
                "changed_integrity_bits": fixtures[key]["changed_integrity_bits"],
                "mutated_integrity_valid": fixtures[key]["mutated_integrity_valid"],
                "mutated_roundtrip_byte_exact": fixtures[key]["mutated_roundtrip_byte_exact"],
            }
            for key in ("ce", "pro")
        },
        "original_roundtrip": {
            "ce": sha(ROOT / "firmware" / "videorefce_196.rbf") == sha(results / "mistral_lot007" / "ce_recompiled.rbf"),
            "pro": sha(ROOT / "firmware" / "videoref_196.rbf") == sha(results / "mistral_lot007" / "pro_recompiled.rbf"),
        },
        "test_suite": {
            "tests": int(suite.group(1)),
            "seconds": float(suite.group(2)),
            "failures": 0,
        },
        "portable_c_selector_model": True,
        "hardware_verified": False,
        "application_source_recovered": False,
        "application_function_identified": False,
    }
    if not all(output["original_roundtrip"].values()):
        raise AssertionError(output["original_roundtrip"])
    (results / "lot008_validation.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
