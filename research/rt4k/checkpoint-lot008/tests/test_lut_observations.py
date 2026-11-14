import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'src'))
import lut_observations as o
from lut_fixture_design import transform
class ObservationTests(unittest.TestCase):
 def test_synthetic_full_and_partial(self):
  h=((2,0,3,1),5,1)
  rows=[dict(fixture=i,raw_mask=f'{transform(m,*h):04x}',provenance='synthetic') for i,m in enumerate(o.TABLES)]
  result=o.analyze(dict(common_mapping_confirmed=True,observations=rows))
  self.assertEqual(result['status'],'unique_in_model')
  self.assertEqual(result['candidates'][0],dict(permutation=list(h[0]),input_inversion=5,output_inversion=1))
  self.assertEqual(o.analyze(dict(common_mapping_confirmed=True,observations=rows[:1]))['status'],'ambiguous')
 def test_inconsistent(self):
  rows=[dict(fixture=i,raw_mask='0000',provenance='synthetic') for i in range(4)]
  self.assertEqual(o.analyze(dict(common_mapping_confirmed=True,observations=rows))['status'],'inconsistent')
 def test_invalid_inputs(self):
  for data in [{}, {'common_mapping_confirmed':True,'observations':[]}, {'common_mapping_confirmed':True,'observations':[{'fixture':0,'raw_mask':'xyz0','provenance':'x'}]}, {'common_mapping_confirmed':True,'observations':[{'fixture':0,'raw_mask':'0000','provenance':''}]}]:
   with self.assertRaises(ValueError):o.analyze(data)
 def test_fixture_sources(self):
  text=(pathlib.Path(__file__).resolve().parents[1]/'fixtures/lut4/lut_fixture.v').read_text()
  for mask in o.TABLES:self.assertIn(f"16'h{mask:04x}",text)
if __name__=='__main__':unittest.main()
