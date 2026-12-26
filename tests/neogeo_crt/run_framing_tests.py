#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile real framing callbacks, mode engine and mask uploader on host.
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
    callbacks=menu[menu.index('static int neogeo_frame(unsigned'):menu.index('/* n3aes: English RGBS home')]
    timing_select=menu[menu.index('static void n3_select_aes_timing('):menu.index('MENU(menu_lm,')]
    timing_menu=menu[menu.index('MENU(menu_lm,'):menu.index('MENU(menu_output,')]
    vm_select=menu[menu.index('static void vm_select() {'):menu.index('static void vm_tweak(')]
    display_actions=menu[menu.index('static int n3_display('):menu.index('static int n3_mask(')]
    display_menu=menu[menu.index('MENU(menu_n3_displays,'):menu.index('static int boot_last_toggle(')]
    sync_actions=menu[menu.index('static int n3_sync_aes('):menu.index('static int n3_display(')]
    sync_menu=menu[menu.index('static uint8_t tune_target;'):menu.index('static int start_tune(void);')]+block(menu,menu.index('MENU(menu_n3_sync,')) + '))'
    mask_actions=menu[menu.index('static int n3_mask(unsigned'):menu.index('MENU(menu_n3_source,')]
    mask_menu=menu[menu.index('MENU(menu_n3_masks,'):menu.index('MENU(menu_n3_look,')]
    home=menu[menu.index('MENU(menu_diagnostics,'):menu.index('menunavi navi[]')]
    allmenus=menu+'\n'+(APP/'src/neogeo_menu.c').read_text()
    graph={};bodies={}
    for match in re.finditer(r'MENU\((menu_\w+),',allmenus):
        body=block(allmenus,match.start())
        bodies[match[1]]=body
        graph[match[1]]=re.findall(r'&(menu_\w+)',body)
        if 'AUDIO_MENU' in body:graph[match[1]].append('menu_audio')
    def depth(name,path=()):
        assert name not in path,'menu cycle'
        return 1+max([depth(child,(*path,name)) for child in graph[name]],default=0)
    assert depth('menu_main')<=5
    reachable=set();todo=['menu_main']
    while todo:
        current=todo.pop()
        if current in reachable:continue
        reachable.add(current);todo.extend(graph[current])
    assert 'menu_advanced' not in reachable and 'menu_compatibility' not in reachable
    assert {'menu_audio','menu_vinput_opt','menu_postproc','menu_advtiming'} <= reachable
    for current in reachable:
        labels=re.findall(r'^\s*\{\s*(?:LNG\("([^"]+)"[^\n]*?\)|"([^"]+)")',bodies[current],re.M)
        assert all(len(english or plain)<=16 for english,plain in labels), current
    assert 'navlvl+1 >= sizeof(navi)/sizeof(navi[0])' in menu
    with tempfile.TemporaryDirectory(prefix='neoossc-framing-') as folder:
        p=Path(folder);(p/'system.h').write_text('/* mode engine does not use host MMIO */\n')
        mask_test=p/'test_mask_reader'
        subprocess.run([base.CC,'-std=c99','-Wall','-Werror','-I',str(APP/'inc'),
                        str(Path(__file__).with_name('test_mask_reader.c')),'-o',str(mask_test)],check=True)
        subprocess.run([str(mask_test)],check=True)
        print('PASS: bounded 16x16 mask records and invalid input rejection')
        fixture='''#include <stddef.h>
#include "menu.h"
#include "av_controller.h"
#include "neogeo_video.h"
#include "neogeo_menu.h"
#include "neogeo_presets.h"
#include "neo_rate.h"
#include <string.h>
#define LCD_ROW_LEN 16
char menu_row2[LCD_ROW_LEN+1];
extern mode_data_t video_modes_plm[];extern const int num_video_modes_plm;
avmode_t cm;avconfig_t tc;alt_u8 vm_edit,vm_sel,update_cur_vm;
alt_u16 tc_h_samplerate,tc_h_samplerate_adj,tc_h_synclen,tc_h_bporch,tc_h_active;
alt_u16 tc_v_synclen,tc_v_bporch,tc_v_active,tc_h_mask,tc_v_mask,tc_sampler_phase;
void set_func_ret_msg(char *s){(void)s;}
static void value_disp(alt_u8 v){(void)v;}
static void sl_str_disp(alt_u8 v){(void)v;}
static void vm_tweak(alt_u16 *v){(void)v;}
static const arg_info_t duration_arg={0},resolution_arg={0};
static int start_resolution(void){return 43;}
static int start_diag_capture(void){return 0;}
static int start_info_pages(void){return 0;}
/* Menu routing marker. tests/neo_tune/cpu.py executes the firmware callback. */
static int start_tune(void){return 42;}
void neogeo_reset_mask_ab(void){}
int neogeo_toggle_mask_ab(void){return 0;}
static const char* const mask_color_desc[]={"Black","Blue","Green","Cyan","Red","Magenta","Yellow","White"};
#define OPT_WRAP 1
#define OPT_NOWRAP 0
'''+ '\n'.join(re.findall(r'static const char\* const (?:ng_\w+|pm_240p|pm_480i|l5_fmt)_desc\[\] = .*?;',menu))+'\n'+callbacks+'''
/* Legacy pages are link fixtures, their bodies are outside this harness. */
const menu_t menu_scanlines={0},menu_postproc={0},menu_sync={0},menu_vinput_opt={0},menu_settings={0},menu_advanced={0},menu_advtiming={0};
const menu_t menu_n3_source={0},menu_n3_presets={0},menu_n3_format={0},menu_n3_look={0},menu_n3_expert={0};
'''+vm_select+timing_select+timing_menu+sync_actions+sync_menu+display_actions+display_menu+mask_actions+mask_menu+home+'\n#include "'+str(APP/'src/shmask_arrays.c')+'"\n'+'''
static shmask_data_arr custom;
unsigned test_mask_count=SHMASKS_SIZE;
void load_mask(unsigned id, unsigned strength, shmask_array *output,
               unsigned *iv_x, unsigned *iv_y)
{
    custom.iv_x = custom.iv_y = 15;
    for (unsigned y=0; y<16; ++y)
        for (unsigned x=0; x<16; ++x)
            custom.v[y][x] = (y<<7) | (x<<3);

    const shmask_preset_t mask = shmask_lookup(id, &custom);
    *iv_x = mask.iv_x;
    *iv_y = mask.iv_y;
    shmask_upload(output, mask, &custom, id, strength);
}
'''
        (p/'fixture.c').write_text(fixture)
        includes=[*base.INCLUDES,p,ROOT/'ip/sc_config/inc',ROOT/'ip/osd_generator/inc',ROOT/'ip/pll_reconfig/inc']
        for name,opts in [('sanitized',['-O0','-g','-fsanitize=address,undefined','-fno-pie','-no-pie']),('release',['-Os']),('old_jp_flag',['-Os','-DOSDLANG_JP'])]:
            exe=p/name
            subprocess.run([base.CC,*base.FLAGS,'-Wno-sign-compare','-Wno-format-truncation','-Dsniprintf=snprintf',*opts,
                *['-I'+str(i) for i in includes],str(p/'fixture.c'),str(APP/'src/neogeo_video.c'),
                str(APP/'src/video_modes.c'),str(APP/'src/neogeo_menu.c'),str(APP/'src/neogeo_presets.c'),str(ROOT/'tests/neogeo_crt/test_framing.c'),'-o',str(exe)],check=True)
            env=os.environ.copy();env['ASAN_OPTIONS']='detect_leaks=0';env['UBSAN_OPTIONS']='halt_on_error=1'
            subprocess.run([str(exe),*sys.argv[1:]],check=True,env=env)
    assert 'shmask_upload(&sc->shmask_data_array, shmask, &c_shmask.arr,' in controller
    assert 'src/neogeo_video.c' in (APP/'Makefile').read_text()
    assert '&menu_neogeo_frame, NULL' in menu
    assert '"NG RGB grille", "NG slot mask", "NG shadow mask", "Balanced RGB", "NG BGR stripe"' in menu
    print('PASS: actual home/color tables, bounded navigation graph and guard')
    userdata=(APP/'src/userdata.c').read_text()
    for index,field in enumerate(('ng_gamma','ng_levels','ng_soften','ng_wide_sync','ng_sync_policy'),70):
        assert f'UDE_ITEM({index}, 122, tc.{field})' in userdata
        assert f'tc.{field} = 0;' in userdata
    assert 'if (hdr->type==UDE_PROFILE) reset_neoossc_profile_fields();' in userdata
    assert 'misc_config.neogeo_effect = neogeo_effect_config(avconfig,' in controller
    assert 'neogeo_aes_signal_supported(cm.avinput, cm.progressive,' in controller
    assert 'valid_mode = totlines && pcnt_field >= totlines && check_linecnt(progressive, totlines);' in controller
    assert 'rtl/neogeo_pixel.v' in (ROOT/'ossc.qsf').read_text()
    print('PASS: color profile map, older-profile bypass reset, RGBS gate and FPGA source list')
    print('PASS: mask IDs appended, framing root entry and source integration')
if __name__=='__main__':run()
