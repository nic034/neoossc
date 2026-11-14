"""Fixed-driver path audit under pinned Mistral semantics. Not hardware proof.
Boundary: output of source routing node -> output of destination routing node.
Source driver is listed separately and NOT counted in path parity.
Programmable selector state is read from the current CRAM image.  Within the
pinned Mistral model, inv_setting_t.value is the active-inversion state.
Missing drivers still keep total polarity unknown.  This remains a software
model result, not a hardware polarity measurement.
"""
import collections,csv,json,lzma,re
from pathlib import Path
import extract_polarity as ep
import port_map
ROOT=ep.ROOT;REF=ROOT/'reference/drivers';OUT=ROOT/'results/routes_polarity'
def load_models():
 types={}
 for l in (REF/'driver-types.txt').read_text().splitlines():
  n,pol,*_=l.split();types[n]=int(pol=='i')
 tt={}
 with lzma.open(REF/'driver-models.txt.xz','rt') as f:
  for lineno,l in enumerate(f,1):
   p=l.split()
   if len(p)>4 and p[:2]==['tt','85'] and p[3] in ('i','n'):tt[p[2]]={'invert':int(p[3]=='i'),'line':lineno}
 if set(types)!=set(tt) or any(types[n]!=tt[n]['invert'] for n in types):raise ValueError('driver-types and TT85 model disagree')
 return types,tt

def raw_for(name,p2r):
 if ':' not in name:return name
 if name in p2r:return p2r[name]
 return port_map.pnode_to_raw(name)

def classify(raw,drivers,selectors,types):
 if raw is None:return ('unknown_port',None,'','',None)
 if raw.startswith('WM.'):return ('fixed',0,'WM special case','',None)
 if raw in selectors:return ('programmable_configured',selectors[raw],'','',selectors[raw])
 ds=drivers.get(raw)
 if ds is None or any(d not in types for d in ds):return ('unknown_driver',None,'','',None)
 return ('fixed',types[ds[0]],ds[0],ds[-1],None)

def trace(pred,src,dst):
 seq=[dst];seen={dst}
 while seq[-1]!=src:
  node=seq[-1]
  if node not in pred:return None,'missing_predecessor'
  node=pred[node]
  if node in seen:return None,'cycle'
  seq.append(node);seen.add(node)
 return list(reversed(seq)),None

def trace_root(pred,dst):
 seq=[dst];seen={dst}
 while seq[-1] in pred:
  node=pred[seq[-1]]
  if node in seen:return None,'cycle'
  seq.append(node);seen.add(node)
 return list(reversed(seq)),None

def fixed_parity(states):
 parity=0
 for state in states:
  if state is None:return None
  if state not in (0,1):raise ValueError('invalid fixed polarity')
  parity^=state
 return parity

def audit(key,die):
 types,tt=load_models();p2r=ep.p2r_map(ROOT/'reference/polarity'/f'{die}-p2r.txt')
 drivers={}
 with lzma.open(REF/f'{die}-d.txt.xz','rt') as f:
  for l in f:
   p=l.split()
   if p:drivers[p[0]]=tuple(p[1:])
 with (ROOT/'results/polarity'/f'{key}_selector_bits.csv').open() as f:selectors={r['raw_node']:int(r['selection_bit']) for r in csv.DictReader(f)}
 pred={};used=set()
 with (ROOT/'results/routing'/f'{key}.bt').open() as f:
  for l in f:
   if not l.startswith('r '):continue
   _,a,b=l.split(';')[0].split();used.update((a,b))
   if b in pred and pred[b]!=a:raise ValueError('multiple predecessors')
   pred[b]=a
 classes={n:classify(raw_for(n,p2r),drivers,selectors,types) for n in used}
 OUT.mkdir(parents=True,exist_ok=True)
 with (OUT/f'{key}_nodes.csv').open('w') as f:
  w=csv.writer(f);w.writerow(['node','raw_node','status','fixed_invert','driver0','driver1','selector_bit'])
  for n in sorted(used):w.writerow([n,raw_for(n,p2r),*classes[n]])
 counts=collections.Counter();examples=[];total=0
 with (OUT/f'{key}_paths.csv').open('w') as f:
  w=csv.writer(f);w.writerow(['source','resolved_source','destination','frontier_line','node_count','fixed_parity','programmable_nodes','unknown_nodes','status'])
  with (ROOT/'results/routing'/f'{key}_frontier.txt').open() as inp:
   for line,l in enumerate(inp,1):
    a,b=l.split(';')[0].split();seq,err=trace_root(pred,b);total+=1
    if err:raise ValueError((a,b,err))
    resolved=seq[0]
    if a!=resolved:counts['frontier_source_mismatches']+=1
    stages=[classes[n] for n in seq[1:]];pn=sum(c[0]=='programmable_configured' for c in stages);un=sum(c[0].startswith('unknown') for c in stages);parity=fixed_parity([c[1] for c in stages])
    status='unresolved' if parity is None else ('configured_known_within_mistral' if pn else 'fixed_known_within_model')
    w.writerow([a,resolved,b,line,len(seq),parity,pn,un,status]);counts[status]+=1
    if parity is not None:counts['parity_'+str(parity)]+=1
    if parity is not None and sum(ex['parity']==parity for ex in examples)<5:
     examples.append({'source':resolved,'original_frontier_source':a,'destination':b,'parity':parity,'boundary':'source node output to destination node output; source driver excluded','nodes':[{'name':n,'raw':raw_for(n,p2r),'status':classes[n][0],'invert':classes[n][1],'driver0':classes[n][2],'counted':i!=0} for i,n in enumerate(seq)],'hardware_verified':False})
 (OUT/f'{key}_examples.json').write_text(json.dumps(examples,indent=2)+'\n')
 return {'used_nodes':len(used),'node_classes':dict(collections.Counter(c[0] for c in classes.values())),'frontier_paths_checked':total,'paths':dict(counts),'driver_types_crosschecked':len(types),'hardware_verified':False,'fixed_parity_boundary_excludes_source_driver':True}
if __name__=='__main__':
 result={k:audit(k,d) for k,d in [('ce','gt75f'),('pro','gt150f')]}
 (OUT/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
