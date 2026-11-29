/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "neogeo_video.h"
uint8_t neogeo_effect_config(const avconfig_t *config, unsigned enabled)
{
    if (!config || !enabled) return 0;
    return (config->ng_gamma <= 3 ? config->ng_gamma : 0) |
        ((config->ng_levels <= 3 ? config->ng_levels : 0) << 2) |
        ((config->ng_soften <= 3 ? config->ng_soften : 0) << 4);
}

uint32_t neogeo_beam_lines(int repeats, unsigned strength, unsigned bottom)
{
    /* Attenuation in quarters, with a bright center and a dark line boundary. */
    static const uint8_t profile[5][6] = {
        {4, 0},
        {4, 0, 0},
        {4, 2, 0, 2},
        {4, 2, 0, 0, 2},
        {4, 3, 1, 0, 1, 3}
    };
    if (repeats < 1 || repeats > 5 || strength > SCANLINESTR_MAX)
        return 0;

    const unsigned period = repeats + 1;
    unsigned index = bottom ? period / 2 : 0;
    uint32_t lines = 0;
    for (unsigned row = 0; row < period; ++row) {
        const unsigned attenuation = ((strength + 1)*profile[repeats-1][index] + 2) / 4;
        if (attenuation)
            lines |= ((uint32_t)(attenuation - 1) << (4*row)) | (1u << (24+row));
        if (++index == period)
            index = 0;
    }
    return lines;
}

int neogeo_frame_apply(mode_data_t *mode, unsigned width)
{
    const unsigned optimized320 = MODE_L2_320_COL | MODE_L3_320_COL |
        MODE_L4_320_COL | MODE_L5_320_COL | MODE_L6_320_COL;
    if (!mode || (width != 304 && width != 320) ||
        mode->timings.h_active != 320 || mode->timings.interlaced ||
        (mode->group != GROUP_240P && mode->group != GROUP_288P) ||
        !(mode->flags & optimized320))
        return -1;
    mode->mask.h = (320-width)/2;
    return 0;
}

int neogeo_display_apply(mode_data_t *mode, unsigned width)
{
    if (!mode || (width != 304 && width != 320) ||
        mode->group != GROUP_240P || !(mode->flags & MODE_L2_320_COL) ||
        mode->timings.interlaced || mode->timings.h_active != 320)
        return -1;
    /* 384x264 / 320x224 reference geometry. Porches are provisional:
     * not claimed to be recovered from the historical CPU binary. */
    mode->timings.h_total = 384;
    mode->timings.h_total_adj = 0;
    mode->timings.v_total = 264;
    mode->timings.v_active = 224;
    mode->timings.h_backporch = 28;
    mode->timings.h_synclen = 28;
    mode->timings.v_backporch = 16;
    mode->timings.v_synclen = 3;
    mode->mask.h = (320-width)/2;
    mode->mask.v = 0;
    return 0;
}
