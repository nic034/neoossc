#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the integrated FIR bench rejects two intentional wiring defects."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[2]
MUTATIONS={
 'softening_disconnected':('.config_i(misc_config[30:25])',".config_i({2'b00, misc_config[28:25]})"),
 'history_crosses_borders':('.visible_i(DE_pp[PP_SRCSEL_START] & ~mask_enable_pp[PP_SRCSEL_START])',".visible_i(1'b1)"),
}
def main():
 for name,(before,after) in MUTATIONS.items():
  with tempfile.TemporaryDirectory(prefix='neoossc-fir-mutation-') as folder:
   root=Path(folder)
   for path in ('rtl','tests/video_rtl','tests/neogeo_pixel','software/sys_controller/inc'):
    shutil.copytree(ROOT/path,root/path)
   source=root/'rtl/scanconverter.v';text=source.read_text()
   if text.count(before)!=1:raise RuntimeError('mutation anchor changed: '+name)
   source.write_text(text.replace(before,after))
   result=subprocess.run([sys.executable,str(root/'tests/video_rtl/run_tests.py')],cwd=root,
     env=os.environ.copy(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=300)
   if result.returncode==0 or 'FIR pipeline mismatch' not in result.stdout:
    print(result.stdout);raise RuntimeError('mutation was not rejected by FIR check: '+name)
   print('PASS rejected '+name)
   for line in result.stdout.splitlines():
    if 'FIR pipeline mismatch' in line:print(line)
 return 0
if __name__=='__main__':raise SystemExit(main())
