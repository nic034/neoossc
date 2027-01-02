// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef DIAG_LAYOUT_H_
#define DIAG_LAYOUT_H_

#include "osd_generator_regs.h"
#include "sync_diagnostic.h"

enum {
    DIAG_RESULT_ROWS = SYNC_DIAG_TILES + 3,
    DIAG_COLS = OSD_CHAR_COLS * OSD_CHAR_SECTIONS,
    DIAG_QR_COL = (DIAG_COLS - SYNC_DIAG_TILES) / 2,
};

static inline osd_config_reg diag_layout(osd_config_reg cfg, unsigned width, unsigned height)
{
    // One quiet row and two caption rows. The OSD scale is a power of two.
    unsigned scale = 0;
    while (scale < 3 && width >= 2 * (DIAG_COLS + 1) * 8 &&
           height >= 2 * (DIAG_RESULT_ROWS + 1) * 8) {
        width >>= 1;
        height >>= 1;
        ++scale;
    }
    const unsigned span = (2 * DIAG_QR_COL + SYNC_DIAG_TILES) * 8;
    const unsigned rows = DIAG_RESULT_ROWS * 8;
    const unsigned x = width > span ? (width - span + 4) / 8 : 0;
    const unsigned y = height > rows ? (height - rows + 4) / 8 : 0;
    // Origin in half cells, matching osd_generator_top.sv. The saved menu
    // config restores the original colors when leaving the QR screen.
    cfg.diag_tiles = 1;
    cfg.x_size = cfg.y_size = scale;
    cfg.x_offset = (x >> 1) & 7;
    cfg.y_offset = (y >> 1) & 7;
    cfg.diag_x_hi = x >> 4;
    cfg.diag_y_hi = (y >> 4) & 7;
    cfg.border_color = (x & 1) | ((y & 1) << 1) | ((y >> 5) & 4);
    return cfg;
}
#endif
