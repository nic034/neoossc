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

#ifndef AV_CONTROLLER_H_
#define AV_CONTROLLER_H_

#include "avconfig.h"
#include "sysconfig.h"
#include "sc_config_regs.h"
#include "osd_generator_regs.h"
#include "pll_reconfig_regs.h"

// sys_ctrl bits
#define NG_WIDE_PAL                 (1u<<16)
#define NG_SLOW_LOCK                (1u<<17)
#define NG_SYNC_MASK                (NG_WIDE_SYNC | NG_WIDE_PAL | NG_SLOW_LOCK)
#define NG_WIDE_SYNC                (1<<11)
#define VSYNC_I_TYPE                (1<<10)
#define PLL_BYPASS                  (1<<9)
#define REMOTE_EVENT                (1<<8)
#define SD_SPI_SS_N                 (1<<7)
#define LCD_CS_N                    (1<<6)
#define LCD_RS                      (1<<5)
#define LCD_BL                      (1<<4)
#define LCD_BL_TIMEOUT_OFFS         2
#define VIDGEN_OFF                  (1<<1)
#define AV_RESET_N                  (1<<0)


#define HDMITX_MODE_MASK            0x00040000
#define PLL_ACTIVECLK_MASK          0x00080000
#define VSYNC_FLAG_MASK             0x00100000

#define AUTO_OFF                    0
#define AUTO_CURRENT_INPUT          1
#define AUTO_MAX_COUNT              100
#define AUTO_CURRENT_MAX_COUNT      6

#define PLL_CONFIG_VG               0

// In reverse order of importance
typedef enum {
    NO_CHANGE           = 0,
    SC_CONFIG_CHANGE    = 1,
    MODE_CHANGE         = 2,
    TX_MODE_CHANGE      = 3,
    ACTIVITY_CHANGE     = 4
} status_t;

typedef enum {
    TX_HDMI_RGB         = 0,
    TX_HDMI_YCBCR444    = 1,
    TX_DVI              = 2
} tx_mode_t;

typedef struct {
    alt_u32 data[5];
} pll_config_t;

//TODO: transform binary values into flags
typedef struct {
    alt_u32 totlines;
    alt_u32 pcnt_field;
    alt_u32 hsync_width;
    alt_u32 clkcnt;
    alt_u8 progressive;
    alt_8 id;
    alt_u8 sync_active;
    alt_u8 hdmitx_pclk_level;
    alt_u32 pclk_o_hz;
    avinput_t avinput;
    // Current configuration
    avconfig_t cc;
} avmode_t;

typedef struct {
    uint8_t profile_link;
    avinput_t def_input;
    uint8_t auto_input;
    uint8_t auto_av1_ypbpr;
    uint8_t auto_av2_ypbpr;
    uint8_t auto_av3_ypbpr;
    uint8_t lcd_bl_timeout;
    uint8_t osd_enable;
    uint8_t osd_status_timeout;
    uint8_t osd_highlight_color;
    uint8_t phase_hotkey_enable;
    uint8_t boot_last;
    uint8_t last_saved;  // 0 = unknown, 1..15 = internal, 128..227 = SD
    uint8_t delta_saver;
} settings_t;

extern uint8_t active_sd_slot; // one based, zero for internal profiles
extern uint8_t phase_marks[];
void phase_confirmed(void);
int remember_save(uint8_t encoded);

typedef struct {
    uint8_t iv_x;
    uint8_t iv_y;
    uint16_t v[16][16];
} shmask_data_arr;

typedef struct {
    char name[20];
    shmask_data_arr arr;
} c_shmask_t;

void ui_disp_menu(alt_u8 osd_mode);
void ui_disp_status(alt_u8 refresh_osd_timer);

// Evidence from this acquisition only. A saved phase is not a new scan.
typedef enum { PH_NONE, PH_LIMITED, PH_LOCAL, PH_TRY, PH_SCAN, PH_WEAK,
               PH_MOVING, PH_UNSURE, PH_RATE } phase_hint_t;
phase_hint_t neo_phase_hint(void);
void phase_scan_confirmed(void);
int neo_tune_begin(void);
int neo_tune_locked(void);
int neo_tune_poll(int cancel, unsigned *progress, unsigned *phase);
void set_sampler_phase(uint8_t sampler_phase, uint8_t update_sc);

void set_default_c_shmask();

void print_vm_stats();

void update_sc_config();
int neogeo_frame_grid_toggle(void);
int neogeo_frame_grid_enabled(void);
void refresh_framing(void);
int neogeo_toggle_mask_ab(void);
void neogeo_reset_mask_ab(void);

void invalidate_loaded_arrays();
void update_settings(int init_setup);

#endif
