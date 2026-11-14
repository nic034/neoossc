"""Reconstruct two INTERNAL LUT4-A fragments from real configuration.
Scope is explicitly limited to Mistral's internal LUT A, not FFT0 or a video function.
"""
import hashlib,json,re,sqlite3
from pathlib import Path
import sympy as sp
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'results/functional'
CASES=[('ce','LAB.002.002',4),('pro','LAB.001.039',5)]
def mode_pin(block_type,mode):
 if block_type!='LAB':raise ValueError('MLAB/memory semantics outside model')
 if mode=='E_0':return 'E0'
 if mode in ('D_E','D_F'):return 'D'
 raise ValueError('feedback or unknown mode outside model')
def shannon(mask,a,b,c,ta):
 values=[int(x) for x in f'{mask:016b}'[::-1]]
 for sel in (a,b,c,ta):values=[values[i+sel] for i in range(0,len(values),2)]
 return values[0]
def expression(mask):
 vs=sp.symbols('a b c ta')
 ones=[[int(bool(i&(1<<k))) for k in range(4)] for i in range(16) if mask&(1<<i)]
 expr=sp.SOPform(vs,ones)
 def emit(x):
  if x==sp.true:return '1'
  if x==sp.false:return '0'
  if isinstance(x,sp.Symbol):return str(x)
  if x.func==sp.Not:return '(!'+emit(x.args[0])+')'
  join=' && ' if x.func==sp.And else ' || '
  return '('+join.join(emit(y) for y in x.args)+')'
 return str(expr),emit(expr)
def export():
 OUT.mkdir(parents=True,exist_ok=True);records=[];code=['/* RAW TABLE references only: input/output polarity unestablished. Not original VIDEOREF source. */','#include <stdint.h>']
 for key,block,idx in CASES:
  con=sqlite3.connect('file:'+str(ROOT/'results/ir'/f'{key}.sqlite')+'?mode=ro',uri=True)
  fields={f:con.execute('SELECT value,source,line FROM config WHERE kind=\'s\' AND target=?',(f'{block}:{f}.{idx}',)).fetchone() for f in ['TMODE','LUT_MASK','TDFF0']}
  if any(v is None for v in fields.values()):raise ValueError('required explicit setting missing')
  mode=fields['TMODE'][0];tap=mode_pin(block.split('.')[0],mode);mask64=int(fields['LUT_MASK'][0].replace('.',''),16);mask=mask64&65535
  function=f'rea_{key}_lut4a';pretty,cexpr=expression(mask)
  code.append(f'uint8_t {function}(uint8_t a,uint8_t b,uint8_t c,uint8_t ta) {{\n a&=1; b&=1; c&=1; ta&=1;\n return (uint8_t){cexpr};\n}}')
  inputs=[]
  for n,pin in zip(['a','b','c','ta'],['A','B','C',tap]):
   port=f'{block}.{idx}:{pin}'
   links=list(con.execute("SELECT source_name,provenance,line FROM named_edge WHERE kind='frontier' AND destination_name=?",(port,)))
   if len(links)!=1:raise ValueError('ambiguous input provenance '+port)
   inputs.append({'argument':n,'physical_input_port':port,'upstream_route_source':links[0][0],'route_file':links[0][1],'route_line':links[0][2],'boundary':'value at local LUT input; routing polarity not simulated'})
  provenance={}
  for f,(value,sid,line) in fields.items():
   file,sha=con.execute('SELECT path,sha256 FROM source WHERE id=?',(sid,)).fetchone();provenance[f]={'value':value,'file':file,'sha256':sha,'line':line}
  records.append({'variant':key,'block':block,'alm':idx,'function':function,'scope':'INTERNAL_LUT4_A_ONLY','mask64':f'{mask64:016x}','mask16':f'{mask:04x}','mode':mode,'inputs':inputs,'output':'internal LUT4 A output, before output selector','boolean_expression':pretty,'truth_table':[{'a':a,'b':b,'c':c,'ta':ta,'y':shannon(mask,a,b,c,ta)} for ta in range(2) for c in range(2) for b in range(2) for a in range(2)],'configuration':provenance,'hardware_verified':False,'polarity_resolved':False,'model_qualification':'raw_table_reference_only','video_function_identified':False})
  con.close()
 (OUT/'fragments.c').write_text('\n'.join(code)+'\n');(OUT/'fragments.json').write_text(json.dumps(records,indent=2)+'\n');return records
if __name__=='__main__':print(json.dumps([{'variant':r['variant'],'mask':r['mask16'],'expression':r['boolean_expression']} for r in export()],indent=2))
