//
// Copyright (C) 2015-2023  Markus Hiienkari <mhiienka@niksula.hut.fi>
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

#include <string.h>
#include <unistd.h>
#include <stdio.h>
#include "system.h"
#include "firmware.h"
#include "sdcard.h"
#include "flash.h"
#include "controls.h"
#include "tvp7002.h"
#include "av_controller.h"
#include "lcd.h"
#include "utils.h"
#include "menu.h"
#include "ff.h"
#include "file.h"
#include "altera_avalon_pio_regs.h"
#include "i2c_opencores.h"
#include "io.h"

#define SECONDARY_FW_ADDR 0x00080000
#define FW_FINGERPRINT 0xEFEFEF56
#define FW_FINGERPRINT_OFFSET 0x20
#define FW_CLUSTER_MAP_SIZE 258u
#define FW_READ_RETRIES 3

// Fits a maximum-sized image on cards with >=2 KiB clusters. The 16 KiB
// controller RAM cannot hold a map for 512-byte clusters and a safe stack.
static uint32_t fw_cluster_idx[FW_CLUSTER_MAP_SIZE];

extern char menu_row1[LCD_ROW_LEN+1], menu_row2[LCD_ROW_LEN+1];
extern alt_u16 rc_keymap[REMOTE_MAX_KEYS];
extern char tmpbuf[SD_BLK_SIZE];
extern SD_DEV sdcard_dev;
extern alt_u32 sys_ctrl;
extern flash_ctrl_dev flashctrl_dev;
extern rem_update_dev rem_reconfig_dev;

static inline __attribute__((always_inline))
uint32_t fw_sector(uint32_t cluster, uint16_t cluster_sectors,
                   uint32_t data_sector, uint16_t sector_offset)
{
    return (cluster - 2u) * cluster_sectors + data_sector + sector_offset;
}

static void fw_check_progress(uint32_t done, uint32_t total)
{
    unsigned percent = (done * 100u) / total;
    unsigned filled = percent / 10u;
    sniprintf(menu_row1, LCD_ROW_LEN + 1, "Check SD %3u%%", percent);
    menu_row2[0] = '[';
    for (unsigned i = 0; i < 10; ++i)
        menu_row2[i + 1] = i < filled ? '#' : '-';
    menu_row2[11] = ']';
    menu_row2[12] = 0;
    ui_disp_menu(1);
}

// The primary flash cannot serve instructions while it is being erased.
// This minimal ST7032 path calls only SPI_write, which also lives in BRAM.
static void __attribute__((noinline, __section__(".text_bram")))
fw_lcd_row(alt_u8 cmd, const char *row)
{
#ifndef HAS_SH1107
    sys_ctrl &= ~(LCD_CS_N | LCD_RS);
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
    SPI_write(I2CA_BASE, &cmd, 1);
    for (volatile unsigned wait = 0; wait < 800u; ++wait) asm volatile("nop");
    sys_ctrl |= LCD_RS;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
    for (unsigned i = 0; i < LCD_ROW_LEN; ++i) {
        alt_u8 data = (alt_u8)row[i];
        SPI_write(I2CA_BASE, &data, 1);
        for (volatile unsigned wait = 0; wait < 800u; ++wait) asm volatile("nop");
    }
    sys_ctrl |= LCD_CS_N;
    IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
#else
    (void)cmd;
    (void)row;
#endif
}

static void __attribute__((noinline, __section__(".text_bram")))
fw_lcd_stage(char stage, uint32_t done, uint32_t total)
{
    char row[LCD_ROW_LEN];
    unsigned percent = (done * 100u) / total;
    unsigned filled = (percent * 8u) / 100u;
    unsigned i;
    row[0] = stage;
    row[1] = '[';
    for (i = 0; i < 8; ++i) row[i + 2] = i < filled ? '#' : '-';
    row[10] = ']';
    row[11] = ' ';
    row[12] = percent == 100u ? '1' : ' ';
    row[13] = percent >= 10u ? '0' + (percent / 10u) % 10u : ' ';
    row[14] = '0' + percent % 10u;
    row[15] = '%';
    fw_lcd_row(0xc0, row);
}

static void __attribute__((noinline, __section__(".text_bram")))
fw_lcd_error(void)
{
    volatile char row[LCD_ROW_LEN];
    unsigned i;
    for (i = 0; i < LCD_ROW_LEN; ++i) row[i] = ' ';
    row[0]='U'; row[1]='P'; row[2]='D'; row[3]='A'; row[4]='T'; row[5]='E';
    row[7]='F'; row[8]='A'; row[9]='I'; row[10]='L'; row[11]='E'; row[12]='D';
    fw_lcd_row(0x80, (const char *)row);
    for (i = 0; i < LCD_ROW_LEN; ++i) row[i] = ' ';
    row[0]='J'; row[1]='T'; row[2]='A'; row[3]='G';
    row[5]='R'; row[6]='E'; row[7]='C'; row[8]='O'; row[9]='V'; row[10]='E';
    row[11]='R'; row[12]='Y';
    fw_lcd_row(0xc0, (const char *)row);
}

int fw_init_secondary() {
    uint32_t fingerprint = *(uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + SECONDARY_FW_ADDR + FW_FINGERPRINT_OFFSET);

    if (fingerprint != FW_FINGERPRINT) {
        printf("Invalid FW fingerprint (0x%.8x instead of 0x%.8x)\n", fingerprint, FW_FINGERPRINT);
        return -1;
    }

    rem_reconfig_dev.regs->image_addr[0] = SECONDARY_FW_ADDR;
    rem_reconfig_dev.regs->wdog_enable[0] = 0;
    rem_reconfig_dev.regs->reconfig_start = 1;

    while (1) {}

    return 0;
}

int fw_update(char *dirname, char *filename) {
    FIL fw_file;
    SDRESULTS res;
    char dirname_root[10];
    fw_hdr hdr;
    int retval, file_opened = 0;
    unsigned bytes_read, bytes_to_copy;
    uint32_t crcval, hdr_len, btn_vec, checked = 0, fingerprint;
    uint16_t fs_csize, cl_iter, cl_soffs;
    uint32_t fs_startsec, flash_addr;
    unsigned last_percent = 101;

    if (!sdcard_dev.mount) {
        retval = file_mount();
        if (retval != 0) {
            printf("SD card not detected %d\n", retval);
            return -1;
        }
    }

    sniprintf(dirname_root, sizeof(dirname_root), "/%s", dirname);
    if (f_chdir(dirname_root) != FR_OK) {
        printf("FW directory not found\n");
        f_chdir("/");
        return -2;
    }

    if (!file_open(&fw_file, filename)) {
        file_opened = 1;
        strlcpy(menu_row1, "Checking FW", LCD_ROW_LEN+1);
        strlcpy(menu_row2, "Please wait...", LCD_ROW_LEN+1);
        ui_disp_menu(1);

        if (f_read(&fw_file, &hdr, sizeof(hdr), &bytes_read) != F_OK || bytes_read != sizeof(hdr)) {
            printf("FW hdr read error\n");
            retval = -3;
            goto close_file;
        }

        hdr_len = bswap32(hdr.hdr_len);

        if (!(!strncmp(hdr.fw_key, "OSSC", 4) || !strncmp(hdr.fw_key, "OSS2", 4)) || (hdr_len < 26 || hdr_len > 508)) {
            printf("Invalid FW header\n");
            retval = -4;
            goto close_file;
        }

        // Set target flash address
        flash_addr = hdr.fw_key[3] == 'C' ? 0x00000000 : SECONDARY_FW_ADDR;

        crcval = crc32((unsigned char *)&hdr, hdr_len, 1);
        hdr.hdr_len = bswap32(hdr.hdr_len);
        hdr.data_len = bswap32(hdr.data_len);
        hdr.data_crc = bswap32(hdr.data_crc);
        hdr.hdr_crc = bswap32(hdr.hdr_crc);
        if (crcval != hdr.hdr_crc) {
            printf("Invalid FW header CRC (0x%.8x instead of 0x%.8x)\n", crcval, hdr.hdr_crc);
            retval = -5;
            goto close_file;
        }

        printf("Firmware %u.%u%s%s\n", hdr.version_major, hdr.version_minor, hdr.version_suffix[0] ? "-" : "", hdr.version_suffix);
        bytes_to_copy = hdr.data_len;
        printf("    Image: %u bytes, crc 0x%.8x\n", hdr.data_len, hdr.data_crc);
        if (!hdr.data_len || (hdr.data_len & 3) || hdr.data_len > SECONDARY_FW_ADDR) {
            printf("Invalid image size for the selected firmware slot\n");
            retval = -6;
            goto close_file;
        }
        if (f_size(&fw_file) != sizeof(hdr) + hdr.data_len) {
            printf("FW file size does not match header\n");
            retval = -10;
            goto close_file;
        }
        if (!memchr(hdr.version_suffix, 0, sizeof(hdr.version_suffix))) {
            printf("FW version suffix is not terminated\n");
            retval = -11;
            goto close_file;
        }
        for (unsigned i = 0; i < sizeof(hdr.version_suffix) && hdr.version_suffix[i]; ++i) {
            if ((unsigned char)hdr.version_suffix[i] < 32u || (unsigned char)hdr.version_suffix[i] > 126u) {
                printf("FW version suffix contains invalid characters\n");
                retval = -11;
                goto close_file;
            }
        }

        // check if 512-byte header is on first or second cluster
        fs_startsec = fw_file.obj.fs->database;
        fs_csize = fw_file.obj.fs->csize;
        if (!fs_csize || fw_file.obj.sclust < 2u) {
            printf("Invalid FW cluster geometry\n");
            retval = -7;
            goto close_file;
        }
        uint32_t data_sectors = (bytes_to_copy + SD_BLK_SIZE - 1u) / SD_BLK_SIZE;
        uint32_t first_cluster_sectors = fs_csize == 1u ? 1u : fs_csize - 1u;
        uint32_t remaining_sectors = data_sectors > first_cluster_sectors ?
            data_sectors - first_cluster_sectors : 0u;
        uint32_t clusters_needed = (fs_csize == 1u ? 2u : 1u) +
            (remaining_sectors + fs_csize - 1u) / fs_csize;
        if (clusters_needed > FW_CLUSTER_MAP_SIZE) {
            printf("SD clusters too small for this image (%u entries needed)\n",
                   (unsigned)clusters_needed);
            retval = -13;
            goto close_file;
        }
        if (fs_csize == 1) {
            cl_iter = 1;
            cl_soffs = 0;
            fw_cluster_idx[0] = fw_file.obj.sclust;
        } else {
            cl_iter = 0;
            cl_soffs = 1;
        }
        // record cluster IDs to an array
        if ((f_read_cc(&fw_file, &fw_cluster_idx[cl_iter], bytes_to_copy, &bytes_read,
                       FW_CLUSTER_MAP_SIZE - cl_iter) != FR_OK) || (bytes_read != bytes_to_copy)) {
            printf("FW cluster error\n");
            retval = -7;
            goto close_file;
        }

        if (file_close(&fw_file) != FR_OK) {
            file_opened = 0;
            retval = -7;
            goto close_file;
        }
        file_opened = 0;
        f_chdir("/");

        printf("Checking copied data...\n");
        fw_check_progress(0, hdr.data_len);
        while (bytes_to_copy > 0) {
            bytes_read = (bytes_to_copy > SD_BLK_SIZE) ? SD_BLK_SIZE : bytes_to_copy;
            if (cl_iter >= FW_CLUSTER_MAP_SIZE || fw_cluster_idx[cl_iter] < 2u) {
                printf("FW cluster map ended early\n");
                retval = -7;
                goto close_file;
            }
            res = SD_Read(&sdcard_dev, tmpbuf,
                          fw_sector(fw_cluster_idx[cl_iter], fs_csize, fs_startsec, cl_soffs),
                          0, bytes_read);
            if (res != SD_OK) {
                printf("FW data read error\n");
                retval = -8;
                goto close_file;
            }

            if (!checked) {
                if (bytes_read < FW_FINGERPRINT_OFFSET + 4u) {
                    retval = -12;
                    goto close_file;
                }
                fingerprint = 0;
                for (unsigned i = 0; i < 4u; ++i)
                    fingerprint |= (uint32_t)bitswap8(tmpbuf[FW_FINGERPRINT_OFFSET + i]) << (8u * i);
                if (fingerprint != FW_FINGERPRINT) {
                    printf("Invalid FPGA image fingerprint: 0x%.8x\n", fingerprint);
                    retval = -12;
                    goto close_file;
                }
            }
            crcval = crc32((unsigned char *)&tmpbuf, bytes_read, checked == 0);
            bytes_to_copy -= bytes_read;
            checked += bytes_read;
            unsigned percent = (checked * 100u) / hdr.data_len;
            if (percent != last_percent) {
                fw_check_progress(checked, hdr.data_len);
                last_percent = percent;
            }

            cl_soffs += 1;
            if (cl_soffs == fs_csize) {
                cl_iter += 1;
                cl_soffs = 0;
            }
        }

        if (crcval != hdr.data_crc) {
            printf("Image: Invalid CRC (0x%.8x)\n", crcval);
            retval = -9;
            goto close_file;
        }

        sniprintf(menu_row1, LCD_ROW_LEN+1, "v%u.%u%s%s%s", hdr.version_major, hdr.version_minor,
                  hdr.version_suffix[0] ? "-" : "", hdr.version_suffix,
                  (hdr.fw_key[3] == 'C') ? "" : " (sec)");
        strlcpy(menu_row2, "CRC OK 1=Y 2=N", LCD_ROW_LEN+1);
        ui_disp_menu(1);
        // Do not interpret the key that opened this file as confirmation.
        while (IORD_ALTERA_AVALON_PIO_DATA(PIO_1_BASE) & RC_MASK)
            usleep(WAITLOOP_SLEEP_US);
        while (1) {
            btn_vec = IORD_ALTERA_AVALON_PIO_DATA(PIO_1_BASE) & RC_MASK;
            if (btn_vec == rc_keymap[RC_BTN1]) break;
            if (btn_vec == rc_keymap[RC_BTN2]) {
                set_func_ret_msg("Cancelled");
                return 1;
            }
            usleep(WAITLOOP_SLEEP_US);
        }

        printf("Starting update procedure...\n");
        strlcpy(menu_row1, "Updating", LCD_ROW_LEN+1);
        strlcpy(menu_row2, "E[--------]   0%", LCD_ROW_LEN+1);
        ui_disp_menu(1);

        //disable video output
        tvp_powerdown();
        sys_ctrl |= VIDGEN_OFF;
        IOWR_ALTERA_AVALON_PIO_DATA(PIO_0_BASE, sys_ctrl);
        usleep(10000);

        // No return from here
        fw_update_commit(fw_cluster_idx, hdr.data_len, fs_csize, fs_startsec,
                         flash_addr, hdr.data_crc);
        return 0;
    } else {
        printf("FW file not found\n");
        f_chdir("/");
        return -2;
    }

close_file:
    if (file_opened) file_close(&fw_file);
    f_chdir("/");
    return retval;
}

// commit FW update. Do not call functions located in flash during update
void __attribute__((noinline, flatten, noreturn, __section__(".text_bram")))
fw_update_commit(uint32_t* cluster_idx, uint32_t bytes_to_copy, uint16_t fs_csize,
                 uint32_t fs_startsec, uint32_t flash_addr, uint32_t expected_crc) {
    int i, sectors;
    SDRESULTS res;
    uint16_t cl_iter, cl_soffs;
    uint32_t addr, bytes_read, image_len = bytes_to_copy, written = 0;
    uint32_t percent, last_percent = 101u;
    volatile uint32_t *data_to;

    flash_write_protect(&flashctrl_dev, 0);

    // Erase sectors
    addr = flash_addr;
    sectors = (bytes_to_copy/FLASH_SECTOR_SIZE) + ((bytes_to_copy % FLASH_SECTOR_SIZE) != 0);
    data_to = (volatile uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr);

    fw_lcd_stage('E', 0, sectors);
    for (i=0; i<sectors; i++) {
        flash_sector_erase(&flashctrl_dev, addr);
        addr += FLASH_SECTOR_SIZE;
        fw_lcd_stage('E', i + 1, sectors);
    }

    if (fs_csize == 1) {
        cl_iter = 1;
        cl_soffs = 0;
    } else {
        cl_iter = 0;
        cl_soffs = 1;
    }

    // Re-read the checked SD image. Track its CRC as well as a later flash
    // readback CRC: an SD error or changed card must not trigger reboot.
    IOWR_32DIRECT(HW_CRC32_0_BASE, 0x0, 0);
    fw_lcd_stage('W', 0, image_len);
    while (bytes_to_copy > 0) {
        bytes_read = (bytes_to_copy > SD_BLK_SIZE) ? SD_BLK_SIZE : bytes_to_copy;
        if (cl_iter >= FW_CLUSTER_MAP_SIZE || cluster_idx[cl_iter] < 2u)
            goto update_failed;
        for (unsigned attempt = 0; attempt < FW_READ_RETRIES; ++attempt) {
            res = SD_Read(&sdcard_dev, tmpbuf,
                          fw_sector(cluster_idx[cl_iter], fs_csize, fs_startsec, cl_soffs),
                          0, bytes_read);
            if (res == SD_OK) break;
        }
        if (res != SD_OK) goto update_failed;

        bytes_to_copy -= bytes_read;
        for (i = 0; i < bytes_read; ++i)
            IOWR_8DIRECT(HW_CRC32_0_BASE, 0x4, tmpbuf[i]);
        for (i=0; i<bytes_read; i++)
            tmpbuf[i] = bitswap8(tmpbuf[i]);
        for (i=0; i<bytes_read; i+=4)
            *data_to++ = *((uint32_t*)&tmpbuf[i]);
        written += bytes_read;
        percent = (written * 100u) / image_len;
        if (percent != last_percent) {
            fw_lcd_stage('W', written, image_len);
            last_percent = percent;
        }

        cl_soffs += 1;
        if (cl_soffs == fs_csize) {
            cl_iter += 1;
            cl_soffs = 0;
        }
    }

    // Flush the program FIFO before reading back physical flash contents.
    *(volatile uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE);
    if (IORD_32DIRECT(HW_CRC32_0_BASE, 0x10) != expected_crc)
        goto update_failed;

    IOWR_32DIRECT(HW_CRC32_0_BASE, 0x0, 0);
    last_percent = 101u;
    fw_lcd_stage('V', 0, image_len);
    for (uint32_t offset = 0; offset < image_len; offset += 4) {
        uint32_t physical = *(volatile uint32_t*)
            (INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + offset);
        for (unsigned byte = 0; byte < 4; ++byte)
            IOWR_8DIRECT(HW_CRC32_0_BASE, 0x4,
                         bitswap8((physical >> (byte * 8u)) & 0xffu));
        percent = ((offset + 4u) * 100u) / image_len;
        if (percent != last_percent) {
            fw_lcd_stage('V', offset + 4u, image_len);
            last_percent = percent;
        }
    }
    if (IORD_32DIRECT(HW_CRC32_0_BASE, 0x10) != expected_crc)
        goto update_failed;

    rem_reconfig_dev.regs->image_addr[0] = flash_addr;
    rem_reconfig_dev.regs->wdog_enable[0] = 0;
    rem_reconfig_dev.regs->reconfig_start = 1;

    while (1) {}

update_failed:
    fw_lcd_error();
    // The old slot may already have been erased. Do not boot a failed image.
    while (1) {}
}
