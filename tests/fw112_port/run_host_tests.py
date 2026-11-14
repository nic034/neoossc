#!/usr/bin/env python3
"""Compile actual 1.12 menu additions and controller snippets with host stubs."""
import argparse,hashlib,os,re,subprocess,tempfile
from pathlib import Path

def block(text,name):
 a='/* NG112_'+name+'_BEGIN */';b='/* NG112_'+name+'_END */'
 if text.count(a)!=1 or text.count(b)!=1:raise ValueError('missing source anchor '+name)
 return text.split(a)[1].split(b)[0]
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--candidate',type=Path,required=True);a=p.parse_args();root=a.candidate.resolve()
 source=root/'software/sys_controller/ossc'
 controller=(source/'av_controller.c').read_text();menu=(source/'menu.c').read_text()
 harness=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "menu.h"
#include "neogeo112.h"
#define OPT_WRAP 1
ng112_settings_t ng112_settings;
static uint8_t ng112_applied_request;
enum { NO_CHANGE, SC_CONFIG_CHANGE, MODE_CHANGE, TX_MODE_CHANGE, ACTIVITY_CHANGE };
enum { AV1_RGBs=1, AV3_RGBs=7 };
static struct { unsigned sync_active, progressive, avinput; } cm;
typedef struct { unsigned lumacode_mode; } config_t;
static config_t config;
static struct { uint32_t data; } misc_config;
static unsigned poll(unsigned status) {
POLL
 return status;
}
static uint32_t apply(uint32_t old) {
 config_t *avconfig=&config;
 misc_config.data=old;
APPLY
 return misc_config.data;
}
MENU_BLOCK
int main(void) {
 unsigned cases=0;
 assert(menu_ng112.num_items==4);
 assert(ng112_pack(&ng112_settings)==0);
 for(unsigned item=0;item<3;item++) {
  menuitem_t *m=&menu_ng112.items[item];
  assert(m->type==OPT_AVCONFIG_SELECTION && m->sel.min==0 && m->sel.max==3);
  assert(strlen(m->name)<=16);
  for(unsigned v=0;v<4;v++)assert(strlen(m->sel.setting_str[v])<=16);
 }
 assert(menu_ng112.items[0].sel.data==&ng112_settings.gamma);
 assert(menu_ng112.items[1].sel.data==&ng112_settings.levels);
 assert(menu_ng112.items[2].sel.data==&ng112_settings.softening);
 for(unsigned cfg=0;cfg<64;cfg++)for(unsigned sync=0;sync<2;sync++)
 for(unsigned progressive=0;progressive<2;progressive++)for(unsigned input=0;input<10;input++)
 for(unsigned lumacode=0;lumacode<8;lumacode++) {
  ng112_settings=(ng112_settings_t){cfg&3,(cfg>>2)&3,cfg>>4};
  assert(ng112_pack(&ng112_settings)==cfg);
  cm.sync_active=sync;cm.progressive=progressive;cm.avinput=input;config.lumacode_mode=lumacode;
  uint32_t legacy=0x01abcdefu ^ (lumacode<<23);
  uint32_t result=apply(legacy|0xfc000000u);
  unsigned allowed=sync&&progressive&&(input==1||input==7)&&!lumacode;
  assert((result&0x03ffffffu)==(legacy&0x03ffffffu));
  assert((result>>26)==(allowed?cfg:0));
  assert(poll(NO_CHANGE)==NO_CHANGE);
  ng112_settings.gamma^=1;
  assert(poll(NO_CHANGE)==SC_CONFIG_CHANGE);
  for(unsigned priority=MODE_CHANGE;priority<=ACTIVITY_CHANGE;priority++)assert(poll(priority)==priority);
  apply(legacy);assert(poll(NO_CHANGE)==NO_CHANGE);
  cases++;
 }
 for(unsigned field=0;field<3;field++)for(unsigned invalid=4;invalid<256;invalid++) {
  ng112_settings=(ng112_settings_t){1,1,1};
  *menu_ng112.items[field].sel.data=invalid;
  assert(ng112_pack(&ng112_settings)==0);
 }
 assert(menu_ng112.items[3].type==OPT_FUNC_CALL);
 assert(menu_ng112.items[3].fun.f()==0);
 assert(ng112_pack(&ng112_settings)==0);
 printf("PASS FW112 host: %u controller states, actual menu/reset/poll snippets; invalid settings bypass\n",cases);
}
'''
 harness=harness.replace('POLL',block(controller,'POLL')).replace('APPLY',block(controller,'APPLY')).replace('MENU_BLOCK',block(menu,'MENU'))
 # The persisted format and updater must remain byte-for-byte official.
 baseline_hashes={
  'avconfig.h':'bfd3438ca7bb35ded063f6aac817fddb5dd4bbe2a24fca02ec0c7fb5d3da64be',
  'userdata.c':'69731de184f98ae6e913d1140eab660f0554c51596b595483b73f96aec82bdcb',
  'firmware.c':'b89318ef3a0063bcf026422fb54b79314473ef6f8ff1d9795ac5bc56b661c962',
 }
 for name,expected in baseline_hashes.items():
  if hashlib.sha256((source/name).read_bytes()).hexdigest()!=expected:
   raise ValueError('profile/updater baseline changed: '+name)
 with tempfile.TemporaryDirectory(prefix='ng112-host-') as folder:
  t=Path(folder);(t/'menu.h').write_bytes((source/'menu.h').read_bytes())
  (t/'neogeo112.h').write_bytes((source/'neogeo112.h').read_bytes())
  (t/'alt_types.h').write_text('#include <stdint.h>\ntypedef uint8_t alt_u8;typedef uint16_t alt_u16;\n')
  (t/'sysconfig.h').write_text('')
  (t/'controls.h').write_text('enum {RC_OK=1,RC_BACK,RC_UP,RC_DOWN,RC_LEFT,RC_RIGHT};\n')
  (t/'video_modes.h').write_text('typedef struct {unsigned unused;} mode_data_t;\n')
  (t/'test.c').write_text(harness)
  for name,flags in [('debug',['-O0','-fsanitize=address,undefined','-fno-sanitize-recover=all']),('release',['-O2'])]:
   subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-function',*flags,str(t/'test.c'),'-o',str(t/name)],check=True)
   env=os.environ.copy();env['ASAN_OPTIONS']=env.get('ASAN_OPTIONS','')+':detect_leaks=0'
   subprocess.run([str(t/name)],check=True,env=env)
 if not re.search(r'"Neo Geo \(RAM\) >".*&menu_ng112',menu):raise ValueError('missing root menu link')
 print('SCOPE: actual added menu tables/controller statements compiled with host type stubs; full menu navigation, target link and hardware not run')
if __name__=='__main__':main()
