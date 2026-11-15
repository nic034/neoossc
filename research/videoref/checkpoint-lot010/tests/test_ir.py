import hashlib,json,sqlite3,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import export_bt_ir as exp
class IRTests(unittest.TestCase):
 def test_ir_export_exact_bt(self):
  for key in ['ce','pro']:
   c=sqlite3.connect('file:'+str(ROOT/'results/ir'/f'{key}.sqlite')+'?mode=ro',uri=True)
   h=hashlib.sha256();n=0
   for l in exp.lines(c,key):h.update(l.encode());n+=1
   orig=ROOT/'results/routing'/f'{key}.bt'
   self.assertEqual(h.hexdigest(),hashlib.sha256(orig.read_bytes()).hexdigest());self.assertEqual(n,orig.read_bytes().count(b'\n'));c.close()
 def test_counts_and_integrity(self):
  expected={'ce':{'mux_selection':438922,'frontier':147144,'fixed_p2p':3395},'pro':{'mux_selection':728103,'frontier':256413,'fixed_p2p':3868}}
  for key,want in expected.items():
   c=sqlite3.connect(ROOT/'results/ir'/f'{key}.sqlite');self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
   self.assertEqual(dict(c.execute('SELECT kind,COUNT(*) FROM edge GROUP BY kind')),want);c.close()
 def test_fixed_and_frontier_provenance(self):
  for key in ['ce','pro']:
   c=sqlite3.connect(ROOT/'results/ir'/f'{key}.sqlite')
   for kind,file in [('frontier',key+'_frontier.txt'),('fixed_p2p',key+'_fixed_p2p.txt')]:
    rows=c.execute('SELECT line,source_name,destination_name,comment FROM named_edge WHERE kind=? ORDER BY line',(kind,))
    with (ROOT/'results/routing'/file).open() as f:
     for i,l in enumerate(f,1):
      line,a,b,comment=next(rows);raw,sep,co=l.rstrip('\n').partition(';');self.assertEqual((line,a,b,comment),(i,*raw.split(),co if sep else ''))
     self.assertIsNone(next(rows,None))
   c.close()
 def test_inference_kept_separate(self):
  for key,want in [('ce',0),('pro',331)]:
   c=sqlite3.connect(ROOT/'results/ir'/f'{key}.sqlite')
   self.assertEqual(c.execute('SELECT COUNT(*) FROM alias').fetchone()[0],want)
   self.assertEqual(c.execute("SELECT COUNT(*) FROM alias WHERE status!='inferred_not_hardware_verified'").fetchone()[0],0)
   self.assertEqual(c.execute('SELECT COUNT(*) FROM edge WHERE src IN(SELECT proposed_node FROM alias) OR dst IN(SELECT proposed_node FROM alias)').fetchone()[0],0)
   meta=dict(c.execute('SELECT key,value FROM metadata'));self.assertEqual(json.loads(meta['behavioral_model_complete']),False);self.assertEqual(json.loads(meta['edges_use_original_names']),True);c.close()
if __name__=='__main__':unittest.main(verbosity=2)
