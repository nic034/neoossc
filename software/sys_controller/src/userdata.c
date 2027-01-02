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
    UDE_ITEM(16, 124, ts.delta_saver),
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
    UDE_ITEM(84, 124, tc.ng_genlock),
    UDE_ITEM(85, 124, tc.hdmi_ycbcr_cs),
    UDE_ITEM(86, 124, tc.hdmi_hdr_mode),
    UDE_ITEM(87, 124, tc.ng_l3_generic),
};

#define ITEM_COUNT(map) (sizeof(map)/sizeof((map)[0]))

static const ude_item_map *userdata_items(ude_type type, unsigned *count)
{
    if (type==UDE_INITCFG) {
        *count=ITEM_COUNT(ude_initcfg_items);
        return ude_initcfg_items;
    }
    *count=ITEM_COUNT(ude_profile_items);
    return ude_profile_items;
}

// Item maps are ordered by ID. IDs reserved by older firmware can be absent.
static unsigned find_item(const ude_item_map *map, unsigned count,
                          const ude_item_hdr *header)
{
    unsigned lo=0, hi=count;
    while (lo<hi) {
        unsigned mid=lo+(hi-lo)/2;
        if (map[mid].hdr.id < header->id) lo=mid+1;
        else hi=mid;
    }
    return lo<count && !memcmp(&map[lo].hdr,header,sizeof(*header)) ? lo : count;
}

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
    tc.ng_genlock = 0;
    tc.hdmi_ycbcr_cs = 0;
    tc.hdmi_hdr_mode = HDMI_HDR_HLG;
    tc.ng_l3_generic = 0;
}

static void finish_profile(int wide_field_present)
{
    neogeo_sync_upgrade_legacy(&tc, wide_field_present);
    if (tc.ng_wide_sync > 3) tc.ng_wide_sync = 0;
    if (tc.stereo_meter > 1) tc.stereo_meter = 0;
    if (tc.ng_sync_policy > 2) tc.ng_sync_policy = 0;
    if (tc.ng_480_fit > 3) tc.ng_480_fit = 0;
    if (tc.ng_frame_x > 32) tc.ng_frame_x = 16;
    if (tc.ng_frame_y > 32) tc.ng_frame_y = 16;
    if (tc.ng_crop_left > 16) tc.ng_crop_left = 0;
    if (tc.ng_crop_right > 16) tc.ng_crop_right = 0;
    if (tc.ng_crop_top > 8) tc.ng_crop_top = 0;
    if (tc.ng_crop_bottom > 8) tc.ng_crop_bottom = 0;
    if (tc.ng_genlock > 1) tc.ng_genlock = 0;
    if (tc.hdmi_ycbcr_cs > 2) tc.hdmi_ycbcr_cs = 0;
    if (tc.hdmi_hdr_mode > HDMI_HDR_PQ) tc.hdmi_hdr_mode = HDMI_HDR_OFF;
    if (tc.ng_l3_generic > 1) tc.ng_l3_generic = 0;
    tc.full_tx_setup = !!tc.full_tx_setup;
    tc.tvp_hpll2x = !!tc.tvp_hpll2x;
    // Keep the legacy serialized fields, sanitize obsolete PSP sampling.
    if (tc.s480p_mode > 2) tc.s480p_mode = 0;
    if (tc.ypbpr_cs > 2) tc.ypbpr_cs = 2;
    invalidate_loaded_arrays();
    update_cur_vm = 1;
}

static void apply_userdata(const ude_hdr *hdr, const ude_item_map *map,
                           unsigned count, const uint16_t *offsets, const uint8_t *data)
{
    int wide_field_present=0;
    if (hdr->type==UDE_PROFILE) reset_neoossc_profile_fields();
    for (unsigned i=0; i<count; ++i) {
        if (offsets[i]==UINT16_MAX) continue;
        memcpy(map[i].data,data+offsets[i],map[i].hdr.data_size);
        wide_field_present |= map[i].hdr.id==73;
    }
    if (hdr->type==UDE_PROFILE) finish_profile(wide_field_present);
    strlcpy(target_profile_name,hdr->name,sizeof(target_profile_name));
    strlcpy(cur_profile_name,hdr->name,sizeof(cur_profile_name));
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

static int record_matches(const uint8_t *source, const ude_hdr *header,
                          const ude_item_map *map)
{
    if (memcmp(source,header,sizeof(*header))) return 0;
    source+=sizeof(*header);
    for (unsigned i=0; i<header->num_items; ++i) {
        const ude_item_map *item=&map[i];
        if (memcmp(source,&item->hdr,sizeof(item->hdr))) return 0;
        source+=sizeof(item->hdr);
        if (memcmp(source,item->data,item->hdr.data_size)) return 0;
        source+=item->hdr.data_size;
    }
    return 1;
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

    if (record_matches(slot_data(slot), &hdr, target_map)) return 0;

    // Disable flash write protect and erase sector
    flash_write_protect(&flashctrl_dev, 0);
    flash_sector_erase(&flashctrl_dev, flash_addr);

    // Write data into erased sector
    uint8_t *dest=(uint8_t *)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr);
    // Publish the header after the serialized items are complete.
    bytes_written = sizeof(ude_hdr);
    for (i=0; i<hdr.num_items; i++) {
        memcpy((uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + bytes_written), &target_map[i].hdr, sizeof(ude_item_hdr));
        bytes_written += sizeof(ude_item_hdr);
        memcpy((uint32_t*)(INTEL_GENERIC_SERIAL_FLASH_INTERFACE_TOP_0_AVL_MEM_BASE + flash_addr + bytes_written), target_map[i].data, target_map[i].hdr.data_size);
        bytes_written += target_map[i].hdr.data_size;
    }

    memcpy(dest, &hdr, sizeof(hdr));
    (void)*(volatile uint32_t *)dest;
    flash_write_protect(&flashctrl_dev, 1);
    if (!record_matches(slot_data(slot), &hdr, target_map)) return NEOGEO_USERDATA_VERIFY;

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
    unsigned count;

    if (entry > MAX_USERDATA_ENTRY) {
        printf("invalid entry\n");
        return -1;
    }

    int slot = entry == INIT_CONFIG_SLOT ? settings_slot(0) : entry;
    if (slot < 0) return slot;
    const uint8_t *data=slot_data(slot);
    memcpy(&hdr, data, sizeof(hdr));
    if (slot != entry)
        memcpy(hdr.userdata_key, "USRDATA", 8);
    else if (is_boot_record(slot_data(slot)))
        return NEOGEO_USERDATA_RESERVED;
    int hdr_status = neogeo_userdata_header_status(
        &hdr, entry == INIT_CONFIG_SLOT ? UDE_INITCFG : UDE_PROFILE);
    if (hdr_status != 0) {
        if (hdr_status == NEOGEO_USERDATA_STOCK112)
            printf("Stock 1.12 userdata on entry %u ignored, not migrated\n", entry);
        else
            printf("No compatible userdata found on entry %u\n", entry);
        return hdr_status;
    }

    const ude_item_map *map=userdata_items(hdr.type,&count);
    uint16_t offsets[ITEM_COUNT(ude_profile_items)];
    memset(offsets,0xff,sizeof(offsets));
    uint32_t bytes_read=sizeof(hdr);
    for (unsigned i=0; i<hdr.num_items; ++i) {
        if (bytes_read > FLASH_SECTOR_SIZE - sizeof(ude_item_hdr)) {
            printf("userdata entry %u header exceeds sector\n", entry);
            return -1;
        }
        memcpy(&item_hdr, data+bytes_read, sizeof(item_hdr));
        bytes_read += sizeof(ude_item_hdr);
        if (item_hdr.data_size > FLASH_SECTOR_SIZE - bytes_read) {
            printf("userdata entry %u item exceeds sector\n", entry);
            return -1;
        }
        if (!dry_run) {
            unsigned index=find_item(map,count,&item_hdr);
            if (index<count) offsets[index]=bytes_read-sizeof(hdr);
        }
        bytes_read += item_hdr.data_size;

    }
    if (dry_run) {
        strlcpy(target_profile_name,hdr.name,sizeof(target_profile_name));
        return 0;
    }
    apply_userdata(&hdr,map,count,offsets,data+sizeof(hdr));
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

static int read_sd_items(FIL *file, const ude_hdr *hdr, uint8_t entry)
{
    unsigned count;
    const ude_item_map *map=userdata_items(hdr->type,&count);
    unsigned capacity=0;
    for (unsigned i=0; i<count; ++i) capacity+=map[i].hdr.data_size;
    // Keep only recognized values. Unknown and future items need no RAM.
    uint8_t pending[capacity];
    uint16_t offsets[ITEM_COUNT(ude_profile_items)];
    memset(offsets,0xff,sizeof(offsets));
    unsigned used=0, position=sizeof(*hdr), bytes_read;
    int status=0;
    for (unsigned i=0; i<hdr->num_items; ++i) {
        ude_item_hdr item;
        if (f_read(file,&item,sizeof(item),&bytes_read)!=FR_OK || bytes_read!=sizeof(item)) {
            status=-6;
            break;
        }
        position+=sizeof(item);
        if (position>f_size(file) || item.data_size>f_size(file)-position) {
            status=-7;
            break;
        }
        position+=item.data_size;
        unsigned index=find_item(map,count,&item);
        if (index<count) {
            if (offsets[index]==UINT16_MAX) {
                offsets[index]=used;
                used+=item.data_size;
            }
            if (f_read(file,pending+offsets[index],item.data_size,&bytes_read)!=FR_OK ||
                bytes_read!=item.data_size) {
                status=-7;
                break;
            }
        } else if (f_lseek(file,position)!=FR_OK) {
            status=-7;
            break;
        }
    }
    if (file_close(file)!=FR_OK && !status) status=-9;
    if (status) return status;
    apply_userdata(hdr,map,count,offsets,pending);
    printf("%u bytes read from userdata entry %u\n",position,entry);
    return 0;
}

int read_userdata_sd(uint8_t entry, int dry_run) {
    FIL p_file;
    ude_hdr hdr;
    unsigned int bytes_read;
    char p_filename[14];
    int retval=0, hdr_status;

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
    hdr_status = neogeo_userdata_header_status(
        &hdr, entry == SD_INIT_CONFIG_SLOT ? UDE_INITCFG : UDE_PROFILE);
    if (hdr_status != 0) {
        printf("No compatible userdata found on file\n");
        retval = hdr_status == NEOGEO_USERDATA_STOCK112 ? -8 : -5;
        goto close_file;
    }

    if (!dry_run) return read_sd_items(&p_file,&hdr,entry);
    strlcpy(target_profile_name,hdr.name,sizeof(target_profile_name));

close_file:
    if (file_close(&p_file) != FR_OK && !retval) retval=-9;
    return retval;
}

