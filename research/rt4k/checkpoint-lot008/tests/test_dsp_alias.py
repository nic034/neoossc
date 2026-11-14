import json,sys,unittest,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import dsp_alias as a
class AliasTests(unittest.TestCase):
 def test_candidates_conservative(self):
  r=json.loads((ROOT/'results/dsp_alias_candidates.json').read_text())
  self.assertEqual(len(r['pro']['candidates']),331);self.assertEqual(len(r['ce']['candidates']),0);self.assertEqual(len(r['ce']['remaining_unmapped']),12)
  for k in ['pro','ce']:
   raw=set((ROOT/'results/routing'/f'{k}_unmapped_nodes.txt').read_text().splitlines())
   self.assertEqual(raw,{v['raw_node'] for v in r[k]['candidates']}|set(r[k]['remaining_unmapped']))
  ports=[v['proposed_port'] for v in r['pro']['candidates']];self.assertEqual(len(ports),len(set(ports)))
 def test_reject_wrong_geometry_and_unknown_ports(self):
  for node,die,tiles in [('GIN.020.031.0000','gt75f',{(20,30)}),('GIN.020.031.0000','gt150f',set()),('SCLK.014.000.0000','gt75f',set()),('GOUT.020.031.0030','gt150f',{(20,30)}),('GIN.020.031.0037','gt150f',{(20,30)}),('GIN.021.031.0000','gt150f',{(21,30)})]:self.assertIsNone(a.candidate(node,die,tiles))
 def test_pinned_cpp_mapping_oracle(self):
  # Compile the actual DSP2 block from the pinned Mistral source, not a rewritten Python oracle.
  s=(ROOT/'reference/cv-rmux.cc').read_text();block=s[s.index('  if(tt == T_DSP2) {'):s.index('  if(tt == T_M10K) {')]
  head=r'''
#include <cstdio>
#include <iostream>
#include <string>
enum { T_DSP2, GOUT, GIN, DSP, DATAIN, CLKIN, ENABLE, RESULT, UNK_IN };
struct xycoords { int a,b; xycoords(int x,int y):a(x),b(y){} };
struct Raw { int type,xx,yy,zz; int t(){return type;} int x(){return xx;} int y(){return yy;} int z(){return zz;} };
struct pnode_coords { int xx=-1,yy=-1,port=-1,bi=-1,pi=-1;
 pnode_coords(){} pnode_coords(int,xycoords p,int q,int b,int i):xx(p.a),yy(p.b),port(q),bi(b),pi(i){} };
pnode_coords oracle(Raw rn){ int tt=T_DSP2;
'''
  tail=r'''
return pnode_coords(); }
int main(){std::string typ; int x,y,z;
while(std::cin>>typ>>x>>y>>z){auto p=oracle({typ=="GOUT"?GOUT:GIN,x,y,z});
 if(p.port<0){std::cout<<"NONE\n";continue;}
 const char *name=p.port==DATAIN?"DATAIN":p.port==RESULT?"RESULT":p.port==CLKIN?"CLKIN":p.port==ENABLE?"ENABLE":"UNK_IN";
 char out[128];std::snprintf(out,sizeof(out),"DSP.%03d.%03d",p.xx,p.yy);std::cout<<out;
 if(p.bi>=0)std::cout<<'.'<<p.bi;std::cout<<':'<<name;if(p.pi>=0)std::cout<<'.'<<p.pi;std::cout<<'\n';}}
'''
  cases=[]
  for x,y in [(20,31),(32,80),(54,31),(86,80)]:
   for typ in ['GOUT','GIN']:
    for z in range(80):
     node=f'{typ}.{x:03}.{y:03}.{z:04}';p=a.decode_upper(node)
     if p:cases.append((node,a.format_port(p)))
  candidates=json.loads((ROOT/'results/dsp_alias_candidates.json').read_text())['pro']['candidates']
  cases.extend((c['raw_node'],c['proposed_port']) for c in candidates)
  with tempfile.TemporaryDirectory() as td:
   td=Path(td);src=td/'oracle.cc';exe=td/'oracle';src.write_text(head+block+tail)
   subprocess.run(['g++','-std=c++14','-O2',str(src),'-o',str(exe)],check=True)
   inp=''.join(' '.join(str(int(v)) if i else v for i,v in enumerate(n.split('.')))+'\n' for n,_ in cases)
   out=subprocess.check_output([str(exe)],input=inp,text=True).splitlines()
  self.assertEqual(out,[p for _,p in cases]);self.assertEqual(len(cases),719)
if __name__=='__main__':unittest.main(verbosity=2)
