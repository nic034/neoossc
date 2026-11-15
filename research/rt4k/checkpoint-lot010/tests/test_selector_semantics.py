import ctypes
import csv
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import audit_selector_semantics as audit


class SelectorSemanticsTests(unittest.TestCase):
    def test_source_contracts(self):
        evidence = audit.semantic_evidence()
        self.assertTrue(all(evidence["checks"].values()))
        self.assertIn("bit 1 means active", evidence["conclusion"])
        self.assertFalse(evidence["hardware_verified"])

    def test_used_selector_inventory(self):
        summary = json.loads((ROOT / "results/selectors/summary.json").read_text())
        self.assertTrue(summary["cross_variant_logical_signature_multiset_equal"])
        for key in ("ce", "pro"):
            variant = summary["variants"][key]
            self.assertEqual(variant["configured_paths"], 465)
            self.assertEqual(variant["unique_used_selectors"], 465)
            self.assertEqual(variant["selection_bits"], {"0": 465})
            self.assertEqual(variant["node_types"], {"DCMUX": 211, "GOUT": 254})
            self.assertEqual(variant["block_types"], {"CTRL": 2, "GPIO": 310, "HMC": 153})
            self.assertTrue(variant["one_selector_per_configured_path"])
            with (ROOT / f"results/selectors/{key}_used_selectors.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 465)
            self.assertEqual(len({row["raw_node"] for row in rows}), 465)

    def test_portable_c_model_exhaustive(self):
        with tempfile.TemporaryDirectory() as directory:
            library = pathlib.Path(directory) / "selector.so"
            subprocess.run([
                "gcc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-O2",
                "-shared", "-fPIC", str(ROOT / "src/selector_model.c"), "-o", str(library)
            ], check=True)
            function = ctypes.CDLL(str(library)).rea_selector_transfer
            function.argtypes = [ctypes.c_uint8, ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint8)]
            for value in (0, 1):
                for selector in (0, 1):
                    output = ctypes.c_uint8(99)
                    self.assertEqual(function(value, selector, ctypes.byref(output)), 0)
                    self.assertEqual(output.value, value ^ selector)
            for value, selector in ((2, 0), (0, 2)):
                output = ctypes.c_uint8(99)
                self.assertEqual(function(value, selector, ctypes.byref(output)), -1)
                self.assertEqual(output.value, 99)
            self.assertEqual(function(0, 0, None), -1)

    def test_differential_mistral_fixtures(self):
        summary = json.loads((ROOT / "results/selectors/fixtures/summary.json").read_text())
        self.assertFalse(summary["hardware_verified"])
        for key in ("ce", "pro"):
            fixture = summary[key]
            self.assertEqual(fixture["original_selection_bit"], 0)
            self.assertEqual(fixture["mutated_selection_bit"], 1)
            self.assertEqual(fixture["changed_data_bits"], 1)
            self.assertGreater(fixture["changed_integrity_bits"], 0)
            self.assertEqual(fixture["changed_flat_data_bit"], fixture["expected_flat_data_bit"])
            self.assertTrue(fixture["mutated_integrity_valid"])
            self.assertTrue(fixture["decompiler_emits_active_record"])
            self.assertTrue(fixture["mutated_roundtrip_byte_exact"])
            self.assertFalse(fixture["hardware_loaded"])


if __name__ == "__main__":
    unittest.main()
