// SPDX-License-Identifier: GPL-3.0-or-later
// Drive the production layout routine, measuring its results independently.
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "diag_layout.h"

static unsigned check(unsigned w, unsigned h)
{
    osd_config_reg cfg = diag_layout((osd_config_reg){.data = 0x5}, w, h);
    unsigned value = cfg.data;
    const int scale = 1 << (value >> 11 & 3);
    const int ox = ((value >> 27) * 64 + (value >> 5 & 7) * 8 + (value >> 15 & 1) * 4) * scale;
    const int oy = ((value >> 17 & 1) * 512 + (value >> 21 & 7) * 64 +
                    (value >> 8 & 7) * 8 + (value >> 16 & 1) * 4) * scale;
    assert(cfg.enable && cfg.menu_active && cfg.diag_tiles && cfg.x_size == cfg.y_size);
    assert(abs(2 * ox + 248 * scale - (int)w) <= 5 * scale);
    assert(abs(2 * oy + 208 * scale - (int)h) <= 5 * scale);
    assert(ox + 29 * 8 * scale <= (int)w && oy + 208 * scale <= (int)h);
    return value;
}

int main(void)
{
    for (unsigned w = 256; w <= 4095; ++w)
        for (unsigned h = 216; h <= 2047; ++h)
            check(w, h);
    const unsigned sizes[][2] = {{320,224}, {640,448}, {720,480}, {720,576},
        {960,720}, {1280,720}, {1920,1080}, {1920,240}, {2560,240}, {3840,1920}};
    for (unsigned i = 0; i < sizeof(sizes) / sizeof(sizes[0]); ++i) {
        unsigned w = sizes[i][0], h = sizes[i][1];
        printf("%u %u %u\n", w, h, check(w, h));
    }
}
