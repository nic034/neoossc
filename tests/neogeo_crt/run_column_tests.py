#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the actual column-building loop with the real configuration layout.
This isolates register construction; it is not a complete controller build.
"""
import os
from pathlib import Path
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/'software/sys_controller'

def run():
    source=(APP/'av_controller.c').read_text()
    start=source.index('    for (i=0; i<10; i++) {',source.index('// construct custom/default scanline overlay'))
    opening=source.index('{',start)
    depth=1;end=opening+1
    while depth:
        depth += (source[end]=='{')-(source[end]=='}');end+=1
    loop=source[start:end]
    wrapper='''#include "avconfig.h"
#include "sc_config_regs.h"
void build_columns(const avconfig_t *avconfig,sl_config2_reg *lo,sl_config3_reg *hi){
int i;sl_config2_reg sl_config2=*lo;sl_config3_reg sl_config3=*hi;
'''+loop+'\n*lo=sl_config2;*hi=sl_config3;\n}\n'
    includes=[APP/'inc',APP/'config',APP/'ic_drivers/it6613',ROOT/'software/sys_controller_bsp/HAL/inc',ROOT/'ip/sc_config/inc']
    flags=['-std=gnu11','-fshort-enums','-Wall','-Wextra','-Werror','-Wno-unused-function','-Wno-unused-variable']
    with tempfile.TemporaryDirectory(prefix='neoossc-columns-') as directory:
        tmp=Path(directory);(tmp/'columns.c').write_text(wrapper)
        for name,options in [('debug',['-O0','-g','-fsanitize=address,undefined','-fno-pie','-no-pie']),('release',['-Os'])]:
            output=tmp/name
            subprocess.run([os.environ.get('CC','gcc'),*flags,*options,*['-I'+str(p) for p in includes],
                str(tmp/'columns.c'),str(ROOT/'tests/neogeo_crt/test_columns.c'),'-o',str(output)],check=True)
            env=os.environ.copy();env['ASAN_OPTIONS']='detect_leaks=0';env['UBSAN_OPTIONS']='halt_on_error=1'
            subprocess.run([str(output)],env=env,check=True)
if __name__=='__main__':run()
