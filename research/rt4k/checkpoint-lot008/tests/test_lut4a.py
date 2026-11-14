import ctypes,csv,hashlib,json,random,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import export_lut4a as model
class LUT4ATests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();out=Path(cls.tmp.name)/'lut.so'
  subprocess.run(['gcc','-Wall','-Wextra','-Werror','-std=c99','-shared','-fPIC','-O2',str(ROOT/'src/lut4a_model.c'),str(ROOT/'results/functional/fragments.c'),'-o',str(out)],check=True)
  cls.lib=ctypes.CDLL(str(out));cls.lib.rea_lut4a.argtypes=[ctypes.c_uint16]+[ctypes.c_uint8]*4;cls.lib.rea_lut4a.restype=ctypes.c_uint8
  cls.records=json.loads((ROOT/'results/functional/fragments.json').read_text())
  for r in cls.records:
   fn=getattr(cls.lib,r['function']);fn.argtypes=[ctypes.c_uint8]*4;fn.restype=ctypes.c_uint8
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def test_real_fragments_exhaustive(self):
  for r in self.records:
   fn=getattr(self.lib,r['function']);mask=int(r['mask16'],16)
   for v in r['truth_table']:
    args=[v[n] for n in ['a','b','c','ta']];expected=model.shannon(mask,*args)
    self.assertEqual(fn(*args),expected);self.assertEqual(v['y'],expected);self.assertEqual(self.lib.rea_lut4a(mask,*args),expected)
 def test_generic_model_independent_mux_oracle(self):
  rng=random.Random(196004)
  # Asymmetric masks expose input permutations; Shannon tree is independent of C address packing.
  masks=[1<<i for i in range(16)]+[0,65535,0xaaaa,0xcccc,0xf0f0,0xff00]+[rng.randrange(65536) for _ in range(1024)]
  for mask in masks:
   for i in range(16):
    args=[(i>>k)&1 for k in range(4)]
    self.assertEqual(self.lib.rea_lut4a(mask,*args),model.shannon(mask,*args))
 def test_configuration_provenance_and_scope(self):
  for r in self.records:
   self.assertEqual(r['scope'],'INTERNAL_LUT4_A_ONLY');self.assertFalse(r['hardware_verified']);self.assertFalse(r['video_function_identified'])
   for field,proof in r['configuration'].items():
    p=ROOT/proof['file'];self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),proof['sha256'])
    line=p.read_text().splitlines()[proof['line']-1]
    self.assertEqual(line,f"s {r['block']}:{field}.{r['alm']} {proof['value']}")
   for pin in r['inputs']:
    line=(ROOT/pin['route_file']).read_text().splitlines()[pin['route_line']-1]
    self.assertEqual(line.split(';')[0].split(),[pin['upstream_route_source'],pin['physical_input_port']])
 def test_mask_agrees_with_independent_lot001_extraction(self):
  for r in self.records:
   _,x,y=r['block'].split('.');found=False
   with (ROOT/'results'/r['variant']/'logic_settings.csv').open() as f:
    for row in csv.DictReader(f):
     if row['type']=='LAB' and int(row['tile_x'])==int(x) and int(row['tile_y'])==int(y) and int(row['alm'])==r['alm'] and row['field']=='lut_mask':
      self.assertEqual(int(row['raw_hex'],16),int(r['mask64'],16));found=True;break
   self.assertTrue(found)
 def test_exclude_feedback_and_memory_modes(self):
  for typ,mode in [('LAB','F_0'),('LAB','unknown'),('MLAB','E_0')]:
   with self.assertRaises(ValueError):model.mode_pin(typ,mode)
  self.assertEqual(model.mode_pin('LAB','E_0'),'E0');self.assertEqual(model.mode_pin('LAB','D_F'),'D')
if __name__=='__main__':unittest.main(verbosity=2)
