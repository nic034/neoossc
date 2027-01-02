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

#include <stdio.h>
#include <unistd.h>
#include "system.h"
#include "string.h"
#include "altera_avalon_pio_regs.h"
#include "i2c_opencores.h"
#include "av_controller.h"
#include "tvp7002.h"
#include "ths7353.h"
#include "pcm1862.h"
#include "video_modes.h"
#include "lcd.h"
#include "flash.h"
#include "sdcard.h"
#include "menu.h"
#include "avconfig.h"
#include "neogeo_video.h"
#include "neogeo_menu.h"
#include "neogeo_meter.h"
#include "sync_diagnostic.h"
#include "sync_transition.h"
#include "sync_acquisition.h"
#include "neo_screensaver.h"
#include "firmware.h"
#include "userdata.h"
#include "neogeo_userdata.h"
#include "hdmi_colorimetry.h"
#include "it6613.h"
#include "it6613_sys.h"
#include "HDMI_TX.h"
#include "hdmitx.h"
#include "sd_io.h"
#include "sys/alt_timestamp.h"

#include "src/shmask_arrays.c"

#define MIN_LINES_PROGRESSIVE   200
#define MIN_LINES_INTERLACED    400
#define STATUS_TIMEOUT_US       25000
#define MAINLOOP_INTERVAL_US    10000

#define PCNT_TOLERANCE 50
#define HSYNC_WIDTH_TOLERANCE 8

alt_u32 sys_ctrl;

// Current mode
avmode_t cm;
static sync_ip_guard_t sync_ip_guard;
static bool input_interlaced;
static ng_acquisition_t acquisition;
static uint8_t applied_tolerance;

extern mode_data_t video_modes_plm[];
extern alt_u16 rc_keymap[REMOTE_MAX_KEYS];
extern alt_u16 rc_keymap_default[REMOTE_MAX_KEYS];
extern alt_u32 remote_code, btn_code;
extern avconfig_t tc;
extern alt_u8 vm_sel;
extern char target_profile_name[USERDATA_NAME_LEN+1];
extern char cur_profile_name[];

tvp_input_t target_tvp;
tvp_sync_input_t target_tvp_sync;
alt_u8 target_type;
extern const ypbpr_to_rgb_csc_t csc_coeffs[];

// TVP7002 converts component inputs to RGB before the FPGA samples them.
static void component_matrix(unsigned setting)
{
    unsigned matrix = setting < 2 ? setting : (target_type == VIDEO_HDTV);
    tvp_sel_csc(&csc_coeffs[matrix]);
}


alt_u8 update_cur_vm;

// Default settings
const settings_t ts_default = {
    .def_input = AV1_RGBs,
    .boot_last = 1,
    .delta_saver = 1,
    .osd_enable = 1,
    .osd_status_timeout = 1,
    .osd_highlight_color = 0,
    .auto_av2_ypbpr = 1,
};

alt_u8 profile_sel, profile_sel_menu, sd_profile_sel_menu, input_profiles[AV_LAST];

char row1[LCD_ROW_LEN+1], row2[LCD_ROW_LEN+1], menu_row1[LCD_ROW_LEN+1], menu_row2[LCD_ROW_LEN+1];

extern alt_u8 menu_active;
avinput_t target_input, last_input;

alt_u8 pcm1862_active;

flash_ctrl_dev flashctrl_dev = {.regs = (volatile gen_flash_if_regs*)INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_CSR_BASE,
                                .flash_size = 0x0200000};

rem_update_dev rem_reconfig_dev = {.regs = (volatile rem_update_regs*)0x0002a000};

uint8_t sl_def_iv_x, sl_def_iv_y;

alt_u32 read_it2(alt_u32 regaddr);

mode_data_t vmode_in, vmode_out;
vm_proc_config_t vm_conf;

settings_t cs, ts;

// Manually (see cyiv-51005.pdf) or automatically (MIF/HEX from PLL megafunction) generated config may not
// provide fully correct scan chain data (e.g. mismatches in C3) and lead to incorrect PLL configuration.
// To get correct scan chain data, do the following:
//   1. Create a ALTPLL_RECONFIG instance with initial value read from your MIF/HEX file
//   2. Connect ALTPLL_RECONFIG to your PLL and set its reconfig input to something you can control easily (e.g. button)
//   3. Create a signaltap file and add all PLL signals to capture. Set sample depth to 256 and clock to scanclk
//   4. Compile the design and program the FPGA
//   5. Open signaltap and set trigger to scanclkena rising edge
//   6. Run signaltap and trigger PLL reconfiguration
//   7. Export VCD file for analysis
//   8. Compare your MIF/HEX to the captured scan chain and update it accordingly
//   9. Dump the updated scan chain data to an array like below (last 16 bits are 0)
//  10. PLL can be then reconfigured with custom pll_reconfig as shown in program_mode()
const pll_config_t pll_configs[] = { {{0x0d806000, 0x00402010, 0x08800020, 0x00080002, 0x00000000}},    // 1x (default)
                                     {{0x0d806000, 0x00402008, 0x04800020, 0x00080002, 0x00000000}},    // 2x (~20-40MHz)
                                     {{0x0d806000, 0x00441c07, 0x02800020, 0x00080002, 0x00000000}},    // 3x (~20-40MHz)
                                     {{0x0d806000, 0x00402004, 0x02800020, 0x00080002, 0x00000000}},    // 4x (~20-40MHz)
                                     {{0x0d806000, 0x00441c05, 0x01800020, 0x00080002, 0x00000000}},    // 5x (~20-40MHz)
                                     {{0x0d806000, 0x00301802, 0x01800020, 0x00080002, 0x00000000}},    // 6x (~20-40MHz)
                                     {{0x0e406000, 0x00281407, 0x02800020, 0x00080002, 0x00000000}},    // 2x (~75MHz)
                                     {{0x04004070, 0x21E0F018, 0x0C800020, 0x00080002, 0x00000000}},    // 1x lo-bw (default)
                                     {{0x04004070, 0x21E0F00C, 0x06800020, 0x00080002, 0x00000000}},    // 2x lo-bw (~20-40MHz)
                                     {{0x04004070, 0x21E0F008, 0x04800020, 0x00080002, 0x00000000}},    // 3x lo-bw (~20-40MHz)
                                     {{0x04004070, 0x21E0F006, 0x03800020, 0x00080002, 0x00000000}},    // 4x lo-bw (~20-40MHz)
                                     {{0x04004070, 0x2190C804, 0x02800020, 0x00080002, 0x00000000}},    // 5x lo-bw (~20-40MHz)
                                     {{0x04004070, 0x21E0F004, 0x02800020, 0x00080002, 0x00000000}},    // 6x lo-bw (~20-40MHz)
                                     {{0x040040F0, 0x61A0D004, 0x02800020, 0x00080002, 0x00000000}} };  // 2x lo-bw (~75MHz)

volatile sc_regs *sc = (volatile sc_regs*)SC_CONFIG_0_BASE;
volatile osd_regs *osd = (volatile osd_regs*)OSD_GENERATOR_0_BASE;
volatile pll_reconfig_regs *pll_reconfig = (volatile pll_reconfig_regs*)PLL_RECONFIG_0_BASE;

c_shmask_t c_shmask;
int shmask_loaded_array = 0;
int shmask_loaded_str = -1;
static uint8_t neogeo_mask_bypass;
/* SC config is write-only in RTL; never read misc_config back from MMIO. */
static misc_config_reg neogeo_misc_shadow;
static uint8_t neogeo_meter_visible;
static uint32_t neogeo_meter_last;
static uint32_t neogeo_meter_last_gain;
static uint8_t neogeo_sync_last;
static uint8_t frame_grid_active;
static neo_screensaver_t delta_saver_state;
static uint32_t delta_saver_word;
static uint8_t tune_report;
static phase_hint_t phase_hint;
phase_hint_t neo_phase_hint(void) { return phase_hint; }
static void phase_status(void);
static void phase_reset(void);
static void phase_start_status(void);
static uint8_t reminder_seen, reminder_active;
static uint32_t reminder_start, acquisition_start;
static void show_reminder(void);



void ui_disp_menu(alt_u8 osd_mode)
{
    uint8_t menu_page;
    neogeo_meter_visible = 0;
    osd->osd_config.status_black = 0;
    osd->osd_config.highlight_color = 2+ts.osd_highlight_color;

    if ((osd_mode == 1) || (ts.osd_enable == 2)) {
        osd->osd_config.delta_badge=0;
        strncpy((char*)osd->osd_array.data[0][0], menu_row1, OSD_CHAR_COLS);
        strncpy((char*)osd->osd_array.data[1][0], menu_row2, OSD_CHAR_COLS);
        osd->osd_row_color.mask = 0;
        osd->osd_sec_enable[0].mask = 3;
        osd->osd_sec_enable[1].mask = 0;
    } else if (osd_mode == 2) {
        menu_page = get_current_menunavi()->mp;
        strncpy((char*)osd->osd_array.data[menu_page][1], menu_row2, OSD_CHAR_COLS);
        osd->osd_sec_enable[1].mask |= (1<<menu_page);
    }

    lcd_write((char*)&menu_row1, (char*)&menu_row2);
}

static void neogeo_update_sync_status(void)
{
    const fe_status_reg fe = {.data = sc->fe_status.data};
    const unsigned enabled = sys_ctrl & NG_WIDE_SYNC;
    const unsigned pal = !!(sys_ctrl & NG_WIDE_PAL);
    const unsigned policy = (sys_ctrl & NG_SLOW_LOCK) ? NG_SLOW :
                            tc.ng_sync_policy==NG_ADAPTIVE ? NG_ADAPTIVE : NG_FIXED;
    // The control bit arms the detector. Only the FPGA can report lock.
    const unsigned state = !enabled ? 0 : !fe.wide_lock ? 1 : fe.wide_recovered ? 3 : 2;
    const unsigned key = state | (pal<<2) | (policy<<3);
    if (key == neogeo_sync_last) return;
    neogeo_sync_last = key;
    static const char *const states[] = {"OFF", "ON - Armed", "ON - Locked", "ON - Recovered"};
    static const char *const strategies[] = {"Fixed", "Adaptive", "Slow lock"};
    char mode[OSD_CHAR_COLS+1];
    if (enabled)
        sniprintf(mode,sizeof(mode),"%up %s",pal ? 312u : 264u,strategies[policy]);
    else
        strlcpy(mode,"Standard sync",sizeof(mode));
    strncpy((char*)osd->osd_array.data[6][1],mode,OSD_CHAR_COLS);
    strncpy((char*)osd->osd_array.data[7][1],states[state],OSD_CHAR_COLS);
}

// The OSD reads all 16 cells, including bytes after a C string terminator.
static void meter_channel(unsigned row, char channel, unsigned sample, unsigned fine,
                          unsigned clipped)
{
    char text[OSD_CHAR_COLS+1];
    sniprintf(text,sizeof(text),"%c : ~%u mVpp",channel,
              (unsigned)neogeo_meter_mvpp(sample, cm.cc.col.c_gain, fine));
    strncpy((char*)osd->osd_array.data[row][0],text,OSD_CHAR_COLS);
    sniprintf(text,sizeof(text),"ADC %03u%c",sample,clipped ? '!' : ' ');
    strncpy((char*)osd->osd_array.data[row][1],text,OSD_CHAR_COLS);
}

/* Update the observed ADC swing and its approximate TVP input voltage without
 * extending the status timeout. Feature bit is absent in older FPGA images. */
static void neogeo_update_rgb_meter(void)
{
    uint32_t v, gain_key;
    unsigned r, g, b;
    if (!neogeo_meter_visible || menu_active || !cm.sync_active)
        return;
    neogeo_update_sync_status();
    if (sys_ctrl & (1u<<31)) return; /* Keep RGB readings while the meter is shared. */
    v = (sc->fe_status.data & 0x80000000u) ? sc->rgb_meter : 0;
    gain_key = (uint32_t)cm.cc.col.c_gain |
               ((uint32_t)cm.cc.col.r_f_gain << 8) |
               ((uint32_t)cm.cc.col.g_f_gain << 16) |
               ((uint32_t)cm.cc.col.b_f_gain << 24);
    if (v == neogeo_meter_last && gain_key == neogeo_meter_last_gain) return;
    neogeo_meter_last = v;
    neogeo_meter_last_gain = gain_key;
    if (!(v & 0x80000000u)) {
        strncpy((char*)osd->osd_array.data[3][0], "R : n/a", OSD_CHAR_COLS);
        strncpy((char*)osd->osd_array.data[4][0], "G : n/a", OSD_CHAR_COLS);
        strncpy((char*)osd->osd_array.data[5][0], "B : n/a", OSD_CHAR_COLS);
        osd->osd_sec_enable[1].mask &= ~(7u<<3);
        return;
    }
    r = (v >> 16) & 255u;
    g = (v >> 8) & 255u;
    b = v & 255u;
    meter_channel(3,'R',r,cm.cc.col.r_f_gain,v & (1u<<26));
    meter_channel(4,'G',g,cm.cc.col.g_f_gain,v & (1u<<25));
    meter_channel(5,'B',b,cm.cc.col.b_f_gain,v & (1u<<24));
    osd->osd_sec_enable[1].mask |= 7u<<3;
}

void ui_disp_status(alt_u8 refresh_osd_timer) {
    if (!menu_active) {
        // The text RAM is shared with the menu. Publish only complete rows.
        const unsigned enabled=osd->osd_config.enable;
        osd->osd_config.enable=0;
        update_osd_size(&vmode_out);
        osd->osd_sec_enable[1].mask = 0;
        osd->osd_config.y_offset=3;
        osd->osd_config.status_black = cm.sync_active;
        osd->osd_config.delta_badge=0;

        if (cm.sync_active && input_supported(cm.avinput)) {
            osd->osd_config.highlight_color = 2; /* green, not a voltage reading */
            strncpy((char*)osd->osd_array.data[0][0],
                    cm.avinput == AV1_RGBs ? "TV AV1 RGBS" : cm.avinput == AV3_RGBs ? "TV AV3 RGBS" : avinput_str[cm.avinput], OSD_CHAR_COLS);
            strncpy((char*)osd->osd_array.data[1][0], row1, OSD_CHAR_COLS);
            strncpy((char*)osd->osd_array.data[2][0], row2, OSD_CHAR_COLS);
            /* HSYNC width is counted on the fixed 27 MHz measurement clock. */
            const unsigned hsync_centi_us =
                ((unsigned)cm.hsync_width * 100u + 13u) / (TVP_EXTCLK_HZ / 1000000u);
            char width[OSD_CHAR_COLS+1];
            sniprintf(width,sizeof(width),"S : %u.%.2u us",hsync_centi_us/100u,hsync_centi_us%100u);
            strncpy((char*)osd->osd_array.data[6][0],width,OSD_CHAR_COLS);
            strncpy((char*)osd->osd_array.data[7][0],"AES WIDE SYNC",OSD_CHAR_COLS);
            strncpy((char*)osd->osd_array.data[0][1],"NEO AUTO TUNE",OSD_CHAR_COLS);
            osd->osd_row_color.mask = 255;
            osd->osd_sec_enable[0].mask = 255;
            osd->osd_sec_enable[1].mask = 0xc7; // phase, sync strategy and lock
            neogeo_meter_visible = 1;
            phase_status();
            if (reminder_active) show_reminder();
            if (tune_report) {
                refresh_osd_timer=1;
                tune_report=0;
            }
            neogeo_sync_last = 0xff;
            neogeo_meter_last = 0xffffffffu;
            neogeo_update_rgb_meter();
        } else if (cm.sync_active) {
            neogeo_meter_visible = 0;
            osd->osd_config.highlight_color = 2+ts.osd_highlight_color;
            strncpy((char*)osd->osd_array.data[0][0], row1, OSD_CHAR_COLS);
            strncpy((char*)osd->osd_array.data[1][0], row2, OSD_CHAR_COLS);
            osd->osd_row_color.mask = 0;
            osd->osd_sec_enable[0].mask = 3;
        } else {
            neogeo_meter_visible = 0;
            osd->osd_sec_enable[0].mask = 0;
        }
        osd->osd_config.enable=enabled;
        if (refresh_osd_timer)
            osd->osd_config.status_refresh=1;
        lcd_write((char*)&row1, (char*)&row2);
    }
}

inline void SetupAudio(tx_mode_t mode)
{
    // shut down audio-tx before setting new config (recommended for changing audio-tx config)
    DisableAudioOutput();
    EnableAudioInfoFrame(FALSE, NULL);

    if (mode != TX_DVI && cm.sync_active) {
        EnableAudioOutput4OSSC(cm.pclk_o_hz, tc.audio_dw_sampl, tc.audio_swap_lr);
        HDMITX_SetAudioInfoFrame((BYTE)tc.audio_dw_sampl);
#ifdef DEBUG
        Switch_HDMITX_Bank(1);
        usleep(1000);
        alt_u32 cts = 0;
        cts |= read_it2(0x35) >> 4;
        cts |= read_it2(0x36) << 4;
        cts |= read_it2(0x37) << 12;
        printf("CTS: %lu\n", cts);
        Switch_HDMITX_Bank(0);
#endif
    }
}

// The IT6613 sends metadata only; the pixel pipeline stays SDR.
static unsigned char hdr_sent;
static bool tx_bt709_applied;

static bool hdmi_output_bt709(tx_mode_t mode)
{
    return mode == TX_HDMI_YCBCR444 &&
           hdmi_ycbcr_use_bt709(tc.hdmi_ycbcr_cs, vmode_out.timings.v_active);
}

unsigned char hdmi_hdr_applied(void)
{
    return hdr_sent;
}

static void refresh_hdr(tx_mode_t mode)
{
    // Like stock HLG, keep the selected EOTF stable across input sync changes.
    // Reissue only for a changed selection or after actual TX initialization.
    const uint8_t eotf = (mode == TX_DVI || tc.tx_mode == TX_DVI) ? 0 :
        hdmi_hdr_eotf(tc.hdmi_hdr_mode);
    if (eotf == hdr_sent) return;
    if (eotf) HDMITX_SetHDRInfoFrame(eotf);
    else EnableGPInfoFrame(FALSE, NULL);
    hdr_sent = eotf;
}

inline void TX_enable(tx_mode_t mode)
{
    const bool bt709 = hdmi_output_bt709(mode);
    // shut down TX before setting new config
    SetAVMute(TRUE);
    DisableVideoOutput();
    EnableAVIInfoFrame(FALSE, NULL);
    EnableGPInfoFrame(FALSE, NULL);
    hdr_sent = 0;

    //Setup TX configuration
    //TODO: set pclk target and VIC dynamically
    EnableVideoOutput(cm.hdmitx_pclk_level ? PCLK_HIGH : PCLK_MEDIUM,
                      COLOR_RGB444 | (bt709 ? F_MODE_ITU709 : 0),
                      (mode == TX_HDMI_YCBCR444) ? COLOR_YUV444 : COLOR_RGB444,
                      mode != TX_DVI);
    tx_bt709_applied = bt709;

    if (mode != TX_DVI) {
        HDMITX_SetAVIInfoFrame(vmode_out.vic, (mode == TX_HDMI_RGB) ? F_MODE_RGB444 : F_MODE_YUV444,
                               tc.hdmi_ar, bt709, tc.hdmi_itc, vm_conf.hdmitx_pixr_ifr);
        cm.cc.hdmi_itc = tc.hdmi_itc;
        cm.cc.hdmi_ar = tc.hdmi_ar;
    }

    SetupAudio(mode);

    refresh_hdr(mode);
    // start TX
    SetAVMute(FALSE);
}

int pll_reconfigure(uint8_t mult, uint32_t pclk_i_hz, uint8_t bwsel)
{
    uint8_t id;
    int config_changed = 0;
    const int capture_enabled = sys_ctrl & VIDGEN_OFF;

    if ((mult > 1) || ((bwsel == 1) && (pclk_i_hz < 40000000UL)) || !capture_enabled) {
        if ((mult == 2) && (pclk_i_hz > 50000000UL))
            id = ((bwsel+1)*7) - 1;
        else
            id = (bwsel*7) + (mult-1);

        config_changed = !!(sys_ctrl & PLL_BYPASS);

        pll_reconfig->pll_config_status.reset = 0;
        sys_ctrl &= ~PLL_BYPASS;

        if ((id < sizeof(pll_configs)/sizeof(pll_config_t)) && (id != pll_reconfig->pll_config_status.c_config_id)) {
            memcpy((void*)pll_reconfig->pll_config_data.data, pll_configs[id].data, sizeof(pll_config_t));
            pll_reconfig->pll_config_status.t_config_id = id;

            printf("Reconfiguring FPGA PLL to config %u\n", id);

            // Try switching to fixed reference clock as otherwise reconfig may hang or corrupt configuration
            if (capture_enabled) {
                sys_ctrl &= ~VIDGEN_OFF;
                IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
                usleep(10);
            }

            // Do not reconfigure if clock switch failed
            if ((IORD_ALTERA_AVALON_PIO_DATA(PIO_1_BASE) & PLL_ACTIVECLK_MASK) == 0) {
                // reset state machine if previous reconfigure hanged (should not occur with stable refclk)
                if (pll_reconfig->pll_config_status.busy) {
                    pll_reconfig->pll_config_status.reset = 1;
                    usleep(1);
                }

                pll_reconfig->pll_config_status.reset = 0;
                pll_reconfig->pll_config_status.update = 1;
                usleep(10);
            }

            if (capture_enabled)
                sys_ctrl |= VIDGEN_OFF;

            config_changed = 1;
        }
    } else {
        config_changed = !(sys_ctrl & PLL_BYPASS);

        pll_reconfig->pll_config_status.reset = 1;
        sys_ctrl |= PLL_BYPASS;
        printf("Bypassing FPGA PLL\n");
    }

    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);

    // TX PLL may occasionally lose lock during switchover, caller should reset it if config was changed
    return config_changed;
}

static void show_no_signal(void)
{
    if (!(sys_ctrl & VIDGEN_OFF))
        return;

    SetAVMute(TRUE);
    sys_ctrl &= ~(VIDGEN_OFF | PLL_BYPASS);
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
    usleep(10);
    pll_reconfigure(1, TVP_EXTCLK_HZ, 0);

    get_vmode(VMODE_480p, &vmode_in, &vmode_out, &vm_conf);
    cm.pclk_o_hz = TVP_EXTCLK_HZ;
    cm.hdmitx_pclk_level = 0;
    cm.id = -1;
    update_osd_size(&vmode_out);
    update_sc_config();
    TX_SetPixelRepetition(vm_conf.tx_pixelrep,
                          (cm.cc.tx_mode != TX_DVI) && (vm_conf.tx_pixelrep == vm_conf.hdmitx_pixr_ifr));
    TX_enable(cm.cc.tx_mode);
}

void set_lpf(alt_u8 lpf)
{
    alt_u32 pclk;
    // The input switch invalidates clkcnt until a complete field is measured.
    // program_mode() reapplies the filter after acquisition.
    if (!cm.clkcnt) return;
    pclk = estimate_dotclk(&vmode_in, (TVP_EXTCLK_HZ/cm.clkcnt));

    //Auto
    if (lpf == 0) {
        if (target_tvp == TVP_INPUT3) {
            tvp_set_lpf((pclk < 30000000) ? 0x0F : 0);
            ths_set_lpf(THS_LPF_BYPASS);
        } else {
            tvp_set_lpf(0);

            switch (target_type) {
            case VIDEO_PC:
            case VIDEO_HDTV:
                ths_set_lpf((pclk < 80000000) ? THS_LPF_35MHZ : THS_LPF_BYPASS);
                break;
            case VIDEO_EDTV:
                ths_set_lpf(THS_LPF_16MHZ);
                break;
            case VIDEO_SDTV:
            default:
                ths_set_lpf(THS_LPF_9MHZ);
                break;
            }
        }
    } else {
        if (target_tvp == TVP_INPUT3) {
            tvp_set_lpf((lpf == 2) ? 0x0F : 0);
            ths_set_lpf(THS_LPF_BYPASS);
        } else {
            tvp_set_lpf(0);
            ths_set_lpf((lpf > 2) ? (VIDEO_LPF_MAX-lpf) : THS_LPF_BYPASS);
        }
    }
}

static inline int check_linecnt(alt_u8 progressive, alt_u32 totlines) {
    if (progressive)
        return (totlines >= MIN_LINES_PROGRESSIVE);
    else
        return (totlines >= MIN_LINES_INTERLACED);
}

static uint32_t sync_diag_source(void)
{
    const unsigned av3_path = cm.avinput == AV3_RGBs ? cm.cc.av3_alt_rgb : 0;
    return (uint32_t)cm.avinput | (av3_path << 8) |
           ((uint32_t)!!(sys_ctrl & NG_WIDE_SYNC) << 16) |
           ((uint32_t)cm.cc.linelen_tol << 17);
}

static bool sync_diag_read_now(sync_diag_sample_t *sample)
{
    if (!input_supported(cm.avinput))
        return false;

    for (unsigned attempt = 0; attempt < 2; ++attempt) {
        const fe_status_reg fe = {.data = sc->fe_status.data};
        const fe_status2_reg timing = {.data = sc->fe_status2.data};
        if ((fe.data ^ sc->fe_status.data) & 0x7fffu)
            continue;

        const bool valid = fe.sync_active && timing.pcnt_field &&
                           check_linecnt(!fe.interlace_flag, fe.vtotal);
        *sample = (sync_diag_sample_t){
            .field_ticks = timing.pcnt_field,
            .v_total = fe.vtotal,
            .h_total = (sys_ctrl & VIDGEN_OFF) ? vmode_in.timings.h_total & 0xfffu : 0,
            .hsync_ticks = timing.hsync_width,
            .line_tolerance = applied_tolerance & 0x7fu,
            .flags = (input_port(cm.avinput)-1u) |
                     (fe.interlace_flag ? SYNC_DIAG_INTERLACED : 0) |
                     (valid ? SYNC_DIAG_VALID : 0) |
                     (fe.wide_lock ? SYNC_DIAG_WIDE_LOCK : 0) |
                     (fe.wide_recovered ? SYNC_DIAG_RECOVERED : 0) |
                     ((sys_ctrl & NG_WIDE_SYNC) ? SYNC_DIAG_WIDE_ENABLED : 0),
        };
        return true;
    }
    return false;
}

void sync_diag_sample_input(sync_diag_capture_t *capture)
{
    sync_diag_sample_t sample;
    const bool measured = sync_diag_read_now(&sample);
    sync_diag_observe(capture, sync_diag_source(), measured ? &sample : NULL);
}

static int neogeo_mode_active(void)
{
    return cm.cc.ng_wide_sync != NG_ARCADE && cm.sync_active && neogeo_aes_signal_supported(cm.avinput, cm.progressive,
                                                       cm.totlines, cm.clkcnt, TVP_EXTCLK_HZ);
}

// Check if input video status / target configuration has changed
status_t get_status(tvp_sync_input_t syncinput)
{
    alt_u32 totlines, clkcnt, pcnt_field, field_tolerance;
    alt_u8 progressive, sync_active, valid_mode, hsync_width;
    status_t status = NO_CHANGE;
    alt_timestamp_type start_ts = alt_timestamp();

    // Wait until vsync active (avoid noise coupled to I2C bus on earlier prototypes)
    while (alt_timestamp() < start_ts + STATUS_TIMEOUT_US*(TIMER_0_FREQ/1000000)) {
        if (IORD_ALTERA_AVALON_PIO_DATA(PIO_1_BASE) & VSYNC_FLAG_MASK)
            break;
    }

    // Read sync information from TVP7002 frontend
    const fe_status_reg fe = {.data = sc->fe_status.data};
    const fe_status2_reg timing = {.data = sc->fe_status2.data};
    sync_active = fe.sync_active;
    totlines = fe.vtotal;
    progressive = !fe.interlace_flag;
    pcnt_field = timing.pcnt_field;
    hsync_width = timing.hsync_width;

    // Reject a partial/implausible field before deriving clocks per line.
    // Several mode and LPF paths divide by that value.
    valid_mode = totlines && pcnt_field >= totlines && check_linecnt(progressive, totlines);

    // Keep the accepted timing through isolated false field detections.
    // A confirmed interlaced source stays on the internal video generator.
    const bool unsupported = sync_active && valid_mode && !progressive;
    const bool hold = unsupported && cm.sync_active &&
        sync_ip_guard_vote(&sync_ip_guard, cm.totlines, cm.progressive,
                           totlines, progressive) == SYNC_IP_HOLD;
    if (!hold) {
        sync_ip_guard_reset(&sync_ip_guard);
        valid_mode = valid_mode && progressive;
        const bool active = sync_active && valid_mode;
        if (input_interlaced != unsupported || active != cm.sync_active)
            status = ACTIVITY_CHANGE;
        input_interlaced = unsupported;
        cm.sync_active = active;
    }

    if (cm.sync_active) {
        if (!hold) {
            clkcnt = pcnt_field / totlines;
            field_tolerance = fe.wide_lock ? clkcnt/4 : PCNT_TOLERANCE;
            if ((totlines != cm.totlines) ||
                (progressive != cm.progressive) ||
                ((alt_u32)abs((int)pcnt_field - (int)cm.pcnt_field) > field_tolerance) ||
                (!fe.wide_lock && (abs((int)hsync_width - (int)cm.hsync_width) > HSYNC_WIDTH_TOLERANCE))) {
                printf("totlines: %lu (cur) / %lu (prev), pcnt_field: %lu (cur) / %lu (prev), hsync_width: %u (cur) / %u (prev)\n", totlines, cm.totlines, pcnt_field, cm.pcnt_field, (unsigned)hsync_width, (unsigned)cm.hsync_width);

                status = (status < MODE_CHANGE) ? MODE_CHANGE : status;
            }
            cm.totlines = totlines;
            cm.clkcnt = clkcnt;
            cm.pcnt_field = pcnt_field;
            cm.hsync_width = hsync_width;
            cm.progressive = progressive;
        }

        if (memcmp(&tc, &cm.cc, offsetof(avconfig_t, sl_mode)) ||
            tc.ng_wide_sync != cm.cc.ng_wide_sync ||
            (tc.pm_240p==2 && tc.ng_l3_generic != cm.cc.ng_l3_generic) || (update_cur_vm == 1))
            status = (status < MODE_CHANGE) ? MODE_CHANGE : status;
    }

    if (memcmp(&tc.sl_mode, &cm.cc.sl_mode, offsetof(avconfig_t, sync_vth) - offsetof(avconfig_t, sl_mode)) ||
        tc.ng_gamma != cm.cc.ng_gamma || tc.ng_levels != cm.cc.ng_levels ||
        tc.ng_soften != cm.cc.ng_soften || tc.ng_genlock != cm.cc.ng_genlock)
        status = (status < SC_CONFIG_CHANGE) ? SC_CONFIG_CHANGE : status;

    if (tc.sync_vth != cm.cc.sync_vth)
        tvp_set_sog_thold(tc.sync_vth);

    const uint8_t tolerance = ng_tolerance(&acquisition, alt_timestamp(), TIMER_0_FREQ,
        (sys_ctrl & NG_WIDE_SYNC) ? tc.ng_wide_sync : NG_WIDE_OFF, tc.ng_sync_policy,
        tc.linelen_tol, tc.pre_coast == 3 && tc.post_coast == 3, sync_active && valid_mode,
        !progressive, totlines, pcnt_field, fe.wide_lock, fe.wide_recovered);
    if (tolerance != applied_tolerance) {
        tvp_set_linelen_tol(tolerance);
        applied_tolerance = tolerance;
    }

    if (tc.vsync_thold != cm.cc.vsync_thold)
        tvp_set_ssthold(tc.vsync_thold);

    if ((tc.pre_coast != cm.cc.pre_coast) || (tc.post_coast != cm.cc.post_coast))
        tvp_set_hpllcoast(tc.pre_coast, tc.post_coast);

    if (component_input(cm.avinput) && tc.ypbpr_cs != cm.cc.ypbpr_cs)
        component_matrix(tc.ypbpr_cs);

    if (tc.video_lpf != cm.cc.video_lpf)
        set_lpf(tc.video_lpf);

    if (tc.sync_lpf != cm.cc.sync_lpf)
        tvp_set_sync_lpf(tc.sync_lpf);

    if (tc.stc_lpf != cm.cc.stc_lpf)
        tvp_set_clp_lpf(tc.stc_lpf);

    if ((tc.alc_h_filter != cm.cc.alc_h_filter) || (tc.alc_v_filter != cm.cc.alc_v_filter))
        tvp_set_alcfilt(tc.alc_v_filter, tc.alc_h_filter);

    if (memcmp(&tc.col, &cm.cc.col, sizeof(color_setup_t)))
        tvp_set_gain_offset(&tc.col);

    if (tc.full_vs_bypass != cm.cc.full_vs_bypass)
        tvp_set_full_vs_bypass(tc.full_vs_bypass);

    if ((tc.audio_dw_sampl != cm.cc.audio_dw_sampl) ||
#ifdef MANUAL_CTS
        update_cur_vm ||
#endif
        (tc.audio_swap_lr != cm.cc.audio_swap_lr))
        SetupAudio(tc.tx_mode);

    if (pcm1862_active && (tc.audio_gain != cm.cc.audio_gain))
        pcm_set_gain(tc.audio_gain-AUDIO_GAIN_0DB);

    if (pcm1862_active && (tc.audio_mono != cm.cc.audio_mono)) {
        DisableAudioOutput();
        pcm_set_stereo_mode(tc.audio_mono);
        SetupAudio(cm.cc.tx_mode);
    }

    cm.cc = tc;
    update_cur_vm = 0;

    return status;
}

void update_sc_config()
{
    int i;
    mode_data_t *vm_in = &vmode_in;
    mode_data_t *vm_out = &vmode_out;
    avconfig_t *avconfig = &cm.cc;
    const unsigned shmask_mode = avconfig->shmask_mode < SHMASKS_SIZE ? avconfig->shmask_mode : 0;

    hv_config_reg hv_in_config = {.data=0x00000000};
    hv_config2_reg hv_in_config2 = {.data=0x00000000};
    hv_config3_reg hv_in_config3 = {.data=0x00000000};
    hv_config_reg hv_out_config = {.data=0x00000000};
    hv_config2_reg hv_out_config2 = {.data=0x00000000};
    hv_config3_reg hv_out_config3 = {.data=0x00000000};
    xy_config_reg xy_out_config = {.data=0x00000000};
    xy_config2_reg xy_out_config2 = {.data=0x00000000};
    misc_config_reg misc_config = {.data=0x00000000};
    sl_config_reg sl_config = {.data=0x00000000};
    sl_config2_reg sl_config2 = {.data=0x00000000};
    sl_config3_reg sl_config3 = {.data=0x00000000};

    const shmask_preset_t shmask = shmask_lookup(shmask_mode, &c_shmask.arr);
    if (shmask_mode && ((shmask_mode != shmask_loaded_array) ||
                       (avconfig->shmask_str != shmask_loaded_str))) {
        neogeo_mask_bypass = 0;
        shmask_upload(&sc->shmask_data_array, shmask, &c_shmask.arr, shmask_mode, avconfig->shmask_str);
        shmask_loaded_array = shmask_mode;
        shmask_loaded_str = avconfig->shmask_str;
    } else if (!shmask_mode) {
        neogeo_mask_bypass = 0;
    }

    // Set input params
    hv_in_config.h_total = vm_in->timings.h_total;
    hv_in_config.h_active = vm_in->timings.h_active;
    hv_in_config.h_synclen = vm_in->timings.h_synclen;
    hv_in_config2.h_backporch = vm_in->timings.h_backporch;
    hv_in_config2.v_active = vm_in->timings.v_active;
    hv_in_config3.v_synclen = vm_in->timings.v_synclen;
    hv_in_config3.v_backporch = vm_in->timings.v_backporch;
    hv_in_config2.interlaced = vm_in->timings.interlaced;
    hv_in_config3.v_startline = vm_in->timings.v_synclen+vm_in->timings.v_backporch+12;
    hv_in_config3.h_skip = vm_conf.h_skip;
    hv_in_config3.h_sample_sel = vm_conf.h_sample_sel;

    // Set output params
    hv_out_config.h_total = vm_out->timings.h_total;
    hv_out_config.h_active = vm_out->timings.h_active;
    hv_out_config.h_synclen = vm_out->timings.h_synclen;
    hv_out_config2.h_backporch = vm_out->timings.h_backporch;
    hv_out_config2.v_total = vm_out->timings.v_total;
    hv_out_config2.v_active = vm_out->timings.v_active;
    hv_out_config3.v_synclen = vm_out->timings.v_synclen;
    hv_out_config3.v_backporch = vm_out->timings.v_backporch;
    hv_out_config2.interlaced = vm_out->timings.interlaced;
    hv_out_config3.v_startline = vm_conf.framesync_line;
    // Keep the trim around clock 512 past H setup and inside a blank last line.
    if (avconfig->ng_genlock && cm.sync_active && cm.progressive &&
        (cm.avinput == AV1_RGBs || cm.avinput == AV3_RGBs) &&
        (vm_in->group == GROUP_240P || vm_in->group == GROUP_288P) &&
        vm_conf.y_rpt == 1 && vm_conf.framesync_line == 0 &&
        !vm_out->timings.interlaced && vm_out->timings.h_total >= 544 &&
        vm_out->timings.h_synclen + vm_out->timings.h_backporch < 504 &&
        vm_out->timings.v_total >= vm_out->timings.v_synclen +
                                  vm_out->timings.v_backporch + vm_out->timings.v_active + 2)
        hv_out_config3.data |= HV_OUT_GENLOCK;

    xy_out_config.x_size = vm_conf.x_size;
    xy_out_config.y_size = vm_conf.y_size;
    xy_out_config.y_offset = vm_conf.y_offset;
    xy_out_config2.x_offset = vm_conf.x_offset;
    xy_out_config2.x_start_lb = vm_conf.x_start_lb;
    xy_out_config2.y_start_lb = vm_conf.y_start_lb;
    xy_out_config2.x_rpt = vm_conf.x_rpt;
    xy_out_config2.y_rpt = vm_conf.y_rpt;

    misc_config.mask_br = avconfig->mask_br;
    misc_config.mask_color = avconfig->mask_color;
    misc_config.lb_line_offset = vm_conf.lb_line_offset;
    misc_config.shmask_enable = (shmask_mode != 0 && !neogeo_mask_bypass);
    misc_config.shmask_iv_x = shmask.iv_x;
    misc_config.shmask_iv_y = shmask.iv_y;
    misc_config.frame_grid = frame_grid_active;
    misc_config.neogeo_effect = neogeo_effect_config(avconfig, neogeo_mode_active());

    // set default/custom scanline interval
    sl_def_iv_y = (vm_conf.y_rpt > 0) ? vm_conf.y_rpt : 1;
    sl_def_iv_x = (vm_conf.x_rpt > 0) ? vm_conf.x_rpt : sl_def_iv_y;
    sl_config3.sl_iv_x = ((avconfig->sl_type == 3) && (avconfig->sl_cust_iv_x)) ? avconfig->sl_cust_iv_x : sl_def_iv_x;
    sl_config3.sl_iv_y = ((avconfig->sl_type == 3) && (avconfig->sl_cust_iv_y)) ? avconfig->sl_cust_iv_y : sl_def_iv_y;

    // construct custom/default scanline overlay
    for (i=0; i<6; i++) {
        if (avconfig->sl_type == 3) {
            sl_config.sl_l_str_arr |= ((avconfig->sl_cust_l_str[i]-1)&0xf)<<(4*i);
            sl_config.sl_l_overlay |= (avconfig->sl_cust_l_str[i]!=0)<<i;
        } else {
            sl_config.sl_l_str_arr |= avconfig->sl_str<<(4*i);

            if ((i==5) && ((avconfig->sl_type == 0) || (avconfig->sl_type == 2))) {
                sl_config.sl_l_overlay = (1<<((sl_config3.sl_iv_y+1)/2))-1;
                if (avconfig->sl_id)
                    sl_config.sl_l_overlay <<= (sl_config3.sl_iv_y+2)/2;
            }
        }
    }
    for (i=0; i<10; i++) {
        if (avconfig->sl_type == 3) {
            /* The saved custom profile has six columns. Leave the remaining
             * hardware columns disabled instead of reading adjacent settings. */
            if (i >= (int)(sizeof(avconfig->sl_cust_c_str) / sizeof(avconfig->sl_cust_c_str[0])))
                continue;
            if (i<8)
                sl_config2.sl_c_str_arr_l |= (uint32_t)((avconfig->sl_cust_c_str[i]-1)&0xf)<<(4*i);
            else
                sl_config3.sl_c_str_arr_h |= (uint32_t)((avconfig->sl_cust_c_str[i]-1)&0xf)<<(4*(i-8));
            sl_config3.sl_c_overlay |= (avconfig->sl_cust_c_str[i]!=0)<<i;
        } else {
            if (i<8)
                sl_config2.sl_c_str_arr_l |= (uint32_t)avconfig->sl_str<<(4*i);
            else
                sl_config3.sl_c_str_arr_h |= (uint32_t)avconfig->sl_str<<(4*(i-8));

            if ((i==9) && ((avconfig->sl_type == 1) || (avconfig->sl_type == 2)))
                sl_config3.sl_c_overlay = (1<<((sl_config3.sl_iv_x+1)/2))-1;
        }
    }
    if (avconfig->sl_type == SL_TYPE_BEAM) {
        const uint32_t lines = neogeo_beam_lines(vm_conf.y_rpt, avconfig->sl_str, avconfig->sl_id);
        sl_config.sl_l_str_arr = lines & 0xffffff;
        sl_config.sl_l_overlay = lines >> 24;
    }
    sl_config.sl_method = avconfig->sl_method;
    sl_config3.sl_hybr_str = avconfig->sl_hybr_str;

    // disable scanlines if configured so
    if (((avconfig->sl_mode == 1) && (!vm_conf.y_rpt)) || (avconfig->sl_mode == 0)) {
        sl_config.sl_l_overlay = 0;
        sl_config3.sl_c_overlay = 0;
    }

    sc->hv_in_config = hv_in_config;
    sc->hv_in_config2 = hv_in_config2;
    sc->hv_in_config3 = hv_in_config3;
    sc->hv_out_config = hv_out_config;
    sc->hv_out_config2 = hv_out_config2;
    sc->hv_out_config3 = hv_out_config3;
    sc->xy_out_config = xy_out_config;
    sc->xy_out_config2 = xy_out_config2;
    neogeo_misc_shadow = misc_config;
    sc->misc_config = misc_config;
    sc->sl_config = sl_config;
    sc->sl_config2 = sl_config2;
    sc->sl_config3 = sl_config3;
}

int neogeo_frame_grid_toggle(void)
{
    frame_grid_active ^= 1;
    neogeo_misc_shadow.frame_grid = frame_grid_active;
    sc->misc_config = neogeo_misc_shadow;
    return frame_grid_active;
}

int neogeo_frame_grid_enabled(void) { return frame_grid_active; }

/* A/B changes only the mask-enable bit in the existing MMIO word.
 * No timing register or mask RAM write, no persisted profile change. */
int neogeo_toggle_mask_ab(void)
{
    misc_config_reg config;
    if (!neogeo_mode_active() ||
        !tc.shmask_mode || tc.shmask_mode >= SHMASKS_SIZE ||
        tc.shmask_mode != cm.cc.shmask_mode ||
        tc.shmask_mode != shmask_loaded_array ||
        tc.shmask_str != shmask_loaded_str)
        return -1;
    config = neogeo_misc_shadow;
    neogeo_mask_bypass = !neogeo_mask_bypass;
    config.shmask_enable = !neogeo_mask_bypass;
    neogeo_misc_shadow = config;
    sc->misc_config = config;
    return neogeo_mask_bypass;
}

void neogeo_reset_mask_ab(void)
{
    if (neogeo_mask_bypass && cm.sync_active && cm.cc.shmask_mode &&
        cm.cc.shmask_mode == shmask_loaded_array) {
        neogeo_misc_shadow.shmask_enable = 1;
        sc->misc_config = neogeo_misc_shadow;
    }
    neogeo_mask_bypass = 0;
}

static mode_data_t unframed_output;
static vm_proc_config_t unframed_geometry;

void refresh_framing(void)
{
    if (cm.sync_active && !update_cur_vm && vm_conf.si_pclk_mult &&
        vmode_out.group==GROUP_240P && vm_conf.y_rpt==1 && vmode_out.timings.v_active==480) {
        mode_data_t output=unframed_output;
        vm_proc_config_t geometry=unframed_geometry;
        resolution_shape(&output,&geometry);
        if (output.timings.v_active==480 &&
            output.timings.v_backporch==vmode_out.timings.v_backporch) {
            // Timing and pixel clocks are already configured. Apply the new
            // picture window without resetting the TVP7002 or the phase check.
            vm_conf.x_offset=geometry.x_offset;
            vm_conf.y_offset=geometry.y_offset;
            vm_conf.x_size=geometry.x_size;
            vm_conf.y_size=geometry.y_size;
            vm_conf.framesync_line=geometry.framesync_line;
            vm_conf.x_start_lb=geometry.x_start_lb;
            vm_conf.y_start_lb=geometry.y_start_lb;
            vm_conf.lb_line_offset=geometry.lb_line_offset;
            update_sc_config();
            return;
        }
    }
    update_cur_vm=1;
}

// Configure TVP7002 and scan converter logic based on the video mode.
void program_mode()
{
    phase_reset();
    int retval, fpga_pll_config_changed, vmode_changed;
    alt_u8 h_syncinlen, v_syncinlen, macrovis, hdmitx_pclk_level, osd_x_size, osd_y_size;
    alt_u32 h_hz, h_synclen_px, pclk_i_hz, dotclk_hz, pll_h_total;

    memset(&vmode_in, 0, sizeof(mode_data_t));

    vmode_in.timings.v_hz_x100 = (100*TVP_EXTCLK_HZ)/cm.pcnt_field;
    h_hz = (100*TVP_EXTCLK_HZ)/((100*cm.pcnt_field*(1+!cm.progressive))/cm.totlines);

    printf("\nLines: %u %c\n", (unsigned)cm.totlines, cm.progressive ? 'p' : 'i');
    printf("Clocks per line: %u\n", (unsigned)cm.clkcnt);

    //h_syncinlen = tvp_readreg(TVP_HSINWIDTH);
    h_syncinlen = cm.hsync_width;
#ifdef DEBUG
    v_syncinlen = tvp_readreg(TVP_VSINWIDTH);
    macrovis = !!(tvp_readreg(TVP_LINECNT2) & (1<<6));
    printf("Hswidth: %u  Vswidth: %u  Macrovision: %u\n", (unsigned)h_syncinlen, (unsigned)(v_syncinlen & 0x1F), (unsigned)macrovis);
#endif

    vmode_in.timings.h_synclen = h_syncinlen;
    vmode_in.timings.v_total = cm.totlines;
    vmode_in.timings.interlaced = !cm.progressive;

    sniprintf(row1, LCD_ROW_LEN+1, "%s %u-%c", avinput_str[cm.avinput], (unsigned)cm.totlines, cm.progressive ? 'p' : 'i');
    sniprintf(row2, LCD_ROW_LEN+1, "%u.%.2ukHz %u.%.2uHz", (unsigned)(h_hz/1000), (unsigned)((h_hz%1000)/10), (unsigned)(vmode_in.timings.v_hz_x100/100), (unsigned)(vmode_in.timings.v_hz_x100%100));

    retval = get_pure_lm_mode(&cm.cc, &vmode_in, &vmode_out, &vm_conf, neogeo_mode_active());

    if (retval == -1) {
        ui_disp_status(1);
        printf ("ERROR: no suitable mode preset found\n");
        vm_conf.si_pclk_mult = 0;
        return;
    }
    unframed_output=vmode_out;
    unframed_geometry=vm_conf;
    resolution_shape(&vmode_out,&vm_conf);
    vmode_changed = !(cm.id == retval);
    cm.id = retval;
    vm_sel = cm.id;

    pll_h_total = (vm_conf.h_skip+1) * vmode_in.timings.h_total + (((vm_conf.h_skip+1) * vmode_in.timings.h_total_adj * 5 + 50) / 100);

    // Double TVP7002 PLL sampling rate when possible to minimize jitter
    while (1) {
        pclk_i_hz = h_hz * pll_h_total;

        if ((pclk_i_hz < 25000000UL) && ((vm_conf.si_pclk_mult % 2) == 0)) {
            pll_h_total *= 2;
            vm_conf.h_skip = 2*(vm_conf.h_skip+1)-1;
            vm_conf.si_pclk_mult /= 2;
        } else {
            break;
        }
    }

    // Tweak infoframe pixel repetition indicator if passing thru horizontally multiplied mode
    if ((vm_conf.y_rpt == 0) && (vm_conf.h_skip > 0))
        vm_conf.hdmitx_pixr_ifr = vm_conf.h_skip;

    dotclk_hz = estimate_dotclk(&vmode_in, h_hz);
    cm.pclk_o_hz = calculate_pclk(pclk_i_hz, &vmode_out, &vm_conf);

    printf("H: %lu.%.2lukHz V: %u.%.2uHz\n", (h_hz+5)/1000, ((h_hz+5)%1000)/10, (vmode_in.timings.v_hz_x100/100), (vmode_in.timings.v_hz_x100%100));
    printf("Estimated source dot clock: %lu.%.2luMHz\n", (dotclk_hz+5000)/1000000, ((dotclk_hz+5000)%1000000)/10000);
    printf("PCLK_IN: %luHz PCLK_OUT: %luHz\n", pclk_i_hz, cm.pclk_o_hz);

    // Trilevel sync is used with HDTV modes using composite sync
    // CEA-770.3 HDTV modes use tri-level syncs which have twice the width of bi-level syncs of corresponding CEA-861 modes
    if (video_modes_plm[cm.id].type & VIDEO_HDTV) {
        target_type = (target_tvp_sync <= TVP_SOG3) ? VIDEO_HDTV : VIDEO_PC;
        if (target_type == VIDEO_HDTV)
            vmode_in.timings.h_synclen *= 2;
    } else {
        target_type = video_modes_plm[cm.id].type;
    }

    h_synclen_px = ((alt_u32)h_syncinlen * pll_h_total) / cm.clkcnt;

    printf("Mode %s selected - hsync width: %upx\n", video_modes_plm[cm.id].name, (unsigned)h_synclen_px);

    tvp_source_setup(target_type,
                     pll_h_total,
                     (cm.cc.adc_pll_bw == 0) ? vmode_in.timings.h_total : pll_h_total<<(cm.cc.adc_pll_bw-1),
                     cm.clkcnt,
                     cm.cc.tvp_hpll2x && (pclk_i_hz < 50000000UL),
                     (alt_u8)h_synclen_px,
                     (alt_8)(cm.cc.clamp_offset-SIGNED_NUMVAL_ZERO),
                     vmode_changed);
    set_lpf(cm.cc.video_lpf);
    if (component_input(cm.avinput)) component_matrix(cm.cc.ypbpr_cs);

    set_sampler_phase(video_modes_plm[cm.id].sampler_phase, 0);

    fpga_pll_config_changed = pll_reconfigure(vm_conf.si_pclk_mult, pclk_i_hz, cm.cc.fpga_pll_bw);

    update_osd_size(&vmode_out);

    update_sc_config();

    TX_SetPixelRepetition(vm_conf.tx_pixelrep, ((cm.cc.tx_mode!=TX_DVI) && (vm_conf.tx_pixelrep == vm_conf.hdmitx_pixr_ifr)) ? 1 : 0);

    if (cm.pclk_o_hz > 85000000)
        hdmitx_pclk_level = 1;
    else if (cm.pclk_o_hz < 75000000)
        hdmitx_pclk_level = 0;
    else
        hdmitx_pclk_level = cm.hdmitx_pclk_level;

    printf("PCLK level: %u, PR: %u, IPR: %u, ITC: %u\n", hdmitx_pclk_level, vm_conf.tx_pixelrep, vm_conf.hdmitx_pixr_ifr, cm.cc.hdmi_itc);

    // Full TX initialization increases mode switch delay, use only when necessary
    if (cm.cc.full_tx_setup || fpga_pll_config_changed || (cm.hdmitx_pclk_level != hdmitx_pclk_level) ||
        (cm.cc.tx_mode == TX_HDMI_YCBCR444 && tx_bt709_applied != hdmi_output_bt709(cm.cc.tx_mode))) {
        cm.hdmitx_pclk_level = hdmitx_pclk_level;
        TX_enable(cm.cc.tx_mode);
    } else if (cm.cc.tx_mode!=TX_DVI) {
        HDMITX_SetAVIInfoFrame(vmode_out.vic, (cm.cc.tx_mode == TX_HDMI_RGB) ? F_MODE_RGB444 : F_MODE_YUV444,
                               cm.cc.hdmi_ar, hdmi_output_bt709(cm.cc.tx_mode),
                               cm.cc.hdmi_itc, vm_conf.hdmitx_pixr_ifr);
#ifdef MANUAL_CTS
        SetupAudio(cm.cc.tx_mode);
#endif
    }
    // Publish the phase programmed for this mode, after the ADC setup.
    ui_disp_status(1);
    phase_start_status();
    refresh_rgb_menu();
}

static unsigned tune_adc;
void set_sampler_phase(uint8_t sampler_phase, uint8_t update_sc) {
    uint32_t sample_rng_x1000;
    uint8_t tvp_phase;

    tune_report=0;
    phase_hint=PH_NONE;
    vmode_in.sampler_phase = sampler_phase;

    if (vm_conf.h_skip == 0) {
        vm_conf.h_sample_sel = 0;
        tvp_phase = sampler_phase;
    } else {
        sample_rng_x1000 = 360000 / (vm_conf.h_skip+1);
        vm_conf.h_sample_sel = (sampler_phase*11250)/sample_rng_x1000;
        tvp_phase = ((((sampler_phase*11250) % sample_rng_x1000)*32)/sample_rng_x1000);
    }

    if (vm_conf.h_skip > 0)
        printf("Sample sel: %u/%u\n", (vm_conf.h_sample_sel+1), (vm_conf.h_skip+1));

    tune_adc = tvp_phase;
    tvp_set_hpll_phase(tvp_phase);

    if (update_sc)
        update_sc_config();
}

#include "neo_tune_io.h"

static void phase_status(void)
{
    static const char *const labels[] = {
        "Not checked", "Checking phase", "Local peak", "Phase offset?",
        "Low detail", "Image moving", "Inconclusive", "Phase: N/A", "Check H. rate", "Limited (2x)"
    };
    static const char *const reports[] = {
        [NT_APPLY]="Phase set OK", [NT_KEEP]="Phase kept", [NT_MOVING]="measures",
        [NT_WEAK]="Low detail", [NT_TIMEOUT]="Timeout", [NT_ADC]="Check ADC",
        [NT_RATE]="Check H. rate", [NT_UNSURE]="Phase uncertain"
    };
    if (!neogeo_meter_visible || menu_active || !cm.sync_active) return;
    char phase[OSD_CHAR_COLS+1];
    sniprintf(phase,sizeof(phase),"Phase %02u/31",(unsigned)vmode_in.sampler_phase);
    // Wrap the 17-character message. Row 1 still identifies the input.
    if (tune_report==NT_MOVING) {
        strncpy((char*)osd->osd_array.data[0][0],phase,OSD_CHAR_COLS);
        strncpy((char*)osd->osd_array.data[1][1],"Unstable",OSD_CHAR_COLS);
    } else {
        strncpy((char*)osd->osd_array.data[1][1],phase,OSD_CHAR_COLS);
    }
    strncpy((char*)osd->osd_array.data[2][1],tune_report ? reports[tune_report] : labels[phase_state],OSD_CHAR_COLS);
}

static void phase_reset(void)
{
    tune_report=0;
    phase_stop(PC_IDLE);
}

// Phase 16 can also be the result of a successful calibration.
// Store the connector and the value in the profile, never write at startup.
static uint8_t phase_token(void)
{
    return 0x80 | (cm.avinput==AV3_RGBs ? 0x40 : 0) |
           (video_modes_plm[cm.id].sampler_phase & 31);
}

void phase_scan_confirmed(void)
{
    phase_confirmed();
    phase_hint=PH_SCAN;
}

void phase_confirmed(void)
{
    extern const int num_video_modes_plm;
    if (cm.sync_active && cm.id>=0 && cm.id<num_video_modes_plm &&
        (cm.avinput==AV1_RGBs || cm.avinput==AV3_RGBs))
        phase_marks[cm.id]=phase_token();
}

// The OSD reuses the first half of rows 16..20 below a separate line
// split. Its origin is in scaled font pixels. Keep the status panel
// at its original size and clear the split before handing RAM to menus.
static void show_reminder(void)
{
    static const char lines[5][OSD_CHAR_COLS+1] = {
        "    WARNING:",
        "   PLEASE USE",
        "  NEO AUTO TUNE",
        "TO ADJUST PHASE!",
        " PRESS 0 TO OPEN"
    };
    unsigned w=vmode_out.timings.h_active, h=vmode_out.timings.v_active;
    unsigned sy=0, sx=0;
    // Alert cells are 12, 24 or 48 output pixels. Keep the 240p and
    // Line2x layouts proportional and the normal info bubble unchanged.
    while (sy<2 && (208u<<(sy+1))<=h) ++sy;
    while (sx<2 && (228u<<(sx+1))<=w && sx<sy+(w>2*h)) ++sx;
    // Place the 136 x 48 panel about the active image center. dx/dy
    // are twice the pixel scale. The horizontal product adds one pixel.
    unsigned dx=3u<<sx, dy=3u<<sy;
    if (w<72*dx || h<52*dy) {
        osd->alert=0;
        return;
    }
    unsigned left=(w-2+dx/2)/dx-64;
    unsigned top=(h+dy/2)/dy-20;
    unsigned y=((top-4)*dy+1)/2;
    // The top eight rows need 72 lines at 1x. Lift the status block
    // only on short outputs so both messages remain legible.
    if (y<100) osd->osd_config.y_offset=1;
    if (y<76) {
        top=4+(152+dy-1)/dy;
        y=((top-4)*dy+1)/2;
    }
    unsigned split=(y-1)>>3;
    if (left>255 || top>255 || split>255) {
        osd->alert=0;
        return;
    }
    for (unsigned i=0;i<5;++i)
        memcpy((char*)osd->osd_array.data[16+i][0],lines[i],OSD_CHAR_COLS);
    // The first warning glyph lives at character row 16 (pixel 128).
    osd->alert=(1u<<31)|(split<<20)|(sy<<18)|(sx<<16)|
               (((top-128u)&255u)<<8)|left;
}

static void reminder_tick(void)
{
    if (!reminder_active) return;
    int visible=cm.sync_active && !menu_active && !diag_menu_active() &&
        neogeo_meter_visible && osd->osd_config.status_black;
    uint32_t now=alt_timestamp();
    if (visible && phase_state==PC_TRY && neo_tune_locked() &&
        (uint32_t)(now-reminder_start)<3u*TIMER_0_FREQ) {
        // The short setting applies to the upper status only.
        if (!ts.osd_status_timeout && (uint32_t)(now-acquisition_start)>=2u*TIMER_0_FREQ &&
            osd->osd_sec_enable[0].mask) {
            osd->osd_sec_enable[0].mask=0;
            osd->osd_sec_enable[1].mask=0;
        }
        return;
    }
    reminder_active=0;
    osd->alert=0;
    if (visible) osd->osd_config.y_offset=3;
    osd->osd_config.status_timeout=ts.osd_status_timeout;
    if (visible && !ts.osd_status_timeout) {
        osd->osd_sec_enable[0].mask=0;
        osd->osd_sec_enable[1].mask=0;
    }
}

static void phase_start_status(void)
{
    if (!menu_active && !diag_menu_active() && ts.osd_enable && ts.osd_status_timeout!=3) {
        phase_hint=PH_NONE;
        phase_begin();
        acquisition_start=alt_timestamp();
        phase_status();
    }
}

// One advisory per power cycle, only after seven valid captures. A default
// phase alone is not evidence that the source would benefit from tuning.
static void phase_advise(void)
{
    if (reminder_seen || !ts.osd_enable || ts.osd_status_timeout==3 ||
        !neo_tune_locked() || vmode_in.sampler_phase!=DEF_PHASE ||
        phase_marks[cm.id]==phase_token())
        return;
    reminder_seen=reminder_active=1;
    reminder_start=alt_timestamp();
    show_reminder();
    if (!ts.osd_status_timeout) {
        osd->osd_config.status_timeout=1;
        osd->osd_config.status_refresh=1;
    }
}

static void phase_status_tick(void)
{
    unsigned prior=phase_state;
    if (prior==PC_IDLE) return;
    if (!cm.sync_active || menu_active || diag_menu_active() || !neogeo_meter_visible ||
        (prior!=PC_NA && phase_initial!=vmode_in.sampler_phase))
        phase_reset();
    else
        phase_poll(0);
    // Watch Wide Sync from the first armed frame through the last read.
    // Wait out initial PLL settling. A later relock cannot rescue mixed data.
    if (prior==PC_BUSY && (tune_wait || phase_step) && (sys_ctrl & NG_WIDE_SYNC) &&
        (phase_state==PC_BUSY || phase_state==PC_TRY || phase_state==PC_OK ||
         phase_state==PC_RATE || phase_state==PC_LIMITED)) {
        const fe_status_reg fe = {.data=sc->fe_status.data};
        if (!fe.wide_lock || fe.wide_recovered) phase_stop(PC_UNSURE);
    }
    if (phase_state!=prior) {
        if (prior==PC_BUSY && phase_state==PC_TRY) phase_advise();
        // Keep the result when MENU dismisses the bubble. An interrupted
        // measurement must not revive an older result in Signal Check.
        if (phase_state!=PC_IDLE) {
            static const phase_hint_t hints[] = {
                [PC_OK]=PH_LOCAL, [PC_LIMITED]=PH_LIMITED, [PC_TRY]=PH_TRY,
                [PC_WEAK]=PH_WEAK, [PC_MOVING]=PH_MOVING, [PC_UNSURE]=PH_UNSURE,
                [PC_RATE]=PH_RATE, [PC_NA]=PH_NONE
            };
            phase_hint=hints[phase_state];
        }
        phase_status();
    }
}

uint8_t active_sd_slot;

int remember_save(uint8_t encoded)
{
    uint8_t old=ts.last_saved;
    if (old==encoded && encoded>=128) return 0;
    ts.last_saved=encoded;
    int err=save_boot_settings();
    if (err) ts.last_saved=old;
    return err;
}

// A rejected last save falls back to the global slot, then the defaults.
static void boot_profile(void)
{
    uint8_t fallback=input_profiles[AV_TESTPAT];
    if (fallback>MAX_PROFILE) fallback=0;
    profile_sel=fallback;
    uint8_t chosen=ts.boot_last==1 ? ts.last_saved : 0;
    if (chosen>=128 && chosen<=128+MAX_SD_PROFILE) {
        sd_profile_sel_menu=chosen-128;
        if (!load_profile_sd()) return;
        set_default_profile(0);
    } else if (chosen && chosen<=MAX_PROFILE+1) {
        if (!read_userdata(chosen-1,0)) {
            profile_sel=chosen-1;
            return;
        }
        set_default_profile(0);
    }
    if (read_userdata(fallback,0)) set_default_profile(0);
}

int load_profile() {
    int retval;

    retval = read_userdata(profile_sel_menu, 0);
    if (retval == NEOGEO_USERDATA_RESERVED) {
        set_func_ret_msg("Boot config");
        return 1;
    }
    if (retval == NEOGEO_USERDATA_STOCK112) {
        set_func_ret_msg("1.12 not loaded");
        return 1;
    }
    if (retval == 0) {
        profile_sel = profile_sel_menu;
        active_sd_slot = 0;

        // Change the input if the new profile demands it.
        if (input_supported(tc.link_av))
            target_input = tc.link_av;

        // Update profile link (also prevents the change of input from inducing a profile load).
        input_profiles[ts.profile_link ? target_input : AV_TESTPAT] = profile_sel;
        write_userdata(INIT_CONFIG_SLOT);
    }

    return retval;
}

int save_profile() {
    int retval;

    retval = write_userdata(profile_sel_menu);
    if (retval == NEOGEO_USERDATA_STOCK112) {
        set_func_ret_msg("1.12 slot kept");
        return 1;
    }
    if (retval == 0) {
        profile_sel = profile_sel_menu;
        active_sd_slot = 0;

        input_profiles[ts.profile_link ? cm.avinput : AV_TESTPAT] = profile_sel;
        retval=remember_save(profile_sel+1);
        if (retval) {
            set_func_ret_msg("Boot not saved");
            return 1;
        }
    }

    return retval;
}

void set_default_settings() {
    memcpy(&ts, &ts_default, sizeof(settings_t));
    set_default_keymap();
}

void set_default_c_shmask() {
    memset(&c_shmask, 0, sizeof(c_shmask));
    strncpy(c_shmask.name, "Custom: <none>", 20);
}

// Initialize hardware
int init_hw()
{
    alt_u32 chiprev;

    // Reset hardware
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, AV_RESET_N|LCD_BL);
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, 0x0000);
    sc->hv_in_config.data = 0x00000000;
    sc->hv_in_config2.data = 0x00000000;
    sc->hv_in_config3.data = 0x00000000;
    usleep(10000);

    // unreset hw
    sys_ctrl = AV_RESET_N|LCD_BL|SD_SPI_SS_N|LCD_CS_N|REMOTE_EVENT;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);

    // Reload initial PLL config (needed after jtagm_reset_req if config has changed).
    // Note that test pattern gets restored only if pclk was active before jtagm_reset_req assertion.
    pll_reconfigure(1, TVP_EXTCLK_HZ, 0);

    //wait >500ms for SD card interface to be stable
    //over 200ms and LCD may be buggy?
    usleep(200000);

    // IT6613 officially supports only 100kHz, but 400kHz seems to work
    I2C_init(I2CA_BASE,ALT_CPU_FREQ,400000);
    //I2C_init(I2C_OPENCORES_1_BASE,ALT_CPU_FREQ,400000);

    /* Initialize the character display */
    lcd_init();

    if (!ths_init()) {
        printf("Error: could not read from THS7353\n");
        return -2;
    }

    /* check if TVP is found */
    chiprev = tvp_readreg(TVP_CHIPREV);
    //printf("chiprev %d\n", chiprev);

    if (chiprev == 0xff) {
        printf("Error: could not read from TVP7002\n");
        return -3;
    }

    tvp_init();

    chiprev = HDMITX_ReadI2C_Byte(IT_DEVICEID);

    if (chiprev != 0x13) {
        printf("Error: could not read from IT6613\n");
        return -4;
    }

    InitIT6613();

    if (pcm1862_init()) {
        printf("PCM1862 found\n");
        pcm1862_active = 1;
    }

    /*if (init_flash() != 0) {
        printf("Error: could not find flash\n");
        return -1;
    }*/

    // Set defaults
    set_default_profile(1);
    set_default_c_shmask();
    set_default_settings();

    // Init menu
    init_menu();

    // Load initconfig and profile
    if (read_userdata(INIT_CONFIG_SLOT, 0)) {
        set_default_settings();
        memset(input_profiles,0,sizeof(input_profiles));
    }
    if (ts.boot_last>1) ts.boot_last=0;
    if (ts.delta_saver>1) ts.delta_saver=1;
    boot_profile();
    applied_tolerance = tc.linelen_tol;
    tvp_set_linelen_tol(applied_tolerance);
    tvp_set_hpllcoast(tc.pre_coast, tc.post_coast);

    update_settings(1);

    // Setup test pattern
    get_vmode(VMODE_480p, &vmode_in, &vmode_out, &vm_conf);
    update_sc_config();

    // init always in HDMI mode (fixes yellow screen bug)
    TX_enable(TX_HDMI_RGB);
    cm.cc.tx_mode = TX_HDMI_RGB; // record the real temporary TX mode before applying the profile

    // Setup remote keymap
    if (!(IORD_ALTERA_AVALON_PIO_DATA(PIO_1_BASE) & PB1_BIT))
        setup_rc();

    return 0;
}

void print_vm_stats() {
    int row = 0;
    neogeo_meter_visible = 0;

    if (!menu_active) {
        osd->osd_config.status_black = 0;
        memset((void*)osd->osd_array.data, 0, sizeof(osd_char_array));
        if (!active_sd_slot) read_userdata(profile_sel, 1);

        sniprintf((char*)osd->osd_array.data[row][0], OSD_CHAR_COLS, "Mode preset:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%s", vmode_out.name);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "Refresh rate:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%u.%.2uHz", vmode_out.timings.v_hz_x100/100, vmode_out.timings.v_hz_x100%100);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "H/V synclen:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%-5u %-5u", vmode_out.timings.h_synclen, vmode_out.timings.v_synclen);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "H/V backporch:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%-5u %-5u", vmode_out.timings.h_backporch, vmode_out.timings.v_backporch);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "H/V active:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%-5u %-5u", vmode_out.timings.h_active, vmode_out.timings.v_active);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "H/V total:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%-5u %-5u", vmode_out.timings.h_total, vmode_out.timings.v_total);
        row++;

        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "Profile:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, active_sd_slot ? "SD %u: %s" : "%u: %s", active_sd_slot ? active_sd_slot-1 : profile_sel, active_sd_slot ? cur_profile_name : (target_profile_name[0] == 0) ? "<empty>" : target_profile_name);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "FW:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, "%u.%.2u" FW_SUFFIX, FW_VER_MAJOR, FW_VER_MINOR);
        sniprintf((char*)osd->osd_array.data[++row][0], OSD_CHAR_COLS, "FW date:");
        sniprintf((char*)osd->osd_array.data[row][1], OSD_CHAR_COLS, __DATE__);

        osd->osd_config.status_refresh = 1;
        osd->osd_row_color.mask = 0;
        osd->osd_sec_enable[0].mask = (1<<(row+1))-1;
        osd->osd_sec_enable[1].mask = (1<<(row+1))-1;
    }
}

void invalidate_loaded_arrays() {
    shmask_loaded_array = -1;
}

void update_settings(int init_setup) {
    if (init_setup || (ts.osd_enable != cs.osd_enable) || (ts.osd_status_timeout != cs.osd_status_timeout) || (ts.osd_highlight_color != cs.osd_highlight_color)) {
        osd->osd_config.enable = !!ts.osd_enable;
        osd->osd_config.status_timeout = ts.osd_status_timeout;
        osd->osd_config.highlight_color = 2+ts.osd_highlight_color;
        refresh_osd();
    }
    if (init_setup) {
        target_input = (ts.def_input == AV_LAST) ? last_input : ts.def_input;
        if (!input_supported(target_input))
            target_input = AV1_RGBs;
    }

    memcpy(&cs, &ts, sizeof(settings_t));
}

// One sample per loop, alternating L/R. Keep the two channels independent.
// Step thresholds are for the uncalibrated auxiliary input, before HDMI.
static void stereo_tick(void)
{
    static uint8_t level[2],peak[2],hold[2],valid,failed;
    if (tc.stereo_meter!=1 || !pcm1862_active || !cm.sync_active ||
        !ts.osd_enable || menu_active || diag_menu_active() ||
        input_port(cm.avinput)!=1 || input_interlaced || (sys_ctrl&NT_ENABLE)) {
        if (valid) osd->vu=0;
        pcm_monitor_stop();
        valid=failed=0;
        for (int i=0;i<2;i++) level[i]=peak[i]=hold[i]=0;
        return;
    }
    if (failed) return;
    int sample;
    int channel=pcm_monitor_read(&sample);
    if (channel<0) {
        pcm_monitor_stop();
        osd->vu=0;
        failed=1;
        return;
    }
    if (!channel) return;
    unsigned i=channel-1;
    unsigned magnitude=sample<0 ? -sample : sample;
    static const uint16_t thresholds[15]={64,96,144,216,324,486,729,1094,
        1641,2462,3693,5540,8310,12465,18700};
    unsigned bars=0;
    while (bars<15 && magnitude>=thresholds[bars]) ++bars;
    if (bars>=level[i]) level[i]=bars;
    else --level[i];
    if (bars>=peak[i]) {
        peak[i]=bars;
        hold[i]=12;
    } else if (hold[i]) --hold[i];
    else --peak[i];
    valid|=1u<<i;
    if (valid!=3) return;
    unsigned width=vmode_out.timings.h_active, height=vmode_out.timings.v_active;
    unsigned sx=width>=1280 ? 2 : width>=608 ? 1 : 0;
    unsigned sy=height>=896 ? 2 : height>=400 ? 1 : 0;
    if (width<160 || height<64) { osd->vu=0; return; }
    osd->vu=(1u<<31)|(sy<<29)|(sx<<27)|(((width>>sx)-68u)<<16)|
        (peak[1]<<12)|(level[1]<<8)|(peak[0]<<4)|level[0];
}

int main(int argc, char **argv, char **envp)
{
    ths_input_t target_ths = 0;
    pcm_input_t target_pcm = 0;

    status_t status;

    alt_timestamp_type start_ts;
    alt_timestamp_type auto_input_timestamp = 0;
    alt_u8 auto_input_changed = 0;
    alt_u8 auto_input_ctr = 0;
    alt_u8 auto_input_current_ctr = AUTO_CURRENT_MAX_COUNT;
    alt_u8 auto_input_keep_current = 0;

    int init_stat, man_input_change;

    // Start system timer
    alt_timestamp_start();

    // Write-protect flash
    flash_write_protect(&flashctrl_dev, 1);

    init_stat = init_hw();

    if (init_stat >= 0) {
        printf("### DIY VIDEO DIGITIZER / SCANCONVERTER INIT OK ###\n\n");
        sniprintf(row1, LCD_ROW_LEN+1, "OSSC fw. %u.%.2u" FW_SUFFIX, FW_VER_MAJOR, FW_VER_MINOR);
#ifndef DEBUG
        // Nic034 / Delta Island. OSSC base firmware by marqs.
        memcpy(row2, LCD_SIGNATURE, LCD_ROW_LEN);
        row2[LCD_ROW_LEN] = 0;
#else
        strncpy(row2, "** DEBUG BUILD *", LCD_ROW_LEN+1);
#endif
        ui_disp_status(1);
        usleep(500000);
    } else {
        sniprintf(row1, LCD_ROW_LEN+1, "Init error  %d", init_stat);
        strncpy(row2, "", LCD_ROW_LEN+1);
        ui_disp_status(1);
        while (1) {}
    }

    // Mainloop
    while(1) {
        start_ts = alt_timestamp();

        // Auto input switching
        if ((cs.auto_input != AUTO_OFF) && (cm.avinput != AV_TESTPAT) && !cm.sync_active && !menu_active
            && (alt_timestamp() >= auto_input_timestamp + 300 * (alt_timestamp_freq() >> 10)) && (auto_input_ctr < AUTO_MAX_COUNT)) {

            // Keep switching on the same physical input when set to Current input or a short time after losing sync.
            auto_input_keep_current = (cs.auto_input == AUTO_CURRENT_INPUT || auto_input_current_ctr < AUTO_CURRENT_MAX_COUNT);

            if (!auto_input_keep_current)
                target_input = next_source(cm.avinput);

            auto_input_ctr++;

            if (auto_input_current_ctr < AUTO_CURRENT_MAX_COUNT)
                auto_input_current_ctr++;

            // For input linked profile loading below
            auto_input_changed = 1;

            // set auto_input_timestamp
            auto_input_timestamp = alt_timestamp();
        }

        read_controls();
        man_input_change = parse_control();

        if (menu_active)
            display_menu(0);

        avinput_t requested_input = neogeo_take_input_request();
        if (requested_input != AV_LAST) {
            target_input = requested_input;
            man_input_change = 1;
        }

        // Reject unsupported saved/remote input IDs before indexing profile tables.
        if (!input_supported(target_input))
            target_input = AV1_RGBs;

        // Only auto load profile when input is manually changed or when sync is active after automatic switch.
        if ((target_input != cm.avinput && man_input_change) || (auto_input_changed && cm.sync_active))  {
            // The input changed, so load the appropriate profile if
            // input->profile link is enabled
            if (cs.profile_link && input_profiles[target_input]<=MAX_PROFILE &&
                (active_sd_slot || profile_sel != input_profiles[target_input]) &&
                !read_userdata(input_profiles[target_input], 0)) {
                profile_sel = input_profiles[target_input];
                active_sd_slot=0;
            }

            auto_input_changed = 0;
        }

        if (target_input != cm.avinput ||
            (target_input == AV3_RGBs && tc.av3_alt_rgb != cm.cc.av3_alt_rgb)) {
            const int component = component_input(target_input);
            const video_format format = component ? FORMAT_YPbPr :
                target_input == AV2_RGsB ? FORMAT_RGsB : FORMAT_RGBS;
            // Match the 1.22 analog switches, including alternate AV3 RGB cabling.
            unsigned port = input_port(target_input);
            if (target_input == AV3_RGBs && (tc.av3_alt_rgb==1 || tc.av3_alt_rgb==2))
                port = tc.av3_alt_rgb;
            target_tvp_sync = target_input == AV1_RGBs ? TVP_SOG2 :
                              target_input == AV3_RGBs ? TVP_CS_A :
                              port == 3 ? TVP_SOG3 : TVP_SOG1;
            target_tvp = port == 3 ? TVP_INPUT3 : TVP_INPUT1;
            target_ths = port == 1 ? THS_INPUT_B : port == 2 ? THS_INPUT_A : THS_STANDBY;
            target_pcm = port == 1 ? PCM_INPUT4 : port == 2 ? PCM_INPUT3 : PCM_INPUT2;

            printf("### SWITCH MODE TO %s ###\n", avinput_str[target_input]);

            neogeo_reset_mask_ab();
            cm.avinput = target_input;
            phase_hint=PH_NONE;
            phase_reset();
            cm.sync_active = 0;
            show_no_signal();
            acquisition = (ng_acquisition_t){0};
            sys_ctrl &= ~NG_SYNC_MASK;
            IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
            last_input = target_input;
            ths_source_sel(target_ths, (cm.cc.video_lpf > 1) ? (VIDEO_LPF_MAX-cm.cc.video_lpf) : THS_LPF_BYPASS);
            tvp_powerdown();
            DisableAudioOutput();
            if (pcm1862_active && !pcm_monitor_stop())
                pcm_source_sel(target_pcm);
            tvp_source_sel(target_tvp, target_tvp_sync, format);
            cm.clkcnt = 0; //TODO: proper invalidate
            sys_ctrl &= ~VSYNC_I_TYPE; /* Separate VS is unused on RGBS and sync-on-green. */
            IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
            strncpy(row1, avinput_str[cm.avinput], LCD_ROW_LEN+1);
            input_interlaced = false;
            strncpy(row2, "    NO SYNC", LCD_ROW_LEN+1);
            ui_disp_status(1);
            if (man_input_change) {
                // record last input if it was selected manually
                if (cs.def_input == AV_LAST)
                    write_userdata(INIT_CONFIG_SLOT);
                // Set auto_input_timestamp when input is manually changed
                auto_input_ctr = 0;
                auto_input_timestamp = alt_timestamp();
            }
            // Avoid detection of initial vsync pulses after auto mode switch
            if (auto_input_changed)
                usleep(120000);
        }

        // Check here to enable regardless of input
        if (tc.tx_mode != cm.cc.tx_mode ||
            (tc.tx_mode == TX_HDMI_YCBCR444 && tc.hdmi_ycbcr_cs != cm.cc.hdmi_ycbcr_cs)) {
            const bool mode_changed = tc.tx_mode != cm.cc.tx_mode;
            HDMITX_SetAVIInfoFrame(vmode_out.vic, F_MODE_RGB444, 0, 0, 0, 0);
            TX_enable(tc.tx_mode);
            cm.cc.tx_mode = tc.tx_mode;
            cm.cc.hdmi_ycbcr_cs = tc.hdmi_ycbcr_cs;
            if (mode_changed) cm.clkcnt = 0; //TODO: proper invalidate
        }
        if (tc.tx_mode != TX_DVI) {
            if ((tc.hdmi_itc != cm.cc.hdmi_itc) || (tc.hdmi_ar != cm.cc.hdmi_ar)) {
                //EnableAVIInfoFrame(FALSE, NULL);
                printf("setting ITC to %d\nsetting Aspect-Ratio to %d\n", tc.hdmi_itc, tc.hdmi_ar);
                HDMITX_SetAVIInfoFrame(vmode_out.vic, (tc.tx_mode == TX_HDMI_RGB) ? F_MODE_RGB444 : F_MODE_YUV444,
                                       tc.hdmi_ar, hdmi_output_bt709(tc.tx_mode),
                                       tc.hdmi_itc, vm_conf.hdmitx_pixr_ifr);
                cm.cc.hdmi_itc = tc.hdmi_itc;
                cm.cc.hdmi_ar = tc.hdmi_ar;
            }
        }
        if (tc.av3_alt_rgb != cm.cc.av3_alt_rgb) {
            printf("Changing AV3 RGB source\n");
            cm.cc.av3_alt_rgb = tc.av3_alt_rgb;
        }

        update_settings(0);

        if (cm.avinput != AV_TESTPAT) {
            uint32_t wide_sync = 0;
            if ((tc.ng_wide_sync == NG_WIDE_264 || tc.ng_wide_sync == NG_WIDE_312) &&
                (cm.avinput == AV1_RGBs || cm.avinput == AV3_RGBs)) {
                wide_sync = NG_WIDE_SYNC;
                if (tc.ng_wide_sync == NG_WIDE_312) wide_sync |= NG_WIDE_PAL;
                if (tc.ng_sync_policy == NG_SLOW) wide_sync |= NG_SLOW_LOCK;
            }
            if ((sys_ctrl & NG_SYNC_MASK) != wide_sync) {
                sys_ctrl = (sys_ctrl & ~NG_SYNC_MASK) | wide_sync;
                IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
            }
            status = get_status(target_tvp_sync);
            diag_sample_input();

            switch (status) {
            case ACTIVITY_CHANGE:
                if (cm.sync_active) {
                    printf("Sync up\n");
                    tvp_powerup();
                    sys_ctrl |= VIDGEN_OFF;
                    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
                    program_mode();
                    SetupAudio(cm.cc.tx_mode);
                } else {
                    phase_reset();
                    phase_hint=PH_NONE;
                    printf("Sync lost\n");
                    cm.clkcnt = 0; //TODO: proper invalidate
                    show_no_signal();
                    tvp_powerdown();
                    //ths_source_sel(THS_STANDBY, 0);
                    strncpy(row1, avinput_str[cm.avinput], LCD_ROW_LEN+1);
                    strncpy(row2, input_interlaced ? "Progressive only" : "    NO SYNC", LCD_ROW_LEN+1);
                    ui_disp_status(1);
                    refresh_rgb_menu();
                    // Set auto_input_timestamp
                    auto_input_timestamp = alt_timestamp();
                    auto_input_ctr = 0;
                    auto_input_current_ctr = 0;
                }
                break;
            case MODE_CHANGE:
                if (cm.sync_active) {
                    printf("Mode change\n");
                    program_mode();
                }
                break;
            case SC_CONFIG_CHANGE:
                if (cm.sync_active) {
                    printf("Scanconverter config change\n");
                    update_sc_config();
                }
                break;
            default:
                break;
            }
        }

        refresh_hdr(tc.tx_mode);
        phase_status_tick();
        reminder_tick();
        stereo_tick();
        neogeo_update_rgb_meter();
        // The no-signal/test-pattern saver is independent of the menu OSD.
        // Any physical button or remote event restarts the full 60 s delay.
        const uint32_t saver_word = neo_screensaver_step(&delta_saver_state,
            alt_timestamp(), alt_timestamp_freq(),
            vmode_out.timings.h_active, vmode_out.timings.v_active,
            ts.delta_saver && !menu_active && !diag_menu_active() &&
                (cm.avinput == AV_TESTPAT || !cm.sync_active),
            remote_code || btn_code);
        if (saver_word != delta_saver_word) {
            osd->saver = saver_word;
            delta_saver_word = saver_word;
        }
        if (!menu_active && !diag_menu_active() && !input_interlaced &&
            input_supported(cm.avinput))
            lcd_idle_tick(cm.sync_active);
        while (alt_timestamp() < start_ts + MAINLOOP_INTERVAL_US*(TIMER_0_FREQ/1000000)) {}

        // restart timer if past half-range
        if (!reminder_active && tune_timer_restart(start_ts) && !SPI_Timer_Status()) {
            alt_timestamp_start();
            SPI_Timer_Off();
            if (delta_saver_state.armed) {
                delta_saver_state.idle_since -= start_ts;
                delta_saver_state.moved_at -= start_ts;
            }
            if (auto_input_timestamp > start_ts)
                auto_input_timestamp -= start_ts;
            else
                auto_input_timestamp = 0;
            //printf("Timer restart\n");
        }
    }

    return 0;
}
