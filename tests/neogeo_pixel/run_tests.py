#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix='neoossc-pixel-') as folder:
    obj=Path(folder)/'obj'
    command=shlex.split(os.environ.get('VERILATOR','verilator'))+[
        '--cc','--exe','--build','-j','2','--top-module','neogeo_pixel','--Mdir',str(obj),
        '-Wno-fatal',str(ROOT/'rtl/neogeo_pixel.v'),str(ROOT/'tests/neogeo_pixel/test_pixel.cpp')]
    result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    if result.returncode:print(result.stdout);raise SystemExit(result.returncode)
    args=[os.environ['NEOOSSC_COLOR_PREVIEW']] if os.environ.get('NEOOSSC_COLOR_PREVIEW') else []
    subprocess.run([str(obj/'Vneogeo_pixel'),*args],check=True)
