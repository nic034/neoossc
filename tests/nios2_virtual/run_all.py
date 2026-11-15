"""Run the consolidated v8 regression with one command on Windows and Linux."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--gui', action='store_true')
    args = parser.parse_args()
    tests = ['run_tests.py', 'test_multifirmware.py', 'test_qualification.py',
             'test_v7_pipeline.py', 'test_v8_rtl.py', 'test_elf_loader.py', 'test_target_bitfunx.py']
    if args.gui:
        tests += ['gui_smoke_v7.py', 'gui_smoke_v8.py', 'gui_guest_v8.py']
    results = []
    for test in tests:
        start = time.monotonic()
        try:
            proc = subprocess.run([sys.executable, str(Path(__file__).parent / test)],
                                  cwd=ROOT, capture_output=True, text=True, timeout=90)
            result = dict(test=test, status='PASS' if proc.returncode == 0 else 'FAIL',
                          returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
        except subprocess.TimeoutExpired:
            result = dict(test=test, status='FAIL', reason='timeout after 90 seconds')
        result['seconds'] = round(time.monotonic() - start, 3)
        results.append(result)
        print(test + ': ' + result['status'], flush=True)
    report = dict(status='PASS' if all(x['status'] == 'PASS' for x in results) else 'FAIL',
                  source_version='v10', tests=results, firmware_stock_112_booted=False,
                  hdl_simulated=False, flash_permission=False)
    target = ROOT / 'validation/nios2_virtual/consolidated_v8.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2), encoding='utf-8')
    return 0 if report['status'] == 'PASS' else 1

if __name__ == '__main__':
    sys.exit(main())
