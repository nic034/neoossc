#!/usr/bin/env python3
"""Standard-library guard against malformed capture CI workflow structure."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / '.github/workflows/capture-native-regression.yml'

class CaptureWorkflowTests(unittest.TestCase):
    def test_required_steps_present_once(self):
        data = WORKFLOW.read_text(encoding='utf-8')
        for name in ('Record provenance', 'Compile and run synthetic capture regression',
                     'Run M9K synthetic negative tests', 'Run OSSC HEX synthetic regression',
                     'Preserve evidence'):
            self.assertEqual(data.count('      - name: ' + name + '\n'), 1, name)

    def test_hex_test_result_is_complete(self):
        data = WORKFLOW.read_text(encoding='utf-8')
        self.assertIn("grep -q '^OK$' validation/native_capture_ci/hex_synthetic_tests.txt", data)
        self.assertNotIn("grep -q '^OK\n", data)

    def test_hex_count_matches_boundary_regression(self):
        data = WORKFLOW.read_text(encoding='utf-8')
        self.assertIn("grep -q 'Ran 8 tests' validation/native_capture_ci/hex_synthetic_tests.txt", data)

    def test_artifact_upload_single_and_unconditional(self):
        data = WORKFLOW.read_text(encoding='utf-8')
        self.assertEqual(data.count('uses: actions/upload-artifact@v4'), 1)
        self.assertIn('      - name: Preserve evidence\n        if: always()\n', data)

if __name__ == '__main__':
    unittest.main()
