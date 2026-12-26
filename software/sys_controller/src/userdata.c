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

#include <errno.h>
#include <string.h>
#include <unistd.h>
#include <stdio.h>
#include "system.h"
#include "userdata.h"
#include "neogeo_userdata.h"
#include "neogeo_presets.h"
#include "flash.h"
#include "sdcard.h"
#include "firmware.h"
#include "lcd.h"
#include "controls.h"
#include "av_controller.h"
#include "menu.h"
#include "ff.h"
#include "file.h"

#define UDE_ITEM(ID, VER, ITEM) {{ID, VER, sizeof(ITEM)}, &ITEM}

// include mode array definitions so that sizeof() can be used
#define VM_STATIC_INCLUDE
#include "video_modes_list.c"
#undef VM_STATIC_INCLUDE

extern flash_ctrl_dev flashctrl_dev;
extern uint16_t rc_keymap[REMOTE_MAX_KEYS];
extern uint8_t input_profiles[AV_LAST];
extern avconfig_t tc;
extern settings_t ts;
extern mode_data_t video_modes_plm[];
extern uint8_t update_cur_vm;
extern SD_DEV sdcard_dev;
extern c_shmask_t c_shmask;
extern avinput_t last_input;

char target_profile_name[USERDATA_NAME_LEN+1], cur_profile_name[USERDATA_NAME_LEN+1];

const ude_item_map ude_initcfg_items[] = {
    UDE_ITEM(0, 120, rc_keymap),
    UDE_ITEM(1, 120, input_profiles),
    UDE_ITEM(2, 120, ts.profile_link),
    UDE_ITEM(3, 120, ts.def_input),
    UDE_ITEM(4, 120, ts.auto_input),
    UDE_ITEM(5, 120, ts.auto_av1_ypbpr),
    UDE_ITEM(6, 120, ts.auto_av2_ypbpr),
    UDE_ITEM(7, 120, ts.auto_av3_ypbpr),
    UDE_ITEM(8, 120, ts.lcd_bl_timeout),
    UDE_ITEM(9, 120, ts.osd_enable),
    UDE_ITEM(10, 120, ts.osd_status_timeout),
    UDE_ITEM(11, 120, ts.osd_highlight_color),
    UDE_ITEM(12, 120, ts.phase_hotkey_enable),
    UDE_ITEM(13, 122, last_input),
    UDE_ITEM(14, 123, ts.boot_last),
    UDE_ITEM(15, 123, ts.last_saved),
};

const ude_item_map ude_profile_items[] = {
    {{0, 120, sizeof(video_modes_plm_default)}, video_modes_plm},
    UDE_ITEM(1, 120, c_shmask),
    // ID 65 reserved: old palette.
    // avconfig_t
    UDE_ITEM(2, 120, tc.pm_240p),
    UDE_ITEM(3, 120, tc.pm_384p),
    UDE_ITEM(4, 120, tc.reserved_profile_4),
    UDE_ITEM(5, 120, tc.pm_480p),
    UDE_ITEM(6, 120, tc.reserved_profile_6),
    UDE_ITEM(7, 120, tc.pt_mode),
    UDE_ITEM(8, 120, tc.l2_mode),
    UDE_ITEM(9, 120, tc.l3_mode),
    UDE_ITEM(10, 120, tc.l4_mode),
    UDE_ITEM(11, 120, tc.l5_mode),
    UDE_ITEM(12, 120, tc.l6_mode),
    UDE_ITEM(13, 120, tc.l5_fmt),
    UDE_ITEM(14, 120, tc.s480p_mode),
    UDE_ITEM(15, 120, tc.s400p_mode),
    UDE_ITEM(16, 120, tc.upsample2x),
    UDE_ITEM(17, 120, tc.ar_256col),
    UDE_ITEM(18, 120, tc.default_vic),
    UDE_ITEM(19, 120, tc.clamp_offset),
    UDE_ITEM(20, 120, tc.tvp_hpll2x),
    UDE_ITEM(21, 120, tc.adc_pll_bw),
    UDE_ITEM(22, 120, tc.fpga_pll_bw),
    UDE_ITEM(23, 120, tc.sl_mode),
    UDE_ITEM(24, 120, tc.sl_type),
    UDE_ITEM(25, 120, tc.sl_hybr_str),
    UDE_ITEM(26, 120, tc.sl_method),
    UDE_ITEM(27, 120, tc.reserved_profile_27),
    UDE_ITEM(28, 120, tc.sl_str),
    UDE_ITEM(29, 120, tc.sl_id),
    UDE_ITEM(30, 120, tc.sl_cust_l_str),
    UDE_ITEM(31, 120, tc.sl_cust_c_str),
    UDE_ITEM(32, 120, tc.sl_cust_iv_x),
    UDE_ITEM(33, 120, tc.sl_cust_iv_y),
    UDE_ITEM(34, 120, tc.mask_br),
    UDE_ITEM(35, 120, tc.mask_color),
    UDE_ITEM(36, 120, tc.reserved_profile_36),
    UDE_ITEM(37, 120, tc.shmask_mode),
    UDE_ITEM(38, 120, tc.shmask_str),
    UDE_ITEM(39, 121, tc.reserved_profile_39),
    UDE_ITEM(40, 121, tc.reserved_profile_40),
    UDE_ITEM(41, 120, tc.sync_vth),
    UDE_ITEM(42, 120, tc.linelen_tol),
    UDE_ITEM(43, 120, tc.vsync_thold),
    UDE_ITEM(44, 120, tc.pre_coast),
    UDE_ITEM(45, 120, tc.post_coast),
    UDE_ITEM(46, 120, tc.ypbpr_cs),
    UDE_ITEM(47, 120, tc.video_lpf),
    UDE_ITEM(48, 120, tc.sync_lpf),
    UDE_ITEM(49, 120, tc.stc_lpf),
    UDE_ITEM(50, 120, tc.alc_h_filter),
    UDE_ITEM(51, 120, tc.alc_v_filter),
    UDE_ITEM(52, 120, tc.col),
    UDE_ITEM(53, 120, tc.full_vs_bypass),
    UDE_ITEM(54, 120, tc.audio_dw_sampl),
    UDE_ITEM(55, 120, tc.audio_swap_lr),
    UDE_ITEM(56, 120, tc.audio_gain),
    UDE_ITEM(57, 120, tc.audio_mono),
    UDE_ITEM(58, 120, tc.tx_mode),
    UDE_ITEM(59, 120, tc.hdmi_itc),
    UDE_ITEM(60, 120, tc.reserved_profile_60),
    UDE_ITEM(61, 120, tc.reserved_profile_61),
    UDE_ITEM(62, 120, tc.full_tx_setup),
    UDE_ITEM(63, 120, tc.av3_alt_rgb),
    UDE_ITEM(64, 120, tc.link_av),
    // 65 reserved
    UDE_ITEM(66, 120, tc.reserved_profile_66),
    UDE_ITEM(67, 120, tc.o480p_pbox),
    UDE_ITEM(68, 122, tc.hdmi_ar),
    UDE_ITEM(69, 122, tc.hdmi_pr2x_disable),
    UDE_ITEM(70, 122, tc.ng_gamma),
    UDE_ITEM(71, 122, tc.ng_levels),
    UDE_ITEM(72, 122, tc.ng_soften),
    UDE_ITEM(73, 122, tc.ng_wide_sync),
    UDE_ITEM(74, 122, tc.ng_sync_policy),
    {{75, 123, sizeof(video_modes_plm_default)/sizeof(mode_data_t)}, phase_marks},
    UDE_ITEM(76, 123, tc.stereo_meter),
    UDE_ITEM(77, 124, tc.ng_480_fit),
    UDE_ITEM(78, 124, tc.ng_frame_x),
    UDE_ITEM(79, 124, tc.ng_frame_y),
    UDE_ITEM(80, 124, tc.ng_crop_left),
    UDE_ITEM(81, 124, tc.ng_crop_right),
    UDE_ITEM(82, 124, tc.ng_crop_top),
    UDE_ITEM(83, 124, tc.ng_crop_bottom),
};

static void reset_neoossc_profile_fields(void)
{
    memset(phase_marks,0,sizeof(video_modes_plm_default)/sizeof(mode_data_t));
    tc.ng_gamma = 0;
    tc.ng_levels = 0;
    tc.ng_soften = 0;
    tc.stereo_meter = 0;
    tc.ng_wide_sync = 0;
    tc.ng_sync_policy = 0;
    tc.ng_480_fit = 0;
    tc.ng_frame_x = tc.ng_frame_y = 16;
    tc.ng_crop_left = tc.ng_crop_right = 0;
    tc.ng_crop_top = tc.ng_crop_bottom = 0;
}

// An older firmware's INIT sector remains intact for a future rollback.
// A different key makes this settings record invisible as a profile there.
#define BOOT_KEY "NEOBOOT"
#define BOOT_NAME "NEO-INIT-v1"

static uint32_t slot_offset(unsigned slot)
{
    return flashctrl_dev.flash_size - (16-slot)*FLASH_SECTOR_SIZE;
}

static const uint8_t *slot_data(unsigned slot)
{
    return (const uint8_t *)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + slot_offset(slot));
}

static int is_boot_record(const uint8_t *data)
{
    return !memcmp(data, BOOT_KEY, 8);
}

static int settings_slot(int allocate)
{
    const uint8_t *init = slot_data(INIT_CONFIG_SLOT);
    if (!neogeo_userdata_is_stock112(init, UDE_INITCFG))
        return INIT_CONFIG_SLOT;

    // Reuse a previous alternate record. Never claim the fallback slot zero.
    for (int i=MAX_PROFILE; i>0; --i) {
        const uint8_t *p=slot_data(i);
        if (!is_boot_record(p)) continue;
        const ude_hdr *hdr=(const ude_hdr *)p;
        if (memcmp(hdr->name, BOOT_NAME, sizeof(BOOT_NAME)) || hdr->type!=UDE_INITCFG)
            return NEOGEO_USERDATA_BAD_HEADER;
        return i;
    }
    if (!allocate) return NEOGEO_USERDATA_STOCK112;
    for (int i=MAX_PROFILE; i>0; --i) {
        const uint32_t *p=(const uint32_t *)slot_data(i);
        unsigned j=0;
        while (j<FLASH_SECTOR_SIZE/4 && p[j]==UINT32_MAX) ++j;
        if (j==FLASH_SECTOR_SIZE/4) return i;
    }
    return NEOGEO_USERDATA_NO_SPACE;
}

static int store_userdata(uint8_t entry, int allocate) {
    ude_hdr hdr;
    ude_hdr existing_hdr;
    FIL name_file;
    char p_filename[14];
    const ude_item_map *target_map;
    uint32_t flash_addr, bytes_written;
    int i=0;

    if (entry > MAX_USERDATA_ENTRY) {
        printf("invalid entry\n");
        return -1;
    }

    memset(&hdr, 0x00, sizeof(ude_hdr));
    strlcpy(hdr.userdata_key, "USRDATA", 8);
    hdr.type = (entry > MAX_PROFILE) ? UDE_INITCFG : UDE_PROFILE;

    if (hdr.type == UDE_INITCFG) {
        target_map = ude_initcfg_items;
        hdr.num_items = sizeof(ude_initcfg_items)/sizeof(ude_item_map);

        sniprintf(hdr.name, USERDATA_NAME_LEN+1, "INITCFG");
    } else if (hdr.type == UDE_PROFILE) {
        target_map = ude_profile_items;
        hdr.num_items = sizeof(ude_profile_items)/sizeof(ude_item_map);

        // Check if name override file exists
        sniprintf(p_filename, sizeof(p_filename), "prof_n_i.txt");
        if (!file_open(&name_file, p_filename)) {

            for (i=0; i<=entry; i++) {
                if (file_get_string(&name_file, target_profile_name, sizeof(target_profile_name)) == NULL)
                    break;
            }

            file_close(&name_file);
        }

        if (i == entry+1) {
            // strip CR / CRLF
            target_profile_name[strcspn(target_profile_name, "\r\n")] = 0;

            strlcpy(hdr.name, target_profile_name, USERDATA_NAME_LEN+1);
        } else if (cur_profile_name[0] == 0) {
            sniprintf(hdr.name, USERDATA_NAME_LEN+1, "<used>");
        } else {
            strlcpy(hdr.name, cur_profile_name, USERDATA_NAME_LEN+1);
        }
    }

    int slot = entry == INIT_CONFIG_SLOT ? settings_slot(allocate) : entry;
    if (slot < 0) return slot;
    int alternate = slot != entry;
    flash_addr = slot_offset(slot);
    if (alternate) {
        memcpy(hdr.userdata_key, BOOT_KEY, 8);
        strlcpy(hdr.name, BOOT_NAME, sizeof(hdr.name));
    } else if (is_boot_record(slot_data(slot))) {
        return NEOGEO_USERDATA_RESERVED;
    }

    /* A stock 1.12 sector is needed for rollback and has a different layout.
     * Do not erase it as a side effect of a NeoOSSC profile save. */
    memcpy(&existing_hdr,
           (uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr),
           sizeof(existing_hdr));
    if (neogeo_userdata_header_status(&existing_hdr, hdr.type) ==
        NEOGEO_USERDATA_STOCK112) {
        printf("Stock 1.12 userdata on entry %u is write-protected\n", entry);
        return NEOGEO_USERDATA_STOCK112;
    }

    // Disable flash write protect and erase sector
    flash_write_protect(&flashctrl_dev, 0);
    flash_sector_erase(&flashctrl_dev, flash_addr);

    // Write data into erased sector
    uint8_t *dest=(uint8_t *)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr);
    // Publish the alternate header after the serialized items are complete.
    if (!alternate) memcpy(dest, &hdr, sizeof(hdr));
    bytes_written = sizeof(ude_hdr);
    for (i=0; i<hdr.num_items; i++) {
        memcpy((uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + bytes_written), &target_map[i].hdr, sizeof(ude_item_hdr));
        bytes_written += sizeof(ude_item_hdr);
        memcpy((uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + bytes_written), target_map[i].data, target_map[i].hdr.data_size);
        bytes_written += target_map[i].hdr.data_size;
    }

    if (alternate) memcpy(dest, &hdr, sizeof(hdr));
    (void)*(volatile uint32_t *)dest;
    flash_write_protect(&flashctrl_dev, 1);
    const uint8_t *verify=(const uint8_t *)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE+flash_addr);
    if (memcmp(verify,&hdr,sizeof(hdr))) return NEOGEO_USERDATA_VERIFY;
    verify+=sizeof(hdr);
    for (i=0;i<hdr.num_items;i++) {
        const ude_item_map *item=&target_map[i];
        if (memcmp(verify,&item->hdr,sizeof(item->hdr))) return NEOGEO_USERDATA_VERIFY;
        verify+=sizeof(item->hdr);
        if (memcmp(verify,item->data,item->hdr.data_size)) return NEOGEO_USERDATA_VERIFY;
        verify+=item->hdr.data_size;
    }

    printf("%lu bytes written into userdata entry %u\n", bytes_written, entry);

    return 0;
}

int write_userdata(uint8_t entry)
{
    return store_userdata(entry, 0);
}

int save_boot_settings(void)
{
    return store_userdata(INIT_CONFIG_SLOT, 1);
}

int read_userdata(uint8_t entry, int dry_run) {
    ude_hdr hdr;
    ude_item_hdr item_hdr;
    const ude_item_map *target_map;
    uint32_t flash_addr, bytes_read;
    int i, j, target_map_items, hdr_status, wide_field_present = 0;

    if (entry > MAX_USERDATA_ENTRY) {
        printf("invalid entry\n");
        return -1;
    }

    int slot = entry == INIT_CONFIG_SLOT ? settings_slot(0) : entry;
    if (slot < 0) return slot;
    flash_addr = slot_offset(slot);
    memcpy(&hdr, slot_data(slot), sizeof(hdr));
    if (slot != entry)
        memcpy(hdr.userdata_key, "USRDATA", 8);
    else if (is_boot_record(slot_data(slot)))
        return NEOGEO_USERDATA_RESERVED;
    bytes_read = sizeof(ude_hdr);

    hdr_status = neogeo_userdata_header_status(
        &hdr, entry == INIT_CONFIG_SLOT ? UDE_INITCFG : UDE_PROFILE);
    if (hdr_status != 0) {
        if (hdr_status == NEOGEO_USERDATA_STOCK112)
            printf("Stock 1.12 userdata on entry %u ignored, not migrated\n", entry);
        else
            printf("No compatible userdata found on entry %u\n", entry);
        return hdr_status;
    }

    strlcpy(target_profile_name, hdr.name, USERDATA_NAME_LEN+1);
    if (dry_run)
        return 0;

    if (hdr.type == UDE_PROFILE)
        reset_neoossc_profile_fields();

    target_map = (hdr.type == UDE_INITCFG) ? ude_initcfg_items : ude_profile_items;
    target_map_items = (hdr.type == UDE_INITCFG) ? sizeof(ude_initcfg_items)/sizeof(ude_item_map) : sizeof(ude_profile_items)/sizeof(ude_item_map);

    for (i=0; i<hdr.num_items; i++) {
        if (bytes_read > FLASH_SECTOR_SIZE - sizeof(ude_item_hdr)) {
            printf("userdata entry %u header exceeds sector\n", entry);
            return -1;
        }
        memcpy(&item_hdr, (uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + bytes_read), sizeof(ude_item_hdr));
        bytes_read += sizeof(ude_item_hdr);
        if (item_hdr.data_size > FLASH_SECTOR_SIZE - bytes_read) {
            printf("userdata entry %u item exceeds sector\n", entry);
            return -1;
        }
        for (j=0; j<target_map_items; j++) {
            if (!memcmp(&item_hdr, &target_map[j].hdr, sizeof(ude_item_hdr))) {
                memcpy(target_map[j].data, (uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + bytes_read), item_hdr.data_size);
                if (hdr.type == UDE_PROFILE && item_hdr.id == 73)
                    wide_field_present = 1;
                break;
            }
        }
        bytes_read += item_hdr.data_size;

        if (bytes_read >= FLASH_SECTOR_SIZE) {
            printf("userdata entry %u corrupted\n", entry);
            return -1;
        }
    }

    if (hdr.type == UDE_PROFILE) {
        neogeo_sync_upgrade_legacy(&tc, wide_field_present);
        if (tc.ng_wide_sync > 3) tc.ng_wide_sync = 0;
        if (tc.stereo_meter > 1) tc.stereo_meter=0;
        if (tc.ng_sync_policy > 2) tc.ng_sync_policy = 0;
        if (tc.ng_480_fit > 3) tc.ng_480_fit = 0;
        if (tc.ng_frame_x > 32) tc.ng_frame_x = 16;
        if (tc.ng_frame_y > 32) tc.ng_frame_y = 16;
        if (tc.ng_crop_left > 16) tc.ng_crop_left = 0;
        if (tc.ng_crop_right > 16) tc.ng_crop_right = 0;
        if (tc.ng_crop_top > 8) tc.ng_crop_top = 0;
        if (tc.ng_crop_bottom > 8) tc.ng_crop_bottom = 0;
        /* Keep the legacy serialized fields, sanitize obsolete PSP sampling
         * before exposing the reduced menu or selecting a timing preset. */
        if (tc.s480p_mode > 2) tc.s480p_mode = 0;
        if (tc.ypbpr_cs > 2) tc.ypbpr_cs = 2;
        invalidate_loaded_arrays();
        update_cur_vm = 1;
    }

    strlcpy(cur_profile_name, target_profile_name, USERDATA_NAME_LEN+1);
    printf("%lu bytes read from userdata entry %u\n", bytes_read, entry);

    return 0;
}

int write_userdata_sd(uint8_t entry) {
    FIL p_file, name_file;
    ude_hdr hdr;
    const ude_item_map *target_map;
    unsigned int bytes_written, bytes_written_tot;
    char p_filename[14];
    int i=0, retval=0;

    if (entry == SD_INIT_CONFIG_SLOT)
        sniprintf(p_filename, sizeof(p_filename), "settings.bin");
    else
        sniprintf(p_filename, sizeof(p_filename), "prof%.2u.bin", entry);

    if (entry > MAX_SD_USERDATA_ENTRY) {
        printf("invalid entry\n");
        return -1;
    }

    if (!sdcard_dev.mount) {
        retval = file_mount();
        if (retval != 0) {
            printf("SD card not detected %d\n", retval);
            return -2;
        }
    }

    if (f_open(&p_file, p_filename, FA_WRITE|FA_CREATE_ALWAYS) != F_OK) {
        return -3;
    }

    memset(&hdr, 0x00, sizeof(ude_hdr));
    strlcpy(hdr.userdata_key, "USRDATA", 8);
    hdr.type = (entry > MAX_SD_PROFILE) ? UDE_INITCFG : UDE_PROFILE;

    if (hdr.type == UDE_INITCFG) {
        target_map = ude_initcfg_items;
        hdr.num_items = sizeof(ude_initcfg_items)/sizeof(ude_item_map);

        sniprintf(hdr.name, USERDATA_NAME_LEN+1, "INITCFG");
    } else if (hdr.type == UDE_PROFILE) {
        target_map = ude_profile_items;
        hdr.num_items = sizeof(ude_profile_items)/sizeof(ude_item_map);

        // Check if name override file exists
        sniprintf(p_filename, sizeof(p_filename), "prof_n.txt");
        if (!file_open(&name_file, p_filename)) {

            for (i=0; i<=entry; i++) {
                if (file_get_string(&name_file, target_profile_name, sizeof(target_profile_name)) == NULL)
                    break;
            }

            file_close(&name_file);
        }

        if (i == entry+1) {
            // strip CR / CRLF
            target_profile_name[strcspn(target_profile_name, "\r\n")] = 0;

            strlcpy(hdr.name, target_profile_name, USERDATA_NAME_LEN+1);
        } else if (cur_profile_name[0] == 0) {
            sniprintf(hdr.name, USERDATA_NAME_LEN+1, "<used>");
        } else {
            strlcpy(hdr.name, cur_profile_name, USERDATA_NAME_LEN+1);
        }
    }

    // Write header
    if ((f_write(&p_file, &hdr, sizeof(ude_hdr), &bytes_written) != F_OK) || (bytes_written != sizeof(ude_hdr))) {
        retval = -4;
        goto close_file;
    }
    bytes_written_tot = bytes_written;

    // Write data
    for (i=0; i<hdr.num_items; i++) {
        if ((f_write(&p_file, &target_map[i].hdr, sizeof(ude_item_hdr), &bytes_written) != F_OK) || (bytes_written != sizeof(ude_item_hdr))) {
            retval = -5;
            goto close_file;
        }
        bytes_written_tot += bytes_written;

        if ((f_write(&p_file, target_map[i].data, target_map[i].hdr.data_size, &bytes_written) != F_OK) || (bytes_written != target_map[i].hdr.data_size)) {
            retval = -6;
            goto close_file;
        }
        bytes_written_tot += bytes_written;
    }

    printf("%u bytes written into userdata entry %u\n", bytes_written_tot, entry);

close_file:
    if (file_close(&p_file) != FR_OK && !retval) retval=-9;
    return retval;
}

int read_userdata_sd(uint8_t entry, int dry_run) {
    FIL p_file;
    ude_hdr hdr;
    ude_item_hdr item_hdr;
    const ude_item_map *target_map;
    unsigned int bytes_read, bytes_read_tot;
    char p_filename[14];
    int i, j, target_map_items, retval=0, hdr_status, wide_field_present=0;

    if (entry == SD_INIT_CONFIG_SLOT)
        sniprintf(p_filename, 14, "settings.bin");
    else
        sniprintf(p_filename, 14, "prof%.2u.bin", entry);

    if (entry > MAX_SD_USERDATA_ENTRY) {
        printf("invalid entry\n");
        return -1;
    }

    if (!sdcard_dev.mount) {
        retval = file_mount();
        if (retval != 0) {
            printf("SD card not detected %d\n", retval);
            return -2;
        }
    }

    if (file_open(&p_file, p_filename) != F_OK) {
        return -3;
    }

    if ((f_read(&p_file, &hdr, sizeof(ude_hdr), &bytes_read) != F_OK) || (bytes_read != sizeof(ude_hdr))) {
        printf("Hdr read error\n");
        retval = -4;
        goto close_file;
    }
    bytes_read_tot = bytes_read;

    hdr_status = neogeo_userdata_header_status(
        &hdr, entry == SD_INIT_CONFIG_SLOT ? UDE_INITCFG : UDE_PROFILE);
    if (hdr_status != 0) {
        printf("No compatible userdata found on file\n");
        retval = hdr_status == NEOGEO_USERDATA_STOCK112 ? -8 : -5;
        goto close_file;
    }

    strlcpy(target_profile_name, hdr.name, USERDATA_NAME_LEN+1);
    if (dry_run)
        goto close_file;

    if (hdr.type == UDE_PROFILE)
        reset_neoossc_profile_fields();

    target_map = (hdr.type == UDE_INITCFG) ? ude_initcfg_items : ude_profile_items;
    target_map_items = (hdr.type == UDE_INITCFG) ? sizeof(ude_initcfg_items)/sizeof(ude_item_map) : sizeof(ude_profile_items)/sizeof(ude_item_map);

    for (i=0; i<hdr.num_items; i++) {
        if ((f_read(&p_file, &item_hdr, sizeof(ude_item_hdr), &bytes_read) != F_OK) || (bytes_read != sizeof(ude_item_hdr))) {
            printf("Item header read fail\n");
            retval = -6;
            goto close_file;
        }
        bytes_read_tot += sizeof(ude_item_hdr);
        if (bytes_read_tot > f_size(&p_file) || item_hdr.data_size > f_size(&p_file)-bytes_read_tot) {
            retval=-7;
            goto close_file;
        }
        for (j=0; j<target_map_items; j++) {
            if (!memcmp(&item_hdr, &target_map[j].hdr, sizeof(ude_item_hdr))) {
                if ((f_read(&p_file, target_map[j].data, item_hdr.data_size, &bytes_read) != F_OK) || (bytes_read != item_hdr.data_size)) {
                    printf("Item data read fail\n");
                    retval = -7;
                    goto close_file;
                }
                if (hdr.type == UDE_PROFILE && item_hdr.id == 73)
                    wide_field_present = 1;
                break;
            }
        }
        bytes_read_tot += item_hdr.data_size;
        if (j == target_map_items && f_lseek(&p_file, bytes_read_tot) != FR_OK) {
            retval=-7;
            goto close_file;
        }
    }

    if (hdr.type == UDE_PROFILE) {
        neogeo_sync_upgrade_legacy(&tc, wide_field_present);
        if (tc.ng_wide_sync > 3) tc.ng_wide_sync = 0;
        if (tc.stereo_meter > 1) tc.stereo_meter=0;
        if (tc.ng_sync_policy > 2) tc.ng_sync_policy = 0;
        if (tc.ng_480_fit > 3) tc.ng_480_fit = 0;
        if (tc.ng_frame_x > 32) tc.ng_frame_x = 16;
        if (tc.ng_frame_y > 32) tc.ng_frame_y = 16;
        if (tc.ng_crop_left > 16) tc.ng_crop_left = 0;
        if (tc.ng_crop_right > 16) tc.ng_crop_right = 0;
        if (tc.ng_crop_top > 8) tc.ng_crop_top = 0;
        if (tc.ng_crop_bottom > 8) tc.ng_crop_bottom = 0;
        /* Keep the legacy serialized fields, sanitize obsolete PSP sampling
         * before exposing the reduced menu or selecting a timing preset. */
        if (tc.s480p_mode > 2) tc.s480p_mode = 0;
        if (tc.ypbpr_cs > 2) tc.ypbpr_cs = 2;
        invalidate_loaded_arrays();
        update_cur_vm = 1;
    }

    strlcpy(cur_profile_name, target_profile_name, USERDATA_NAME_LEN+1);
    printf("%u bytes read from userdata entry %u\n", bytes_read_tot, entry);

close_file:
    if (file_close(&p_file) != FR_OK && !retval) retval=-9;
    return retval;
}

