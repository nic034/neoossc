#!/usr/bin/env python3
"""Compose the diagram hypothesis while retaining unresolved register alternatives."""
import argparse,csv,hashlib,json
from pathlib import Path
import alm_lut_model as model
p=argparse.ArgumentParser();p.add_argument('checkpoint',type=Path);p.add_argument('a04',type=Path);p.add_argument('a05',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
r=json.loads(a.a04.read_text());codec=json.loads(a.a05.read_text())
if sha(a.a04)!=codec['source_a04_sha256']:raise ValueError('A04/A05 provenance mismatch')
manifest={line.split(None,1)[1].lstrip('*'):line.split(None,1)[0] for line in (a.checkpoint/'SHA256SUMS').read_text().splitlines()}
proof={}
for name in ['reference/lab-cell.svg','reference/lab-modes.svg','reference/lab-doc.txt','reference/polarity/nextpnr_lab.cc','reference/polarity/nextpnr_bitstream.cc','results/routes_polarity/pro_paths.csv']:
 h=sha(a.checkpoint/name)
 if manifest.get('./'+name,manifest.get(name))!=h:raise ValueError('checkpoint mismatch '+name)
 proof[name]=h
wanted={'MLAB.047.042.8:C','MLAB.047.042.8:F0'};routes=[]
with (a.checkpoint/'results/routes_polarity/pro_paths.csv').open() as stream:
 for line,row in enumerate(csv.DictReader(stream),2):
  if row['destination'] in wanted:routes.append(dict(row,csv_line=line))
if len(routes)!=2:raise ValueError('input route mismatch')
mask=int(codec['normalized_nextpnr_writer_mask'],16);cases=[]
for c in (0,1):
 for f0 in (0,1):
  pins=[None]*10;pins[2]=c;pins[6]=f0
  value=model.partial_evaluate(mask,pins,'D_E','C_E')[0]
  cases.append(dict(C=c,F0=f0,other_pins='unknown',top_output=value))
hypotheses=model.register_hypotheses(r['cell'])
result=dict(node=r['node'],scope='normalized-mask combinational diagram hypothesis before register/arithmetic',
 input_sha256=proof,a04_sha256=sha(a.a04),a05_sha256=sha(a.a05),
 normalized_mask=f'{mask:016x}',top_mode=r['cell']['tmode']['decoded'],bottom_mode=r['cell']['bmode']['decoded'],
 top_formula_under_model='A OR B OR D OR E0 OR ((NOT C) AND (NOT F0))',
 table_with_unrouted_pins_unknown=cases,input_routes=routes,
 register_input_hypotheses=hypotheses,register_input_resolved=len(set(hypotheses.values()))==1,
 mode_composition_implemented=True,electrical_polarity_resolved=False,video_role='unknown',integration_allowed=False,
 unresolved=['schematic PKREG0-at-FFT0 conflicts with nextpnr mirrored PKREG1-at-FFT0','unrouted input levels and physical input/output polarities','asynchronous clear and initial state','identified RGB/CRT application boundary'])
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
