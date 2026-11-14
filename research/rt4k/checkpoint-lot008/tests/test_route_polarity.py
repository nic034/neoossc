import csv,ctypes,json,random,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import route_polarity as p
class RoutePolarityTests(unittest.TestCase):
 def test_driver_tables_agree(self):
  types,tt=p.load_models();self.assertEqual(len(types),76)
  self.assertEqual(types['gin_labcell_a'],1);self.assertEqual(types['gout_labcell_a'],0)
  self.assertTrue(all(types[k]==tt[k]['invert'] for k in types))
 def test_mapping_and_unknown_rules(self):
  self.assertEqual(p.raw_for('LAB.046.022.2:FFT1L',{}),'LD.046.022.0004')
  self.assertEqual(p.raw_for('LAB.046.022.9:D',{}),'GOUT.046.022.0077')
  self.assertEqual(p.raw_for('DSP.016.001.0:DATAIN.0',{}),'GOUT.016.002.0000')
  self.assertEqual(p.raw_for('M10K.005.004:DATAAIN.19',{}),'GOUT.005.004.0066')
  self.assertIsNone(p.raw_for('DSP.020.030:UNMAPPED',{}))
  self.assertEqual(p.classify('WM.000.000.0000',{}, {},{})[:2],('fixed',0))
  self.assertEqual(p.classify('X',{}, {'X':1},{})[:2],('programmable_configured',1))
  self.assertIsNone(p.classify('X',{}, {},{})[1])
 def test_cycles_missing_and_parity_guard(self):
  self.assertEqual(p.trace({'b':'a','c':'b'},'a','c'),(['a','b','c'],None))
  self.assertEqual(p.trace({'b':'c','c':'b'},'a','b')[1],'cycle')
  self.assertEqual(p.trace({},'a','b')[1],'missing_predecessor')
  self.assertIsNone(p.fixed_parity([1,None,1]));self.assertEqual(p.fixed_parity([1,0,1]),0)
  with self.assertRaises(ValueError):p.fixed_parity([2])
 def test_all_frontier_rows_and_conservative_status(self):
  expected={'ce':(146679,465,0,24322),'pro':(255948,465,0,33822)}
  for key,(known,configured,unknown,odd) in expected.items():
   counts={'fixed_known_within_model':0,'configured_known_within_mistral':0,'unresolved':0,'odd':0}
   with (ROOT/'results/routes_polarity'/f'{key}_paths.csv').open() as f,(ROOT/'results/routing'/f'{key}_frontier.txt').open() as orig:
    for i,row in enumerate(csv.DictReader(f),1):
     a,b=next(orig).split(';')[0].split();self.assertEqual((row['source'],row['destination'],int(row['frontier_line'])),(a,b,i));counts[row['status']]+=1
     if row['status']=='fixed_known_within_model':
      self.assertEqual((row['programmable_nodes'],row['unknown_nodes']),('0','0'));self.assertIn(row['fixed_parity'],('0','1'));counts['odd']+=row['fixed_parity']=='1'
     elif row['status']=='configured_known_within_mistral':
      self.assertEqual((row['programmable_nodes'],row['unknown_nodes']),('1','0'));self.assertIn(row['fixed_parity'],('0','1'));counts['odd']+=row['fixed_parity']=='1'
     else:self.assertEqual(row['fixed_parity'],'');self.assertGreater(int(row['unknown_nodes']),0)
    self.assertEqual(next(orig,None),None)
   self.assertEqual(counts,{'fixed_known_within_model':known,'configured_known_within_mistral':configured,'unresolved':unknown,'odd':odd})
 def test_path_samples_against_original_micro_edges(self):
  rng=random.Random(196006)
  for key,count in [('ce',147144),('pro',256413)]:
   pred={}
   with (ROOT/'results/routing'/f'{key}.bt').open() as f:
    for l in f:
     if l.startswith('r '):
      _,a,b=l.split(';')[0].split();pred[b]=a
   with (ROOT/'results/routes_polarity'/f'{key}_nodes.csv').open() as f:
    states={r['node']:r['fixed_invert'] for r in csv.DictReader(f)}
   indices=set(rng.sample(range(1,count+1),500))|set(range(1,101))
   with (ROOT/'results/routes_polarity'/f'{key}_paths.csv').open() as f:
    for i,row in enumerate(csv.DictReader(f),1):
     if i not in indices:continue
     cur=row['destination'];seen=set();chain=[]
     while cur!=row['resolved_source']:
      self.assertNotIn(cur,seen);seen.add(cur);chain.append(cur);cur=pred[cur]
     self.assertEqual(len(chain)+1,int(row['node_count']))
     values=[states[n] for n in chain]
     expected='' if '' in values else str(sum(int(v) for v in values)%2)
     self.assertEqual(row['fixed_parity'],expected)
 def test_c_examples_and_unknown_propagation(self):
  with tempfile.TemporaryDirectory() as td:
   lib=Path(td)/'route.so';subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-O2','-shared','-fPIC',str(ROOT/'src/route_fixed_model.c'),str(ROOT/'results/routes_polarity/fixed_routes.c'),'-o',str(lib)],check=True)
   c=ctypes.CDLL(str(lib));fn=c.rea_route_fixed;fn.argtypes=[ctypes.c_uint8,ctypes.POINTER(ctypes.c_int8),ctypes.c_size_t,ctypes.POINTER(ctypes.c_uint8)]
   for key in ['ce','pro']:
    examples=json.loads((ROOT/'results/routes_polarity'/f'{key}_examples.json').read_text());self.assertEqual({e['parity'] for e in examples},{0,1})
    for i,ex in enumerate(examples):
     specialized=getattr(c,f'rea_{key}_fixed_route_{i}');specialized.argtypes=[ctypes.c_uint8];specialized.restype=ctypes.c_uint8
     stages=[n['invert'] for n in ex['nodes'][1:]];self.assertTrue(all(s in (0,1) for s in stages));buf=(ctypes.c_int8*len(stages))(*stages)
     for x in [0,1]:
      expected=bool(x)
      for invert in stages:
       if invert:expected=not expected
      out=ctypes.c_uint8(99);self.assertEqual(fn(x,buf,len(stages),ctypes.byref(out)),0);self.assertEqual(out.value,int(expected));self.assertEqual(specialized(x),int(expected))
   out=ctypes.c_uint8(99);buf=(ctypes.c_int8*3)(1,-1,1);self.assertEqual(fn(0,buf,3,ctypes.byref(out)),1);self.assertEqual(out.value,99)
   buf=(ctypes.c_int8*1)(2);self.assertEqual(fn(0,buf,1,ctypes.byref(out)),2);self.assertEqual(out.value,99)
if __name__=='__main__':unittest.main(verbosity=2)
