//
// Copyright (C) 2025  Balázs Triszka <info@balika011.hu>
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

#include "lcd.h"
#include "st7032.h"
#include "sh1107.h"
#include <stdint.h>
#include "sys/alt_timestamp.h"

#ifndef HAS_SH1107
#define LCD_GAP "   "
#define LCD_STEP_TICKS ((TIMER_0_FREQ / 1000u) * 180u)
#define LCD_STATUS_TICKS (TIMER_0_FREQ * 5u)
static const char ribbon[] = LCD_SIGNATURE LCD_GAP LCD_SIGNATURE;
enum { LCD_PERIOD = sizeof(LCD_SIGNATURE LCD_GAP) - 1 };
_Static_assert(sizeof(LCD_SIGNATURE) - 1 >= LCD_ROW_LEN, "Incomplete LCD window");
static uint32_t previous, remaining;
static unsigned char offset, first_window;
#endif

void lcd_idle_tick(int sync_active)
{
#ifndef HAS_SH1107
    uint32_t now = alt_timestamp();
    // The main loop explicitly restarts the hardware timer at half range.
    uint32_t elapsed = now >= previous ? now - previous : now;
    previous = now;
    if (elapsed < remaining) {
        remaining -= elapsed;
        return;
    }
    // Never replay missed SPI transfers after a long SD or menu operation.
    st7032_idle_row(ribbon + offset, !sync_active && first_window);
    first_window = 0;
    if (++offset == LCD_PERIOD) offset = 0;
    // Carry normal main-loop jitter forward without a burst after a stall.
    uint32_t late = elapsed - remaining;
    remaining = LCD_STEP_TICKS - (late < LCD_STEP_TICKS / 2 ? late : 0);
#endif
}

void lcd_init()
{
#ifndef HAS_SH1107
	st7032_init();
#else
	sh1107_init();
#endif
}

void lcd_write(char *row1, char *row2)
{
#ifndef HAS_SH1107
    st7032_write(row1, row2);
    // Any new status, input or menu display preempts the idle signature.
    previous = alt_timestamp();
    remaining = LCD_STATUS_TICKS;
    offset = 0;
    first_window = 1;
#else
	sh1107_write(row1, row2);
#endif
}
