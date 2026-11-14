import csv,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import analyze_routing as a
class RoutingTests(unittest.TestCase):
 def test_byte_exact_roundtrip(self):
  for key,name in [('ce','videorefce_196.rbf'),('pro','videoref_196.rbf')]:
   orig=(ROOT/'firmware'/name).read_bytes()
   for kind in ['cycle','recompiled']:self.assertEqual(orig,(a.OUT/(key+'_'+kind+'.rbf')).read_bytes(),(key,kind))
 def test_lut_agreement(self):
  for key,want in [('ce',29080),('pro',56480)]:self.assertEqual(a.bt_stats(key)['lut_masks_compared_with_lot001'],want)
 def test_graph_regression(self):
  for key,n,unmapped in [('ce',147144,12),('pro',256413,331)]:
   edges=list(a.edge_rows(key));self.assertEqual(len(edges),n);self.assertEqual(len(set(edges)),n)
   nodes={v for edge in edges for v in edge};self.assertEqual(sum(':' not in v for v in nodes),unmapped)
   with (a.OUT/(key+'_edges.csv')).open() as f:self.assertEqual([tuple(row.values()) for row in csv.DictReader(f)],edges)
if __name__=='__main__':unittest.main(verbosity=2)
