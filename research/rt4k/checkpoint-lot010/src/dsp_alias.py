"""Non-destructive DSP2 alias candidates from pinned Mistral mappings.
These aliases are structural deductions, not hardware observations.
Original routing identifiers are always retained in the intermediate model.
"""
import re,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MODELS=json.loads((ROOT/'reference/models.json').read_text())
def tile_types(die):
 m=MODELS[die];a=m['spans'];i=0;types={}
 while i<len(a):
  xs,xe,n=a[i:i+3];i+=3;spans=a[i:i+2*n];i+=2*n
  for x in range(xs,xe+1):
   typ=m['column_types'][x][2:]
   for j in range(0,len(spans),2):
    lo,hi=spans[j:j+2]
    for y in range(lo,hi+1):types[x,y]='DSP2' if typ=='DSP' and (y-lo)%2 else typ
 return types

def encode_port(x,y,port,bi=-1,pi=-1):
 if port=='DATAIN':
  if bi not in range(12) or pi not in range(9):return None
  upper=bi<6;group=bi%6
  z=[pi,pi+9,pi+18,pi+27 if pi<=2 else 64-pi,55-pi,46-pi][group]
  return f'GOUT.{x:03}.{y+upper:03}.{z:04}'
 if port=='RESULT':
  if pi not in range(74):return None
  upper=pi<=17 or 36<=pi<=54
  z=pi if pi<=17 else pi-18 if pi<=35 else pi-18 if pi<=54 else pi-37
  return f'GIN.{x:03}.{y+upper:03}.{z:04}'
 if port=='CLKIN' and 3<=pi<=5:return f'GOUT.{x:03}.{y+1:03}.{36-2*(pi-3):04}'
 if port=='ENABLE' and 0<=pi<=2:return f'GOUT.{x:03}.{y+1:03}.{37-2*pi:04}'
 return None

def decode_upper(node):
 typ,x,y,z=node.split('.');x,y,z=map(int,(x,y,z));base=y-1
 if typ=='GIN':
  if 0<=z<=17:return x,base,'RESULT',-1,z
  if 18<=z<=36:return x,base,'RESULT',-1,z+18
 if typ=='GOUT':
  if 0<=z<=26:return x,base,'DATAIN',z//9,z%9
  if 27<=z<=29:return x,base,'DATAIN',3,z-27
  if 32<=z<=37:
   if z%2==0:return x,base,'CLKIN',-1,3+(36-z)//2
   return x,base,'ENABLE',-1,(37-z)//2
  if 38<=z<=46:return x,base,'DATAIN',5,46-z
  if 47<=z<=55:return x,base,'DATAIN',4,55-z
  if 56<=z<=61:return x,base,'DATAIN',3,64-z
 return None

def format_port(p):
 x,y,port,bi,pi=p
 return f'DSP.{x:03}.{y:03}'+(f'.{bi}' if bi>=0 else '')+':'+port+(f'.{pi}' if pi>=0 else '')

def candidate(node,die,dsp_settings_tiles):
 try:typ,x,y,z=node.split('.');x,y,z=map(int,(x,y,z))
 except ValueError:return None
 types=tile_types(die)
 if types.get((x,y)) is not None or types.get((x,y-1))!='DSP':return None
 if (x,y-1) not in dsp_settings_tiles:return None
 p=decode_upper(node)
 if p is None or encode_port(*p)!=node:return None
 return {'raw_node':node,'proposed_port':format_port(p),'status':'inferred_not_hardware_verified','evidence':['raw tile absent from current BEL spans','DSP primary directly below','primary has explicit DSP settings','pinned Mistral DSP2 mapping','reverse mapping returns exact original raw node']}

if __name__=='__main__':
 result={}
 for key,die in [('ce','gt75f'),('pro','gt150f')]:
  settings=set()
  for line in (ROOT/'results/routing'/f'{key}.bt').open():
   m=re.match(r's DSP\.(\d+)\.(\d+):',line)
   if m:settings.add(tuple(map(int,m.groups())))
  nodes=(ROOT/'results/routing'/f'{key}_unmapped_nodes.txt').read_text().splitlines()
  candidates=[c for n in nodes if (c:=candidate(n,die,settings))]
  result[key]={'candidates':candidates,'remaining_unmapped':[n for n in nodes if n not in {c['raw_node'] for c in candidates}]}
 (ROOT/'results/dsp_alias_candidates.json').write_text(json.dumps(result,indent=2)+'\n')
 print({k:(len(v['candidates']),len(v['remaining_unmapped'])) for k,v in result.items()})
