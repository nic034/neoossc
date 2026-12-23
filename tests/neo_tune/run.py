#!/usr/bin/env python3
"""Run the firmware + RTL bench. Optional paths are 320x224 RGB24 (.rgb) or green (.g8) frames."""
import argparse, os, shlex, subprocess as sp, tempfile
from pathlib import Path
here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('scenes',nargs='*',type=Path)
parser.add_argument('--replay',type=Path,help='write an RTL phase table for cpu.py')
parser.add_argument('--live',action='store_true',help='write moving frames for the unstable CPU test')
parser.add_argument('--source',type=Path,default=here/'mame.g8')
args = parser.parse_args()
with tempfile.TemporaryDirectory(prefix='neo-bench-') as td:
    obj = Path(td)/'obj'
    sp.run([*shlex.split(os.environ.get("VERILATOR","verilator")), "--cc", "--exe",
            "--build","-j","2","--top-module","neo_tune","--Mdir",obj,
            "-CFLAGS","-std=c++17",here.parents[1]/'rtl/neo_tune.v',here/'bench.cpp'],check=True)
    sp.run([obj/'Vneo_tune',here/'mame.g8'],check=True)
    if args.replay:
        sp.run([obj/'Vneo_tune',args.source,'--live' if args.live else '--replay',args.replay],check=True)
    for path in args.scenes:
        for mode in ('external', '--factory'):
            sp.run([obj/'Vneo_tune',path,mode],check=True)
