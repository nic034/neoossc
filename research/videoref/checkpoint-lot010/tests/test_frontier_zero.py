import csv,difflib,subprocess,tempfile,unittest,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def blocks():
 s=(ROOT/'reference/cv-rmux.cc').read_text();start=s.index('std::vector<std::pair<mistral::CycloneV::rnode_index, mistral::CycloneV::rnode_index>> mistral::CycloneV::route_frontier_links()');end=s.index('std::vector<std::pair<mistral::CycloneV::pnode_coords,',start)
 original=s[start:end];patched=original.replace('while(s && mode[s] != 1)','while(mode[s] != 1)').replace('s = backtracks[s];','s = backtracks.at(s);').replace('assert(s);','assert(mode[s] == 1);')
 return s,original,patched,start,end
class ZeroFrontierTests(unittest.TestCase):
 def test_original_bug_and_fixed_actual_source(self):
  s,original,patched,start,end=blocks();self.assertNotEqual(original,patched)
  header='''#include <vector>
#include <map>
#include <unordered_map>
#include <cstdint>
#include <cassert>
#include <iostream>
struct Base {using rnode_index=uint32_t;std::vector<std::pair<rnode_index,rnode_index>> graph;auto route_all_active_links()const{return graph;}};
'''
  for name in ['Orig','Fixed']:header+=f'struct {name}:Base {{std::vector<std::pair<rnode_index,rnode_index>> route_frontier_links()const;std::vector<std::vector<rnode_index>> route_frontier_links_with_path()const;}};\n'
  body=original.replace('mistral::CycloneV','Orig')+patched.replace('mistral::CycloneV','Fixed')
  main='''int main(){
#ifdef NDEBUG
Orig o;o.graph={{5,1},{1,0}};auto ol=o.route_frontier_links();std::cout<<"original "<<ol[0].first<<" "<<ol[0].second<<"\\n";
#endif
Fixed f;f.graph={{5,1},{1,0}};auto l=f.route_frontier_links();std::cout<<"fixed "<<l[0].first<<" "<<l[0].second<<"\\n";auto p=f.route_frontier_links_with_path();for(auto n:p[0])std::cout<<n<<" ";std::cout<<"\\n";
f.graph={{0,1},{1,2}};l=f.route_frontier_links();std::cout<<"source_zero "<<l[0].first<<" "<<l[0].second<<"\\n";
}'''
  with tempfile.TemporaryDirectory() as td:
   td=Path(td);src=td/'test.cc';src.write_text(header+body+main)
   for release in [True,False]:
    exe=td/('release' if release else 'debug');subprocess.run(['g++','-std=c++14','-O2',*(['-DNDEBUG'] if release else []),str(src),'-o',str(exe)],check=True)
    result=subprocess.check_output([str(exe)],text=True).splitlines();self.assertIn('fixed 5 0',result);self.assertIn('5 1 0 ',result);self.assertIn('source_zero 0 2',result)
    if release:self.assertIn('original 0 0',result)
 def test_corrected_ir_view_preserves_original_edge(self):
  for key,want,total in [('ce',0,147144),('pro',1,256413)]:
   c=sqlite3.connect(ROOT/'results/ir'/f'{key}.sqlite')
   self.assertEqual(c.execute('SELECT COUNT(*) FROM frontier_correction').fetchone()[0],want)
   self.assertEqual(c.execute('SELECT COUNT(*) FROM corrected_named_frontier').fetchone()[0],total)
   rows=c.execute('SELECT original_source_name,source_name,destination_name FROM corrected_named_frontier WHERE original_source_name!=source_name').fetchall()
   if key=='ce':self.assertEqual(rows,[])
   else:self.assertEqual(rows,[('LAB.042.002.4:C','LAB.046.011.8:FFT0','LAB.042.002.4:C')])
   self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[]);c.close()
 def test_real_frontier_correction(self):
  differences=[]
  for key in ['ce','pro']:
   with (ROOT/'results/routes_polarity'/f'{key}_paths.csv').open() as f:
    differences.extend((key,r['source'],r['resolved_source'],r['destination'],int(r['node_count'])) for r in csv.DictReader(f) if r['source']!=r['resolved_source'])
  self.assertEqual(differences,[('pro','LAB.042.002.4:C','LAB.046.011.8:FFT0','LAB.042.002.4:C',13)])
if __name__=='__main__':unittest.main(verbosity=2)
