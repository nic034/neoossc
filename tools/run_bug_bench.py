#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run host/RTL checks without hardware writes. Failure never produces a release."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
STAGES=[('presets','tests/neogeo_crt/run_tests.py'),
        ('hdmi_edid','tests/hdmi_edid/run_tests.py'),
        ('columns','tests/neogeo_crt/run_column_tests.py'),
        ('framing_masks','tests/neogeo_crt/run_framing_tests.py'),
        ('pixel_effects','tests/neogeo_pixel/run_tests.py'),
        ('video','tests/video_rtl/run_tests.py'),
        ('aes_sync','tests/sync_rtl/run_tests.py'),
        ('update_image','tests/update_image/test_image.py')]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'validation/bug_bench')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    report=dict(schema=1,scope='Host C and digital RTL only',stages=[],
        full_cpu_boot_tested=False,analog_acquisition_tested=False,
        quartus_timing_validated=False,automatic_rollback_tested=False,
        flash_release_allowed=False)
    for name,path in STAGES:
        print('Running '+name,flush=True);started=time.monotonic()
        try:
            result=subprocess.run([sys.executable,str(ROOT/path)],cwd=ROOT,
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=300)
            output=result.stdout;code=result.returncode
        except subprocess.TimeoutExpired as exc:
            output=(exc.stdout or b'');output=output.decode(errors='replace') if isinstance(output,bytes) else output
            output+='\nStage timed out after 300s\n';code=124
        (args.output/(name+'.log')).write_text(output)
        report['stages'].append(dict(name=name,exit_code=code,seconds=round(time.monotonic()-started,3)))
        print(('PASS ' if code==0 else 'FAIL ')+name,flush=True)
    report['all_bench_stages_passed']=all(s['exit_code']==0 for s in report['stages'])
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return 0 if report['all_bench_stages_passed'] else 1
if __name__=='__main__':raise SystemExit(main())
