import ctypes
import itertools
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import classify_lut4_hypotheses as model


class LUT4HypothesisModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        shared = Path(cls.temp.name) / "lut4_hypothesis.so"
        subprocess.run([
            "gcc", "-Wall", "-Wextra", "-Werror", "-std=c99", "-shared", "-fPIC", "-O2",
            str(ROOT / "src/lut4_hypothesis_model.c"), "-o", str(shared)
        ], check=True)
        cls.lib = ctypes.CDLL(str(shared))
        cls.perm_type = ctypes.c_uint8 * 4
        cls.lib.rea_lut4_eval_hypothesis.argtypes = [ctypes.c_uint16, ctypes.c_uint8, cls.perm_type, ctypes.c_uint8, ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint8)]
        cls.lib.rea_lut4_decode_mask.argtypes = [ctypes.c_uint16, cls.perm_type, ctypes.c_uint8, ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint16)]
        cls.lib.rea_lut4_encode_mask.argtypes = [ctypes.c_uint16, cls.perm_type, ctypes.c_uint8, ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint16)]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def decode_c(self, mask, permutation, input_xor, output_xor):
        result = ctypes.c_uint16(0x5a5a)
        status = self.lib.rea_lut4_decode_mask(mask, self.perm_type(*permutation), input_xor, output_xor, ctypes.byref(result))
        self.assertEqual(status, 0)
        return result.value

    def encode_c(self, mask, permutation, input_xor, output_xor):
        result = ctypes.c_uint16(0x5a5a)
        status = self.lib.rea_lut4_encode_mask(mask, self.perm_type(*permutation), input_xor, output_xor, ctypes.byref(result))
        self.assertEqual(status, 0)
        return result.value

    def test_all_768_hypotheses_against_python_and_roundtrip(self):
        masks = [0x0001, 0x1248, 0xf5f4, 0xff6a]
        for permutation in model.PERMUTATIONS:
            for input_xor in range(16):
                for output_xor in range(2):
                    for mask in masks:
                        decoded = self.decode_c(mask, permutation, input_xor, output_xor)
                        self.assertEqual(decoded, model.transform(mask, permutation, input_xor, output_xor))
                        self.assertEqual(self.encode_c(decoded, permutation, input_xor, output_xor), mask)

    def test_all_65536_masks_roundtrip_for_asymmetric_hypotheses(self):
        hypotheses = [((0, 1, 2, 3), 0, 0), ((3, 0, 2, 1), 9, 1), ((1, 3, 0, 2), 6, 0)]
        for permutation, input_xor, output_xor in hypotheses:
            for mask in range(65536):
                decoded = self.decode_c(mask, permutation, input_xor, output_xor)
                self.assertEqual(self.encode_c(decoded, permutation, input_xor, output_xor), mask)

    def test_eval_exhaustive_vectors(self):
        rng = random.Random(0x196)
        for _ in range(128):
            mask = rng.randrange(65536)
            permutation = model.PERMUTATIONS[rng.randrange(24)]
            input_xor = rng.randrange(16)
            output_xor = rng.randrange(2)
            truth = model.transform(mask, permutation, input_xor, output_xor)
            for logical_input in range(16):
                result = ctypes.c_uint8(0xa5)
                status = self.lib.rea_lut4_eval_hypothesis(mask, logical_input, self.perm_type(*permutation), input_xor, output_xor, ctypes.byref(result))
                self.assertEqual(status, 0)
                self.assertEqual(result.value, (truth >> logical_input) & 1)

    def test_invalid_parameters_do_not_overwrite_outputs(self):
        for permutation, input_xor, output_xor in [((0, 0, 2, 3), 0, 0), ((0, 1, 2, 4), 0, 0), ((0, 1, 2, 3), 16, 0), ((0, 1, 2, 3), 0, 2)]:
            result = ctypes.c_uint16(0x5a5a)
            status = self.lib.rea_lut4_decode_mask(0x1234, self.perm_type(*permutation), input_xor, output_xor, ctypes.byref(result))
            self.assertEqual(status, -1)
            self.assertEqual(result.value, 0x5a5a)
        result8 = ctypes.c_uint8(0xa5)
        self.assertEqual(self.lib.rea_lut4_eval_hypothesis(0x1234, 16, self.perm_type(0, 1, 2, 3), 0, 0, ctypes.byref(result8)), -1)
        self.assertEqual(result8.value, 0xa5)

    def test_invariants_constant_over_complete_orbits(self):
        for mask in [0x0001, 0x1248, 0xf5f4, 0xff6a]:
            baseline = (model.anf_degree(mask), model.essential_input_count(mask), min(mask.bit_count(), 16 - mask.bit_count()))
            values = model.orbit(mask)
            canonical, size = model.canonical(mask)
            self.assertEqual(canonical, min(values))
            self.assertEqual(size, len(values))
            for transformed in values:
                observed = (model.anf_degree(transformed), model.essential_input_count(transformed), min(transformed.bit_count(), 16 - transformed.bit_count()))
                self.assertEqual(observed, baseline)

    def test_catalog_is_reproducible_and_honest(self):
        generated = model.build()
        stored = json.loads((ROOT / "results/lut4_hypotheses/catalog.json").read_text())
        self.assertEqual(generated, stored)
        self.assertEqual(generated["ambiguity_group"]["hypotheses_per_raw_table"], 768)
        self.assertEqual(generated["cross_variant_classes"]["shared"], 60)
        self.assertEqual(generated["cross_variant_classes"]["ce_only"], 6)
        self.assertEqual(generated["cross_variant_classes"]["pro_only"], 18)
        self.assertIn("not prove", generated["limits"][2])
        for record in generated["selected_fragments"]:
            self.assertFalse(record["hardware_function_identified"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
