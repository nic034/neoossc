// SPDX-License-Identifier: GPL-3.0-or-later
// Host fixture: the runner inserts the production get_status() below.
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sync_transition.h"
#include "sync_acquisition.h"
#define NG_WIDE_SYNC (1u<<11)
static unsigned sys_ctrl;
static bool input_interlaced;
static ng_acquisition_t acquisition;
static uint8_t applied_tolerance;
static unsigned time_now, writes, reg_3d;

typedef unsigned long alt_u32;
typedef unsigned char alt_u8;
typedef unsigned long alt_timestamp_type;
typedef int tvp_sync_input_t;
typedef struct { unsigned value; } color_setup_t;
typedef struct {
    unsigned mode_cfg;
    uint8_t ng_wide_sync, ng_sync_policy, ng_genlock, pm_240p, ng_l3_generic;
    unsigned sl_mode;
    unsigned ng_gamma, ng_levels, ng_soften;
    unsigned sync_vth, linelen_tol, vsync_thold, pre_coast, post_coast;
    unsigned video_lpf, sync_lpf, stc_lpf, alc_h_filter, alc_v_filter;
    color_setup_t col;
    unsigned full_vs_bypass, audio_dw_sampl, audio_swap_lr, audio_gain, audio_mono, tx_mode;
    unsigned ypbpr_cs;
} avconfig_t;
typedef struct {
    alt_u32 totlines, clkcnt, pcnt_field;
    alt_u8 progressive, sync_active, hsync_width;
    unsigned avinput;
    avconfig_t cc;
} avmode_t;
typedef union {
    unsigned long data;
    struct {
        unsigned long vtotal : 11;
        unsigned long interlace_flag : 1;
        unsigned long sync_active : 1;
        unsigned long wide_lock : 1;
        unsigned long wide_recovered : 1;
    };
} fe_status_reg;
typedef union {
    unsigned long data;
    struct {
        unsigned long pcnt_field : 20;
        unsigned long hsync_width : 8;
    };
} fe_status2_reg;
typedef struct { fe_status_reg fe_status; fe_status2_reg fe_status2; } sc_type;
typedef enum {
    NO_CHANGE = 0, SC_CONFIG_CHANGE = 1, MODE_CHANGE = 2,
    TX_MODE_CHANGE = 3, ACTIVITY_CHANGE = 4
} status_t;

static sc_type sc_mem;
static sc_type *sc = &sc_mem;
static avmode_t cm;
static avconfig_t tc;
static sync_ip_guard_t sync_ip_guard;
static alt_u8 update_cur_vm, pcm1862_active;

#define MIN_LINES_PROGRESSIVE 200
#define MIN_LINES_INTERLACED 400
#define STATUS_TIMEOUT_US 25000
#define TIMER_0_FREQ 1000000
#define PCNT_TOLERANCE 50
#define HSYNC_WIDTH_TOLERANCE 8
#define PIO_1_BASE 0
#define VSYNC_FLAG_MASK 1
#define IORD_ALTERA_AVALON_PIO_DATA(...) (VSYNC_FLAG_MASK)
#define AUDIO_GAIN_0DB 0

#define tvp_set_sog_thold(...) ((void)0)
#define tvp_set_linelen_tol(v) (writes++, reg_3d=(v))
#define tvp_set_ssthold(...) ((void)0)
#define tvp_set_hpllcoast(...) ((void)0)
#define set_lpf(...) ((void)0)
#define tvp_set_sync_lpf(...) ((void)0)
#define tvp_set_clp_lpf(...) ((void)0)
#define tvp_set_alcfilt(...) ((void)0)
#define tvp_set_gain_offset(...) ((void)0)
#define tvp_set_full_vs_bypass(...) ((void)0)
#define SetupAudio(...) ((void)0)
#define pcm_set_gain(...) ((void)0)
#define DisableAudioOutput(...) ((void)0)
#define pcm_set_stereo_mode(...) ((void)0)
#define component_input(...) (false)
#define component_matrix(...) ((void)0)

static alt_timestamp_type alt_timestamp(void) { return time_now; }
static int check_linecnt(alt_u8 progressive, alt_u32 totlines)
{
    return progressive ? totlines >= MIN_LINES_PROGRESSIVE : totlines >= MIN_LINES_INTERLACED;
}

/* INSERT_PRODUCTION_GET_STATUS */

static void set_frontend(unsigned lines, unsigned progressive, unsigned active)
{
    sc->fe_status.data = 0;
    sc->fe_status.vtotal = lines;
    sc->fe_status.interlace_flag = !progressive;
    sc->fe_status.sync_active = active;
    sc->fe_status2.data = 0;
    sc->fe_status2.pcnt_field = 450000;
    sc->fe_status2.hsync_width = 4;
}

static void start_at(unsigned lines, unsigned progressive)
{
    input_interlaced = false;
    sys_ctrl = writes = time_now = applied_tolerance = 0;
    acquisition = (ng_acquisition_t){0};
    memset(&cm, 0, sizeof(cm));
    memset(&tc, 0, sizeof(tc));
    sync_ip_guard_reset(&sync_ip_guard);
    cm.sync_active = 1;
    cm.totlines = lines;
    cm.progressive = progressive;
    cm.pcnt_field = 450000;
    cm.hsync_width = 4;
    cm.cc = tc;
    update_cur_vm = 0;
    pcm1862_active = 0;
    set_frontend(lines, progressive, 1);
}

static void test_ntsc_and_reverted_glitch(void)
{
    unsigned n;
    start_at(264, 1);
    set_frontend(525, 0, 1);
    for (n = 0; n < 4; ++n) {
        assert(get_status(0) == NO_CHANGE);
        assert(cm.totlines == 264 && cm.progressive == 1);
    }
    assert(get_status(0) == ACTIVITY_CHANGE);
    assert(input_interlaced && !cm.sync_active);
    assert(get_status(0) == NO_CHANGE);
    set_frontend(264, 1, 1);
    assert(get_status(0) == ACTIVITY_CHANGE);
    assert(!input_interlaced && cm.sync_active);
    assert(cm.totlines == 264 && cm.progressive == 1);

    start_at(264, 1);
    set_frontend(525, 0, 1);
    assert(get_status(0) == NO_CHANGE);
    set_frontend(264, 1, 1);
    assert(get_status(0) == NO_CHANGE);
    assert(cm.totlines == 264 && cm.progressive == 1);
}

static void test_pal_and_loss(void)
{
    unsigned n;
    start_at(312, 1);
    set_frontend(625, 0, 1);
    for (n = 0; n < 4; ++n)
        assert(get_status(0) == NO_CHANGE);
    assert(get_status(0) == ACTIVITY_CHANGE);
    assert(input_interlaced && !cm.sync_active);

    start_at(264, 1);
    set_frontend(525, 0, 1);
    assert(get_status(0) == NO_CHANGE);
    set_frontend(525, 0, 0);
    assert(get_status(0) == ACTIVITY_CHANGE);
    assert(cm.sync_active == 0 && sync_ip_guard.votes == 0);
    set_frontend(525, 0, 1);
    assert(get_status(0) == ACTIVITY_CHANGE);
    assert(input_interlaced && !cm.sync_active);
}

static void test_other_modes_and_config(void)
{
    unsigned n;
    start_at(750, 1);
    set_frontend(1125, 0, 1);
    assert(get_status(0) == ACTIVITY_CHANGE); // HD interlace also rejected.

    start_at(264, 1);
    set_frontend(525, 0, 1);
    tc.mode_cfg = 1;
    assert(get_status(0) == MODE_CHANGE); // User setting still applies.
    assert(cm.totlines == 264 && cm.progressive == 1);
    assert(get_status(0) == NO_CHANGE); // Candidate still pending.

    start_at(264, 1);
    for (n = 0; n < SYNC_IP_MAX_HOLD_POLLS - 1; ++n) {
        set_frontend((n & 1) ? 520 : 530, 0, 1);
        assert(get_status(0) == NO_CHANGE);
    }
    set_frontend(520, 0, 1);
    assert(get_status(0) == ACTIVITY_CHANGE); // Bounded hold on unstable counts.
    assert(input_interlaced && !cm.sync_active);
}

static void poll(unsigned count)
{
    while (count--) {
        time_now += 20000;
        get_status(0);
    }
}

static void test_adaptive(unsigned lines, unsigned family)
{
    start_at(lines, 1);
    sys_ctrl = NG_WIDE_SYNC;
    tc.ng_wide_sync = family;
    tc.ng_sync_policy = NG_ADAPTIVE;
    tc.pre_coast = tc.post_coast = 3;
    tc.linelen_tol = 96;
    sc->fe_status2.pcnt_field = 1728 * lines;
    sc->fe_status.wide_lock = 1;
    poll(1);
    assert(writes == 1 && reg_3d == 96);
    sc->fe_status.wide_recovered = 1;
    poll(60);
    assert(writes == 2 && reg_3d == 104);
    sc->fe_status.wide_recovered = 0;
    sc->fe_status.wide_lock = 0;
    poll(12);
    assert(writes == 3 && reg_3d == 112);
    sc->fe_status.wide_lock = 1;
    poll(99);
    assert(reg_3d == 112);
    poll(1);
    assert(reg_3d == 104);
    poll(100);
    assert(reg_3d == 96 && tc.linelen_tol == 96);
    sc->fe_status.wide_lock = 0;
    poll(1);
    assert(reg_3d == 104);
    tc.linelen_tol = 82;
    poll(10);
    assert(reg_3d == 82);
    tc.linelen_tol = 96;
    tc.ng_sync_policy = NG_SLOW;
    poll(8);
    assert(reg_3d == 96);
    poll(1);
    assert(reg_3d == 104);
    sc->fe_status.sync_active = 0;
    poll(1);
    assert(reg_3d == 96);
    sc->fe_status.sync_active = 1;
    tc.ng_wide_sync = NG_ARCADE;
    poll(18);
    assert(reg_3d == 96);
}

int main(void)
{
    test_adaptive(264, NG_WIDE_264);
    test_adaptive(312, NG_WIDE_312);
    test_ntsc_and_reverted_glitch();
    test_pal_and_loss();
    test_other_modes_and_config();
    puts("Production get_status() transition integration: passed");
    return 0;
}
