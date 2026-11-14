#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Execute the production digital frontend using normalized AES timing fixtures."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix='neoossc-sync-') as folder:
    obj=Path(folder)/'obj'
    command=shlex.split(os.environ.get('VERILATOR','verilator'))+[
        '--cc','--exe','--build','-j','2','--top-module','tvp7002_frontend',
        '--Mdir',str(obj),'-Wno-fatal',str(ROOT/'rtl/tvp7002_frontend.v'),
        str(ROOT/'tests/sync_rtl/test_aes.cpp')]
    result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    if result.returncode:
        print(result.stdout);raise SystemExit(result.returncode)
    print('Frontend compiled with Verilator; synthesis/timing closure not checked',flush=True)
    subprocess.run([str(obj/'Vtvp7002_frontend')],check=True)
