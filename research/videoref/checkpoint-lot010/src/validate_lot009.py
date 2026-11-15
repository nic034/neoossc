"""Checkpoint-level validation for lot 009."""
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate():
    parent = json.loads((ROOT / "results/parent_checkpoint.json").read_text())
    catalog_path = ROOT / "results/lut4_hypotheses/catalog.json"
    before = catalog_path.read_bytes()
    subprocess.run(["python3", str(ROOT / "src/classify_lut4_hypotheses.py")],
                   cwd=ROOT, stdout=subprocess.DEVNULL, check=True)
    if catalog_path.read_bytes() != before:
        raise RuntimeError("catalog is not reproducible")
    catalog = json.loads(before)
    expected_firmware = {
        "videoref_196.rbf": "438ef1a15f6d7a24ceaec466a835317a50b7d97cc45302332e42919996a8ba8d",
        "videorefce_196.rbf": "6cbfc2814343f9b8fbc7ba3b0a308dff37b366313f54f081c4af076c52b8925a",
        "videorefup.bin": "eacdb5cbe7a37771e7ece18bf8db90dfd738889caef9081af2b33d2c7c2560e5",
    }
    for name, expected in expected_firmware.items():
        if sha(ROOT / "firmware" / name) != expected:
            raise RuntimeError("firmware hash mismatch: " + name)
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", "-std=c99", "-c",
                        str(ROOT / "src/lut4_hypothesis_model.c"), "-o", str(Path(temp) / "model.o")], check=True)
    test_log = (ROOT / "results/tests_lot009_final.log").read_text()
    if "Ran 56 tests" not in test_log or not test_log.rstrip().endswith("OK"):
        raise RuntimeError("full test log is missing or unsuccessful")
    nextpnr = ROOT / "reference/polarity/nextpnr_lab.cc"
    lines = nextpnr.read_text().splitlines()
    if "TODO: check!" not in lines[1060] or "TODO: always inverted" not in lines[1074]:
        raise RuntimeError("pinned nextpnr evidence moved")
    result = {
        "parent_checkpoint": parent["file"],
        "parent_sha256": parent["sha256"],
        "parent_manifest_verified": parent["manifest_verified"],
        "firmware_hashes_verified": True,
        "hypotheses_per_raw_table": catalog["ambiguity_group"]["hypotheses_per_raw_table"],
        "catalog_reproducible": True,
        "portable_c_compiles_strictly": True,
        "catalog": {
            key: {
                "records": value["configured_lut_mask_records"],
                "distinct_low16": value["distinct_low16_raw_tables"],
                "classes": value["equivalence_classes_under_declared_ambiguities"],
            } for key, value in catalog["variants"].items()
        },
        "cross_variant_classes": catalog["cross_variant_classes"],
        "nextpnr_evidence": {
            "sha256": sha(nextpnr),
            "input_polarity_todo_line": 1061,
            "output_polarity_todo_line": 1075,
        },
        "quartus_on_path": shutil.which("quartus_sh") is not None,
        "test_suite": {"tests": 56, "failures": 0},
        "hardware_verified": False,
        "application_source_recovered": False,
        "application_function_identified": False,
    }
    target = ROOT / "results/lot009_validation.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(validate(), indent=2, sort_keys=True))
