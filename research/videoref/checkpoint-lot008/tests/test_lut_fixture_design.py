import itertools, pathlib, sys, unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'src'))
import lut_fixture_design as d

class FixtureDesignTests(unittest.TestCase):
    def test_identity_all_tables(self):
        for mask in range(65536):
            self.assertEqual(d.transform(mask,(0,1,2,3),0,0),mask)
    def test_hypothesis_recovery_and_symmetry(self):
        masks=[0x6996,0x8e2d,0x4b17, 0xaaaa]
        truth=((2,0,3,1),5,1)
        obs=[(m,d.transform(m,*truth)) for m in masks]
        self.assertIn(truth,d.candidates(obs))
        self.assertGreater(len(d.candidates(obs[:1])),1)
        self.assertEqual(d.candidates(obs),[truth])
    def test_all_hypotheses_have_distinct_signatures(self):
        masks=[0x6996,0x8e2d,0x4b17,0xaaaa]
        signatures={tuple(d.transform(m,*h) for m in masks) for h in d.hypotheses()}
        self.assertEqual(len(signatures),768)
    def test_transform_against_bitwise_oracle(self):
        for perm in itertools.permutations(range(4)):
            for inv in range(16):
                for out in range(2):
                    mask=0x8e2d
                    raw=d.transform(mask,perm,inv,out)
                    for x in range(16):
                        logical=sum(((((x>>j)&1)^((inv>>j)&1))<<perm[j]) for j in range(4))
                        self.assertEqual((raw>>x)&1,((mask>>logical)&1)^out)
    def test_bad_inputs(self):
        for args in [(-1,(0,1,2,3),0,0),(0,(0,0,2,3),0,0),(0,(0,1,2,3),16,0),(0,(0,1,2,3),0,2)]:
            with self.assertRaises(ValueError): d.transform(*args)
if __name__=='__main__': unittest.main()
