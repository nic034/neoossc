/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "av_controller.h"
#include "menu.h"
#include "neogeo_video.h"
extern mode_data_t video_modes_plm[];
extern const int num_video_modes_plm;
extern const shmask_data_arr* shmask_data_arr_list[];
extern const menu_t menu_neogeo_frame;
extern const menu_t menu_main,menu_neogeo_color;
extern avmode_t cm;
extern alt_u8 update_cur_vm,vm_edit;
extern alt_u16 tc_h_mask;
extern unsigned test_mask_count;
extern void load_mask(unsigned,unsigned,uint16_t[16][16]);
int main(int argc,char**argv) {
 unsigned applications=0,engine_cases=0,mask_words=0;
 for(unsigned seed=0;seed<256;seed++)for(unsigned group=1;group<=2;group++){
  mode_data_t m,before,expected;memset(&m,seed,sizeof(m));
  m.timings.h_active=320;m.timings.interlaced=0;m.group=group;m.flags=MODE_L2_320_COL;
  before=m;expected=m;expected.mask.h=8;
  assert(neogeo_frame_apply(&m,304)==0);assert(!memcmp(&m,&expected,sizeof(m)));
  assert(neogeo_frame_apply(&m,304)==0);assert(!memcmp(&m,&expected,sizeof(m)));
  expected.mask.h=0;assert(neogeo_frame_apply(&m,320)==0);assert(!memcmp(&m,&expected,sizeof(m)));
  m=before;assert(neogeo_frame_apply(&m,305)<0);assert(!memcmp(&m,&before,sizeof(m)));applications++;
 }
 assert(neogeo_frame_apply(NULL,304)<0);
 for(unsigned width=304;width<=320;width+=16) {
  mode_data_t m={0};m.group=GROUP_240P;m.flags=MODE_L2_320_COL;m.timings.h_active=320;
  assert(neogeo_display_apply(&m,width)==0);
  assert(m.timings.h_total==384&&m.timings.v_total==264&&m.timings.v_active==224);
  assert(m.mask.h==(320-width)/2&&m.timings.h_active==320);
  mode_data_t before=m;assert(neogeo_display_apply(&m,305)<0);
  assert(!memcmp(&m,&before,sizeof(m)));
  m.group=GROUP_288P;before=m;assert(neogeo_display_apply(&m,width)<0);
  assert(!memcmp(&m,&before,sizeof(m)));
 }
 assert(neogeo_effect_config(NULL,1)==0);
 for(unsigned seed=0;seed<256;seed++){
  avconfig_t c={0};c.ng_gamma=seed;c.ng_levels=seed^1;c.ng_soften=seed^2;
  unsigned expected=(c.ng_gamma<=3?c.ng_gamma:0)|((c.ng_levels<=3?c.ng_levels:0)<<2)|((c.ng_soften<=3?c.ng_soften:0)<<4);
  assert(neogeo_effect_config(&c,1)==expected);assert(neogeo_effect_config(&c,0)==0);
  misc_config_reg r={.data=0};r.neogeo_effect=expected;
  assert(r.data==(expected<<25));
 }
 /* Production n3r accepts 240p only in this framing loop. */
 for(unsigned mult=2;mult<=6;mult++){
  set_default_vm_table();avconfig_t c={0};c.pm_240p=mult-1;
  c.l2_mode=3;c.l3_mode=4;c.l4_mode=c.l5_mode=c.l6_mode=3;
  mode_data_t input={0},output={0};vm_proc_config_t conf={0};
  input.timings.v_total=264;input.timings.v_hz_x100=5960;
  input.timings.h_synclen=28;
  int id=get_pure_lm_mode(&c,&input,&output,&conf);assert(id>=0);
  assert(video_modes_plm[id].timings.h_active==320);
  mode_data_t before=video_modes_plm[id];
  cm.sync_active=1;cm.progressive=1;cm.avinput=AV1_RGBs;cm.id=id;vm_edit=id;update_cur_vm=0;
  assert(menu_neogeo_frame.items[1].fun.f()==0);assert(update_cur_vm==1&&tc_h_mask==8);
  before.mask.h=8;assert(!memcmp(&before,&video_modes_plm[id],sizeof(before)));
  memset(&input,0,sizeof(input));memset(&output,0,sizeof(output));memset(&conf,0,sizeof(conf));
  input.timings.v_total=264;input.timings.v_hz_x100=5960;input.timings.h_synclen=28;
  assert(get_pure_lm_mode(&c,&input,&output,&conf)==id);
  assert(conf.x_start_lb==8);assert(conf.x_size==304*(conf.x_rpt+1));
  assert(menu_neogeo_frame.items[0].fun.f()==0);assert(video_modes_plm[id].mask.h==0);
  /* Both permitted RGBS paths, then reject all other inputs without mutation. */
  cm.avinput=AV3_RGBs;assert(menu_neogeo_frame.items[1].fun.f()==0);
  before=video_modes_plm[id];update_cur_vm=0;cm.avinput=AV3_RGBHV;
  assert(menu_neogeo_frame.items[0].fun.f()==1);assert(!update_cur_vm);assert(!memcmp(&before,&video_modes_plm[id],sizeof(before)));
  cm.avinput=AV1_RGBs;cm.sync_active=0;assert(menu_neogeo_frame.items[0].fun.f()==1);
  cm.sync_active=1;cm.progressive=0;assert(menu_neogeo_frame.items[0].fun.f()==1);
  cm.progressive=1;cm.id=-1;assert(menu_neogeo_frame.items[0].fun.f()==1);
  cm.id=num_video_modes_plm;assert(menu_neogeo_frame.items[0].fun.f()==1);
  engine_cases++;
 }
 /* Exercise preserved 480p with different 240p selector values. */
 for(unsigned mult=0;mult<3;mult++)for(unsigned sampling=0;sampling<3;sampling++){
  set_default_vm_table();avconfig_t c={0};c.pm_480p=mult;c.s480p_mode=sampling;
  c.l2_mode=3;c.l3_mode=4;
  mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=525;in.timings.v_hz_x100=5994;in.timings.h_synclen=sampling==2?96:62;
  int id=get_pure_lm_mode(&c,&in,&out,&cfg);
  assert(id>=0 && in.group==GROUP_480P && in.timings.v_active==480);
  assert(!out.timings.interlaced && cfg.y_rpt==mult);
  if(mult<2 && sampling==1)assert(in.vic==HDMI_480p60);
  if(mult<2 && sampling==2)assert(in.vic==HDMI_640x480p60);
  engine_cases++;
 }
 /* Rejected families and malformed legacy selectors must not be reinterpreted. */
 const unsigned denied[]={0,312,449,625,750,1125};
 for(unsigned i=0;i<sizeof(denied)/sizeof(denied[0]);i++){
  avconfig_t c={0};mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=denied[i];in.timings.v_hz_x100=6000;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg)<0);
 }
 {avconfig_t c={0};mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=525;in.timings.interlaced=1;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg)<0);
  in.timings.interlaced=0;c.pm_480p=255;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg)<0);}
 mode_data_t bad={0};bad.timings.h_active=320;bad.group=GROUP_240P;
 assert(neogeo_frame_apply(&bad,304)<0);bad.flags=MODE_L2_320_COL;
 bad.timings.h_active=384;assert(neogeo_frame_apply(&bad,304)<0);
 bad.timings.h_active=320;bad.timings.interlaced=1;assert(neogeo_frame_apply(&bad,304)<0);
 bad.timings.interlaced=0;bad.group=GROUP_480P;assert(neogeo_frame_apply(&bad,304)<0);
 assert(test_mask_count==13);
 for(unsigned id=10;id<=12;id++)for(unsigned strength=0;strength<16;strength++){
  const shmask_data_arr* a=shmask_data_arr_list[id];uint16_t out[16][16]={{0}};load_mask(id,strength,out);
  assert(a->iv_x==(id==12?5:2));assert(a->iv_y==(id==10?0:3));
  for(unsigned y=0;y<=a->iv_y;y++)for(unsigned x=0;x<=a->iv_x;x++){
   assert((out[y][x]&0xf0)==0);assert((out[y][x]&0xf)>=8);
   assert((out[y][x]&0x700)==(a->v[y][x]&0x700));
   if(strength==15)assert(out[y][x]==a->v[y][x]);
   mask_words++;
  }
 }
 for(unsigned i=0;i<menu_neogeo_frame.num_items;i++)assert(strlen(menu_neogeo_frame.items[i].name)<=16);
 assert(menu_main.num_items==6);assert(menu_neogeo_color.num_items==3);
 for(unsigned i=0;i<menu_main.num_items;i++)assert(strlen(menu_main.items[i].name)<=16);
 for(unsigned i=0;i<menu_neogeo_color.num_items;i++){
  const menuitem_t* item=&menu_neogeo_color.items[i];
  assert(strlen(item->name)<=16);assert(item->type==OPT_AVCONFIG_SELECTION);
  assert(item->sel.min==0&&item->sel.max==3);
 }
 fprintf(stderr,"PASS: %u isolated frame configurations, %u actual mode-engine/UI cases, %u production mask words\n",applications,engine_cases,mask_words);
 if(argc==2){
  FILE* f=fopen(argv[1],"w");assert(f);
  for(unsigned id=10;id<=12;id++){
   const shmask_data_arr* a=shmask_data_arr_list[id];
   fprintf(f,"%u %u\n",a->iv_x+1,a->iv_y+1);
   for(unsigned y=0;y<=a->iv_y;y++)for(unsigned x=0;x<=a->iv_x;x++)fprintf(f,"%u\n",a->v[y][x]);
  }
  assert(fclose(f)==0);
  char path[4096];assert(snprintf(path,sizeof(path),"%s.ui.tsv",argv[1])>0);
  f=fopen(path,"w");assert(f);
  const menu_t* pages[]={&menu_main,&menu_neogeo_color,&menu_neogeo_frame};
  for(unsigned p=0;p<3;p++)for(unsigned i=0;i<pages[p]->num_items;i++){
   const menuitem_t* item=&pages[p]->items[i];
   fprintf(f,"%u\t%s\t%s\n",p,item->name,item->type==OPT_AVCONFIG_SELECTION?item->sel.setting_str[0]:"");
  }
  assert(fclose(f)==0);
 }
}
