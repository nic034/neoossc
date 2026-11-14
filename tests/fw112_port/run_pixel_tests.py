#!/usr/bin/env python3
"""Run the existing independent pixel oracle against a chosen candidate RTL."""
import argparse,os,shlex,subprocess,tempfile
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--candidate',type=Path,required=True);a=p.parse_args()
here=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='ng112-pixel-') as folder:
 obj=Path(folder)/'obj'
 cmd=shlex.split(os.environ.get('VERILATOR','verilator'))+['--cc','--exe','--build','-j','2','--top-module','neogeo_pixel','--Mdir',str(obj),'-Wno-fatal',str((a.candidate/'rtl/neogeo_pixel.v').resolve()),str(here.parent/'neogeo_pixel/test_pixel.cpp')]
 r=subprocess.run(cmd,capture_output=True,text=True)
 if r.returncode:print(r.stdout+r.stderr);raise SystemExit(r.returncode)
 subprocess.run([str(obj/'Vneogeo_pixel')],check=True)
