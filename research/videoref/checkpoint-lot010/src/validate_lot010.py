"""Checkpoint-level validation for lot 010."""
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate():
    parent = json.loads((ROOT / "results/parent_checkpoint.json").read_text())
    matches_path = ROOT / "results/lut4_homologues/matches.json"
    before = matches_path.read_bytes()
    subprocess.run(["python3", str(ROOT / "src/match_lut_homologues.py")],
                   cwd=ROOT, stdout=subprocess.DEVNULL, check=True)
    if matches_path.read_bytes() != before:
        raise RuntimeError("homologue inventory is not reproducible")
    matches = json.loads(before)
    expected_firmware = {
        "videoref_196.rbf": "438ef1a15f6d7a24ceaec466a835317a50b7d97cc45302332e42919996a8ba8d",
        "videorefce_196.rbf": "6cbfc2814343f9b8fbc7ba3b0a308dff37b366313f54f081c4af076c52b8925a",
        "videorefup.bin": "eacdb5cbe7a37771e7ece18bf8db90dfd738889caef9081af2b33d2c7c2560e5",
    }
    for name, expected in expected_firmware.items():
        if sha(ROOT / "firmware" / name) != expected:
            raise RuntimeError("firmware hash mismatch: " + name)
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run([
            "gcc", "-Wall", "-Wextra", "-Werror", "-std=c99", "-shared", "-fPIC", "-O2",
            str(ROOT / "src/lut4_hypothesis_model.c"), str(ROOT / "src/lut4_equivalence_model.c"),
            "-o", str(Path(temp) / "equivalence.so")
        ], check=True)
    test_log = (ROOT / "results/tests_lot010_final.log").read_text()
    suite = re.search(r"Ran (\d+) tests in ([0-9.]+)s\n\nOK", test_log)
    if suite is None or int(suite.group(1)) != 61:
        raise RuntimeError("full test log is missing or unsuccessful")
    if len(matches["strict_one_to_one_pairs"]) != 11 or len(matches["ambiguous_groups"]) != 2:
        raise RuntimeError("unexpected homologue inventory")
    output = {
        "parent_checkpoint": parent["file"],
        "parent_sha256": parent["sha256"],
        "parent_manifest_verified": parent["manifest_verified"],
        "firmware_hashes_verified": True,
        "inventory_reproducible": True,
        "portable_c_compiles_strictly": True,
        "qualified_records": {key: matches["variants"][key]["qualified_nonconstant_records"] for key in ("ce", "pro")},
        "distinct_signatures": {key: matches["variants"][key]["distinct_signatures"] for key in ("ce", "pro")},
        "common_signature_groups": matches["common_signature_groups"],
        "strict_one_to_one_pairs": len(matches["strict_one_to_one_pairs"]),
        "ambiguous_groups": len(matches["ambiguous_groups"]),
        "pairable_minimum": matches["pairable_minimum_across_common_groups"],
        "mapping_hypothesis_range": [
            min(pair["mask_relation"]["mapping_hypotheses"] for pair in matches["strict_one_to_one_pairs"]),
            max(pair["mask_relation"]["mapping_hypotheses"] for pair in matches["strict_one_to_one_pairs"]),
        ],
        "test_suite": {"tests": int(suite.group(1)), "seconds": float(suite.group(2)), "failures": 0},
        "hardware_verified": False,
        "netlist_equivalence_proven": False,
        "application_source_recovered": False,
        "application_function_identified": False,
    }
    target = ROOT / "results/lot010_validation.json"
    target.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    return output


if __name__ == "__main__":
    print(json.dumps(validate(), indent=2, sort_keys=True))
