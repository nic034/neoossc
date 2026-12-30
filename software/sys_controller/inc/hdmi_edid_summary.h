/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef HDMI_EDID_SUMMARY_H_
#define HDMI_EDID_SUMMARY_H_

#include <stdint.h>

/* A bounded, read-only snapshot of the HDMI sink's EDID.  This describes
 * advertised capabilities, not the OSSC output or a measured HDMI signal. */
typedef struct {
    char name[14];
    uint16_t preferred_width;
    uint16_t preferred_height;
    uint16_t preferred_hz_x100;
    uint8_t extension_count;
    uint8_t cta_valid;
    uint8_t cta_ycbcr444;
    uint8_t cta_ycbcr422;
    uint8_t basic_audio;
    uint8_t pcm_channels;
    uint8_t pcm_rates;
    uint8_t pq;
    uint8_t hlg;
    uint8_t bt2020_rgb;
} hdmi_edid_summary_t;

/* Return 0 only for a valid base block. CTA errors leave base data intact. */
int hdmi_edid_parse_base(const uint8_t block[128], hdmi_edid_summary_t *out);
int hdmi_edid_parse_cta(const uint8_t block[128], hdmi_edid_summary_t *out);

#endif
