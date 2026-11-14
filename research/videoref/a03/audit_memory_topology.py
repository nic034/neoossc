#!/usr/bin/env python3
"""Trace real memory candidate controls and neighbours without assigning video roles."""
import argparse,collections,contextlib,csv,hashlib,json,re,sqlite3
from pathlib import Path

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
 return h.hexdigest()
def audit(root,groups):
 manifest={line.split(None,1)[1].lstrip('*'):line.split(None,1)[0] for line in (root/'SHA256SUMS').read_text().splitlines()}
 proof={};result={}
 for key in ('ce','pro'):
  names={b for group in groups[key] for b in group['blocks']}
  if sum(len(g['blocks']) for g in groups[key])!=len(names):raise ValueError('overlapping candidate groups')
  db=root/f'results/ir/{key}.sqlite';frontier=root/f'results/routing/{key}_frontier.txt'
  for path in (db,frontier,root/'reference/mlab-mux.txt',root/'reference/lab-doc.txt'):
   rel=str(path.relative_to(root));digest=sha(path)
   if manifest.get('./'+rel,manifest.get(rel))!=digest:raise ValueError('checkpoint digest mismatch: '+rel)
   proof[rel]=digest
  with contextlib.closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as con:
   incoming=collections.defaultdict(list);outgoing=collections.defaultdict(list)
   for src,dst,old,line in con.execute("SELECT source_name,destination_name,original_source_name,line FROM corrected_named_frontier WHERE source_name LIKE 'M10K.%' OR destination_name LIKE 'M10K.%'"):
    edge=dict(source=src,destination=dst,original_source=old,frontier_line=line)
    if dst.split(':')[0] in names:incoming[dst.split(':')[0]].append(edge)
    if src.split(':')[0] in names:outgoing[src.split(':')[0]].append(edge)
   records=[]
   for group in groups[key]:
    expected={e['port']:e['source'] for e in group['address_sources']}
    for block in group['blocks']:
     inputs=incoming[block];outputs=outgoing[block]
     address={e['destination'].split(':')[1]:e['source'] for e in inputs if ':ADDRB.' in e['destination']}
     if address!=expected:raise ValueError('address group mismatch: '+block)
     controls=[e for e in inputs if e['destination'].split(':')[1].split('.')[0] not in ('ADDRA','ADDRB','DATAAIN','DATABIN')]
     settings=[dict(target=t,value=v,bt_line=line) for t,v,line in con.execute("SELECT target,value,line FROM config WHERE target LIKE ? AND target NOT LIKE ?",(block+':%',block+':RAM.%'))]
     # Deliberately only explicit configuration, never infer an omitted default.
     byfield={r['target'].split(':')[1]:r['value'] for r in settings}
     records.append(dict(block=block,shared_address_group=group['blocks'],
      input_ports=dict(sorted(collections.Counter(e['destination'].split(':')[1].split('.')[0] for e in inputs).items())),
      output_ports={name:len({e['source'] for e in outputs if ':'+name+'.' in e['source']}) for name in ('DATAAOUT','DATABOUT')},
      output_neighbour_types=dict(collections.Counter(e['destination'].split('.')[0] for e in outputs)),
      controls=controls,explicit_settings=settings,
      b_data_width=byfield.get('B_DATA_WIDTH','implicit_unresolved'),
      a_output_selection=byfield.get('A_OUTPUT_SEL','implicit_unresolved'),b_output_selection=byfield.get('B_OUTPUT_SEL','implicit_unresolved'),
      inputs=inputs,outputs=outputs,application_role='unknown',runtime_content_available=False,qualified_for_integration=False))
   control_sources={e['source'] for r in records for e in r['controls'] if ':WREN.' in e['destination']}
   wanted={}
   for node in control_sources:
    match=re.fullmatch(r'(LAB|MLAB)\.(\d+)\.(\d+)\.(\d+):(FFT|FFB)([01])(L?)',node)
    if match:wanted[(match[1],int(match[2]),int(match[3]),int(match[4]))]=node
   csvpath=root/f'results/{key}/logic_settings.csv'
   rel=str(csvpath.relative_to(root));digest=sha(csvpath)
   if manifest.get('./'+rel,manifest.get(rel))!=digest:raise ValueError('logic CSV digest mismatch')
   proof[rel]=digest;raw={node:{} for node in control_sources}
   with csvpath.open() as stream:
    for line,row in enumerate(csv.DictReader(stream),2):
     identity=(row['type'],int(row['tile_x']),int(row['tile_y']),int(row['alm']))
     if identity in wanted:
      raw[wanted[identity]][row['field']]=dict(raw=row['raw_hex'],csv_line=line)
   origins=[]
   for node in sorted(control_sources):
    fields=raw[node]
    origins.append(dict(node=node,raw_configuration=fields,
       interpretation='FFT0 selects register; TPKREG0=1, TEF_SEL=E, local CLK0 in pinned mapping; internal register input behavior unresolved' if
        node.endswith(':FFT0') and all(int(fields.get(f,{}).get('raw','-1'),16)==v for f,v in
        [('tdff0',0),('tpkreg0',1),('tef_sel',0),('tclk_sel',1)]) else 'unresolved',
       complete_behavior_known=False))
   result[key]=dict(blocks=records,write_control_origins=origins)

 return dict(scope='direct routing neighbours and explicit memory configuration only',variants=result,input_sha256=proof,
  limitations=['clock nets are named sources, not measured frequencies or domains','routed write signals do not prove writes occur','registered output selections need timing/reset/enable modeling','shared addresses and bank count do not identify RGB or gamma'],
  identified_video_functions=[],integration_allowed=False)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('checkpoint',type=Path);p.add_argument('groups',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
 groups=json.loads(a.groups.read_text());r=audit(a.checkpoint,groups);r['groups_sha256']=sha(a.groups)
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n')
 for key,variant in r['variants'].items():
  records=variant['blocks']
  print(key, len(records),'blocks; B width',dict(collections.Counter(x['b_data_width'] for x in records)),
   'B output',dict(collections.Counter(x['b_output_selection'] for x in records)),
   'write inputs',sum(any(e['destination'].split(':')[1].startswith('WREN') for e in x['controls']) for x in records),
   'clock inputs',sum(any(e['destination'].split(':')[1].startswith('CLKIN') for e in x['controls']) for x in records))
