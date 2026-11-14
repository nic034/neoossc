"""Summarize recovered routing selections; no video semantics inferred."""
import collections,csv,hashlib,json,re
from pathlib import Path
import numpy as np
import extract as e
ROOT=e.ROOT;OUT=ROOT/'results/routing'
def bt_stats(key):
 counts=collections.Counter();lut={}
 for line in (OUT/(key+'.bt')).read_text().splitlines():
  if not line:continue
  counts[line.split()[0]]+=1
  m=re.fullmatch(r's (LAB|MLAB)\.(\d+)\.(\d+):LUT_MASK\.(\d+) ([0-9a-fA-F.]+)',line)
  if m:typ,x,y,idx,val=m.groups();lut[(typ,int(x),int(y),int(idx))]=int(val.replace('.',''),16)
 n=0
 with (ROOT/'results'/key/'logic_settings.csv').open() as f:
  for row in csv.DictReader(f):
   if row['field']!='lut_mask':continue
   pos=(row['type'],int(row['tile_x']),int(row['tile_y']),int(row['alm']))
   if int(row['raw_hex'],16)!=lut.get(pos,0):raise ValueError(f'LUT disagree {key} {pos}')
   n+=1
 return {'bt_record_counts':dict(counts),'lut_masks_compared_with_lot001':n,'nondefault_lut_records':len(lut)}
def edge_rows(key):
 for line in (OUT/(key+'_frontier.txt')).read_text().splitlines():
  fields=line.split(';',1)[0].split()
  if len(fields)!=2:raise ValueError('invalid frontier record')
  yield tuple(fields)
def graph_stats(key):
 sources=set();dest=set();nodes=set();pairs=collections.Counter();unknown=set();indeg=collections.Counter();edges=0
 with (OUT/(key+'_edges.csv')).open('w') as f:
  w=csv.writer(f);w.writerow(['source','destination'])
  for a,b in edge_rows(key):
   w.writerow([a,b]);edges+=1;sources.add(a);dest.add(b);nodes.update((a,b));indeg[b]+=1
   pairs[(a.split('.')[0],b.split('.')[0])]+=1
   for v in (a,b):
    if ':' not in v:unknown.add(v)
 return {'frontier_edges':edges,'nodes':len(nodes),'source_nodes':len(sources),'destination_nodes':len(dest),'nodes_without_block_port_mapping':len(unknown),'destinations_with_multiple_incoming':sum(v>1 for v in indeg.values()),'type_pair_counts':{a+' -> '+b:n for (a,b),n in sorted(pairs.items())}}
def pram_bits(data,m):
 pf=(m['frame']+2)*4;of=pf+104;npages=(max(m['pram'])+m['frame']-1)//m['frame'];return data[of:of+pf*npages]
def compare_rbf(original,new,die):
 f,meta=e.load_rbf(original,die);g,_=e.load_rbf(new,die);m=e.MODELS[die];fb=meta['frame_bytes']
 a=np.unpackbits(np.frombuffer(f,dtype=np.uint8).reshape(m['sx'],fb),axis=1,bitorder='little')
 b=np.unpackbits(np.frombuffer(g,dtype=np.uint8).reshape(m['sx'],fb),axis=1,bitorder='little')
 y=np.arange(32,m['sy']);z=y+meta['padding']-32;p=224+(31^(z//(m['frame']-7)))+32*(z%(m['frame']-7))
 change=a[:,p]!=b[:,p];coords=np.argwhere(change)
 diff=lambda x,y:sum((a^b).bit_count() for a,b in zip(x,y))
 return {'file_equal':original==new,'original_size':len(original),'new_size':len(new),'new_sha256':hashlib.sha256(new).hexdigest(),'cram_data_changed_bits':len(coords),'first_changed_cram_xy':[[int(x),int(y[c])] for x,c in coords[:50]],'framed_cram_changed_bits':diff(f,g),'pram_frame_changed_bits':diff(pram_bits(original,m),pram_bits(new,m)),'oram_crc_block_changed_bits':diff(original[0x84:0x128],new[0x84:0x128])}
def analyze():
 result={}
 for key,die,name,model in [('ce','gt75f','videorefce_196.rbf','5CEBA5F23C7'),('pro','gt150f','videoref_196.rbf','5CEBA7F23C7')]:
  original=(ROOT/'firmware'/name).read_bytes();r={'surrogate_model_for_die_geometry':model,'package_pinout_confirmed':False,**bt_stats(key),**graph_stats(key)}
  r['load_save_cycle']=compare_rbf(original,(OUT/(key+'_cycle.rbf')).read_bytes(),die)
  r['decompile_recompile']=compare_rbf(original,(OUT/(key+'_recompiled.rbf')).read_bytes(),die)
  result[key]=r
 (OUT/'summary.json').write_text(json.dumps(result,indent=2)+'\n');return result
if __name__=='__main__':print(json.dumps(analyze(),indent=2))
