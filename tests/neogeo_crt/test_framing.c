/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "av_controller.h"
#include "menu.h"
#include "neogeo_video.h"
#include "neogeo_presets.h"
#include "neo_rate.h"
extern mode_data_t video_modes_plm[];
extern const int num_video_modes_plm;
extern const menu_t menu_neogeo_frame;
extern const menu_t menu_main,menu_neogeo_color,menu_n3_masks,menu_n3_displays,menu_n3_sync,menu_lm;
extern avmode_t cm;
extern avconfig_t tc;
extern alt_u8 update_cur_vm,vm_edit;
extern alt_u16 tc_h_mask,tc_h_samplerate,tc_h_active,tc_v_active;
extern unsigned test_mask_count;
extern void load_mask(unsigned, unsigned, shmask_array *, unsigned *, unsigned *);

static unsigned check_masks(void)
{
    /* Fingerprints of the original dimensions and active words at 5f78b48. */
    static const uint32_t legacy[] = {
        0, 0xbaf19196, 0xb2553781, 0x0b469c7a, 0xc16cf8c4, 0x7526ad81,
        0x2a77d8b4, 0x0323d9ab, 0x04310379, 0, 0x4a66de1d, 0x9a3e0b32,
        0x055883d9
    };
    unsigned checked = 0;
    assert(test_mask_count == SHMASK_NG_BGR + 1);
    for (unsigned id = 1; id < SHMASK_BALANCED_RGB; ++id) {
        shmask_array full = {0};
        unsigned iv_x, iv_y;
        load_mask(id, 15, &full, &iv_x, &iv_y);
        uint32_t fingerprint = ((2166136261u ^ iv_x)*16777619u ^ iv_y)*16777619u;
        for (unsigned y = 0; y <= iv_y; ++y) {
            for (unsigned x = 0; x <= iv_x; ++x) {
                fingerprint = (fingerprint ^ full.data[y][x])*16777619u;
                if (id == SHMASK_CUSTOM)
                    assert(full.data[y][x] == ((y<<7) | (x<<3)));
            }
        }
        if (id == SHMASK_CUSTOM)
            assert(iv_x == 15 && iv_y == 15);
        else
            assert(fingerprint == legacy[id]);

        for (unsigned strength = 0; strength < 16; ++strength) {
            shmask_array actual = {0};
            unsigned x_max, y_max;
            load_mask(id, strength, &actual, &x_max, &y_max);
            assert(x_max == iv_x && y_max == iv_y);
            for (unsigned y = 0; y < 16; ++y) {
                for (unsigned x = 0; x < 16; ++x) {
                    if (x > iv_x || y > iv_y) {
                        assert(actual.data[y][x] == 0);
                        continue;
                    }
                    const unsigned word = full.data[y][x];
                    const unsigned boost = ((word >> 4) & 15)*(strength+1)/16;
                    const unsigned attenuation = (15-(word & 15))*(strength+1)/16;
                    const unsigned expected = (word & 0x700) | (boost<<4) | (15-attenuation);
                    assert(actual.data[y][x] == expected);
                    ++checked;
                }
            }
        }
    }

    const menuitem_t *action = NULL;
    for (unsigned i = 0; i < menu_n3_masks.num_items; ++i)
        if (strcmp(menu_n3_masks.items[i].name, "Balanced RGB") == 0)
            action = &menu_n3_masks.items[i];
    assert(action && action->type == OPT_FUNC_CALL && action->fun.f() == 0);
    assert(tc.shmask_mode == SHMASK_BALANCED_RGB);

    action = NULL;
    for (unsigned i = 0; i < menu_n3_masks.num_items; ++i)
        if (strcmp(menu_n3_masks.items[i].name, "BGR stripe") == 0)
            action = &menu_n3_masks.items[i];
    assert(action && action->type == OPT_FUNC_CALL && action->fun.f() == 0);
    assert(tc.shmask_mode == SHMASK_NG_BGR);
    for (unsigned strength = 0; strength < 16; ++strength) {
        shmask_array bgr = {0}, rgb = {0};
        unsigned bgr_x, bgr_y, rgb_x, rgb_y;
        load_mask(SHMASK_NG_BGR, strength, &bgr, &bgr_x, &bgr_y);
        load_mask(SHMASK_NG_RGB, strength, &rgb, &rgb_x, &rgb_y);
        assert(bgr_x == 2 && bgr_y == 0 && rgb_x == bgr_x && rgb_y == bgr_y);
        for (unsigned x = 0; x < 3; ++x)
            assert(bgr.data[0][x] == rgb.data[0][2-x]);
        checked += 3;
    }

    for (unsigned strength = 0; strength < 16; ++strength) {
        shmask_array actual = {0};
        unsigned iv_x, iv_y;
        load_mask(SHMASK_BALANCED_RGB, strength, &actual, &iv_x, &iv_y);
        assert(iv_x == 2 && iv_y == 0);
        for (unsigned channel = 0; channel < 3; ++channel) {
            unsigned sum = 0;
            for (unsigned x = 0; x < 3; ++x) {
                const unsigned word = actual.data[0][x];
                const unsigned selected = word & (0x400 >> channel);
                assert(!!selected == (x == channel));
                sum += selected ? 16 + ((word >> 4) & 15) : word & 15;
            }
            assert(sum == 3*16);
        }
        assert((actual.data[0][0] & 15) == 15-strength/4);
        checked += 3;
    }
    return checked;
}

static void check_beam(void)
{
    static const unsigned attenuation_at_max[5][6] = {
        {16, 0},
        {16, 0, 0},
        {16, 8, 0, 8},
        {16, 8, 0, 0, 8},
        {16, 12, 4, 0, 4, 12}
    };
    for (unsigned period = 2; period <= 6; ++period) {
        for (unsigned strength = 0; strength <= SCANLINESTR_MAX; ++strength) {
            for (unsigned bottom = 0; bottom <= 1; ++bottom) {
                const uint32_t lines = neogeo_beam_lines(period-1, strength, bottom);
                for (unsigned row = 0; row < 6; ++row) {
                    const unsigned shift = bottom ? period/2 : 0;
                    const unsigned max = row < period ? attenuation_at_max[period-2][(row+shift)%period] : 0;
                    const unsigned expected = (max*(strength+1)+8)/16;
                    const unsigned active = (lines >> (24+row)) & 1;
                    const unsigned encoded = (lines >> (4*row)) & 15;
                    assert(active == (expected != 0));
                    assert(encoded == (expected ? expected-1 : 0));
                }
            }
        }
    }
    assert(neogeo_beam_lines(-1, 15, 0) == 0);
    assert(neogeo_beam_lines(0, 15, 0) == 0);
    assert(neogeo_beam_lines(6, 15, 0) == 0);
    assert(neogeo_beam_lines(3, 16, 0) == 0);
    fputs("PASS: 160 beam scanline configurations and passthrough bypass\n", stderr);
}

extern const mode_data_t video_modes_plm_default[];
static void test_rate(void) {
    for(unsigned target=RATE_AES;target<=RATE_CPS2;target++) {
        unsigned cps=target==RATE_CPS2;
        for(unsigned mult=1;mult<=5;mult++) {
            set_default_vm_table();
            unsigned lines=cps?262:264;
            avmode_t source={.id=0,.avinput=AV1_RGBs,.sync_active=1,.progressive=1,
                             .totlines=lines,.pcnt_field=1728*lines};
            avconfig_t config={.pm_240p=mult,.ng_wide_sync=cps?NG_ARCADE:NG_WIDE_264};
            neo_rate_plan plan={0};
            const avconfig_t original=config;
            int id=-1;
            for(int i=0;i<num_video_modes_plm;i++)
                if(video_modes_plm[i].timings.v_total==lines &&
                   video_modes_plm[i].timings.h_total==(cps?512:384)) {id=i;break;}
            assert(id>=0);
            mode_data_t *mode=&video_modes_plm[id];
            mode->timings.h_total+=2;mode->timings.h_total_adj=5;
            mode->sampler_phase=13;
            mode_data_t saved=*mode;
#define STAGE() rate_stage(&plan,target,&source,&config,video_modes_plm,video_modes_plm_default,num_video_modes_plm)
            assert(STAGE()==RATE_READY && plan.active && plan.id==id);
            assert(rate_source(&plan,&source));
            assert(STAGE()==RATE_BAD_MODE);
            mode_data_t in={0},out={0}; vm_proc_config_t cfg={0};
            in.timings.v_total=lines;in.timings.v_hz_x100=5960;
            assert(get_pure_lm_mode(&config,&in,&out,&cfg,!cps)==id);
            assert(in.timings.h_total==(cps?512:384) && !in.timings.h_total_adj);
            assert(in.timings.h_active==(cps?384:320));
            mode->sampler_phase=11;
            source.pcnt_field+=lines*6;assert(!rate_source(&plan,&source));
            source.pcnt_field=1728*lines;
            rate_undo(&plan,video_modes_plm);
            assert(!memcmp(&saved,mode,sizeof(saved)) && !memcmp(&config,&original,sizeof(config)));
            mode->timings.h_backporch=255;
            assert(STAGE()==RATE_BAD_GEOMETRY);*mode=saved;
            source.progressive=0;assert(STAGE()==RATE_NEED_SYNC);source.progressive=1;
            source.totlines=312;assert(STAGE()==RATE_WRONG_LINES);source.totlines=lines;
            source.pcnt_field=1200*lines;assert(STAGE()==RATE_WRONG_LINES);source.pcnt_field=1728*lines;
            config.ng_wide_sync=cps?NG_WIDE_264:NG_ARCADE;
            assert(STAGE()==RATE_WRONG_PRESET);config=original;
            assert(!plan.active && !memcmp(&saved,mode,sizeof(saved)));
            source.id=id;source.avinput=AV3_RGBs;
            *mode=video_modes_plm_default[id];
            assert(STAGE()==RATE_READY);
            plan.active=0; // keep the optimized selector
            assert(STAGE()==RATE_READY && !plan.active);
#undef STAGE
        }
    }
    set_default_vm_table();
    puts("PASS: AES and CPS2 timing selection, guard rails and rollback, Line2x through Line6x");
}

int main(int argc,char**argv) {
 test_rate();
 unsigned applications=0,engine_cases=0;
 for(unsigned seed=0;seed<256;seed++){
  mode_data_t m,before,expected;memset(&m,seed,sizeof(m));
  m.timings.h_active=320;m.timings.interlaced=0;m.group=GROUP_240P;m.flags=MODE_L2_320_COL;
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
  assert(m.timings.h_total==384&&m.timings.v_total==264&&m.timings.v_active==224&&m.timings.v_hz_x100==5960);
  assert(m.mask.h==(320-width)/2&&m.timings.h_active==320);
  m.timings.h_active=319;
  assert(neogeo_display_apply(&m,width)==0 && m.timings.h_active==320);
  mode_data_t before=m;assert(neogeo_display_apply(&m,305)<0);
  assert(!memcmp(&m,&before,sizeof(m)));
  m.group=GROUP_288P;before=m;assert(neogeo_display_apply(&m,width)<0);
  assert(!memcmp(&m,&before,sizeof(m)));
 }
 assert(neogeo_effect_config(NULL,1)==0);
 for(unsigned input=0;input<AV_LAST;input++)
  for(unsigned lines=257;lines<=269;lines++)
   for(unsigned progressive=0;progressive<=1;progressive++) {
    const unsigned expected=(input==AV1_RGBs || input==AV3_RGBs) && progressive && lines>=260 && lines<=266;
    assert(!!neogeo_aes_signal_supported(input,progressive,lines,1716,27000000)==expected);
   }
 assert(!neogeo_aes_signal_supported(AV1_RGBs,1,264,1500,27000000));
 assert(!neogeo_aes_signal_supported(AV1_RGBs,1,264,2000,27000000));
 assert(!neogeo_aes_signal_supported(AV1_RGBs,1,264,1716,0));
 assert(strcmp(LNG("English", "Japanese"), "English")==0);
 set_default_vm_table();
 {int aes=-1;
  for(int i=0;i<num_video_modes_plm;i++)
   if(video_modes_plm[i].group==GROUP_240P &&
      (video_modes_plm[i].flags&MODE_L2_320_COL) &&
      video_modes_plm[i].timings.h_active==320) aes=i;
  assert(aes>=0 && video_modes_plm[aes].timings.h_total==384);
  assert(video_modes_plm[aes].timings.v_total==264 && video_modes_plm[aes].timings.v_active==224);
  assert(video_modes_plm[aes].timings.v_hz_x100==5960);
  assert(video_modes_plm[aes].flags&MODE_PT);
  assert(menu_lm.num_items==4 && strcmp(menu_lm.items[3].name,"AES timing >")==0);
  assert(menu_lm.items[1].type==OPT_AVCONFIG_SELECTION && menu_lm.items[1].sel.data==&tc.ng_l3_generic);
  assert(menu_lm.items[3].type==OPT_SUBMENU && menu_lm.items[3].sub.arg_info==NULL);
  vm_edit=255;menu_lm.items[3].sub.arg_f();
  assert(vm_edit==aes && tc_h_samplerate==384 && tc_h_active==320 && tc_v_active==224);
 }
 for(unsigned seed=0;seed<256;seed++){
  avconfig_t c={0};c.ng_gamma=seed;c.ng_levels=seed^1;c.ng_soften=seed^2;
  unsigned expected=(c.ng_gamma<=3?c.ng_gamma:0)|((c.ng_levels<=3?c.ng_levels:0)<<2)|((c.ng_soften<=3?c.ng_soften:0)<<4);
  assert(neogeo_effect_config(&c,1)==expected);assert(neogeo_effect_config(&c,0)==0);
  misc_config_reg r={.data=0};r.neogeo_effect=expected;
  assert(r.data==(expected<<25));
 }
 /* The Neo Geo framing loop retains the 320-column timing. */
 for(unsigned mult=2;mult<=6;mult++){
  set_default_vm_table();avconfig_t c={0};c.pm_240p=mult-1;
  c.l2_mode=3;c.l3_mode=4;c.l4_mode=c.l5_mode=c.l6_mode=3;
  mode_data_t input={0},output={0};vm_proc_config_t conf={0};
  input.timings.v_total=264;input.timings.v_hz_x100=5960;
  input.timings.h_synclen=28;
  int id=get_pure_lm_mode(&c,&input,&output,&conf,1);assert(id>=0);
  assert(video_modes_plm[id].timings.h_active==320);
  mode_data_t before=video_modes_plm[id];
  cm.sync_active=1;cm.progressive=1;cm.avinput=AV1_RGBs;cm.id=id;vm_edit=id;update_cur_vm=0;
  assert(menu_neogeo_frame.items[1].fun.f()==0);assert(update_cur_vm==1&&tc_h_mask==8);
  before.mask.h=8;assert(!memcmp(&before,&video_modes_plm[id],sizeof(before)));
  memset(&input,0,sizeof(input));memset(&output,0,sizeof(output));memset(&conf,0,sizeof(conf));
  input.timings.v_total=264;input.timings.v_hz_x100=5960;input.timings.h_synclen=28;
  assert(get_pure_lm_mode(&c,&input,&output,&conf,1)==id);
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
 {avconfig_t c={0};mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  memset(in.name,'X',sizeof(in.name));
  in.timings.v_total=264;in.timings.v_hz_x100=5960;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg,1)>=0);
  assert(in.timings.h_active==320 && in.timings.v_active==224 && in.timings.h_total==384);
  assert(in.name[10]=='\0');
  assert(cfg.y_rpt==0);
 }
 /* The production RGBS menu applies both AES sync profiles. */
 assert(menu_n3_sync.num_items==5);
 assert(strcmp(menu_main.items[1].name,"AES Wide Sync >")==0);
 assert(strcmp(menu_main.items[2].name,"Neo Auto Tune")==0);
 assert(menu_main.items[2].type==OPT_FUNC_CALL);
 assert(menu_main.items[2].fun.f()==42);
 assert(menu_n3_sync.items[2].fun.f()==0 && tc.ng_wide_sync==3 && tc.linelen_tol==6);
 assert(menu_n3_sync.items[3].fun.f()==0 && tc.ng_wide_sync==2 && tc.linelen_tol==96);
 assert(strcmp(menu_n3_sync.items[4].name,"Wide strategy")==0);
 assert(strcmp(menu_n3_sync.items[0].name,"AES standard")==0);
 assert(strcmp(menu_n3_sync.items[1].name,"AES wide sync")==0);
 for(unsigned p=0;p<2;p++){
  tc=(avconfig_t){0};
  const menuitem_t *item=&menu_n3_sync.items[p];
  assert(strlen(item->name)<=16 && item->type==OPT_FUNC_CALL);
  assert(item->fun.f()==0);
  assert(tc.linelen_tol==(p?96:65) && tc.pre_coast==3 && tc.post_coast==3);
  assert(tc.ng_wide_sync==p);
 }
 /* The actual display menu selects Neo Geo timing, crop and CRT mask. */
 assert(menu_n3_displays.num_items==4);
 const unsigned widths[]={320,304,320,320};
 const unsigned masks[]={0,SHMASK_NG_RGB,SHMASK_NG_SLOT,SHMASK_NG_SHADOW};
 for(unsigned p=0;p<4;p++){
  set_default_vm_table();tc=(avconfig_t){0};
  cm.sync_active=1;cm.progressive=1;cm.avinput=AV1_RGBs;cm.totlines=264;
  vm_edit=255;update_cur_vm=0;
  const menuitem_t *item=&menu_n3_displays.items[p];
  assert(strlen(item->name)<=16 && item->type==OPT_FUNC_CALL);
  assert(item->fun.f()==0 && update_cur_vm==1);
  assert(tc.pm_240p==1 && tc.shmask_mode==masks[p]);
  mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=264;in.timings.v_hz_x100=5960;
  int id=get_pure_lm_mode(&tc,&in,&out,&cfg,1);
  assert(id>=0 && in.timings.h_active==320 && in.timings.v_active==224);
  assert(in.mask.h==(320-widths[p])/2 && in.timings.h_total==384);
  ++engine_cases;
 }
 cm.totlines=525;update_cur_vm=0;
 assert(menu_n3_displays.items[0].fun.f()==1 && update_cur_vm==0);
 /* The Neo Geo timing remains restricted to its own signal family. */
 const unsigned denied[]={0,250,259,267,270,312,449,625,750,1125};
 for(unsigned i=0;i<sizeof(denied)/sizeof(denied[0]);i++){
  avconfig_t c={0};mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=denied[i];in.timings.v_hz_x100=6000;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg,1)<0);
 }
 {avconfig_t c={0};mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=525;in.timings.interlaced=1;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg,1)<0);
  in.timings.v_total=264;in.timings.interlaced=0;c.pm_240p=255;
  assert(get_pure_lm_mode(&c,&in,&out,&cfg,1)<0);}
 /* The AES Generic 4:3 route matches the stock 1.22 mode and is isolated to Line3x. */
 for(unsigned mult=0;mult<6;mult++){
  avconfig_t a={.pm_240p=mult,.l3_mode=1}, b=a, stock=a;
  b.ng_l3_generic=1;
  mode_data_t i={0}, j={0}, k={0}, o={0}, p={0}, q={0};
  vm_proc_config_t ca={0}, cb={0}, cs={0};
  i.timings.v_total=264; i.timings.v_hz_x100=5937;
  j=i; k=i;
  int ia=get_pure_lm_mode(&a,&i,&o,&ca,1);
  int ib=get_pure_lm_mode(&b,&j,&p,&cb,1);
  assert(ia>=0 && ib>=0);
  if(mult==2){
   int ic=get_pure_lm_mode(&stock,&k,&q,&cs,0);
   assert(ib==ic && ia!=ib && i.timings.h_active==320 && j.timings.h_active==960);
   assert(p.timings.h_active==1280 && p.timings.v_active==720);
   assert(p.timings.h_total==q.timings.h_total && p.timings.v_total==q.timings.v_total);
   assert(cb.si_pclk_mult==cs.si_pclk_mult && cb.x_size==cs.x_size && cb.y_rpt==2);
  } else {
   assert(ia==ib && i.timings.h_total==j.timings.h_total);
   assert(o.timings.h_active==p.timings.h_active && o.timings.v_active==p.timings.v_active);
   assert(ca.si_pclk_mult==cb.si_pclk_mult && ca.x_size==cb.x_size && ca.y_rpt==cb.y_rpt);
  }
  ++engine_cases;
 }
 /* RGBS outside the Neo Geo family uses the official 1.22 scan modes. */
 const struct { unsigned lines, field_rate, group, interlaced, active; } standard[] = {
  {312, 5000, GROUP_288P, 0, 576},
  {525, 5994, GROUP_480I, 1, 480},
  {625, 5000, GROUP_576I, 1, 576},
 };
 for(unsigned i=0;i<sizeof(standard)/sizeof(standard[0]);i++){
  avconfig_t c={.pm_240p=1};
  mode_data_t in={0},out={0};vm_proc_config_t cfg={0};
  in.timings.v_total=standard[i].lines;
  in.timings.v_hz_x100=standard[i].field_rate;
  in.timings.interlaced=standard[i].interlaced;
  if(standard[i].interlaced){
   assert(get_pure_lm_mode(&c,&in,&out,&cfg,0)<0);
   continue;
  }
  assert(get_pure_lm_mode(&c,&in,&out,&cfg,0)>=0);
  assert(in.group==standard[i].group && in.timings.h_active==720);
  assert(out.timings.interlaced==0 && out.timings.h_active==720);
  assert(out.timings.v_active==standard[i].active && cfg.y_rpt==1);
  ++engine_cases;
 }
 mode_data_t bad={0};bad.timings.h_active=320;bad.group=GROUP_240P;
 assert(neogeo_frame_apply(&bad,304)<0);bad.flags=MODE_L2_320_COL;
 bad.timings.h_active=384;assert(neogeo_frame_apply(&bad,304)<0);
 bad.timings.h_active=320;bad.timings.interlaced=1;assert(neogeo_frame_apply(&bad,304)<0);
 bad.timings.interlaced=0;bad.group=GROUP_480P;assert(neogeo_frame_apply(&bad,304)<0);
 bad.group=GROUP_288P;assert(neogeo_frame_apply(&bad,304)<0);
 const unsigned mask_words = check_masks();
 check_beam();
 for(unsigned i=0;i<menu_neogeo_frame.num_items;i++)assert(strlen(menu_neogeo_frame.items[i].name)<=16);
 assert(menu_main.num_items==8);assert(menu_neogeo_color.num_items==3);
 assert(strcmp(menu_main.items[6].name,"Resolution")==0);
 assert(strcmp(menu_main.items[7].name,"Diagnostics >")==0);
 assert(menu_main.items[7].type==OPT_SUBMENU);
 const menu_t *diagnostics=menu_main.items[7].sub.menu;
 assert(diagnostics->num_items==2);
 assert(strcmp(diagnostics->items[0].name,"Signal Check")==0);
 assert(strcmp(diagnostics->items[1].name,"Infos")==0);
 assert(menu_main.items[6].type==OPT_FUNC_CALL && menu_main.items[6].fun.f);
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
   shmask_array words = {0};
   unsigned iv_x, iv_y;
   load_mask(id, 15, &words, &iv_x, &iv_y);
   fprintf(f,"%u %u\n",iv_x+1,iv_y+1);
   for(unsigned y=0;y<=iv_y;y++)for(unsigned x=0;x<=iv_x;x++)fprintf(f,"%u\n",words.data[y][x]);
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
