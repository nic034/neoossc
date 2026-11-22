"""Native-only regressions: do not mistake CI job metadata for RTL proof."""
import unittest
from tools.ci_runner_evidence import classify


class StrictEvidenceTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(classify([])['total'], 0)

    def test_failure_without_steps(self):
        r = classify([{'status': 'completed', 'conclusion': 'failure', 'steps': []}])
        self.assertEqual(r['completed_failure'], 1)
        self.assertFalse(r['rtl_executed'])

    def test_success_with_steps_not_rtl(self):
        r = classify([{'status': 'completed', 'conclusion': 'success', 'steps': [{'name': 'run'}]}])
        self.assertEqual(r['jobs_with_steps'], 1)
        self.assertFalse(r['rtl_executed'])

    def test_pending(self):
        self.assertEqual(classify([{'status': 'queued', 'conclusion': None}])['completed_success'], 0)

    def test_cancelled(self):
        self.assertEqual(classify([{'status': 'completed', 'conclusion': 'cancelled'}])['completed_cancelled'], 1)

    def test_skipped(self):
        self.assertEqual(classify([{'status': 'completed', 'conclusion': 'skipped'}])['completed_success'], 0)

    def test_bad_status(self):
        with self.assertRaises(ValueError): classify([{'status': 'unknown'}])

    def test_missing_conclusion(self):
        with self.assertRaises(ValueError): classify([{'status': 'completed'}])

    def test_unfinished_with_conclusion(self):
        with self.assertRaises(ValueError): classify([{'status': 'queued', 'conclusion': 'success'}])

    def test_invalid_steps(self):
        with self.assertRaises(ValueError): classify([{'status': 'completed', 'conclusion': 'success', 'steps': 'run'}])

    def test_invalid_step_member(self):
        with self.assertRaises(ValueError): classify([{'status': 'completed', 'conclusion': 'success', 'steps': ['run']}])

    def test_invalid_jobs(self):
        with self.assertRaises(ValueError): classify({})


if __name__ == '__main__':
    unittest.main()
