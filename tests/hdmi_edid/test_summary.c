/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "hdmi_edid_summary.h"

static void finish_block(uint8_t b[128])
{
    unsigned sum = 0;
    b[127] = 0;
    for (unsigned i = 0; i < 127; ++i) sum += b[i];
    b[127] = (uint8_t)(-sum);
}

int main(void)
{
    uint8_t base[128] = {0,255,255,255,255,255,255,0};
    uint8_t cta[128] = {0};
    hdmi_edid_summary_t s, prior;
    assert(hdmi_edid_parse_base(NULL, &s) < 0);
    assert(hdmi_edid_parse_base(base, NULL) < 0);
    /* 1920x1080p60: 148.50 MHz, 2200 x 1125 total. */
    uint8_t *d = base + 54;
    d[0] = 0x02; d[1] = 0x3a;
    d[2] = 0x80; d[3] = 0x18; d[4] = 0x71;
    d[5] = 0x38; d[6] = 0x2d; d[7] = 0x40;
    d = base + 72;
    d[3] = 0xfc;
    memcpy(d + 5, "SAMSUNG TEST\n", 13);
    base[126] = 1;
    finish_block(base);
    assert(hdmi_edid_parse_base(base, &s) == 0);
    assert(s.preferred_width == 1920 && s.preferred_height == 1080);
    assert(s.preferred_hz_x100 == 6000);
    assert(strcmp(s.name, "SAMSUNG TEST") == 0);
    assert(s.extension_count == 1 && !s.cta_valid);

    cta[0] = 2; cta[1] = 3; cta[3] = 0x70;
    /* LPCM 2ch, 32/44.1/48 kHz; HDR PQ + static metadata; BT.2020 RGB. */
    cta[4] = 0x23; cta[5] = 0x09; cta[6] = 0x07; cta[7] = 0x07;
    cta[8] = 0xe3; cta[9] = 0x06; cta[10] = 0x04; cta[11] = 0x01;
    cta[12] = 0xe2; cta[13] = 0x05; cta[14] = 0x80;
    cta[2] = 15;
    finish_block(cta);
    assert(hdmi_edid_parse_cta(cta, &s) == 0);
    assert(s.cta_valid && s.basic_audio && s.pcm_channels == 2);
    assert(s.cta_ycbcr444 && s.cta_ycbcr422);
    assert(s.pcm_rates == 7 && s.pq && !s.hlg && s.bt2020_rgb);

    prior = s;
    cta[2] = 13; /* Last block would cross DTD boundary. */
    finish_block(cta);
    assert(hdmi_edid_parse_cta(cta, &s) < 0);
    assert(memcmp(&s, &prior, sizeof(s)) == 0);
    cta[2] = 15;
    finish_block(cta);
    cta[10] ^= 4; /* Bad checksum. */
    assert(hdmi_edid_parse_cta(cta, &s) < 0);
    assert(memcmp(&s, &prior, sizeof(s)) == 0);
    base[2] ^= 1;
    assert(hdmi_edid_parse_base(base, &s) < 0);
    /* Fuzz checksum-correct CTA lengths so bounds checks are exercised. */
    uint32_t rng = 0x375cd23u;
    for (unsigned trial = 0; trial < 1000; ++trial) {
        memset(cta, 0, sizeof(cta));
        cta[0] = 2; cta[1] = 3;
        for (unsigned i = 2; i < 127; ++i) {
            rng = rng * 1664525u + 1013904223u;
            cta[i] = (uint8_t)(rng >> 24);
        }
        finish_block(cta);
        prior = s;
        if (hdmi_edid_parse_cta(cta, &s) < 0)
            assert(memcmp(&s, &prior, sizeof(s)) == 0);
    }
    puts("PASS: EDID preferred timing, monitor, audio and HDR capabilities");
    puts("PASS: malformed CTA and checksums leave the snapshot unchanged");
    return 0;
}
