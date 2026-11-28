"""Safety checks for v0.22 offline installer."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('v22_apply',PACKAGE/'apply_v22.py')
apply_v22=importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_v22)


def prepare_checkout(root):
    (root/'validation'/'m9k_v19').mkdir(parents=True)
    (root/'validation'/'m9k_v19'/'candidate_results.json').write_text('[]')
    (root/'docs').mkdir(exist_ok=True)
    (root/'AGENTS.md').write_text('Nicolas effectue lui-même les commits', encoding='utf-8')
    (root/'docs'/'ROADMAP_BANC_OSSC_18_FW112.md').write_text(
        "# Plan d'action actif — démonstration\n0x14000\n", encoding='utf-8')


class InstallerTests(unittest.TestCase):
    def test_dry_run_does_not_copy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);prepare_checkout(root)
            before=(root/'docs'/'ROADMAP_BANC_OSSC_18_FW112.md').read_bytes()
            log=apply_v22.install(root,apply=False)
            self.assertTrue(any(x.startswith('INSTALL') for x in log))
            self.assertFalse((root/'research'/'ep4ce15_m9k'/'rank_interleave.py').exists())
            self.assertEqual(before,(root/'docs'/'ROADMAP_BANC_OSSC_18_FW112.md').read_bytes())

    def test_apply_and_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);prepare_checkout(root)
            apply_v22.install(root,apply=True)
            installed=root/'research'/'ep4ce15_m9k'/'rank_interleave.py'
            self.assertEqual(installed.read_bytes(),(PACKAGE/'research'/'ep4ce15_m9k'/'rank_interleave.py').read_bytes())
            before=(root/'docs'/'ROADMAP_BANC_OSSC_18_FW112.md').read_bytes()
            again=apply_v22.install(root,apply=True)
            self.assertTrue(all(s.startswith('ALREADY') for s in again))
            self.assertEqual(before,(root/'docs'/'ROADMAP_BANC_OSSC_18_FW112.md').read_bytes())

    def test_existing_changed_script_refused_before_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);prepare_checkout(root)
            dest=root/'research'/'ep4ce15_m9k'/'rank_interleave.py'
            dest.parent.mkdir(parents=True)
            dest.write_text('owner custom code')
            with self.assertRaisesRegex(ValueError,'overwrite'):
                apply_v22.install(root,apply=True)
            self.assertFalse((root/'research'/'ep4ce15_m9k'/'solve_missing.py').exists())

    def test_invalid_checkout_or_policy_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(ValueError,'not a NeoOSSC'):
                apply_v22.install(root,apply=True)
            prepare_checkout(root)
            (root/'AGENTS.md').write_text('owner only')
            with self.assertRaisesRegex(ValueError,'policy'):
                apply_v22.install(root,apply=True)

if __name__=='__main__': unittest.main(verbosity=2)
