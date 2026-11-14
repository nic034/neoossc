#!/usr/bin/env python3
"""Rebuild and test A03-A06 analysis; no firmware writes, commits or flashing."""
import argparse,json,shutil,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('checkpoint',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 checkpoint=a.checkpoint.resolve();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
 (out/'memory').mkdir();groups=out/'memory/shared_address_groups.json';shutil.copyfile(ROOT/'research/videoref/memory/shared_address_groups.json',groups)
 a03=out/'a03/topology.json';a04=out/'a04/write_control.json';a05=out/'a05/result.json';a06=out/'a06/result.json'
 stages=[
 ('a03_build','research/videoref/a03/audit_memory_topology.py',[checkpoint,groups,a03]),
 ('a03_tests','research/videoref/a03/test_a03.py',[checkpoint,a03]),
 ('a04_build','research/videoref/a04/decode_write_control.py',[checkpoint,a04]),
 ('a04_tests','research/videoref/a04/test_a04.py',[checkpoint,a04]),
 ('a05_build','research/videoref/a05/analyze_a05.py',[checkpoint,a04,a05]),
 ('a05_tests','research/videoref/a05/test_a05.py',[checkpoint,a04]),
 ('a06_build','research/videoref/a06/analyze_a06.py',[checkpoint,a04,a05,a06]),
 ('a06_tests','research/videoref/a06/test_a06.py',[checkpoint,a04]),
 ]
 report=dict(scope='software model/reconstruction evidence only',stages=[],firmware_modified=False,hardware_tested=False,flash_release_allowed=False)
 for name,script,args in stages:
  print('Running '+name,flush=True);started=time.monotonic()
  try:r=subprocess.run([sys.executable,'-W','error::ResourceWarning',str(ROOT/script),*map(str,args)],cwd=ROOT,capture_output=True,text=True,timeout=180)
  except subprocess.TimeoutExpired:code=124;log='Stage timed out after 180s\n'
  else:code=r.returncode;log=r.stdout+r.stderr
  (out/(name+'.log')).write_text(log)
  report['stages'].append(dict(name=name,exit_code=code,seconds=round(time.monotonic()-started,3)))
  if code:break
 report['all_stages_passed']=len(report['stages'])==len(stages) and all(x['exit_code']==0 for x in report['stages'])
 (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps(report,indent=2));return 0 if report['all_stages_passed'] else 1
if __name__=='__main__':raise SystemExit(main())
