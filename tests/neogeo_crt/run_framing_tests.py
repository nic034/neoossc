#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile real framing callbacks, mode engine and mask-loading loop on host.
No MMIO: only the new menu table is linked; display calls are host fixtures.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import sys
import run_tests as base
ROOT=base.ROOT;APP=base.APP
def block(source,start):
    pos=source.index('{',start);end=pos+1;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]
def run():
    menu=(APP/'src/menu.c').read_text();controller=(APP/'av_controller.c').read_text()
    callbacks=menu[menu.index('static int neogeo_frame(unsigned'):menu.index('MENU(menu_main,')]
    table=re.search(r'const shmask_data_arr\* shmask_data_arr_list\[\].*?;',controller)[0]
    loop=block(controller,controller.index('        for (p=0; p<=shmask_data_arr_ptr->iv_y; p++)'))
    with tempfile.TemporaryDirectory(prefix='neoossc-framing-') as folder:
        p=Path(folder);(p/'system.h').write_text('/* mode engine does not use host MMIO */\n')
        fixture='''#include <stddef.h>
#include "menu.h"
#include "av_controller.h"
#include "neogeo_video.h"
extern mode_data_t video_modes_plm[];extern const int num_video_modes_plm;
avmode_t cm;avconfig_t tc;alt_u8 vm_edit,update_cur_vm;alt_u16 tc_h_mask;
void set_func_ret_msg(char *s){(void)s;}
static void value_disp(alt_u8 v){(void)v;}
static const char* const mask_color_desc[]={"Black","Blue","Green","Cyan","Red","Magenta","Yellow","White"};
#define OPT_WRAP 1
#define OPT_NOWRAP 0
'''+callbacks+'\nc_shmask_t c_shmask;\n#include "'+str(APP/'src/shmask_arrays.c')+'"\n'+table+'''
unsigned test_mask_count=sizeof(shmask_data_arr_list)/sizeof(shmask_data_arr_list[0]);
void load_mask(unsigned id,unsigned strength,uint16_t output[16][16]){
struct {struct {uint16_t data[16][16];} shmask_data_array;} value={0},*sc=&value;
const shmask_data_arr* shmask_data_arr_ptr=shmask_data_arr_list[id];
avconfig_t cfg={0};cfg.shmask_str=strength;avconfig_t *avconfig=&cfg;int p,t;
'''+loop+'''
for(p=0;p<16;p++)for(t=0;t<16;t++)output[p][t]=value.shmask_data_array.data[p][t];
}
'''
        (p/'fixture.c').write_text(fixture)
        includes=[*base.INCLUDES,p,ROOT/'ip/sc_config/inc',ROOT/'ip/osd_generator/inc',ROOT/'ip/pll_reconfig/inc']
        for name,opts in [('sanitized',['-O0','-g','-fsanitize=address,undefined','-fno-pie','-no-pie']),('release',['-Os'])]:
            exe=p/name
            subprocess.run([base.CC,*base.FLAGS,'-Wno-sign-compare','-Wno-format-truncation','-Dsniprintf=snprintf',*opts,
                *['-I'+str(i) for i in includes],str(p/'fixture.c'),str(APP/'src/neogeo_video.c'),
                str(APP/'src/video_modes.c'),str(ROOT/'tests/neogeo_crt/test_framing.c'),'-o',str(exe)],check=True)
            env=os.environ.copy();env['ASAN_OPTIONS']='detect_leaks=0';env['UBSAN_OPTIONS']='halt_on_error=1'
            subprocess.run([str(exe),*sys.argv[1:]],check=True,env=env)
    assert table.index('&c_shmask.arr')<table.index('&shmask_ng_rgb')
    assert 'src/neogeo_video.c' in (APP/'Makefile').read_text()
    assert '&menu_neogeo_frame, NULL' in menu
    assert '"NG RGB grille", "NG slot mask", "NG shadow mask"' in menu
    print('PASS: mask IDs appended, framing root entry and source integration')
if __name__=='__main__':run()
