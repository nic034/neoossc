// SPDX-License-Identifier: GPL-3.0-or-later

#ifndef SYNC_DIAGNOSTIC_H_
#define SYNC_DIAGNOSTIC_H_

#include <stdbool.h>
#include <stdint.h>

// Version 5-M symbol, 37 modules plus a four-module quiet zone on each side.
#define SYNC_DIAG_TILES 23
#define SYNC_DIAG_TEXT_LEN 122

enum {
    SYNC_DIAG_AV1 = 0,
    SYNC_DIAG_AV2 = 1,
    SYNC_DIAG_AV3 = 2,
    SYNC_DIAG_INTERLACED = 1u << 2,
    SYNC_DIAG_VALID = 1u << 3,
    SYNC_DIAG_WIDE_LOCK = 1u << 4,
    SYNC_DIAG_RECOVERED = 1u << 5,
    SYNC_DIAG_WIDE_ENABLED = 1u << 6,
};

typedef struct {
    uint32_t field_ticks;
    uint16_t v_total, h_total;
    uint8_t hsync_ticks, line_tolerance, flags;
} sync_diag_sample_t;

// N3 keeps window statistics alongside the frozen first-loss sample.
typedef struct {
    sync_diag_sample_t last_valid;
    uint32_t min_ticks, max_ticks, good, drops;
    bool interrupted, incomplete, varied, recovered, unlocked, interlaced;
} sync_health_t;

typedef struct {
    sync_health_t health;
    sync_diag_sample_t latest, stable;
    uint32_t source;
    bool previous_valid, have_sample, have_stable, lost;
} sync_diag_capture_t;

// Settings and advertised sink data are sampled when the report is opened.
// They are not measurements of the TV's received HDMI signal.
typedef struct {
    uint8_t duration_s;
    uint8_t sampler_phase, sync_vth, vsync_thold, pre_coast, post_coast;
    uint8_t video_lpf, sync_lpf, stc_lpf, ypbpr_cs;
    uint8_t wide_sync, sync_policy, genlock, fit_480;
    uint8_t frame_x, frame_y, crop_left, crop_right, crop_top, crop_bottom;
    uint8_t pm_240p, l2_mode, l3_mode, full_vs_bypass;
    uint16_t input_h_active, input_v_active;
    uint16_t h_active, v_active, h_total, v_total, h_backporch, v_backporch;
    uint8_t h_synclen, v_synclen, vic, h_total_adj;
    uint32_t pixel_clock_khz;
    uint8_t tx_mode, ycbcr_setting, ycbcr_bt709, pq_request, hdmi_ar;
    uint8_t pixel_repeat, hdmi_itc, audio_enabled, output_live;
    uint8_t full_tx_setup, tx_pixelrep, hdmi_pr2x_disable, audio_downsample;
    uint8_t edid_valid, cta_valid, cta_ycbcr444, cta_ycbcr422;
    uint8_t edid_extensions, pcm_channels, pcm_rates;
    uint8_t basic_audio, pq_supported, hlg_supported, bt2020_rgb;
    uint16_t edid_manufacturer, edid_product, preferred_width, preferred_height;
    uint32_t edid_serial;
    uint16_t preferred_hz_x100, firmware_tag;
    uint8_t firmware_major, firmware_minor;
    uint8_t hdr_selected, hlg_request, tvp_hpll2x; // N4 uses the former padding bits
} sync_diag_context_t;

bool sync_health_stable(const sync_health_t *h);
bool sync_health_reference(const sync_health_t *h, unsigned lines, unsigned ticks);
void sync_diag_observe(sync_diag_capture_t *capture, uint32_t source,
                       const sync_diag_sample_t *sample);
// Packed 37 x 37 symbol with the qrcodegen size byte. Keep the module
// map on the caller's stack and expand it one OSD word at a time.
typedef struct { uint8_t bytes[1 + (37 * 37 + 7) / 8]; } sync_diag_qr_t;
uint8_t sync_diag_tile(const sync_diag_qr_t *qr, int col, int row);
bool sync_diag_make_qr(const sync_diag_capture_t *capture,
                       const sync_diag_context_t *context,
                       char text[SYNC_DIAG_TEXT_LEN + 1],
                       sync_diag_qr_t *qr);

void sync_diag_sample_input(sync_diag_capture_t *capture);

#endif
