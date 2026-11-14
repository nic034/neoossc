import ctypes,itertools,json,pathlib,subprocess,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import export_routed_lut as exporter

class RoutedTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();lib=pathlib.Path(cls.tmp.name)/'lut.so'
  subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-O2','-shared','-fPIC',str(ROOT/'src/routed_lut.c'),'-o',str(lib)],check=True)
  cls.lib=ctypes.CDLL(str(lib));cls.fn=cls.lib.rea_routed_lut
  cls.fn.argtypes=[ctypes.c_uint16,ctypes.POINTER(ctypes.c_uint8),ctypes.POINTER(ctypes.c_uint8),ctypes.c_uint8,ctypes.POINTER(ctypes.c_uint8)]
  cls.fn.restype=ctypes.c_int
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def evaluate(self,mask,s,p,valid=1):
  result=ctypes.c_uint8(99)
  self.assertEqual(self.fn(mask,(ctypes.c_uint8*4)(*s),(ctypes.c_uint8*4)(*p),valid,ctypes.byref(result)),0)
  return result.value
 def test_real_masks_all_partial_states(self):
  # Resolve unknown inputs into all concrete electrical possibilities, then
  # compare the C abstraction against the set of exact binary outputs.
  for mask in (0xf5f4,0xff6a):
   for states in itertools.product(range(3),repeat=8):
    s,p=states[:4],states[4:]
    choices=[]
    for a,b in zip(s,p):
     av=(0,1) if a==2 else (a,);bv=(0,1) if b==2 else (b,)
     choices.append(set(x^y for x in av for y in bv))
    outputs=set()
    for pins in itertools.product(*choices):
     address=sum(bit*(2**j) for j,bit in enumerate(pins))
     outputs.add((mask//(2**address))%2)
    expected=next(iter(outputs)) if len(outputs)==1 else 2
    self.assertEqual(self.evaluate(mask,s,p),expected)
 def test_mapping_unknown_blocks_claims(self):
  for mask in (0,65535,0xf5f4,0xff6a):
   for s in itertools.product(range(2),repeat=4):
    self.assertEqual(self.evaluate(mask,s,(0,0,0,0),valid=0),2)
 def test_error_inputs(self):
  a=(ctypes.c_uint8*4)(0,0,0,0);out=ctypes.c_uint8(99)
  self.assertEqual(self.fn(0,None,a,1,ctypes.byref(out)),-1)
  self.assertEqual(self.fn(0,a,a,1,None),-1)
  self.assertEqual(self.fn(0,a,a,2,ctypes.byref(out)),-1)
  a[0]=3
  self.assertEqual(self.fn(0,a,a,1,ctypes.byref(out)),-1)
 def test_live_route_binding_matches_saved_evidence(self):
  actual=exporter.export()
  self.assertEqual(actual,json.loads((ROOT/'results/routed_lut/bindings.json').read_text()))
  self.assertEqual(sum(len(r['inputs']) for r in actual),8)
  self.assertTrue(all(not r['mapping_valid'] for r in actual))
if __name__=='__main__':unittest.main()
