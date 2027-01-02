// SPDX-License-Identifier: GPL-3.0-or-later
// Force the failure path, then retry with a real QR encoder.
#include <assert.h>
#include <string.h>
#include "diag_layout.h"

enum { DIAG_STATUS, DIAG_RESULT, LCD_ROW_LEN = 16 };
static int diag_view = DIAG_STATUS;
static osd_regs regs;
static volatile osd_regs *osd = &regs;
static sync_diag_capture_t diag_capture;
static unsigned diag_qr_page = 4;
static char diag_qr_text[SYNC_DIAG_TEXT_LEN + 1] = "N3-OLD";
static char menu_row1[17], menu_row2[17];
static int vmode_out, failures, lcd_pages;

static sync_diag_context_t diagnostic_context(void) { return (sync_diag_context_t){0}; }
static void strlcpy(char *dst, const char *src, size_t size)
{
    assert(strlen(src) < size);
    strcpy(dst, src);
}
static void ui_disp_menu(int active) { assert(active == 1); ++failures; }
static void show_diag_qr_lcd(void) { ++lcd_pages; }
static void update_osd_size(int *mode)
{
    assert(mode == &vmode_out);
    osd->osd_config.data = diag_layout(osd->osd_config, 1280, 720).data;
}

/* PRODUCTION */

int main(void)
{
    show_diag_result();
    assert(diag_view == DIAG_STATUS && !regs.osd_config.diag_tiles);
    assert(failures == 1 && lcd_pages == 0 && !strcmp(menu_row2, "OK to retry"));
    diag_capture.have_sample = true;
    show_diag_result();
    assert(diag_view == DIAG_RESULT && regs.osd_config.diag_tiles && regs.osd_config.enable);
    assert(diag_qr_page == 0 && lcd_pages == 1 && failures == 1);
    assert(strlen(diag_qr_text) == SYNC_DIAG_TEXT_LEN);
    assert(regs.osd_sec_enable[0].mask == regs.osd_sec_enable[1].mask);
    assert(regs.osd_sec_enable[0].mask == (1u << DIAG_RESULT_ROWS) - 1);
    return 0;
}
