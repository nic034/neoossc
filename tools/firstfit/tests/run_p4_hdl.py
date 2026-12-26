#!/usr/bin/env python3
"""Apply P4 in a disposable Git worktree; run the existing actual scaler tests.
Never modify the checkout. Needs git, Verilator and a C++ compiler. No BIN.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

BASE='0ee4cddb862c1b9c668a69cb9e2492edcf4d4bcb'
BLOB='2b37d236362e6102652cb92267809659dcc19509'
PATCH=Path(__file__).resolve().parents[1]/'P4_scanlines_masks.patch'

def git(root,*args,**kw):
    return subprocess.run(['git','-C',str(root),*args],check=True,text=True,**kw)

def run(root):
    sha=git(root,'rev-parse',BASE+':rtl/scanconverter.v',capture_output=True).stdout.strip()
    if sha!=BLOB:
        raise ValueError('unexpected baseline RTL')
    with tempfile.TemporaryDirectory(prefix='neoossc-p4-') as tmp:
        dest=Path(tmp)/'worktree'
        git(root,'worktree','add','--detach',str(dest),BASE)
        try:
            git(dest,'apply','--check',str(PATCH))
            git(dest,'apply',str(PATCH))
            for study in ('0','1'):
                print(f'P4 scaler, gamma ROM study={study}',flush=True)
                subprocess.run([sys.executable,'tests/video_rtl/run_tests.py'],cwd=dest,
                    env=dict(os.environ,NEOOSSC_GAMMA_ROM_STUDY=study),check=True)
        finally:
            git(root,'worktree','remove','--force',str(dest))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True)
    run(p.parse_args().repo.resolve())
