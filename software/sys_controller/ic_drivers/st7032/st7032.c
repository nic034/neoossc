//
// Copyright (C) 2015-2016  Markus Hiienkari <mhiienka@niksula.hut.fi>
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

#include <unistd.h>
#include <string.h>
#include "lcd.h"
#include "st7032.h"
#include "alt_types.h"
#include "altera_avalon_pio_regs.h"
#include "i2c_opencores.h"
#include "av_controller.h"

#define WRDELAY     20
#define CLEARDELAY  800

extern alt_u32 sys_ctrl;

static void lcd_cmd(alt_u8 cmd, alt_u16 postdelay) {
    SPI_write(I2CA_BASE, &cmd, 1);
    usleep(postdelay);
}

static char displayed[2][LCD_ROW_LEN];

void st7032_init()
{
    sys_ctrl &= ~(LCD_CS_N|LCD_RS);
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
    usleep(WRDELAY);

    lcd_cmd(0x38,WRDELAY);    // function set
    lcd_cmd(0x39,WRDELAY);    // function set, select extended table (IS=1)
    lcd_cmd(0x14,WRDELAY);    // osc freq
    lcd_cmd(0x71,WRDELAY);    // contrast set
    lcd_cmd(0x5E,WRDELAY);    // power/icon/cont
    lcd_cmd(0x6D,WRDELAY);    // follower control
    lcd_cmd(0x0C,WRDELAY);    // display on
    lcd_cmd(0x01,CLEARDELAY); // clear display
    lcd_cmd(0x06,WRDELAY);    // entry mode set
    lcd_cmd(0x02,CLEARDELAY); // return home
    memset(displayed,' ',sizeof(displayed));

    sys_ctrl |= LCD_CS_N;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
}

// The DDRAM cursor can be addressed directly. A status refresh should not
// blank the LCD or change the caller's buffers. Share the cache with idle
// scrolling so a short menu line always erases the entire old suffix.
static void write_span(unsigned row, unsigned start, const char *text, unsigned length)
{
    char *old=displayed[row];
    unsigned first=LCD_ROW_LEN, end=0;
    for (unsigned col=start;col<LCD_ROW_LEN;++col) {
        char c=col-start<length ? text[col-start] : ' ';
        if (old[col]!=c) {
            old[col]=c;
            if (first==LCD_ROW_LEN) first=col;
            end=col+1;
        }
    }
    if (!end) return;
    sys_ctrl &= ~(LCD_CS_N | LCD_RS);
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
    lcd_cmd((row ? 0xc0 : 0x80) | first, WRDELAY);
    sys_ctrl |= LCD_RS;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
    for (unsigned i=first;i<end;++i)
        lcd_cmd(old[i],WRDELAY);
    sys_ctrl |= LCD_CS_N;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
}

void st7032_write(char *row1, char *row2)
{
    write_span(0,0,row1,strnlen(row1,LCD_ROW_LEN));
    write_span(1,0,row2,strnlen(row2,LCD_ROW_LEN));
}

void st7032_idle_row(const char *window, int mark_no_sync)
{
    if (mark_no_sync) write_span(0,8," NO SYNC",8);
    write_span(1,0,window,LCD_ROW_LEN);
}
