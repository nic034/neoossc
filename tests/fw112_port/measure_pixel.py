#!/usr/bin/env python3
"""Compare technology-independent logic counts; not Cyclone IV fit/timing."""
import argparse,hashlib,json,os,shlex,shutil,subprocess,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--baseline',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
report={'scope':'Yosys proc/opt/techmap/opt generic cells, no ABC or device fit','quartus_timing_measured':False,'variants':{}}
for label,root in [('before',a.baseline),('after',a.candidate)]:
 source=(root/'rtl/neogeo_pixel.v').resolve()
 with tempfile.TemporaryDirectory(prefix='ng112-synth-') as folder:
  t=Path(folder);shutil.copyfile(source,t/'pixel.v')
  command=shlex.split(os.environ.get('YOSYS','yowasp-yosys'))+['-Q','-T','-p','read_verilog -sv pixel.v; hierarchy -top neogeo_pixel; proc; opt; techmap; opt; tee -o stat.json stat -json']
  r=subprocess.run(command,cwd=t,capture_output=True,text=True)
  (a.output/(label+'.log')).write_text(r.stdout+r.stderr)
  if r.returncode:raise SystemExit(r.stdout+r.stderr)
  stats=json.loads((t/'stat.json').read_text());(a.output/(label+'.json')).write_text(json.dumps(stats,indent=2)+'\n')
  module=stats['modules']['\\neogeo_pixel']
  report['variants'][label]={'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'cells':module['num_cells'],'cell_types':module['num_cells_by_type']}
before=report['variants']['before']['cells'];after=report['variants']['after']['cells'];report['generic_cell_change_percent']=round((after-before)*100/before,3)
(a.output/'comparison.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
