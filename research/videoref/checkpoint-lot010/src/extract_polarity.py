"""Extract ALL documented programmable inversion selector bits from CRAM.
Selector values are not total path polarity. Absence from this map means unknown.
"""
import csv,hashlib,json
from pathlib import Path
import extract as e
ROOT=e.ROOT;REF=ROOT/'reference/polarity';OUT=ROOT/'results/polarity'
def p2r_map(path):
 mapping={};block=None
 for line_no,line in enumerate(path.read_text().splitlines(),1):
  v=line.split()
  if not v:continue
  if not line[0].isspace():
   if len(v)!=3:raise ValueError('invalid block header')
   typ,x,y=v;block=f'{typ}.{int(x):03}.{int(y):03}';continue
  if block is None:raise ValueError('missing block')
  port,ni,nb,*names=v;insts=1 if ni=='.' else int(ni);bits=1 if nb=='.' else int(nb)
  if len(names)!=insts*bits:raise ValueError('p2r arity')
  for i in range(insts):
   for b in range(bits):
    p=block+(f'.{i}' if ni!='.' else '')+':'+port.upper()+(f'.{b}' if nb!='.' else '')
    n=names[i*bits+b]
    if n!='-':mapping[p]=n
 return mapping

def bit_at(framed,m,meta,x,y):
 if not 0<=x<m['sx'] or not 32<=y<m['sy']:raise ValueError('coordinate outside extracted CRAM')
 q,r=divmod(y+meta['padding']-32,m['frame']-7);pos=224+(31^q)+32*r
 return (framed[x*meta['frame_bytes']+(pos>>3)]>>(pos&7))&1

def selector_status(rows,raw_node):
 for row in rows:
  if row['raw_node']==raw_node:return {'status':'programmable_selector_extracted','selection_bit':int(row['selection_bit']),'whole_path_polarity':'unknown'}
 return {'status':'not_described_here','selection_bit':None,'whole_path_polarity':'unknown'}

def extract_variant(key,die,filename):
 data=(ROOT/'firmware'/filename).read_bytes();f,meta=e.load_rbf(data,die);m=e.MODELS[die];mapping=p2r_map(REF/(die+'-p2r.txt'))
 explicit={}
 for line_no,line in enumerate((ROOT/'results/routing'/(key+'.bt')).read_text().splitlines(),1):
  if not line.startswith('i '):continue
  _,name,value=line.split(';')[0].split();raw=mapping.get(name,name if ':' not in name else None)
  if raw is None:raise ValueError('unmapped explicit inverter '+name)
  explicit[raw]={'name':name,'value':int(value),'line':line_no}
 rows=[]
 for line_no,line in enumerate((REF/(die+'-inv.txt')).read_text().splitlines(),1):
  fields=line.split();raw,coord=fields[:2];x,y=map(int,coord.split('.'));value=bit_at(f,m,meta,x,y);ex=explicit.get(raw)
  if ex is not None and ex['value']!=value:raise ValueError('explicit inverter disagrees '+raw)
  rows.append({'raw_node':raw,'cram_x':x,'cram_y':y,'selection_bit':value,'explicit_in_bt':int(ex is not None),'bt_name':ex['name'] if ex else '', 'bt_line':ex['line'] if ex else '', 'default_hint':fields[2] if len(fields)>2 else 'context_dependent_or_derived','map_line':line_no})
 if set(explicit)-{r['raw_node'] for r in rows}:raise ValueError('explicit inversion missing from database')
 OUT.mkdir(parents=True,exist_ok=True)
 with (OUT/(key+'_selector_bits.csv')).open('w') as out:
  w=csv.DictWriter(out,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 return {'selector_records':len(rows),'selection_zero':sum(r['selection_bit']==0 for r in rows),'selection_one':sum(r['selection_bit']==1 for r in rows),'explicit_bt_records_verified':len(explicit),'omitted_from_bt':sum(not r['explicit_in_bt'] for r in rows),'rbf_sha256':hashlib.sha256(data).hexdigest(),'whole_path_polarity_known':False}
if __name__=='__main__':
 result={k:extract_variant(k,d,n) for k,d,n in [('ce','gt75f','videorefce_196.rbf'),('pro','gt150f','videoref_196.rbf')]}
 (OUT/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
