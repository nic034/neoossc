#!/usr/bin/env python3
"""NeoOSSC v8.1: Nios II guest interpreter + independent modeled RGBS/HDMI preview.

Portable monofile Python/Tk GUI; real ISA subset, OpenCores I2C0
transaction model, no actual firmware boot and absolutely no hardware flash.
Based on OSSC v1.12 menu.c, avconfig.c and config tables at
429b0f720178f98e96b7ab63ff79934ed6026536 (GPL-3.0-or-later).
"""
from __future__ import annotations

import argparse
import importlib.util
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
import hashlib
import zipfile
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
        # Per-byte executable provenance: uninitialized RAM must never be
        # mistaken for valid Nios II code. Not a memory-protection unit.
        self.ram_loaded = bytearray(N2_RAM_SIZE)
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
        # Avalon scanconverter register bank (15 x 32-bit words, aligned with
        # sc_config_regs.h). Writes are raw shadows, NOT scanconverter RTL.
        self.sc_config = bytearray(60)
        self.sc_known = bytearray(60)
        self.sc_written = set()
        self.sc_status_origin = 'UNKNOWN'
        # pll_reconfig_regs.h: 32-bit status/control and 160 data bytes.
        # Status is not synthesized; reading it faults instead of lying.
        self.pll_data = bytearray(164)
        self.pll_known = bytearray(164)
        self.access_observer = None  # debugger callback, never a device side effect

    def _observe(self, operation, addr, size, value, io):
        if self.access_observer is not None:
            self.access_observer(operation, addr, size, value, io)

    def peek(self, addr, length=16):
        """Side-effect-free memory inspector. Never reads physical/MMIO registers."""
        if not isinstance(length, int) or not 1 <= length <= 4096:
            raise Nios2Fault('Peek length must be 1..4096')
        target, offset = self.segment(addr, length)
        if target is not None:
            return bytes(target[offset:offset+length])
        if 0x22000 <= addr and addr+length <= 0x22000+60:
            off=addr-0x22000
            if not all(self.sc_known[off:off+length]):raise Nios2Fault('SC_CONFIG peek of uninitialized register blocked')
            return bytes(self.sc_config[off:off+length])
        if 0x28004 <= addr and addr+length <= 0x28000+164:
            off=addr-0x28000
            if not all(self.pll_known[off:off+length]):raise Nios2Fault('PLL peek of unknown register blocked')
            return bytes(self.pll_data[off:off+length])
        if self.OSD_BASE <= addr and addr+length <= self.OSD_BASE+len(self.osd):
            return bytes(self.osd[addr-self.OSD_BASE:addr-self.OSD_BASE+length])
        raise Nios2Fault(f'Peek refused outside RAM, flash or OSD: 0x{addr:08x}+{length}')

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
        if buf is self.ram:
            self.ram_loaded[offset:offset+len(data)] = b'\x01'*len(data)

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

    def inject_sc_video_status(self, source, locked=None):
        """Host-generated FE measurement injection, never an electrical result.

        Explicit user action only. Firmware access to these values is now
        traceable to the injected scenario rather than assumed real hardware.
        """
        if source not in V7_VIDEO_SOURCES:
            raise ValueError('Unknown video-signal scenario')
        spec=V7_VIDEO_SOURCES[source]
        if locked is None:locked=spec.pixel_clock_hz>0
        field_cycles=round(27_000_000/spec.vertical_hz) if spec.pixel_clock_hz>0 else 0
        if field_cycles >= 1<<20:raise ValueError('Injected frame period outside FE bitfield')
        word0=(spec.v_total&0x7ff)|(int(bool(locked))<<12)
        word1=(field_cycles&0xfffff)|((spec.hsync_pixels&255)<<20)
        self.sc_config[:8]=struct.pack('<II',word0,word1)
        self.sc_known[:8]=b'\x01'*8
        self.sc_status_origin='INJECTED_HOST_VIDEO_SCENARIO_NOT_VERIFIED_FPGA'
        self.mmio_trace.append(('host_injected_fe_status',source,bool(locked),hex(word0),hex(word1)))
        return (word0,word1)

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
            if instruction:
                if buf is self.flash:
                    raise Nios2Fault(f'Flash instruction fetch not qualified at 0x{addr:08x}')
                if any(b != 1 for b in self.ram_loaded[offset:offset+count]):
                    raise Nios2Fault(f'Instruction fetch from uninitialized Nios II RAM: 0x{addr:08x}')
            value=int.from_bytes(buf[offset:offset+count],'little')
            if not instruction:self._observe('read',addr,count,value,io)
            return value
        if instruction:
            raise Nios2Fault(f'Instruction fetch from unmapped/IO address 0x{addr:08x}')
        if 0x22000 <= addr and addr+count <= 0x22000+60:
            off=addr-0x22000
            if not all(self.sc_known[off:off+count]):
                raise Nios2Fault(f'Unknown scanconverter MMIO register at 0x{addr:08x}; no fabricated FPGA reset value')
            value=int.from_bytes(self.sc_config[off:off+count],'little')
            self.mmio_trace.append(('read','SC_CONFIG',hex(addr),count,hex(value)))
            self._observe('read',addr,count,value,io)
            return value
        if 0x28000 <= addr and addr+count <= 0x28000+164:
            off=addr-0x28000
            if off<4 or not all(self.pll_known[off:off+count]):
                raise Nios2Fault(f'PLL status or uninitialized reconfig read not verified at 0x{addr:08x}')
            value=int.from_bytes(self.pll_data[off:off+count],'little')
            self.mmio_trace.append(('read','PLL_RECONFIG_SHADOW',hex(addr),count,hex(value)))
            self._observe('read',addr,count,value,io)
            return value
        if self.OSD_BASE <= addr and addr+count <= self.OSD_BASE + len(self.osd):
            off=addr-self.OSD_BASE
            value=int.from_bytes(self.osd[off:off+count],'little')
            self._observe('read',addr,count,value,io)
            return value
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
        self._observe('read',addr,count,value,io)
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
            if buf is self.ram: self.ram_loaded[offset:offset+count]=b'\x01'*count
            self._observe('write',addr,count,value,io)
            return
        if 0x22000 <= addr and addr+count <= 0x22000+60:
            off=addr-0x22000
            if off<12:
                raise Nios2Fault(f'Guest cannot write read-only scanconverter frontend status at 0x{addr:08x}')
            self.sc_config[off:off+count]=value.to_bytes(count,'little')
            self.sc_known[off:off+count]=b'\x01'*count
            if all(self.sc_known[(off//4)*4:(off//4)*4+4]):self.sc_written.add(off//4)
            self.mmio_trace.append(('write','SC_CONFIG',hex(addr),count,hex(value)))
            self._observe('write',addr,count,value,io)
            return
        if 0x28000 <= addr and addr+count <= 0x28000+164:
            off=addr-0x28000
            # Config registers and bits get guest shadows only; no fake PLL
            # lock, busy state or physical phase result is returned.
            self.pll_data[off:off+count]=value.to_bytes(count,'little')
            self.pll_known[off:off+count]=b'\x01'*count
            self.mmio_trace.append(('write','PLL_RECONFIG_SHADOW',hex(addr),count,hex(value)))
            self._observe('write',addr,count,value,io)
            return
        if self.OSD_BASE <= addr and addr+count <= self.OSD_BASE + len(self.osd):
            off=addr-self.OSD_BASE
            self.osd[off:off+count]=value.to_bytes(count,'little')
            self.mmio_trace.append(('write','OSD',hex(addr),count,hex(value)))
            self._observe('write',addr,count,value,io)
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
        self._observe('write',addr,count,value,io)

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
        if hdr[3]!=1 or hdr[8]!=52:
            raise Nios2Fault('Invalid ELF header version or size')
        if e_type!=2 or e_machine!=113:
            raise Nios2Fault(f'Expected Nios II ET_EXEC ELF32, got type={e_type} machine={e_machine}')
        if e_phentsize<32 or not 1<=e_phnum<=128 or e_phoff+e_phentsize*e_phnum>len(data):
            raise Nios2Fault('Invalid ELF segment table')
        if e_entry%4 or self.segment(e_entry,4)[0] is not self.ram:
            raise Nios2Fault(f'ELF entry not in executable OSSC RAM: 0x{e_entry:08x}')
        segments=[]
        exec_entry_covered=False
        for idx in range(e_phnum):
            typ,offset,vaddr,paddr,fsize,msize,flags,align=struct.unpack_from('<IIIIIIII',data,e_phoff+idx*e_phentsize)
            if typ!=1: continue
            if fsize>msize or offset+fsize>len(data) or msize>4*1024*1024:
                raise Nios2Fault('ELF PT_LOAD invalid size')
            if paddr not in (0,vaddr):
                raise Nios2Fault('Distinct ELF load/runtime addresses need a startup-copy model')
            if align not in (0,1) and (align & (align-1) or vaddr%align != offset%align):
                raise Nios2Fault('Invalid ELF PT_LOAD alignment')
            base=vaddr
            if self.segment(base,msize)[0] is not self.ram:
                raise Nios2Fault(f'ELF segment outside executable on-chip RAM: 0x{base:08x}+{msize}')
            if flags & 1 and base <= e_entry and e_entry+4 <= base+fsize:
                exec_entry_covered=True
            for previous_base,previous_chunk in segments:
                if base < previous_base+len(previous_chunk) and previous_base < base+msize:
                    raise Nios2Fault('Overlapping ELF PT_LOAD segments rejected (ambiguous initialization)')
            segments.append((base,data[offset:offset+fsize]+bytes(msize-fsize)))
        if not segments:
            raise Nios2Fault('ELF contains no PT_LOAD segments')
        if not exec_entry_covered:
            raise Nios2Fault('ELF entry does not point into a file-backed executable PT_LOAD')
        for base,chunk in segments:self.load(base,chunk)
        return e_entry,len(segments)

    def load_ihex(self,path):
        """Intel HEX RAM-image loader, with checksum and strict bounds checks."""
        data=Path(path).read_text(encoding='ascii').splitlines()
        upper=0; writes=[]; done=False; count=0; covered=set()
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
                if any(v in covered for v in range(addr,addr+n)):
                    raise Nios2Fault(f'Overlapping Intel HEX records at 0x{addr:08x}')
                covered.update(range(addr,addr+n))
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
        if any(N2_RESET+i not in covered for i in range(4)):
            raise Nios2Fault('Intel HEX lacks four reset-vector instruction bytes at 0x10000')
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
            self.trace.append({'pc':f'0x{pc:08x}', 'word':f'0x{word:08x}', 'instruction':n2_disassemble(word,pc), 'execution_note':instruction})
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



# -------------------- Deterministic Nios II debugging -----------------------
N2_OP_NAMES = {
    0x03:'ldbu',0x07:'ldb',0x0b:'ldhu',0x0f:'ldh',0x17:'ldw',
    0x23:'ldbuio',0x27:'ldbio',0x2b:'ldhuio',0x2f:'ldhio',0x37:'ldwio',
    0x05:'stb',0x0d:'sth',0x15:'stw',0x25:'stbio',0x2d:'sthio',0x35:'stwio',
    0x04:'addi',0x08:'cmpgei',0x10:'cmplti',0x18:'cmpnei',0x20:'cmpeqi',
    0x28:'cmpgeui',0x30:'cmpltui',0x0c:'andi',0x14:'ori',0x1c:'xori',
    0x2c:'andhi',0x34:'orhi',0x3c:'xorhi',0x24:'muli',
    0x06:'br',0x0e:'bge',0x16:'blt',0x1e:'bne',0x26:'beq',0x2e:'bgeu',0x36:'bltu',
}
N2_OPX_NAMES = {
    0x31:'add',0x39:'sub',0x0e:'and',0x16:'or',0x1e:'xor',0x06:'nor',
    0x08:'cmpge',0x10:'cmplt',0x18:'cmpne',0x20:'cmpeq',0x28:'cmpgeu',0x30:'cmpltu',
    0x13:'sll',0x1b:'srl',0x3b:'sra',0x12:'slli',0x1a:'srli',0x3a:'srai',
    0x02:'roli',0x03:'rol',0x0b:'ror',0x0d:'jmp',0x1d:'callr',0x05:'ret',
    0x01:'eret',0x09:'bret',0x1c:'nextpc',0x26:'rdctl',0x2e:'wrctl',
    0x27:'mul',0x07:'mulxuu',0x17:'mulxsu',0x1f:'mulxss',0x24:'divu',0x25:'div',
    0x34:'break',0x2d:'trap',0x36:'sync',0x04:'flushp',0x0c:'flushi',0x29:'initi',
}


def n2_disassemble(word: int, pc: int) -> str:
    """Source-guided, side-effect-free decoder for readable guest debugging.

    Instruction names use Nios II classic opcode tables; the interpreter only
    executes the subset implemented by Nios2CPU, not every displayed mnemonic.
    """
    word &= N2_U32
    op=word&63
    a=(word>>27)&31; b=(word>>22)&31; c=(word>>17)&31
    imm=(word>>6)&65535; simm=n2_sext(imm,16)
    if op in (0x00,0x01):
        dest=((pc+4)&0xf0000000)|(((word>>6)&0x3ffffff)<<2)
        return f'{"call" if op==0 else "jmpi"} 0x{dest:08x}'
    if op==0x3a:
        opx=(word>>11)&63; sh=(word>>6)&31
        name=N2_OPX_NAMES.get(opx)
        if name is None:return f'unsupported OPX 0x{opx:02x}'
        if opx in (0x01,0x05,0x09,0x34,0x2d,0x36,0x04,0x0c,0x29):return name
        if opx in (0x0d,0x1d):return f'{name} r{a}'
        if opx==0x26:return f'rdctl r{c}, ctl{sh}'
        if opx==0x2e:return f'wrctl ctl{sh}, r{a}'
        if opx==0x1c:return f'nextpc r{c}'
        if opx in (0x02,0x12,0x1a,0x3a):return f'{name} r{c}, r{a}, {sh}'
        return f'{name} r{c}, r{a}, r{b}'
    if op==0x32:return 'custom (not emulated)'
    name=N2_OP_NAMES.get(op)
    if name is None:return f'unsupported opcode 0x{op:02x}'
    if op in (0x06,0x0e,0x16,0x1e,0x26,0x2e,0x36):
        target=(pc+4+simm)&N2_U32
        if op==0x06:return f'br 0x{target:08x}'
        return f'{name} r{a}, r{b}, 0x{target:08x}'
    if op in (0x03,0x07,0x0b,0x0f,0x17,0x23,0x27,0x2b,0x2f,0x37,
              0x05,0x0d,0x15,0x25,0x2d,0x35):
        return f'{name} r{b}, {simm}(r{a})'
    shown=imm if op in (0x28,0x30,0x0c,0x14,0x1c) else (imm<<16 if op in (0x2c,0x34,0x3c) else simm)
    return f'{name} r{b}, r{a}, {shown}'


class Nios2DebugSession:
    """Breakpoints, post-access watchpoints, portable snapshots and reports.

    Breakpoints stop BEFORE executing their PC; watchpoints stop AFTER the
    triggering instruction commits, preserving bus writes. No private CPU
    implementation is replaced, so existing ISA tests remain valid.
    """
    SNAPSHOT_FORMAT='NeoOSSC-NiosII-DebugState/3'
    def __init__(self, cpu=None):
        self.cpu=cpu if cpu is not None else Nios2CPU()
        self.breakpoints=set()
        self.watchpoints=[]   # tuples (address, byte_count, 'r', 'w' or 'rw')
        self.access_history=deque(maxlen=1024)
        self.stop_reason=''
        self._inside_instruction=False
        self.cpu.bus.access_observer=self._observe_access

    @staticmethod
    def _address(address):
        if isinstance(address, bool) or not isinstance(address,int) or not 0<=address<=N2_U32:
            raise ValueError('Expected an unsigned 32-bit address')
        return address

    def add_breakpoint(self, address):
        address=self._address(address)
        if address&3:raise ValueError('Nios II breakpoint must be 4-byte aligned')
        self.breakpoints.add(address)

    def add_watchpoint(self, address, size=4, mode='rw'):
        address=self._address(address)
        if not isinstance(size,int) or not 1<=size<=4096 or address+size>1<<32:
            raise ValueError('Watchpoint span must be 1..4096 bytes with no overflow')
        if mode not in ('r','w','rw'):raise ValueError('Watchpoint mode must be r, w or rw')
        entry=(address,size,mode)
        if entry not in self.watchpoints:self.watchpoints.append(entry)

    def clear_debug_points(self):
        self.breakpoints.clear(); self.watchpoints.clear()
        self.stop_reason=''

    def _observe_access(self, kind, address, size, value, io):
        if not self._inside_instruction:return
        event={'cycle':self.cpu.cycles+1, 'pc':f'0x{self.cpu.pc:08x}',
               'kind':kind, 'address':f'0x{address:08x}', 'width':size,
               'value':f'0x{value:0{size*2}x}', 'io':bool(io)}
        self.access_history.append(event)
        for start,count,mode in self.watchpoints:
            if (kind[0] in mode) and (address < start+count and start < address+size):
                self.stop_reason=(f'WATCHPOINT {kind} 0x{address:08x} '
                    f'width={size}; match 0x{start:08x}+{count}')
                break

    def step(self):
        if self.cpu.halt_reason:
            self.stop_reason='CPU HALT: '+self.cpu.halt_reason
            return None
        self.stop_reason=''
        self._inside_instruction=True
        try:
            instruction=self.cpu.step()
        except Nios2Fault as exc:
            self.stop_reason='FAULT: '+str(exc)
            raise
        finally:
            self._inside_instruction=False
        if self.cpu.halt_reason:self.stop_reason='CPU HALT: '+self.cpu.halt_reason
        return instruction

    def run(self, max_steps=10000):
        if not isinstance(max_steps,int) or not 1<=max_steps<=1_000_000:
            raise ValueError('Execution budget 1..1,000,000')
        self.stop_reason=''
        executed=0
        while executed<max_steps:
            if self.cpu.halt_reason:
                self.stop_reason='CPU HALT: '+self.cpu.halt_reason
                break
            if self.cpu.pc in self.breakpoints:
                self.stop_reason=f'BREAKPOINT 0x{self.cpu.pc:08x} (not executed)'
                break
            self.step()
            executed += 1
            if self.stop_reason:break
        if not self.stop_reason and executed==max_steps:
            self.stop_reason=f'Budget exhausted after {executed} instructions'
        return executed

    def inspect(self, address, length=64):
        address=self._address(address)
        raw=self.cpu.bus.peek(address,length)
        return '\n'.join(
            f'{address+i:08x}  '+ ' '.join(f'{v:02x}' for v in raw[i:i+16])
            for i in range(0,len(raw),16))

    def disassemble_window(self, count=8):
        if not 1<=count<=256:raise ValueError('Disassembly line count 1..256')
        rows=[]
        for i in range(count):
            addr=(self.cpu.pc+4*i)&N2_U32
            try:
                word=self.cpu.bus.read(addr,4,instruction=True)
                rows.append({'pc':f'0x{addr:08x}','word':f'0x{word:08x}',
                             'assembly':n2_disassemble(word,addr)})
            except Nios2Fault as exc:
                rows.append({'pc':f'0x{addr:08x}','error':str(exc)})
                break
        return rows

    def report(self):
        return {'tool':'NeoOSSC Nios II virtual bench v7',
                'target':'OSSC PCB 1.8; shipped firmware 1.12; Nios II R1 subset',
                'execution_tier':'synthetic-guest-ISA-subset',
                'full_firmware_1_12_booted':False,
                'hardware_flash_tested':False,
                'qualification':'NOT_QUALIFIED',
                'execution_provenance':'synthetic guest or user-supplied image; never verified as official OSSC 1.12',
                'pc':f'0x{self.cpu.pc:08x}', 'instructions_executed':self.cpu.cycles,
                'cpu_halt_reason':self.cpu.halt_reason,
                'debug_stop_reason':self.stop_reason,
                'breakpoints':[f'0x{x:08x}' for x in sorted(self.breakpoints)],
                'watchpoints':[{'address':f'0x{a:08x}','length':n,'mode':m} for a,n,m in self.watchpoints],
                'registers':{f'r{i}':f'0x{v:08x}' for i,v in enumerate(self.cpu.r)},
                'ctl':{f'ctl{i}':f'0x{v:08x}' for i,v in enumerate(self.cpu.ctl)},
                'next_instructions':self.disassemble_window() if not self.cpu.halt_reason else [],
                'lcd':list(self.cpu.bus.lcd_text()), 'osd':self.cpu.bus.osd_rows(0),
                'osd_controls':self.cpu.bus.osd_controls(),
                'i2c':self.cpu.bus.i2c0_summary(),
                'trace':list(self.cpu.trace), 'data_accesses':list(self.access_history),
                'mmio_events':list(self.cpu.bus.mmio_trace)}

    def qualification(self):
        """Fail-closed release/flash decision, not a probability estimate.

        Emulator success cannot establish analog behavior or safe recovery.
        Only measured reference-hardware evidence can remove these blocks.
        """
        checks={
            'official_firmware_1_12_image_authenticated':False,
            'full_nios_ii_r1_isa_instruction_conformance':False,
            'exception_and_interrupt_cycle_conformance':False,
            'all_ossc_1_8_avalon_mmio_components_modeled':False,
            'all_i2c_devices_registers_reset_and_side_effects_matched':False,
            'original_fpga_rtl_cosimulation_timing_closed':False,
            'aes_rgbs_analog_jitter_adc_pll_hardware_correlated':False,
            'hdmi_output_equivalence_measured':False,
            'profile_migration_112_measured':False,
            'power_loss_and_recovery_without_jtag_hardware_tested':False,
        }
        return {
            'target':'Bitfunx OSSC PCB 1.8, firmware 1.12 (user declared)',
            'target_compatibility':v9_target_qualification(),
            'status':'NOT_QUALIFIED',
            'flash_permission':False,
            'guarantee_100_percent':False,
            'reason':'The interpreter covers an ISA/MMIO subset, not a verified full OSSC or analog board model.',
            'criteria':checks,
            'required_method':'reference-board measurements + differential CPU/MMIO traces + FPGA RTL cosimulation + failure injection + safe recovery validation',
            'disallowed_claims':['100% hardware-equivalent','safe to flash','stock 1.12 booted'],
            'execution_diagnostics':{
                'guest_instructions':self.cpu.cycles,
                'halt_reason':self.cpu.halt_reason or 'none',
                'stop_reason':self.stop_reason or 'none',
                'unsupported_device_events':len(self.cpu.bus.unsupported),
            },
        }

    def export_json(self, path):
        Path(path).write_text(json.dumps(self.report(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

    def _checkpoint_manifest(self):
        b=self.cpu.bus
        return {'format':self.SNAPSHOT_FORMAT,
                'notice':'VIRTUAL DEBUG CHECKPOINT ONLY. Not a physical firmware image.',
                'cpu':{'pc':self.cpu.pc,'r':list(self.cpu.r),'ctl':list(self.cpu.ctl),
                       'cycles':self.cpu.cycles,'halt_reason':self.cpu.halt_reason,
                       'trace':list(self.cpu.trace)},
                'debug':{'breakpoints':sorted(self.breakpoints),
                         'watchpoints':[list(w) for w in self.watchpoints],
                         'stop_reason':self.stop_reason,
                         'access_history':list(self.access_history)},
                'bus':{'pio':list(b.pio.items()),'pio_dir':list(b.pio_dir.items()),
                       'i2c0':list(b.i2c0.items()),'i2c0_status':b.i2c0_status,
                       'i2c0_rx':b.i2c0_rx,'i2c0_busy':b.i2c0_busy,
                       'i2c0_target':b.i2c0_target,'i2c0_reading':b.i2c0_reading,
                       'i2c0_need_pointer':b.i2c0_need_pointer,'i2c0_pointer':b.i2c0_pointer,
                       'i2c0_saved_pointers':list(b.i2c0_saved_pointers.items()),
                       'it6613_bank':b.it6613_bank,
                       'it6613_regs':[[bank,reg,val] for (bank,reg),val in b.it6613_regs.items()],
                       'tvp7002_regs':list(b.tvp7002_regs.items()),
                       'i2c0_event_log':list(b.i2c0_event_log),
                       'timer_status':b.timer_status,'timer_control':b.timer_control,
                       'timer_period':b.timer_period,'timer_remaining':b.timer_remaining,
                       'timer_snapshot':b.timer_snapshot,'timer_ticks':b.timer_ticks,
                       'jtag_uart':list(b.jtag_uart),
                       'mmio_trace':list(b.mmio_trace),
                       'lcd_addr':b.lcd_addr,'lcd_history':list(b.lcd_history),
                       'unsupported':list(b.unsupported),'sc_written':sorted(b.sc_written),
                       'sc_status_origin':b.sc_status_origin}}

    def save_checkpoint(self, path):
        """ZIP/CRC+SHA256 checkpoint, never a flash image or update .bin."""
        b=self.cpu.bus
        data={'ram.bin':bytes(b.ram),'ram_loaded.bin':bytes(b.ram_loaded), 'flash.bin':bytes(b.flash),
              'osd.bin':bytes(b.osd),'lcd.bin':bytes(b.lcd_lines[0]+b.lcd_lines[1]),
              'sc_config.bin':bytes(b.sc_config), 'sc_known.bin':bytes(b.sc_known),
              'pll_data.bin':bytes(b.pll_data), 'pll_known.bin':bytes(b.pll_known)}
        meta=self._checkpoint_manifest()
        meta['digests']={name:hashlib.sha256(content).hexdigest() for name,content in data.items()}
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            z.writestr('manifest.json',json.dumps(meta,ensure_ascii=False))
            for name,raw in data.items():z.writestr(name,raw)

    def load_checkpoint(self,path):
        """Validate a complete file before changing CPU, memory or breakpoints."""
        source=Path(path)
        if source.stat().st_size>16_000_000:raise Nios2Fault('Oversized debug checkpoint')
        with zipfile.ZipFile(source,'r') as z:
            basic={'manifest.json':1000000,'ram.bin':N2_RAM_SIZE, 'ram_loaded.bin':N2_RAM_SIZE,
                   'flash.bin':N2_FLASH_SIZE,'osd.bin':Nios2Bus.OSD_TOTAL,'lcd.bin':32}
            extra={'sc_config.bin':60,'sc_known.bin':60,'pll_data.bin':164,'pll_known.bin':164}
            # A v5/v6 snapshot may be loaded; new registers start UNKNOWN, not
            # as fabricated zero-initialized hardware state.
            is_old='sc_config.bin' not in z.namelist()
            required=basic if is_old else dict(basic,**extra)
            if set(z.namelist())!=set(required):raise Nios2Fault('Unexpected checkpoint members')
            for name,limit in required.items():
                if z.getinfo(name).file_size>limit:raise Nios2Fault('Oversized checkpoint member '+name)
            meta=json.loads(z.read('manifest.json'))
            allowed=('NeoOSSC-NiosII-DebugState/2',) if is_old else (self.SNAPSHOT_FORMAT,)
            if meta.get('format') not in allowed:
                raise Nios2Fault('Unsupported debug state version')
            data={name:z.read(name) for name in required if name!='manifest.json'}
        expected={'ram.bin':N2_RAM_SIZE,'ram_loaded.bin':N2_RAM_SIZE,'flash.bin':N2_FLASH_SIZE,
                  'osd.bin':Nios2Bus.OSD_TOTAL,'lcd.bin':32}
        if not is_old:expected.update({'sc_config.bin':60,'sc_known.bin':60,'pll_data.bin':164,'pll_known.bin':164})
        for name,length in expected.items():
            if len(data[name])!=length or hashlib.sha256(data[name]).hexdigest()!=meta['digests'][name]:
                raise Nios2Fault('Checkpoint size or digest mismatch: '+name)
        c=meta['cpu']; m=meta['bus']; dbg=meta['debug']
        if (len(c['r'])!=32 or len(c['ctl'])!=32 or c['pc']&3 or
            not N2_RESET <= c['pc'] < N2_RESET+N2_RAM_SIZE or
            type(c['cycles']) is not int or not 0<=c['cycles']<=N2_U32 or
            any(type(v) is not int or not 0<=v<=N2_U32 for v in c['r']+c['ctl']) or
            c['r'][0] != 0 or not isinstance(c['halt_reason'],str)):
            raise Nios2Fault('Invalid CPU checkpoint registers')
        new=Nios2DebugSession()
        new.cpu.r=list(c['r']);new.cpu.ctl=list(c['ctl'])
        new.cpu.pc=c['pc'];new.cpu.cycles=c['cycles'];new.cpu.halt_reason=c['halt_reason']
        new.cpu.trace=deque(c['trace'][-512:],maxlen=512)
        b=new.cpu.bus
        if any(v not in (0,1) for v in data['ram_loaded.bin']):
            raise Nios2Fault('Invalid executable provenance mask')
        b.ram[:]=data['ram.bin'];b.ram_loaded[:]=data['ram_loaded.bin'];b.flash[:]=data['flash.bin'];b.osd[:]=data['osd.bin']
        b.lcd_lines=[bytearray(data['lcd.bin'][:16]),bytearray(data['lcd.bin'][16:])]
        if not is_old:
            if any(x not in (0,1) for x in data['sc_known.bin']+data['pll_known.bin']):
                raise Nios2Fault('Corrupted MMIO provenance mask')
            b.sc_config[:]=data['sc_config.bin'];b.sc_known[:]=data['sc_known.bin']
            b.pll_data[:]=data['pll_data.bin'];b.pll_known[:]=data['pll_known.bin']
            b.sc_written={int(i) for i in m['sc_written']}
            b.sc_status_origin=m.get('sc_status_origin','UNKNOWN')
            if b.sc_status_origin not in ('UNKNOWN','INJECTED_HOST_VIDEO_SCENARIO_NOT_VERIFIED_FPGA'):
                raise Nios2Fault('Invalid scanconverter frontend status provenance')
            if any(i<3 or i>14 or not all(b.sc_known[i*4:i*4+4]) for i in b.sc_written):
                raise Nios2Fault('Checkpoint scanconverter provenance inconsistent')
        for name in ('pio','pio_dir','i2c0','i2c0_saved_pointers','tvp7002_regs'):
            setattr(b,name,{int(k):int(v) for k,v in m[name]})
        b.it6613_regs={(int(bank),int(reg)):int(val) for bank,reg,val in m['it6613_regs']}
        for name in ('i2c0_status','i2c0_rx','i2c0_busy','i2c0_target','i2c0_reading',
                     'i2c0_need_pointer','i2c0_pointer','it6613_bank','timer_status',
                     'timer_control','timer_period','timer_remaining','timer_snapshot',
                     'timer_ticks','lcd_addr'):
            setattr(b,name,m[name])
        for name,maxlen in (('i2c0_event_log',512),('mmio_trace',1024),('lcd_history',100)):
            setattr(b,name,deque(m[name][-maxlen:],maxlen=maxlen))
        b.jtag_uart=list(m['jtag_uart']);b.unsupported=list(m['unsupported'])
        for addr in dbg['breakpoints']:new.add_breakpoint(addr)
        for address,size,mode in dbg['watchpoints']:new.add_watchpoint(address,size,mode)
        new.access_history=deque(dbg['access_history'][-1024:],maxlen=1024)
        new.stop_reason=dbg['stop_reason']
        # Commit the fully checked/restored object in one step.
        self.cpu=new.cpu
        self.breakpoints=new.breakpoints
        self.watchpoints=new.watchpoints
        self.access_history=new.access_history
        self.stop_reason=new.stop_reason
        self.cpu.bus.access_observer=self._observe_access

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
    except Nios2Fault as exc:assert 'uninitialized reconfig' in str(exc)
    else:raise AssertionError('PLL hardware status silently invented')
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


def n2_debugger_selftest():
    """Bounded and reproducible host checks; no hardware/official image."""
    import tempfile
    d=Nios2DebugSession()
    d.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in n2_builtin_program()))
    d.add_breakpoint(N2_RESET+4)
    assert d.run(100)==1 and d.cpu.pc==N2_RESET+4
    assert d.stop_reason.startswith('BREAKPOINT') and d.cpu.cycles==1
    assert d.step() is not None and d.cpu.cycles==2
    d.breakpoints.clear()
    d.add_watchpoint(N2_RESET+0x80,4,'w')
    assert d.run(100)==3, d.report()['debug_stop_reason']
    assert d.cpu.cycles==5 and d.cpu.bus.read(N2_RESET+0x80,4)==0x2468
    assert d.stop_reason.startswith('WATCHPOINT write')
    assert d.access_history[-1]['address']=='0x00010080'
    assert 'stw' in n2_disassemble(n2_ienc(0x15,2,5,0),N2_RESET)
    assert n2_disassemble(n2_renc(0x31,2,3,4),N2_RESET)=='add r4, r2, r3'
    disasm=d.disassemble_window(4)
    assert disasm[0]['assembly'].startswith('ldw')
    # Checkpoint must be complete enough for deterministic execution after restore.
    with tempfile.TemporaryDirectory() as temp:
        base=Path(temp)/'cpu.nbstate'
        d.save_checkpoint(base)
        assert base.stat().st_size < 500000
        revived=Nios2DebugSession()
        revived.load_checkpoint(base)
        assert revived.cpu.pc==d.cpu.pc
        assert revived.cpu.cycles==d.cpu.cycles
        assert revived.cpu.r==d.cpu.r and revived.cpu.ctl==d.cpu.ctl
        assert revived.cpu.bus.peek(0x10080,4)==bytes.fromhex('68 24 00 00')
        assert revived.watchpoints==d.watchpoints
        revived.watchpoints.clear()
        revived.run(100)
        d.watchpoints.clear()
        d.run(100)
        assert revived.cpu.halt_reason==d.cpu.halt_reason
        assert revived.cpu.r==d.cpu.r and revived.cpu.pc==d.cpu.pc
        # Corruption must never mutate the currently loaded CPU.
        bad=Path(temp)/'bad.nbstate';bad.write_bytes(b'not a checkpoint')
        oldpc=revived.cpu.pc;oldcycles=revived.cpu.cycles
        try:revived.load_checkpoint(bad)
        except (Nios2Fault,zipfile.BadZipFile):pass
        else:raise AssertionError('Invalid checkpoint accepted')
        assert revived.cpu.pc==oldpc and revived.cpu.cycles==oldcycles
        outfile=Path(temp)/'trace.json';revived.export_json(outfile)
        evidence=json.loads(outfile.read_text())
        assert evidence['full_firmware_1_12_booted'] is False
        assert evidence['execution_tier']=='synthetic-guest-ISA-subset'
        assert evidence['cpu_halt_reason'].startswith('BREAK')
        assert evidence['data_accesses']
    # A pure side-effect-free peek must not append bus trace entries.
    before=len(d.cpu.bus.mmio_trace)
    try:d.inspect(0x210d0)
    except Nios2Fault:pass
    else:raise AssertionError('Peek accessed MMIO')
    assert len(d.cpu.bus.mmio_trace)==before
    # Image loader rejects a checksummed record that never provides a reset vector.
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/'no-reset.hex'
        def record(addr,kind,body):
            rec=bytes([len(body),addr>>8,addr&255,kind])+body
            return ':'+(rec+bytes([(-sum(rec))&255])).hex().upper()
        path.write_text('\n'.join((record(0,4,b'\x00\x01'),
            record(0x20,0,b'\x3a\x00\x00\x00'),record(0,1,b'')))+'\n')
        try:Nios2Bus().load_ihex(path)
        except Nios2Fault as exc:assert 'reset-vector' in str(exc)
        else:raise AssertionError('Intel HEX with missing reset-vector accepted')
    return {'result':'PASS','breakpoint':'stops before executing PC',
            'watchpoint':'stops after completed guest memory write',
            'checkpoint':'roundtrip + rejected corruption, no state change',
            'disassembly':'Nios II opcode names and register operands',
            'trace':'JSON with explicit synthetic guest limitations',
            'firmware_booted':False}

# ----------------- Versioned multi-firmware lab (v6) ------------------------
# The OSSC SD-updater image encapsulates an FPGA RBF, not executable Nios II
# code. Its CRCs verify integrity ONLY, not provenance or boot compatibility.
import zlib

V6_BOARD_ID = 'ossc-classic-pcb1.8'
V6_PROFILE_ID = 'synthetic-niosiir1-avalon-bench-v9'
V6_SOURCE_SHA = '429b0f720178f98e96b7ab63ff79934ed6026536'
V6_MAX_IMAGE = 8 * 1024 * 1024
V6_MAX_BUNDLE = 12 * 1024 * 1024
V6_PROFILE = {
    'profile_id':V6_PROFILE_ID,'pcb':'synthetic-map-inspired-by-legacy-ossc','cpu':'Altera Nios II Gen2/R1 tiny',
    'scope':'synthetic-guests-only; NOT stock OSSC 1.12 CPU',
    'clock_hz_nominal':27000000,'reset_vector':N2_RESET,
    'exception_vector':N2_EXCEPTION,'source_commit':V6_SOURCE_SHA,
    'memory':{
        'onchip_ram':{'base':N2_RESET,'bytes':N2_RAM_SIZE},
        'epcq_read_window':{'base':N2_FLASH_BASE,'bytes':N2_FLASH_SIZE},
        'flash_userdata_offset':0x100000,
    },
    'mmio':{
        'timer_0':0x20000,'jtag_uart_0':0x20020,
        'epcq_csr':0x20100,'crc32':0x21000,'i2c_1':0x21020,
        'i2c_0':0x21040,'pio_1':0x210d0,'pio_0':0x210e0,
        'scanconverter_config':0x22000,'osd':0x24000,'pll_reconfig':0x28000,
    },
    'peripheral_coverage':{
        'timer_0':'functional-approximation','jtag_uart_0':'functional-approximation',
        'epcq_csr':'not-modeled','crc32':'not-modeled','i2c_1':'not-modeled',
        'i2c_0':'transaction-only','pio_0':'functional-approximation',
        'pio_1':'functional-approximation','scanconverter_config':'not-modeled',
        'osd':'memory-shadow','pll_reconfig':'not-modeled',
        'tvp7002':'write/read-shadow','it6613':'write/read-shadow',
        'analog_sync':'not-modeled','hdmi_signal':'not-modeled',
    },
}
V6_PROFILE_SHA256 = hashlib.sha256(json.dumps(V6_PROFILE,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def v6_validate_hardware_profile():
    """Drift detector: a changed declarative profile must not silently change
    interpretation of guest MMIO executed by the hardcoded Nios2Bus.
    """
    pairs=(
        ('i2c_0',V6_PROFILE['mmio']['i2c_0'],Nios2Bus.I2C0_BASE),
        ('pio_0',V6_PROFILE['mmio']['pio_0'],Nios2Bus.PIO0_BASE),
        ('pio_1',V6_PROFILE['mmio']['pio_1'],Nios2Bus.PIO1_BASE),
        ('timer_0',V6_PROFILE['mmio']['timer_0'],Nios2Bus.TIMER_BASE),
        ('osd',V6_PROFILE['mmio']['osd'],Nios2Bus.OSD_BASE),
        ('scanconverter_config',V6_PROFILE['mmio']['scanconverter_config'],0x22000),
        ('pll_reconfig',V6_PROFILE['mmio']['pll_reconfig'],0x28000),
        ('ram_reset',V6_PROFILE['reset_vector'],N2_RESET),
        ('ram_size',V6_PROFILE['memory']['onchip_ram']['bytes'],N2_RAM_SIZE),
        ('epcq_address',V6_PROFILE['memory']['epcq_read_window']['base'],N2_FLASH_BASE),
        ('epcq_size',V6_PROFILE['memory']['epcq_read_window']['bytes'],N2_FLASH_SIZE),
    )
    for name,profile,engine in pairs:
        if profile!=engine:raise Nios2Fault('Hardware profile / bus mapping drift: '+name)
    return {'status':'PASS','checked_register_or_memory_regions':len(pairs),
            'profile_sha256':V6_PROFILE_SHA256,
            'missing_peripherals':[name for name,tier in V6_PROFILE['peripheral_coverage'].items()
                                  if tier=='not-modeled'],
            'cycle_accuracy_verified':False,
            'analog_accuracy_verified':False}

def v9_target_qualification():
    """Declared target is distinct from synthetic CPU/MMIO test success."""
    return {
        'status':'NOT_QUALIFIED',
        'declared_target':{'vendor':'Bitfunx','pcb':'1.8','installed_firmware':'1.12',
                           'evidence':'user-declaration; no board dump or chip identification'},
        'official_source_commit':V6_SOURCE_SHA,
        'official_source_cpu':'RISC-V PULPino / Zero-riscy',
        'current_interpreter_cpu':'Nios II R1 subset',
        'cpu_architecture_matches':False,
        'stock_firmware_boot_verified':False,
        'installed_image_matches_official_download':None,
        'flash_chip_identified':False,
        'board_hardware_equivalence_verified':False,
        'flash_permission':False,
        'blockers':['CPU_ARCHITECTURE_MISMATCH','CPU_IMAGE_NOT_EXTRACTED',
                    'STOCK_112_BOOT_NOT_VERIFIED','BITFUNX_BOARD_NOT_MEASURED',
                    'FLASH_CHIP_AND_RECOVERY_NOT_VERIFIED'],
        'evidence_sources':['sys.qsys:pulpino_0/USE_ZERO_RISCY',
                            'software/sys_controller/Makefile:riscv64-unknown-elf-'],
    }


def v6_hexsha(data):
    return hashlib.sha256(data).hexdigest()


def v6_read_file(path,max_size=V6_MAX_IMAGE):
    p=Path(path)
    if not p.is_file():raise Nios2Fault('Firmware file does not exist: '+str(p))
    if p.stat().st_size>max_size:raise Nios2Fault('Firmware image exceeds bounded inspector size')
    return p.read_bytes()


def v6_parse_update(data):
    """Read-only v1.12 OSSC SD-image parser based on firmware.c/create_fw_img.c.

    512-byte header. First 26 bytes covered by CRC32 stored at 508..511.
    FPGA bitstream starts at offset 512 and has data_len bytes. Never feed
    those bytes to the Nios II CPU as a program.
    """
    if len(data)<512:raise Nios2Fault('Truncated OSSC update header (<512 bytes)')
    key=data[:4]
    if key==b'OSS2':
        raise Nios2Fault('OSS2 secondary image incompatible with stock 1.12 updater; not Nios II code')
    if key!=b'OSSC':
        raise Nios2Fault('Not an OSSC v1.12 primary SD-update container')
    major,minor=data[4],data[5]
    suffix_raw=data[6:14].split(b'\x00',1)[0]
    if any(x<0x20 or x>0x7e for x in suffix_raw):
        raise Nios2Fault('Invalid non-ASCII firmware suffix')
    hdr_len,data_len,data_crc=struct.unpack_from('>III',data,14)
    hdr_crc=struct.unpack_from('>I',data,508)[0]
    if not 26<=hdr_len<=508:
        raise Nios2Fault('Invalid OSSC header length')
    if not 1<=data_len<=0x100000:
        raise Nios2Fault('Primary firmware exceeds conservative 1 MiB flash slot')
    if len(data)<512+data_len:
        raise Nios2Fault('OSSC update payload truncated')
    calculated_h=zlib.crc32(data[:hdr_len])&N2_U32
    if calculated_h!=hdr_crc:
        raise Nios2Fault(f'OSSC header CRC mismatch: expected {hdr_crc:08x}, computed {calculated_h:08x}')
    payload=data[512:512+data_len]
    calculated_d=zlib.crc32(payload)&N2_U32
    if calculated_d!=data_crc:
        raise Nios2Fault(f'OSSC FPGA payload CRC mismatch: expected {data_crc:08x}, computed {calculated_d:08x}')
    trailing=data[512+data_len:]
    if trailing and any(x not in (0,255) for x in trailing):
        raise Nios2Fault('Unexpected non-erased trailing bytes after firmware payload')
    return {
        'kind':'ossc-update','version':f'{major}.{minor:02d}',
        'suffix':suffix_raw.decode('ascii'),'header_length':hdr_len,
        'payload_length':data_len,'payload_sha256':v6_hexsha(payload),
        'header_crc32':f'{hdr_crc:08x}','payload_crc32':f'{data_crc:08x}',
        'header_crc_valid':True,'payload_crc_valid':True,
        'trailing_padding_bytes':len(trailing),
        'data_offset':512,'data_kind':'fpga_rbf_not_cpu_image',
        'cpu_executable_in_update':'NOT_EXTRACTED',
        'boot_qualified':False,'flash_permission':False,
    }


def v6_name_safe(name):
    from pathlib import PurePosixPath
    if not isinstance(name,str) or '\\' in name or name.startswith('/') or '..' in PurePosixPath(name).parts or ':' in name or not name:
        raise Nios2Fault('Unsafe firmware bundle member: '+repr(name))
    return name


def v6_bundle(path):
    """Strict, bounded .nfb ZIP bundle. Manifest hashes are consistency checks,
    not a cryptographic signature; no code contained in the ZIP is executed on
    the host machine. The guest program is interpreted only by Nios2CPU.
    """
    raw=v6_read_file(path,V6_MAX_BUNDLE)
    if not zipfile.is_zipfile(Path(path)):
        raise Nios2Fault('Expected ZIP-formatted .nfb firmware bundle')
    with zipfile.ZipFile(Path(path),'r') as z:
        entries=z.infolist()
        if not 1<len(entries)<=8 or len({i.filename for i in entries})!=len(entries):
            raise Nios2Fault('Invalid or duplicate firmware bundle members')
        by_name={i.filename:i for i in entries}
        for i in entries:
            v6_name_safe(i.filename)
            if i.is_dir() or i.file_size>V6_MAX_IMAGE or i.compress_size>V6_MAX_BUNDLE:
                raise Nios2Fault('Oversized or unexpected bundle member')
            if i.file_size>1_000_000 and i.compress_size and i.file_size>i.compress_size*500:
                raise Nios2Fault('Suspicious compression expansion in firmware bundle')
        if 'manifest.json' not in by_name or by_name['manifest.json'].file_size>65536:
            raise Nios2Fault('Missing/oversized manifest.json')
        try:meta=json.loads(z.read('manifest.json'))
        except (ValueError,UnicodeDecodeError) as exc:raise Nios2Fault('Malformed firmware manifest') from exc
        if type(meta) is not dict or meta.get('schema')!='NeoOSSC-Firmware-Bundle/1':
            raise Nios2Fault('Unsupported firmware bundle schema')
        if meta.get('board')!=V6_BOARD_ID or meta.get('hardware_profile')!=V6_PROFILE_ID:
            raise Nios2Fault('Board/profile mismatch: refusing to emulate firmware with wrong memory map')
        version=meta.get('version')
        if type(version) is not str or re.fullmatch(r'[0-9]{1,3}\.[0-9]{1,3}(?:[-_.][A-Za-z0-9_-]{1,20})?',version) is None:
            raise Nios2Fault('Invalid firmware version field')
        kinds=[];files={};sections={}
        for key in ('update_image','cpu_image'):
            if key not in meta:continue
            spec=meta[key]
            if type(spec) is not dict or not all(k in spec for k in ('path','sha256','kind')):
                raise Nios2Fault('Bundle image must specify path, sha256 and kind')
            name=v6_name_safe(spec['path'])
            if name not in by_name or name=='manifest.json' or name in files:
                raise Nios2Fault('Referenced bundle member not present or reused')
            kind=spec['kind']
            if key=='update_image' and kind!='ossc-update':
                raise Nios2Fault('Only OSSC primary SD-updater images supported')
            if key=='cpu_image' and kind not in ('nios2-elf32','nios2-ihex','nios2-raw'):
                raise Nios2Fault('Unsupported CPU image type')
            data=z.read(name)
            if type(spec['sha256']) is not str or v6_hexsha(data)!=spec['sha256'].lower():
                raise Nios2Fault('Bundle SHA256 mismatch for '+name)
            files[name]=data
            section={'name':name,'kind':kind,'sha256':v6_hexsha(data),'bytes':len(data)}
            if kind=='ossc-update':
                section['update']=v6_parse_update(data)
                if not (version == section['update']['version'] or
                        version.startswith(section['update']['version']+'-') or
                        version.startswith(section['update']['version']+'_') or
                        version.startswith(section['update']['version']+'.')):
                    raise Nios2Fault('Manifest/update version mismatch')
            if kind=='nios2-raw':
                address=spec.get('load_address')
                if type(address) is not int or address<0 or address>N2_U32 or address%4:
                    raise Nios2Fault('Raw Nios II image requires aligned load_address')
                section['load_address']=address
            sections[key]=section
            kinds.append(name)
        if set(by_name)-{'manifest.json'}!=set(kinds):
            raise Nios2Fault('Unreferenced bundle members rejected')
        if not sections:raise Nios2Fault('Empty firmware bundle')
        return meta,sections,files


class FirmwareLabV6:
    """Version-neutral firmware inspection and guest execution with hard limits.

    Two arbitrary images can be compared against the same immutable 1.12
    board profile; a new hardware revision requires a new emulator model.
    """
    def __init__(self):
        v6_validate_hardware_profile()
        self.profile=json.loads(json.dumps(V6_PROFILE))
        self.current=None

    @staticmethod
    def _single(path,kind=None):
        data=v6_read_file(path)
        name=Path(path).name
        if kind is None:
            low=name.lower()
            if data[:4] in (b'OSSC',b'OSS2'):kind='ossc-update'
            elif data[:4]==b'\x7fELF':kind='nios2-elf32'
            elif low.endswith(('.hex','.ihex')):kind='nios2-ihex'
            elif low.endswith(('.n2','.raw')):kind='nios2-raw'
            elif low.endswith(('.rbf','.sof','.jic')):kind='fpga-raw-bitstream'
            else:kind='unrecognized'
        section={'name':name,'kind':kind,'sha256':v6_hexsha(data),'bytes':len(data)}
        if kind=='ossc-update':section['update']=v6_parse_update(data)
        if kind=='nios2-raw':
            raise Nios2Fault('Standalone raw images require explicit load_address in a .nfb manifest')
        if kind=='unrecognized':
            raise Nios2Fault('Unknown firmware format: use .nfb manifest or Nios II ELF32/Intel HEX')
        return section,data

    def inspect(self,path):
        p=Path(path)
        if not p.is_file():raise Nios2Fault('No firmware file selected')
        sections={};payloads={};version='unverified';packaging='single'
        if p.suffix.lower()=='.nfb':
            meta,sections,payloads=v6_bundle(p)
            version=meta['version'];packaging='versioned-bundle'
        else:
            section,data=self._single(p)
            sections={'update_image' if section['kind'] in ('ossc-update','fpga-raw-bitstream') else 'cpu_image':section}
            payloads={section['name']:data}
            if 'update' in section:version=section['update']['version']
        file_meta={
            'path':str(p.resolve()),'name':p.name,'sha256':v6_hexsha(v6_read_file(p,V6_MAX_BUNDLE)),
            'bytes':p.stat().st_size,'packaging':packaging,'declared_version':version,
            'target_board':V6_BOARD_ID,'hardware_profile':V6_PROFILE_ID,
            'hardware_profile_sha256':V6_PROFILE_SHA256,'sections':sections,
            'executable_cpu_available':'cpu_image' in sections and sections['cpu_image']['kind'] in ('nios2-elf32','nios2-ihex','nios2-raw'),
            'version_profile_compatibility':('CPU_ARCHITECTURE_MISMATCH' if re.match(r'^1\.12(?:$|[-_.])',version) else 'UNVERIFIED_SYNTHETIC_MAP'),
            'target_qualification':v9_target_qualification(),
            'hardware_equivalence_verified':False,
            'firmware_authenticity_verified':False,
            'update_and_cpu_proven_same_build':False,
            'flash_permission':False,
        }
        return file_meta,payloads

    def build_bundle(self,destination,*,cpu_path=None,update_path=None,version=None,raw_address=N2_RESET):
        """Package user-supplied bytes unchanged with SHA256, never modify flash.

        Manifest pairing only proves bytes in the same ZIP; it does NOT prove
        the CPU binary was built from the FPGA bitstream in the update image.
        """
        if not cpu_path and not update_path:raise Nios2Fault('Specify a CPU image and/or an OSSC .bin update')
        out=Path(destination)
        if out.suffix.lower()!='.nfb':raise Nios2Fault('Output must use .nfb suffix')
        if out.exists():raise Nios2Fault('Destination already exists; refusing overwrite')
        meta={'schema':'NeoOSSC-Firmware-Bundle/1','board':V6_BOARD_ID,
              'hardware_profile':V6_PROFILE_ID,
              'note':'Hashes verify local consistency; pairing and hardware equivalence NOT authenticated'}
        blobs={}
        if update_path:
            data=v6_read_file(update_path)
            if data[:4]!=b'OSSC':raise Nios2Fault('Update file must use OSSC primary 1.12-style header')
            header=v6_parse_update(data)
            if version is None:version=header['version']
            if version!=header['version'] and not (version.startswith(header['version']+'-') or version.startswith(header['version']+'_')):
                raise Nios2Fault('Version label does not match OSSC update header')
            blobs['update.bin']=data
            meta['update_image']={'path':'update.bin','sha256':v6_hexsha(data),'kind':'ossc-update'}
        if cpu_path:
            source=Path(cpu_path)
            data=v6_read_file(source)
            if data[:4] in (b'OSSC',b'OSS2'):
                raise Nios2Fault('Updater .bin is NOT an executable CPU image')
            if source.suffix.lower()=='.elf' and data.startswith(b'\x7fELF'):
                name,kind='cpu.elf','nios2-elf32'
            elif source.suffix.lower() in ('.hex','.ihex'):
                name,kind='cpu.hex','nios2-ihex'
            elif source.suffix.lower() in ('.n2','.raw'):
                name,kind='cpu.raw','nios2-raw'
                if type(raw_address) is not int or raw_address%4 or not N2_RESET<=raw_address<N2_RESET+N2_RAM_SIZE:
                    raise Nios2Fault('Raw entry address must be aligned within Nios II RAM')
            else:raise Nios2Fault('Unsupported CPU file; choose Nios II ELF32, Intel HEX, .n2 or .raw')
            blobs[name]=data
            meta['cpu_image']={'path':name,'sha256':v6_hexsha(data),'kind':kind}
            if kind=='nios2-raw':meta['cpu_image']['load_address']=raw_address
        if version is None:raise Nios2Fault('Version is required when no OSSC updater image is supplied')
        if type(version) is not str or re.fullmatch(r'[0-9]{1,3}\.[0-9]{1,3}(?:[-_.][A-Za-z0-9_-]{1,20})?',version) is None:
            raise Nios2Fault('Invalid version label')
        meta['version']=version
        out.parent.mkdir(parents=True,exist_ok=True)
        try:
            with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
                z.writestr('manifest.json',json.dumps(meta,indent=2,sort_keys=True).encode('utf-8'))
                for name,data in blobs.items():z.writestr(name,data)
            # Gate the generated artifact using the same parser as incoming data.
            v6_bundle(out)
        except Exception:
            try:out.unlink()
            except OSError:pass
            raise
        return self.inspect(out)[0]

    def prepare(self,path):
        record,payloads=self.inspect(path)
        section=record['sections'].get('cpu_image')
        if not record['executable_cpu_available']:
            raise Nios2Fault('Image inspected but not executable: update .bin contains FPGA bitstream; provide Nios II ELF/HEX via .nfb')
        if record['packaging']=='single' and section['kind']=='nios2-raw':
            raise Nios2Fault('Unmapped CPU raw image: bundle with load_address')
        cpu=Nios2CPU()
        # Existing strict loaders validate ELF headers and HEX checksums.
        # Use temporary files for ZIP members, remove them immediately.
        if record['packaging']=='single':
            source=path
            if section['kind']=='nios2-elf32':cpu.pc,_=cpu.bus.load_elf32(source)
            elif section['kind']=='nios2-ihex':cpu.bus.load_ihex(source)
        else:
            import tempfile
            with tempfile.TemporaryDirectory(prefix='neoossc_guest_') as directory:
                source=Path(directory)/('guest.elf' if section['kind']=='nios2-elf32' else 'guest.hex')
                if section['kind']!='nios2-raw':
                    source.write_bytes(payloads[section['name']])
                    if section['kind']=='nios2-elf32':cpu.pc,_=cpu.bus.load_elf32(source)
                    else:cpu.bus.load_ihex(source)
            if section['kind']=='nios2-raw':
                raw=payloads[section['name']]
                addr=section['load_address']
                if not raw or len(raw)%4 or len(raw)>N2_RAM_SIZE or cpu.bus.segment(addr,len(raw))[0] is not cpu.bus.ram:
                    raise Nios2Fault('Raw Nios II image is not aligned or outside 1.12 RAM')
                cpu.bus.load(addr,raw)
                cpu.pc=addr
        # Intel HEX requires actual executable bytes at reset, not a blank map.
        cpu.bus.read(cpu.pc,4,instruction=True)
        return cpu,record

    def run(self,path,max_steps=10000,events=None):
        if type(max_steps) is not int or not 1<=max_steps<=1_000_000:
            raise ValueError('Maximum Nios II instructions must be 1..1,000,000')
        result={'path':str(path),'status':'NOT_RUN','target':V6_BOARD_ID,
                'qualification':'NOT_QUALIFIED','flash_permission':False,
                'full_original_firmware_booted':False,'hardware_equivalence_proven':False}
        cpu=None
        try:
            scheduled=validate_v6_events(events or [],max_steps)
            result['stimulus']={'time_base':'guest_instructions_not_real_cycles',
                'events':scheduled,
                'sha256':v6_hexsha(json.dumps(scheduled,sort_keys=True).encode('utf-8'))}
            metadata,_=self.inspect(path)
            result['firmware']=metadata
            if not metadata['executable_cpu_available']:
                result['status']='INSPECTED_ONLY'
                result['reason']='Update container inspected only; stock 1.12 sources use RISC-V, current interpreter is Nios II. CPU image not extracted.'
                return result
            cpu,_=self.prepare(path)
            dbg=Nios2DebugSession(cpu)
            count=0
            # Single-threaded deterministic host model. Event scheduling is by
            # instruction count, NOT real time or CPU clock cycles.
            for event in scheduled:
                span=event['at_instruction']-count
                if span:
                    dbg.run(span)
                    count+=span if dbg.stop_reason.startswith('Budget exhausted') else 0
                    if count!=event['at_instruction']:break
                if event['action']=='ir':cpu.bus.set_remote(event['key'],event.get('repeat',1))
                elif event['action']=='release':cpu.bus.set_remote(None)
                else:cpu.bus.set_pushbuttons(event.get('pb0',False),event.get('pb1',False))
            if count<max_steps and not cpu.halt_reason and (not dbg.stop_reason or dbg.stop_reason.startswith('Budget exhausted')):
                dbg.run(max_steps-count)
            result['status']='EMULATED_PARTIAL'
            result['guest']={
                'pc':f'0x{cpu.pc:08x}','instructions':cpu.cycles,
                'halt_reason':cpu.halt_reason,'stop_reason':dbg.stop_reason,
                'lcd':list(cpu.bus.lcd_text()),
                'osd_control':cpu.bus.osd_controls(),
                'i2c_event_count':len(cpu.bus.i2c0_event_log),
                'mmio_event_count':len(cpu.bus.mmio_trace),
                'trace_tail':list(cpu.trace)[-30:],
                'mmio_tail':list(cpu.bus.mmio_trace)[-30:],
            }
            return result
        except (Nios2Fault,ValueError,OSError,UnicodeError,struct.error,zipfile.BadZipFile) as exc:
            result['status']='BLOCKED'
            result['reason']=str(exc)
            if cpu is not None:
                result['guest_at_fault']={'pc':f'0x{cpu.pc:08x}',
                    'instructions':cpu.cycles,
                    'trace_tail':list(cpu.trace)[-20:],
                    'mmio_tail':list(cpu.bus.mmio_trace)[-20:]}
            return result

    def compare(self,path_a,path_b,max_steps=10000,events=None):
        a=self.run(path_a,max_steps,events)
        b=self.run(path_b,max_steps,events)
        fm_a=a.get('firmware',{});fm_b=b.get('firmware',{})
        report={'tool':'NeoOSSC multi-firmware lab v7','hardware_profile':V6_PROFILE_ID,
                'hardware_profile_sha256':V6_PROFILE_SHA256,
                'a':a,'b':b,'summary':{
                    'identical_input_sha256':bool(fm_a and fm_b and fm_a['sha256']==fm_b['sha256']),
                    'both_guest_ran':a['status']=='EMULATED_PARTIAL' and b['status']=='EMULATED_PARTIAL',
                    'any_execution_blocked':a['status']=='BLOCKED' or b['status']=='BLOCKED',
                    'same_lcd':a.get('guest',{}).get('lcd')==b.get('guest',{}).get('lcd') if a.get('guest') and b.get('guest') else None,
                    'same_mmio_tail':a.get('guest',{}).get('mmio_tail')==b.get('guest',{}).get('mmio_tail') if a.get('guest') and b.get('guest') else None,
                    'flash_permission':False,'hardware_qualified':False,
                },
        }
        return report


def validate_v6_events(events,max_steps):
    if type(events) is not list or len(events)>200:
        raise Nios2Fault('Stimulus must be a list of at most 200 events')
    clean=[];last=-1
    for e in events:
        if type(e) is not dict:raise Nios2Fault('Stimulus entry must be an object')
        at=e.get('at_instruction');action=e.get('action')
        if type(at) is not int or not 0<=at<max_steps or at<last:
            raise Nios2Fault('Stimulus must be ordered by instruction count within the budget')
        last=at
        if action=='ir':
            if e.get('key') not in Nios2Bus.REMOTE_CODES:raise Nios2Fault('Unknown IR key')
            repeat=e.get('repeat',1)
            if type(repeat) is not int or not 1<=repeat<=255:raise Nios2Fault('Invalid repeat')
            clean.append({'at_instruction':at,'action':'ir','key':e['key'],'repeat':repeat})
        elif action=='release':clean.append({'at_instruction':at,'action':'release'})
        elif action=='buttons':
            if type(e.get('pb0',False)) is not bool or type(e.get('pb1',False)) is not bool:
                raise Nios2Fault('Pushbutton values must be booleans')
            clean.append({'at_instruction':at,'action':'buttons','pb0':e.get('pb0',False),'pb1':e.get('pb1',False)})
        else:raise Nios2Fault('Unknown event action')
    return clean

# ================== v7: RGBS to digital-video visual bench ==================
# Provenance: v1.12 RTL interfaces rtl/scanconverter.v, rtl/tvp7002_frontend.v,
# rtl/ossc.v and ip/sc_config/inc/sc_config_regs.h at SOURCE_COMMIT.
# Deliberately NOT a Verilator RTL run, analog TVP7002 SPICE model or HDMI TMDS.

@dataclass(frozen=True)
class V7VideoTiming:
    title: str
    pixel_clock_hz: float
    h_total: int
    v_total: int
    hsync_pixels: int
    h_backporch: int
    visible_width: int = 320
    visible_height: int = 224

    @property
    def horizontal_hz(self):
        return self.pixel_clock_hz/self.h_total

    @property
    def vertical_hz(self):
        return self.horizontal_hz/self.v_total


# NeoGeo Development Wiki / Framerate and Display timing (AES vs MVS clocks).
V7_VIDEO_SOURCES = {
    'AES NTSC RGBS': V7VideoTiming('AES NTSC RGBS',24_167_829/4,384,264,28,28),
    'AES PAL RGBS': V7VideoTiming('AES PAL RGBS',24_167_829/4,384,312,28,28),
    'MVS NTSC RGBS': V7VideoTiming('MVS NTSC RGBS',24_000_000/4,384,264,28,28),
    'AES NTSC jitter': V7VideoTiming('AES NTSC jitter',24_167_829/4,384,264,28,28),
    'No input signal': V7VideoTiming('No input signal',0,384,264,28,28),
}
V7_PREVIEW_W=640
V7_PREVIEW_H=448


def v7_clamp(value):
    return max(0,min(255,int(value)))


def v7_ppm_header(width,height):
    return f'P6\n{width} {height}\n255\n'.encode('ascii')


def v7_decode_sc_config(bus):
    """Guest MMIO word shadows, never assume uninitialized FPGA registers."""
    names=('fe_status','fe_status2','lt_status','hv_in','hv_in2','hv_in3',
           'hv_out','hv_out2','hv_out3','xy_out','xy_out2','misc','sl','sl2','sl3')
    return {names[i]:(int.from_bytes(bus.sc_config[i*4:i*4+4],'little')
                       if i in bus.sc_written else None)
            for i in range(15)}


def v7_guest_video_config(bus):
    """Read only guest-written fields; no silent reinterpretation of missing settings."""
    regs=v7_decode_sc_config(bus)
    if not all(regs[k] is not None for k in ('hv_out','hv_out2','misc','sl')):
        return None
    misc,sl,hi,hi2=regs['misc'],regs['sl'],regs['hv_out'],regs['hv_out2']
    # Bits taken verbatim from 1.12 sc_config_regs.h. Y repeat needs XY2;
    # without XY2 it is NOT a decoded line-multiplier.
    return {'h_total':hi&0xfff,'h_active':(hi>>12)&0xfff,
            'v_total':(hi2>>9)&0x7ff,'v_active':(hi2>>20)&0x7ff,
            'shadow_mask_code':(misc>>21)&3,'mask_brightness':misc&15,
            'sl_method':(sl>>30)&1,'sl_altern':(sl>>31)&1,
            'sl_overlay_bits':(sl>>24)&63,
            'source':'GUEST_AVALON_REGISTER_SHADOW_NOT_RTL'}


def v7_render_pipeline(source, pattern, settings, frame_index=0, jitter_us=0.0,
                       bus=None, from_guest=False):
    """Deterministic functional approximation producing a real RGB pixel buffer.

    Returns source and output PPM bitmaps and metadata. The interpretation of
    TVP/PLL lock, analog gain, scanlines and masks is *only an engineering host
    approximation*. Never use these frame bytes as proof of RTL / HDMI match.
    """
    if source not in V7_VIDEO_SOURCES:
        raise ValueError('Unsupported signal preset: '+str(source))
    if pattern not in ('RGB bars','Checkerboard','Grid / gradient'):
        raise ValueError('Unsupported test image')
    if type(frame_index) is not int or not 0<=frame_index<=1_000_000:
        raise ValueError('Invalid test frame index')
    if not isinstance(jitter_us,(int,float)) or not math.isfinite(jitter_us) or not 0<=jitter_us<=20:
        raise ValueError('Jitter must be 0..20 microseconds')
    if not isinstance(settings,dict):raise ValueError('Settings dictionary required')
    spec=V7_VIDEO_SOURCES[source]
    values=dict(settings)
    guest_regs=v7_guest_video_config(bus) if from_guest and bus is not None else None
    # Guest registers are not assumed equivalent to host menu choices.
    if from_guest and guest_regs is None:
        return {'status':'NO_GUEST_VIDEO_CONFIGURATION','source':source,'guest':True,
                'reason':'Guest has not initialized hv_out/hv_out2/misc/sl via Avalon',
                'source_ppm':v7_ppm_header(WIDTH,HEIGHT)+bytes(WIDTH*HEIGHT*3),
                'output_ppm':v7_ppm_header(V7_PREVIEW_W,V7_PREVIEW_H)+bytes(V7_PREVIEW_W*V7_PREVIEW_H*3),
                'qualified':False,'flash_permission':False}
    if from_guest:
        # GUI preview can depict guest mask code, but scanline intensity and
        # line repetition cannot be inferred from this subset. Do not invent.
        values={'sl_mode':0,'sl_str':0,'sl_type':0,
                'pm_240p':0,'shmask_mode':guest_regs['shadow_mask_code'],
                'mask_br':guest_regs['mask_brightness'],
                'gamma':0,'levels':0,'fir':0,
                'col.r_f_gain':26,'col.g_f_gain':26,'col.b_f_gain':26,
                'col.r_f_off':128,'col.g_f_off':128,'col.b_f_off':128}
    tolerance_ticks=int(values.get('linelen_tol',6))
    jitter_ticks=round(jitter_us*6.5)  # TVP internal clock = 6.5MHz; heuristic ONLY
    if source=='AES NTSC jitter' and jitter_us==0:jitter_ticks=13
    signal_present=spec.pixel_clock_hz>0
    sync_lock=signal_present and jitter_ticks<=tolerance_ticks
    line_rate=spec.horizontal_hz if signal_present else 0.0
    frame_rate=spec.vertical_hz if signal_present else 0.0
    hsync_low_us=(spec.hsync_pixels/spec.pixel_clock_hz)*1e6 if signal_present else 0.0
    # The input frame is synthetic digital RGB, not a sampled analog waveform.
    pixels=test_pattern(pattern,frame_index)
    source_body=bytearray(WIDTH*HEIGHT*3)
    digital=[]
    k=0
    for row in pixels:
        converted=[]
        for rgb in row:
            converted.append(tuple(v7_clamp((int(v)-128)*max(0,int(values.get('col.'+ch+'_f_gain',26)))//26+128+
                                          (int(values.get('col.'+ch+'_f_off',128))-128)//2)
                                   for ch,v in zip(('r','g','b'),rgb)))
            source_body[k:k+3]=bytes(rgb);k+=3
        digital.append(converted)
    source_ppm=v7_ppm_header(WIDTH,HEIGHT)+(bytes(source_body) if signal_present else bytes(len(source_body)))
    multiplier=int(values.get('pm_240p',1))+1
    if multiplier not in range(1,7):raise ValueError('Line multiplier must be 1..6')
    cfg=VirtualController(gamma=int(values.get('gamma',0)),levels=int(values.get('levels',0)),
                          fir=int(values.get('fir',0)),source='AES modeled' if source.startswith('AES') else 'MVS modeled',
                          locked=sync_lock)
    if not from_guest:
        digital=[process_row(r,cfg) for r in digital]
    mask_mode=int(values.get('shmask_mode',0))
    mask_br=int(values.get('mask_br',8))
    sl_mode=int(values.get('sl_mode',0))
    sl_type=int(values.get('sl_type',0))
    sl_str=int(values.get('sl_str',0))
    if not 0<=mask_mode<=3 or not 0<=mask_br<=15 or not 0<=sl_mode<=2 or not 0<=sl_str<=15 or not 0<=sl_type<=3:
        raise ValueError('Video setting outside stock 1.12 bounds')
    output=bytearray(V7_PREVIEW_W*V7_PREVIEW_H*3)
    # Visualization sampled at constant 2x: the conceptual output active size
    # is 320*n by 224*n, but the monitor shows a fixed 640x448 proxy.
    # It is NOT a cycle/pixel-identical scanconverter output for n!=2.
    if sync_lock:
        for y in range(HEIGHT):
            row=digital[y]
            for sub in range(2):
                screen_y=y*2+sub
                internal_line=min(multiplier-1,(sub*multiplier)//2)
                weakened=(sl_mode==2 or sl_mode==1 and multiplier>1) and multiplier>1 and internal_line==multiplier-1
                factor=(255-((sl_str+1)*15)) if weakened else 255
                for x,rgb in enumerate(row):
                    if mask_mode:
                        # Only illustrative patterns, not exact scanconverter.v masks.
                        phase=x%3
                        rgb=tuple(v if (idx==phase or mask_mode==2 and y%2==0)
                                  else v*(150+7*mask_br)//255 for idx,v in enumerate(rgb))
                    if weakened:rgb=tuple(v*factor//255 for v in rgb)
                    pos=(screen_y*V7_PREVIEW_W+x*2)*3
                    sample=bytes(rgb)
                    output[pos:pos+3]=sample
                    output[pos+3:pos+6]=sample
    # Modelled pixel clock at active resolution: display link and DE/HS/VS
    # counters only. No IT6613 TMDS encoder, PLL phase, or HDMI compliance.
    output_ppm=v7_ppm_header(V7_PREVIEW_W,V7_PREVIEW_H)+bytes(output)
    metadata={
        'status':'FUNCTIONAL_HOST_VIDEO_PREVIEW' if sync_lock else 'NO_SYNC',
        'source':source,'pattern':pattern,'pixel_clock_hz':spec.pixel_clock_hz,
        'horizontal_hz':line_rate,'vertical_hz':frame_rate,
        'total_pixels_per_line':spec.h_total,'total_lines_per_frame':spec.v_total,
        'hsync_pulse_us':round(hsync_low_us,4),
        'hsync_width_pixels':spec.hsync_pixels,'backporch_pixels':spec.h_backporch,
        'active_input':[WIDTH,HEIGHT],
        'configured_hsync_tolerance_ticks':tolerance_ticks,
        'injected_jitter_peak_6_5mhz_ticks':jitter_ticks,
        'sync_lock_heuristic':bool(sync_lock),
        'input_present':bool(signal_present),'adc_class':'8-bit RGB numerical approximation',
        'adc_device':'TVP7002','adc_guest_i2c_transactions':len(bus.i2c0_event_log) if bus else 0,
        'fpga_stage':'Python RGB mapping + line-replication/CRT illustration, NOT RTL',
        'multiplier_n':multiplier,'conceptual_active_output':[WIDTH*multiplier,HEIGHT*multiplier],
        'preview_resolution':[V7_PREVIEW_W,V7_PREVIEW_H],
        'preview_resampled':multiplier!=2,
        'rgb_bus_bits':24,'de_generated_model':bool(sync_lock),
        'hsync_vsync_generated_model':bool(sync_lock),
        'hdmi_transmitter':'IT6613','hdmi_tmds_modeled':False,
        'hdmi_guest_known_registers':len(bus.it6613_regs) if bus else 0,
        'osd_guest_rows_present':len([x for x in bus.osd_rows(0) if x]) if bus else 0,
        'source_ppm':source_ppm,'output_ppm':output_ppm,
        'pixel_digest_sha256':hashlib.sha256(output).hexdigest(),
        'settings_source':'guest Avalon write shadows (incomplete)' if from_guest else 'OSSC v1.12 host menu approximation',
        'guest_sc_regs':guest_regs if from_guest else None,
        'qualified':False,'flash_permission':False,
        'limits':['No TVP7002 analog electrical model','No RTL gate/cycle cosimulation',
                  'No PLL jitter or CDC model','No true IT6613 TMDS / HDMI protocol output',
                  'No complete official firmware 1.12 execution'],
    }
    return metadata


def v7_monitor_selftest():
    values=MenuController().values
    nominal=v7_render_pipeline('AES NTSC RGBS','RGB bars',values)
    pal=v7_render_pipeline('AES PAL RGBS','RGB bars',values)
    mvs=v7_render_pipeline('MVS NTSC RGBS','RGB bars',values)
    assert nominal['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
    assert abs(nominal['vertical_hz']-59.599)<0.01 and abs(pal['vertical_hz']-50.429)<0.01
    assert abs(mvs['vertical_hz']-59.1856)<0.01
    assert nominal['conceptual_active_output']==[640,448]
    assert nominal['output_ppm']!=v7_render_pipeline('No input signal','RGB bars',values)['output_ppm']
    assert set(v7_render_pipeline('No input signal','RGB bars',values)['output_ppm'].split(b'\n',3)[-1])=={0}
    no_sync=v7_render_pipeline('AES NTSC jitter','RGB bars',values)
    assert no_sync['status']=='NO_SYNC'
    loose=dict(values,linelen_tol=20)
    assert v7_render_pipeline('AES NTSC jitter','RGB bars',loose)['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
    scanned=dict(values,sl_mode=2,sl_str=10)
    assert v7_render_pipeline('AES NTSC RGBS','RGB bars',scanned)['pixel_digest_sha256']!=nominal['pixel_digest_sha256']
    for n in range(6):
        assert v7_render_pipeline('AES NTSC RGBS','RGB bars',dict(values,pm_240p=n))['conceptual_active_output']==[WIDTH*(n+1),HEIGHT*(n+1)]
    assert not nominal['hdmi_tmds_modeled'] and not nominal['flash_permission']
    bus=Nios2Bus()
    assert v7_render_pipeline('AES NTSC RGBS','RGB bars',values,bus=bus,from_guest=True)['status']=='NO_GUEST_VIDEO_CONFIGURATION'
    # Guest-visible shadow register tests and fail-closed FE status.
    for reg,v in ((6,384|(320<<12)|(28<<24)),(7,28|(264<<9)|(224<<20)),(11,0),(12,0x12345678)):
        bus.write(0x22000+4*reg,4,v,io=True)
        assert bus.read(0x22000+4*reg,4,io=True)==v
    decoded=v7_guest_video_config(bus)
    assert decoded['h_total']==384 and decoded['h_active']==320
    assert v7_render_pipeline('AES NTSC RGBS','RGB bars',values,bus=bus,from_guest=True)['status']=='FUNCTIONAL_HOST_VIDEO_PREVIEW'
    try:bus.read(0x22000,4,io=True)
    except Nios2Fault:pass
    else:raise AssertionError('Fabricated unwritten FE status was returned')
    try:bus.write(0x22000,4,1,io=True)
    except Nios2Fault:pass
    else:raise AssertionError('Guest write to read-only FE status accepted')
    try:bus.read(0x28000,4,io=True)
    except Nios2Fault:pass
    else:raise AssertionError('Fabricated PLL reset/readback was returned')
    # Missing FE status is never guessed, but explicit host injection is readable.
    try:bus.read(0x22000,4,io=True)
    except Nios2Fault:pass
    else:raise AssertionError('Frontend was modeled without injection')
    v0,v1=bus.inject_sc_video_status('AES NTSC RGBS',True)
    assert bus.read(0x22000,4,io=True)==v0 and v0&0x7ff==264
    assert bus.read(0x22004,4,io=True)==v1
    assert bus.sc_status_origin.startswith('INJECTED_HOST')
    bus.inject_sc_video_status('No input signal',False)
    assert bus.read(0x22000,4,io=True)&(1<<12)==0
    assert 'TMDS' in ', '.join(nominal['limits'][-2:]+nominal['limits'][:1]) or 'TMDS' in str(nominal['limits'])
    return {'test':'video-preview/source-ADC-FPGA-HDMI-boundaries','cases':23,
            'source_rates_hz':{k:round(v.vertical_hz,3) for k,v in V7_VIDEO_SOURCES.items()},
            'guest_sc_shadow':'pass','invalid_read_rejected':True,
            'real_rtl_cosimulation':False,'hdmi_tmds_output':False,
            'official_firmware_boot':False,'qualified':False}
# ======================= end v7 video extension ============================

def v7_guest_sc_program():
    """Synthetic Nios II machine program to write and read SC_CONFIG fields."""
    seq=[]
    def emit(op,a=0,b=0,imm=0):seq.append(n2_ienc(op,a,b,imm))
    def mov32(reg,value):
        emit(0x34,0,reg,(value>>16)&0xffff)
        emit(0x14,reg,reg,value&0xffff)
    mov32(8,0x22000)
    for offset,value in ((24,384|(320<<12)|(28<<24)),
                         (28,28|(264<<9)|(224<<20)),
                         (44,0x00000000),(48,0x10000000)):
        mov32(5,value)
        emit(0x35,8,5,offset)
    emit(0x37,8,6,24) # ldwio r6,24(r8) to verify mirror
    seq.append(n2_renc(0x34))
    return seq


# ------------------- GUI with separated provenance tiers ------------------

# ---------------------------------------------------------------------------
# v8 RTL laboratory: simulator-optional, source-reproducible, no RTL claim unless
# a pinned official Verilog module actually ran in Icarus and yielded a trace.
# All processing happens in the desktop application; no shell required.
# ---------------------------------------------------------------------------
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import queue

V8_RTL_COMMIT = '429b0f720178f98e96b7ab63ff79934ed6026536'
V8_RTL_PINS = {
    'rtl/tvp7002_frontend.v': '6e99bdb2fb0286a9f591ff9f19a3cc5d7e5a097e',
    'rtl/scanconverter.v': 'fe5c8efecca27feeee67a68cdea514926e871207',
    'rtl/linebuf.v': '4190b1f7fc745bceaff9beed42c15ef59a0ea0fd',
    'rtl/linebuf_top.v': '0c2ff812513744df0552cb2831ec9974bbb9de7e',
    'rtl/lpm_mult_sl.v': '7818116395114ba5b9413c9742d0719bd947c58b',
    'rtl/lpm_mult_8x5_9.v': 'e27b9dc8a65fcbbef06a5b425d28beb43e05d3dc',
    'rtl/videogen.v': '935f789647e8bd9c1a5f736a8d3d3d97962fd309',
    'rtl/ossc.v': '474bf1038b9cbba53e403fdbccafb477a3cf05b2',
}
V8_ANALOG_UNMODELED = ('TVP7002 analog PLL, ADC capture, clamp, analogue sync thresholds, '
                       'FPGA PLL phase, full scanconverter, IT6613 TMDS/HDCP/EDID/HDMI electrical output')


def v8_git_blob_sha1(data):
    """Git blob SHA (not plain SHA1), to pin to a historical OSSC source tree."""
    if not isinstance(data, bytes):
        raise ValueError('Expected file bytes')
    return hashlib.sha1(b'blob '+str(len(data)).encode('ascii')+b'\0'+data).hexdigest()


def v8_read_pinned_rtl(directory, rel='rtl/tvp7002_frontend.v'):
    if rel not in V8_RTL_PINS:
        raise ValueError('Unknown official Verilog file')
    path=Path(directory)/rel
    data=path.read_bytes()
    if not (100 < len(data) <= 131072):
        raise ValueError('Wrong official source length: '+rel)
    observed=v8_git_blob_sha1(data)
    if observed != V8_RTL_PINS[rel]:
        raise ValueError('OFFICIAL RTL SOURCE HASH MISMATCH: '+rel+'  got '+observed)
    return data


def v8_probe_tools(iverilog='',vvp=''):
    paths = {}
    for key,hint in [('iverilog',iverilog),('vvp',vvp)]:
        resolved=shutil.which(str(hint).strip()) if hint else shutil.which(key)
        paths[key]=str(Path(resolved).resolve()) if resolved and Path(resolved).is_file() else None
    return paths


def v8_rtl_environment(directory,iverilog='',vvp='',backend='icarus'):
    tools=v8_probe_tools(iverilog,vvp)
    report={'rtl_source_revision':V8_RTL_COMMIT,'board':'OSSC classic 1.8',
            'firmware_target':'v1.12', 'official_sources':{},'simulators':tools,
            'rtl_source_verified':False,'simulator_ready':all(tools.values()),
            'full_fpga_emulated':False,'analog_adc_emulated':False,
            'hdmi_tmds_emulated':False,'qualified':False,'flash_permission':False}
    for rel in V8_RTL_PINS:
        try:
            v8_read_pinned_rtl(directory,rel)
            report['official_sources'][rel]='VERIFIED'
        except (OSError,ValueError):
            report['official_sources'][rel]='MISSING_OR_HASH_INVALID'
    if backend=='verilator':
        report['simulators']['verilator']=shutil.which('verilator') or ('python -m verilator' if importlib.util.find_spec('verilator') is not None else None)
        report['simulator_ready']=bool(report['simulators']['verilator'])
    report['backend']=backend
    report['rtl_source_verified']=report['official_sources']['rtl/tvp7002_frontend.v']=='VERIFIED'
    report['status']='READY_TO_RUN_ISOLATED_ADC_RTL' if report['rtl_source_verified'] and report['simulator_ready'] else 'DEPENDENCY_MISSING'
    report['scope']='Only official tvp7002_frontend.v RTL is runnable; FPGA scanconverter and analogue + HDMI remain unmodeled.'
    return report


def v8_download_official_sources(directory, scope='frontend'):
    """Download byte-for-byte v1.12 HDL; never overwrite files with unverified bytes."""
    if scope not in ('frontend','all'):
        raise ValueError('Unknown scope')
    targets=['rtl/tvp7002_frontend.v'] if scope=='frontend' else list(V8_RTL_PINS)
    root=Path(directory)
    records=[]
    for rel in targets:
        source=f'https://raw.githubusercontent.com/marqs85/ossc/{V8_RTL_COMMIT}/{rel}'
        with urllib.request.urlopen(urllib.request.Request(source,headers={'User-Agent':'NeoOSSC-RTL-Source-Verification/8'}),timeout=25) as resp:
            body=resp.read(131073)
        if len(body)>131072 or v8_git_blob_sha1(body)!=V8_RTL_PINS[rel]:
            raise ValueError('Unexpected upstream content or hash: '+rel)
        target=root/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        # After verifying, atomic replacement protects a previously correct copy.
        with tempfile.NamedTemporaryFile(mode='wb',dir=target.parent,prefix='download_',delete=False) as tmp:
            tmp.write(body); pending=Path(tmp.name)
        try:pending.replace(target)
        finally:
            if pending.exists():pending.unlink()
        records.append({'source':rel,'size':len(body),'git_sha1':V8_RTL_PINS[rel]})
    return {'result':'VERIFIED_DOWNLOAD','revision':V8_RTL_COMMIT,'files':records,
            'full_fpga_emulated':False,'flash_permission':False}


def v8_guest_adc_program(source='AES NTSC RGBS'):
    """Synthetic Nios II guest program, writes official SC_CONFIG frontend words.

    This validates CPU -> Avalon MMIO -> RTL testbench provenance. It does NOT
    execute the genuine OSSC 1.12 program and does NOT program physical FPGA.
    """
    if source not in ('AES NTSC RGBS','AES PAL RGBS','MVS NTSC RGBS'):
        raise ValueError('Unrecognized Nios II guest ADC stimulus')
    spec=V7_VIDEO_SOURCES[source]
    seq=[]
    def emit(op,a=0,b=0,imm=0):seq.append(n2_ienc(op,a,b,imm))
    def mov32(reg,value):
        emit(0x34,0,reg,(value>>16)&0xffff)
        emit(0x14,reg,reg,value&0xffff)
    mov32(8,0x22000)
    for offset,value in ((12,(28<<24)|(320<<12)|384),
                         (16,(224<<20)|(spec.v_total<<9)|28),
                         (20,3|(1<<4))):
        mov32(5,value)
        emit(0x35,8,5,offset)
    emit(0x37,8,6,12)
    seq.append(n2_renc(0x34))
    return seq


def v8_guest_adc_registers(bus,source):
    """Read only Nios-II-authored MMIO words; reject mismatched test signals."""
    if not all(i in bus.sc_written for i in (3,4,5)):
        raise Nios2Fault('Frontend RTL requires guest writes hv_in/hv_in2/hv_in3')
    words=tuple(int.from_bytes(bus.sc_config[i*4:i*4+4],'little') for i in (3,4,5))
    ht=(words[0]&0xfff);ha=(words[0]>>12)&0xfff
    vt=(words[1]>>9)&0x7ff;va=(words[1]>>20)&0x7ff
    if source not in ('AES NTSC RGBS','AES PAL RGBS','MVS NTSC RGBS'):
        raise ValueError('Unsupported RTL digital input')
    expected=V7_VIDEO_SOURCES[source]
    if (ht,ha,vt,va)!=(expected.h_total,320,expected.v_total,224):
        raise Nios2Fault(f'Guest frontend MMIO conflicts with stimulus: {(ht,ha,vt,va)}')
    return words


def v8_make_adc_testbench(source='AES NTSC RGBS', frames=2, guest_registers=None):
    """Produce plain SystemVerilog deterministic RGB digital stimulus.

    This drives the RTL module's *digital* pins, not a SPICE TVP7002/ADC model.
    It is an acquisition-module smoke test only; no actual HDMI is generated.
    """
    if source not in ('AES NTSC RGBS','AES PAL RGBS','MVS NTSC RGBS'):
        raise ValueError('Unsupported RTL stimulus')
    if type(frames) is not int or not 1<=frames<=3:
        raise ValueError('Frames must be 1..3')
    timing=V7_VIDEO_SOURCES[source]
    hp=1e9/(2.0*timing.pixel_clock_hz)
    v_total=timing.v_total
    count=timing.h_total*v_total*frames
    if guest_registers is not None:
        if not isinstance(guest_registers,tuple) or len(guest_registers)!=3 or not all(type(w) is int and 0<=w<=0xffffffff for w in guest_registers):
            raise ValueError('Invalid guest-authored SC_CONFIG words')
    words=guest_registers or ((28<<24)|(320<<12)|384,(224<<20)|(v_total<<9)|28,3|(1<<4))
    # Only portable Icarus Verilog constructs; dump *post-RTL* DE/RGB/pos.
    # For this smoke test both digital sync pins receive identical edges.
    return '''`timescale 1ns/1ps
module neoossc_adc_tb;
  localparam integer HTOTAL = 384;
  localparam integer VTOTAL = %d;
  localparam integer TOTAL = %d;
  localparam real PIXEL_HALF_NS = %.9f;
  reg PCLK_i=0, CLK_MEAS_i=0, reset_n=0;
  reg [11:0] hx=0;
  reg [10:0] vy=0;
  integer sampled=0, captured=0, fd, timing_fd;
  wire [7:0] R_i=hx[7:0], G_i=vy[7:0], B_i=hx[7:0]^vy[7:0];
  wire HS_i=(hx >= 28);
  wire VS_i=(vy >= 3);
  wire DE_i=(hx >= 64 && hx < 384 && vy >= 20 && vy < 244);
  wire [7:0] R_o,G_o,B_o;
  wire HSYNC_o,VSYNC_o,DE_o,FID_o,interlace_flag,datavalid_o;
  wire [10:0] xpos_o,ypos_o,vtotal;
  wire frame_change,sof_scaler,sync_active;
  wire [19:0] pcnt_field;
  wire [7:0] hsync_width;
  wire [31:0] hv_in_config=32'h%08x;
  wire [31:0] hv_in_config2=32'h%08x;
  wire [31:0] hv_in_config3=32'h%08x;
  always #(PIXEL_HALF_NS) PCLK_i=~PCLK_i;
  always #18.518518519 CLK_MEAS_i=~CLK_MEAS_i; // 27 MHz reference
  tvp7002_frontend dut (
    .PCLK_i(PCLK_i), .CLK_MEAS_i(CLK_MEAS_i), .reset_n(reset_n),
    .R_i(R_i), .G_i(G_i), .B_i(B_i),
    .HS_i(HS_i), .VS_i(VS_i), .HSYNC_i(HS_i), .VSYNC_i(VS_i),
    .DE_i(DE_i), .FID_i(1'b0), .sogref_update_i(1'b0), .vsync_i_type(1'b0),
    .hv_in_config(hv_in_config), .hv_in_config2(hv_in_config2), .hv_in_config3(hv_in_config3), .misc_config(32'b0),
    .R_o(R_o), .G_o(G_o), .B_o(B_o), .HSYNC_o(HSYNC_o), .VSYNC_o(VSYNC_o),
    .DE_o(DE_o), .FID_o(FID_o), .interlace_flag(interlace_flag),
    .datavalid_o(datavalid_o), .xpos_o(xpos_o), .ypos_o(ypos_o),
    .vtotal(vtotal), .frame_change(frame_change), .sof_scaler(sof_scaler),
    .pcnt_field(pcnt_field), .hsync_width(hsync_width), .sync_active(sync_active)
  );
  initial begin
    timing_fd=$fopen("rtl_timing.csv","w");
    if (timing_fd==0) $fatal(1,"Cannot open timing trace");
    $fdisplay(timing_fd,"cycle,hs,vs,de,valid,vtotal");
    fd=$fopen("rtl_output.csv","w");
    if (fd==0) $fatal(1,"Cannot open output trace");
    $fdisplay(fd,"cycle,x,y,r,g,b,de,hs,vs");
    repeat(12) @(negedge PCLK_i);
    reset_n=1'b1;
    wait (sampled >= TOTAL);
    $fclose(fd);
    $fclose(timing_fd);
    $display("NEOOSSC_RTL_DONE sampled=%%0d captured=%%0d lock=%%b vtotal=%%0d",sampled,captured,sync_active,vtotal);
    $finish;
  end
  always @(posedge PCLK_i) begin
    if (!reset_n) begin
      hx<=0; vy<=0; sampled<=0; captured<=0;
    end else begin
      $fdisplay(timing_fd,"%%0d,%%0d,%%0d,%%0d,%%0d,%%0d",sampled,HSYNC_o,VSYNC_o,DE_o,datavalid_o,vtotal);
      sampled <= sampled+1;
      if (DE_o === 1'b1 && datavalid_o === 1'b1 &&
          (^({R_o,G_o,B_o,xpos_o,ypos_o}) !== 1'bx) && captured < 230000) begin
        $fdisplay(fd,"%%0d,%%0d,%%0d,%%0d,%%0d,%%0d,1,%%0d,%%0d",
                  sampled,xpos_o,ypos_o,R_o,G_o,B_o,HSYNC_o,VSYNC_o);
        captured <= captured+1;
      end
      if (hx==HTOTAL-1) begin
        hx<=0;
        if (vy==VTOTAL-1) vy<=0;
        else vy<=vy+1;
      end else hx<=hx+1;
    end
  end
endmodule
''' % (v_total,count,hp,*words)


def v8_rtl_csv_preview(data,max_rows=230000):
    """Reconstruct the visible *captured RTL* pixels with strict trace bounds.

    No interpolation; missing pixels stay black and are marked incomplete.
    The RTL's outputs, not the old Python postprocessing, fill this buffer.
    """
    if isinstance(data, bytes):
        data=data.decode('ascii','strict')
    if len(data)>25_000_000:raise ValueError('RTL trace too large')
    lines=data.splitlines()
    if not lines or lines[0]!='cycle,x,y,r,g,b,de,hs,vs':
        raise ValueError('Unrecognized RTL trace CSV')
    if len(lines)-1>max_rows:raise ValueError('RTL trace exceeds limit')
    rgb=bytearray(320*224*3)
    seen=set()
    active=0
    for row in lines[1:]:
        fields=row.split(',')
        if len(fields)!=9 or not all(re.fullmatch(r'\d+',x) for x in fields):
            raise ValueError('Invalid RTL trace row')
        vals=[int(x) for x in fields]
        cycle,x,y,r,g,b,de,hs,vs=vals
        if cycle>2_000_000 or not all(0<=v<=255 for v in (r,g,b)) or de!=1 or hs>1 or vs>1:
            raise ValueError('Out-of-range RTL output')
        if 0<=x<320 and 0<=y<224:
            index=(y*320+x)*3
            rgb[index:index+3]=bytes((r,g,b))
            seen.add((x,y));active+=1
    return {'ppm':v7_ppm_header(320,224)+bytes(rgb),
            'unique_pixels':len(seen),'captured_visible_samples':active,
            'pixel_coverage':round(len(seen)/(320*224),4),
            'frame_digest_sha256':hashlib.sha256(rgb).hexdigest()}


def v10_validate_timing_trace(path, vtotal, frames):
    """Check the declared separated-sync digital fixture, without DUT coordinates.

    Contract: H=384, HS=28, H-back=28, active=320x224, VS=3,
    V-back=1. Official regenerated VS is shortened by one line (source stage 1).
    Registered output observation is delayed 5 cycles. Skip first startup frame.
    This does not validate analogue lock, measurement counters, or other modes.
    """
    import csv
    if vtotal not in (264,312) or frames not in (1,2,3):
        raise ValueError('Unsupported digital timing contract')
    path=Path(path)
    if not path.is_file() or path.stat().st_size>30_000_000:
        raise ValueError('Missing or oversized full-cycle timing trace')
    expected_cycles=384*vtotal*frames
    checked=active=seen=0
    last_vtotal=None
    with path.open(newline='') as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=['cycle','hs','vs','de','valid','vtotal']:
            raise ValueError('Invalid timing trace columns')
        for row in reader:
            cycle=int(row['cycle'])
            if cycle!=seen or seen>=expected_cycles:
                raise ValueError('Missing, duplicate or excess timing cycle')
            seen+=1
            if cycle<384*vtotal:continue
            delayed=cycle-5
            x=delayed%384
            y=(delayed//384)%vtotal
            expected={'hs':int(x>=28),'vs':int(not 1<=y<3),
                      'de':int(56<=x<376 and 4<=y<228),'valid':1}
            for signal,value in expected.items():
                if int(row[signal])!=value:
                    raise ValueError(f'Timing mismatch at cycle {cycle}: {signal}')
            checked+=1
            active+=expected['de']
            last_vtotal=row['vtotal']
    if seen!=expected_cycles:
        raise ValueError('Truncated timing trace')
    return {'status':'PASS' if checked else 'NOT_CHECKED_STARTUP_ONLY',
            'scope':'separated-sync fixture HS/VS/DE/datavalid after one warmup frame',
            'cycles_recorded':seen,'cycles_checked':checked,'active_cycles':active,
            'warmup_frames_excluded':1,'last_vtotal_observed':last_vtotal,
            'measurement_counter_verified':False,'physical_timing_verified':False}


def v8_run_frontend_rtl(directory,source='AES NTSC RGBS',frames=2,iverilog='',vvp='',guest_registers=None,backend='icarus',artifacts=None):
    """Run the *official RTL* in Icarus, if present. No simulator => BLOCKED."""
    original=v8_read_pinned_rtl(directory)
    if backend not in ('icarus','verilator'):
        raise ValueError('Unknown RTL backend')
    tools=v8_probe_tools(iverilog,vvp)
    if backend=='icarus' and (not tools['iverilog'] or not tools['vvp']):
        raise RuntimeError('Icarus Verilog (iverilog et vvp) est requis pour exécuter le RTL officiel')
    if backend=='verilator':
        executable=shutil.which('verilator')
        if executable:
            verilator=[executable]
        elif importlib.util.find_spec('verilator') is not None:
            verilator=[sys.executable,'-m','verilator']
        else:
            raise RuntimeError('Verilator is required for this RTL backend')
    bench=v8_make_adc_testbench(source,frames,guest_registers)
    if artifacts:
        # Request output-pin waves for the last frame. Verilator may ignore
        # dumpvars/dumpoff scope; trace-depth limits its hierarchy to the top.
        wave='''  initial begin
    $dumpfile("frontend.vcd");
    $dumpvars(0,neoossc_adc_tb.PCLK_i,neoossc_adc_tb.R_o,neoossc_adc_tb.G_o,
                 neoossc_adc_tb.B_o,neoossc_adc_tb.HSYNC_o,neoossc_adc_tb.VSYNC_o,
                 neoossc_adc_tb.DE_o,neoossc_adc_tb.datavalid_o,
                 neoossc_adc_tb.xpos_o,neoossc_adc_tb.ypos_o);
    $dumpoff;
    wait(sampled >= TOTAL-HTOTAL*VTOTAL);
    $dumpon;
  end
'''
        bench=bench.replace('  initial begin',wave+'  initial begin',1)

    with tempfile.TemporaryDirectory(prefix='neoossc_rtl_v8_') as tmp:
        work=Path(tmp)
        (work/'tvp7002_frontend.v').write_bytes(original)
        (work/'neoossc_adc_tb.sv').write_text(bench,encoding='ascii')
        commands=[
            [tools['iverilog'],'-g2012','-s','neoossc_adc_tb','-o','rtl_sim.vvp','neoossc_adc_tb.sv','tvp7002_frontend.v'],
            [tools['vvp'],'rtl_sim.vvp'],
        ]
        if backend=='verilator':
            commands=[verilator+['--binary','--timing','--trace','--trace-depth','1','-Wno-fatal','-j','2',
                        '--top-module','neoossc_adc_tb','--Mdir','obj_dir',
                        'neoossc_adc_tb.sv','tvp7002_frontend.v'],
                      [str(work/'obj_dir'/'Vneoossc_adc_tb')]]
        logs=[]
        for command_index,cmd in enumerate(commands):
            run=subprocess.run(cmd,cwd=work,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                               timeout=120,text=True,errors='replace')
            if artifacts:
                logdir=Path(artifacts)
                logdir.mkdir(parents=True,exist_ok=True)
                (logdir/f'command_{command_index}.stdout.log').write_text(run.stdout,encoding='utf-8')
                (logdir/f'command_{command_index}.stderr.log').write_text(run.stderr,encoding='utf-8')
            logs.append({'program':Path(cmd[0]).name,'returncode':run.returncode,
                         'stdout':run.stdout[-6000:],'stderr':run.stderr[-6000:]})
            if run.returncode!=0:
                raise RuntimeError('RTL compile/simulation FAILED ('+Path(cmd[0]).name+'): '+run.stderr[-2000:])
        log=logs[-1]['stdout']
        m=re.search(r'NEOOSSC_RTL_DONE sampled=(\d+) captured=(\d+) lock=([01xXzZ]) vtotal=([0-9xXzZ]+)',log)
        if not m:raise RuntimeError('RTL simulation missing completion handshake')
        trace=work/'rtl_output.csv'
        if not trace.exists() or trace.stat().st_size>25_000_000:
            raise RuntimeError('RTL trace missing/oversized')
        waveform=v10_validate_timing_trace(work/'rtl_timing.csv',V7_VIDEO_SOURCES[source].v_total,frames)
        result=v8_rtl_csv_preview(trace.read_bytes())
        sample_count,capture_count=int(m.group(1)),int(m.group(2))
        if sample_count!=V7_VIDEO_SOURCES[source].h_total*V7_VIDEO_SOURCES[source].v_total*frames:
            raise RuntimeError('RTL clock-cycle budget mismatch')
        if capture_count < result['captured_visible_samples']:
            raise RuntimeError('RTL capture counter inconsistency')
        report={'status':'RTL_EXECUTED_UNQUALIFIED','source':source,
                'backend':backend,
                'initialization_model':('two-state zero-initialized; reset_n unused by official module' if backend=='verilator' else 'four-state; uninitialized state may remain X'),
                'timing_oracle_passed':False,
                'digital_waveform_oracle':waveform,
                'official_rtl_git_blob_sha1':V8_RTL_PINS['rtl/tvp7002_frontend.v'],
                'official_commit':V8_RTL_COMMIT,'module':'rtl/tvp7002_frontend.v',
                'stimulus':'digital RGB/HS/VS/DE, 27MHz measurement clock; no ADC electrical model',
                'frames_stimulated':frames,'input_cycles':sample_count,
                'frontend_register_source':('NIOS_II_GUEST_SC_CONFIG' if guest_registers is not None else 'TESTBENCH_DIGITAL_FIXTURE'),
                'frontend_words':[f'0x{w:08x}' for w in (guest_registers or ((28<<24)|(320<<12)|384,(224<<20)|(V7_VIDEO_SOURCES[source].v_total<<9)|28,19))],
                'samples_reported':capture_count,'sync_active_final':m.group(3),
                'rtl_vtotal_final':m.group(4),
                'frame_digest_sha256':result['frame_digest_sha256'],
                'unique_visible_pixels':result['unique_pixels'],
                'pixel_coverage':result['pixel_coverage'],
                'tool_logs':logs,'full_fpga_emulated':False,'analog_adc_emulated':False,
                'hdmi_tmds_emulated':False,'firmware_boot_verified':False,
                'flash_permission':False,'qualification':'NOT_QUALIFIED'}
        if artifacts:
            target=Path(artifacts)
            target.mkdir(parents=True,exist_ok=True)
            for name in ('tvp7002_frontend.v','neoossc_adc_tb.sv','rtl_output.csv','rtl_timing.csv','frontend.vcd'):
                if (work/name).exists():
                    shutil.copyfile(work/name,target/name)
            (target/'preview.ppm').write_bytes(result['ppm'])
            report['artifact_sha256']={f.name:hashlib.sha256(f.read_bytes()).hexdigest()
                                      for f in target.iterdir() if f.name in ('tvp7002_frontend.v','neoossc_adc_tb.sv','rtl_output.csv','rtl_timing.csv','frontend.vcd','preview.ppm')}
            (target/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        return report,result['ppm']


def v8_rtl_selftest():
    payload=b'deterministic blob bytes'
    assert v8_git_blob_sha1(payload)==hashlib.sha1(b'blob 24\0'+payload).hexdigest()
    expected=v8_make_adc_testbench('AES NTSC RGBS',2)
    assert 'tvp7002_frontend dut' in expected and 'TOTAL = 202752' in expected
    expected_pal=v8_make_adc_testbench('AES PAL RGBS',1)
    assert "32'h1c140180" in expected
    guest=Nios2CPU()
    program=v8_guest_adc_program('AES PAL RGBS')
    guest.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in program))
    guest.run(len(program))
    guest_regs=v8_guest_adc_registers(guest.bus,'AES PAL RGBS')
    assert 'NIOS_II' not in v8_make_adc_testbench('AES PAL RGBS',1,guest_regs)
    assert guest_regs[1]>>9 & 0x7ff == 312
    try:v8_guest_adc_registers(guest.bus,'MVS NTSC RGBS')
    except Nios2Fault:pass
    else:raise AssertionError('Guest/source mismatch must fail closed')
    assert 'TOTAL = 119808' in expected_pal
    try:v8_make_adc_testbench('No input signal',1)
    except ValueError:pass
    else:raise AssertionError('Must reject non-RGBS RTL stimulus')
    try:v8_read_pinned_rtl(tempfile.gettempdir())
    except (OSError,ValueError):pass
    else:raise AssertionError('Unpinned RTL should not pass')
    trace='cycle,x,y,r,g,b,de,hs,vs\n0,0,0,12,23,34,1,1,0\n1,319,223,255,1,2,1,0,1\n'
    result=v8_rtl_csv_preview(trace)
    assert result['unique_pixels']==2
    assert result['ppm'].startswith(b'P6\n320 224\n255\n')
    assert result['ppm'][-3:]==bytes((255,1,2))
    for attack in ['cycle,x,y,r,g,b,de,hs,vs\n0,0,0,X,2,3,1,0,1\n',
                   'cycle,x,y,r,g,b,de,hs,vs\n0,0,0,999,2,3,1,0,1\n',
                   'cycle,x,y,r,g,b,de,hs,vs\n0,0,0,5,2,3,0,0,1\n']:
        try:v8_rtl_csv_preview(attack)
        except ValueError:pass
        else:raise AssertionError('Invalid RTL output was accepted')
    return {'result':'PASS','scope':'RTL bridge generation, Git source provenance, CSV validation; no HDL executed here',
            'official_commit':V8_RTL_COMMIT,'generated_iverilog_testbench':True,
            'capture_csv_validated':True,'guest_mmio_provenance':True,'simulator_executed':False,'flash_permission':False}

class NeoOSSCBenchV2(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('NeoOSSC | OSSC 1.8 | Nios II + RTL co-sim lab v8')
        self.configure(background='#141d29')
        self.minsize(1140,710)
        self.geometry('1320x850')
        self.menu_controller=MenuController()  # host-only transcription of menu.c
        self.cpu=Nios2CPU()  # actual Nios II opcodes, NOT connected to menu callbacks
        self.debugger=Nios2DebugSession(self.cpu)
        self.break_addr=tk.StringVar(value='0x10020')
        self.watch_addr=tk.StringVar(value='0x10080')
        self.watch_mode=tk.StringVar(value='rw')
        self.memory_addr=tk.StringVar(value='0x10000')
        self.video_cfg=VirtualController()
        self.pattern=tk.StringVar(value='RGB bars')
        self.mask=tk.StringVar(value='None')
        self.signal=tk.StringVar(value='AES NTSC (scenario)')
        self.guest_status=tk.StringVar(value='No Nios II ELF or raw instruction image loaded.')
        self.guest_entry=tk.StringVar(value='0x10000')
        self.fw_lab=FirmwareLabV6()
        self.fw_a=tk.StringVar(value='')
        self.fw_b=tk.StringVar(value='')
        self.fw_steps=tk.StringVar(value='10000')
        self.fw_last_report=None
        self.photo=None
        self.v7_source=tk.StringVar(value='AES NTSC RGBS')
        self.v7_pattern=tk.StringVar(value='RGB bars')
        self.v7_control=tk.StringVar(value='Menu 1.12 (modèle)')
        self.v7_jitter=tk.DoubleVar(value=0)
        self.v7_live=tk.BooleanVar(value=False)
        self.v7_show_osd=tk.BooleanVar(value=True)
        self.v7_guest_message=tk.StringVar(value='CPU : aucune image du firmware officiel 1.12 exécutée')
        self.v7_frame_counter=0
        self.v7_monitor_photo=None
        self.v7_adc_photo=None
        self.v7_last_frame=None
        self.v8_rtl_dir=tk.StringVar(value=str(Path.home()/'NeoOSSC'/'official_ossc_1_12'))
        self.v8_iverilog=tk.StringVar(value=shutil.which('iverilog') or '')
        self.v8_backend=tk.StringVar(value='verilator')
        self.v8_vvp=tk.StringVar(value=shutil.which('vvp') or '')
        self.v8_source=tk.StringVar(value='AES NTSC RGBS')
        self.v8_frames=tk.IntVar(value=2)
        self.v8_guest_mmio=tk.BooleanVar(value=False)
        self.v8_events=queue.Queue()
        self.v8_busy=False
        self.v8_photo=None
        self.v8_last_report=None
        self._make()
        self._update_front()
        self._update_video()
        self._update_cpu()
        self._update_monitor()
        self.after(850,self._v7_timer)
        self.after(150,self._v8_poll)

    def _make(self):
        title=tk.Frame(self,bg='#141d29');title.pack(fill='x',padx=16,pady=(13,8))
        tk.Label(title,text='NeoOSSC   •   OSSC PCB 1.8 / firmware 1.12',font=('Segoe UI',18,'bold'),fg='#e9f2fa',bg='#141d29').pack(anchor='w')
        tk.Label(title,text='NON QUALIFIÉ POUR FLASHAGE • FPGA/ADC/HDMI : aperçu fonctionnel, sans RTL ni TMDS • pas de démarrage complet FW 1.12',fg='#ffce7a',bg='#141d29',font=('Segoe UI',10)).pack(anchor='w',pady=(4,0))
        nb=ttk.Notebook(self);nb.pack(fill='both',expand=True,padx=16,pady=(0,12))
        self.v7_notebook=nb
        screen=tk.Frame(nb,bg='#1d2a3a');nb.add(screen,text='  ÉCRAN OSSC / HDMI  ')
        front=tk.Frame(nb,bg='#1d2a3a');nb.add(front,text='  LCD / menus 1.12 + image  ')
        guest=tk.Frame(nb,bg='#1d2a3a');nb.add(guest,text='  CPU Nios II / machine code  ')
        diag=tk.Frame(nb,bg='#1d2a3a');nb.add(diag,text='  Diagnostics et limites  ')
        fw=tk.Frame(nb,bg='#1d2a3a');nb.add(fw,text='  Lab multi-firmware A/B  ')
        self._build_monitor(screen)
        self._build_front(front)
        self._build_guest(guest)
        self._build_diag(diag)
        self._build_firmware(fw)
        rtl=tk.Frame(nb,bg='#1d2a3a');nb.add(rtl,text='  RTL FPGA / TVP7002  ')
        self._build_rtl_lab(rtl)
        self.bind('<Up>',lambda e:self._menu_button('UP'))
        self.bind('<Down>',lambda e:self._menu_button('DOWN'))
        self.bind('<Left>',lambda e:self._menu_button('LEFT'))
        self.bind('<Right>',lambda e:self._menu_button('RIGHT'))
        self.bind('<Return>',lambda e:self._menu_button('OK'))
        self.bind('<Escape>',lambda e:self._menu_button('BACK'))

    # ---------------------- v8 RTL lab: real HDL when Icarus is present ------
    def _build_rtl_lab(self,parent):
        tk.Label(parent,text='Laboratoire RTL OSSC 1.12 — Cyclone IV E / TVP7002',
                 bg='#1d2a3a',fg='#eff4ff',font=('Segoe UI',15,'bold')).pack(anchor='w',padx=17,pady=(13,3))
        tk.Label(parent,text='Mode réel : simulateur HDL externe, Verilog officiel épinglé • stimulation RGB numérique uniquement • ni ADC analogique, ni HDMI TMDS',
                 bg='#1d2a3a',fg='#ffc783',font=('Segoe UI',10)).pack(anchor='w',padx=17,pady=(0,10))
        paths=tk.Frame(parent,bg='#1d2a3a');paths.pack(fill='x',padx=17)
        tk.Label(paths,text='Sources RTL 1.12',bg='#1d2a3a',fg='#cce2f8',width=16,anchor='w').grid(row=0,column=0,sticky='w')
        tk.Entry(paths,textvariable=self.v8_rtl_dir,width=84).grid(row=0,column=1,sticky='ew',padx=5)
        tk.Button(paths,text='Dossier…',command=self._v8_choose_rtl).grid(row=0,column=2,padx=4)
        tk.Button(paths,text='Télécharger le RTL officiel',command=self._v8_download_rtl,bg='#386187',fg='white').grid(row=0,column=3,padx=5)
        tk.Label(paths,text='Icarus / iverilog',bg='#1d2a3a',fg='#cce2f8',width=16,anchor='w').grid(row=1,column=0,sticky='w',pady=4)
        tk.Entry(paths,textvariable=self.v8_iverilog,width=84).grid(row=1,column=1,sticky='ew',padx=5)
        tk.Button(paths,text='Choisir…',command=lambda:self._v8_choose_exec(self.v8_iverilog)).grid(row=1,column=2,padx=4)
        tk.Label(paths,text='Icarus / vvp',bg='#1d2a3a',fg='#cce2f8',width=16,anchor='w').grid(row=2,column=0,sticky='w',pady=4)
        tk.Entry(paths,textvariable=self.v8_vvp,width=84).grid(row=2,column=1,sticky='ew',padx=5)
        tk.Button(paths,text='Choisir…',command=lambda:self._v8_choose_exec(self.v8_vvp)).grid(row=2,column=2,padx=4)
        ttk.Combobox(paths,textvariable=self.v8_backend,state='readonly',values=('verilator','icarus'),width=15).grid(row=3,column=1,sticky='w',padx=5)
        tk.Label(paths,text='Simulateur RTL',bg='#1d2a3a',fg='#cce2f8').grid(row=3,column=0,sticky='w')
        paths.grid_columnconfigure(1,weight=1)
        controls=tk.Frame(parent,bg='#1d2a3a');controls.pack(fill='x',padx=17,pady=(9,9))
        tk.Label(controls,text='Signal numérique',bg='#1d2a3a',fg='#d6e6f6').pack(side='left')
        ttk.Combobox(controls,textvariable=self.v8_source,width=19,state='readonly',
                     values=('AES NTSC RGBS','AES PAL RGBS','MVS NTSC RGBS')).pack(side='left',padx=7)
        tk.Label(controls,text='Trames',bg='#1d2a3a',fg='#d6e6f6').pack(side='left',padx=(9,0))
        tk.Spinbox(controls,textvariable=self.v8_frames,from_=1,to=3,width=4).pack(side='left',padx=6)
        tk.Checkbutton(controls,text='Depuis CPU Nios II',variable=self.v8_guest_mmio,
                       bg='#1d2a3a',fg='#dfeefa',selectcolor='#20364f',
                       activebackground='#1d2a3a',activeforeground='#dfeefa').pack(side='left',padx=3)
        tk.Button(controls,text='ROM test ADC',command=self._v8_guest_adc_demo).pack(side='left',padx=3)
        tools_row=tk.Frame(parent,bg='#1d2a3a');tools_row.pack(fill='x',padx=17,pady=(0,8))
        tk.Button(tools_row,text='Vérifier dépendances',command=self._v8_check_rtl,bg='#386187',fg='white').pack(side='left',padx=(0,8))
        self.v8_go=tk.Button(tools_row,text='Exécuter RTL TVP7002',command=self._v8_run_rtl,bg='#29694e',fg='white')
        self.v8_go.pack(side='left',padx=5)
        tk.Button(tools_row,text='Afficher écran (modèle)',command=lambda:self.v7_notebook.select(0)).pack(side='left',padx=5)
        self.v8_status=tk.StringVar(value='Non exécuté. Les images du premier onglet sont uniquement des modèles Python.')
        tk.Label(parent,textvariable=self.v8_status,bg='#202a36',fg='#ffcd85',font=('Consolas',10),
                 justify='left',anchor='w',wraplength=1220).pack(fill='x',padx=17,pady=(0,10))
        lower=tk.Frame(parent,bg='#1d2a3a');lower.pack(fill='both',expand=True,padx=17,pady=(0,13))
        left=tk.Frame(lower,bg='#1d2a3a');left.pack(side='left',padx=(0,12),anchor='n')
        tk.Label(left,text='PIXELS DE SORTIE DU RTL FRONTEND (si réellement exécuté)',
                 fg='#d5e8f6',bg='#1d2a3a',font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(0,4))
        self.v8_canvas=tk.Canvas(left,width=640,height=448,bg='#080d15',highlightbackground='#7495af',highlightthickness=1)
        self.v8_canvas.pack(anchor='nw')
        self.v8_canvas.create_text(320,210,text='AUCUN RTL EXÉCUTÉ',fill='#ffbf8a',font=('Consolas',20,'bold'))
        self.v8_canvas.create_text(320,245,text='L’aperçu Python n’est pas réutilisé ici',fill='#9cb4c9',font=('Consolas',11))
        right=tk.Frame(lower,bg='#1d2a3a');right.pack(side='left',fill='both',expand=True,anchor='n')
        tk.Label(right,text='PROVENANCE / DIAGNOSTICS',bg='#1d2a3a',fg='#d5e8f6',font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(0,4))
        scroll=tk.Scrollbar(right,orient='vertical');scroll.pack(side='right',fill='y')
        self.v8_report=tk.Text(right,font=('Consolas',10),fg='#d8e6f5',bg='#101c2b',height=25,
                               wrap='word',yscrollcommand=scroll.set,state='disabled')
        self.v8_report.pack(fill='both',expand=True);scroll.config(command=self.v8_report.yview)
        self._v8_show_report({'status':'NOT_RUN','board':'OSSC 1.8','firmware_target':'1.12',
                              'task':'Run OFFICIAL v1.12 tvp7002_frontend Verilog with Icarus, if installed.',
                              'unmodeled':V8_ANALOG_UNMODELED,'qualification':'NOT_QUALIFIED','flash_permission':False})

    def _v8_show_report(self,report):
        self.v8_last_report=report
        if not hasattr(self,'v8_report'):return
        self.v8_report.config(state='normal');self.v8_report.delete('1.0','end')
        self.v8_report.insert('1.0',json.dumps(report,indent=2,ensure_ascii=False,default=str))
        self.v8_report.config(state='disabled')

    def _v8_choose_rtl(self):
        from tkinter import filedialog
        folder=filedialog.askdirectory(title='Répertoire contenant rtl/tvp7002_frontend.v')
        if folder:self.v8_rtl_dir.set(folder)

    def _v8_choose_exec(self,var):
        from tkinter import filedialog
        filename=filedialog.askopenfilename(title='Sélectionner exécutable Icarus')
        if filename:var.set(filename)

    def _v8_check_rtl(self):
        report=v8_rtl_environment(self.v8_rtl_dir.get(),self.v8_iverilog.get(),self.v8_vvp.get(),self.v8_backend.get())
        self._v8_show_report(report)
        if report['status']=='READY_TO_RUN_ISOLATED_ADC_RTL':
            self.v8_status.set('RTL officiel vérifié et Icarus trouvé. Simulation FPGA frontend autorisée (non qualifiante).')
        else:self.v8_status.set('Dépendance manquante : vérifier la source et installer Icarus Verilog (iverilog + vvp).')

    def _v8_async(self,fn,task_name):
        if self.v8_busy:return
        self.v8_busy=True
        self.v8_go.config(state='disabled')
        self.v8_status.set(task_name+'… aucune exécution de firmware 1.12 complet')
        def worker():
            try:self.v8_events.put(('ok',fn()))
            except Exception as exc:self.v8_events.put(('error',str(exc)))
        threading.Thread(target=worker,daemon=True).start()

    def _v8_download_rtl(self):
        target=self.v8_rtl_dir.get()
        self._v8_async(lambda:v8_download_official_sources(target,'frontend'),'Téléchargement de la source RTL épinglée')

    def _v8_guest_adc_demo(self):
        try:
            program=v8_guest_adc_program(self.v8_source.get())
            self._cpu_reset()
            self.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in program))
            self.debugger.run(len(program))
            words=v8_guest_adc_registers(self.cpu.bus,self.v8_source.get())
            self.v8_guest_mmio.set(True)
            self._update_cpu()
            self.v8_status.set('ROM Nios II de TEST exécutée : %d instructions ; SC_CONFIG=%s (pas le FW 1.12)' % (
                len(program),','.join('0x%08x'%w for w in words)))
        except (ValueError,Nios2Fault) as exc:
            self.v8_status.set('Configuration CPU bloquée : '+str(exc))

    def _v8_run_rtl(self):
        folder=self.v8_rtl_dir.get();src=self.v8_source.get()
        try:count=int(self.v8_frames.get())
        except (ValueError,tk.TclError):
            self.v8_status.set('Nombre de trames invalide (1 à 3)');return
        tool=self.v8_iverilog.get();runner=self.v8_vvp.get();backend=self.v8_backend.get()
        try:guest_regs=v8_guest_adc_registers(self.cpu.bus,src) if self.v8_guest_mmio.get() else None
        except (ValueError,Nios2Fault) as exc:
            self.v8_status.set('RTL bloqué (registres CPU absents/incompatibles) : '+str(exc));return
        self._v8_async(lambda:v8_run_frontend_rtl(folder,src,count,tool,runner,guest_regs,backend=backend),'Simulation du RTL officiel TVP7002')

    def _v8_poll(self):
        while True:
            try:kind,payload=self.v8_events.get_nowait()
            except queue.Empty:break
            self.v8_busy=False
            self.v8_go.config(state='normal')
            if kind=='error':
                self.v8_status.set('BLOQUÉ : '+payload[:300])
                self._v8_show_report({'status':'BLOCKED','reason':payload,'qualified':False,'flash_permission':False})
            else:
                if isinstance(payload,tuple):
                    report,ppm=payload
                    self.v8_photo=tk.PhotoImage(data=ppm,format='PPM').zoom(2,2)
                    self.v8_canvas.delete('all')
                    self.v8_canvas.create_image(0,0,anchor='nw',image=self.v8_photo)
                    self.v8_status.set('Verilog officiel exécuté : %d cycles, pixels visibles %d / 71680. NON QUALIFIÉ.' %(
                        report['input_cycles'],report['unique_visible_pixels']))
                    self._v8_show_report(report)
                else:
                    self.v8_status.set('Fichier RTL officiel téléchargé, vérifié SHA de blob Git. Simulation non lancée.')
                    self._v8_show_report(payload)
        if self.winfo_exists():self.after(150,self._v8_poll)

    # ---------------- v7 new monitor: visualization, not RTL ----------------
    def _build_monitor(self,parent):
        tk.Label(parent,text='Écran OSSC virtuel • RGBS → ADC → Cyclone IV → RGB/DE/HS/VS → IT6613',
                 bg='#1d2a3a',fg='#eef5ff',font=('Segoe UI',14,'bold')).pack(anchor='w',padx=14,pady=(10,3))
        tk.Label(parent,text='APERÇU NUMÉRIQUE FONCTIONNEL : sortie HDMI/TMDS, PLL, ADC analogique et FPGA cycle-exact NON émulés',
                 bg='#1d2a3a',fg='#ffc77e',font=('Segoe UI',10)).pack(anchor='w',padx=14,pady=(0,8))
        toolbar=tk.Frame(parent,bg='#1d2a3a');toolbar.pack(fill='x',padx=14,pady=(0,9))
        tk.Label(toolbar,text='Source',bg='#1d2a3a',fg='#d7e9fa').pack(side='left')
        combo=ttk.Combobox(toolbar,textvariable=self.v7_source,width=18,state='readonly',values=list(V7_VIDEO_SOURCES))
        combo.pack(side='left',padx=(6,12));combo.bind('<<ComboboxSelected>>',lambda _:self._update_monitor())
        tk.Label(toolbar,text='Mire',bg='#1d2a3a',fg='#d7e9fa').pack(side='left')
        combo=ttk.Combobox(toolbar,textvariable=self.v7_pattern,width=18,state='readonly',
                           values=['RGB bars','Checkerboard','Grid / gradient'])
        combo.pack(side='left',padx=(6,12));combo.bind('<<ComboboxSelected>>',lambda _:self._update_monitor())
        tk.Label(toolbar,text='Réglages',bg='#1d2a3a',fg='#d7e9fa').pack(side='left')
        combo=ttk.Combobox(toolbar,textvariable=self.v7_control,width=27,state='readonly',
                           values=['Menu 1.12 (modèle)','Registres FPGA Nios II'])
        combo.pack(side='left',padx=(6,10));combo.bind('<<ComboboxSelected>>',lambda _:self._update_monitor())
        tk.Label(toolbar,text='Jitter ± µs',bg='#1d2a3a',fg='#d7e9fa').pack(side='left')
        tk.Spinbox(toolbar,textvariable=self.v7_jitter,from_=0,to=20,increment=0.5,width=5).pack(side='left',padx=(5,10))
        tk.Button(toolbar,text='Actualiser',command=self._update_monitor,bg='#315c83',fg='white').pack(side='left')
        tk.Button(toolbar,text='Injecter RGBS au CPU (modèle)',command=self._v7_inject_fe,
                  bg='#746043',fg='white').pack(side='left',padx=(8,0))
        display=tk.Frame(parent,bg='#1d2a3a');display.pack(fill='both',expand=True,padx=14,pady=(0,10))
        left=tk.Frame(display,bg='#1d2a3a');left.pack(side='left',anchor='n',padx=(0,12))
        tk.Label(left,text='SORTIE RGB numérique vers IT6613  •  fenêtre 640 × 448',
                 fg='#d5e8f6',bg='#1d2a3a',font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(0,4))
        self.v7_output_canvas=tk.Canvas(left,width=V7_PREVIEW_W,height=V7_PREVIEW_H,
                                       bg='#05070b',highlightbackground='#688aaa',highlightthickness=1)
        self.v7_output_canvas.pack(anchor='nw')
        bar=tk.Frame(left,bg='#1d2a3a');bar.pack(fill='x',pady=(8,3))
        tk.Checkbutton(bar,text='Lecture animée',variable=self.v7_live,bg='#1d2a3a',fg='#e2efff',
                       selectcolor='#233c59',activebackground='#1d2a3a',activeforeground='#e2efff').pack(side='left')
        tk.Checkbutton(bar,text='Superposer OSD Nios II',variable=self.v7_show_osd,
                       command=self._update_monitor,bg='#1d2a3a',fg='#e2efff',
                       selectcolor='#233c59',activebackground='#1d2a3a',activeforeground='#e2efff').pack(side='left',padx=10)
        tk.Button(bar,text='Enregistrer image PPM',command=self._v7_export_image,
                  bg='#315c83',fg='white').pack(side='right')
        right=tk.Frame(display,bg='#1d2a3a');right.pack(side='left',fill='both',expand=True,anchor='n')
        tk.Label(right,text='ENTRÉE RGBS / MODELE ADC',fg='#d5e8f6',bg='#1d2a3a',
                 font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(0,4))
        self.v7_input_canvas=tk.Canvas(right,width=WIDTH,height=HEIGHT,bg='#05070b',highlightbackground='#688aaa',highlightthickness=1)
        self.v7_input_canvas.pack(anchor='nw')
        self.v7_signal_state=tk.StringVar(value='ACQUISITION : non initialisée')
        self.v7_adc_state=tk.StringVar(value='ADC : non initialisé')
        self.v7_fpga_state=tk.StringVar(value='FPGA : non initialisé')
        self.v7_hdmi_state=tk.StringVar(value='HDMI : non initialisé')
        for v in (self.v7_signal_state,self.v7_adc_state,self.v7_fpga_state,self.v7_hdmi_state):
            tk.Label(right,textvariable=v,fg='#bad6f3',bg='#1d2a3a',justify='left',anchor='w',
                     wraplength=335,font=('Consolas',10)).pack(fill='x',pady=(10,0))
        self.v7_detail=tk.StringVar(value='Source de preuve : calcul Python, pas simulation RTL')
        tk.Label(right,textvariable=self.v7_detail,fg='#ffca89',bg='#1d2a3a',justify='left',anchor='w',
                 wraplength=335,font=('Segoe UI',10)).pack(fill='x',pady=(18,0))
        self.v7_guest_lcd_label=tk.Label(right,text='LCD invité : aucune image Nios II chargée',
                                         fg='#b9f79f',bg='#17291c',justify='left',anchor='w',
                                         font=('Consolas',10),pady=6)
        self.v7_guest_lcd_label.pack(fill='x',pady=(15,0))
        tk.Label(right,text='Le firmware officiel 1.12 n\'est pas encore démarré.\n'
                            'Aucune image affichée ici ne valide le flashage.',
                 bg='#1d2a3a',fg='#e7bb77',font=('Segoe UI',10),justify='left').pack(anchor='w',pady=(12,0))

    def _v7_timer(self):
        try:
            if self.v7_live.get():
                self.v7_frame_counter=(self.v7_frame_counter+1)%1_000_001
                self._update_monitor()
        finally:
            if self.winfo_exists():self.after(850,self._v7_timer)

    def _update_monitor(self):
        if not hasattr(self,'v7_output_canvas'):
            return
        try:
            guest=(self.v7_control.get()=='Registres FPGA Nios II')
            frame=v7_render_pipeline(self.v7_source.get(),self.v7_pattern.get(),
                    self.menu_controller.values,self.v7_frame_counter,
                    float(self.v7_jitter.get()),bus=self.cpu.bus,from_guest=guest)
        except (ValueError,Nios2Fault,tk.TclError) as exc:
            self.v7_detail.set('SCÉNARIO BLOQUÉ : '+str(exc))
            return
        self.v7_last_frame=frame
        self.v7_monitor_photo=tk.PhotoImage(data=frame['output_ppm'],format='PPM')
        self.v7_adc_photo=tk.PhotoImage(data=frame['source_ppm'],format='PPM')
        self.v7_output_canvas.delete('all')
        self.v7_output_canvas.create_image(0,0,anchor='nw',image=self.v7_monitor_photo)
        self.v7_input_canvas.delete('all')
        self.v7_input_canvas.create_image(0,0,anchor='nw',image=self.v7_adc_photo)
        if frame['status']=='NO_GUEST_VIDEO_CONFIGURATION':
            self.v7_output_canvas.create_text(320,220,text='FPGA non configuré par le CPU invité',
                                              fill='#ffba74',font=('Consolas',16,'bold'))
            self.v7_signal_state.set('RGBS: '+frame['source'])
            self.v7_adc_state.set('ADC: données synthétiques disponibles')
            self.v7_fpga_state.set('FPGA: configuration invité absente')
            self.v7_hdmi_state.set('HDMI: aucune sortie numérique valide')
            self.v7_detail.set(frame['reason'])
        else:
            if not frame['sync_lock_heuristic']:
                self.v7_output_canvas.create_text(320,225,text='NO SYNC — sortie noire',
                                                 fill='#ffba74',font=('Consolas',19,'bold'))
            self.v7_signal_state.set('RGBS : '+('LOCK (heuristique)' if frame['sync_lock_heuristic'] else 'NO LOCK')+
                     '\nH %.3f kHz / V %.3f Hz'%(frame['horizontal_hz']/1000,frame['vertical_hz']))
            self.v7_adc_state.set('ADC TVP7002 : modèle 8 bits\nI²C invité : %d événements'%frame['adc_guest_i2c_transactions'])
            self.v7_fpga_state.set('FPGA Cyclone IV : aperçu ×%d (%d × %d actif)\nRTL cycle-exact : NON'%(
                frame['multiplier_n'],*frame['conceptual_active_output']))
            self.v7_hdmi_state.set('IT6613 : RGB 24 bits + DE/HS/VS\nTMDS HDMI réel : NON | I²C invité : %d registres'%frame['hdmi_guest_known_registers'])
            self.v7_detail.set('Image %d • SHA256 %s…\nSource : %s'%(
                self.v7_frame_counter,frame['pixel_digest_sha256'][:16],frame['settings_source']))
            # The bitmap only displays the guest OSD as a Tk graphical overlay,
            # not as a pixel-accurate HDL OSD generator.
            if self.v7_show_osd.get():
                lines=[s for s in self.cpu.bus.osd_rows(0) if s][:9]
                ctrl=self.cpu.bus.osd_controls()
                if lines and (ctrl['config']&1 or ctrl['section_0_mask']):
                    self.v7_output_canvas.create_rectangle(15,13,280,24+len(lines)*18,
                            fill='#13203a',outline='#d2e6ff',width=1)
                    for idx,row in enumerate(lines):
                        self.v7_output_canvas.create_text(25,20+18*idx,anchor='nw',text=row[:16],
                                font=('Consolas',12,'bold'),fill='#f6f4c8')
        self.v7_guest_lcd_label.configure(text='LCD invité (bus SPI):\n'+'\n'.join(self.cpu.bus.lcd_text()))

    def _v7_inject_fe(self):
        try:
            timing=self.v7_last_frame
            if timing is None or timing['status']=='NO_GUEST_VIDEO_CONFIGURATION':
                # Acquisition heuristic independent of guest register state.
                timing=v7_render_pipeline(self.v7_source.get(),self.v7_pattern.get(),
                        self.menu_controller.values,self.v7_frame_counter,float(self.v7_jitter.get()))
            self.cpu.bus.inject_sc_video_status(self.v7_source.get(),
                                                 bool(timing.get('sync_lock_heuristic',False)))
            self._update_cpu()
            self._update_monitor()
            self.v7_detail.set('FRONTEND INJECTÉ : mesures RGBS HOST, non calibrées avec FPGA réel')
        except (ValueError,Nios2Fault,tk.TclError) as exc:self.v7_detail.set('Injection bloquée : '+str(exc))

    def _v7_show_screen(self):
        self.v7_control.set('Registres FPGA Nios II')
        self._update_monitor()
        self.v7_notebook.select(0)

    def _v7_export_image(self):
        from tkinter import filedialog
        if not self.v7_last_frame:return
        name=filedialog.asksaveasfilename(title='Exporter sortie numérique virtuelle (PPM, pas HDMI)',
                                          defaultextension='.ppm',filetypes=[('PPM RGB','*.ppm')])
        if not name:return
        try:
            Path(name).write_bytes(self.v7_last_frame['output_ppm'])
            self.v7_detail.set('PPM virtuel exporté : '+name+' (aucun signal TMDS)')
        except OSError as exc:self.v7_detail.set('EXPORT ERROR: '+str(exc))

    def _load_v7_fpga_guest_demo(self):
        self._cpu_reset()
        program=v7_guest_sc_program()
        self.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in program))
        try:self.debugger.run(len(program))
        except Nios2Fault as exc:self.guest_status.set('TEST SC_CONFIG STOP: '+str(exc))
        else:self.guest_status.set('Guest SC_CONFIG test ROM: %d instructions, %d registers written. Synthetic, NOT official FW 1.12.'%(
             self.cpu.cycles,len(self.cpu.bus.sc_written)))
        self.v7_control.set('Registres FPGA Nios II')
        self._update_cpu()
        self._update_monitor()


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
        tk.Button(guest_peripherals,text='Guest FPGA SC_CONFIG test',command=self._load_v7_fpga_guest_demo,bg='#467650',fg='white').pack(side='left',padx=(0,10))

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
        for label,fn in [('Step one instruction',self._cpu_step),('Run 1 000 instructions',lambda:self._cpu_run(1000)),('Run 10 000 instructions',lambda:self._cpu_run(10000)),('Reset VM',self._cpu_reset),('Voir écran virtuel',self._v7_show_screen)]:
            tk.Button(row2,text=label,command=fn,bg='#36577a',fg='white').pack(side='left',padx=(0,8))
        debug_row=tk.Frame(parent,bg='#1d2a3a');debug_row.pack(fill='x',padx=20,pady=(0,6))
        tk.Label(debug_row,text='Breakpoint PC',bg='#1d2a3a',fg='#d6e3f4').pack(side='left')
        tk.Entry(debug_row,textvariable=self.break_addr,width=12).pack(side='left',padx=(5,4))
        tk.Button(debug_row,text='Add',command=self._add_bp).pack(side='left')
        tk.Label(debug_row,text=' Watch address',bg='#1d2a3a',fg='#d6e3f4').pack(side='left',padx=(12,0))
        tk.Entry(debug_row,textvariable=self.watch_addr,width=12).pack(side='left',padx=4)
        ttk.Combobox(debug_row,textvariable=self.watch_mode,values=['rw','r','w'],width=3,state='readonly').pack(side='left')
        tk.Button(debug_row,text='Watch 4 B',command=self._add_wp).pack(side='left',padx=4)
        tk.Button(debug_row,text='Clear points',command=self._clear_points).pack(side='left',padx=3)
        more=tk.Frame(parent,bg='#1d2a3a');more.pack(fill='x',padx=20,pady=(0,6))
        tk.Button(more,text='Export diagnostic JSON',command=self._export_guest_trace).pack(side='left',padx=(0,6))
        tk.Button(more,text='Qualification report',command=self._export_qualification).pack(side='left',padx=(0,6))
        tk.Button(more,text='Save checkpoint',command=self._save_guest_state).pack(side='left',padx=(0,6))
        tk.Button(more,text='Restore checkpoint',command=self._restore_guest_state).pack(side='left',padx=(0,6))
        tk.Label(more,text='RAM inspect',bg='#1d2a3a',fg='#d6e3f4').pack(side='left',padx=(10,0))
        tk.Entry(more,textvariable=self.memory_addr,width=12).pack(side='left',padx=5)
        tk.Button(more,text='Peek 64 bytes',command=self._peek_guest).pack(side='left')
        tk.Label(parent,textvariable=self.guest_status,bg='#1d2a3a',fg='#ffd189',wraplength=1000,justify='left').pack(fill='x',padx=20,pady=(4,10))
        mid=tk.Frame(parent,bg='#1d2a3a');mid.pack(fill='both',expand=True,padx=20,pady=(0,18))
        reg_frame=tk.Frame(mid,bg='#1d2a3a');reg_frame.pack(side='left',fill='both',expand=True,padx=(0,10))
        tk.Label(reg_frame,text='CPU registers / control',bg='#1d2a3a',fg='#eff3fb').pack(anchor='w')
        reg_sc=tk.Scrollbar(reg_frame,orient='vertical');reg_sc.pack(side='right',fill='y')
        self.cpu_regs=tk.Text(reg_frame,font=('Consolas',11),fg='#dbebfa',bg='#122233',height=18,state='disabled',yscrollcommand=reg_sc.set)
        self.cpu_regs.pack(side='left',fill='both',expand=True)
        reg_sc.config(command=self.cpu_regs.yview)
        trace_frame=tk.Frame(mid,bg='#1d2a3a');trace_frame.pack(side='left',fill='both',expand=True)
        tk.Label(trace_frame,text='Real guest machine-code trace / MMIO',bg='#1d2a3a',fg='#eff3fb').pack(anchor='w')
        tr_sc=tk.Scrollbar(trace_frame,orient='vertical');tr_sc.pack(side='right',fill='y')
        self.cpu_trace=tk.Text(trace_frame,font=('Consolas',10),fg='#dbebfa',bg='#122233',height=18,state='disabled',yscrollcommand=tr_sc.set)
        self.cpu_trace.pack(side='left',fill='both',expand=True)
        tr_sc.config(command=self.cpu_trace.yview)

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
            'All emulator write operations are confined to process memory.\n'
            'FLASH RELEASE GATE: NOT QUALIFIED. No pure emulator can prove 100% reliability.\n'
            'To qualify, reproduce traces against a real PCB 1.8 and validate FPGA/analog/power-loss behavior.\n'
            'Guest instruction fetches from never-loaded RAM fail closed.\n')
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
        self.after_idle(self._update_monitor)
        self.video_info.configure(text=f"Settings source: HOST MENU MODEL (not the CPU)\n"
            f"SL mode: {c.values.get('sl_mode',0)}   Mask: {c.values.get('shmask_mode',0)}\n"
            f"Neo Geo ext.: gamma={self.video_cfg.gamma}, levels={self.video_cfg.levels}, FIR={self.video_cfg.fir}\n"
            f"Real video path: NOT emulated")

    def _build_firmware(self,parent):
        tk.Label(parent,text='OSSC 1.8 / Nios II — banc multi-firmware v7',bg='#1d2a3a',fg='#deebfa',
                 font=('Segoe UI',15,'bold')).pack(anchor='w',padx=20,pady=(16,3))
        tk.Label(parent,text='Firmware .bin = image FPGA, pas instructions CPU. Pour exécuter : ELF32/Intel HEX Nios II ou bundle .nfb.',
                 bg='#1d2a3a',fg='#ffce7a',font=('Segoe UI',10)).pack(anchor='w',padx=20,pady=(2,10))
        for letter,var in [('A',self.fw_a),('B',self.fw_b)]:
            row=tk.Frame(parent,bg='#1d2a3a');row.pack(fill='x',padx=20,pady=5)
            tk.Label(row,text='Firmware '+letter,fg='#e6f1ff',bg='#1d2a3a',width=12,anchor='w').pack(side='left')
            tk.Entry(row,textvariable=var,width=94).pack(side='left',fill='x',expand=True,padx=(0,8))
            tk.Button(row,text='Parcourir…',command=lambda v=var:self._fw_browse(v)).pack(side='left')
            tk.Button(row,text='Inspecter',command=lambda l=letter:self._fw_inspect(l)).pack(side='left',padx=5)
        row=tk.Frame(parent,bg='#1d2a3a');row.pack(fill='x',padx=20,pady=(10,8))
        tk.Label(row,text='Budget instructions',bg='#1d2a3a',fg='#d7e7fa').pack(side='left')
        tk.Entry(row,textvariable=self.fw_steps,width=10).pack(side='left',padx=(8,16))
        for title,fn in [('Exécuter A',lambda:self._fw_run('A')),
                         ('Exécuter B',lambda:self._fw_run('B')),
                         ('Comparer A / B',self._fw_compare),
                         ('Créer bundle .nfb',self._fw_bundle),
                         ('A → CPU/debug',self._fw_load_guest),
                         ('Exporter rapport JSON',self._fw_export)]:
            tk.Button(row,text=title,command=fn,bg='#345a7e',fg='white').pack(side='left',padx=(0,8))
        tk.Label(parent,text='Les deux versions partagent le même profil matériel épinglé. Tout autre mapping CPU/MMIO doit être modélisé explicitement.',
                 bg='#1d2a3a',fg='#bdcce0',anchor='w').pack(fill='x',padx=20,pady=(2,8))
        frame=tk.Frame(parent,bg='#1d2a3a');frame.pack(fill='both',expand=True,padx=20,pady=(0,14))
        self.fw_log=tk.Text(frame,wrap='none',bg='#101b28',fg='#dce7f5',insertbackground='white',
                            font=('Consolas',10),height=19)
        scroll=ttk.Scrollbar(frame,command=self.fw_log.yview);self.fw_log.configure(yscrollcommand=scroll.set)
        self.fw_log.pack(side='left',fill='both',expand=True);scroll.pack(side='left',fill='y')
        self._fw_show({'profile':V6_PROFILE,'profile_sha256':V6_PROFILE_SHA256,
                       'status':'NOT_QUALIFIED','firmware_booted':False,
                       'hint':'Importer un .bin officiel pour inspecter; fournir une image CPU ELF/HEX pour exécuter.'})

    def _fw_show(self,result):
        self.fw_last_report=result
        self.fw_log.configure(state='normal');self.fw_log.delete('1.0','end')
        self.fw_log.insert('1.0',json.dumps(result,indent=2,ensure_ascii=False,default=str))
        self.fw_log.configure(state='disabled')

    def _fw_browse(self,var):
        from tkinter import filedialog
        path=filedialog.askopenfilename(title='Firmware OSSC ou programme Nios II',
            filetypes=[('Images OSSC/Nios II','*.bin *.nfb *.elf *.hex *.ihex *.rbf *.raw *.n2'),('Tous','*.*')])
        if path:var.set(path)

    def _fw_budget(self):
        n=int(self.fw_steps.get(),0)
        if not 1<=n<=1000000:raise ValueError('Budget 1..1000000')
        return n

    def _fw_path(self,letter):
        name=(self.fw_a if letter=='A' else self.fw_b).get().strip()
        if not name:raise Nios2Fault('Sélectionner firmware '+letter)
        return name

    def _fw_inspect(self,letter):
        try:report,_=self.fw_lab.inspect(self._fw_path(letter))
        except (OSError,Nios2Fault,ValueError,zipfile.BadZipFile) as exc:report={'status':'BLOCKED','reason':str(exc)}
        self._fw_show(report)

    def _fw_run(self,letter):
        try:report=self.fw_lab.run(self._fw_path(letter),self._fw_budget())
        except (OSError,Nios2Fault,ValueError) as exc:report={'status':'BLOCKED','reason':str(exc)}
        self._fw_show(report)

    def _fw_compare(self):
        try:report=self.fw_lab.compare(self._fw_path('A'),self._fw_path('B'),self._fw_budget())
        except (OSError,Nios2Fault,ValueError) as exc:report={'status':'BLOCKED','reason':str(exc)}
        self._fw_show(report)

    def _fw_load_guest(self):
        try:
            guest,record=self.fw_lab.prepare(self._fw_path('A'))
            self.cpu=guest
            self.debugger=Nios2DebugSession(guest)
            self.guest_status.set('Image Nios II externe chargée en RAM (émulation partielle, non qualifiée). '+record['name'])
            self._fw_show({'load_guest':'OK','firmware':record,
                           'qualification':'NOT_QUALIFIED','flash_permission':False})
            self._update_cpu()
        except (OSError,Nios2Fault,ValueError) as exc:self._fw_show({'load_guest':'BLOCKED','reason':str(exc)})

    def _fw_bundle(self):
        from tkinter import filedialog, simpledialog
        update=filedialog.askopenfilename(title='Image OSSC .bin (Annuler si aucune)',
               filetypes=[('OSSC update image','*.bin'),('Tous','*.*')])
        cpu=filedialog.askopenfilename(title='Programme Nios II ELF/HEX/RAW (Annuler si aucun)',
               filetypes=[('Nios II executable','*.elf *.hex *.ihex *.n2 *.raw'),('Tous','*.*')])
        if not update and not cpu:return
        output=filedialog.asksaveasfilename(title='Créer un bundle multi-firmware .nfb',
                   defaultextension='.nfb',filetypes=[('NeoOSSC firmware bundle','*.nfb')])
        if not output:return
        version=None
        if not update:
            version=simpledialog.askstring('Version firmware','Version (exemple : 1.12-lab)',parent=self)
            if not version:return
        try:
            result=self.fw_lab.build_bundle(output,update_path=update or None,cpu_path=cpu or None,version=version)
            self.fw_a.set(output)
            self._fw_show({'package_created':result,'warning':'SHA256 is not authentication; no physical flashing validation'})
        except (OSError,Nios2Fault,ValueError) as exc:self._fw_show({'package':'BLOCKED','reason':str(exc)})

    def _fw_export(self):
        from tkinter import filedialog
        if self.fw_last_report is None:return
        target=filedialog.asksaveasfilename(title='Enregistrer rapport firmware A/B',
                defaultextension='.json',filetypes=[('JSON','*.json')])
        if target:
            try:Path(target).write_text(json.dumps(self.fw_last_report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
            except OSError as exc:self._fw_show({'export':'FAILED','reason':str(exc)})

    def _cpu_reset(self):
        self.cpu=Nios2CPU()
        self.debugger=Nios2DebugSession(self.cpu)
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
            self.debugger.step()
            why=self.debugger.stop_reason or 'one instruction executed'
            self.guest_status.set(f'Step: PC=0x{self.cpu.pc:08x}; cycles={self.cpu.cycles} — {why}')
        except Nios2Fault as exc:self.guest_status.set('EXECUTION STOP: '+str(exc))
        self._update_cpu()

    def _cpu_run(self,budget):
        try:
            self.debugger.run(budget)
            suffix=self.debugger.stop_reason
            self.guest_status.set(f'CPU cycles={self.cpu.cycles}, PC=0x{self.cpu.pc:08x}. {suffix}')
        except Nios2Fault as exc:self.guest_status.set('EXECUTION STOP: '+str(exc))
        self._update_cpu()
        self._update_monitor()

    def _add_bp(self):
        try:
            self.debugger.add_breakpoint(int(self.break_addr.get(),0))
            self.guest_status.set('Breakpoints: '+str([hex(x) for x in sorted(self.debugger.breakpoints)]))
        except (ValueError,Nios2Fault) as exc:self.guest_status.set('BREAKPOINT ERROR: '+str(exc))
        self._update_cpu()

    def _add_wp(self):
        try:
            self.debugger.add_watchpoint(int(self.watch_addr.get(),0),4,self.watch_mode.get())
            self.guest_status.set('Watchpoints: '+str(self.debugger.watchpoints))
        except (ValueError,Nios2Fault) as exc:self.guest_status.set('WATCHPOINT ERROR: '+str(exc))
        self._update_cpu()

    def _clear_points(self):
        self.debugger.clear_debug_points()
        self.guest_status.set('All breakpoints and watchpoints cleared')
        self._update_cpu()

    def _export_guest_trace(self):
        from tkinter import filedialog
        path=filedialog.asksaveasfilename(title='Export virtual guest diagnostic JSON',
             defaultextension='.json',filetypes=[('JSON','*.json')])
        if not path:return
        try:
            self.debugger.export_json(path)
            self.guest_status.set('Guest diagnostic JSON exported: '+path)
        except OSError as exc:self.guest_status.set('EXPORT ERROR: '+str(exc))

    def _export_qualification(self):
        from tkinter import filedialog
        path=filedialog.asksaveasfilename(title='Export hardware fidelity qualification status',
             defaultextension='.json',filetypes=[('JSON','*.json')])
        if not path:return
        try:
            Path(path).write_text(json.dumps(self.debugger.qualification(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            self.guest_status.set('NOT QUALIFIED - Flash gate exported: '+path)
        except OSError as exc:self.guest_status.set('QUALIFICATION EXPORT ERROR: '+str(exc))

    def _save_guest_state(self):
        from tkinter import filedialog
        path=filedialog.asksaveasfilename(title='Save virtual Nios II CPU state',
             defaultextension='.nbstate',filetypes=[('NeoOSSC debug checkpoint','*.nbstate')])
        if not path:return
        try:
            self.debugger.save_checkpoint(path)
            self.guest_status.set('Virtual CPU checkpoint saved (NOT firmware): '+path)
        except (OSError,Nios2Fault) as exc:self.guest_status.set('SAVE ERROR: '+str(exc))

    def _restore_guest_state(self):
        from tkinter import filedialog
        path=filedialog.askopenfilename(title='Restore virtual CPU state',
             filetypes=[('NeoOSSC debug checkpoint','*.nbstate'),('All','*.*')])
        if not path:return
        try:
            self.debugger.load_checkpoint(path)
            self.cpu=self.debugger.cpu
            self.guest_status.set('Virtual CPU checkpoint restored: '+path)
        except (OSError,Nios2Fault,ValueError,KeyError,TypeError,zipfile.BadZipFile,UnicodeDecodeError) as exc:
            self.guest_status.set('RESTORE REJECTED: '+str(exc))
        self._update_cpu()

    def _peek_guest(self):
        try:
            addr=int(self.memory_addr.get(),0)
            from tkinter import messagebox
            messagebox.showinfo('Guest RAM / OSD / flash — read only',self.debugger.inspect(addr,64))
        except (ValueError,Nios2Fault) as exc:self.guest_status.set('PEEK ERROR: '+str(exc))

    def _update_cpu(self):
        cpu=self.cpu
        lcd0,lcd1=cpu.bus.lcd_text()
        self.guest_lcd.configure(text='GUEST LCD (SPI):\n'+lcd0+'\n'+lcd1)
        visible=[x for x in cpu.bus.osd_rows(0) if x][:3]
        self.guest_osd.configure(text='GUEST OSD (Avalon): '+repr(visible)+'  ctrl='+hex(cpu.bus.osd_controls()['config'])+
                                 ' | I2C0 TVP='+str(len(cpu.bus.tvp7002_regs))+' HDMI='+str(len(cpu.bus.it6613_regs))+' status='+hex(cpu.bus.i2c0_status))
        regs=f'PC  = 0x{cpu.pc:08X}    cycles={cpu.cycles}\n'
        regs+='Breakpoints: '+repr([hex(x) for x in sorted(self.debugger.breakpoints)])+'\n'
        regs+='Watchpoints: '+repr(self.debugger.watchpoints)+'\n'
        regs+='\n'.join(f'r{i:02d} = 0x{cpu.r[i]:08X}   r{i+16:02d} = 0x{cpu.r[i+16]:08X}' for i in range(16))
        regs+='\n\nCTL status=0x%08X estatus=0x%08X ienable=0x%08X'%(cpu.ctl[0],cpu.ctl[1],cpu.ctl[3])
        current=('CPU HALTED: '+cpu.halt_reason if cpu.halt_reason else
            '\n'.join(f"{x['pc']} {x.get('word','')} {x.get('assembly',x.get('error',''))}" for x in self.debugger.disassemble_window(5)))
        traces='\n'.join(f"{x['pc']} {x['word']} {x.get('instruction',x.get('fault','?'))}" for x in list(cpu.trace)[-28:])
        traces='NEXT INSTRUCTIONS:\n'+current+'\n\nHISTORY:\n'+traces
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
    parser.add_argument('--rtl-backend',choices=['icarus','verilator'],default='icarus')
    parser.add_argument('--rtl-artifacts',metavar='OUTPUT_DIR',help='preserve original RTL, testbench, CSV, VCD and report')
    parser.add_argument('--rtl-selftest',action='store_true',help='verify v8 frontend RTL testbench generator and trace guards')
    parser.add_argument('--rtl-run',metavar='RTL_DIR',help='optional headless Icarus co-sim of pinned OSSC v1.12 frontend RTL')
    parser.add_argument('--rtl-source',choices=['AES NTSC RGBS','AES PAL RGBS','MVS NTSC RGBS'],default='AES NTSC RGBS')
    parser.add_argument('--rtl-frames',type=int,default=2)
    parser.add_argument('--video-selftest',action='store_true',help='v7 video stage, SC_CONFIG, and visualization smoke tests')
    parser.add_argument('--selftest',action='store_true',help='headless host-model and machine instruction tests')
    parser.add_argument('--cpu-selftest',action='store_true',help='Nios II instruction decoder selftest')
    parser.add_argument('--debug-selftest',action='store_true',help='headless v5 debugger/watchpoint/checkpoint suite')
    parser.add_argument('--elf',type=str,help='execute Nios II ELF32 guest instructions headless')
    parser.add_argument('--hex',type=str,help='load a validated Intel HEX RAM image')
    parser.add_argument('--demo-lcd',action='store_true',help='run real Nios II LCD+OSD bus demo headless')
    parser.add_argument('--demo-i2c',action='store_true',help='run Nios II guest transaction ROM against TVP7002 I2C register model')
    parser.add_argument('--demo-hdmi-regs',action='store_true',help='run Nios II guest transaction ROM against IT6613 HDMI register shadow model')
    parser.add_argument('--run-steps',type=int,default=10000,help='max guest instructions for headless ELF execution')
    # Headless guest debugger: the GUI and the same ISA/MMIO models share this backend.
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--debug-demo',choices=['isa','lcd','tvp','hdmi'],help='run synthetic guest in headless debugger')
    group.add_argument('--debug-elf',metavar='PATH',help='load a linked Nios II ELF32 and debug it (experimental)')
    group.add_argument('--debug-hex',metavar='PATH',help='load an Intel HEX RAM image and debug it')
    group.add_argument('--debug-restore',metavar='PATH',help='restore a .nbstate virtual checkpoint and continue')
    parser.add_argument('--break-at',action='append',default=[],metavar='ADDRESS',help='headless debugger breakpoint (repeatable)')
    parser.add_argument('--watch-at',action='append',default=[],metavar='ADDRESS[:SIZE[:MODE]]',
                        help='headless debugger watchpoint (repeatable), mode r/w/rw')
    parser.add_argument('--debug-report',metavar='FILE',help='write detailed diagnostic JSON for a headless debug run')
    parser.add_argument('--qualification-report',metavar='FILE',help='write fail-closed hardware-fidelity release gate JSON')
    parser.add_argument('--require-qualified',action='store_true',help='exit nonzero if hardware-equivalence evidence is incomplete')
    parser.add_argument('--debug-save',metavar='FILE',help='save a virtual .nbstate after headless debug run')
    parser.add_argument('--firmware-inspect',metavar='FILE',help='read-only identify/CRC-check any supported firmware update/bundle/ELF')
    parser.add_argument('--firmware-run',metavar='FILE',help='run user supplied guest ELF/HEX/.nfb in partial Nios II emulator')
    parser.add_argument('--firmware-compare',nargs=2,metavar=('A','B'),help='compare two firmware variants using one board profile')
    parser.add_argument('--hardware-profile',action='store_true',help='print pinned OSSC 1.8 v1.12 memory/MMIO map and fidelity limits')
    parser.add_argument('--firmware-stimulus',metavar='JSON',help='optional ordered input events by guest instruction number')
    parser.add_argument('--firmware-report',metavar='FILE',help='save full multi-firmware JSON result')
    parser.add_argument('--firmware-pack',metavar='OUTPUT.nfb',help='create a read-only provenance bundle for future firmware versions')
    parser.add_argument('--pack-cpu',metavar='CPU_FILE',help='Nios II ELF/HEX/RAW image to package')
    parser.add_argument('--pack-update',metavar='OSSC.bin',help='OSSC FPGA updater image to package')
    parser.add_argument('--pack-version',metavar='VERSION',help='bundle version if update header is absent')
    parser.add_argument('--pack-load-address',default='0x10000',help='load address for raw guest instruction bytes')
    args=parser.parse_args()
    if args.rtl_selftest:
        print(json.dumps(v8_rtl_selftest(),indent=2))
        return
    if args.rtl_run:
        try:
            report,_=v8_run_frontend_rtl(args.rtl_run,args.rtl_source,args.rtl_frames,backend=args.rtl_backend,artifacts=args.rtl_artifacts)
            print(json.dumps(report,indent=2))
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
            print(json.dumps({'status':'BLOCKED','reason':str(exc),'flash_permission':False},indent=2))
            raise SystemExit(2)
        return
    if args.video_selftest:
        print(json.dumps(v7_monitor_selftest(),indent=2))
        return
    if args.hardware_profile or args.firmware_inspect or args.firmware_run or args.firmware_compare or args.firmware_pack:
        if sum((bool(args.hardware_profile),bool(args.firmware_inspect),bool(args.firmware_run),bool(args.firmware_compare),bool(args.firmware_pack)))!=1:
            parser.error('Select exactly one firmware laboratory operation')
        lab=FirmwareLabV6()
        try:
            events=[]
            if args.firmware_stimulus:
                events=json.loads(v6_read_file(args.firmware_stimulus,100000).decode('utf-8'))
                events=validate_v6_events(events,args.run_steps)
            if args.hardware_profile:
                report={'profile':V6_PROFILE,'sha256':V6_PROFILE_SHA256,'runtime_wiring':v6_validate_hardware_profile(),
                        'qualification':'NOT_QUALIFIED','flash_permission':False,
                        'physical_target':v9_target_qualification()}
            elif args.firmware_pack:
                report=lab.build_bundle(args.firmware_pack,cpu_path=args.pack_cpu,update_path=args.pack_update,
                                        version=args.pack_version,raw_address=int(args.pack_load_address,0))
            elif args.firmware_inspect:
                report,_=lab.inspect(args.firmware_inspect)
            elif args.firmware_run:
                report=lab.run(args.firmware_run,args.run_steps,events)
            else:report=lab.compare(args.firmware_compare[0],args.firmware_compare[1],args.run_steps,events)
            if args.firmware_report:
                Path(args.firmware_report).write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
            print(json.dumps(report,indent=2,ensure_ascii=False))
            # Successful container inspection is 0. Failed execution is 2.
            # A correct non-booted firmware comparison is still NOT hardware qualified.
            if args.require_qualified:raise SystemExit(3)
            if report.get('status')=='BLOCKED' or report.get('summary',{}).get('any_execution_blocked'):
                raise SystemExit(2)
            return
        except (OSError,Nios2Fault,ValueError,UnicodeError,zipfile.BadZipFile,struct.error) as exc:
            print(json.dumps({'status':'BLOCKED','reason':str(exc),'flash_permission':False},indent=2,ensure_ascii=False))
            raise SystemExit(2)
    if args.cpu_selftest:
        print(json.dumps(n2_selftest(),indent=2))
    elif args.debug_selftest:
        print(json.dumps(n2_debugger_selftest(),indent=2))
    elif args.selftest:
        print(json.dumps({'machine_instruction_test':n2_selftest(),'extended_isa_mmio':n2_extended_selftest(), 'i2c_guest_transactions':n2_i2c_selftest(), 'source_menu_test':menu_selftest()},indent=2))
    elif args.debug_demo or args.debug_elf or args.debug_hex or args.debug_restore:
        debugger=Nios2DebugSession()
        try:
            if args.debug_restore:
                debugger.load_checkpoint(args.debug_restore)
            elif args.debug_elf:
                debugger.cpu.pc,_=debugger.cpu.bus.load_elf32(args.debug_elf)
            elif args.debug_hex:
                debugger.cpu.bus.load_ihex(args.debug_hex)
            else:
                chosen={'isa':n2_builtin_program,'lcd':n2_guest_lcd_program,
                        'tvp':n2_guest_tvp_program,
                        'hdmi':lambda:n2_guest_tvp_program(slave=0x4c,reg=0x20,data=0x64)}
                words=chosen[args.debug_demo]()
                debugger.cpu.bus.load(N2_RESET,b''.join(struct.pack('<I',w) for w in words))
            for address in args.break_at:
                debugger.add_breakpoint(int(address,0))
            for value in args.watch_at:
                parts=value.split(':')
                if not 1<=len(parts)<=3:raise ValueError('Watchpoint syntax: ADDRESS[:SIZE[:MODE]]')
                address=int(parts[0],0)
                size=int(parts[1],0) if len(parts)>1 else 4
                mode=parts[2] if len(parts)>2 else 'rw'
                debugger.add_watchpoint(address,size,mode)
            debugger.run(args.run_steps)
            if args.debug_report:
                debugger.export_json(args.debug_report)
            if args.qualification_report:
                Path(args.qualification_report).write_text(json.dumps(debugger.qualification(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            if args.debug_save:
                debugger.save_checkpoint(args.debug_save)
            summary=debugger.report()
            summary['source']='restored-virtual-state' if args.debug_restore else ('experimental-elf-or-hex' if args.debug_elf or args.debug_hex else 'synthetic-test-program')
            summary['files_written']={'report':args.debug_report, 'checkpoint':args.debug_save}
            print(json.dumps(summary,ensure_ascii=False,indent=2))
            if args.require_qualified:
                raise SystemExit(3)
        except (OSError,Nios2Fault,ValueError,KeyError,TypeError,zipfile.BadZipFile) as exc:
            print(json.dumps({'mode':'headless-Nios-II-debugger','error':str(exc),
                'pc':f'0x{debugger.cpu.pc:08x}',
                'full_firmware_1_12_booted':False},ensure_ascii=False,indent=2))
            raise SystemExit(2)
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
