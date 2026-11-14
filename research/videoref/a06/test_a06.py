#!/usr/bin/env python3
import ctypes,itertools,json,random,subprocess,sys,tempfile,unittest
from pathlib import Path
import alm_lut_model as model
ROOT=Path(sys.argv.pop(1));A04=Path(sys.argv.pop(1));HERE=Path(__file__).resolve().parent
class AlmTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();t=Path(cls.tmp.name)
  source=(ROOT/'reference/polarity/nextpnr_lab.cc').read_text()
  fn=source.split('bool get_phys_pin_val(')[1].split('\n}\n',1)[0]
  oracle=r'''
#include <cstdint>
#include <cstdlib>
enum {ID_A,ID_B,ID_C,ID_D,ID_E0,ID_E1,ID_F0,ID_F1};
struct IdString {int index;};
#define NPNR_ASSERT_FALSE(x) std::abort()
bool get_phys_pin_val(FUNCTION
}
extern "C" uint64_t oracle_mask(uint32_t t,uint32_t b) {
 uint64_t result=0;
 for(unsigned half=0;half<2;half++)for(int j=0;j<32;j++) {
  auto val=[&](int pin){return unsigned(get_phys_pin_val(false,false,j,{pin}));};
  unsigned index=half ? val(ID_E1)+2*val(ID_D)+4*val(ID_F1)+8*val(ID_B)+16*val(ID_A)
   :val(ID_F0)+2*val(ID_C)+4*val(ID_A)+8*val(ID_E0)+16*val(ID_B);
  result|=uint64_t(((half?b:t)>>index)&1)<<(j+half*32);
 }
 return result;
}
'''.replace('FUNCTION',fn)
  (t/'oracle.cc').write_text(oracle)
  subprocess.run(['g++','-std=c++17','-O2','-shared','-fPIC',str(t/'oracle.cc'),'-o',str(t/'oracle.so')],check=True)
  subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-shared','-fPIC',str(HERE/'alm_lut_model.c'),'-o',str(t/'model.so')],check=True)
  cls.oracle=ctypes.CDLL(str(t/'oracle.so')).oracle_mask;cls.oracle.argtypes=[ctypes.c_uint32]*2;cls.oracle.restype=ctypes.c_uint64
  cls.lib=ctypes.CDLL(str(t/'model.so'));cls.fn=cls.lib.rea_alm_lut_model;cls.fn.argtypes=[ctypes.c_uint64,ctypes.POINTER(ctypes.c_uint8),ctypes.c_uint,ctypes.c_uint];cls.fn.restype=ctypes.c_int
  cls.partial=cls.lib.rea_alm_lut_partial;cls.partial.argtypes=[ctypes.c_uint64,ctypes.POINTER(ctypes.c_uint8),ctypes.c_uint,ctypes.c_uint,ctypes.POINTER(ctypes.c_uint8)];cls.partial.restype=ctypes.c_int
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def evaluate_c(self,mask,pins,tm,bm):
  r=self.fn(mask,(ctypes.c_uint8*10)(*pins),tm,bm);return r&1,(r>>1)&1
 def test_simple_modes_against_original_pin_indexing(self):
  rng=random.Random(196006)
  for _ in range(64):
   t,b=rng.getrandbits(32),rng.getrandbits(32);mask=self.oracle(t,b)
   for pins8 in itertools.product(range(2),repeat=8):
    a,bp,c,d,e0,e1,f0,f1=pins8;pins=pins8+(0,0)
    expected=((t>>(f0+2*c+4*a+8*e0+16*bp))&1,(b>>(e1+2*d+4*f1+8*bp+16*a))&1)
    self.assertEqual(model.evaluate(mask,pins,'E_0','E_1'),expected)
    self.assertEqual(self.evaluate_c(mask,pins,0,0),expected)
 def test_all_modes_and_feedback_inputs(self):
  for mask in (0,2**64-1,0x123456789abcdef0,0xffffffffffeeffef):
   for tm,bm in itertools.product(range(4),repeat=2):
    for pins in itertools.product(range(2),repeat=10):
     self.assertEqual(self.evaluate_c(mask,pins,tm,bm),model.evaluate(mask,pins,model.TOP_MODES[tm],model.BOTTOM_MODES[bm]))
 def test_real_mode_conditional_formula(self):
  # Conditional normalized-mask diagram model, not an electrical truth table.
  mask=0xffffffffffeeffef
  for pins in itertools.product(range(2),repeat=10):
   a,b,c,d,e0,e1,f0,f1,tf,bf=pins
   expected=int(bool(a or b or d or e0 or (not c and not f0)))
   self.assertEqual(model.evaluate(mask,pins,'D_E','C_E')[0],expected)
 def test_register_reference_disagreement_remains(self):
  cell=json.loads(A04.read_text())['cell']
  self.assertEqual(model.register_hypotheses(cell),{'nextpnr':'ALM_comb_output','schematic':'EF_input'})
 def test_unknown_pins_are_not_tied_to_zero(self):
  rng=random.Random(196061)
  for _ in range(512):
   mask=rng.getrandbits(64);tm=rng.randrange(4);bm=rng.randrange(4)
   pins=tuple(rng.choice((0,1,None)) for _ in range(10));out=(ctypes.c_uint8*2)()
   self.assertEqual(self.partial(mask,(ctypes.c_uint8*10)(*[2 if v is None else v for v in pins]),tm,bm,out),0)
   expected=model.partial_evaluate(mask,pins,model.TOP_MODES[tm],model.BOTTOM_MODES[bm])
   self.assertEqual(tuple(None if x==2 else x for x in out),expected)
  pins=[None]*10;pins[2]=pins[6]=0
  self.assertEqual(model.partial_evaluate(0xffffffffffeeffef,pins,'D_E','C_E')[0],1)
  pins[2]=1
  self.assertIsNone(model.partial_evaluate(0xffffffffffeeffef,pins,'D_E','C_E')[0])
 def test_invalid_inputs(self):
  with self.assertRaises(ValueError):model.evaluate(-1,(0,)*10,'E_0','E_1')
  self.assertEqual(self.fn(0,None,0,0),-1)
  self.assertEqual(self.fn(0,(ctypes.c_uint8*10)(*([0]*9+[2])),0,0),-1)
  self.assertEqual(self.fn(0,(ctypes.c_uint8*10)(*([0]*10)),4,0),-1)
if __name__=='__main__':unittest.main(verbosity=2)
