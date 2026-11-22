import unittest
from ci_runner_evidence import classify

class EvidenceTests(unittest.TestCase):
    def test_zero_step_failure_is_not_rtl(self):
        result = classify([{'status':'completed','conclusion':'failure','steps':[]}])
        self.assertEqual(result['jobs_with_steps'], 0)
        self.assertFalse(result['rtl_executed'])

    def test_queued_null_steps(self):
        self.assertEqual(classify([{'status':'queued','steps':None}])['completed_failure'], 0)

    def test_success_is_not_proof_of_rtl(self):
        result = classify([{'status':'completed','conclusion':'success','steps':[{'name':'checkout'}]}])
        self.assertEqual(result['jobs_with_steps'], 1)
        self.assertFalse(result['rtl_executed'])

    def test_reject_bad_input(self):
        for value in (None, {}, [None], [{'steps':'not a list'}]):
            with self.assertRaises(ValueError):
                classify(value)

if __name__ == '__main__':
    unittest.main()
