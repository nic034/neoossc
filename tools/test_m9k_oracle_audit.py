#!/usr/bin/env python3
"""Negative synthetic tests; no firmware bytes and no hardware required."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from m9k_oracle_audit import audit


class AuditGates(unittest.TestCase):
    def test_empty(self):
        result = audit({"candidates": []})
        self.assertEqual(result["status"], "NOT_QUALIFIED")
        self.assertFalse(result["FW112_BOOTED"])
        self.assertFalse(result["flash_permission"])

    def test_duplicate_region_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / "candidate.bin"
            candidate.write_bytes(b"")
            item = {"region": "0x12000", "path": str(candidate)}
            with self.assertRaisesRegex(ValueError, "duplicate"):
                audit({"candidates": [item, item]})

    def test_nonindependent_sources_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / "synthetic.bin"
            candidate.write_bytes(bytes(8192))  # Synthetic test fixture, NOT firmware.
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
            base = {"region": "0x12000", "path": str(candidate), "sha256": digest}
            for source, independent in [
                ("http://source.example/file", "https://other.example/file"),
                ("https://source.example/a", "https://source.example/b"),
                ("https://user:pass@source.example/a", "https://other.example/b"),
                ("not-a-url", "https://other.example/b"),
                ("https://[broken/a", "https://other.example/b"),
            ]:
                result = audit({"candidates": [{**base, "source_url": source,
                                                "independent_oracle_url": independent}]})
                self.assertFalse(result["candidates"][0]["eligible_for_manual_review"])
                self.assertFalse(result["candidates"][0]["authenticated"])
                self.assertFalse(result["flash_permission"])

    def test_invalid_manifest_shape(self):
        for manifest in [None, [], "bad", {"candidates": [None]},
                         {"candidates": ["bad"]}, {"candidates": {}}]:
            with self.assertRaises(ValueError):
                audit(manifest)

    def test_invalid_candidate_path_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            for value in [None, 123, "", [], root, str(Path(root) / "missing.bin")]:
                item = {"region": "0x12000", "path": value}
                with self.subTest(path=value):
                    with self.assertRaisesRegex(ValueError, "candidate path"):
                        audit({"candidates": [item]})

    def test_symlink_candidate_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "target.bin"
            target.write_bytes(bytes(8192))  # Synthetic fixture, not firmware.
            link = Path(root) / "link.bin"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "non-symlink"):
                audit({"candidates": [{"region": "0x12000", "path": str(link)}]})

    def test_nonhex_digest_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / "synthetic.bin"
            candidate.write_bytes(bytes(8192))
            result = audit({"candidates": [{
                "region": "0x12000", "path": str(candidate),
                "sha256": "z" * 64,
                "source_url": "https://source.example/a",
                "independent_oracle_url": "https://other.example/b",
            }]})
            self.assertFalse(result["candidates"][0]["eligible_for_manual_review"])
            self.assertFalse(result["flash_permission"])

    def test_nonstring_digest_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / "synthetic.bin"
            candidate.write_bytes(bytes(8192))
            for digest in [None, 123, ["not", "a", "digest"]]:
                result = audit({"candidates": [{
                    "region": "0x12000", "path": str(candidate),
                    "sha256": digest, "source_url": "https://source.example/a",
                    "independent_oracle_url": "https://other.example/b",
                }]})
                self.assertFalse(result["candidates"][0]["eligible_for_manual_review"])
                self.assertFalse(result["flash_permission"])

    def test_independent_metadata_is_not_authentication(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / "synthetic.bin"
            candidate.write_bytes(bytes(8192))  # NOT authentic OSSC CPU data.
            result = audit({"candidates": [{
                "region": "0x14000", "path": str(candidate),
                "sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                "source_url": "https://source.example/a",
                "independent_oracle_url": "https://other.example/b",
            }]})
            self.assertTrue(result["candidates"][0]["eligible_for_manual_review"])
            self.assertFalse(result["candidates"][0]["authenticated"])
            self.assertFalse(result["flash_permission"])


    def test_unknown_region_rejected(self):
        with self.assertRaisesRegex(ValueError, "unknown CPU M9K region"):
            audit({"candidates": [{"region": "0x16000", "path": "/does/not/matter"}]})

    def test_wrong_size_is_never_eligible(self):
        with tempfile.TemporaryDirectory() as root:
            candidate = Path(root) / "synthetic_wrong_size.bin"
            candidate.write_bytes(bytes(8191))  # Synthetic fixture, never firmware.
            result = audit({"candidates": [{
                "region": "0x12000", "path": str(candidate),
                "sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
                "source_url": "https://source.example/a",
                "independent_oracle_url": "https://other.example/b",
            }]})
            self.assertEqual(result["candidates"][0]["bytes"], 8191)
            self.assertFalse(result["candidates"][0]["eligible_for_manual_review"])
            self.assertFalse(result["candidates"][0]["authenticated"])
            self.assertFalse(result["flash_permission"])

if __name__ == "__main__":
    unittest.main()
