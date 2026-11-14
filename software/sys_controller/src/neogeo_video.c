/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "neogeo_video.h"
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
