#!/usr/bin/env python3
import ctypes,json,random,re,subprocess,sys,tempfile,unittest
from pathlib import Path
import mlab_mask_codec as m
ROOT=Path(sys.argv.pop(1));A04=Path(sys.argv.pop(1))
HERE=Path(__file__).resolve().parent
class CodecTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();t=Path(cls.tmp.name)
  source=(ROOT/'reference/polarity/nextpnr_lab.cc').read_text()
  array=re.search(r'static const std::array<int, 64> mlab_permute = \{.*?\};',source,re.S)[0]
  function=source.split('uint64_t permute_mlab_init(uint64_t orig)')[1].split('\n}\n',1)[0]
  (t/'oracle.cc').write_text('#include <array>\n#include <cstdint>\n'+array+'\nuint64_t permute_mlab_init(uint64_t orig)'+function+'\n}\nextern "C" uint64_t oracle(uint64_t v){return permute_mlab_init(v);}\n')
  subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-shared','-fPIC',str(t/'oracle.cc'),'-o',str(t/'oracle.so')],check=True)
  subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-O2','-shared','-fPIC',str(HERE/'mlab_mask_codec.c'),'-o',str(t/'model.so')],check=True)
  cls.oracle=ctypes.CDLL(str(t/'oracle.so')).oracle;cls.oracle.argtypes=[ctypes.c_uint64];cls.oracle.restype=ctypes.c_uint64
  cls.lib=ctypes.CDLL(str(t/'model.so'))
  for name in ('rea_mlab_encode_writer_mask','rea_mlab_decode_writer_mask'):
   fn=getattr(cls.lib,name);fn.argtypes=[ctypes.c_uint64];fn.restype=ctypes.c_uint64
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_bijective_basis_against_original_cpp(self):
  self.assertEqual(sorted(m.PERM),list(range(64)))
  for i in range(64):
   logical=(1<<i)^m.MASK64;raw=self.oracle(1<<i)
   self.assertEqual(m.encode(logical),raw)
   self.assertEqual(m.decode(raw),logical)
 def test_random_roundtrip_and_c_equivalence(self):
  rng=random.Random(196005)
  for v in [0,m.MASK64,0x504]+[rng.getrandbits(64) for _ in range(4096)]:
   raw=self.oracle(v^m.MASK64)
   self.assertEqual(m.encode(v),raw);self.assertEqual(m.decode(raw),v)
   self.assertEqual(self.lib.rea_mlab_encode_writer_mask(v),raw)
   self.assertEqual(self.lib.rea_mlab_decode_writer_mask(raw),v)
 def test_real_control_cell_mode_remains_blocked(self):
  cell=json.loads(A04.read_text())['cell'];raw=int(cell['lut_mask']['raw'],16)
  normalized=m.decode(raw)
  self.assertEqual(raw,0x504);self.assertEqual(normalized,0xffffffffffeeffef)
  self.assertEqual(m.encode(normalized),raw)
  self.assertFalse(m.supported_lut5_mode(cell))
 def test_invalid_inputs(self):
  for v in (-1,1<<64,True,'504',None):
   with self.assertRaises(ValueError):m.decode(v)
   with self.assertRaises(ValueError):m.encode(v)
if __name__=='__main__':unittest.main(verbosity=2)
