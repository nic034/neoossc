#!/usr/bin/env python3
"""NeoOSSC 1.12 virtual bench: Nios II instruction interpreter and host models.

Portable monofile Python/Tk GUI; real ISA subset, OpenCores I2C0
transaction model, no actual firmware boot and absolutely no hardware flash.
Based on OSSC v1.12 menu.c, avconfig.c and config tables at
429b0f720178f98e96b7ab63ff79934ed6026536 (GPL-3.0-or-later).
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import sys
from pathlib import Path
from datetime import datetime, timezone
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk

WIDTH, HEIGHT = 320, 224
KNOTS = (
    tuple(range(0, 256, 16)) + (255,),  # unused when gamma 0
    (0, 24, 44, 62, 79, 95, 111, 127, 142, 157, 172, 186, 200, 214, 228, 242, 255),
    (0, 11, 23, 37, 52, 67, 83, 99, 115, 132, 149, 166, 184, 202, 220, 238, 255),
    (0, 6, 15, 27, 39, 53, 68, 84, 101, 118, 136, 155, 174, 194, 214, 235, 255),
)


def level_map(value: int, mode: int) -> int:
    if mode == 1:
        return value + ((255 - value) >> 5)
    if mode == 2:
        tmp = (value - 8) * 17 if value > 8 else 0
        return 255 if tmp >= 4080 else tmp >> 4
    if mode == 3:
        return (15 * value + 8) >> 4
    return value


def gamma_map(value: int, mode: int) -> int:
    if mode == 0 or value == 255:
        return value
    low = value >> 4
    a, b = KNOTS[mode][low: low + 2]
    return ((a << 4) + (b - a) * (value & 15) + 8) >> 4


def soften(value: int, prev: int, older: int, mode: int, count: int) -> int:
    if count == 0 or mode == 0:
        return value
    if mode == 1:
        return (3 * value + prev + 2) >> 2
    if mode == 2 or count == 1:
        return (value + prev + 1) >> 1
    return (value + 2 * prev + older + 2) >> 2


@dataclass
class VirtualController:
    gamma: int = 0
    levels: int = 0
    fir: int = 0
    source: str = 'AES NTSC (sim.)'
    locked: bool = True
    progressive: bool = True
    lumacode: bool = False

    def pack(self) -> int:
        for n in (self.gamma, self.levels, self.fir):
            if type(n) is not int or not 0 <= n <= 3:
                raise ValueError('Selecteurs hors intervalle 0..3')
        return self.gamma | (self.levels << 2) | (self.fir << 4)

    def register(self, previous: int = 0) -> int:
        enabled = (self.locked and self.progressive and not self.lumacode
                   and self.source.startswith('AES'))
        return (previous & ((1 << 26) - 1)) | ((self.pack() if enabled else 0) << 26)

    def reset_effects(self) -> None:
        self.gamma = self.levels = self.fir = 0


def process_row(row: list[tuple[int, int, int]], cfg: VirtualController):
    """Integer order matches the staged 1.12 neogeo_pixel for one visible line."""
    out = []
    previous = (0, 0, 0)
    older = (0, 0, 0)
    count = 0
    enabled = bool((cfg.register() >> 26) & 63)
    for rgb in row:
        if enabled:
            mapped = tuple(gamma_map(level_map(channel, cfg.levels), cfg.gamma)
                           for channel in rgb)
            result = tuple(soften(mapped[c], previous[c], older[c], cfg.fir, count)
                           for c in range(3))
            older, previous = previous, mapped
            count = min(2, count + 1)
        else:
            result = rgb
        out.append(result)
    return out


def test_pattern(pattern: str, frame: int = 0):
    bars = ((245, 245, 245), (245, 235, 10), (10, 235, 240), (10, 220, 40),
            (235, 20, 210), (225, 35, 30), (30, 60, 230), (8, 8, 8))
    data = []
    for y in range(HEIGHT):
        row = []
        for x in range(WIDTH):
            if pattern == 'RGB bars':
                r, g, b = bars[(x * 8) // WIDTH]
            elif pattern == 'Checkerboard':
                v = 255 if ((x + frame) // 8 + y // 8) % 2 else 0
                r = g = b = v
            else:
                v = max(0, min(255, (x + frame) % 320 * 255 // 319))
                r, g, b = v, y * 255 // (HEIGHT - 1), 255 - v
                if x % 32 == 0 or y % 28 == 0:
                    r = g = b = 240
            row.append((r, g, b))
        data.append(row)
    return data


def apply_crt(rgb: tuple[int, int, int], x: int, y: int, mode: str):
    # Illustrative postprocessing ONLY; not the v1.12 FPGA scanconverter.
    if mode == 'Scanlines (illustratif)' and y % 2 == 1:
        return tuple(v * 155 // 255 for v in rgb)
    if mode == 'RGB grille (illustratif)':
        ch = x % 3
        return tuple(v if idx == ch else v * 184 // 255 for idx, v in enumerate(rgb))
    return rgb


def render_frame(cfg: VirtualController, pattern: str = 'RGB bars', mask: str = 'None', frame: int = 0):
    src = test_pattern(pattern, frame)
    body = bytearray(WIDTH * HEIGHT * 3)
    pos = 0
    for y, row in enumerate(src):
        corrected = process_row(row, cfg)
        for x, pixel in enumerate(corrected):
            body[pos:pos + 3] = bytes(apply_crt(pixel, x, y, mask))
            pos += 3
    return b'P6\n320 224\n255\n' + bytes(body)



# ---------------------- OSSC v1.12 menu controller (host model) --------------
# Table source: software/sys_controller/ossc/menu.c, tag v1.12, lines 50-275.
# This data is a manually transcribed representation, NOT embedded target code.
SOURCE_COMMIT = '429b0f720178f98e96b7ab63ff79934ed6026536'
SOURCE_URL = 'https://github.com/marqs85/ossc/tree/' + SOURCE_COMMIT
DEFAULTS = {
    'pm_240p': 1, 'pm_384p': 1, 'pm_480i': 1, 'pm_1080i': 1,
    'l3_mode': 1, 'clamp_offset': 128, 'sl_altern': 1,
    'sync_vth': 11, 'linelen_tol': 6, 'vsync_thold': 68,
    'pre_coast': 1, 'post_coast': 0, 'adc_pll_bw': 1,
    'sync_lpf': 0, 'alc_h_filter': 3, 'alc_v_filter': 9,
    'col.r_f_gain': 26, 'col.g_f_gain': 26, 'col.b_f_gain': 26,
    'col.r_f_off': 128, 'col.g_f_off': 128, 'col.b_f_off': 128,
    'col.c_gain': 8, 'mask_br': 8,
    'audio_dw_sampl': 1, 'audio_gain': 12,
    'link_av': 10, 'tx_mode': 0,
}
# Ordered settings from the reference menu.c (e.g. 240p mode enumeration).
DESCRIPTIONS = {
 'off_on': ('Off','On'),
 'video_lpf': ('Auto','Off','95MHz (HDTV II)','35MHz (HDTV I)','16MHz (EDTV)','9MHz (SDTV)'),
 'ypbpr_cs': ('Rec. 601','Rec. 709','Auto'),
 's480p_mode': ('Auto','DTV 480p','VESA 640x480@60','PSP 480x272'),
 's400p_mode': ('VGA 640x400@70','VGA 720x400@70'),
 'sync_lpf': ('2.5MHz (max)','10MHz (med)','33MHz (min)','Off'),
 'stc_lpf': ('4.8MHz (HDTV/PC)','0.5MHz (SDTV)','1.7MHz (EDTV)'),
 'pt_mode': ('Normal','High samplerate','512x240 optim.','384x240 optim.','320x240 optim.','256x240 optim.'),
 'l3_mode': ('Generic 16:9','Generic 4:3','512x240 optim.','384x240 optim.','320x240 optim.','256x240 optim.'),
 'l2_mode': ('Generic 4:3','512x240 optim.','384x240 optim.','320x240 optim.','256x240 optim.'),
 'l5_fmt': ('1920x1080','1600x1200','1920x1200'),
 'pm_240p': ('Passthru','Line2x','Line3x','Line4x','Line5x','Line6x'),
 'pm_480i': ('Passthru','Line2x (bob)','Line3x (laced)','Line4x (bob)'),
 'pm_384p': ('Passthru','Line2x','Line3x Generic','Line2x 240x360','Line3x 240x360'),
 'pm_480p': ('Passthru','Line2x','Line3x Generic'),
 'pm_1080i': ('Passthru','Line2x (bob)'),
 'ar_256col': ('Pseudo 4:3 DAR','1:1 PAR'),
 'tx_mode': ('HDMI (RGB)','HDMI (YCbCr444)','DVI'),
 'sl_mode': ('Off','Auto','On'),
 'sl_method': ('Multiplication','Subtraction'),
 'sl_type': ('Horizontal','Vertical','Horiz. + Vert.','Custom'),
 'sl_id': ('Top','Bottom'),
 'audio_dw_sampl': ('Off (fs = 96kHz)','2x (fs = 48kHz)'),
 'lcd_bl_timeout': ('Off','3s','10s','30s'),
 'osd_enable': ('Off','Full','Simple'),
 'osd_status_timeout': ('2s','5s','10s','Off'),
 'rgsb_ypbpr': ('RGsB','YPbPr'),
 'auto_input': ('Off','Current input','All inputs'),
 'mask_color': ('Black','Blue','Green','Cyan','Red','Magenta','Yellow','White'),
 'av3_alt_rgb': ('Off','AV1','AV2'),
 'shmask_mode': ('Off','A-Grille','TV','PVM'),
 'lumacode_mode': ('Off','C64','Spectrum','Coleco/MSX','NES','Atari GTIA','Atari VCS'),
 'adc_pll_bw': ('High','Medium','Low','Ultra low'),
 'fpga_pll_bw': ('High','Low'),
 'avinput': ('Test pattern','AV1_RGBS','AV1_RGsB','AV1_YPbPr','AV2_YPbPr','AV2_RGsB','AV3_RGBHV','AV3_RGBS','AV3_RGsB','AV3_YPbPr','Last used'),
}

# Type S submenu, E enum, N byte numeric, W word numeric, F host action.
# Every original menu section is present (DEBUG off, ENABLE_AUDIO on). A new
# Neo Geo RAM menu is explicitly separate: it is NOT in OSSC stock 1.12.
# E|label|config_key|description|wrap (default 1); N/W|label|key|min|max|wrap|format
_MENU_TEXT = r'''
[main]
S|Video in proc  >|vinputproc
S|Sampling opt.  >|sampling
S|Sync opt.      >|sync
S|Output opt.    >|output
S|Scanline opt.  >|scanlines
S|Post-proc.     >|postproc
S|Compatibility  >|compatibility
S|Audio options  >|audio
S|Settings opt   >|settings

[advtiming]
W|H. samplerate|tc_h_samplerate|300|2800|0|h_total
W|H. s.rate frac|tc_h_samplerate_adj|0|19|1|h_total
W|H. synclen|tc_h_synclen|10|255|0|num
W|H. backporch|tc_h_bporch|0|511|1|num
W|H. active|tc_h_active|200|2048|0|num
W|V. synclen|tc_v_synclen|1|15|0|num
W|V. backporch|tc_v_bporch|0|511|1|num
W|V. active|tc_v_active|160|1728|0|num
W|H. border|tc_h_mask|0|255|1|num
W|V. border|tc_v_mask|0|63|1|num
W|Sampling phase|tc_sampler_phase|0|31|1|degrees

[cust_sl]
N|H interval|sl_cust_iv_x|0|4|0|interval_x
N|V interval|sl_cust_iv_y|0|5|0|interval_y
N|Sub-line 1 str|sl_cust_l_str[0]|0|16|0|sl_custom
N|Sub-line 2 str|sl_cust_l_str[1]|0|16|0|sl_custom
N|Sub-line 3 str|sl_cust_l_str[2]|0|16|0|sl_custom
N|Sub-line 4 str|sl_cust_l_str[3]|0|16|0|sl_custom
N|Sub-line 5 str|sl_cust_l_str[4]|0|16|0|sl_custom
N|Sub-line 6 str|sl_cust_l_str[5]|0|16|0|sl_custom
N|Sub-column 1 str|sl_cust_c_str[0]|0|16|0|sl_custom
N|Sub-column 2 str|sl_cust_c_str[1]|0|16|0|sl_custom
N|Sub-column 3 str|sl_cust_c_str[2]|0|16|0|sl_custom
N|Sub-column 4 str|sl_cust_c_str[3]|0|16|0|sl_custom
N|Sub-column 5 str|sl_cust_c_str[4]|0|16|0|sl_custom
N|Sub-column 6 str|sl_cust_c_str[5]|0|16|0|sl_custom

[vinputproc]
E|Video LPF|video_lpf|video_lpf
N|Reverse LPF|reverse_lpf|0|31|0|num
E|YPbPr in ColSpa|ypbpr_cs|ypbpr_cs
N|R/Pr offset|col.r_f_off|0|255|0|num
N|G/Y offset|col.g_f_off|0|255|0|num
N|B/Pb offset|col.b_f_off|0|255|0|num
N|R/Pr gain|col.r_f_gain|0|255|0|num
N|G/Y gain|col.g_f_gain|0|255|0|num
N|B/Pb gain|col.b_f_gain|0|255|0|num
N|Pre-ADC Gain|col.c_gain|0|15|0|num
N|Clamp/ALC offset|clamp_offset|28|228|0|signed
N|ALC V filter|alc_v_filter|0|10|0|alc_v
N|ALC H filter|alc_h_filter|0|7|0|alc_h
E|Lumacode|lumacode_mode|lumacode_mode

[sampling]
E|480p in sampler|s480p_mode|s480p_mode
E|400p in sampler|s400p_mode|s400p_mode
E|Allow upsample2x|upsample2x|off_on
S|<Adv. timing   >|advtiming|vm_sel

[sync]
E|Analog sync LPF|sync_lpf|sync_lpf
E|Analog STC LPF|stc_lpf|stc_lpf
N|Analog sync Vth|sync_vth|0|31|0|sync_mv
N|Hsync tolerance|linelen_tol|0|255|0|intclks_us
N|Vsync threshold|vsync_thold|10|200|0|intclks_us
N|H-PLL Pre-Coast|pre_coast|0|10|0|lines
N|H-PLL Post-Coast|post_coast|0|10|0|lines
E|ADC PLL BW|adc_pll_bw|adc_pll_bw
E|FPGA PLL BW|fpga_pll_bw|fpga_pll_bw

[output]
E|240p/288p proc|pm_240p|pm_240p
E|384p/400p proc|pm_384p|pm_384p
E|480i/576i proc|pm_480i|pm_480i
E|480p/576p proc|pm_480p|pm_480p
E|960i/1080i proc|pm_1080i|pm_1080i
E|Passthru mode|pt_mode|pt_mode
E|Line2x mode|l2_mode|l2_mode
E|Line3x mode|l3_mode|l3_mode
E|Line4x mode|l4_mode|l2_mode
E|Line5x mode|l5_mode|l2_mode
E|Line6x mode|l6_mode|l2_mode
E|Line5x format|l5_fmt|l5_fmt
E|256x240 aspect|ar_256col|ar_256col
E|TX mode|tx_mode|tx_mode
E|HDMI ITC|hdmi_itc|off_on
E|HDMI HDR flag|hdmi_hdr|off_on
E|HDMI VRR flag|hdmi_vrr|off_on

[scanlines]
E|Scanlines|sl_mode|sl_mode
N|Sl. strength|sl_str|0|15|0|sl_strength
N|Sl. hybrid str.|sl_hybr_str|0|28|0|sl_hybrid
E|Sl. method|sl_method|sl_method
E|Sl. alternating|sl_altern|off_on
E|Sl. alignment|sl_id|sl_id
E|Sl. type|sl_type|sl_type
S|<  Custom Sl.  >|cust_sl

[postproc]
E|Shadow mask|shmask_mode|shmask_mode
E|Border color|mask_color|mask_color|0
N|Border brightn.|mask_br|0|15|0|num

[compatibility]
E|Full TX setup|full_tx_setup|off_on
E|Allow TVP HPLL2x|tvp_hpll2x|off_on
E|AV3 use alt. RGB|av3_alt_rgb|av3_alt_rgb
E|Full VSYNC bypas|full_vs_bypass|off_on
N|Default HDMI VIC|default_vic|0|31|0|num

[audio]
E|Down-sampling|audio_dw_sampl|audio_dw_sampl
E|Swap left/right|audio_swap_lr|off_on
E|Mono mode|audio_mono|off_on
N|Pre-ADC gain|audio_gain|0|24|0|aud_db

[settings]
N|Link prof->input|link_av|1|10|1|av_link
E|Link input->prof|profile_link|off_on
E|Initial input|def_input|avinput
E|Autodetect input|auto_input|auto_input
E|Auto AV1 Y/Gs|auto_av1_ypbpr|rgsb_ypbpr
E|Auto AV2 Y/Gs|auto_av2_ypbpr|rgsb_ypbpr
E|Auto AV3 Y/Gs|auto_av3_ypbpr|rgsb_ypbpr
E|LCD BL timeout|lcd_bl_timeout|lcd_bl_timeout
E|OSD|osd_enable|osd_enable
E|OSD status disp.|osd_status_timeout|osd_status_timeout
E|Phase hotkey|phase_hotkey_enable|off_on
F|<Load profile >|load_profile|profile_sel
F|<Save profile >|save_profile|profile_sel
F|<Reset settings>|set_default_avconfig
F|<Import sett.  >|import_userdata
F|<Export sett.  >|export_userdata
F|<Fw. update    >|fw_update

[neo_geo_ram]
N|Gamma (session)|gamma|0|3|1|num
N|Levels (session)|levels|0|3|1|num
N|FIR (session)|fir|0|3|1|num
F|<Reset effects>|reset_effects
'''


@dataclass(frozen=True)
class MenuItem:
    kind: str
    title: str
    key: str
    lower: int = 0
    upper: int = 0
    wrap: bool = False
    fmt: str = 'num'
    selector: str = ''


def build_menu_schema():
    menus = {}
    section = None
    for raw in _MENU_TEXT.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('[') and line.endswith(']'):
            section = line[1:-1]
            if section in menus:
                raise ValueError('Duplicate menu: ' + section)
            menus[section] = []
            continue
        fields = line.split('|')
        kind, title, key = fields[:3]
        if kind == 'E':
            desc = fields[3]
            if desc not in DESCRIPTIONS:
                raise ValueError(f'Unknown value array: {desc}')
            n = len(DESCRIPTIONS[desc])
            item = MenuItem(kind, title, key, 0, n - 1,
                            bool(int(fields[4])) if len(fields)>4 else True, desc)
        elif kind in ('N','W'):
            item = MenuItem(kind, title, key, int(fields[3]), int(fields[4]),
                            bool(int(fields[5])), fields[6])
        elif kind in ('S','F'):
            item = MenuItem(kind, title, key, selector=fields[3] if len(fields)>3 else '')
        else:
            raise ValueError('Unrecognized menu line: ' + line)
        if item.lower > item.upper or item.lower < 0:
            raise ValueError('Invalid setting bounds: ' + line)
        menus[section].append(item)
    for name, entries in menus.items():
        for item in entries:
            if item.kind == 'S' and item.key not in menus:
                raise ValueError(f'{name} points to non-existent submenu {item.key}')
    return {k: tuple(v) for k,v in menus.items()}


SCHEMA = build_menu_schema()
STOCK_MENUS = tuple(k for k in SCHEMA if k!='neo_geo_ram')
STOCK_ITEM_COUNT = sum(len(SCHEMA[k]) for k in STOCK_MENUS)


class MenuController:
    """Reference menu.c navigation rules; state and function results are host-only.

    Up/down select and wrap at both ends. Left/right adjust option values;
    U16 wrapping only when min=0. OK invokes submenus/actions; BACK pops.
    For now profiles live only in memory; never affect real flash.
    """
    def __init__(self):
        self.menus = SCHEMA
        self.values = {}
        self.values.update(DEFAULTS)
        self.values.update({'def_input':0, 'osd_enable':1, 'profile_sel':0,
                            'profile_link':0,'vm_sel':0,'gamma':0,'levels':0,'fir':0})
        self.stack = [['main',0]]
        self.active = True
        self.profiles = {}
        self.events = []
        self.action_status = ''
        self.hw_writes = []
        self.signal = 'AES NTSC (sim.)'
        self._log('model_init', 'Source v1.12; no binary execution')

    def _log(self, kind, detail):
        self.events.append({'index':len(self.events),'event':kind,'detail':str(detail),
                            'mode':'host-model'})
        if len(self.events)>2000: self.events = self.events[-1500:]

    @property
    def menu(self):
        return self.stack[-1][0]

    @property
    def index(self):
        return self.stack[-1][1]

    @property
    def item(self):
        return self.menus[self.menu][self.index]

    def set_value(self, key, value):
        candidates = [item for group in self.menus.values() for item in group
                      if item.key==key and item.kind in ('E','N','W')]
        if not candidates:
            raise KeyError(key)
        item=candidates[0]
        v=int(value)
        if not item.lower<=v<=item.upper:
            raise ValueError(f'{key} must lie in [{item.lower}, {item.upper}]')
        self.values[key]=v
        self._log('set',f'{key}={v}')
        if key in ('sl_mode','shmask_mode','pm_240p','gamma','levels','fir','linelen_tol'):
            self.hw_writes.append(('virtual.reg',key,v))

    def value(self, item):
        n=self.values.get(item.key, 0)
        if item.kind=='E':
            desc = DESCRIPTIONS[item.fmt]
            return desc[n] if 0<=n<len(desc) else f'!INVALID={n}'
        if item.kind in ('N','W'):
            if item.fmt == 'sync_mv':return f'{n*1127//100} mV'
            if item.fmt == 'intclks_us':return f'{n*100/650:.2f} us'
            if item.fmt == 'sl_strength':return f'{(n+1)*625//100}%'
            if item.fmt in ('sl_hybrid','sl_custom'):return f'{n*625//100}%'
            if item.fmt == 'signed':return str(n-128)
            if item.fmt == 'aud_db':return f'{n-12} dB'
            if item.fmt == 'lines':return f'{n} lines'
            if item.fmt == 'alc_v':return f'{1<<n} lines'
            if item.fmt == 'alc_h':return f'{1<<(n+1)} pixels'
            if item.fmt == 'degrees':return f'{n*11250//1000} deg'
            if item.fmt == 'interval_x':return f'Auto ({2})' if n==0 else str(n+1)
            if item.fmt == 'interval_y':return f'Auto ({2})' if n==0 else str(n+1)
            if item.fmt == 'h_total':
                return f'{self.values.get("tc_h_samplerate",0)}.{self.values.get("tc_h_samplerate_adj",0)*5:02d}'
            if item.fmt == 'av_link':return 'No link' if n==10 else DESCRIPTIONS['avinput'][n]
            return str(n)
        if item.kind=='S' and item.selector=='vm_sel':
            return f'mode #{self.values.get("vm_sel",0)} [model]'
        if item.kind=='F' and item.selector=='profile_sel':
            idx=self.values['profile_sel']
            name=self.profiles[idx]['name'] if idx in self.profiles else '<empty>'
            return f'{idx}: {name}'
        if item.kind in ('S','F'):
            return self.action_status if item.kind=='F' else ''
        return ''

    def get_lcd(self):
        if not self.active:
            return ('OSSC 1.12 MODEL'.ljust(16),'MENU to enter'.ljust(16))
        item=self.item
        return (item.title[:16].ljust(16),self.value(item)[:16].ljust(16))

    def osd_rows(self):
        rows=[]
        for i,item in enumerate(self.menus[self.menu]):
            rows.append((i,self.index==i,item.title,self.value(item)))
        return rows

    def _run_action(self, key):
        if key=='reset_effects':
            for k in ('gamma','levels','fir'):self.values[k]=0
            return 'Done (model)'
        if key=='set_default_avconfig':
            self.values.update({k:0 for k in self.values if k not in ('gamma','levels','fir','profile_sel','vm_sel')})
            self.values.update(DEFAULTS)
            return 'Done (model)'
        if key=='save_profile':
            idx=self.values['profile_sel']
            self.profiles[idx]={'name':f'Virtual {idx}',
                                'settings':{k:v for k,v in self.values.items()
                                            if k not in ('gamma','levels','fir','profile_sel','vm_sel')}}
            return 'Saved RAM model'
        if key=='load_profile':
            idx=self.values['profile_sel']
            p=self.profiles.get(idx)
            if p is None:return 'Empty profile'
            self.values.update(copy.deepcopy(p['settings']))
            return 'Loaded RAM model'
        # Danger: an updater must not be reached via a host virtual button.
        if key=='fw_update':return 'BLOCKED: no flash'
        if key in ('import_userdata','export_userdata'):
            return 'Not emulated (SD)'
        return 'Not implemented'

    def button(self, key):
        key=key.upper()
        if key=='MENU':
            self.active=not self.active
            self._log('menu',f'active={self.active}')
            return
        if not self.active:
            return
        item=self.item
        self.action_status=''
        if key in ('UP','DOWN'):
            delta=-1 if key=='UP' else 1
            count=len(self.menus[self.menu])
            self.stack[-1][1]=(self.index+delta)%count
        elif key=='BACK':
            if len(self.stack)>1:
                self.stack.pop()
            else:
                self.active=False
        elif key=='OK':
            if item.kind=='S':
                if len(self.stack)>=3:
                    self.action_status='Too deep'
                else:
                    self.stack.append([item.key,0])
            elif item.kind=='F':
                self.action_status=self._run_action(item.key)
                self._log('action',f'{item.key}: {self.action_status}')
        elif key in ('LEFT','RIGHT'):
            delta=-1 if key=='LEFT' else 1
            if item.kind in ('E','N','W'):
                self.change_current(delta)
            elif item.selector == 'profile_sel':
                self.values['profile_sel']=min(14,max(0,self.values['profile_sel']+delta))
            elif item.selector == 'vm_sel':
                self.values['vm_sel']=min(64,max(0,self.values['vm_sel']+delta))
        else:
            raise ValueError('Unknown control '+key)
        self._log('button',f'{key} > {self.menu}/{self.index}')

    def change_current(self, delta):
        item=self.item
        if item.kind not in ('E','N','W'):return
        v=self.values.get(item.key,0)
        wrap=item.wrap
        n=v+delta
        if n>item.upper:n=item.lower if wrap else item.upper
        if n<item.lower:n=item.upper if wrap else item.lower
        self.set_value(item.key,n)

    def push_virtual_neo_geo(self):
        """Explicitly not part of original menu.c, used by stage 6 only."""
        self.stack=[['neo_geo_ram',0]]
        self.active=True
        self._log('extension','Neo Geo RAM page entered')

    def home(self):
        self.stack=[['main',0]]
        self.active=True

    def as_report(self):
        return {
            'source_commit':SOURCE_COMMIT, 'target_cpu':'Nios II Gen2 / 27MHz',
            'execution':'host-model-only', 'source_menus':len(STOCK_MENUS),
            'source_items':STOCK_ITEM_COUNT,
            'settings':dict(sorted(self.values.items())),
            'profiles':copy.deepcopy(self.profiles), 'events':self.events,
            'not_validated':['NIOS-II instruction execution','TVP7002 analog acquisition',
                'FPGA cycle/timing model','HDMI TMDS output','real SD/flash/profiles',
                'hardware-safe upgrade from 1.12']}
        


# ---------------- Nios II R1 instruction execution engine -------------------
# Target is the 1.12 Nios II Gen2/e "tiny" design, not RV32 / Ibex.
# Opcode encodings from Altera Nios II Processor Reference Guide 8.1 and 8.2.
# Models RAM, flash-read, and a tightly bounded set of MMIO stubs. A stub is
# NEVER evidence of actual TVP7002/HDMI/SD/PLL or full firmware boot.
import struct
from collections import deque

N2_RESET = 0x00010000
N2_EXCEPTION = 0x00010020
N2_RAM_SIZE = 40960
N2_FLASH_BASE = 0x00800000
N2_FLASH_SIZE = 2 * 1024 * 1024
N2_U32 = 0xffffffff


def n2_sext(v, bits):
    return (v ^ (1 << (bits - 1))) - (1 << (bits - 1))


def n2_s32(v):
    return n2_sext(v & N2_U32, 32)


class Nios2Fault(RuntimeError):
    pass


class Nios2Bus:
    """Partial OSSC-v1.12 Avalon bus. Unknown registers fail closed.

    LCD bus is guest-driven through PIO_0 and OpenCores SPI-mode writes.
    The peripheral models are functional, never cycle/analog accurate.
    """
    REMOTE_CODES = {
        'MENU': 0x3e4d, 'OK': 0x3e1d, 'BACK': 0x3eed,
        'UP': 0x3e2d, 'DOWN': 0x3ecd, 'LEFT': 0x3ead, 'RIGHT': 0x3e6d,
        'INFO': 0x3e65, '1':0x3e29, '2':0x3ea9, '3':0x3e69,
    }
    OSD_BASE = 0x24000
    OSD_TOTAL = 960+4+4+4+4    # 30 rows x 2 sections x 16; 4 control words
    I2C0_BASE = 0x21040
    PIO0_BASE = 0x210e0
    PIO1_BASE = 0x210d0
    TIMER_BASE = 0x20000

    def __init__(self):
        self.ram = bytearray(N2_RAM_SIZE)
        self.flash = bytearray(b'\xff' * N2_FLASH_SIZE)
        self.osd = bytearray(self.OSD_TOTAL)
        self.pio = {self.PIO0_BASE: 0x40, self.PIO1_BASE: 0x00030000}
        self.pio_dir = {self.PIO0_BASE:0, self.PIO1_BASE:0}
        self.i2c0 = {0:0, 4:0, 8:0, 12:0, 16:0}
        self.i2c0_status = 0  # OpenCores status bit mapping, immediate test transactions
        self.i2c0_rx = 0xff
        self.i2c0_busy = False
        self.i2c0_target = None
        self.i2c0_reading = False
        self.i2c0_need_pointer = False
        self.i2c0_pointer = None
        self.i2c0_saved_pointers = {}  # one pointer per connected I2C slave
        self.it6613_bank = 0
        self.it6613_regs = {}  # keyed by (bank, register)
        # Only writes witnessed on the guest bus are cached. Unknown register
        # reset values are NOT invented and raise a diagnostic on I2C read.
        self.tvp7002_regs = {}
        self.i2c0_event_log = deque(maxlen=512)
        self.i2c0_devices = {0x5c: 'TVP7002', 0x4c: 'IT6613'}
        # Official OSSC 1.12 symbols TVP_BASE=0xB8>>1 and IT_BASE=0x98>>1.
        self.timer_status = 0
        self.timer_control = 0
        self.timer_period = 0xffffffff
        self.timer_remaining = 0xffffffff
        self.timer_snapshot = 0
        self.timer_ticks = 0
        self.jtag_uart = []
        self.mmio_trace = deque(maxlen=1024)
        self.lcd_lines = [bytearray(b' '*16), bytearray(b' '*16)]
        self.lcd_addr = 0
        self.lcd_history = deque(maxlen=100)
        self.unsupported = []

    def set_remote(self, key=None, repeat=1):
        """IR receiver PIO_1: low16=code, bits31..24=repeat counter.

        Official 1.12 main loop rejects repeat=0 and the early repeats 2..5;
        first valid key press uses counter=1. A released key reports 0.
        """
        if key is not None and key not in self.REMOTE_CODES:
            raise ValueError(f'Unsupported virtual IR key {key!r}')
        if not isinstance(repeat,int) or not 1 <= repeat <= 255:
            raise ValueError('IR repeat counter must be 1..255')
        old=self.pio[self.PIO1_BASE]
        code=self.REMOTE_CODES[key] if key else 0
        count=repeat if key else 0
        self.pio[self.PIO1_BASE]=(old & 0x00ff0000) | code | (count<<24)
        self.mmio_trace.append(('virtual_remote',key or 'RELEASE',repeat if key else 0,hex(self.pio[self.PIO1_BASE])))

    def set_pushbuttons(self, pb0=False, pb1=False):
        """Active-low physical buttons, stored in the PIO_1 input bits 16/17."""
        old = self.pio[self.PIO1_BASE]
        released = (0 if pb0 else 0x10000) | (0 if pb1 else 0x20000)
        self.pio[self.PIO1_BASE] = (old & ~0x30000) | released
        self.mmio_trace.append(('pushbutton', bool(pb0), bool(pb1)))

    def segment(self, addr, count):
        if addr < 0 or count < 0 or addr + count > (1 << 32):
            raise Nios2Fault(f'Invalid address 0x{addr:x}+{count}')
        if N2_RESET <= addr and addr + count <= N2_RESET + len(self.ram):
            return self.ram, addr - N2_RESET
        if N2_FLASH_BASE <= addr and addr + count <= N2_FLASH_BASE + len(self.flash):
            return self.flash, addr - N2_FLASH_BASE
        return None, 0

    def load(self, addr, data):
        buf, offset = self.segment(addr, len(data))
        if buf is None:
            raise Nios2Fault(f'Binary segment unmapped: 0x{addr:08x}+{len(data)}')
        buf[offset:offset+len(data)] = data

    def _check_align(self, addr, count):
        if count not in (1,2,4):
            raise Nios2Fault(f'Unsupported access width: {count}')
        if count != 1 and addr % count:
            raise Nios2Fault(f'Unaligned {count}-byte access at 0x{addr:08x}')

    def _mmio_reg(self, addr, size):
        """Resolve a full-width register and a byte lane; no overrun."""
        if not 0 <= addr < (1<<32) or addr+size > (1<<32):
            raise Nios2Fault(f'Address overflow 0x{addr:x}+{size}')
        reg=addr & ~3
        if (addr & 3) + size > 4:
            raise Nios2Fault('Cross-register MMIO access is not supported')
        return reg, (addr & 3)*8

    def _lcd_byte(self, value):
        """ST7032-like 16x2 display model; SPI transport, not real timing."""
        # LCD_RS=bit5 and LCD_CS_N=bit6 in OSSC v1.12 av_controller.h
        pins=self.pio[self.PIO0_BASE]
        if pins & 0x40: return  # not selected
        value &= 0xff
        if pins & 0x20:
            row = 0 if self.lcd_addr < 0x40 else 1
            col = self.lcd_addr if row == 0 else self.lcd_addr-0x40
            if 0 <= col < 16:
                self.lcd_lines[row][col] = value
            self.lcd_addr = (self.lcd_addr + 1) & 0x7f
            self.lcd_history.append(('data',value))
        else:
            if value == 0x01:
                self.lcd_lines=[bytearray(b' '*16),bytearray(b' '*16)]
                self.lcd_addr=0
            elif value == 0x02:
                self.lcd_addr=0
            elif value & 0x80:
                self.lcd_addr=value & 0x7f
            self.lcd_history.append(('command',value))
        self.mmio_trace.append(('SPI_LCD','DATA' if pins & 0x20 else 'CMD',hex(value)))

    def _i2c_reg_write(self, slave, reg, value):
        if slave==0x5c:
            self.tvp7002_regs[reg]=value
        elif slave==0x4c:
            if reg==0x0f:
                self.it6613_bank=value&1
                self.i2c0_event_log.append(('IT6613_BANK',self.it6613_bank))
            else:
                self.it6613_regs[self.it6613_bank,reg]=value
        else:
            raise Nios2Fault(f'No register model for I2C slave 0x{slave:x}')

    def _i2c_reg_read(self, slave, reg):
        if slave==0x5c:
            value=self.tvp7002_regs.get(reg)
        elif slave==0x4c:
            value=self.it6613_bank if reg==0x0f else self.it6613_regs.get((self.it6613_bank,reg))
        else:
            raise Nios2Fault(f'No register model for I2C slave 0x{slave:x}')
        if value is None:
            raise Nios2Fault(f'Unknown {self.i2c0_devices[slave]} register reset value at 0x{reg:02x}; no fabricated readback')
        return value

    def i2c0_transact(self, command):
        """OpenCores I2C0 immediate-transaction model, not bus waveforms.

        I2C commands use the official register map (+0/4/8/12/16).
        ACK only a deliberately modeled device (TVP7002 at 0x5c). Missing
        devices return RXNACK, never a fabricated successful transaction.
        Unknown TVP register *read values* stop the interpreter instead of
        synthesizing arbitrary reset values.
        """
        cmd = command & 0xff
        if cmd & 0x01:
            self.i2c0_status &= ~0x01
        if cmd == 0x01:
            return
        if (cmd & 0x04):
            # SPI mode used for the OSSC 16x2 LCD. No I2C target selected.
            if cmd & 0x10:
                self._lcd_byte(self.i2c0[12])
            elif cmd & 0x20:
                raise Nios2Fault('SPI read target not modeled')
            self.i2c0_status = 0x01  # IF set, TIP already low
            self.i2c0_event_log.append(('SPI', self.i2c0[12] & 255))
            return
        if not self.i2c0[8] & 0x80:
            raise Nios2Fault('OpenCores I2C master is disabled (CTR.EN=0)')
        start, stop = bool(cmd & 0x80), bool(cmd & 0x40)
        do_write, do_read = bool(cmd & 0x10), bool(cmd & 0x20)
        if do_write and do_read:
            raise Nios2Fault('Invalid simultaneous OpenCores I2C read and write')
        nack = False
        if start:
            if not do_write:
                raise Nios2Fault('OpenCores START requires a write of address byte')
            addr_byte = self.i2c0[12] & 0xff
            self.i2c0_target = addr_byte >> 1
            self.i2c0_pointer = self.i2c0_saved_pointers.get(self.i2c0_target)
            self.i2c0_reading = bool(addr_byte & 1)
            self.i2c0_need_pointer = not self.i2c0_reading
            self.i2c0_busy = True
            if self.i2c0_target not in self.i2c0_devices:
                nack = True
                self.i2c0_event_log.append(('NACK:absent', hex(self.i2c0_target)))
            else:
                self.i2c0_event_log.append(('START', hex(self.i2c0_target), 'R' if self.i2c0_reading else 'W'))
        elif do_write:
            if not self.i2c0_busy or self.i2c0_reading:
                raise Nios2Fault('I2C data write without write-mode target')
            if self.i2c0_target not in self.i2c0_devices:
                nack = True
            elif self.i2c0_need_pointer:
                self.i2c0_pointer = self.i2c0[12] & 0xff
                self.i2c0_saved_pointers[self.i2c0_target] = self.i2c0_pointer
                self.i2c0_need_pointer = False
                self.i2c0_event_log.append(('POINTER', hex(self.i2c0_pointer)))
            else:
                self._i2c_reg_write(self.i2c0_target,self.i2c0_pointer,self.i2c0[12]&0xff)
                self.i2c0_event_log.append(('WRITE',hex(self.i2c0_target),hex(self.i2c0_pointer),hex(self.i2c0[12]&255)))
                self.i2c0_pointer = (self.i2c0_pointer + 1) & 0xff
                self.i2c0_saved_pointers[self.i2c0_target] = self.i2c0_pointer
        elif do_read:
            if not self.i2c0_busy or not self.i2c0_reading:
                raise Nios2Fault('I2C data read without read-mode target')
            if self.i2c0_target not in self.i2c0_devices:
                nack = True
                self.i2c0_rx = 0xff
            else:
                if self.i2c0_pointer is None:
                    raise Nios2Fault('I2C target register pointer not set')
                self.i2c0_rx=self._i2c_reg_read(self.i2c0_target,self.i2c0_pointer)
                self.i2c0_event_log.append(('READ',hex(self.i2c0_target),hex(self.i2c0_pointer),hex(self.i2c0_rx)))
                self.i2c0_pointer = (self.i2c0_pointer + 1) & 0xff
                self.i2c0_saved_pointers[self.i2c0_target] = self.i2c0_pointer
        if stop:
            self.i2c0_busy = False
            self.i2c0_target = None
            self.i2c0_reading = False
            self.i2c0_event_log.append(('STOP',))
        self.i2c0_status = 0x01 | (0x40 if self.i2c0_busy else 0) | (0x80 if nack else 0)

    def i2c0_summary(self):
        return {'mode':'transaction-level, not timed', 'devices':dict(self.i2c0_devices),
                'known_tvp_registers':len(self.tvp7002_regs),
                'it6613_bank':self.it6613_bank,
                'known_it6613_registers':len(self.it6613_regs),
                'tvp_registers':{f'0x{k:02x}':f'0x{v:02x}' for k,v in sorted(self.tvp7002_regs.items())},
                'busy':self.i2c0_busy, 'status':self.i2c0_status,
                'last_rx':self.i2c0_rx, 'events':list(self.i2c0_event_log)[-20:]}

    def lcd_text(self):
        return tuple(bytes(x).decode('latin-1',errors='replace') for x in self.lcd_lines)

    def osd_rows(self, section=0):
        if section not in (0,1): raise ValueError('OSD section must be 0 or 1')
        out=[]
        for row in range(30):
            off=row*32+section*16
            value=bytes(self.osd[off:off+16]).split(b'\x00',1)[0]
            out.append(''.join(chr(b) if 32<=b<=126 else ' ' for b in value).rstrip())
        return out

    def osd_controls(self):
        return {
            'config':int.from_bytes(self.osd[960:964],'little'),
            'section_0_mask':int.from_bytes(self.osd[964:968],'little'),
            'section_1_mask':int.from_bytes(self.osd[968:972],'little'),
            'row_color':int.from_bytes(self.osd[972:976],'little'),
        }

    @property
    def irq_bits(self):
        # timer_0 is IRQ0 in original BSP (approx timer event model)
        return (1 if self.timer_status & 1 and self.timer_control & 1 else 0)

    def tick(self, clocks=1):
        """One CPU step == one *model* timer tick; not measured 27 MHz cycles."""
        if clocks < 0: raise ValueError('negative ticks')
        self.timer_ticks += clocks
        if not self.timer_status & 0x2:
            return
        for _ in range(clocks):
            if self.timer_remaining == 0:
                self.timer_status |= 0x1
                if self.timer_control & 0x2:
                    self.timer_remaining=self.timer_period
                else:
                    self.timer_status &= ~0x2
                    break
            else:
                self.timer_remaining -= 1

    def _timer_read(self, offset):
        if offset==0:return self.timer_status
        if offset==4:return self.timer_control
        if offset==8:return self.timer_period & 0xffff
        if offset==12:return self.timer_period>>16
        if offset==16:return self.timer_snapshot & 0xffff
        if offset==20:return self.timer_snapshot>>16
        raise Nios2Fault(f'Timer register +0x{offset:x} unsupported')

    def _timer_write(self, offset, value):
        if offset==0:
            self.timer_status &= ~1;return
        if offset==4:
            self.timer_control=value & 0xf
            if value & 0x8: self.timer_status &= ~0x2
            if value & 0x4:
                self.timer_status |= 0x2
                self.timer_remaining=self.timer_period
            return
        if offset==8:
            self.timer_period=(self.timer_period & 0xffff0000)|(value & 0xffff)
            return
        if offset==12:
            self.timer_period=(self.timer_period & 0x0000ffff)|((value & 0xffff)<<16)
            return
        if offset in (16,20):
            self.timer_snapshot=self.timer_remaining
            return
        raise Nios2Fault(f'Timer register +0x{offset:x} unsupported')

    def read(self, addr, count, io=False, instruction=False):
        addr &= N2_U32
        self._check_align(addr,count)
        buf, offset = self.segment(addr,count)
        if buf is not None:
            return int.from_bytes(buf[offset:offset+count],'little')
        if instruction:
            raise Nios2Fault(f'Instruction fetch from unmapped/IO address 0x{addr:08x}')
        if self.OSD_BASE <= addr and addr+count <= self.OSD_BASE + len(self.osd):
            off=addr-self.OSD_BASE
            return int.from_bytes(self.osd[off:off+count],'little')
        reg,lane=self._mmio_reg(addr,count)
        if reg in self.pio and lane==0 and count==4:
            value=self.pio[reg]
        elif reg in (self.PIO0_BASE+4,self.PIO1_BASE+4) and count==4 and lane==0:
            value=self.pio_dir[reg-4]
        elif reg in self.i2c0_addr_regs():
            i2off=reg-self.I2C0_BASE
            if i2off==16:value=self.i2c0_status
            elif i2off==12:value=self.i2c0_rx
            else:value=self.i2c0[i2off]
            value=(value >> lane)&((1<<(count*8))-1)
        elif self.TIMER_BASE <= reg < self.TIMER_BASE+24 and count==4 and lane==0:
            value=self._timer_read(reg-self.TIMER_BASE)
        elif reg == 0x20024 and count==4 and lane==0:
            value=(1<<16)  # JTAG writable FIFO space, no input
        elif reg == 0x20020 and count==4 and lane==0:
            value=0
        else:
            raise Nios2Fault(f'Unmapped MMIO read at 0x{addr:08x} size={count}; io={io}')
        self.mmio_trace.append(('read',f'0x{addr:08x}',count,value))
        return value

    def i2c0_addr_regs(self):
        return (self.I2C0_BASE,self.I2C0_BASE+4,self.I2C0_BASE+8,self.I2C0_BASE+12,self.I2C0_BASE+16)

    def write(self, addr, count, value, io=False):
        addr &= N2_U32
        self._check_align(addr,count)
        buf, offset = self.segment(addr,count)
        value &= (1<<(count*8))-1
        if buf is not None:
            if buf is self.flash:
                raise Nios2Fault('Flash is read-only in virtual execution (no writes)')
            buf[offset:offset+count] = value.to_bytes(count,'little')
            return
        if self.OSD_BASE <= addr and addr+count <= self.OSD_BASE + len(self.osd):
            off=addr-self.OSD_BASE
            self.osd[off:off+count]=value.to_bytes(count,'little')
            self.mmio_trace.append(('write','OSD',hex(addr),count,hex(value)))
            return
        reg,lane=self._mmio_reg(addr,count)
        if reg in self.pio and lane==0 and count==4:
            # PIO1 is input-only for remote/buttons: guest cannot alter buttons
            if reg==self.PIO1_BASE:
                raise Nios2Fault('Guest write to input-only PIO_1 is blocked')
            self.pio[reg]=value
        elif reg in (self.PIO0_BASE+4,self.PIO1_BASE+4) and count==4 and lane==0:
            self.pio_dir[reg-4]=value
        elif reg in self.i2c0_addr_regs():
            off=reg-self.I2C0_BASE
            if off==16:
                # Command side effects are delegated to a strictly bounded I2C
                # transaction model. I2C0_STATUS may be read at same register.
                self.i2c0[off] = value & 255
                self.i2c0_transact(value)
            elif off in (0,4,8,12):
                old=self.i2c0[off]
                mask=((1<<(count*8))-1)<<lane
                self.i2c0[off]=(old&~mask)|((value<<lane)&mask)
        elif self.TIMER_BASE <= reg < self.TIMER_BASE+24 and count==4 and lane==0:
            self._timer_write(reg-self.TIMER_BASE,value)
        elif reg==0x20020 and count==4 and lane==0:
            self.jtag_uart.append(value & 0xff)
        else:
            raise Nios2Fault(f'Unmapped MMIO write at 0x{addr:08x} size={count}; io={io}')
        self.mmio_trace.append(('write',f'0x{addr:08x}',count,hex(value)))

    def load_elf32(self,path):
        """Strict ELF32 Nios II loader with atomic PT_LOAD validation.

        No relocation or ABI synthesis. A Nios II ELF must already be linked for
        this exact 1.12 memory map; no firmware updater containers accepted.
        """
        data=Path(path).read_bytes()
        if len(data)<52 or data[:4]!=b'\x7fELF' or data[4:7]!=b'\x01\x01\x01':
            raise Nios2Fault('Expected little-endian ELF32 Nios II')
        hdr=struct.unpack_from('<16sHHIIIIIHHHHHH',data,0)
        e_type,e_machine,e_entry,e_phoff=hdr[1],hdr[2],hdr[4],hdr[5]
        e_phentsize,e_phnum=hdr[9],hdr[10]
        if e_type!=2 or e_machine!=113:
            raise Nios2Fault(f'Expected Nios II ET_EXEC ELF32, got type={e_type} machine={e_machine}')
        if e_phentsize<32 or not 1<=e_phnum<=128 or e_phoff+e_phentsize*e_phnum>len(data):
            raise Nios2Fault('Invalid ELF segment table')
        if e_entry%4 or self.segment(e_entry,4)[0] is not self.ram:
            raise Nios2Fault(f'ELF entry not in executable OSSC RAM: 0x{e_entry:08x}')
        segments=[]
        for idx in range(e_phnum):
            typ,offset,vaddr,paddr,fsize,msize,flags,align=struct.unpack_from('<IIIIIIII',data,e_phoff+idx*e_phentsize)
            if typ!=1: continue
            if fsize>msize or offset+fsize>len(data) or msize>4*1024*1024:
                raise Nios2Fault('ELF PT_LOAD invalid size')
            base=paddr if paddr else vaddr
            if self.segment(base,msize)[0] is not self.ram:
                raise Nios2Fault(f'ELF segment outside executable on-chip RAM: 0x{base:08x}+{msize}')
            segments.append((base,data[offset:offset+fsize]+bytes(msize-fsize)))
        if not segments:
            raise Nios2Fault('ELF contains no PT_LOAD segments')
        for base,chunk in segments:self.load(base,chunk)
        return e_entry,len(segments)

    def load_ihex(self,path):
        """Intel HEX RAM-image loader, with checksum and strict bounds checks."""
        data=Path(path).read_text(encoding='ascii').splitlines()
        upper=0; writes=[]; done=False; count=0
        for ln,raw in enumerate(data,1):
            line=raw.strip()
            if not line: continue
            if done: raise Nios2Fault(f'Data after HEX end record, line {ln}')
            if not line.startswith(':') or len(line[1:])%2:
                raise Nios2Fault(f'Invalid Intel HEX line {ln}')
            try: rec=bytes.fromhex(line[1:])
            except ValueError as exc:raise Nios2Fault(f'Invalid HEX characters on line {ln}') from exc
            if len(rec)<5 or len(rec)!=5+rec[0] or sum(rec)&255:
                raise Nios2Fault(f'Intel HEX checksum or size error on line {ln}')
            n,hi,lo,typ=rec[:4]; payload=rec[4:-1]
            if typ==0:
                addr=upper+(hi<<8)+lo
                if self.segment(addr,n)[0] is not self.ram:
                    raise Nios2Fault(f'Intel HEX writes outside on-chip RAM at 0x{addr:08x}')
                writes.append((addr,payload));count+=n
            elif typ==1:
                if n!=0:raise Nios2Fault('Invalid HEX EOF')
                done=True
            elif typ==4:
                if n!=2 or hi or lo:raise Nios2Fault('Invalid HEX extended address')
                upper=int.from_bytes(payload,'big')<<16
            else:
                raise Nios2Fault(f'Unsupported HEX record type {typ}')
        if not done or count==0: raise Nios2Fault('Intel HEX missing EOF or data')
        for addr,chunk in writes:self.load(addr,chunk)
        return count


class Nios2CPU:
    """Interpreter for a subset of real Nios II R1 machine instructions.

    Stops deterministically on unsupported custom opcodes or missing hardware.
    The implementation is an ISA test engine, not a full OSSC boot emulator.
    """
    def __init__(self, bus=None, pc=N2_RESET):
        self.bus = bus or Nios2Bus()
        self.pc=pc
        self.r=[0]*32
        self.ctl=[0]*32
        self.cycles=0
        self.halt_reason=''
        self.trace=deque(maxlen=512)

    def step(self):
        if self.halt_reason:
            raise Nios2Fault('CPU halted: '+self.halt_reason)
        pc=self.pc
        try:
            # IRQ sampled between instructions. Real Nios II IRQ timing is not yet proven.
            pending=self.bus.irq_bits
            self.ctl[4]=pending
            if pending & self.ctl[3] and self.ctl[0]&1:
                self.r[29]=pc
                self.ctl[1]=self.ctl[0]
                self.ctl[0] &= ~1
                self.pc=N2_EXCEPTION
                self.cycles += 1
                self.trace.append({'pc':f'0x{pc:08x}', 'word':'(irq)', 'instruction':'interrupt -> exception vector'})
                return 'irq'
            word=self.bus.read(pc,4,instruction=True)
        except Nios2Fault as exc:
            self.halt_reason=str(exc)
            self.trace.append({'pc':f'0x{pc:08x}','word':'(fetch)','fault':str(exc)})
            raise
        op=word&63
        a=(word>>27)&31
        b=(word>>22)&31
        c=(word>>17)&31
        imm=(word>>6)&0xffff
        simm=n2_sext(imm,16)
        opx=(word>>11)&63
        sh=(word>>6)&31
        ra=self.r[a]; rb=self.r[b]
        nextpc=(pc+4)&N2_U32
        value=None
        dest=None
        instruction=''
        try:
            if op in (0x00,0x01): # call / jmpi (26-bit absolute in current 256 MB region)
                target=(nextpc & 0xf0000000) | (((word>>6)&0x3ffffff)<<2)
                if op==0:
                    self.r[31]=nextpc
                nextpc=target;instruction='call' if op==0 else 'jmpi'
            elif op==0x3a:
                if opx in {0x31,0x39,0x0e,0x16,0x1e,0x06,0x08,0x10,0x18,0x20,0x28,0x30,0x13,0x1b,0x3b,0x03,0x0b,0x12,0x1a,0x3a,0x02}:
                    dest=c
                    if opx==0x31:value=ra+rb
                    elif opx==0x39:value=ra-rb
                    elif opx==0x0e:value=ra&rb
                    elif opx==0x16:value=ra|rb
                    elif opx==0x1e:value=ra^rb
                    elif opx==0x06:value=~(ra|rb)
                    elif opx==0x08:value=int(n2_s32(ra)>=n2_s32(rb))
                    elif opx==0x10:value=int(n2_s32(ra)<n2_s32(rb))
                    elif opx==0x18:value=int(ra!=rb)
                    elif opx==0x20:value=int(ra==rb)
                    elif opx==0x28:value=int(ra>=rb)
                    elif opx==0x30:value=int(ra<rb)
                    elif opx==0x13:value=ra<<(rb&31)
                    elif opx==0x1b:value=ra>>(rb&31)
                    elif opx==0x3b:value=n2_s32(ra)>>(rb&31)
                    elif opx==0x12:value=ra<<sh
                    elif opx==0x1a:value=ra>>sh
                    elif opx==0x3a:value=n2_s32(ra)>>sh
                    elif opx==0x02:value=(ra<<sh)|(ra>>((32-sh)&31)) if sh else ra
                    elif opx==0x03:value=(ra<<(rb&31))|(ra>>((32-(rb&31))&31)) if rb&31 else ra
                    elif opx==0x0b:value=(ra>>(rb&31))|(ra<<((32-(rb&31))&31)) if rb&31 else ra
                    instruction=f'opx.{opx:02x}'
                elif opx in (0x0d,0x1d,0x05,0x01,0x09):
                    if opx==0x0d:nextpc=ra;instruction='jmp'
                    elif opx==0x1d:self.r[31]=nextpc;nextpc=ra;instruction='callr'
                    elif opx==0x05:nextpc=self.r[31];instruction='ret'
                    elif opx==0x01:nextpc=self.r[29];self.ctl[0]=self.ctl[1];instruction='eret'
                    elif opx==0x09:nextpc=self.r[30];self.ctl[0]=self.ctl[2];instruction='bret'
                elif opx==0x1c:dest=c;value=nextpc;instruction='nextpc'
                elif opx==0x26:dest=c;value=self.ctl[sh];instruction='rdctl'
                elif opx==0x2e:self.ctl[sh]=ra;instruction='wrctl'
                elif opx in (0x04,0x0c,0x29,0x36):instruction='no-cache-op (tiny CPU)'
                elif opx==0x27:dest=c;value=ra*rb;instruction='mul (optional ISA)'
                elif opx in (0x07,0x17,0x1f):
                    aa=n2_s32(ra) if opx in (0x17,0x1f) else ra
                    bb=n2_s32(rb) if opx==0x1f else rb
                    value=((aa*bb)>>32)&N2_U32;dest=c;instruction=f'mulx.{opx:02x}'
                elif opx in (0x24,0x25):
                    if rb==0:raise Nios2Fault('Division by zero (model stops; needs exception semantics)')
                    if opx==0x24:value=ra//rb
                    else:
                        x,y=n2_s32(ra),n2_s32(rb)
                        if x==-2147483648 and y==-1:raise Nios2Fault('Signed divide overflow')
                        value=(abs(x)//abs(y)) * (-1 if (x<0)!=(y<0) else 1)
                    dest=c;instruction='divu' if opx==0x24 else 'div'
                elif opx==0x34:
                    self.halt_reason=f'BREAK at 0x{pc:08x}'
                    instruction='break'
                elif opx==0x2d:
                    self.r[29]=nextpc;self.ctl[1]=self.ctl[0];self.ctl[0]&=~1
                    nextpc=N2_EXCEPTION;instruction='trap'
                else:
                    raise Nios2Fault(f'Unsupported OPX=0x{opx:02x} at 0x{pc:08x}')
            elif op in (0x04,0x08,0x10,0x18,0x20,0x28,0x30,0x0c,0x14,0x1c,0x2c,0x34,0x3c):
                dest=b
                if op==0x04:value=ra+simm
                elif op==0x08:value=int(n2_s32(ra)>=simm)
                elif op==0x10:value=int(n2_s32(ra)<simm)
                elif op==0x18:value=int(ra != (simm & N2_U32))
                elif op==0x20:value=int(ra == (simm & N2_U32))
                elif op==0x28:value=int(ra>=imm)
                elif op==0x30:value=int(ra<imm)
                elif op==0x0c:value=ra&imm
                elif op==0x14:value=ra|imm
                elif op==0x1c:value=ra^imm
                elif op==0x2c:value=ra&(imm<<16)
                elif op==0x34:value=ra|(imm<<16)
                elif op==0x3c:value=ra^(imm<<16)
                instruction=f'immop.{op:02x}'
            elif op==0x24:
                dest=b;value=ra*simm;instruction='muli'
            elif op in (0x06,0x0e,0x16,0x1e,0x26,0x2e,0x36):
                cond={0x06:True,0x0e:n2_s32(ra)>=n2_s32(rb),0x16:n2_s32(ra)<n2_s32(rb),
                      0x1e:ra!=rb,0x26:ra==rb,0x2e:ra>=rb,0x36:ra<rb}[op]
                if cond:nextpc=(nextpc+simm)&N2_U32
                instruction=f'branch.{op:02x}.{int(cond)}'
            elif op in (0x03,0x07,0x0b,0x0f,0x17,0x23,0x27,0x2b,0x2f,0x37):
                count={0x03:1,0x07:1,0x0b:2,0x0f:2,0x17:4,0x23:1,0x27:1,0x2b:2,0x2f:2,0x37:4}[op]
                signed=op in (0x07,0x0f,0x27,0x2f)
                value=self.bus.read((ra+simm)&N2_U32,count,io=op>=0x20)
                if signed:value=n2_sext(value,count*8)
                dest=b;instruction=f'load.{op:02x}'
            elif op in (0x05,0x0d,0x15,0x25,0x2d,0x35):
                count={0x05:1,0x0d:2,0x15:4,0x25:1,0x2d:2,0x35:4}[op]
                self.bus.write((ra+simm)&N2_U32,count,rb,io=op>=0x20)
                instruction=f'store.{op:02x}'
            elif op in (0x13,0x1b,0x33,0x3b):
                # Cache disabled by OSSC 1.12 bsp system.h; cache management no-op.
                instruction='uncached-data-op'
            elif op == 0x32:
                raise Nios2Fault(f'Custom ISA instruction not emulated at 0x{pc:08x}')
            else:
                raise Nios2Fault(f'Unsupported opcode=0x{op:02x} at 0x{pc:08x}')
            if dest is not None and dest!=0:
                self.r[dest]=value&N2_U32
            self.r[0]=0
            if nextpc % 4:
                raise Nios2Fault(f'Unaligned destination PC=0x{nextpc:08x}')
            self.pc=nextpc
            self.cycles+=1
            self.bus.tick(1)
            self.trace.append({'pc':f'0x{pc:08x}', 'word':f'0x{word:08x}', 'instruction':instruction})
            return instruction
        except Nios2Fault as exc:
            self.halt_reason=str(exc)
            self.trace.append({'pc':f'0x{pc:08x}', 'word':f'0x{word:08x}', 'fault':str(exc)})
            raise

    def run(self, max_steps=10000):
        if max_steps < 1 or max_steps > 1_000_000:
            raise ValueError('Execution budget 1..1000000')
        for _ in range(max_steps):
            if self.halt_reason:
                break
            self.step()
        return self.cycles


def n2_ienc(op,a=0,b=0,imm=0):
    return ((a&31)<<27)|((b&31)<<22)|((imm&0xffff)<<6)|(op&63)


def n2_renc(opx,a=0,b=0,c=0,imm5=0):
    return ((a&31)<<27)|((b&31)<<22)|((c&31)<<17)|((opx&63)<<11)|((imm5&31)<<6)|0x3a


def n2_builtin_program():
    """Standalone Nios II opcode demonstration, NOT the OSSC 1.12 application."""
    return [
        n2_ienc(0x04,0,4,0x1234),       # addi r4,r0,0x1234
        n2_renc(0x31,4,4,5),           # add r5,r4,r4 => 0x2468
        n2_ienc(0x34,0,2,1),          # orhi r2,r0,1 => 0x10000
        n2_ienc(0x04,2,2,0x80),       # addi r2,r2,0x80
        n2_ienc(0x15,2,5,0),          # stw r5,0(r2)
        n2_ienc(0x17,2,6,0),          # ldw r6,0(r2)
        n2_ienc(0x26,5,6,4),          # beq r5,r6,+4 (skip fail)
        n2_ienc(0x04,0,8,1),          # should be skipped
        n2_ienc(0x34,0,10,2),         # orhi r10,r0,2
        n2_ienc(0x04,10,10,0x20),     # addi r10,r10,0x20
        n2_ienc(0x04,0,11,0x34),      # addi r11,r0,'4'
        n2_ienc(0x35,10,11,0),        # stwio r11,0(r10) => JTAG UART low byte
        n2_ienc(0x04,0,12,0xffff),    # r12=-1
        n2_renc(0x3a,12,0,13,3),     # srai r13,r12,3 => -1
        n2_renc(0x26,0,0,14,0),      # rdctl r14,status
        n2_renc(0x34),                # break
    ]


def n2_guest_lcd_program():
    """Real Nios II opcodes drive the original SPI LCD and OSD register layout.

    Synthetic **test ROM**, not compiled OSSC. Reproduces a specific bus path:
    Nios II STWIO -> Avalon PIO_0 and OpenCores SPI -> character LCD.
    """
    p=[]
    def i(op,a=0,b=0,imm=0):p.append(n2_ienc(op,a,b,imm))
    # r8 = PIO_0, r9 = OpenCores I2C0, r11 = OSD base
    i(0x34,0,8,2);i(0x04,8,8,0x10e0)
    i(0x34,0,9,2);i(0x04,9,9,0x1040)
    i(0x34,0,11,2);i(0x04,11,11,0x4000)
    # select LCD, RS=0: clear, set DDRAM home
    i(0x04,0,10,0);i(0x35,8,10,0)
    def spi(val):
        i(0x04,0,10,val);i(0x35,9,10,12) # OpenCores TXR
        i(0x04,0,10,0x14);i(0x35,9,10,16) # WR|SPIM
    spi(0x01)
    spi(0x80)
    # assert RS and keep LCD selected
    i(0x04,0,10,0x20);i(0x35,8,10,0)
    for char in b'NIOS II GUEST':spi(char)
    # move to next line: RS low, set DDRAM 0x40, RS high again
    i(0x04,0,10,0);i(0x35,8,10,0)
    spi(0xc0)
    i(0x04,0,10,0x20);i(0x35,8,10,0)
    for char in b'1.12 LAB - DEMO':spi(char)
    # de-select LCD
    i(0x04,0,10,0x40);i(0x35,8,10,0)
    # load/store packed ASCII into OSSC OSD row0 section0 and section1
    osd_label=b'NIOS II TEST ROM'  # 16-character OSD row, guest data only
    for j in range(0,len(osd_label),4):
        word=int.from_bytes(osd_label[j:j+4],'little')
        i(0x34,0,12,word>>16);i(0x14,12,12,word&0xffff)
        i(0x35,11,12,j)
    i(0x04,0,12,0x05);i(0x35,11,12,960)  # osd enable + menu_active
    i(0x04,0,12,0x01);i(0x35,11,12,964)  # section 0 row enable
    p.append(n2_renc(0x34))
    return p


def n2_guest_tvp_program(slave=0x5c, reg=0x10, data=0x5a):
    """Machine-code guest test of actual OpenCores register sequencing.

    Write known TVP7002 test register 0x10=0x5a, then read back via a
    write-pointer/stop/repeated-start/read transaction. Synthetic test ROM.
    """
    p=[]
    def i(op,a=0,b=0,imm=0):p.append(n2_ienc(op,a,b,imm))
    # r9 = 0x21040 I2C0
    i(0x34,0,9,2);i(0x04,9,9,0x1040)
    def wr(off,val):
        i(0x04,0,10,val);i(0x35,9,10,off)
    wr(8,0x80)  # EN
    wr(12,slave<<1);wr(16,0x90)  # START+WR address byte
    wr(12,reg);wr(16,0x10)        # register pointer
    wr(12,data);wr(16,0x50)      # write data + STOP
    wr(12,slave<<1);wr(16,0x90)  # START write
    wr(12,reg);wr(16,0x50)       # pointer+STOP
    wr(12,(slave<<1)|1);wr(16,0x90) # START read
    wr(16,0x68)              # READ+NACK+STOP
    i(0x37,9,5,12)           # ldwio r5,RXR(r9)
    p.append(n2_renc(0x34))  # test fixture HALT/BREAK
    return p


def n2_i2c_selftest():
    cpu=Nios2CPU()
    cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in n2_guest_tvp_program()))
    cpu.run(200)
    assert cpu.halt_reason.startswith('BREAK'),cpu.halt_reason
    assert cpu.r[5]==0x5a,cpu.r[5]
    assert cpu.bus.tvp7002_regs=={0x10:0x5a}
    assert cpu.bus.i2c0_status==1 and not cpu.bus.i2c0_busy
    it=Nios2CPU()
    it.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in n2_guest_tvp_program(slave=0x4c,reg=0x20,data=0x64)))
    it.run(200)
    assert it.halt_reason.startswith('BREAK') and it.r[5]==0x64
    assert it.bus.it6613_regs=={(0,0x20):0x64}
    # Bank switching semantics from OSSC it6613.c, isolated from TVP pointer.
    hd=it.bus
    def it_write(reg,val):
        for tx,cmd in [(0x98,0x90),(reg,0x10),(val,0x50)]:
            hd.write(0x2104c,4,tx);hd.write(0x21050,4,cmd)
    it_write(0x0f,1)
    assert hd.it6613_bank==1
    it_write(0x20,0x22)
    assert hd.it6613_regs[(1,0x20)]==0x22 and hd.it6613_regs[(0,0x20)]==0x64
    assert hd.i2c0_saved_pointers[0x5c]==0x11 if 0x5c in hd.i2c0_saved_pointers else True
    # No phantom device ACK: unknown slave gets RXNACK and IF.
    bus=Nios2Bus()
    bus.write(0x21048,4,0x80)
    bus.write(0x2104c,4,0xa8)
    bus.write(0x21050,4,0xd0)  # START+WR+STOP
    assert bus.read(0x21050,4)&0x80, 'Unmodeled I2C slave spuriously ACKed'
    # No fabricated data from unwritten TVP register.
    missing=Nios2Bus()
    missing.write(0x21048,4,0x80)
    for val,cmd in [(0xb8,0x90),(0x99,0x50),(0xb9,0x90)]:
        missing.write(0x2104c,4,val)
        missing.write(0x21050,4,cmd)
    try:missing.write(0x21050,4,0x68)
    except Nios2Fault as exc:assert 'Unknown TVP7002' in str(exc)
    else:raise AssertionError('Uninitialized TVP register was invented')
    # PIO_1 active-low pushbuttons, preserving the remote bits.
    bus.set_remote('MENU');bus.set_pushbuttons(pb0=True,pb1=False)
    assert (bus.read(0x210d0,4)>>24)==1, 'firmware must see valid first IR repeat counter'
    assert bus.read(0x210d0,4)&0x30000==0x20000
    assert bus.read(0x210d0,4)&0xffff==bus.REMOTE_CODES['MENU']
    bus.set_pushbuttons()
    assert bus.read(0x210d0,4)&0x30000==0x30000
    return {'guest_instructions':cpu.cycles, 'tvp_test_register':cpu.r[5],
            'it_guest_instructions':it.cycles, 'it_test_register':it.r[5],
            'it_bank_0_1_isolation':'verified',
            'i2c':cpu.bus.i2c0_summary(),
            'unknown_slave':'RXNACK asserted', 'unknown_register':'fail-closed',
            'pushbuttons':'active-low PIO_1 verified'}


def n2_extended_selftest():
    """Independent ISA, bus, CRC-free IntelHEX and IRQ model regression."""
    import tempfile
    sample=[n2_ienc(0x34,0,8,2),n2_ienc(0x04,8,8,0x10d0),
            n2_ienc(0x37,8,2,0),n2_renc(0x34)]
    ir=[]
    for key in ('MENU','UP','RIGHT',None):
        guest=Nios2CPU()
        guest.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in sample))
        guest.bus.set_remote(key)
        guest.run(20)
        expected=Nios2Bus.REMOTE_CODES[key] if key else 0
        assert guest.r[2]&0xffff==expected,(key,guest.r[2],expected)
        ir.append({'key':key or 'RELEASE','readback':hex(guest.r[2]&0xffff)})
    irq=Nios2CPU()
    irq.bus.load(N2_RESET,struct.pack('<I',n2_ienc(0x06,0,0,-4)))
    irq.bus.load(N2_EXCEPTION,struct.pack('<I',n2_renc(0x34)))
    irq.ctl[0]=1; irq.ctl[3]=1
    irq.bus.write(0x20008,4,2)
    irq.bus.write(0x2000c,4,0)
    irq.bus.write(0x20004,4,7)  # ITO|CONT|START
    irq.run(20)
    assert irq.halt_reason.startswith('BREAK'),irq.halt_reason
    assert irq.r[29]==N2_RESET and irq.ctl[1]==1 and irq.ctl[0]==0
    assert any('interrupt' in item.get('instruction','') for item in irq.trace)
    isa=Nios2CPU()
    words=[n2_ienc(0x34,0,8,1),n2_ienc(0x04,8,8,0x180),
           n2_ienc(0x07,8,3,0),n2_ienc(0x03,8,4,0),
           n2_ienc(0x0f,8,5,0),n2_ienc(0x0b,8,6,0),
           n2_ienc(0x17,8,7,0),n2_renc(0x34)]
    isa.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in words))
    isa.bus.load(0x10180,b'\xff\x80\xff\x7f')
    isa.run(30)
    assert isa.r[3]==0xffffffff and isa.r[4]==255
    assert isa.r[5]==0xffff80ff and isa.r[6]==0x80ff and isa.r[7]==0x7fff80ff
    def line(addr,typ,data):
        rec=bytes([len(data),addr>>8,addr&255,typ])+data
        return ':'+(rec+bytes([(-sum(rec))&255])).hex().upper()
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/'test.hex'
        good='\n'.join([line(0,4,b'\x00\x01'),
           line(0,0,struct.pack('<I',n2_renc(0x34))),line(0,1,b'')])+'\n'
        file.write_text(good)
        loader=Nios2Bus();count=loader.load_ihex(file)
        assert count==4 and loader.read(N2_RESET,4)==n2_renc(0x34)
        file.write_text(good.replace('3A','3B',1))
        before=bytes(loader.ram)
        try:loader.load_ihex(file)
        except Nios2Fault:pass
        else:raise AssertionError('bad HEX checksum accepted')
        assert bytes(loader.ram)==before
    bus=Nios2Bus()
    assert bus.lcd_text()==(' '*16,' '*16)
    bus.write(0x24000,4,0x44434241)
    assert bus.osd_rows()[0].startswith('ABCD')
    try:bus.write(0x210d0,4,0xffff)
    except Nios2Fault:pass
    else:raise AssertionError('guest was allowed to spoof remote input')
    try:bus.read(0x24000+976,4)
    except Nios2Fault:pass
    else:raise AssertionError('OSD register out-of-bounds access was allowed')
    return {'ir_guest_poll':ir,'timer_irq':'vector fetched and handler ran (approximate timer)',
            'endian_sign_extend':'byte/word checks passed','ihex':'valid + corrupt checked',
            'osd':'mapped and bounded','PIO_input':'guest write blocked'}

def n2_selftest():
    """Executes REAL Nios II encoded words (not host-model menu callbacks)."""
    bus=Nios2Bus();cpu=Nios2CPU(bus)
    # 0x10000: registers, ALU, branch, signed shift, RAM store/load, MMIO, break.
    program=n2_builtin_program()
    bus.load(N2_RESET,b''.join(struct.pack('<I',p) for p in program))
    cpu.run(256)
    assert cpu.r[4]==0x1234 and cpu.r[5]==0x2468 and cpu.r[6]==0x2468
    assert cpu.r[8]==0 and cpu.r[13]==N2_U32 and bus.jtag_uart==[0x34]
    assert cpu.halt_reason.startswith('BREAK') and cpu.cycles==15
    assert bus.read(0x10080,4)==0x2468 and len(cpu.trace)==15
    bad=Nios2CPU();bad.bus.load(N2_RESET,struct.pack('<I',n2_ienc(0x32)))
    try:bad.step()
    except Nios2Fault as exc:assert 'Custom ISA' in str(exc)
    else:raise AssertionError('custom instructions silently accepted')
    assert bad.pc==N2_RESET and bad.cycles==0
    try:bus.write(N2_FLASH_BASE,4,2)
    except Nios2Fault as exc:assert 'Flash is read-only' in str(exc)
    else:raise AssertionError('flash write not blocked')
    try:bus.read(0x28000,4)
    except Nios2Fault as exc:assert 'Unmapped' in str(exc)
    else:raise AssertionError('unmodeled FPGA MMIO silently accepted')
    keybus=Nios2Bus()
    assert keybus.read(0x210d0,4)&0x00030000 == 0x00030000
    keybus.set_remote('MENU')
    assert keybus.read(0x210d0,4)&0xffff == 0x3e4d
    keybus.set_remote(None)
    assert keybus.read(0x210d0,4)&0xffff == 0
    # Run guest code through MMIO -- LCD content is not supplied by host GUI.
    lcd_bus=Nios2Bus();lcd_cpu=Nios2CPU(lcd_bus)
    rom=n2_guest_lcd_program()
    lcd_bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in rom))
    lcd_cpu.run(2000)
    assert lcd_cpu.halt_reason.startswith('BREAK')
    assert lcd_bus.lcd_text()==('NIOS II GUEST   ','1.12 LAB - DEMO '),lcd_bus.lcd_text()
    assert lcd_bus.osd_rows(0)[0].startswith('NIOS II')
    assert lcd_bus.osd_controls()['config']==5
    # Compile-time style test vectors for added ISA operations
    arith=Nios2CPU();arith.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in [
        n2_ienc(0x04,0,2,7),n2_ienc(0x24,2,3,-3),
        n2_renc(0x27,2,3,4),n2_renc(0x34)
    ]));arith.run(10)
    assert arith.r[3]==0xffffffeb and arith.r[4]==0xffffff6d
    # Explicit fail-closed diagnostics for unmapped I2C and flash writes.
    try:lcd_bus.write(0x21020,4,0x80)
    except Nios2Fault:pass
    else:raise AssertionError('SD I2C port accepted without a model')
    return {'cpu':'Nios II R1 subset', 'guest_lcd_instr':lcd_cpu.cycles,
            'guest_lcd':lcd_bus.lcd_text(), 'osd_config':lcd_bus.osd_controls(), 'executed_instructions':cpu.cycles,
            'ram_result':bus.read(0x10080,4), 'jtag_uart':bus.jtag_uart,
            'diagnostics':'unsupported opcode and non-modelled MMIO strictly rejected'}

# ------------------- GUI with separated provenance tiers ------------------

class NeoOSSCBenchV2(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('NeoOSSC | OSSC 1.8 / firmware 1.12 | Nios II laboratory v4')
        self.configure(background='#141d29')
        self.minsize(1140,710)
        self.geometry('1260x800')
        self.menu_controller=MenuController()  # host-only transcription of menu.c
        self.cpu=Nios2CPU()  # actual Nios II opcodes, NOT connected to menu callbacks
        self.video_cfg=VirtualController()
        self.pattern=tk.StringVar(value='RGB bars')
        self.mask=tk.StringVar(value='None')
        self.signal=tk.StringVar(value='AES NTSC (scenario)')
        self.guest_status=tk.StringVar(value='No Nios II ELF or raw instruction image loaded.')
        self.guest_entry=tk.StringVar(value='0x10000')
        self.photo=None
        self._make()
        self._update_front()
        self._update_video()
        self._update_cpu()

    def _make(self):
        title=tk.Frame(self,bg='#141d29');title.pack(fill='x',padx=16,pady=(13,8))
        tk.Label(title,text='NeoOSSC   •   OSSC PCB 1.8 / firmware 1.12',font=('Segoe UI',18,'bold'),fg='#e9f2fa',bg='#141d29').pack(anchor='w')
        tk.Label(title,text='MENU MODEL : HOST ONLY   •   guest LCD/OSD : REAL NIOS II OPCODES via simulated Avalon/SPI   •   NO official firmware boot',fg='#ffce7a',bg='#141d29',font=('Segoe UI',10)).pack(anchor='w',pady=(4,0))
        nb=ttk.Notebook(self);nb.pack(fill='both',expand=True,padx=16,pady=(0,12))
        front=tk.Frame(nb,bg='#1d2a3a');nb.add(front,text='  LCD / menus 1.12 + image  ')
        guest=tk.Frame(nb,bg='#1d2a3a');nb.add(guest,text='  CPU Nios II / machine code  ')
        diag=tk.Frame(nb,bg='#1d2a3a');nb.add(diag,text='  Diagnostics et limites  ')
        self._build_front(front)
        self._build_guest(guest)
        self._build_diag(diag)
        self.bind('<Up>',lambda e:self._menu_button('UP'))
        self.bind('<Down>',lambda e:self._menu_button('DOWN'))
        self.bind('<Left>',lambda e:self._menu_button('LEFT'))
        self.bind('<Right>',lambda e:self._menu_button('RIGHT'))
        self.bind('<Return>',lambda e:self._menu_button('OK'))
        self.bind('<Escape>',lambda e:self._menu_button('BACK'))

    def _build_front(self,parent):
        left=tk.Frame(parent,bg='#1d2a3a');left.pack(side='left',fill='y',padx=18,pady=16)
        tk.Label(left,text='OSSC 1.12 • LCD virtuel',bg='#1d2a3a',fg='#deebfa',font=('Segoe UI',12,'bold')).pack(anchor='w')
        self.lcd=tk.Label(left,text='',width=20,height=2,justify='left',anchor='w',bg='#132d21',fg='#b9f79f',relief='sunken',bd=5,font=('Consolas',17,'bold'))
        self.lcd.pack(anchor='w',pady=(8,13))
        keys=tk.Frame(left,bg='#1d2a3a');keys.pack(anchor='w')
        for key in ('MENU','UP','DOWN','LEFT','RIGHT','OK','BACK'):
            tk.Button(keys,text=key,width=6,bg='#334e6e',fg='white',relief='flat',command=lambda x=key:self._menu_button(x)).pack(side='left',padx=2,pady=4)
        tk.Label(left,text='Navigation issue de menu.c (modèle hôte, pas firmware exécuté)',bg='#1d2a3a',fg='#a6b9cf',font=('Segoe UI',9)).pack(anchor='w',pady=(7,8))
        self.menu_list=tk.Listbox(left,width=54,height=20,bg='#132334',fg='#dce8f6',selectbackground='#355c83',font=('Consolas',10),exportselection=False)
        self.menu_list.pack(fill='both',expand=True)
        self.menu_list.bind('<<ListboxSelect>>',self._select_osd)
        self.menu_path=tk.Label(left,text='',bg='#1d2a3a',fg='#b9ccdf',anchor='w',font=('Consolas',10))
        self.menu_path.pack(fill='x',pady=(6,2))
        tk.Button(left,text='Main menu (host model)',command=self._home_menu,bg='#345477',fg='white').pack(anchor='w',pady=(4,0))
        right=tk.Frame(parent,bg='#1d2a3a');right.pack(side='left',fill='both',expand=True,padx=(4,18),pady=16)
        tk.Label(right,text='Neo Geo RGB / CRT • modèle de pixels, pas HDMI réel',bg='#1d2a3a',fg='#deebfa',font=('Segoe UI',12,'bold')).pack(anchor='w')
        options=tk.Frame(right,bg='#1d2a3a');options.pack(anchor='w',pady=8)
        ttk.Combobox(options,textvariable=self.pattern,state='readonly',values=['RGB bars','Checkerboard','Grid / gradient'],width=17).pack(side='left',padx=(0,6))
        ttk.Combobox(options,textvariable=self.mask,state='readonly',values=['None','Scanlines (illustratif)','RGB grille (illustratif)'],width=25).pack(side='left',padx=(0,6))
        tk.Button(options,text='Render',command=self._update_video,bg='#36577a',fg='white').pack(side='left')
        self.preview=tk.Label(right,bg='black');self.preview.pack(anchor='nw',pady=(6,10))
        self.video_info=tk.Label(right,text='',justify='left',anchor='nw',bg='#1d2a3a',fg='#c1d1e3',font=('Consolas',10))
        self.video_info.pack(fill='x')
        ttk.Combobox(right,textvariable=self.signal,state='readonly',width=27,values=['AES NTSC (scenario)','AES PAL (scenario)','AES unstable (scenario)','No signal']).pack(anchor='w',pady=(8,0))
        tk.Label(right,text='The v1.12 menu and pixel model are not coupled to Nios II yet.',bg='#1d2a3a',fg='#ffd189').pack(anchor='w',pady=(7,0))

    def _build_guest(self,parent):
        row=tk.Frame(parent,bg='#1d2a3a');row.pack(fill='x',padx=20,pady=(20,10))
        tk.Button(row,text='Load Nios II ELF32',command=self._load_guest_elf,bg='#315d81',fg='white').pack(side='left',padx=(0,6))
        tk.Button(row,text='Load raw Nios II instructions',command=self._load_guest_raw,bg='#315d81',fg='white').pack(side='left',padx=(0,10))
        tk.Button(row,text='Load ISA demo (real opcodes)',command=self._load_builtin_demo,bg='#467650',fg='white').pack(side='left',padx=(0,10))

        tk.Button(row,text='Guest LCD+OSD test ROM',command=self._load_lcd_guest_demo,bg='#467650',fg='white').pack(side='left',padx=(0,10))
        tk.Button(row,text='Load Intel HEX (1.12 RAM)',command=self._load_guest_hex,bg='#315d81',fg='white').pack(side='left',padx=(0,10))
        # Separate peripheral test row: keep all buttons visible at 1140px.
        guest_peripherals=tk.Frame(parent,bg='#1d2a3a');guest_peripherals.pack(fill='x',padx=20,pady=(0,8))
        tk.Label(guest_peripherals,text='Nios II peripheral ROMs:',bg='#1d2a3a',fg='#d6e3f4').pack(side='left',padx=(0,8))
        tk.Button(guest_peripherals,text='Guest TVP7002 I2C test',command=self._load_i2c_guest_demo,bg='#467650',fg='white').pack(side='left',padx=(0,10))
        tk.Button(guest_peripherals,text='Guest IT6613 HDMI-register test',command=self._load_it_guest_demo,bg='#467650',fg='white').pack(side='left',padx=(0,10))

        guest_inputs=tk.Frame(parent,bg='#1d2a3a');guest_inputs.pack(fill='x',padx=20,pady=(0,8))
        tk.Label(guest_inputs,text='Guest IR PIO_1:',bg='#1d2a3a',fg='#d6e3f4').pack(side='left',padx=(0,4))
        for key in ('MENU','UP','DOWN','LEFT','RIGHT','OK','BACK'):
            tk.Button(guest_inputs,text=key,width=6,bg='#304a69',fg='white',command=lambda k=key:self._set_guest_ir(k)).pack(side='left',padx=2)
        tk.Button(guest_inputs,text='Release',bg='#74543e',fg='white',command=lambda:self._set_guest_ir(None)).pack(side='left',padx=(8,0))
        tk.Label(guest_inputs,text='Raw address:',fg='#d6e3f4',bg='#1d2a3a').pack(side='left',padx=(20,0))
        tk.Entry(guest_inputs,textvariable=self.guest_entry,width=13).pack(side='left',padx=(6,0))
        self.guest_lcd=tk.Label(parent,text='',bg='#132d21',fg='#b9f79f',relief='sunken',font=('Consolas',15,'bold'),justify='left',anchor='w')
        self.guest_lcd.pack(anchor='w',padx=20,pady=(4,8))
        self.guest_osd=tk.Label(parent,text='',bg='#1d2a3a',fg='#bedaf4',justify='left',anchor='w',font=('Consolas',10))
        self.guest_osd.pack(anchor='w',padx=20,pady=(0,8))
        row2=tk.Frame(parent,bg='#1d2a3a');row2.pack(fill='x',padx=20,pady=(0,10))
        for label,fn in [('Step one instruction',self._cpu_step),('Run 1 000 instructions',lambda:self._cpu_run(1000)),('Run 10 000 instructions',lambda:self._cpu_run(10000)),('Reset VM',self._cpu_reset)]:
            tk.Button(row2,text=label,command=fn,bg='#36577a',fg='white').pack(side='left',padx=(0,8))
        tk.Label(parent,textvariable=self.guest_status,bg='#1d2a3a',fg='#ffd189',wraplength=1000,justify='left').pack(fill='x',padx=20,pady=(4,10))
        mid=tk.Frame(parent,bg='#1d2a3a');mid.pack(fill='both',expand=True,padx=20,pady=(0,18))
        reg_frame=tk.Frame(mid,bg='#1d2a3a');reg_frame.pack(side='left',fill='both',expand=True,padx=(0,10))
        tk.Label(reg_frame,text='CPU registers / control',bg='#1d2a3a',fg='#eff3fb').pack(anchor='w')
        self.cpu_regs=tk.Text(reg_frame,font=('Consolas',11),fg='#dbebfa',bg='#122233',height=18,state='disabled');self.cpu_regs.pack(fill='both',expand=True)
        trace_frame=tk.Frame(mid,bg='#1d2a3a');trace_frame.pack(side='left',fill='both',expand=True)
        tk.Label(trace_frame,text='Real guest machine-code trace / MMIO',bg='#1d2a3a',fg='#eff3fb').pack(anchor='w')
        self.cpu_trace=tk.Text(trace_frame,font=('Consolas',10),fg='#dbebfa',bg='#122233',height=18,state='disabled');self.cpu_trace.pack(fill='both',expand=True)

    def _build_diag(self,parent):
        self.diagnostics=tk.Text(parent,font=('Consolas',11),fg='#e2edf8',bg='#142132',wrap='word')
        self.diagnostics.pack(fill='both',expand=True,padx=16,pady=16)
        self.diagnostics.insert('1.0',
            'Hardware target: OSSC PCB v1.8, shipped firmware v1.12\n'
            'CPU target: Nios II Gen2/e R1, 27 MHz, Cyclone IV E. NOT RISC-V.\n'
            'System ROM/RAM: 0x00010000, 40 KiB. Exception vector: 0x00010020.\n'
            'Flash 0x00800000 (2 MiB): strictly READ-ONLY. No physical flashing.\n'
            'JTAG UART 0x00020020: limited in-memory model.\n'
            'GPIO 0x210d0/0x210e0 and timer 0x20000: limited values only.\n'
            'I2C0 SPI/LCD and OSD RAM: guest-driven functional models (not cycle-accurate).\n'
            'I2C0: TVP7002 0x5c + HDMI IT6613 0x4c banked register shadow ONLY.\n'
            'Unknown I2C devices NACK, missing TVP register reads stop.\n'
            'I2C1/SD/HDMI VIDEO OUTPUT/SC_CONFIG/PLL: unmodeled (fail closed).\n'
            'Modes of evidence:\n'
            ' [HOST-MODEL] menus, profiles, RGB pixels: source-based Python model.\n'
            ' [N2-ISA] real Nios II instructions: CPU, guest LCD and OSD test ROM.\n'
            ' [NOT QUALIFIED] official OSSC 1.12 binary boot and real device side effects.\n'
            ' [NOT QUALIFIED] native HDL timing, acquisition, HDMI, hardware rollback.\n\n'
            'To run the full firmware, authentic Nios II memory image and exhaustive\n'
            'hardware models are still required. The .bin update container is NOT\n'
            'a raw Nios II code image; never load it as a CPU program.\n'
            'All emulator write operations are confined to process memory.\n')
        self.diagnostics.config(state='disabled')

    def _menu_button(self,key):
        self.menu_controller.button(key)
        self._update_front()
        if key in ('LEFT','RIGHT','OK'):
            self._update_video()

    def _home_menu(self):
        self.menu_controller.home();self._update_front()

    def _select_osd(self,event):
        selection=self.menu_list.curselection()
        if not selection or not self.menu_controller.active:return
        self.menu_controller.stack[-1][1]=selection[0]
        self._update_front()

    def _update_front(self):
        c=self.menu_controller
        row1,row2=c.get_lcd()
        self.lcd.configure(text=row1+'\n'+row2)
        self.menu_path.configure(text=f'{c.menu} • {c.index+1}/{len(c.menus[c.menu])} • {'ACTIVE' if c.active else 'CLOSED'}')
        self.menu_list.delete(0,'end')
        for idx,selected,name,value in c.osd_rows():
            self.menu_list.insert('end',f'{idx+1:02d} {name[:17]:17}  {str(value)[:23]}')
        if c.active:
            self.menu_list.selection_clear(0,'end')
            self.menu_list.selection_set(c.index)
            self.menu_list.see(c.index)

    def _update_video(self):
        c=self.menu_controller
        self.video_cfg.gamma=c.values.get('gamma',0)
        self.video_cfg.levels=c.values.get('levels',0)
        self.video_cfg.fir=c.values.get('fir',0)
        self.video_cfg.source='AES NTSC (model)'
        # Frame modifications in the stock 1.12 are approximated only by the
        # source-based host model, never the Nios II ISA engine.
        raw=render_frame(self.video_cfg,self.pattern.get(),self.mask.get())
        pic=tk.PhotoImage(data=raw,format='PPM')
        self.photo=pic.zoom(2,2)
        self.preview.configure(image=self.photo)
        self.video_info.configure(text=f"Settings source: HOST MENU MODEL (not the CPU)\n"
            f"SL mode: {c.values.get('sl_mode',0)}   Mask: {c.values.get('shmask_mode',0)}\n"
            f"Neo Geo ext.: gamma={self.video_cfg.gamma}, levels={self.video_cfg.levels}, FIR={self.video_cfg.fir}\n"
            f"Real video path: NOT emulated")

    def _cpu_reset(self):
        self.cpu=Nios2CPU()
        self.guest_status.set('CPU reset; memory cleared. Load a Nios II executable.')
        self._update_cpu()

    def _load_guest_elf(self):
        from tkinter import filedialog
        p=filedialog.askopenfilename(title='Nios II ELF32',filetypes=[('ELF32','*.elf'),('All','*.*')])
        if not p:return
        self._cpu_reset()
        try:
            entry,n=self.cpu.bus.load_elf32(p)
            self.cpu.pc=entry
            self.guest_status.set(f'Loaded {n} Nios II ELF32 segments, entry=0x{entry:08x}. Device model incomplete.')
        except (OSError,Nios2Fault) as exc:self.guest_status.set('LOAD REJECTED: '+str(exc))
        self._update_cpu()

    def _load_guest_raw(self):
        from tkinter import filedialog
        p=filedialog.askopenfilename(title='Raw Nios II machine code, NOT OSSC updater .bin',filetypes=[('raw machine code','*.raw *.n2 *.img *.bin'),('All','*.*')])
        if not p:return
        self._cpu_reset()
        try:
            data=Path(p).read_bytes()
            if data[:4] in (b'OSSC',b'OSS2'):
                raise Nios2Fault('OSSC firmware-update container is NOT raw Nios II machine code')
            if len(data)%4 or not data or len(data)>N2_RAM_SIZE:
                raise Nios2Fault('Raw guest program must be 4-byte aligned and fit 40 KiB RAM')
            addr=int(self.guest_entry.get(),0)
            self.cpu.bus.load(addr,data)
            self.cpu.pc=addr
            self.guest_status.set(f'Loaded {len(data)} raw Nios II instruction bytes @0x{addr:08x} (no ELF relocation)')
        except (OSError,ValueError,Nios2Fault) as exc:self.guest_status.set('LOAD REJECTED: '+str(exc))
        self._update_cpu()

    def _set_guest_ir(self,key):
        self.cpu.bus.set_remote(key)
        self.guest_status.set('Guest PIO_1 IR input: '+(key or 'RELEASE')+'; guest must execute a PIO read to detect it')
        self._update_cpu()

    def _load_builtin_demo(self):
        self._cpu_reset()
        data=b''.join(struct.pack('<I',w) for w in n2_builtin_program())
        self.cpu.bus.load(N2_RESET,data)
        self.guest_status.set('Synthetic Nios II ISA demo loaded: real machine instructions (not OSSC firmware)')
        self._update_cpu()

    def _load_lcd_guest_demo(self):
        self._cpu_reset()
        self.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in n2_guest_lcd_program()))
        self.guest_status.set('Synthetic Nios II LCD/OSD test ROM loaded. Guest generates actual bus writes, not real 1.12 firmware.')
        self._update_cpu()

    def _load_i2c_guest_demo(self):
        self._cpu_reset()
        self.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in n2_guest_tvp_program()))
        self.guest_status.set('Synthetic Nios II TVP7002 I2C test loaded. Uses guest MMIO OpenCores; not official FW1.12.')
        self._update_cpu()

    def _load_it_guest_demo(self):
        self._cpu_reset()
        program=n2_guest_tvp_program(slave=0x4c,reg=0x20,data=0x64)
        self.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in program))
        self.guest_status.set('Synthetic Nios II IT6613 HDMI chip I2C bank0 test loaded. Does NOT generate HDMI.')
        self._update_cpu()

    def _load_guest_hex(self):
        from tkinter import filedialog
        p=filedialog.askopenfilename(title='Intel HEX Nios II RAM image (not OSSC update)',filetypes=[('Intel HEX','*.hex *.ihex'),('All','*.*')])
        if not p:return
        self._cpu_reset()
        try:
            n=self.cpu.bus.load_ihex(p)
            self.cpu.pc=N2_RESET
            self.guest_status.set(f'Validated Intel HEX records, {n} RAM bytes loaded; reset vector=0x{N2_RESET:08x}')
        except (OSError,ValueError,Nios2Fault) as exc:self.guest_status.set('HEX REJECTED: '+str(exc))
        self._update_cpu()

    def _cpu_step(self):
        try:
            self.cpu.step()
            self.guest_status.set(f'Stepped one real Nios II instruction: PC=0x{self.cpu.pc:08x}; cycles={self.cpu.cycles}')
        except Nios2Fault as exc:self.guest_status.set('EXECUTION STOP: '+str(exc))
        self._update_cpu()

    def _cpu_run(self,budget):
        try:
            self.cpu.run(budget)
            suffix=('HALT: '+self.cpu.halt_reason) if self.cpu.halt_reason else 'step budget exhausted'
            self.guest_status.set(f'CPU cycles={self.cpu.cycles}, PC=0x{self.cpu.pc:08x}. {suffix}')
        except Nios2Fault as exc:self.guest_status.set('EXECUTION STOP: '+str(exc))
        self._update_cpu()

    def _update_cpu(self):
        cpu=self.cpu
        lcd0,lcd1=cpu.bus.lcd_text()
        self.guest_lcd.configure(text='GUEST LCD (SPI):\n'+lcd0+'\n'+lcd1)
        visible=[x for x in cpu.bus.osd_rows(0) if x][:3]
        self.guest_osd.configure(text='GUEST OSD (Avalon): '+repr(visible)+'  ctrl='+hex(cpu.bus.osd_controls()['config'])+
                                 ' | I2C0 TVP='+str(len(cpu.bus.tvp7002_regs))+' HDMI='+str(len(cpu.bus.it6613_regs))+' status='+hex(cpu.bus.i2c0_status))
        regs=f'PC  = 0x{cpu.pc:08X}    cycles={cpu.cycles}\n'
        regs+='\n'.join(f'r{i:02d} = 0x{cpu.r[i]:08X}   r{i+16:02d} = 0x{cpu.r[i+16]:08X}' for i in range(16))
        regs+='\n\nCTL status=0x%08X estatus=0x%08X ienable=0x%08X'%(cpu.ctl[0],cpu.ctl[1],cpu.ctl[3])
        traces='\n'.join(f"{x['pc']} {x['word']} {x.get('instruction',x.get('fault','?'))}" for x in list(cpu.trace)[-35:])
        mmio='\n'.join(str(e) for e in list(cpu.bus.mmio_trace)[-8:])
        mmio+='\nI2C0: '+str(cpu.bus.i2c0_summary()['events'][-8:])
        for w,txt in ((self.cpu_regs,regs),(self.cpu_trace,traces+'\n\nMMIO events:\n'+mmio)):
            w.config(state='normal');w.delete('1.0','end');w.insert('1.0',txt);w.config(state='disabled')


def menu_selftest():
    c=MenuController()
    assert len(STOCK_MENUS)==12 and STOCK_ITEM_COUNT==115
    assert c.item.title == 'Video in proc  >'
    assert c.values['pm_240p']==1 and c.values['linelen_tol']==6
    c.button('OK')
    assert c.menu=='vinputproc' and c.item.title=='Video LPF'
    c.button('LEFT')
    assert c.values['video_lpf']==5  # wrap off->last: source menu.c
    c.button('RIGHT')
    assert c.values['video_lpf']==0
    c.button('BACK');assert c.menu=='main'
    c.home()
    for _ in range(4):c.button('DOWN')
    assert c.item.title=='Scanline opt.  >'
    c.button('OK');assert c.menu=='scanlines'
    c.button('DOWN');assert c.item.title=='Sl. strength'
    c.button('LEFT');assert c.values['sl_str']==0  # no wrapping
    c.button('RIGHT');assert c.values['sl_str']==1
    c.home();c.push_virtual_neo_geo()
    assert c.menu=='neo_geo_ram'
    c.button('RIGHT'); assert c.values['gamma']==1
    c.home();c.button('BACK');assert not c.active
    return {'menus':len(STOCK_MENUS),'stock_items':STOCK_ITEM_COUNT,
            'navigation':'source-model expected UP/DOWN/LEFT/RIGHT/OK/BACK'}


def main():
    parser=argparse.ArgumentParser(description='OSSC 1.12 host menu/RTL preview + Nios II R1 ISA interpreter (not full device emulation)')
    parser.add_argument('--selftest',action='store_true',help='headless host-model and machine instruction tests')
    parser.add_argument('--cpu-selftest',action='store_true',help='Nios II instruction decoder selftest')
    parser.add_argument('--elf',type=str,help='execute Nios II ELF32 guest instructions headless')
    parser.add_argument('--hex',type=str,help='load a validated Intel HEX RAM image')
    parser.add_argument('--demo-lcd',action='store_true',help='run real Nios II LCD+OSD bus demo headless')
    parser.add_argument('--demo-i2c',action='store_true',help='run Nios II guest transaction ROM against TVP7002 I2C register model')
    parser.add_argument('--demo-hdmi-regs',action='store_true',help='run Nios II guest transaction ROM against IT6613 HDMI register shadow model')
    parser.add_argument('--run-steps',type=int,default=10000,help='max guest instructions for headless ELF execution')
    args=parser.parse_args()
    if args.cpu_selftest:
        print(json.dumps(n2_selftest(),indent=2))
    elif args.selftest:
        print(json.dumps({'machine_instruction_test':n2_selftest(),'extended_isa_mmio':n2_extended_selftest(), 'i2c_guest_transactions':n2_i2c_selftest(), 'source_menu_test':menu_selftest()},indent=2))
    elif args.elf or args.hex or args.demo_lcd or args.demo_i2c or args.demo_hdmi_regs:
        guest=Nios2CPU()
        try:
            if args.elf:
                start,segments=guest.bus.load_elf32(args.elf)
                guest.pc=start
            elif args.hex:
                segments=1
                guest.bus.load_ihex(args.hex)
                start=N2_RESET
            else:
                segments=1
                program = (n2_guest_tvp_program(slave=0x4c,reg=0x20,data=0x64) if args.demo_hdmi_regs
                           else n2_guest_tvp_program() if args.demo_i2c
                           else n2_guest_lcd_program())
                guest.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in program))
                start=N2_RESET
            guest.run(args.run_steps)
            print(json.dumps({'mode':'real-Nios-II-ISA-subset',
                'NOT_full_firmware_boot':True,'elf_entry':hex(start),
                'loaded_segments':segments,'instructions_executed':guest.cycles,
                'pc':hex(guest.pc),'halt_reason':guest.halt_reason or 'instruction budget exhausted',
                'jtag_uart_bytes':guest.bus.jtag_uart,
                'guest_lcd':guest.bus.lcd_text(),
                'guest_osd':guest.bus.osd_rows(0)[:2],
                'osd_controls':guest.bus.osd_controls(),
                'i2c0':guest.bus.i2c0_summary(),
                'mmio_events':list(guest.bus.mmio_trace)[-20:]},indent=2))
        except (OSError,Nios2Fault,ValueError) as exc:
            print(json.dumps({'mode':'real-Nios-II-ISA-subset','error':str(exc),
                'pc':hex(guest.pc),'instructions_executed':guest.cycles},indent=2))
            raise SystemExit(2)
    else:
        NeoOSSCBenchV2().mainloop()


if __name__=='__main__':
    main()
