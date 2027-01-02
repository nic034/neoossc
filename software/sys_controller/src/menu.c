//
// Copyright (C) 2015-2023  Markus Hiienkari <mhiienka@niksula.hut.fi>
//
// This file is part of Open Source Scan Converter project.
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//

#include <string.h>
#include <stdio.h>
#include "menu.h"
#include "mask_reader.h"
#include "neo_tune.h"
#include "neogeo_menu.h"
#include "neogeo_presets.h"
#include "neogeo_video.h"
#include "hdmi_edid_summary.h"
#include "hdmi_colorimetry.h"
#include "diag_layout.h"
#include "av_controller.h"
#include "neo_rate.h"
#include "firmware.h"
#include "userdata.h"
#include "neogeo_userdata.h"
#include "controls.h"
#include "lcd.h"
#include "sdcard.h"
#include "tvp7002.h"
#include "it6613_drv.h"
#include "ff.h"
#include "file.h"
#include "sys/alt_timestamp.h"

#define OPT_NOWRAP  0
#define OPT_WRAP    1

extern char row1[LCD_ROW_LEN+1], row2[LCD_ROW_LEN+1], menu_row1[LCD_ROW_LEN+1], menu_row2[LCD_ROW_LEN+1];
char func_ret_status[LCD_ROW_LEN+1];
extern avmode_t cm;
extern avconfig_t tc;
extern settings_t ts;
extern mode_data_t vmode_out;
extern mode_data_t vmode_in;
extern vm_proc_config_t vm_conf;
extern mode_data_t video_modes_plm[];
extern alt_u32 remote_code;
extern alt_u8 remote_rpt;
extern alt_u16 rc_keymap[REMOTE_MAX_KEYS];
extern alt_u8 profile_sel, profile_sel_menu, sd_profile_sel_menu;
extern alt_u8 update_cur_vm;
extern alt_u8 pcm1862_active;
extern uint8_t sl_def_iv_x, sl_def_iv_y;
extern char target_profile_name[USERDATA_NAME_LEN+1];
extern volatile osd_regs *osd;
extern const int num_video_modes_plm;
extern c_shmask_t c_shmask;
extern SD_DEV sdcard_dev;
extern int shmask_loaded_array;

alt_u16 tc_h_samplerate, tc_h_samplerate_adj, tc_h_synclen, tc_h_bporch, tc_h_active, tc_v_synclen, tc_v_bporch, tc_v_active, tc_sampler_phase, tc_h_mask, tc_v_mask;
alt_u8 menu_active;
alt_u8 vm_sel, vm_edit;

static const char* const off_on_desc[] = { LNG("Off","ｵﾌ"), LNG("On","ｵﾝ") };
static const char* const compatibility_desc[] = {"Off", "On (compat mode)"};
static const char* const ng_l3_sampling_desc[] = {"AES optimized", "Generic 4:3"};
static const char* const ng_policy_desc[] = { "Fixed", "Adaptive", "Slow + adaptive" };
static const char* const ng_gamma_desc[] = { "Off", "Lift 0.85", "Darken 1.15", "Darken 1.35" };
static const char* const ng_levels_desc[] = { "Full range", "Lift shadows", "Contrast", "Dim 15/16" };
static const char* const ng_soften_desc[] = { "Off", "Light", "Medium", "Soft" };
static const char* const video_lpf_desc[] = { LNG("Auto","ｵｰﾄ"), LNG("Off","ｵﾌ"), "95MHz (HDTV II)", "35MHz (HDTV I)", "16MHz (EDTV)", "9MHz (SDTV)" };
static const char* const s480p_mode_desc[] = { LNG("Auto","ｵｰﾄ"), "DTV 480p", "VESA 640x480@60" };
static const char* const s400p_mode_desc[] = { "VGA 640x400@70", "VGA 720x400@70" };
static const char* const sync_lpf_desc[] = { LNG("2.5MHz (max)","2.5MHz (ｻｲﾀﾞｲ)"), LNG("10MHz (med)","10MHz (ﾁｭｳｲ)"), LNG("33MHz (min)","33MHz (ｻｲｼｮｳ)"), LNG("Off","ｵﾌ") };
static const char* const stc_lpf_desc[] = { "4.8MHz (HDTV/PC)", "0.5MHz (SDTV)", "1.7MHz (EDTV)" };
static const char* const pt_mode_desc[] = {"Normal", "High samplerate", LNG("512x240 optim.","512x240 ｻｲﾃｷｶ."), LNG("384x240 optim.","384x240 ｻｲﾃｷｶ."), LNG("320x240 optim.","320x240 ｻｲﾃｷｶ."), LNG("256x240 optim.","256x240 ｻｲﾃｷｶ.") };
static const char* const l3_mode_desc[] = { LNG("Generic 16:9","ｼﾞｪﾈﾘｯｸ 16:9"), LNG("Generic 4:3","ｼﾞｪﾈﾘｯｸ 4:3"), LNG("512x240 optim.","512x240 ｻｲﾃｷｶ."), LNG("384x240 optim.","384x240 ｻｲﾃｷｶ."), LNG("320x240 optim.","320x240 ｻｲﾃｷｶ."), LNG("256x240 optim.","256x240 ｻｲﾃｷｶ.") };
static const char* const l2l4l5l6_mode_desc[] = { LNG("Generic 4:3","ｼﾞｪﾈﾘｯｸ 4:3"), LNG("512x240 optim.","512x240 ｻｲﾃｷｶ."), LNG("384x240 optim.","384x240 ｻｲﾃｷｶ."), LNG("320x240 optim.","320x240 ｻｲﾃｷｶ."), LNG("256x240 optim.","256x240 ｻｲﾃｷｶ.") };
static const char* const l5_fmt_desc[] = { "1920x1080", "1600x1200", "1920x1200" };
static const char* const pm_240p_desc[] = { LNG("Passthru","ﾊﾟｽｽﾙｰ"), "Line2x", "Line3x", "Line4x", "Line5x", "Line6x" };
static const char* const pm_384p_desc[] = { LNG("Passthru","ﾊﾟｽｽﾙｰ"), "Line2x", "Line3x Generic", "Line2x 240x360", "Line3x 240x360" };
static const char* const pm_480p_desc[] = { LNG("Passthru","ﾊﾟｽｽﾙｰ"), "Line2x", "Line3x Generic" };
static const char* const ar_256col_desc[] = { "Pseudo 4:3 DAR", "1:1 PAR" };
static const char* const tx_mode_desc[] = { "HDMI (RGB)", "HDMI (YCbCr444)", "DVI" };
static const char* const hdmi_ycbcr_cs_desc[] = { "Auto", "BT.601", "BT.709" };
static const char* const hdmi_ar_desc[] = { "Not set", "4:3", "16:9" };
static const char* const sl_mode_desc[] = { LNG("Off","ｵﾌ"), LNG("Auto","ｵｰﾄ"), LNG("On","ｵﾝ") };
static const char* const sl_method_desc[] = { LNG("Multiplication","Multiplication"), LNG("Subtraction","Subtraction") };
static const char* const sl_type_desc[] = { LNG("Horizontal","ﾖｺ"), LNG("Vertical","ﾀﾃ"), "Horiz. + Vert.", "Custom", "Beam" };
static const char* const sl_id_desc[] = { LNG("Top","ｳｴ"), LNG("Bottom","ｼﾀ") };
static const char* const audio_dw_sampl_desc[] = { LNG("Off (fs = 96kHz)","ｵﾌ (fs = 96kHz)"), "2x  (fs = 48kHz)" };
static const char* const lcd_bl_timeout_desc[] = { "Off", "3s", "10s", "30s" };
static const char* const osd_enable_desc[] = { "Off", "Full", "Simple" };
static const char* const osd_status_desc[] = { "2s", "5s", "10s", "Off" };
static const char* const osd_color_desc[] = { "Green", "Cyan", "Red", "Magenta", "Yellow" };
static const char* const rgsb_ypbpr_desc[] = { "RGsB", "YPbPr" };
static const char* const auto_input_desc[] = { "Off", "Current input", "All inputs" };
static const char* const mask_color_desc[] = { "Black", "Blue", "Green", "Cyan", "Red", "Magenta", "Yellow", "White" };
static const char* const av3_alt_rgb_desc[] = { "Off", "AV1", "AV2" };
static const char* const shmask_mode_desc[] = { "Off", "A-Grille", "TV", "PVM", "PVM-2530", "XC-3315C", "C-1084", "JVC", "VGA", c_shmask.name, "NG RGB grille", "NG slot mask", "NG shadow mask", "Balanced RGB", "NG BGR stripe" };
static const char* const adc_pll_bw_desc[] = { "High", "Medium", "Low", "Ultra low" };
static const char* const fpga_pll_bw_desc[] = { "High", "Low" };

static void sync_vth_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%d mV", (v*1127)/100); }
static void intclks_to_time_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u.%.2u us", (unsigned)(((1000000U*v)/(TVP_INTCLK_HZ/1000))/1000), (unsigned)((((1000000U*v)/(TVP_INTCLK_HZ/1000))%1000)/10)); }
static void extclks_to_time_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u.%.2u us", (unsigned)(((1000000U*v)/(TVP_EXTCLK_HZ/1000))/1000), (unsigned)((((1000000U*v)/(TVP_EXTCLK_HZ/1000))%1000)/10)); }
static void sl_str_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u%%", ((v+1)*625)/100); }
static void sl_cust_str_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u%%", ((v)*625)/100); }
static void sl_cust_iv_x_disp(uint8_t v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%s%u%s", (v ? "" : "Auto ("), (v ? v : sl_def_iv_x)+1, (v ? "" : ")")); }
static void sl_cust_iv_y_disp(uint8_t v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%s%u%s", (v ? "" : "Auto ("), (v ? v : sl_def_iv_y)+1, (v ? "" : ")")); }
static void sl_hybr_str_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u%%", (v*625)/100); }
static void lines_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, LNG("%u lines","%u ﾗｲﾝ"), v); }
static void pixels_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, LNG("%u pixels","%u ﾄﾞｯﾄ"), v); }
static void value_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u", v); }
static void signed_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%d", (alt_8)(v-SIGNED_NUMVAL_ZERO)); }
static void aud_db_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%d dB", ((alt_8)v-AUDIO_GAIN_0DB)); }
static void vm_display_name (alt_u8 v) { strncpy(menu_row2, video_modes_plm[v].name, LCD_ROW_LEN+1); }
static void link_av_desc (avinput_t v) { strncpy(menu_row2, v == AV_LAST ? "No link" : avinput_str[v], LCD_ROW_LEN+1); }
static void profile_disp(uint8_t v) {
    int status = read_userdata(v, 1);
    sniprintf(menu_row2, LCD_ROW_LEN+1, "%u: %s", v,
              status == NEOGEO_USERDATA_RESERVED ? "<Boot config>" :
              status == NEOGEO_USERDATA_STOCK112 ? "<1.12 saved>" :
              status != 0 ? "<empty>" : target_profile_name);
}
static void sd_profile_disp(uint8_t v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u: %s", v, (read_userdata_sd(v, 1) != 0) ? "<empty>" : target_profile_name); }
static void alc_v_filter_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, LNG("%u lines","%u ﾗｲﾝ"), (1<<v)); }
static void alc_h_filter_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, LNG("%u pixels","%u ﾄﾞｯﾄ"), (1<<(v+1))); }
void sampler_phase_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%d deg", (v*11250)/1000); }
//static void coarse_gain_disp(alt_u8 v) { sniprintf(menu_row2, LCD_ROW_LEN+1, "%u.%u", ((v*10)+50)/100, (((v*10)+50)%100)/10); }

static const arg_info_t profile_arg_info = {&profile_sel_menu, MAX_PROFILE, profile_disp};
static const arg_info_t sd_profile_arg_info = {&sd_profile_sel_menu, MAX_SD_PROFILE, sd_profile_disp};


MENU(menu_advtiming, P99_PROTECT({ \
    { LNG("H. samplerate","H. ｻﾝﾌﾟﾙﾚｰﾄ"),        OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_h_samplerate, H_TOTAL_MIN,   H_TOTAL_MAX, vm_tweak } } },
    { "H. s.rate frac",                           OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_h_samplerate_adj, 0,  H_TOTAL_ADJ_MAX, vm_tweak } } },
    { LNG("H. synclen","H. ﾄﾞｳｷﾅｶﾞｻ"),       OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_h_synclen,    H_SYNCLEN_MIN, H_SYNCLEN_MAX, vm_tweak } } },
    { LNG("H. backporch","H. ﾊﾞｯｸﾎﾟｰﾁ"),        OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_h_bporch,     H_BPORCH_MIN,  H_BPORCH_MAX, vm_tweak } } },
    { LNG("H. active","H. ｱｸﾃｨﾌﾞ"),             OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_h_active,     H_ACTIVE_MIN,  H_ACTIVE_SMP_MAX, vm_tweak } } },
    { LNG("V. synclen","V. ﾄﾞｳｷﾅｶﾞｻ"),       OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_v_synclen,    V_SYNCLEN_MIN, V_SYNCLEN_MAX, vm_tweak } } },
    { LNG("V. backporch","V. ﾊﾞｯｸﾎﾟｰﾁ"),       OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_v_bporch,     V_BPORCH_MIN,  V_BPORCH_MAX, vm_tweak } } },
    { LNG("V. active","V. ｱｸﾃｨﾌﾞ"),            OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_v_active,     V_ACTIVE_MIN,  V_ACTIVE_MAX, vm_tweak } } },
    { "H. border",                              OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_h_mask,    0, H_MASK_MAX, vm_tweak } } },
    { "V. border",                              OPT_AVCONFIG_NUMVAL_U16,{ .num_u16 = { &tc_v_mask,    0, V_MASK_MAX, vm_tweak } } },
    { LNG("Sampling phase","ｻﾝﾌﾟﾘﾝｸﾞﾌｪｰｽﾞ"),     OPT_AVCONFIG_NUMVAL_U16,  { .num_u16 = { &tc_sampler_phase, 0, SAMPLER_PHASE_MAX, vm_tweak } } },
}))

MENU(menu_cust_sl, P99_PROTECT({ \
    { "H interval",                           OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_iv_x,          OPT_NOWRAP, 0, 4, sl_cust_iv_x_disp } } },
    { "V interval",                           OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_iv_y,          OPT_NOWRAP, 0, 5, sl_cust_iv_y_disp } } },
    { "Sub-line 1 str",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_l_str[0],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-line 2 str",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_l_str[1],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-line 3 str",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_l_str[2],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-line 4 str",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_l_str[3],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-line 5 str",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_l_str[4],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-line 6 str",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_l_str[5],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-column 1 str",                     OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_c_str[0],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-column 2 str",                     OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_c_str[1],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-column 3 str",                     OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_c_str[2],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-column 4 str",                     OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_c_str[3],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-column 5 str",                     OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_c_str[4],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
    { "Sub-column 6 str",                     OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_cust_c_str[5],      OPT_NOWRAP, 0, SCANLINESTR_MAX+1, sl_cust_str_disp } } },
}))


MENU(menu_vinput_opt, P99_PROTECT({ \
    { LNG("Video LPF","ﾋﾞﾃﾞｵ LPF"),             OPT_AVCONFIG_SELECTION, { .sel = { &tc.video_lpf,     OPT_WRAP,   SETTING_ITEM(video_lpf_desc) } } },
    { "R offset", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.col.r_f_off, OPT_NOWRAP, 0, 0xFF, value_disp } } },
    { "G offset", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.col.g_f_off, OPT_NOWRAP, 0, 0xFF, value_disp } } },
    { "B offset", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.col.b_f_off, OPT_NOWRAP, 0, 0xFF, value_disp } } },
    { "R gain", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.col.r_f_gain, OPT_NOWRAP, 0, 0xFF, value_disp } } },
    { "G gain", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.col.g_f_gain, OPT_NOWRAP, 0, 0xFF, value_disp } } },
    { "B gain", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.col.b_f_gain, OPT_NOWRAP, 0, 0xFF, value_disp } } },
    { LNG("Pre-ADC Gain","Pre-ADC Gain"),       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.col.c_gain,    OPT_NOWRAP, 0, COARSE_GAIN_MAX, value_disp } } },
    { "Clamp/ALC offset",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.clamp_offset,  OPT_NOWRAP, CLAMP_OFFSET_MIN, CLAMP_OFFSET_MAX, signed_disp } } },
    { "ALC V filter",                           OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.alc_v_filter,  OPT_NOWRAP, 0, ALC_V_FILTER_MAX, alc_v_filter_disp } } },
    { "ALC H filter",                           OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.alc_h_filter,  OPT_NOWRAP, 0, ALC_H_FILTER_MAX, alc_h_filter_disp } } },
}))

MENU(menu_sync, P99_PROTECT({ \
    { LNG("Analog sync LPF","ｱﾅﾛｸﾞﾄﾞｳｷ LPF"),    OPT_AVCONFIG_SELECTION, { .sel = { &tc.sync_lpf,    OPT_WRAP,   SETTING_ITEM(sync_lpf_desc) } } },
    { "Analog STC LPF",                         OPT_AVCONFIG_SELECTION, { .sel = { &tc.stc_lpf,    OPT_WRAP,   SETTING_ITEM(stc_lpf_desc) } } },
    { LNG("Analog sync Vth","ｱﾅﾛｸﾞﾄﾞｳｷ Vth"),    OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sync_vth,    OPT_NOWRAP, 0, SYNC_VTH_MAX, sync_vth_disp } } },
    { LNG("Hsync tolerance","Hsyncｺｳｻ"),        OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.linelen_tol, OPT_NOWRAP, 0, 0x7F, value_disp } } },
    { LNG("Vsync threshold","Vsyncｼｷｲﾁ"),       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.vsync_thold, OPT_NOWRAP, VSYNC_THOLD_MIN, VSYNC_THOLD_MAX, intclks_to_time_disp } } },
    { "H-PLL Pre-Coast",                        OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.pre_coast,   OPT_NOWRAP, 0, PLL_COAST_MAX, lines_disp } } },
    { "H-PLL Post-Coast",                       OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.post_coast,  OPT_NOWRAP, 0, PLL_COAST_MAX, lines_disp } } },
    { "ADC PLL BW",                             OPT_AVCONFIG_SELECTION, { .sel = { &tc.adc_pll_bw,  OPT_WRAP,   SETTING_ITEM(adc_pll_bw_desc) } } },
    { "FPGA PLL BW",                            OPT_AVCONFIG_SELECTION, { .sel = { &tc.fpga_pll_bw, OPT_WRAP,   SETTING_ITEM(fpga_pll_bw_desc) } } },
    { "Allow TVP HPLL2x", OPT_AVCONFIG_SELECTION, { .sel = { &tc.tvp_hpll2x, OPT_NOWRAP, SETTING_ITEM(compatibility_desc) } } },
}))

/* Present only the AES 320-column timing controls. Other table slots remain
 * in storage for profile layout compatibility. */
static void n3_select_aes_timing(void)
{
    for (int i = 0; i < num_video_modes_plm; ++i) {
        if (video_modes_plm[i].group == GROUP_240P &&
            (video_modes_plm[i].flags & MODE_L2_320_COL)) {
            vm_sel = i;
            vm_select();
            return;
        }
    }
}

MENU(menu_lm, P99_PROTECT({ \
    { "240p/288p proc",       OPT_AVCONFIG_SELECTION, { .sel = { &tc.pm_240p,         OPT_WRAP, SETTING_ITEM(pm_240p_desc) } } },
    { "Line3x sampling", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ng_l3_generic, OPT_NOWRAP, SETTING_ITEM(ng_l3_sampling_desc) } } }, \
    { LNG("Line5x format","Line5xｹｲｼｷ"),        OPT_AVCONFIG_SELECTION, { .sel = { &tc.l5_fmt,          OPT_WRAP, SETTING_ITEM(l5_fmt_desc) } } },
    { "AES timing >", OPT_SUBMENU, { .sub = { &menu_advtiming, NULL, n3_select_aes_timing } } },
}))

// Only signal the PQ transfer function on explicit request. No SDR conversion.
static const char* const hdr_desc[] = {"Off (SDR)", "HLG (HDR compat)", "PQ compat (HDR)"};
MENU(menu_output, P99_PROTECT({ \
    { LNG("TX mode","TXﾓｰﾄﾞ"),                  OPT_AVCONFIG_SELECTION, { .sel = { &tc.tx_mode,         OPT_WRAP, SETTING_ITEM(tx_mode_desc) } } },
    { "YCbCr matrix", OPT_AVCONFIG_SELECTION, { .sel = { &tc.hdmi_ycbcr_cs, OPT_NOWRAP, SETTING_ITEM(hdmi_ycbcr_cs_desc) } } },
    { "HDMI HDR flag", OPT_AVCONFIG_SELECTION, { .sel = { &tc.hdmi_hdr_mode, OPT_NOWRAP, SETTING_ITEM(hdr_desc) } } },
    { "HDMI ITC",                              OPT_AVCONFIG_SELECTION, { .sel = { &tc.hdmi_itc,        OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
    { "HDMI Aspect flag",                      OPT_AVCONFIG_SELECTION, { .sel = { &tc.hdmi_ar,         OPT_WRAP, SETTING_ITEM(hdmi_ar_desc) } } },
    { "Line2x pbox",                       OPT_AVCONFIG_SELECTION, { .sel = { &tc.o480p_pbox,       OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
    { "Gen Lock Line2x", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ng_genlock, OPT_NOWRAP, SETTING_ITEM(off_on_desc) } } },
    { "Full TX setup", OPT_AVCONFIG_SELECTION, { .sel = { &tc.full_tx_setup, OPT_NOWRAP, SETTING_ITEM(compatibility_desc) } } },
}))

MENU(menu_scanlines, P99_PROTECT({ \
    { LNG("Scanlines","ｽｷｬﾝﾗｲﾝ"),                  OPT_AVCONFIG_SELECTION, { .sel = { &tc.sl_mode,     OPT_WRAP,   SETTING_ITEM(sl_mode_desc) } } },
    { LNG("Sl. strength","ｽｷｬﾝﾗｲﾝﾂﾖｻ"),            OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_str,      OPT_NOWRAP, 0, SCANLINESTR_MAX, sl_str_disp } } },
    { "Sl. hybrid str.",                          OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.sl_hybr_str, OPT_NOWRAP, 0, SL_HYBRIDSTR_MAX, sl_hybr_str_disp } } },
    { "Sl. method",                               OPT_AVCONFIG_SELECTION, { .sel = { &tc.sl_method,   OPT_WRAP,   SETTING_ITEM(sl_method_desc) } } },
    { LNG("Sl. alignment","ｽｷｬﾝﾗｲﾝﾎﾟｼﾞｼｮﾝ"),        OPT_AVCONFIG_SELECTION, { .sel = { &tc.sl_id,       OPT_WRAP,   SETTING_ITEM(sl_id_desc) } } },
    { LNG("Sl. type","ｽｷｬﾝﾗｲﾝﾙｲ"),                 OPT_AVCONFIG_SELECTION, { .sel = { &tc.sl_type,     OPT_WRAP,   SETTING_ITEM(sl_type_desc) } } },
    { "<  Custom Sl.  >",                         OPT_SUBMENU,            { .sub = { &menu_cust_sl, NULL, NULL } } },
}))

MENU(menu_postproc, P99_PROTECT({ \
    { "Shadow mask",                             OPT_AVCONFIG_SELECTION, { .sel = { &tc.shmask_mode, OPT_WRAP,   SETTING_ITEM(shmask_mode_desc) } } },
    { "<Custom shmask>",                         OPT_CUSTOMMENU,         { .cstm = { &cstm_shmask_load } } },
}))

static const char *const stereo_desc[]={"Off","AV1 OUT > AV3"};
MENU(menu_audio, P99_PROTECT({ \
    { "L/R meter", OPT_AVCONFIG_SELECTION, { .sel = { &tc.stereo_meter, OPT_WRAP, SETTING_ITEM(stereo_desc) } } },
    { LNG("Down-sampling","ﾀﾞｳﾝｻﾝﾌﾟﾘﾝｸﾞ"),       OPT_AVCONFIG_SELECTION, { .sel = { &tc.audio_dw_sampl, OPT_WRAP, SETTING_ITEM(audio_dw_sampl_desc) } } },
    { LNG("Swap left/right","ﾋﾀﾞﾘ/ﾐｷﾞｽﾜｯﾌﾟ"),    OPT_AVCONFIG_SELECTION, { .sel = { &tc.audio_swap_lr,  OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
    { "Mono mode",                              OPT_AVCONFIG_SELECTION,  { .sel = { &tc.audio_mono,      OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
    { "Pre-ADC gain",                           OPT_AVCONFIG_NUMVALUE,  { .num = { &tc.audio_gain,     OPT_NOWRAP, 0, AUDIO_GAIN_MAX, aud_db_disp } } },
}))
MENU(menu_settings, P99_PROTECT({ \
    { "Menu display", OPT_AVCONFIG_SELECTION, { .sel = { &ts.osd_enable, OPT_WRAP, SETTING_ITEM(osd_enable_desc) } } },
    { "Info bubble time", OPT_AVCONFIG_SELECTION, { .sel = { &ts.osd_status_timeout, OPT_WRAP, SETTING_ITEM(osd_status_desc) } } },
    { "Delta saver 60s", OPT_AVCONFIG_SELECTION, { .sel = { &ts.delta_saver, OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
    { "Cursor color", OPT_AVCONFIG_SELECTION, { .sel = { &ts.osd_highlight_color, OPT_WRAP, SETTING_ITEM(osd_color_desc) } } },
    { "LCD backlight", OPT_AVCONFIG_SELECTION, { .sel = { &ts.lcd_bl_timeout, OPT_WRAP, SETTING_ITEM(lcd_bl_timeout_desc) } } },
    { "Phase hotkeys", OPT_AVCONFIG_SELECTION, { .sel = { &ts.phase_hotkey_enable, OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
}))

MENU(menu_firmware, P99_PROTECT({ \
    { "Update from SD", OPT_CUSTOMMENU, { .cstm = { &cstm_fw_update } } },
    { "Boot 2nd image", OPT_FUNC_CALL, { .fun = { fw_init_secondary, NULL } } },
}))

/* Changes the mask of the current optimized mode, not the acquisition timings. */
static int neogeo_frame(unsigned width)
{
    if (!cm.sync_active || !cm.progressive ||
        (cm.avinput != AV1_RGBs && cm.avinput != AV3_RGBs)) {
        set_func_ret_msg("RGBS sync needed");
        return 1;
    }
    if (cm.id < 0 || cm.id >= num_video_modes_plm ||
        neogeo_frame_apply(&video_modes_plm[cm.id], width)) {
        set_func_ret_msg("Use 320 optim.");
        return 1;
    }
    update_cur_vm = 1;
    if (vm_edit == cm.id)
        tc_h_mask = video_modes_plm[cm.id].mask.h;
    return 0;
}
static int neogeo_frame320(void) { return neogeo_frame(320); }
static int neogeo_frame304(void) { return neogeo_frame(304); }

MENU(menu_neogeo_frame, P99_PROTECT({ \
    { "<320 full>", OPT_FUNC_CALL, { .fun = { neogeo_frame320, NULL } } },
    { "<304 center>", OPT_FUNC_CALL, { .fun = { neogeo_frame304, NULL } } },
    { "Border color", OPT_AVCONFIG_SELECTION, { .sel = { &tc.mask_color, OPT_WRAP, SETTING_ITEM(mask_color_desc) } } },
    { "Border level", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.mask_br, OPT_NOWRAP, 0, HV_MASK_MAX_BR, value_disp } } },
}))

MENU(menu_neogeo_color, P99_PROTECT({ \
    { "Gamma curve", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ng_gamma, OPT_WRAP, SETTING_ITEM(ng_gamma_desc) } } },
    { "Digital levels", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ng_levels, OPT_WRAP, SETTING_ITEM(ng_levels_desc) } } },
    { "H softening", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ng_soften, OPT_WRAP, SETTING_ITEM(ng_soften_desc) } } },
}))

/* n3aes: English RGBS home, explicit profiles, no new persisted fields. */
static avinput_t n3_input_request = AV_LAST;
avinput_t neogeo_take_input_request(void)
{
    avinput_t result = n3_input_request;
    n3_input_request = AV_LAST;
    return result;
}
static int n3_av1(void) { n3_input_request = AV1_RGBs; return 0; }
static int n3_av1_component(void) { n3_input_request = AV1_YPBPR; return 0; }
static int n3_av2(void) { n3_input_request = AV2_YPBPR; return 0; }
static int n3_av2_green(void) { n3_input_request = AV2_RGsB; return 0; }
static int n3_av3_component(void) { n3_input_request = AV3_YPBPR; return 0; }
static int n3_av3(void) { n3_input_request = AV3_RGBs; return 0; }
static int n3_sync_aes(void) { return neogeo_sync_apply(&tc, NEOGEO_SYNC_AES); }
static int n3_sync_wide(void) { return neogeo_sync_apply(&tc, NEOGEO_SYNC_AES_WIDE); }
static int n3_sync_pal(void)
{
    if (n3_sync_wide()) return -1;
    tc.ng_wide_sync = 2;
    return 0;
}
static int n3_sync_arcade(void)
{
    if (neogeo_sync_apply(&tc, NEOGEO_SYNC_STANDARD)) return -1;
    tc.ng_wide_sync = 3; // bypass the AES 320-column path even at 262 lines
    return 0;
}

static int n3_display(unsigned width, unsigned mask)
{
    int i;
    if (tc.ng_wide_sync==NG_ARCADE) {
        set_func_ret_msg("Use AES preset");
        return 1;
    }
    if (!cm.sync_active || !cm.progressive ||
        (cm.avinput != AV1_RGBs && cm.avinput != AV3_RGBs) ||
        cm.totlines < 260 || cm.totlines > 266) {
        set_func_ret_msg("264p RGBS needed");
        return 1;
    }
    for (i = 0; i < num_video_modes_plm; ++i)
        if (!neogeo_display_apply(&video_modes_plm[i], width))
            break;
    if (i == num_video_modes_plm) {
        set_func_ret_msg("320 mode absent");
        return 1;
    }
    tc.pm_240p = 1;
    neogeo_crt_apply(&tc, mask ? NEOGEO_CRT_ARCADE : NEOGEO_CRT_PIXELS);
    tc.shmask_mode = mask;
    neogeo_reset_mask_ab();
    update_cur_vm = 1;
    if (vm_edit == i) {
        vm_sel=i;
        vm_select();
    }
    return 0;
}
static int n3_lcd(void) { return n3_display(320, 0); }
static int n3_rgb(void) { return n3_display(304, SHMASK_NG_RGB); }
static int n3_slot(void) { return n3_display(320, SHMASK_NG_SLOT); }
static int n3_dots(void) { return n3_display(320, SHMASK_NG_SHADOW); }

static int n3_mask(unsigned mode)
{
    tc.shmask_mode = mode;
    neogeo_reset_mask_ab();
    return 0;
}
static int n3_mask_off(void) { return n3_mask(0); }
static int n3_mask_rgb(void) { return n3_mask(SHMASK_NG_RGB); }
static int n3_mask_slot(void) { return n3_mask(SHMASK_NG_SLOT); }
static int n3_mask_dots(void) { return n3_mask(SHMASK_NG_SHADOW); }
static int n3_mask_balanced(void) { return n3_mask(SHMASK_BALANCED_RGB); }
static int n3_mask_bgr(void) { return n3_mask(SHMASK_NG_BGR); }
static int n3_mask_ab(void)
{
    int state = neogeo_toggle_mask_ab();
    set_func_ret_msg(state < 0 ? "Select mask" :
                     state ? "Mask bypassed" : "Mask active");
    return 1;
}
static const char* const matrix_desc[] = {"Rec. 601", "Rec. 709", "Auto"};
MENU(menu_n3_source, P99_PROTECT({ \
    { "AV1 SCART", OPT_FUNC_CALL, { .fun = { n3_av1, NULL } } },
    { "AV3 RGBS", OPT_FUNC_CALL, { .fun = { n3_av3, NULL } } },
    { "AV2 YPbPr", OPT_FUNC_CALL, { .fun = { n3_av2, NULL } } },
    { "AV2 RGsB", OPT_FUNC_CALL, { .fun = { n3_av2_green, NULL } } },
    { "AV1 YPbPr", OPT_FUNC_CALL, { .fun = { n3_av1_component, NULL } } },
    { "AV3 YPbPr", OPT_FUNC_CALL, { .fun = { n3_av3_component, NULL } } },
    { "YPbPr matrix", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ypbpr_cs, OPT_WRAP, SETTING_ITEM(matrix_desc) } } },
    { "Auto input", OPT_AVCONFIG_SELECTION, { .sel = { &ts.auto_input, OPT_WRAP, SETTING_ITEM(auto_input_desc) } } },
    { "AV3 RGB wiring", OPT_AVCONFIG_SELECTION, { .sel = { &tc.av3_alt_rgb, OPT_WRAP, SETTING_ITEM(av3_alt_rgb_desc) } } },
}))
MENU(menu_n3_displays, P99_PROTECT({ \
    { "<LCD 320>", OPT_FUNC_CALL, { .fun = { n3_lcd, NULL } } },
    { "<CRT RGB 304>", OPT_FUNC_CALL, { .fun = { n3_rgb, NULL } } },
    { "<CRT slot 320>", OPT_FUNC_CALL, { .fun = { n3_slot, NULL } } },
    { "<CRT dots 320>", OPT_FUNC_CALL, { .fun = { n3_dots, NULL } } },
}))
static int boot_last_toggle(void)
{
    ts.boot_last ^= 1;
    int err=save_boot_settings();
    if (err) {
        ts.boot_last ^= 1;
        set_func_ret_msg(err==NEOGEO_USERDATA_NO_SPACE ? "No empty slot" :
                         err==NEOGEO_USERDATA_VERIFY ? "Verify failed" : "Config blocked");
    } else set_func_ret_msg(ts.boot_last ? "On - saved" : "Off - saved");
    return 1;
}


MENU(menu_n3_presets, P99_PROTECT({ \
    { "Load profile", OPT_FUNC_CALL, { .fun = { load_profile, &profile_arg_info } } },
    { "Save profile", OPT_FUNC_CALL, { .fun = { save_profile, &profile_arg_info } } },
    { "Load from SD", OPT_FUNC_CALL, { .fun = { load_profile_sd, &sd_profile_arg_info } } },
    { "Save to SD", OPT_FUNC_CALL, { .fun = { save_profile_sd, &sd_profile_arg_info } } },
    { "Boot last save", OPT_FUNC_CALL, { .fun = { boot_last_toggle, NULL } } },
    { "Link to input", OPT_AVCONFIG_SELECTION, { .sel = { &ts.profile_link, OPT_WRAP, SETTING_ITEM(off_on_desc) } } },
    { "Reset profile", OPT_FUNC_CALL, { .fun = { reset_profile, NULL } } },
}))
static void fit_480_disp(alt_u8 value)
{
    static const char *const labels[] = {
        "Native / auto", "Top 16 / bot 16", "Top 8 / bot 24", "Top 0 / bot 32"
    };
    strncpy(menu_row2, labels[value <= 3 ? value : 0], LCD_ROW_LEN+1);
}
static void frame_pos_disp(alt_u8 value)
{
    int pixels=2*((int)value-16);
    sniprintf(menu_row2,LCD_ROW_LEN+1,"%d pixels",pixels);
}
static void frame_crop_disp(alt_u8 value)
{
    sniprintf(menu_row2,LCD_ROW_LEN+1,"%u pixels",(unsigned)value*2);
}
static int frame_grid_toggle(void)
{
    set_func_ret_msg(neogeo_frame_grid_toggle() ? "Grid on" : "Grid off");
    return 1;
}
static void begin_frame_preview(void);
static int apply_frame_preview(void);

static int frame_reset(void)
{
    begin_frame_preview();
    if (vmode_out.timings.v_active==480 && tc.ng_480_fit==0)
        tc.ng_480_fit=1;
    tc.ng_frame_x=tc.ng_frame_y=16;
    tc.ng_crop_left=tc.ng_crop_right=tc.ng_crop_top=tc.ng_crop_bottom=0;
    if (!apply_frame_preview()) set_func_ret_msg("Frame reset");
    return 1;
}
MENU(menu_n3_frame, P99_PROTECT({ \
    { "Alignment grid", OPT_FUNC_CALL, { .fun = { frame_grid_toggle, NULL } } },
    { "Move horizontal", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_frame_x, OPT_NOWRAP, 0, 32, frame_pos_disp } } },
    { "Move vertical", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_frame_y, OPT_NOWRAP, 0, 32, frame_pos_disp } } },
    { "Left edge", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_crop_left, OPT_NOWRAP, 0, 16, frame_crop_disp } } },
    { "Right edge", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_crop_right, OPT_NOWRAP, 0, 16, frame_crop_disp } } },
    { "Top edge", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_crop_top, OPT_NOWRAP, 0, 8, frame_crop_disp } } },
    { "Bottom edge", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_crop_bottom, OPT_NOWRAP, 0, 8, frame_crop_disp } } },
    { "Reset framing", OPT_FUNC_CALL, { .fun = { frame_reset, NULL } } },
}))
MENU(menu_n3_format, P99_PROTECT({ \
    { "Visible area >", OPT_SUBMENU, { .sub = { &menu_neogeo_frame, NULL, NULL } } },
    { "Line multiply >", OPT_SUBMENU, { .sub = { &menu_lm, NULL, NULL } } },
    { "480p screen fit", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.ng_480_fit, OPT_NOWRAP, 0, 3, fit_480_disp } } },
    { "Frame adjust >", OPT_SUBMENU, { .sub = { &menu_n3_frame, NULL, NULL } } },
    { "AES layouts >", OPT_SUBMENU, { .sub = { &menu_n3_displays, NULL, NULL } } },
}))
MENU(menu_n3_masks, P99_PROTECT({ \
    { "No mask", OPT_FUNC_CALL, { .fun = { n3_mask_off, NULL } } },
    { "RGB grille", OPT_FUNC_CALL, { .fun = { n3_mask_rgb, NULL } } },
    { "Slot mask", OPT_FUNC_CALL, { .fun = { n3_mask_slot, NULL } } },
    { "Shadow mask", OPT_FUNC_CALL, { .fun = { n3_mask_dots, NULL } } },
    { "Balanced RGB", OPT_FUNC_CALL, { .fun = { n3_mask_balanced, NULL } } },
    { "BGR stripe", OPT_FUNC_CALL, { .fun = { n3_mask_bgr, NULL } } },
    { "Strength", OPT_AVCONFIG_NUMVALUE, { .num = { &tc.shmask_str, OPT_NOWRAP, 0, SCANLINESTR_MAX, sl_str_disp } } },
    { "<Mask A/B>", OPT_FUNC_CALL, { .fun = { n3_mask_ab, NULL } } },
}))
MENU(menu_n3_look, P99_PROTECT({ \
    { "Quick looks >", OPT_SUBMENU, { .sub = { &menu_neogeo_crt, NULL, NULL } } },
    { "Screen size >", OPT_SUBMENU, { .sub = { &menu_n3_format, NULL, NULL } } },
    { "Color >", OPT_SUBMENU, { .sub = { &menu_neogeo_color, NULL, NULL } } },
    { "CRT masks >", OPT_SUBMENU, { .sub = { &menu_n3_masks, NULL, NULL } } },
    { "Scanlines >", OPT_SUBMENU, { .sub = { &menu_scanlines, NULL, NULL } } },
}))
MENU(menu_n3_expert, P99_PROTECT({ \
    { "Analog video >", OPT_SUBMENU, { .sub = { &menu_vinput_opt, NULL, NULL } } },
    { "Sync filters >", OPT_SUBMENU, { .sub = { &menu_sync, NULL, NULL } } },
    { "Custom masks >", OPT_SUBMENU, { .sub = { &menu_postproc, NULL, NULL } } },
    { "HDMI output >", OPT_SUBMENU, { .sub = { &menu_output, NULL, NULL } } },
    { "Audio >", OPT_SUBMENU, { .sub = { &menu_audio, NULL, NULL } } },
    { "OSD and remote >", OPT_SUBMENU, { .sub = { &menu_settings, NULL, NULL } } },
    { "Firmware >", OPT_SUBMENU, { .sub = { &menu_firmware, NULL, NULL } } },
}))
static uint8_t tune_target;
static void tune_target_disp(alt_u8 target)
{
    static const char *const names[]={"Phase only    >", "<AES 384+Phase>", "< CPS2 512+Phase"};
    strncpy(menu_row2,names[target<=RATE_CPS2 ? target : 0],LCD_ROW_LEN+1);
}
static const arg_info_t tune_arg={&tune_target,RATE_CPS2,tune_target_disp};
static int start_tune(void);
MENU(menu_n3_sync, P99_PROTECT({ \
    { "AES standard", OPT_FUNC_CALL, { .fun = { n3_sync_aes, NULL } } },
    { "AES wide sync", OPT_FUNC_CALL, { .fun = { n3_sync_wide, NULL } } },
    { "Arcade RGBS", OPT_FUNC_CALL, { .fun = { n3_sync_arcade, NULL } } },
    { "AES PAL wide", OPT_FUNC_CALL, { .fun = { n3_sync_pal, NULL } } },
    { "Wide strategy", OPT_AVCONFIG_SELECTION, { .sel = { &tc.ng_sync_policy, OPT_WRAP, SETTING_ITEM(ng_policy_desc) } } },
}))

enum {
    HEALTH_ROWS = 21,
    DIAG_LCD_PAGE_CHARS = 28,
    DIAG_LCD_PAGES = (SYNC_DIAG_TEXT_LEN + DIAG_LCD_PAGE_CHARS - 1) / DIAG_LCD_PAGE_CHARS,
};

static enum { DIAG_IDLE, DIAG_CAPTURING, DIAG_STATUS, DIAG_RESULT, TUNE_PROMPT, TUNE_SETTLE, TUNE_RUNNING, TUNE_CONFIRM, TUNE_RESULT, OUTPUT_WAIT, OUTPUT_CONFIRM, INFO_PAGES } diag_view;
static sync_diag_capture_t diag_capture;
static sync_diag_capture_t info_capture;
static uint8_t info_page;
static unsigned info_ticks;
static uint32_t diag_saved_osd_config;
static uint32_t diag_ticks_left, diag_tick_rate;
static alt_timestamp_type diag_last_tick;
static unsigned diag_countdown;
static const uint8_t durations[]={5,30,60};
static uint8_t duration_index;
static char diag_qr_text[SYNC_DIAG_TEXT_LEN + 1];
static uint8_t diag_qr_page;

static void duration_disp(alt_u8 i)
{
    sniprintf(menu_row2,LCD_ROW_LEN+1,"%s%us test%s",i?"< ":"  ",
              (unsigned)durations[i],i<2?" >":"");
}
static const arg_info_t duration_arg={&duration_index,2,duration_disp};

bool diag_menu_active(void)
{
    return diag_view != DIAG_IDLE;
}

void diag_sample_input(void)
{
    if (diag_view == DIAG_CAPTURING)
        sync_diag_sample_input(&diag_capture);
    else if (diag_view == INFO_PAGES && info_page < 2) {
        // A short rolling window describes the current signal, not an old test.
        if (++info_ticks >= 200) {
            info_capture = (sync_diag_capture_t){0};
            info_ticks = 0;
        }
        sync_diag_sample_input(&info_capture);
    }
}

static uint16_t diagnostic_firmware_tag(const char *suffix)
{
    uint16_t crc = 0xffffu;
    for (; *suffix; ++suffix) {
        crc ^= (uint16_t)(uint8_t)*suffix << 8;
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (uint16_t)((crc << 1) ^ ((crc & 0x8000u) ? 0x1021u : 0));
    }
    return crc;
}

static void show_diag_qr_lcd(void)
{
    const unsigned offset = diag_qr_page * DIAG_LCD_PAGE_CHARS;
    const unsigned first_length = SYNC_DIAG_TEXT_LEN - offset < LCD_ROW_LEN ?
        SYNC_DIAG_TEXT_LEN - offset : LCD_ROW_LEN;
    memset(menu_row1, ' ', LCD_ROW_LEN);
    memcpy(menu_row1, diag_qr_text + offset, first_length);
    menu_row1[LCD_ROW_LEN] = '\0';
    const unsigned second = offset + LCD_ROW_LEN;
    memset(menu_row2, ' ', LCD_ROW_LEN);
    if (second < SYNC_DIAG_TEXT_LEN) {
        const unsigned remaining = SYNC_DIAG_TEXT_LEN - second;
        memcpy(menu_row2, diag_qr_text + second,
               remaining < 12 ? remaining : 12);
    }
    sniprintf(menu_row2 + 12, 5, " %u/%u", diag_qr_page + 1, DIAG_LCD_PAGES);
    lcd_write(menu_row1, menu_row2);
}

// Read at most four extensions, and never query the DDC FIFO without
// hotplug. Both Info and Signal Check use the same validated snapshot.
static bool read_display_edid(hdmi_edid_summary_t *sink, sync_diag_context_t *report)
{
    uint8_t edid[128];
    if (!(HDMITX_ReadI2C_Byte(REG_TX_SYS_STATUS) & B_HPDETECT) ||
        !GetEDIDData(0, edid) || hdmi_edid_parse_base(edid, sink))
        return false;
    const uint16_t manufacturer = ((uint16_t)edid[8] << 8) | edid[9];
    const uint16_t product = (uint16_t)edid[10] | ((uint16_t)edid[11] << 8);
    const uint32_t serial = (uint32_t)edid[12] | ((uint32_t)edid[13] << 8) |
                            ((uint32_t)edid[14] << 16) | ((uint32_t)edid[15] << 24);
    for (unsigned ext = 1; ext <= sink->extension_count && ext <= 4; ++ext) {
        if (!GetEDIDData(ext, edid))
            break;
        hdmi_edid_parse_cta(edid, sink);
    }
    // A disconnect during the read invalidates the entire snapshot.
    if (!(HDMITX_ReadI2C_Byte(REG_TX_SYS_STATUS) & B_HPDETECT))
        return false;
    if (report) {
        report->edid_manufacturer = manufacturer;
        report->edid_product = product;
        report->edid_serial = serial;
    }
    return true;
}

static sync_diag_context_t diagnostic_context(void)
{
    const sync_timings_t *out = &vmode_out.timings;
    sync_diag_context_t report = {
        .duration_s = durations[duration_index],
        .sampler_phase = vmode_in.sampler_phase,
        .sync_vth = tc.sync_vth, .vsync_thold = tc.vsync_thold,
        .pre_coast = tc.pre_coast, .post_coast = tc.post_coast,
        .video_lpf = tc.video_lpf, .sync_lpf = tc.sync_lpf,
        .stc_lpf = tc.stc_lpf, .ypbpr_cs = tc.ypbpr_cs,
        .wide_sync = tc.ng_wide_sync, .sync_policy = tc.ng_sync_policy,
        .genlock = tc.ng_genlock, .fit_480 = tc.ng_480_fit,
        .frame_x = tc.ng_frame_x, .frame_y = tc.ng_frame_y,
        .crop_left = tc.ng_crop_left, .crop_right = tc.ng_crop_right,
        .crop_top = tc.ng_crop_top, .crop_bottom = tc.ng_crop_bottom,
        .pm_240p = tc.pm_240p, .l2_mode = tc.l2_mode,
        .l3_mode = tc.pm_240p==2 && tc.ng_wide_sync!=NG_ARCADE &&
            neogeo_aes_signal_supported(cm.avinput,cm.progressive,cm.totlines,cm.clkcnt,TVP_EXTCLK_HZ)
            ? (tc.ng_l3_generic==1 ? 1 : 4) : tc.l3_mode,
        .full_vs_bypass = tc.full_vs_bypass,
        .input_h_active = cm.sync_active ? vmode_in.timings.h_active : 0,
        .input_v_active = cm.sync_active ? vmode_in.timings.v_active : 0,
        .h_active = out->h_active, .v_active = out->v_active,
        .h_total = out->h_total, .v_total = out->v_total,
        .h_backporch = out->h_backporch, .v_backporch = out->v_backporch,
        .h_synclen = out->h_synclen, .v_synclen = out->v_synclen,
        .h_total_adj = out->h_total_adj, .vic = vmode_out.vic,
        .pixel_clock_khz = (cm.pclk_o_hz + 500u) / 1000u,
        .tx_mode = cm.cc.tx_mode, .ycbcr_setting = cm.cc.hdmi_ycbcr_cs,
        .ycbcr_bt709 = cm.cc.tx_mode == TX_HDMI_YCBCR444 &&
            hdmi_ycbcr_use_bt709(cm.cc.hdmi_ycbcr_cs, out->v_active),
        .pq_request = hdmi_hdr_applied() == 2,
        .hlg_request = hdmi_hdr_applied() == 3,
        .hdr_selected = hdmi_hdr_eotf(tc.hdmi_hdr_mode),
        .tvp_hpll2x = cm.cc.tvp_hpll2x,
        .hdmi_ar = cm.cc.hdmi_ar, .pixel_repeat = vm_conf.hdmitx_pixr_ifr,
        .hdmi_itc = cm.cc.hdmi_itc,
        .audio_enabled = cm.cc.tx_mode != TX_DVI && cm.sync_active,
        .output_live = cm.sync_active,
        .full_tx_setup = cm.cc.full_tx_setup, .tx_pixelrep = vm_conf.tx_pixelrep,
        .hdmi_pr2x_disable = cm.cc.hdmi_pr2x_disable,
        .audio_downsample = cm.cc.audio_dw_sampl,
        .firmware_major = FW_VER_MAJOR, .firmware_minor = FW_VER_MINOR,
        .firmware_tag = diagnostic_firmware_tag(FW_SUFFIX),
    };

    hdmi_edid_summary_t sink;
    if (read_display_edid(&sink, &report)) {
        report.edid_valid = 1;
        report.cta_valid = sink.cta_valid;
        report.cta_ycbcr444 = sink.cta_ycbcr444;
        report.cta_ycbcr422 = sink.cta_ycbcr422;
        report.preferred_width = sink.preferred_width;
        report.preferred_height = sink.preferred_height;
        report.preferred_hz_x100 = sink.preferred_hz_x100;
        report.edid_extensions = sink.extension_count;
        report.pcm_channels = sink.pcm_channels;
        report.pcm_rates = sink.pcm_rates;
        report.basic_audio = sink.basic_audio;
        report.pq_supported = sink.pq;
        report.hlg_supported = sink.hlg;
        report.bt2020_rgb = sink.bt2020_rgb;
    }
    return report;
}

static void show_diag_result(void)
{
    sync_diag_qr_t qr;
    const sync_diag_context_t context = diagnostic_context();
    if (!sync_diag_make_qr(&diag_capture, &context, diag_qr_text, &qr)) {
        // Keep DIAG_STATUS so arrows cannot page through a stale QR.
        strlcpy(menu_row1, "Capture failed", LCD_ROW_LEN + 1);
        strlcpy(menu_row2, "OK to retry", LCD_ROW_LEN + 1);
        ui_disp_menu(1);
        return;
    }

    _Static_assert(DIAG_COLS == 32 && DIAG_RESULT_ROWS <= OSD_CHAR_ROWS, "QR layout");
    static const char captions[2][DIAG_COLS] = {
        "  please provide this qrcode", "  to the author for diagnosis"
    };
    diag_view = DIAG_RESULT;
    osd->osd_config.enable = 0;
    update_osd_size(&vmode_out);
    // The Avalon character RAM accepts four adjacent glyphs per write.
    for (unsigned row = 0; row < DIAG_RESULT_ROWS; ++row) {
        union { uint32_t words[DIAG_COLS / 4]; uint8_t cells[DIAG_COLS]; } line = {0};
        if (row < SYNC_DIAG_TILES) {
            for (unsigned col = 0; col < SYNC_DIAG_TILES; ++col)
                line.cells[DIAG_QR_COL + col] = sync_diag_tile(&qr, col, row);
        } else if (row > SYNC_DIAG_TILES) {
            memcpy(line.cells, captions[row - SYNC_DIAG_TILES - 1], DIAG_COLS);
        }
        for (unsigned i = 0; i < DIAG_COLS / 4; ++i)
            osd->osd_array.words[row][i] = line.words[i];
    }
    osd->osd_row_color.mask = 0;
    osd->osd_sec_enable[0].mask = (1u << DIAG_RESULT_ROWS) - 1;
    osd->osd_sec_enable[1].mask = (1u << DIAG_RESULT_ROWS) - 1;
    osd->osd_config.enable = 1;

    // Five LCD fragments retain an offline fallback if HDMI is black.
    diag_qr_page = 0;
    show_diag_qr_lcd();
}

static unsigned tune_progress;
static neo_rate_plan rate_plan;
extern const mode_data_t video_modes_plm_default[];

// Reuse the diagnostic timer. The menu states are mutually exclusive.
static void countdown_start(uint32_t ticks)
{
    diag_ticks_left=ticks;
    diag_last_tick=alt_timestamp();
}

static unsigned countdown_seconds(void)
{
    const alt_timestamp_type now=alt_timestamp();
    const alt_timestamp_type elapsed=now-(now<diag_last_tick?0:diag_last_tick);
    diag_last_tick=now;
    if (elapsed>=diag_ticks_left) return 0;
    diag_ticks_left-=elapsed;
    return 1+(diag_ticks_left-1)/diag_tick_rate;
}

// Resolution trials use the same event loop as Signal Check. No flash writes.
// The output-height override is volatile and leaves input sampling untouched.
static const unsigned short heights[2][4]={{240,480,720,1080},{288,576,864,1080}};
static uint8_t resolution_index=1;
static unsigned requested_height;
static struct {
    uint8_t pm, format, l4, l5, l3, l2, pt, input, fit, l3_generic;
    uint8_t frame_x, frame_y, crop_left, crop_right, crop_top, crop_bottom;
    unsigned height, lines, width_out, height_out;
    uint32_t field;
} prior_output;
static bool frame_preview;
static enum { TRIAL_RESOLUTION, TRIAL_FRAMING, TRIAL_FRAMING_CLOSE } output_trial_kind;

static int pal_input(void) { return cm.totlines>=300; }

static void resolution_disp(alt_u8 i)
{
    sniprintf(menu_row2,LCD_ROW_LEN+1,"%s%up%s",i?"< ":"  ",
              (unsigned)heights[pal_input()][i],i<3?" >":"");
}
static const arg_info_t resolution_arg={&resolution_index,3,resolution_disp};

void resolution_shape(mode_data_t *out, vm_proc_config_t *proc)
{
    sync_timings_t *t=&out->timings;
    unsigned mult=proc->y_rpt+1;
    if (t->interlaced) return;
    int original_backporch=t->v_backporch;
    unsigned fit = tc.ng_480_fit <= 3 ? tc.ng_480_fit : 0;
    int frame_changed = tc.ng_frame_x!=16 || tc.ng_frame_y!=16 ||
        tc.ng_crop_left || tc.ng_crop_right || tc.ng_crop_top || tc.ng_crop_bottom;
    int fit_480 = (fit || frame_changed) && mult==2 &&
        (requested_height==0 || requested_height==480);
    if (out->group==GROUP_240P && mult<=3 &&
        (requested_height==240*mult || fit_480) &&
        t->v_active==224*mult && t->v_backporch>=8*mult &&
        t->v_synclen+t->v_backporch+232*mult<t->v_total) {
        // Add blank output lines. No source line is removed or scaled.
        // Line2x positions: centered 16/16, up 8 -> 8/24, up 16 -> 0/32.
        t->v_backporch-=8*mult;
        t->v_active=240*mult;
        proc->lb_line_offset=fit_480 && fit ? 24-8*fit : 8*mult;
        proc->y_offset+=proc->lb_line_offset;
    } else if (out->group==GROUP_288P && requested_height==1080 &&
               mult==4 && t->v_active==1152 && t->v_backporch+36<=V_BPORCH_MAX &&
               proc->y_size>=72) {
        t->v_backporch+=36;
        t->v_active=1080;
        proc->y_start_lb+=9;
        proc->y_size-=72;
    }
    if (out->group==GROUP_240P && mult==2 && t->v_active==480 &&
        proc->x_size>=576 && proc->y_size>=416) {
        // Vertical trim masks the stream. Keep reading the same captured rows
        // before and after the visible window so the two line buffers stay in phase.
        unsigned left=2*tc.ng_crop_left, right=2*tc.ng_crop_right;
        unsigned top=2*tc.ng_crop_top, bottom=2*tc.ng_crop_bottom;
        int x_offset=proc->x_offset+2*((int)tc.ng_frame_x-16)+(int)left;
        unsigned x_repeat=proc->x_rpt+1;
        int y_move=2*((int)tc.ng_frame_y-16);
        int first_line=proc->lb_line_offset+y_move;
        int first_active=t->v_synclen+t->v_backporch;
        if (first_line < 1-first_active) y_move+=1-first_active-first_line;
        proc->x_offset=x_offset;
        proc->lb_line_offset+=y_move;
        proc->y_offset+=y_move+(int)top;
        proc->x_size-=left+right;
        proc->y_size-=top+bottom;
        if (x_repeat)
            proc->x_start_lb+=(left+(x_offset<0 ? -x_offset : 0))/x_repeat;
    }
    if (out->group==GROUP_240P &&
        (proc->lb_line_offset || t->v_backporch!=original_backporch)) {
        // Keep the first line-buffer read at the same time relative to input
        // VSYNC while moving the active HDMI area around it.
        int start=proc->framesync_line+t->v_backporch-original_backporch+proc->lb_line_offset;
        if (start<0) start+=t->v_total;
        if (start>=t->v_total) start-=t->v_total;
        proc->framesync_line=start;
    }
}

static void remember_output(void)
{
    prior_output.pm=tc.pm_240p;
    prior_output.format=tc.l5_fmt;
    prior_output.l2=tc.l2_mode;
    prior_output.l3=tc.l3_mode;
    prior_output.l3_generic=tc.ng_l3_generic;
    prior_output.l4=tc.l4_mode;
    prior_output.l5=tc.l5_mode;
    prior_output.pt=tc.pt_mode;
    prior_output.fit=tc.ng_480_fit;
    prior_output.frame_x=tc.ng_frame_x;
    prior_output.frame_y=tc.ng_frame_y;
    prior_output.crop_left=tc.ng_crop_left;
    prior_output.crop_right=tc.ng_crop_right;
    prior_output.crop_top=tc.ng_crop_top;
    prior_output.crop_bottom=tc.ng_crop_bottom;
    prior_output.height=requested_height;
    prior_output.input=cm.avinput;
    prior_output.lines=cm.totlines;
    prior_output.field=cm.pcnt_field;
}

static void restore_output(void)
{
    tc.pm_240p=prior_output.pm;
    tc.l5_fmt=prior_output.format;
    tc.l2_mode=prior_output.l2;
    tc.l3_mode=prior_output.l3;
    tc.ng_l3_generic=prior_output.l3_generic;
    tc.l4_mode=prior_output.l4;
    tc.l5_mode=prior_output.l5;
    tc.pt_mode=prior_output.pt;
    tc.ng_480_fit=prior_output.fit;
    tc.ng_frame_x=prior_output.frame_x;
    tc.ng_frame_y=prior_output.frame_y;
    tc.ng_crop_left=prior_output.crop_left;
    tc.ng_crop_right=prior_output.crop_right;
    tc.ng_crop_top=prior_output.crop_top;
    tc.ng_crop_bottom=prior_output.crop_bottom;
    requested_height=prior_output.height;
    resolution_index=prior_output.pm<3 ? prior_output.pm : 3;
}

static int output_source(void)
{
    return cm.sync_active && cm.progressive && cm.pcnt_field &&
        input_supported(cm.avinput) &&
        ((cm.totlines>=250 && cm.totlines<=269) ||
         (cm.totlines>=300 && cm.totlines<=320));
}

static bool output_source_unchanged(void)
{
    return output_source() && cm.avinput==prior_output.input &&
        cm.totlines==prior_output.lines &&
        nt_dist(cm.pcnt_field,prior_output.field)<=prior_output.field/500;
}

static int check_output_trial(bool quick, bool framing)
{
    diag_tick_rate=alt_timestamp_freq();
    if (!output_source() || !diag_tick_rate) {
        set_func_ret_msg(framing ? "Need 240p Line2x" : "Need 240p/288p");
        return 1;
    }
    // Compute the real line-multiplier timing before touching the transmitter.
    mode_data_t in={0}, out;
    vm_proc_config_t proc;
    in.timings.v_total=cm.totlines;
    in.timings.v_hz_x100=2700000000u/cm.pcnt_field;
    in.timings.h_synclen=cm.hsync_width;
    int aes=tc.ng_wide_sync!=NG_ARCADE && neogeo_aes_signal_supported(
        cm.avinput,cm.progressive,cm.totlines,cm.clkcnt,TVP_EXTCLK_HZ);
    if (get_pure_lm_mode(&tc,&in,&out,&proc,aes)<0) goto unsupported;
    if (framing && (out.group!=GROUP_240P || proc.y_rpt!=1 ||
        (out.timings.v_active!=448 && out.timings.v_active!=480) ||
        proc.x_size<576 || proc.y_size<416)) {
        set_func_ret_msg("Need 240p Line2x");
        return 1;
    }
    resolution_shape(&out,&proc);
    const sync_timings_t *t=&out.timings;
    if ((quick && t->v_active!=requested_height) || !t->h_synclen ||
        (unsigned)t->h_active+t->h_synclen+t->h_backporch>=t->h_total ||
        (unsigned)t->v_active+t->v_synclen+t->v_backporch>=t->v_total ||
        (uint64_t)t->h_total*t->v_total*27000000u > (uint64_t)165000000*cm.pcnt_field)
        goto unsupported;
    prior_output.width_out=t->h_active;
    prior_output.height_out=t->v_active;
    return 0;
unsupported:
    set_func_ret_msg("Mode unavailable");
    return 1;
}

static void begin_output_trial(void)
{
    diag_saved_osd_config=osd->osd_config.data;
    osd->osd_config.delta_badge=0;
    diag_view=OUTPUT_WAIT;
    diag_countdown=0;
    countdown_start(diag_tick_rate);
}

static int output_trial(int quick)
{
    if (check_output_trial(quick, false)) {
        restore_output();
        return 1;
    }
    output_trial_kind=TRIAL_RESOLUTION;
    begin_output_trial();
    update_cur_vm=1;
    return 0;
}

bool frame_preview_pending(void) { return frame_preview; }

static void begin_frame_preview(void)
{
    if (!frame_preview) {
        remember_output();
        frame_preview=true;
    }
}

static void cancel_frame_preview(void)
{
    frame_preview=false;
    restore_output();
    refresh_framing();
}

static int apply_frame_preview(void)
{
    if (check_output_trial(false, true)) {
        cancel_frame_preview();
        return 1;
    }
    refresh_framing();
    return 0;
}

static bool confirm_frame_preview(bool close)
{
    if (!frame_preview) return false;
    frame_preview=false;
    if (tc.ng_480_fit==prior_output.fit &&
        tc.ng_frame_x==prior_output.frame_x && tc.ng_frame_y==prior_output.frame_y &&
        tc.ng_crop_left==prior_output.crop_left && tc.ng_crop_right==prior_output.crop_right &&
        tc.ng_crop_top==prior_output.crop_top && tc.ng_crop_bottom==prior_output.crop_bottom)
        return false;
    output_trial_kind=close ? TRIAL_FRAMING_CLOSE : TRIAL_FRAMING;
    begin_output_trial();
    return true;
}

static int start_resolution(void)
{
    remember_output();
    int pal=pal_input();
    requested_height=heights[pal][resolution_index];
    tc.pm_240p=resolution_index==3 ? (pal?3:4) : resolution_index;
    if (!resolution_index) tc.pt_mode=0;
    if (pal) {
        if (resolution_index==1) tc.l2_mode=0;
        if (resolution_index==2) tc.l3_mode=0;
        if (resolution_index==3) tc.l4_mode=0;
    } else {
        // Carry the 384-column sampling preset across CPS2 multipliers.
        int cps=tc.ng_wide_sync==NG_ARCADE && cm.totlines==262;
        if (cps && resolution_index==1) tc.l2_mode=2;
        if (cps && resolution_index==2) tc.l3_mode=3;
        if (resolution_index==3) {
            tc.l5_fmt=0;
            if (cps) tc.l5_mode=2;
        }
    }
    return output_trial(1);
}

static void output_prompt(unsigned seconds)
{
    diag_countdown=seconds;
    osd->osd_config.enable=1;
    osd->osd_config.diag_tiles=0;
    update_osd_size(&vmode_out);
    if (output_trial_kind==TRIAL_RESOLUTION)
        sniprintf(menu_row1,LCD_ROW_LEN+1,"Keep %ux%u?",prior_output.width_out,prior_output.height_out);
    else
        strlcpy(menu_row1,"Keep framing?",LCD_ROW_LEN+1);
    sniprintf(menu_row2,LCD_ROW_LEN+1,"OK keep BACK  %us",seconds);
    ui_disp_menu(1);
    osd->osd_row_color.mask=1;
}

// Wait for program_mode to finish before accepting a new OK or starting 5 s.
static int poll_output(int back, int accept)
{
    bool live=output_source_unchanged();
    unsigned seconds=countdown_seconds();
    int applied=!update_cur_vm && cm.cc.pm_240p==tc.pm_240p &&
        cm.cc.ng_l3_generic==tc.ng_l3_generic &&
        vmode_out.timings.h_active==prior_output.width_out &&
        vmode_out.timings.v_active==prior_output.height_out;
    if (!back && live && seconds) {
        if (diag_view==OUTPUT_WAIT) {
            if (applied) {
                diag_view=OUTPUT_CONFIRM;
                countdown_start(5*diag_tick_rate);
                output_prompt(5);
            }
            return 1;
        }
        if (applied) {
            if (accept) return 0;
            if (seconds!=diag_countdown) output_prompt(seconds);
            return 1;
        }
    }
    restore_output();
    if (output_trial_kind==TRIAL_RESOLUTION) update_cur_vm=1;
    else refresh_framing();
    return 0;
}

static void rate_finish(int keep)
{
    if (!rate_plan.active) return;
    if (keep) {
        phase_scan_confirmed();
        rate_plan.active=0;
    }
    else {
        rate_undo(&rate_plan,video_modes_plm);
        update_cur_vm=1;
    }
}

static int rate_live(void)
{
    return rate_source(&rate_plan,&cm) && cm.id==rate_plan.id &&
        vmode_in.timings.h_total==rate_plan.total && !vmode_in.timings.h_total_adj;
}

static void tune_title(void)
{
    diag_view=TUNE_RUNNING;
    tune_progress=0;
    strlcpy(menu_row1,"Neo Auto Tune",LCD_ROW_LEN+1);
    strlcpy(menu_row2,"Hold still 01/26",LCD_ROW_LEN+1);
    ui_disp_menu(1);
}

static const char tune_prompt[][OSD_CHAR_COLS+1] = {
    "   IMPORTANT:",
    "",
    "  PLEASE PAUSE",
    "   THE IMAGE!",
    "",
    "  OK   - START",
    "  BACK - CANCEL"
};
enum { TUNE_PROMPT_ROWS = sizeof(tune_prompt)/sizeof(tune_prompt[0]) };

// Passing NULL from the help panel only inspects the current configuration.
// Revalidate on both OK presses. Only the second may stage a rate edit.
static char *tune_check(neo_rate_plan *plan)
{
    if (!cm.sync_active || !cm.progressive || (cm.avinput!=AV1_RGBs && cm.avinput!=AV3_RGBs))
        return "RGBS sync needed";
    if (!tune_target) {
        if (vmode_in.timings.h_active!=320 && vmode_in.timings.h_active!=384)
            return "Use 320/384 cols";
        if (vmode_in.timings.v_active<200 || vmode_in.timings.v_active>288 ||
            cm.totlines<250 || cm.totlines>320)
            return "Use 240p/288p";
        return NULL;
    }
    switch (rate_stage(plan,tune_target,&cm,&tc,video_modes_plm,
                       video_modes_plm_default,num_video_modes_plm)) {
        case RATE_READY: return NULL;
        case RATE_NEED_SYNC: return "RGBS sync needed";
        case RATE_WRONG_LINES: return tune_target==RATE_AES ? "Need 264p AES" : "Need 262p CPS2";
        case RATE_WRONG_PRESET: return tune_target==RATE_AES ? "Use AES preset" : "Use Arcade RGBS";
        case RATE_BAD_GEOMETRY: return "Check timings";
        default: return "Check line mode";
    }
}

static int start_tune(void)
{
    char *reason=tune_check(NULL);
    if (reason) { set_func_ret_msg(reason); return 1; }
    diag_saved_osd_config=osd->osd_config.data;
    osd->osd_config.delta_badge=0;
    diag_view=TUNE_PROMPT;
    osd->osd_config.enable=0;
    osd->osd_config.diag_tiles=0;
    osd->osd_config.status_black=0;
    update_osd_size(&vmode_out);
    for (unsigned i=0; i<TUNE_PROMPT_ROWS; ++i)
        strncpy((char*)osd->osd_array.data[i][0],tune_prompt[i],OSD_CHAR_COLS);
    osd->osd_sec_enable[0].mask=(1u<<TUNE_PROMPT_ROWS)-1;
    osd->osd_sec_enable[1].mask=0;
    osd->osd_config.highlight_color=6; // Yellow heading
    osd->osd_row_color.mask=1;
    osd->osd_config.enable=1;
    strlcpy(menu_row1,"PAUSE THE IMAGE!",LCD_ROW_LEN+1);
    strlcpy(menu_row2,"OK GO  BACK EXIT",LCD_ROW_LEN+1);
    lcd_write(menu_row1,menu_row2);
    return 0;
}

static int begin_tune(void)
{
    diag_tick_rate=alt_timestamp_freq();
    if (!diag_tick_rate) { set_func_ret_msg("Timer error"); return 1; }
    char *reason=tune_check(&rate_plan);
    if (reason) { set_func_ret_msg(reason); return 1; }
    if (!rate_plan.active && neo_tune_begin()!=NT_MORE) {
        set_func_ret_msg("Use 320/384 cols");
        return 1;
    }
    osd->osd_config.enable=1;
    if (rate_plan.active) {
        diag_view=TUNE_SETTLE;
        update_cur_vm=1;
        countdown_start(diag_tick_rate/5);
        sniprintf(menu_row1,LCD_ROW_LEN+1,"H total %u",(unsigned)rate_plan.total);
        strlcpy(menu_row2,"Checking lock...",LCD_ROW_LEN+1);
        ui_disp_menu(1);
    } else tune_title();
    return 0;
}

static void confirm_rate(unsigned seconds)
{
    diag_countdown=seconds;
    sniprintf(menu_row1,LCD_ROW_LEN+1,"H%u P%02u  %2us",(unsigned)rate_plan.total,
              (unsigned)vmode_in.sampler_phase,seconds);
    strlcpy(menu_row2,"OK yes   BACK no",LCD_ROW_LEN+1);
    ui_disp_menu(1);
}

static void poll_tune(int cancel)
{
    unsigned step=0,phase=0;
    int result=NT_SIGNAL;
    if (diag_view==TUNE_SETTLE) {
        if (cancel) { rate_finish(0); return; }
        if (rate_source(&rate_plan,&cm)) {
            if (countdown_seconds()) return;
            if (rate_live() && neo_tune_begin()==NT_MORE) { tune_title(); return; }
        }
    } else result=neo_tune_poll(cancel,&step,&phase);
    if (result==NT_MORE && step==tune_progress) return;
    if (result==NT_MORE) {
        tune_progress=step;
        sniprintf(menu_row2,LCD_ROW_LEN+1,"Hold still %02u/%u",step+1,NT_COUNT);
    } else {
        static const char *const msg[]={"","Phase set","Kept phase","Low detail",
            "Unstable","Signal changed","Timeout","Check ADC","Cancelled",
            "Check H. rate","Phase uncertain"};
        if (rate_plan.active && (result==NT_APPLY || result==NT_KEEP)) {
            if (rate_live()) {
                diag_view=TUNE_CONFIRM;
                countdown_start(12*diag_tick_rate);
                confirm_rate(12);
                return;
            }
            result=NT_SIGNAL;
        }
        if (result==NT_APPLY || result==NT_KEEP) phase_scan_confirmed();
        diag_view=TUNE_RESULT;
        strlcpy(menu_row1,msg[result],LCD_ROW_LEN+1);
        if (rate_plan.active) {
            rate_finish(0);
            strlcpy(menu_row2,"Restored    BACK",LCD_ROW_LEN+1);
        } else if (result==NT_RATE || result==NT_UNSURE)
            strlcpy(menu_row2,"Kept phase  BACK",LCD_ROW_LEN+1);
        else if (result==NT_MOVING || result==NT_WEAK)
            strlcpy(menu_row2,result==NT_MOVING?"Pause game  BACK":"Use text    BACK",LCD_ROW_LEN+1);
        else sniprintf(menu_row2,LCD_ROW_LEN+1,"Phase %02u   BACK",phase);
    }
    ui_disp_menu(1);
}

static void show_diag_countdown(unsigned seconds)
{
    diag_countdown = seconds;
    strlcpy(menu_row1, "Reproduce issue", LCD_ROW_LEN + 1);
    sniprintf(menu_row2, LCD_ROW_LEN + 1, "Capturing %us", seconds);
    ui_disp_menu(1);
}

static int start_diag_capture(void)
{
    diag_tick_rate = alt_timestamp_freq();
    if (!diag_tick_rate) {
        set_func_ret_msg("Timer unavailable");
        return 1;
    }

    diag_capture = (sync_diag_capture_t){0};
    if (diag_view!=DIAG_STATUS) diag_saved_osd_config=osd->osd_config.data;
    diag_view=DIAG_CAPTURING;
    osd->osd_config.data=diag_saved_osd_config;
    osd->osd_config.delta_badge=0;
    osd->osd_config.enable=1;
    const unsigned seconds=durations[duration_index];
    show_diag_countdown(seconds);
    countdown_start(seconds*diag_tick_rate);
    return 0;
}

enum { INFO_ONLY, SINGLE, DOUBLE, CHECK, UNKNOWN };

static void health_row(unsigned row, const char *label, const char *value, unsigned grade)
{
    char field[OSD_CHAR_COLS]={0};
    strncpy((char*)osd->osd_array.data[row][0],label,OSD_CHAR_COLS);
    strncpy(field,value,grade==INFO_ONLY ? OSD_CHAR_COLS : 13);
    if (grade!=INFO_ONLY) {
        field[13]=grade==CHECK ? '!' : grade==UNKNOWN ? '-' : 3; // ROM heart
        if (grade==DOUBLE) field[14]=3;
    }
    memcpy((char*)osd->osd_array.data[row][1],field,OSD_CHAR_COLS);
}

static void show_signal_check(void)
{
    const sync_health_t *h=&diag_capture.health;
    const sync_diag_sample_t *v=&h->last_valid;
    const unsigned seconds=durations[duration_index];
    const unsigned lines=v->v_total;
    const bool rgbs=cm.avinput==AV1_RGBs || cm.avinput==AV3_RGBs;
    const bool wide=rgbs && (tc.ng_wide_sync==NG_WIDE_264 || tc.ng_wide_sync==NG_WIDE_312);
    const bool arcade=tc.ng_wide_sync==NG_ARCADE;
    const unsigned target=arcade ? 262 : tc.ng_wide_sync==NG_WIDE_312 ? 312 : 264;
    // 27 MHz ticks per field. Timings are references, not board identification.
    const bool matches=rgbs && (arcade ? sync_health_reference(h,262,452736) :
        target==312 ? (sync_health_reference(h,312,539136) || sync_health_reference(h,312,535392)) :
        (sync_health_reference(h,264,456192) || sync_health_reference(h,264,453024)));
    const bool stable=sync_health_stable(h);
    const bool wrong=rgbs && !arcade && lines!=target;
    const bool ok=stable && !wrong;
    const bool available=h->good!=0;
    const bool active=available && cm.sync_active && cm.progressive && !h->interrupted;
    const phase_hint_t hint=active && ok && rgbs ? neo_phase_hint() : PH_NONE;
    const char *status=!available ? (h->interlaced ? "INTERLACED" : "NO SIGNAL") :
        wrong ? "CHECK MODE" : h->drops ? "SYNC LOSS" : h->recovered ? "RECOVERED" :
        h->unlocked ? "NO WIDE LOCK" : h->incomplete ? "INCOMPLETE" :
        !stable ? "UNSTABLE" : "STABLE";
    const unsigned quality=stable ? DOUBLE : SINGLE;
    const unsigned timing=matches ? quality : UNKNOWN;
    char text[OSD_CHAR_COLS+1];
    diag_view=DIAG_STATUS;
    osd->osd_config.enable=0;
    osd->osd_config.diag_tiles=0;
    osd->osd_config.status_black=0;
    osd->osd_config.highlight_color=6;
    osd->osd_config.x_offset=3;
    osd->osd_config.y_offset=3;
    update_osd_size(&vmode_out);
    health_row(0," NEOOSSC"," SIGNAL CHECK",INFO_ONLY);
    sniprintf(text,sizeof(text)," %u sec snapshot",seconds);
    health_row(1,cm.avinput==AV3_RGBs ? " AV3 / RGBS" : cm.avinput==AV1_RGBs ? " AV1 / SCART" : input_supported(cm.avinput) ? avinput_str[cm.avinput] : " No input",text,INFO_ONLY);
    health_row(3," Sync status",status,ok ? (matches?DOUBLE:SINGLE) : CHECK);
    if (available) {
        sniprintf(text,sizeof(text)," %up %s",lines,rgbs?"RGBS":component_input(cm.avinput)?"YPbPr":"RGsB");
        health_row(5," Input mode",text,wrong?CHECK:rgbs && lines==target?quality:UNKNOWN);
        unsigned hz100=(2700000000u+v->field_ticks/2)/v->field_ticks;
        sniprintf(text,sizeof(text)," %u.%02u Hz",hz100/100,hz100%100);
        health_row(6," Refresh rate",text,timing);
        unsigned khz100=(unsigned)((2700000ull*lines+v->field_ticks/2)/v->field_ticks);
        sniprintf(text,sizeof(text)," %u.%02u kHz",khz100/100,khz100%100);
        health_row(7," Line frequency",text,timing);
        unsigned hs=(v->hsync_ticks*100u+13u)/27u;
        sniprintf(text,sizeof(text)," %u.%02u us",hs/100,hs%100);
        health_row(8," H-sync width",text,UNKNOWN);
    } else {
        health_row(5," Input mode"," No input",CHECK);
        health_row(6," Refresh rate"," N/A",UNKNOWN);
        health_row(7," Line frequency"," N/A",UNKNOWN);
        health_row(8," H-sync width"," N/A",UNKNOWN);
    }
    const bool wide_issue=!active || h->unlocked || h->recovered || h->drops;
    health_row(10," AES Wide Sync",!wide ? " Off" : !active ? " No lock" :
               !(v->flags & SYNC_DIAG_WIDE_LOCK) ? " Unlocked" :
               h->drops || h->unlocked ? " Reacquired" : h->recovered ? " Recovered" : " Locked",
               !wide ? UNKNOWN : wide_issue ? CHECK : quality);
    sniprintf(text,sizeof(text)," %u detected",(unsigned)h->drops);
    health_row(11," Sync drops",h->drops ? text : available ? " None seen" : " N/A",
               h->drops ? CHECK : !available ? UNKNOWN : quality);
    sniprintf(text,sizeof(text)," %u",(unsigned)v->h_total);
    health_row(13," Samples / line",available && v->h_total ? text : " N/A",
               matches && ((arcade && v->h_total==512) || (target==264 && v->h_total==384)) ? SINGLE : UNKNOWN);
    sniprintf(text,sizeof(text)," %02u / 31",(unsigned)vmode_in.sampler_phase);
    health_row(14," Phase",active ? text : " N/A",UNKNOWN);
    // Only an accepted scan earns a heart. A passive result is advisory.
    static const char *const phase_text[] = {
        [PH_NONE]=" Not checked", [PH_LIMITED]=" Limited (2x)", [PH_LOCAL]=" Local peak",
        [PH_TRY]=" Try tuning", [PH_SCAN]=" Scan passed", [PH_WEAK]=" Low detail",
        [PH_MOVING]=" Moving", [PH_UNSURE]=" Inconclusive", [PH_RATE]=" Check rate"
    };
    health_row(15," Neo Auto Tune",!rgbs ? " N/A" : phase_text[hint],
               hint==PH_SCAN ? SINGLE : (hint==PH_TRY || hint==PH_RATE) ? CHECK : UNKNOWN);
    sniprintf(text,sizeof(text)," seen in %u sec",seconds);
    health_row(17,ok ? " No sync issues" : wrong && available ? " Check preset" : " Check source",
                  ok ? text : wrong && available ? " and retest" : " and cable",INFO_ONLY);
    health_row(19,diag_capture.have_sample ? " OK  Show QR" : " No QR data"," >   Retest",INFO_ONLY);
    health_row(20," BACK  Exit","",INFO_ONLY);
    for (unsigned i=0;i<HEALTH_ROWS;i++)
        if (i==2 || i==4 || i==9 || i==12 || i==16 || i==18) health_row(i,"","",INFO_ONLY);
    osd->osd_row_color.mask=9u | (!ok ? (1u<<17) : 0) | (h->drops ? (1u<<11) : 0) |
        ((wide && wide_issue) ? (1u<<10) : 0) | (hint<0 ? (1u<<15) : 0);
    osd->osd_sec_enable[0].mask=osd->osd_sec_enable[1].mask=(1u<<HEALTH_ROWS)-1;
    osd->osd_config.enable=1;
    strlcpy(menu_row1,status,LCD_ROW_LEN+1);
    strlcpy(menu_row2,diag_capture.have_sample ? "OK QR   > RETEST" : "> RETEST    BACK",LCD_ROW_LEN+1);
    lcd_write(menu_row1,menu_row2);
}

/* EDID is sent by the display to the OSSC. The upper rows describe the
 * OSSC's current output, while the lower rows show advertised sink data. */
static void show_hdmi_status(void)
{
    hdmi_edid_summary_t sink;
    const bool valid = read_display_edid(&sink, NULL);
    char text[OSD_CHAR_COLS+1];

    diag_view = INFO_PAGES;
    osd->osd_config.enable = 0;
    osd->osd_config.diag_tiles = 0;
    osd->osd_config.status_black = 0;
    osd->osd_config.delta_badge = 0;
    osd->osd_config.x_offset = 3;
    osd->osd_config.y_offset = 3;
    update_osd_size(&vmode_out);
    for (unsigned i = 0; i < 19; ++i) health_row(i, "", "", INFO_ONLY);
    health_row(0, " HDMI OUTPUT", " INFO 3/5", INFO_ONLY);
    health_row(1, " TX mode", cm.cc.tx_mode == TX_DVI ? " DVI" :
               cm.cc.tx_mode == TX_HDMI_YCBCR444 ? " YCbCr444" : " RGB444", INFO_ONLY);
    if (cm.sync_active) {
        sniprintf(text, sizeof(text), " %ux%u", (unsigned)vmode_out.timings.h_active,
                  (unsigned)vmode_out.timings.v_active);
        health_row(2, " Raster", text, INFO_ONLY);
        uint32_t pixels = (uint32_t)vmode_out.timings.h_total * vmode_out.timings.v_total;
        unsigned hz100 = pixels && cm.pclk_o_hz ?
            (unsigned)(((uint64_t)cm.pclk_o_hz * 100u + pixels/2) / pixels) :
            vmode_out.timings.v_hz_x100;
        sniprintf(text, sizeof(text), " %u.%02u Hz", hz100/100, hz100%100);
        health_row(3, " Mode rate", text, INFO_ONLY);
    } else {
        health_row(2, " Raster", " No signal", INFO_ONLY);
        health_row(3, " Mode rate", " N/A", INFO_ONLY);
    }
    health_row(4, " Audio config", cm.cc.tx_mode == TX_DVI || !cm.sync_active ? " Off" :
               tc.audio_dw_sampl ? " PCM 2ch 48k" : " PCM 2ch 96k", INFO_ONLY);
    health_row(5, " HDR request", hdmi_hdr_applied() == 3 ? " HLG (flag)" :
               hdmi_hdr_applied() == 2 ? " PQ (test)" : " Off", INFO_ONLY);
    health_row(6, " Pixel path", " 8-bit SDR", INFO_ONLY);
    health_row(7, " YCbCr CSC", cm.cc.tx_mode != TX_HDMI_YCBCR444 ? " N/A" :
               hdmi_ycbcr_use_bt709(tc.hdmi_ycbcr_cs, vmode_out.timings.v_active) ?
               " BT.709" : " BT.601", INFO_ONLY);
    health_row(8, " DISPLAY EDID", " SINK -> OSSC", INFO_ONLY);
    health_row(9, " Monitor", valid && sink.name[0] ? sink.name : valid ? " Unnamed" : " Read failed", INFO_ONLY);
    if (valid && sink.preferred_width) {
        sniprintf(text, sizeof(text), " %ux%u",
                  (unsigned)sink.preferred_width, (unsigned)sink.preferred_height);
        health_row(10, " Preferred", text, INFO_ONLY);
        sniprintf(text, sizeof(text), " %u.%02u Hz",
                  (unsigned)(sink.preferred_hz_x100/100),
                  (unsigned)(sink.preferred_hz_x100%100));
        health_row(11, " Pref. rate", text, INFO_ONLY);
    } else {
        health_row(10, " Preferred", valid ? " Not listed" : " Unknown", INFO_ONLY);
    }
    if (valid && sink.cta_valid) {
        if (sink.pcm_channels)
            sniprintf(text, sizeof(text), " %uch LPCM", sink.pcm_channels);
        else
            strlcpy(text, sink.basic_audio ? " Basic audio" : " Not listed", sizeof(text));
        health_row(12, " Sink audio", text, INFO_ONLY);
        if (sink.pcm_channels)
            sniprintf(text, sizeof(text), " %s / %s",
                      sink.pcm_rates & 4 ? "Yes" : "No",
                      sink.pcm_rates & 16 ? "Yes" : "No");
        else
            strlcpy(text, " Unknown", sizeof(text));
        health_row(13, " PCM 48/96k", text, INFO_ONLY);
        health_row(14, " HDR PQ", sink.pq ? " Supported" : " Not listed", INFO_ONLY);
        health_row(15, " BT.2020 RGB", sink.bt2020_rgb ? " Supported" : " Not listed", INFO_ONLY);
        health_row(16, " HLG", sink.hlg ? " Supported" : " Not listed", INFO_ONLY);
    } else {
        health_row(12, " Sink audio", " Not listed", INFO_ONLY);
        health_row(13, " PCM 48/96k", " Unknown", INFO_ONLY);
        health_row(14, " HDR PQ", " Unknown", INFO_ONLY);
        health_row(15, " BT.2020 RGB", " Unknown", INFO_ONLY);
    }
    health_row(17, " EDID", !valid ? " Invalid / absent" :
               sink.cta_valid ? " Base + CTA OK" : " Base only", INFO_ONLY);
    health_row(18, " < Prev OK Read", "> Next BACK Exit", INFO_ONLY);
    osd->osd_row_color.mask = 1u | (1u<<8);
    osd->osd_sec_enable[0].mask = osd->osd_sec_enable[1].mask = (1u<<19)-1;
    osd->osd_config.enable = 1;
    strlcpy(menu_row1, "Infos 3/5 HDMI", LCD_ROW_LEN+1);
    strlcpy(menu_row2, valid ? "< > OK refresh" : "EDID unavailable", LCD_ROW_LEN+1);
    lcd_write(menu_row1, menu_row2);
}

static void info_begin(const char *title, const char *number)
{
    osd->osd_config.enable=0;
    osd->osd_config.diag_tiles=0;
    osd->osd_config.status_black=0;
    osd->osd_config.delta_badge=0;
    osd->osd_config.highlight_color=6;
    osd->osd_config.x_offset=3;
    osd->osd_config.y_offset=3;
    update_osd_size(&vmode_out);
    for (unsigned i=0;i<19;i++) health_row(i,"","",INFO_ONLY);
    health_row(0,title,number,INFO_ONLY);
}

static void info_end(const char *lcd_title)
{
    health_row(18," < Prev OK Read","> Next BACK Exit",INFO_ONLY);
    osd->osd_row_color.mask=1u;
    osd->osd_sec_enable[0].mask=osd->osd_sec_enable[1].mask=(1u<<19)-1;
    osd->osd_config.enable=1;
    strlcpy(menu_row1,lcd_title,LCD_ROW_LEN+1);
    strlcpy(menu_row2,"< > page OK read",LCD_ROW_LEN+1);
    lcd_write(menu_row1,menu_row2);
}

// tools/build_custom_firmware.py fills the two counts in the XIP image after
// a successful fit. A direct CPU build leaves both counts zero.
static const struct {
    char tag[8];
    uint16_t used, total;
} fpga_fit_info __attribute__((used)) = { "NEOFIT1", 0, 0 };

static void show_info_page(void)
{
    char text[OSD_CHAR_COLS+1];
    const sync_health_t *h=&info_capture.health;
    const sync_diag_sample_t *v=&h->last_valid;
    const bool scart=cm.avinput==AV1_RGBs;
    const bool live=cm.sync_active && h->good && v->field_ticks && v->v_total;
    const bool stable=live && sync_health_stable(h);
    if (info_page==2) {
        show_hdmi_status(); // EDID I2C is read only on entry or OK.
        return;
    }
    if (info_page==0) {
        info_begin(" AV1 / SCART"," INFO 1/5");
        health_row(2," Selected input",scart ? " AV1 RGBS" : " Not AV1",INFO_ONLY);
        health_row(3," SCART path", " THS -> TVP7002",INFO_ONLY);
        health_row(4," Sync source",scart ? " SOG2 / RGBS" : " N/A",INFO_ONLY);
        health_row(6," Video lock",!scart ? " N/A" : cm.sync_active ? " Active" : " No signal",INFO_ONLY);
        health_row(7," Scan type",!scart || !cm.sync_active ? " N/A" : cm.progressive ? " Progressive" : " Interlaced",INFO_ONLY);
        if (live && scart) {
            sniprintf(text,sizeof(text)," %u lines",(unsigned)v->v_total);
            health_row(8," Field height",text,INFO_ONLY);
            sniprintf(text,sizeof(text)," %u.%02u Hz",(unsigned)(2700000000ull/v->field_ticks/100),
                      (unsigned)((2700000000ull/v->field_ticks)%100));
            health_row(9," Field rate",text,INFO_ONLY);
        } else {
            health_row(8," Field height"," N/A",INFO_ONLY);
            health_row(9," Field rate"," N/A",INFO_ONLY);
        }
        sniprintf(text,sizeof(text)," %u / 31",(unsigned)vmode_in.sampler_phase);
        health_row(11," Sample phase",scart ? text : " N/A",INFO_ONLY);
        sniprintf(text,sizeof(text)," %u",(unsigned)vmode_in.timings.h_total);
        health_row(12," Samples / line",scart ? text : " N/A",INFO_ONLY);
        health_row(13," Video LPF",tc.video_lpf<6 ? video_lpf_desc[tc.video_lpf] : " Unknown",INFO_ONLY);
        health_row(15," RGB levels"," Not measured",INFO_ONLY);
        health_row(16," SCART audio"," See System",INFO_ONLY);
        health_row(17," Signal facts"," Live / config",INFO_ONLY);
        info_end("Infos 1/5 AV1");
    } else if (info_page==1) {
        info_begin(" SYNC / QUALITY"," INFO 2/5");
        health_row(2," Input",!input_supported(cm.avinput) ? " None" :
                   cm.avinput==AV1_RGBs ? " AV1 SCART" : cm.avinput==AV3_RGBs ? " AV3 RGBS" : " Other",INFO_ONLY);
        health_row(3," Sync state",!cm.sync_active ? " No signal" : !h->good ? " Collecting" :
                   stable ? " Stable" : " Check signal",INFO_ONLY);
        if (live) {
            unsigned hz100=(unsigned)((2700000000ull+v->field_ticks/2)/v->field_ticks);
            sniprintf(text,sizeof(text)," %u.%02u Hz",hz100/100,hz100%100);
            health_row(5," Field rate",text,INFO_ONLY);
            unsigned khz100=(unsigned)((2700000ull*v->v_total+v->field_ticks/2)/v->field_ticks);
            sniprintf(text,sizeof(text)," %u.%02u kHz",khz100/100,khz100%100);
            health_row(6," Line rate",text,INFO_ONLY);
            sniprintf(text,sizeof(text)," %u",(unsigned)v->v_total);
            health_row(7," Lines / field",text,INFO_ONLY);
            sniprintf(text,sizeof(text)," %u.%02u us",(unsigned)((v->hsync_ticks*100u/27u)/100),
                      (unsigned)((v->hsync_ticks*100u/27u)%100));
            health_row(8," H-sync width",text,INFO_ONLY);
        } else {
            for (unsigned row=5;row<=8;row++)
                health_row(row,row==5 ? " Field rate" : row==6 ? " Line rate" :
                           row==7 ? " Lines / field" : " H-sync width"," N/A",INFO_ONLY);
        }
        health_row(10," Wide setting",tc.ng_wide_sync==NG_WIDE_264 ? " AES 264p" :
                   tc.ng_wide_sync==NG_WIDE_312 ? " AES PAL" :
                   tc.ng_wide_sync==NG_ARCADE ? " Arcade" : " Standard",INFO_ONLY);
        health_row(11," Wide lock",!live ? " N/A" :
                   !(v->flags&SYNC_DIAG_WIDE_ENABLED) ? " Not enabled" :
                   (v->flags&SYNC_DIAG_WIDE_LOCK) ? " Locked" : " Unlocked",INFO_ONLY);
        sniprintf(text,sizeof(text)," %u / %u",(unsigned)h->good,(unsigned)h->drops);
        health_row(12," Good / drops",text,INFO_ONLY);
        health_row(13," Recovery",h->recovered ? " Observed" : " None seen",INFO_ONLY);
        health_row(15," Window", " Recent samples",INFO_ONLY);
        health_row(16," Confidence",!live || h->good<2 ? " Collecting" : stable ? " Stable window" : " Check / retry",INFO_ONLY);
        health_row(17," Auto Tune",!live ? " N/A" : neo_phase_hint()==PH_TRY ? " Recommended" :
                   neo_phase_hint()==PH_SCAN ? " Scan passed" : " See Diagnostics",INFO_ONLY);
        info_end("Infos 2/5 Sync");
    } else if (info_page==3) {
        info_begin(" SYSTEM / AUDIO"," INFO 4/5");
        sniprintf(text,sizeof(text)," %u.%02u" FW_SUFFIX,FW_VER_MAJOR,FW_VER_MINOR);
        health_row(2," Firmware",text,INFO_ONLY);
        sniprintf(text,sizeof(text),active_sd_slot ? " SD %u" : " Internal %u",
                  (unsigned)(active_sd_slot ? active_sd_slot-1 : profile_sel));
        health_row(3," Active profile",text,INFO_ONLY);
        health_row(4," Source",cm.avinput==AV1_RGBs ? " AV1 SCART" :
                   cm.avinput==AV3_RGBs ? " AV3 RGBS" : " Other",INFO_ONLY);
        health_row(6," Audio ADC",pcm1862_active ? " Detected" : " Not detected",INFO_ONLY);
        health_row(7," Audio level"," Not measured",INFO_ONLY);
        health_row(8," HDMI audio",cm.cc.tx_mode==TX_DVI || !cm.sync_active ? " Off" :
                   tc.audio_dw_sampl ? " Config 48 kHz" : " Config 96 kHz",INFO_ONLY);
        health_row(9," Audio input",cm.avinput==AV1_RGBs ? " AV1 analog" : " Other input",INFO_ONLY);
        health_row(11," Output mode",cm.cc.tx_mode==TX_DVI ? " DVI" : " HDMI",INFO_ONLY);
        health_row(12," Signal",cm.sync_active ? " Active" : " No input",INFO_ONLY);
        // Volatile reads keep the compiler from substituting the initial zeros.
        unsigned used = *(const volatile uint16_t *)&fpga_fit_info.used;
        unsigned total = *(const volatile uint16_t *)&fpga_fit_info.total;
        if (total && used <= total) {
            unsigned available = total - used;
            unsigned percent = (10000u * available + total / 2) / total;
            sniprintf(text,sizeof(text)," %u / %u",available,total);
            health_row(13," FPGA LE free",text,INFO_ONLY);
            sniprintf(text,sizeof(text)," %u.%02u%%",percent/100,percent%100);
            health_row(14," FPGA free (%)",text,INFO_ONLY);
        } else {
            health_row(13," FPGA LE free"," Unavailable",INFO_ONLY);
            health_row(14," FPGA free (%)"," -",INFO_ONLY);
        }
        health_row(15," Notes"," Audio presence",INFO_ONLY);
        health_row(16,""," is not sampled",INFO_ONLY);
        health_row(17," EDID / HDMI"," Previous page",INFO_ONLY);
        info_end("Infos 4/5 Sys");
    } else {
        info_begin(" CREDITS"," INFO 5/5");
        health_row(2," Original OSSC","Markus Hiienkari",INFO_ONLY);
        health_row(3," Author name"," marqs",INFO_ONLY);
        health_row(4," Source", " github.com/",INFO_ONLY);
        health_row(5,"", " marqs85/ossc",INFO_ONLY);
        health_row(7," NeoOSSC fork", " Nic034",INFO_ONLY);
        health_row(8," Source", " github.com/",INFO_ONLY);
        health_row(9,"", " nic034/neoossc",INFO_ONLY);
        health_row(10," X page", " x.com/nic0344",INFO_ONLY);
        health_row(12," Delta Island", " Community forum",INFO_ONLY);
        health_row(13," Website", "delta-island.com",INFO_ONLY);
        health_row(14,"", " /forum",INFO_ONLY);
        health_row(16," Original credits", " See OSSC repo",INFO_ONLY);
        health_row(17," Source license", " GPLv3+",INFO_ONLY);
        info_end("Infos 5/5 Credit");
    }
}

static int start_info_pages(void)
{
    diag_saved_osd_config=osd->osd_config.data;
    info_capture=(sync_diag_capture_t){0};
    info_ticks=0;
    info_page=0;
    diag_view=INFO_PAGES;
    sync_diag_sample_input(&info_capture);
    show_info_page();
    return 0;
}

static void update_diag_countdown(void)
{
    const unsigned seconds=countdown_seconds();
    if (!seconds) {
        show_signal_check();
        return;
    }
    if (seconds != diag_countdown)
        show_diag_countdown(seconds);
}

MENU(menu_diagnostics, P99_PROTECT({ \
    { "Signal Check", OPT_FUNC_CALL, { .fun = { start_diag_capture, &duration_arg } } },
    { "Infos", OPT_FUNC_CALL, { .fun = { start_info_pages, NULL } } },
}))

MENU(menu_main, P99_PROTECT({ \
    { "Video input >", OPT_SUBMENU, { .sub = { &menu_n3_source, NULL, NULL } } },
    { "AES Wide Sync >", OPT_SUBMENU, { .sub = { &menu_n3_sync, NULL, NULL } } },
    { "Neo Auto Tune", OPT_FUNC_CALL, { .fun = { start_tune, &tune_arg } } },
    { "Picture >", OPT_SUBMENU, { .sub = { &menu_n3_look, NULL, NULL } } },
    { "Profiles >", OPT_SUBMENU, { .sub = { &menu_n3_presets, NULL, NULL } } },
    { "Advanced >", OPT_SUBMENU, { .sub = { &menu_n3_expert, NULL, NULL } } },
    { "Resolution", OPT_FUNC_CALL, { .fun = { start_resolution, &resolution_arg } } },
    { "Diagnostics >", OPT_SUBMENU, { .sub = { &menu_diagnostics, NULL, NULL } } },
}))

// Five slots leave room for nested Neo Geo settings and custom menus.
menunavi navi[] = {{&menu_main, 0}, {NULL, 0}, {NULL, 0}, {NULL, 0}, {NULL, 0}};
alt_u8 navlvl = 0;

static int osd_list_iter;
char tmpbuf[SD_BLK_SIZE]; // 512 byte temp buffer for data

// Pointer to custom menu display function
void (*cstm_f)(menucode_id, int);

menunavi* get_current_menunavi() {
    return &navi[navlvl];
}

void init_menu() {
    // Setup OSD
    osd->alert=0;
    osd->osd_config.x_size = 0;
    osd->osd_config.y_size = 0;
    osd->osd_config.x_offset = 3;
    osd->osd_config.y_offset = 3;
    osd->osd_config.enable = 1;
    osd->osd_config.status_timeout = 1;
    osd->osd_config.border_color = 1;

}

void write_option_value(const menuitem_t *item, int func_called, int retval)
{
    switch (item->type) {
        case OPT_AVCONFIG_SELECTION:
            // Imported profiles can contain values outside the current menu.
            if (*item->sel.data<item->sel.min || *item->sel.data>item->sel.max)
                strlcpy(menu_row2,"Invalid setting",LCD_ROW_LEN+1);
            else strncpy(menu_row2, item->sel.setting_str[*item->sel.data], LCD_ROW_LEN+1);
            break;
        case OPT_AVCONFIG_NUMVALUE:
            item->num.df(*(item->num.data));
            break;
        case OPT_AVCONFIG_NUMVAL_U16:
            item->num_u16.df(item->num_u16.data);
            break;
        case OPT_SUBMENU:
        case OPT_CUSTOMMENU:
        case OPT_FUNC_CALL:
            if (func_called) {
                if (retval == 0)
                    strncpy(menu_row2, "Done", LCD_ROW_LEN+1);
                else if (retval < 0)
                    sniprintf(menu_row2, LCD_ROW_LEN+1, "Failed (%d)", retval);
                else
                    strlcpy(menu_row2, func_ret_status, LCD_ROW_LEN+1);
            } else if (item->fun.arg_info) {
                item->fun.arg_info->df(*item->fun.arg_info->data);
            } else {
                menu_row2[0] = 0;
            }
            break;
        default:
            break;
    }
}

// Use the existing navigation stack so BACK and MENU work exactly as usual.
static void open_quick(int resolution)
{
    if (menu_active || diag_menu_active()) return;
    unsigned tune=0;
    while (tune<menu_main.num_items && (menu_main.items[tune].type!=OPT_FUNC_CALL ||
           menu_main.items[tune].fun.f!=(resolution?start_resolution:start_tune))) ++tune;
    if (tune==menu_main.num_items) return;
    if (!resolution) tune_target=RATE_OFF;
    navi[0]=(menunavi){&menu_main,tune};
    navlvl=0;
    cstm_f=NULL;
    menu_active=1;
    osd->osd_config.menu_active=1;
    render_osd_page();
}

void open_auto_tune(void) { open_quick(0); }
void open_resolution(void) { open_quick(1); }

static bool quick_page(void)
{
    return navi[navlvl].m==&menu_main || navi[navlvl].m==&menu_n3_sync ||
           navi[navlvl].m==&menu_diagnostics;
}

void refresh_rgb_menu(void)
{
    if (menu_active && !diag_menu_active() && quick_page()) refresh_osd();
}

// No profile reads or hardware actions while browsing the summary.
static const char *quick_hint(const menuitem_t *item)
{
    // A no-argument action otherwise has no visible value until OK is pressed.
    if (item->type==OPT_FUNC_CALL && item->fun.f==boot_last_toggle)
        return ts.boot_last ? "On  OK to change" : "Off OK to change";
    if (item->type==OPT_FUNC_CALL && item->fun.f==frame_grid_toggle)
        return neogeo_frame_grid_enabled() ? "On  OK to change" : "Off OK to change";
    if (navi[navlvl].m==&menu_diagnostics) {
        if (item->fun.f==start_info_pages) return "5 info pages < >";
        duration_disp(duration_index);
        return menu_row2;
    }
    if (navi[navlvl].m==&menu_main) {
        if (item->type==OPT_FUNC_CALL) {
            if (item->fun.f==start_resolution) resolution_disp(resolution_index);
            else tune_target_disp(tune_target);
            return menu_row2;
        }
        const menu_t *page=item->sub.menu;
        if (page==&menu_n3_source) return cm.avinput==AV1_RGBs ? "AV1 SCART" :
            cm.avinput==AV3_RGBs ? "AV3 RGBS" : input_supported(cm.avinput) ? avinput_str[cm.avinput] : "No input";
        if (page==&menu_n3_presets) {
            sniprintf(menu_row2,LCD_ROW_LEN+1,active_sd_slot ? "SD profile %u" : "Profile %u",(unsigned)(active_sd_slot ? active_sd_slot-1 : profile_sel));
            return menu_row2;
        }
        if (page==&menu_n3_look) return tc.pm_240p<=5 ? pm_240p_desc[tc.pm_240p] : "Check mode";
        if (page==&menu_n3_expert) return "Video / system";
        if (page==&menu_diagnostics) return "Signal / Infos";
        if (page==&menu_n3_sync) {
            if (input_supported(cm.avinput) && cm.avinput!=AV1_RGBs && cm.avinput!=AV3_RGBs) return "Off (RGBS only)";
            static const char *const modes[]={"AES default","AES wide 264p","AES wide 312p","Arcade RGBS"};
            return tc.ng_wide_sync<=NG_ARCADE ? modes[tc.ng_wide_sync] : "Check sync";
        }
    } else if (navi[navlvl].m==&menu_n3_sync && item->type==OPT_FUNC_CALL) {
        if (item->fun.f==n3_sync_aes) return tc.ng_wide_sync==NG_WIDE_OFF ? "Selected" : "Standard AES";
        if (item->fun.f==n3_sync_wide) return tc.ng_wide_sync==NG_WIDE_264 ? "Selected" : "264p Neo Geo";
        if (item->fun.f==n3_sync_pal) return tc.ng_wide_sync==NG_WIDE_312 ? "Selected" : "312p Neo Geo";
        if (item->fun.f==n3_sync_arcade) return tc.ng_wide_sync==NG_ARCADE ? "Selected" : "CPS2 / arcade";
    }
    return NULL;
}

static const menuitem_t *pending_profile;
static uint32_t help_mask;
static void tune_help(void)
{
    if (!ts.osd_enable) return;
    // Leave room for overscan and cap the block at the 30-row OSD RAM.
    unsigned rows=vmode_out.timings.v_active>>(3+osd->osd_config.y_size);
    unsigned margin=osd->osd_config.y_offset+2;
    if (rows<margin+menu_main.num_items+5) return;
    rows-=margin;
    if (rows>OSD_CHAR_ROWS) rows=OSD_CHAR_ROWS;
    const unsigned y=rows-4;
    const char *reason=tune_check(NULL);
    const char *const lines[4][2]={
        {"NEO AUTO TUNE","< > Change mode"},
        {tune_target==RATE_AES ? "Neo Geo 264p" : tune_target==RATE_CPS2 ? "CPS2 262p" : "Recommended",
         tune_target==RATE_AES ? "384 clocks/line" : tune_target==RATE_CPS2 ? "512 clocks/line" : "Keep sample rate"},
        {tune_target ? "Set sample rate" : "Find best phase",
         tune_target ? "Then tune phase" : "On paused detail"},
        {reason ? "Unavailable" : "Pause the game", reason ? reason : "OK: pause guide"}
    };
    for (unsigned i=0;i<4;i++)
        for (unsigned j=0;j<2;j++)
            strncpy((char*)osd->osd_array.data[y+i][j],lines[i][j],OSD_CHAR_COLS);
    help_mask=15u<<y;
    osd->osd_sec_enable[0].mask|=help_mask;
    osd->osd_sec_enable[1].mask|=help_mask;
    osd->osd_row_color.mask|=(1u<<y) | (reason ? 8u<<y : 0);
}

void render_osd_page() {
    int i;
    const menuitem_t *item;
    uint32_t row_mask[2] = {0, 0};

    pending_profile=NULL;
    help_mask=0;
    osd->osd_config.delta_badge=0;
    if (menu_active) {
        osd->osd_config.y_offset=3;
        update_osd_size(&vmode_out);
    }
    if (!menu_active || (ts.osd_enable != 1))
        return;

    for (i=0; i < navi[navlvl].m->num_items; i++) {
        item = &navi[navlvl].m->items[i];
        strncpy((char*)osd->osd_array.data[i][0], item->name, OSD_CHAR_COLS);
        row_mask[0] |= (1<<i);

        const char *hint=quick_hint(item);
        if (hint || item->type<OPT_SUBMENU) {
            if (!hint) write_option_value(item, 0, 0);
            else if (hint!=menu_row2) strlcpy(menu_row2,hint,LCD_ROW_LEN+1);
            strncpy((char*)osd->osd_array.data[i][1], menu_row2, OSD_CHAR_COLS);
            row_mask[1] |= (1<<i);
        }
    }

    // Leave room between the badge and the four help rows, even in 240p.
    if (navi[navlvl].m==&menu_main && menu_main.num_items<=9 &&
        osd->osd_config.x_offset==3 && osd->osd_config.y_offset==3 &&
        (vmode_out.timings.v_active >> osd->osd_config.y_size)>=176) {
        memcpy((char*)&osd->osd_array.data[10][0][2],"DELTA ISLAND",12);
        osd->osd_config.delta_badge=1;
    }
    osd->osd_sec_enable[0].mask = row_mask[0];
    osd->osd_sec_enable[1].mask = row_mask[1];
}

static void close_menu(void)
{
    menu_active=0;
    osd->osd_config.menu_active=0;
    cstm_f=NULL;
    ui_disp_status(0);
}

void display_menu(alt_u8 forcedisp)
{
    menucode_id code = NO_ACTION;
    const menuitem_t *item;
    alt_u8 *val, val_wrap, val_min, val_max;
    alt_u16 *val_u16, val_u16_min, val_u16_max;
    int i, func_called = 0, retval = 0;
    bool frame_error=false;

    for (i=RC_OK; i < RC_INFO; i++) {
        if (remote_code == rc_keymap[i]) {
            code = i;
            break;
        }
    }

    if (diag_menu_active()) {
        int back=code==PREV_MENU || remote_code==rc_keymap[RC_MENU];
        const bool start = diag_view==TUNE_PROMPT && !back;
        bool close=false;
        if (diag_view==INFO_PAGES && !back) {
            if (remote_rpt==1 && code==VAL_MINUS) {
                info_page=(info_page+4)%5;
                info_capture=(sync_diag_capture_t){0};
                info_ticks=0;
                show_info_page();
            } else if (remote_rpt==1 && code==VAL_PLUS) {
                info_page=(info_page+1)%5;
                info_capture=(sync_diag_capture_t){0};
                info_ticks=0;
                show_info_page();
            } else if (remote_rpt==1 && code==OPT_SELECT) {
                info_capture=(sync_diag_capture_t){0};
                info_ticks=0;
                show_info_page();
            } else if (info_page<2 && info_ticks%50==0) show_info_page();
            return;
        }
        if (diag_view==DIAG_STATUS && !back) {
            if (code==OPT_SELECT && diag_capture.have_sample) show_diag_result();
            else if (code==VAL_PLUS && remote_rpt==1) start_diag_capture();
            return;
        }
        if (diag_view==DIAG_RESULT && !back) {
            if (remote_rpt==1 && code==VAL_PLUS && diag_qr_page+1<DIAG_LCD_PAGES) {
                ++diag_qr_page;
                show_diag_qr_lcd();
            } else if (remote_rpt==1 && code==VAL_MINUS && diag_qr_page) {
                --diag_qr_page;
                show_diag_qr_lcd();
            }
            return;
        }
        if (diag_view==OUTPUT_WAIT || diag_view==OUTPUT_CONFIRM) {
            if (poll_output(back,code==OPT_SELECT && remote_rpt==1)) return;
            close=output_trial_kind==TRIAL_FRAMING_CLOSE;
        } else if (diag_view==TUNE_PROMPT) {
            // Held OK generates repeats. Only a fresh press may start sampling.
            if (!back && (code!=OPT_SELECT || remote_rpt!=1)) return;
        } else if (diag_view==TUNE_CONFIRM) {
            unsigned seconds=countdown_seconds();
            int valid=seconds && rate_live() && neo_tune_locked();
            if (valid && !back && code!=OPT_SELECT) {
                if (seconds!=diag_countdown) confirm_rate(seconds);
                return;
            }
            rate_finish(valid && code==OPT_SELECT && !back);
        } else {
            if (diag_view==TUNE_RUNNING || diag_view==TUNE_SETTLE) poll_tune(back);
            else if (!back && diag_view==DIAG_CAPTURING) update_diag_countdown();
            if (!back) return;
        }
        diag_view = DIAG_IDLE;
        osd->osd_config.data = diag_saved_osd_config;
        if (close) {
            close_menu();
            return;
        }
        update_osd_size(&vmode_out);
        if (start) {
            retval=begin_tune();
            if (diag_menu_active()) return;
            func_called=1;
        }
        render_osd_page();
        code = NO_ACTION;
    } else {
        if (frame_preview && !output_source_unchanged()) {
            cancel_frame_preview();
            if (remote_code==rc_keymap[RC_MENU]) {
                close_menu();
                return;
            }
            render_osd_page();
            forcedisp=1;
        }
        if (remote_code==rc_keymap[RC_MENU] && frame_preview) {
            if (!confirm_frame_preview(true)) close_menu();
            return;
        }
        if (!forcedisp && !remote_code) return;
    }

    if (pending_profile && code==PREV_MENU) code=NO_ACTION;
    if (code!=OPT_SELECT) pending_profile=NULL;

    // Custom menu function
    if ((cstm_f != NULL) && (code != PREV_MENU)) {
        cstm_f(code, 0);

        return;
    }

    item = &navi[navlvl].m->items[navi[navlvl].mp];

    // Parse menu control
    switch (code) {
    case PREV_PAGE:
    case NEXT_PAGE:
        if (item->type>=OPT_SUBMENU) {
            const char *hint=quick_hint(item);
            if (hint && ts.osd_enable==1)
                strncpy((char*)osd->osd_array.data[navi[navlvl].mp][1],hint,OSD_CHAR_COLS);
            else osd->osd_sec_enable[1].mask &= ~(1u<<navi[navlvl].mp);
        }

        if (code == PREV_PAGE)
            navi[navlvl].mp = (navi[navlvl].mp == 0) ? navi[navlvl].m->num_items-1 : (navi[navlvl].mp-1);
        else
            navi[navlvl].mp = (navi[navlvl].mp+1) % navi[navlvl].m->num_items;
        break;
    case PREV_MENU:
        if (navlvl > 0) {
            if (cstm_f != NULL)
                cstm_f = NULL;
            else
                navlvl--;
            if (confirm_frame_preview(false)) return;
            render_osd_page();
        } else {
            if (!confirm_frame_preview(true)) close_menu();
            return;
        }
        break;
    case OPT_SELECT:
        switch (item->type) {
            case OPT_SUBMENU:
                if (navlvl+1 >= sizeof(navi)/sizeof(navi[0]))
                    break;
                if (item->sub.menu!=&menu_n3_frame && confirm_frame_preview(false)) return;
                if (item->sub.arg_f)
                    item->sub.arg_f();

                if (navi[navlvl+1].m != item->sub.menu)
                    navi[navlvl+1].mp = 0;
                navi[navlvl+1].m = item->sub.menu;
                navlvl++;
                render_osd_page();

                break;
            case OPT_CUSTOMMENU:
                enter_cstm(item, 0);
                return;
                break;
            case OPT_FUNC_CALL:
                if (pending_profile!=item && (item->fun.f==save_profile ||
                    item->fun.f==save_profile_sd || item->fun.f==reset_profile)) {
                    pending_profile=item;
                    if (item->fun.f==reset_profile)
                        set_func_ret_msg("OK to reset");
                    else
                        sniprintf(func_ret_status,LCD_ROW_LEN+1,"OK to save %u",
                                  (unsigned)*item->fun.arg_info->data);
                    retval=1;
                    func_called=1;
                    break;
                }
                pending_profile=NULL;
                if (item->fun.f==boot_last_toggle && remote_rpt!=1) return;
                retval = item->fun.f();
                if (diag_menu_active())
                    return;
                func_called = 1;
                break;
            default:
                break;
        }
        break;
    case VAL_MINUS:
    case VAL_PLUS:
        switch (item->type) {
            case OPT_AVCONFIG_SELECTION:
            case OPT_AVCONFIG_NUMVALUE:
                val = item->sel.data;
                bool frame_adjust=val==&tc.ng_480_fit ||
                    val==&tc.ng_frame_x || val==&tc.ng_frame_y ||
                    val==&tc.ng_crop_left || val==&tc.ng_crop_right ||
                    val==&tc.ng_crop_top || val==&tc.ng_crop_bottom;
                bool change_output=val==&tc.pm_240p ||
                    (val==&tc.ng_l3_generic && tc.pm_240p==2) ||
                    (val==&tc.l5_fmt && tc.pm_240p==4);
                if (change_output && remote_rpt!=1) break;
                val_wrap = item->sel.wrap_cfg;
                val_min = item->sel.min;
                val_max = item->sel.max;
                alt_u8 new_value;
                if (code == VAL_MINUS)
                    new_value = (*val > val_min) ? (*val-1) : (val_wrap ? val_max : val_min);
                else
                    new_value = (*val < val_max) ? (*val+1) : (val_wrap ? val_min : val_max);
                if (*val==new_value) break;
                if (frame_adjust) begin_frame_preview();
                else if (change_output) remember_output();
                *val=new_value;
                if (change_output) {
                    requested_height=0;
                    if (!output_trial(0)) return;
                } else if (frame_adjust) {
                    frame_error=apply_frame_preview()!=0;
                }
                break;
            case OPT_AVCONFIG_NUMVAL_U16:
                val_u16 = item->num_u16.data;
                val_u16_min = item->num_u16.min;
                val_u16_max = item->num_u16.max;
                val_wrap = (val_u16_min == 0);
                if (code == VAL_MINUS)
                    *val_u16 = (*val_u16 > val_u16_min) ? (*val_u16-1) : (val_wrap ? val_u16_max : val_u16_min);
                else
                    *val_u16 = (*val_u16 < val_u16_max) ? (*val_u16+1) : (val_wrap ? val_u16_min : val_u16_max);
                break;
            case OPT_SUBMENU:
            case OPT_CUSTOMMENU:
            case OPT_FUNC_CALL:
                if (item->sub.arg_info) {
                    val = item->sub.arg_info->data;
                    val_max = item->sub.arg_info->max;

                    if (code == VAL_MINUS)
                        *val = (*val > 0) ? (*val-1) : 0;
                    else
                        *val = (*val < val_max) ? (*val+1) : val_max;
                }
                break;
            default:
                break;
        }
        break;
    default:
        break;
    }

    // Generate menu text
    item = &navi[navlvl].m->items[navi[navlvl].mp];
    if (func_called && quick_page()) render_osd_page();
    const char *hint=func_called ? NULL : quick_hint(item);
    strncpy(menu_row1,item->name,LCD_ROW_LEN+1);
    if (frame_error) strlcpy(menu_row2,func_ret_status,LCD_ROW_LEN+1);
    else if (!hint) write_option_value(item,func_called,retval);
    else if (hint!=menu_row2) strlcpy(menu_row2,hint,LCD_ROW_LEN+1);
    if (help_mask) {
        osd->osd_sec_enable[0].mask&=~help_mask;
        osd->osd_sec_enable[1].mask&=~help_mask;
        help_mask=0;
    }
    strncpy((char*)osd->osd_array.data[navi[navlvl].mp][1], menu_row2, OSD_CHAR_COLS);
    osd->osd_row_color.mask = (1<<navi[navlvl].mp);
    if (func_called || hint || ((item->type >= OPT_SUBMENU) && (item->type <= OPT_FUNC_CALL) && item->fun.arg_info != NULL))
        osd->osd_sec_enable[1].mask |= (1<<navi[navlvl].mp);

    ui_disp_menu(0);
    if (item->type==OPT_FUNC_CALL && item->fun.f==start_tune) tune_help();
}

void set_func_ret_msg(char *msg) {
    strlcpy(func_ret_status, msg, LCD_ROW_LEN+1);
}

void update_osd_size(mode_data_t *vm_out) {
    if (diag_view == DIAG_RESULT) {
        osd->osd_config.data = diag_layout(osd->osd_config, vm_out->timings.h_active,
                                           vm_out->timings.v_active).data;
        return;
    }
    if (diag_view==TUNE_PROMPT || diag_view==OUTPUT_CONFIRM) {
        // Fit the 8x8 glyphs with a one-cell margin, even in passthrough.
        unsigned size=0;
        while (size<3 && ((OSD_CHAR_COLS+2)*8u<<(size+1))<=vm_out->timings.h_active &&
               ((TUNE_PROMPT_ROWS+2)*8u<<(size+1))<=vm_out->timings.v_active)
            ++size;
        unsigned cols=vm_out->timings.h_active>>(size+3);
        unsigned rows=vm_out->timings.v_active>>(size+3);
        unsigned left=cols>OSD_CHAR_COLS ? (cols-OSD_CHAR_COLS)/2 : 0;
        unsigned top=rows>TUNE_PROMPT_ROWS ? (rows-TUNE_PROMPT_ROWS)/2 : 0;
        osd->osd_config.x_offset=left>7 ? 7 : left;
        osd->osd_config.y_offset=top>7 ? 7 : top;
        osd->osd_config.x_size=size;
        osd->osd_config.y_size=size;
        return;
    }
    if (!vm_out->timings.v_active || !vm_out->ar.h) return;
    if (diag_view==DIAG_STATUS || diag_view==INFO_PAGES ||
        (menu_active && !diag_menu_active() && quick_page())) {
        // Fit both 16-character sections and the help panel at the largest scale.
        unsigned scale=0;
        while (scale<3 && (38u*8u<<(scale+1))<=vm_out->timings.h_active &&
               ((diag_view==DIAG_STATUS?25u:diag_view==INFO_PAGES?21u:18u)*8u<<(scale+1))<=vm_out->timings.v_active) ++scale;
        osd->osd_config.x_size=scale;
        osd->osd_config.y_size=scale;
        return;
    }
    uint8_t osd_size = vm_out->timings.v_active / 700;
    uint8_t par_x4 = (((400*vm_out->timings.h_active*vm_out->ar.v)/((vm_out->timings.v_active<<vm_out->timings.interlaced)*vm_out->ar.h))+50)/100;
    int8_t xadj_log2 = -2;

    while (par_x4 > 1) {
        par_x4 >>= 1;
        xadj_log2++;
    }

    int x_size = osd_size + vm_out->timings.interlaced + xadj_log2;
    osd->osd_config.x_size = x_size > 0 ? x_size : 0;
    osd->osd_config.y_size = osd_size;
}

void refresh_osd() {
    if (menu_active && (cstm_f == NULL) && !diag_menu_active()) {
        remote_code = 0;
        render_osd_page();
        display_menu(1);
    }
}

void osd_array_fname_fill(FILINFO *fno) {
    // Buffer has space for up to 21 strings
    if (osd_list_iter < (sizeof(tmpbuf)/24) ) {
        sniprintf(&tmpbuf[osd_list_iter*24], 24, "%s", fno->fname);
        strncpy((char*)osd->osd_array.data[osd_list_iter+2][0], &tmpbuf[osd_list_iter*24], OSD_CHAR_COLS);
    }

    osd_list_iter++;
}

int load_shmask(char *dirname, char *filename) {
    FIL f_shmask;
    char dirname_root[10];
    shmask_data_arr staged = {0};
    uint16_t dims[2] = {0};
    unsigned rows = 0;

    if (!sdcard_dev.mount && file_mount() != FR_OK) return -1;
    sniprintf(dirname_root, sizeof(dirname_root), "/%s", dirname);
    if (f_chdir(dirname_root) != FR_OK) return -1;
    if (file_open(&f_shmask, filename) != FR_OK) {
        f_chdir("/");
        return -1;
    }
    bool ok = true;
    while (file_get_string(&f_shmask, tmpbuf, sizeof(tmpbuf))) {
        tmpbuf[strcspn(tmpbuf, "\r\n")] = 0;
        if (!tmpbuf[0] || tmpbuf[0] == '#') continue;
        if (!dims[0])
            ok = mask_record(tmpbuf, dims, 2, 10);
        else if (rows < dims[1])
            ok = mask_record(tmpbuf, staged.v[rows++], dims[0], 16);
        else
            ok = false;
        if (!ok) break;
    }
    ok = ok && dims[0] && rows == dims[1] && !f_error(&f_shmask);
    if (file_close(&f_shmask) != FR_OK) ok = false;
    f_chdir("/");
    if (!ok) return -1;
    staged.iv_x = dims[0] - 1;
    staged.iv_y = dims[1] - 1;
    c_shmask.arr = staged;
    sniprintf(c_shmask.name, sizeof(c_shmask.name), "C: %s", filename);
    shmask_loaded_array = -1;
    update_sc_config();
    return 0;
}

void cstm_file_load(menucode_id code, int setup_disp, char *dir, char *pattern, load_func load_f) {
    uint32_t row_mask[2] = {0x03, 0x00};
    int i, retval, items_curpage;
    static int file_load_nav = 0;
    static int file_load_page = 0;
    static int files_found;

    FILINFO fno;

    if (!sdcard_dev.mount) {
        if (file_mount() != 0) {
            sniprintf(menu_row1, LCD_ROW_LEN+1, "No SD card");
            sniprintf(menu_row2, LCD_ROW_LEN+1, "detected");
            ui_disp_menu(1);

            return;
        }
    }

    if (setup_disp) {
        files_found = find_files_exec(dir, pattern, &fno, 0, 99, NULL);
        printf("%d %s files found\n", files_found, dir);

        if (file_load_page*20+file_load_nav > files_found) {
            file_load_page = 0;
            file_load_nav = 0;
        }
    }

    if (files_found == 0) {
        sniprintf(menu_row1, LCD_ROW_LEN+1, "No %s/%s", dir, pattern);
        sniprintf(menu_row2, LCD_ROW_LEN+1, "files found");
        ui_disp_menu(1);

        return;
    }

    // Parse menu control
    switch (code) {
    case PREV_PAGE:
        file_load_nav--;
        break;
    case NEXT_PAGE:
        file_load_nav++;
        break;
    case VAL_MINUS:
        file_load_page = (file_load_page == 0) ? ((files_found-1)/20) : (file_load_page - 1);
        setup_disp = 1;
        break;
    case VAL_PLUS:
        file_load_page = (file_load_page + 1) % (((files_found-1)/20)+1);
        setup_disp = 1;
        break;
    case OPT_SELECT:
        find_files_exec(dir, pattern, &fno, 0, file_load_page*20+file_load_nav, NULL);
        retval = load_f(dir, fno.fname);
        setup_disp = 1;
        break;
    default:
        break;
    }

    if (file_load_page > (files_found/20))
        file_load_page = 0;
    items_curpage = files_found-file_load_page*20;
    if (items_curpage > 20)
        items_curpage = 20;

    if (file_load_nav < 0)
        file_load_nav = items_curpage-1;
    else if (file_load_nav >= items_curpage)
        file_load_nav = 0;

    if (setup_disp) {
        memset((void*)osd->osd_array.data, 0, sizeof(osd_char_array));

        sniprintf(menu_row1, LCD_ROW_LEN+1, "%s p. %d/%d", dir, file_load_page+1, ((files_found-1)/20)+1);
        strncpy((char*)osd->osd_array.data[0][0], menu_row1, OSD_CHAR_COLS);
        for (i=0; i<OSD_CHAR_COLS; i++)
            osd->osd_array.data[1][0][i] = '-';

        osd_list_iter = 0;
        find_files_exec(dir, pattern, &fno, file_load_page*20, file_load_page*20+items_curpage-1, osd_array_fname_fill);

        for (i=0; i<items_curpage; i++)
            row_mask[0] |= (1<<(i+2));

        sniprintf((char*)osd->osd_array.data[items_curpage+3][0], OSD_CHAR_COLS, "< Prev   Next >");
        row_mask[0] |= (3<<(items_curpage+2));

        if (code == OPT_SELECT) {
            if (retval == 0)
                strlcpy(menu_row2, "Done", LCD_ROW_LEN+1);
            else if (retval < 0)
                sniprintf(menu_row2, LCD_ROW_LEN+1, "Failed (%d)", retval);
            else
                strlcpy(menu_row2, func_ret_status, LCD_ROW_LEN+1);

            strncpy((char*)osd->osd_array.data[file_load_nav+2][1], menu_row2, OSD_CHAR_COLS);

            row_mask[1] = (1<<(file_load_nav+2));
        }

        osd->osd_sec_enable[0].mask = row_mask[0];
        osd->osd_sec_enable[1].mask = row_mask[1];
    }

    osd->osd_row_color.mask = (1<<(file_load_nav+2));

    if (code != OPT_SELECT)
        sniprintf(menu_row2, LCD_ROW_LEN+1, "%s", &tmpbuf[file_load_nav*24]);

    ui_disp_menu(0);
}

void cstm_shmask_load(menucode_id code, int setup_disp) {
    cstm_file_load(code, setup_disp, "shmask", "*.txt", load_shmask);
}

void cstm_fw_update(menucode_id code, int setup_disp) {
    cstm_file_load(code, setup_disp, "fw", "*.bin", fw_update);
}

void enter_cstm(const menuitem_t *item, int detached_mode) {
    if (detached_mode) {
        navlvl = 0;
        menu_active = 1;
        osd->osd_config.menu_active = menu_active;
    }
    /*if (item->type == OPT_AVCONFIG_SELECTION) {
        lw_item = item;
        cstm_f = cstm_listview;
    } else {*/
        cstm_f = item->cstm.cstm_f;
    //}
    cstm_f(NO_ACTION, 1);
}

static void vm_select() {
    vm_edit = vm_sel;
    tc_h_samplerate = video_modes_plm[vm_edit].timings.h_total;
    tc_h_samplerate_adj = (uint16_t)video_modes_plm[vm_edit].timings.h_total_adj;
    tc_h_synclen = (uint16_t)video_modes_plm[vm_edit].timings.h_synclen;
    tc_h_bporch = video_modes_plm[vm_edit].timings.h_backporch;
    tc_h_active = video_modes_plm[vm_edit].timings.h_active;
    tc_v_synclen = (uint16_t)video_modes_plm[vm_edit].timings.v_synclen;
    tc_v_bporch = video_modes_plm[vm_edit].timings.v_backporch;
    tc_v_active = video_modes_plm[vm_edit].timings.v_active;
    tc_h_mask = (uint16_t)video_modes_plm[vm_edit].mask.h;
    tc_v_mask = (uint16_t)video_modes_plm[vm_edit].mask.v;
    tc_sampler_phase = video_modes_plm[vm_edit].sampler_phase;
}

static void vm_tweak(uint16_t *v) {
    int active_mode = (cm.sync_active && (cm.id == vm_edit));

    if (active_mode) {
        if ((video_modes_plm[cm.id].timings.h_total != tc_h_samplerate) ||
            (video_modes_plm[cm.id].timings.h_total_adj != (uint8_t)tc_h_samplerate_adj) ||
            (video_modes_plm[cm.id].timings.h_synclen != (uint8_t)tc_h_synclen) ||
            (video_modes_plm[cm.id].timings.h_backporch != tc_h_bporch) ||
            (video_modes_plm[cm.id].timings.h_active != tc_h_active) ||
            (video_modes_plm[cm.id].timings.v_synclen != (uint8_t)tc_v_synclen) ||
            (video_modes_plm[cm.id].timings.v_backporch != tc_v_bporch) ||
            (video_modes_plm[cm.id].timings.v_active != tc_v_active) ||
            (video_modes_plm[cm.id].mask.h != tc_h_mask) ||
            (video_modes_plm[cm.id].mask.v != tc_v_mask))
            update_cur_vm = 1;
        if (video_modes_plm[cm.id].sampler_phase != tc_sampler_phase)
            set_sampler_phase(tc_sampler_phase, 1);
    }
    video_modes_plm[vm_edit].timings.h_total = tc_h_samplerate;
    video_modes_plm[vm_edit].timings.h_total_adj = (uint8_t)tc_h_samplerate_adj;
    video_modes_plm[vm_edit].timings.h_synclen = (uint8_t)tc_h_synclen;
    video_modes_plm[vm_edit].timings.h_backporch = tc_h_bporch;
    video_modes_plm[vm_edit].timings.h_active = tc_h_active;
    video_modes_plm[vm_edit].timings.v_synclen = (uint8_t)tc_v_synclen;
    video_modes_plm[vm_edit].timings.v_backporch = tc_v_bporch;
    video_modes_plm[vm_edit].timings.v_active = tc_v_active;
    video_modes_plm[vm_edit].mask.h = tc_h_mask;
    video_modes_plm[vm_edit].mask.v = tc_v_mask;
    video_modes_plm[vm_edit].sampler_phase = tc_sampler_phase;
    if (active_mode && v==&tc_sampler_phase) phase_confirmed();

    if (v == &tc_sampler_phase)
        sampler_phase_disp(*v);
    else if ((v == &tc_h_samplerate) || (v == &tc_h_samplerate_adj))
        sniprintf(menu_row2, LCD_ROW_LEN+1, "%u.%.2u", video_modes_plm[vm_edit].timings.h_total, video_modes_plm[vm_edit].timings.h_total_adj*5);
    else
        sniprintf(menu_row2, LCD_ROW_LEN+1, "%u", *v);
}
