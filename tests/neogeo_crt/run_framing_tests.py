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
    callbacks=menu[menu.index('static int neogeo_frame(unsigned'):menu.index('MENU(menu_advanced,')]
    table=re.search(r'const shmask_data_arr\* shmask_data_arr_list\[\].*?;',controller)[0]
    loop=block(controller,controller.index('        for (p=0; p<=shmask_data_arr_ptr->iv_y; p++)'))
    home=menu[menu.index('MENU(menu_main,'):menu.index('// Five levels:')]
    allmenus=menu+'\n'+(APP/'src/neogeo_menu.c').read_text()
    graph={}
    for match in re.finditer(r'MENU\((menu_\w+),',allmenus):
        body=block(allmenus,match.start())
        graph[match[1]]=re.findall(r'&(menu_\w+)',body)
        if 'AUDIO_MENU' in body:graph[match[1]].append('menu_audio')
    def depth(name,path=()):
        assert name not in path,'menu cycle'
        return 1+max([depth(child,(*path,name)) for child in graph[name]],default=0)
    assert depth('menu_main')<=5
    assert 'navlvl+1 >= sizeof(navi)/sizeof(navi[0])' in menu
    with tempfile.TemporaryDirectory(prefix='neoossc-framing-') as folder:
        p=Path(folder);(p/'system.h').write_text('/* mode engine does not use host MMIO */\n')
        fixture='''#include <stddef.h>
#include "menu.h"
#include "av_controller.h"
#include "neogeo_video.h"
#include "neogeo_menu.h"
extern mode_data_t video_modes_plm[];extern const int num_video_modes_plm;
avmode_t cm;avconfig_t tc;alt_u8 vm_edit,update_cur_vm;alt_u16 tc_h_mask;
void set_func_ret_msg(char *s){(void)s;}
static void value_disp(alt_u8 v){(void)v;}
static const char* const mask_color_desc[]={"Black","Blue","Green","Cyan","Red","Magenta","Yellow","White"};
#define OPT_WRAP 1
#define OPT_NOWRAP 0
'''+ '\n'.join(re.findall(r'static const char\* const ng_\w+_desc\[\] = .*?;',menu))+'\n'+callbacks+'''
/* Legacy pages are link fixtures, their bodies are outside this harness. */
const menu_t menu_scanlines={0},menu_postproc={0},menu_sync={0},menu_settings={0},menu_advanced={0};
const menu_t menu_n3_source={0},menu_n3_presets={0},menu_n3_format={0},menu_n3_look={0},menu_n3_sync={0};
'''+home+'\nc_shmask_t c_shmask;\n#include "'+str(APP/'src/shmask_arrays.c')+'"\n'+table+'''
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
                str(APP/'src/video_modes.c'),str(APP/'src/neogeo_menu.c'),str(APP/'src/neogeo_presets.c'),str(ROOT/'tests/neogeo_crt/test_framing.c'),'-o',str(exe)],check=True)
            env=os.environ.copy();env['ASAN_OPTIONS']='detect_leaks=0';env['UBSAN_OPTIONS']='halt_on_error=1'
            subprocess.run([str(exe),*sys.argv[1:]],check=True,env=env)
    assert table.index('&c_shmask.arr')<table.index('&shmask_ng_rgb')
    assert 'src/neogeo_video.c' in (APP/'Makefile').read_text()
    assert '&menu_neogeo_frame, NULL' in menu
    assert '"NG RGB grille", "NG slot mask", "NG shadow mask"' in menu
    print('PASS: actual home/color tables, bounded navigation graph and guard')
    userdata=(APP/'src/userdata.c').read_text()
    for index,field in enumerate(('ng_gamma','ng_levels','ng_soften'),70):
        assert f'UDE_ITEM({index}, 122, tc.{field})' in userdata
    assert userdata.count('if (hdr.type == UDE_PROFILE) { tc.ng_gamma=0; tc.ng_levels=0; tc.ng_soften=0; }')==2
    assert 'misc_config.neogeo_effect = neogeo_effect_config(avconfig,' in controller
    assert '(cm.avinput == AV1_RGBs || cm.avinput == AV3_RGBs)' in controller
    assert 'rtl/neogeo_pixel.v' in (ROOT/'ossc.qsf').read_text()
    print('PASS: color profile map, older-profile bypass reset, RGBS gate and FPGA source list')
    print('PASS: mask IDs appended, framing root entry and source integration')
if __name__=='__main__':run()
