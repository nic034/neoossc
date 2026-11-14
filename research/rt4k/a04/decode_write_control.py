#!/usr/bin/env python3
"""Read cell/global control bits and derive the pinned nextpnr register mapping."""
import argparse,collections,contextlib,csv,hashlib,json,re,sqlite3
from pathlib import Path

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def definitions(path):
 result={};field=None
 for line_no,line in enumerate(path.read_text().splitlines(),1):
  p=line.split()
  if not p:continue
  if not line[0].isspace():
   field=None
   if p[0] in ('i','g'):
    field=dict(scope=p[0],encoding=p[2],coords=[tuple(map(int,x.split('.'))) for x in p[3:]],choices={},map_line=line_no)
    result[p[1]]=field
  elif field is not None and len(p)>1:
   field['choices'][int(p[0],16)]=p[1].upper()
 return result

def read_bits(frames,model,meta,x,y,idx,field):
 value=0;evidence=[];coords=field['coords']
 for bit,(dx,dy) in enumerate(coords):
  yy=85-8*idx-dy if field['scope']=='i' and idx<5 else (8*(idx-5)+dy if field['scope']=='i' else dy)
  # No LUT-mask special case applies to ALM8 (special rows are ALM4/9).
  by=2+86*y+yy;bx=model['x_to_bx'][x]+dx
  chunk,within=divmod(by+meta['padding']-32,model['frame']-7)
  pos=224+(31^chunk)+32*within;offset=bx*meta['frame_bytes']+pos//8
  if not 0<=offset<len(frames):raise ValueError('bit outside frame')
  v=(frames[offset]>>(pos%8))&1;value|=v<<bit
  evidence.append(dict(offset=offset,bit=pos%8,value=v))
 return value,evidence

def decode(root):
 manifest={line.split(None,1)[1].lstrip('*'):line.split(None,1)[0] for line in (root/'SHA256SUMS').read_text().splitlines()}
 verified={}
 def checked(name):
  p=root/name;h=sha(p)
  if manifest.get('./'+name,manifest.get(name))!=h:raise ValueError('digest mismatch '+name)
  verified[name]=h;return p
 mapfile=checked('reference/mlab-mux.txt');defs=definitions(mapfile)
 model=json.loads(checked('reference/models.json').read_text())['gt150f']
 meta=json.loads(checked('results/pro/summary.json').read_text());frames=checked('results/pro/cram_frames.bin').read_bytes()
 db=checked('results/ir/pro.sqlite');bt=checked('results/routing/pro.bt');csvfile=checked('results/pro/logic_settings.csv')
 lab=checked('reference/polarity/nextpnr_lab.cc').read_text();bs=checked('reference/polarity/nextpnr_bitstream.cc').read_text()
 outputs=re.findall(r'CycloneV::(FF[TB][01])',re.search(r'outputs\[4\]\s*=\s*\{([^}]+)',lab)[1])
 pkreg=re.findall(r'CycloneV::([TB]PKREG[01])',re.search(r'\bpkreg\{([^}]+)',bs)[1])
 if len(outputs)!=4 or len(pkreg)!=4:raise ValueError('unknown FF mapping')
 pairmap=dict(zip(outputs,pkreg));cell={};globals_={}
 with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as con:
  explicit=dict((t,(v,line)) for t,v,line in con.execute("select target,value,line from config where target like 'MLAB.047.042:%'"))
  routes=[dict(source=s,destination=d,frontier_line=line) for s,d,line in con.execute("select source_name,destination_name,line from corrected_named_frontier where destination_name like 'MLAB.047.042:%' or destination_name like 'MLAB.047.042.8:%'")]
  writes=[dict(source=s,destination=d,frontier_line=line) for s,d,line in con.execute("select source_name,destination_name,line from corrected_named_frontier where source_name='MLAB.047.042.8:FFT0' and destination_name like 'M10K.%:WREN.%'")]
  memory_names={e['destination'].split(':')[0] for e in writes}
  memory_clocks=[dict(source=s,destination=d,frontier_line=line) for s,d,line in con.execute("select source_name,destination_name,line from corrected_named_frontier where destination_name like 'M10K.%:CLKIN.%'") if d.split(':')[0] in memory_names]
  memory_routes=[]
  for s,d,line in con.execute("select source_name,destination_name,line from corrected_named_frontier where source_name like 'M10K.%' or destination_name like 'M10K.%'"):
   if s.split(':')[0] in memory_names or d.split(':')[0] in memory_names:
    memory_routes.append(dict(source=s,destination=d,frontier_line=line))
  memory_inventory=[]
  for block in sorted(memory_names):
   ins=[e for e in memory_routes if e['destination'].split(':')[0]==block]
   outs=[e for e in memory_routes if e['source'].split(':')[0]==block]
   memory_inventory.append(dict(block=block,
    address_b_sources={e['destination'].split(':')[1]:e['source'] for e in ins if ':ADDRB.' in e['destination']},
    input_counts=dict(collections.Counter(e['destination'].split(':')[1].split('.')[0] for e in ins)),
    output_route_counts=dict(collections.Counter(e['source'].split(':')[1].split('.')[0] for e in outs)),
    output_routed_pins={name:len({e['source'] for e in outs if ':'+name+'.' in e['source']}) for name in ['DATAAOUT','DATABOUT']}))
 for name,field in defs.items():
  value,bits=read_bits(frames,model,meta,47,42,8,field)
  target='MLAB.047.042:'+name.upper()+('.8' if field['scope']=='i' else '')
  # b+/b- describe default values, not inversion. bmux_b_read returns the raw bit.
  decoded=field['choices'].get(value,str(value))
  if field['encoding'].startswith('m:') and value not in field['choices']:raise ValueError('unknown mux value')
  record=dict(raw=hex(value),decoded=decoded,bits=bits,map_line=field['map_line'],explicit_bt_line=None)
  if target in explicit:
   v,line=explicit[target];expected=v.upper()
   if field['encoding'].startswith('r-'):match=int(v.replace('.',''),16)==value
   else:match=expected==decoded.upper()
   if not match:raise ValueError('explicit config mismatch '+target)
   record['explicit_bt_line']=line
  (cell if field['scope']=='i' else globals_)[name]=record
 # Cross-check every individual cell field with the independent archived CSV.
 count=0
 with csvfile.open() as stream:
  for line,row in enumerate(csv.DictReader(stream),2):
   if (row['type'],int(row['tile_x']),int(row['tile_y']),int(row['alm']))==('MLAB',47,42,8):
    if int(row['raw_hex'],16)!=int(cell[row['field']]['raw'],16):raise ValueError('CSV mismatch')
    cell[row['field']]['csv_line']=line;count+=1
 if count!=len(cell):raise ValueError('missing CSV field')
 selected=pairmap['FFT0'].lower()
 return dict(node='MLAB.047.042.8:FFT0',variant='pro',cell=cell,globals=globals_,routes=routes,
  memory_write_routes=writes,memory_clock_routes=memory_clocks,memory_inventory=memory_inventory,memory_routes=memory_routes,
  register_mapping=pairmap,normal_data_selector=selected,normal_data_path='combinational_ALM_output' if int(cell[selected]['raw'],16)==0 else 'EF_input',
  output_path=cell['tdff0']['decoded'],sync_clear_disabled=bool(int(cell['tsclr_dis']['raw'],16)),sync_load_enabled=bool(int(cell['tsload_en']['raw'],16)),
  controls_complete=False,video_role='unknown',integration_allowed=False,
  unresolved=['complete combinational ALM output function and input polarities','asynchronous clear input value when not externally routed','physical clock frequency and active edge qualification','initial state and video relevance'],
  csv_fields_checked=count,input_sha256=verified,
  additional_reference=dict(path='reference/cv-bmux.cc',commit='de01f8ed2fc654c8035c9c36c4672fe071ed0045',sha256=sha(Path(__file__).parent/'reference/cv-bmux.cc')),
  qualification='configuration decoded within pinned Mistral/nextpnr sources; not a recovered video algorithm or hardware proof')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('checkpoint',type=Path);p.add_argument('output',type=Path);a=p.parse_args();r=decode(a.checkpoint);a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n')
 print('Output:',r['output_path'],'selector:',r['normal_data_selector'],'normal input:',r['normal_data_path'])
 print('Clock:',r['cell']['tclk_sel']['decoded'],'enable0:',r['globals']['en0_en']['decoded'],'clock0 inversion:',r['globals']['clk0_inv']['decoded'])
 print('Fields:',len(r['cell'])+len(r['globals']),'CSV:',r['csv_fields_checked'],'integration:',r['integration_allowed'])
