import ctypes
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import match_lut_homologues as matcher


class LUT4HomologueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        shared = Path(cls.temp.name) / "equivalence.so"
        subprocess.run([
            "gcc", "-Wall", "-Wextra", "-Werror", "-std=c99", "-shared", "-fPIC", "-O2",
            str(ROOT / "src/lut4_hypothesis_model.c"), str(ROOT / "src/lut4_equivalence_model.c"),
            "-o", str(shared)
        ], check=True)
        cls.lib = ctypes.CDLL(str(shared))
        cls.lib.rea_lut4_mapping_count.argtypes = [ctypes.c_uint16, ctypes.c_uint16, ctypes.POINTER(ctypes.c_uint16)]
        cls.lib.rea_lut4_mapping_count.restype = ctypes.c_int

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def mapping_count_c(self, source, target):
        result = ctypes.c_uint16(0xa5a5)
        self.assertEqual(self.lib.rea_lut4_mapping_count(source, target, ctypes.byref(result)), 0)
        return result.value

    def test_reproducible_inventory_and_expected_counts(self):
        generated = matcher.build()
        stored = json.loads((ROOT / "results/lut4_homologues/matches.json").read_text())
        self.assertEqual(generated, stored)
        self.assertEqual(generated["variants"]["ce"]["qualified_nonconstant_records"], 575)
        self.assertEqual(generated["variants"]["pro"]["qualified_nonconstant_records"], 988)
        self.assertEqual(generated["common_signature_groups"], 13)
        self.assertEqual(len(generated["strict_one_to_one_pairs"]), 11)
        self.assertEqual(len(generated["ambiguous_groups"]), 2)
        self.assertEqual(generated["pairable_minimum_across_common_groups"], 14)

    def test_every_strict_pair_has_complete_verifiable_provenance(self):
        result = matcher.build()
        for pair in result["strict_one_to_one_pairs"]:
            self.assertFalse(pair["hardware_equivalence_proven"])
            self.assertFalse(pair["common_original_rtl_proven"])
            self.assertEqual(pair["ce"]["signature"], pair["pro"]["signature"])
            for record in (pair["ce"], pair["pro"]):
                proofs = list(record["configuration_provenance"].values()) + record["input_frontier"] + [record["output_frontier"]]
                for proof in proofs:
                    path = ROOT / proof["file"]
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), proof["sha256"])
                    line = path.read_text().splitlines()[proof["line"] - 1]
                    fields = line.split(";", 1)[0].split()
                    if "target" in proof:
                        self.assertEqual(fields, ["s", proof["target"], proof["value"]])
                    else:
                        self.assertEqual(fields, [proof["source"], proof["destination"]])

    def test_c_mapping_counter_matches_python_for_all_pairs(self):
        result = matcher.build()
        for pair in result["strict_one_to_one_pairs"]:
            source = int(pair["ce"]["raw_low16"], 16)
            target = int(pair["pro"]["raw_low16"], 16)
            self.assertEqual(self.mapping_count_c(source, target), pair["mask_relation"]["mapping_hypotheses"])
            self.assertGreater(pair["mask_relation"]["mapping_hypotheses"], 0)
        self.assertEqual(self.mapping_count_c(0x0001, 0x0003), 0)

    def test_ambiguity_is_not_silently_paired(self):
        result = matcher.build()
        for group in result["ambiguous_groups"]:
            self.assertTrue(len(group["ce"]) != 1 or len(group["pro"]) != 1)
            self.assertEqual(group["qualification"], "ambiguous_structural_group_no_pair_selected")

    def test_null_output_is_rejected_without_crash(self):
        self.assertEqual(self.lib.rea_lut4_mapping_count(0x1234, 0x1234, None), -1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
