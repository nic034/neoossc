#!/usr/bin/env python3
"""NeoOSSC virtual host bench (functional MODEL, not real binary emulation).

Double click on Windows to run.  No packages, firmware flashing, JTAG or hardware.
Use ``python neoossc_virtual_bench.pyw --selftest`` for isolated model checks.
"""
from __future__ import annotations

import argparse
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


class Bench(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('NeoOSSC Virtual Bench | MODELE HOTE - PAS UNE EMULATION BINAIRES')
        self.configure(background='#121923')
        self.minsize(1040, 680)
        self.controller = VirtualController()
        self.gamma = tk.IntVar(value=0)
        self.levels = tk.IntVar(value=0)
        self.fir = tk.IntVar(value=0)
        self.signal = tk.StringVar(value='AES NTSC (sim.)')
        self.pattern = tk.StringVar(value='RGB bars')
        self.mask = tk.StringVar(value='None')
        self.menu_index = 0
        self.menu_items = ('Input', 'Output', 'Profiles', 'Neo Geo (RAM)', 'Diagnostics')
        self.effect_index = 0
        self.in_effects = False
        self.photo = None
        self._make_gui()
        self.refresh()

    def _make_gui(self):
        top = tk.Frame(self, bg='#121923'); top.pack(fill='x', padx=18, pady=16)
        tk.Label(top, text='NeoOSSC  /  VIRTUAL BENCH', fg='#e7f2ff', bg='#121923',
                 font=('Segoe UI', 18, 'bold')).pack(anchor='w')
        tk.Label(top, text='SIMULATION FONCTIONNELLE · aucune execution de firmware RISC-V, aucun FPGA, aucun flash',
                 fg='#f4bb6a', bg='#121923', font=('Segoe UI', 10)).pack(anchor='w', pady=(4, 0))
        notebook = ttk.Notebook(self)
        notebook.pack(fill='both', expand=True, padx=18, pady=(0, 14))
        front = tk.Frame(notebook, bg='#1c2734'); notebook.add(front, text=' Panneau OSSC + HDMI ')
        diagnostics = tk.Frame(notebook, bg='#1c2734'); notebook.add(diagnostics, text=' Synchronisation et registre ')
        about = tk.Frame(notebook, bg='#1c2734'); notebook.add(about, text=' Périmètre du banc ')
        left = tk.Frame(front, bg='#1c2734'); left.pack(side='left', fill='y', padx=18, pady=18)
        tk.Label(left, text='AFFICHEUR DE FACADE (16 x 2)', fg='#b1c5db', bg='#1c2734',
                 font=('Segoe UI', 10, 'bold')).pack(anchor='w')
        self.lcd = tk.Label(left, fg='#b2ed8a', bg='#112a1d', width=18, height=2, justify='left',
                            font=('Consolas', 15, 'bold'), relief='sunken', bd=5)
        self.lcd.pack(pady=(8, 12))
        keys = tk.Frame(left, bg='#1c2734'); keys.pack(fill='x')
        for label, action in (('MENU', self.btn_menu), ('UP', lambda:self.btn_move(-1)),
                              ('DOWN', lambda:self.btn_move(1)), ('OK',self.btn_ok), ('BACK',self.btn_back)):
            tk.Button(keys, text=label, width=6, command=action, bg='#30445d', fg='white',
                      font=('Segoe UI', 9, 'bold'), relief='flat').pack(side='left', padx=2, pady=6)
        tk.Label(left, text='Neo Geo (RAM) — réglages de session v1.12', fg='#9fb6cd',
                 bg='#1c2734').pack(anchor='w', pady=(24, 9))
        for label, var in (('Gamma 0–3',self.gamma), ('Niveaux 0–3',self.levels), ('FIR horizontal 0–3',self.fir)):
            r = tk.Frame(left,bg='#1c2734'); r.pack(fill='x', pady=7)
            tk.Label(r,text=label, fg='#f2f7ff',bg='#1c2734',width=19,anchor='w').pack(side='left')
            tk.Spinbox(r, from_=0, to=3, wrap=True, textvariable=var, width=5,
                       command=self.refresh, font=('Consolas',12)).pack(side='left', padx=8)
        tk.Button(left, text='Reset effects', command=self.reset, bg='#314c66', fg='white',
                  relief='flat').pack(anchor='w', pady=12)
        tk.Label(left, text='Source / scénario synthétique', fg='#9fb6cd', bg='#1c2734').pack(anchor='w',pady=(15,4))
        ttk.Combobox(left, textvariable=self.signal, state='readonly', width=31,
                     values=['AES NTSC (sim.)','AES PAL (sim.)','AES instable (sim.)','No signal','AV2 non-RGBS']).pack(anchor='w')
        self.signal.trace_add('write',lambda *_:self.refresh())
        tk.Label(left, text='La source simule des états numériques,\npas des niveaux électriques RGBS.',
                 fg='#9fb6cd',bg='#1c2734',justify='left').pack(anchor='w',pady=9)
        right = tk.Frame(front,bg='#1c2734'); right.pack(side='left',expand=True,fill='both',padx=(10,18),pady=18)
        tk.Label(right, text='PREVISUALISATION RGB / CRT (modele hote)',fg='#d6e6f6',bg='#1c2734',
                 font=('Segoe UI',11,'bold')).pack(anchor='w')
        options = tk.Frame(right,bg='#1c2734'); options.pack(fill='x',pady=8)
        ttk.Combobox(options,textvariable=self.pattern,state='readonly',width=17,
                     values=['RGB bars','Checkerboard','Grid / gradient']).pack(side='left', padx=(0,8))
        ttk.Combobox(options,textvariable=self.mask,state='readonly',width=27,
                     values=['None','Scanlines (illustratif)','RGB grille (illustratif)']).pack(side='left')
        tk.Button(options,text='Actualiser',command=self.refresh,bg='#36567a',fg='white').pack(side='left',padx=8)
        self.preview=tk.Label(right,bg='black');self.preview.pack(pady=12)
        tk.Label(right,text='HDMI SIMULE • aucun ADC, line-buffer reel ou generateur TMDS',
                 fg='#ffca82',bg='#1c2734').pack(anchor='w')
        self.status=tk.Label(diagnostics,justify='left',anchor='nw',font=('Consolas',12),bg='#1c2734',fg='#d7e7fc')
        self.status.pack(fill='both',expand=True,padx=28,pady=26)
        tk.Label(about, text=('Objectif : tester les menus / selectors Neo Geo RAM et un moteur RGB\n'
                              'entier de reference base sur le patch v1.12.\n\n'
                              'NE PAS CONFONDRE : cette application ne demarre pas le firmware\n'
                              'officiel, n emule pas Ibex/RV32, le FPGA Cyclone IV, l ADC,\n'
                              'la PLL, l audio ou le vrai chemin HDMI.\n\n'
                              'Les masques CRT « illustratifs » ne correspondent PAS au code RTL v1.12.\n'
                              'Les valeurs de frequence dans Diagnostics sont des scenarios de banc.\n'
                              'Le futur moteur binaire devra etre compare au firmware officiel\n'
                              'et aux bancs RTL avec traces de registres et oracles pixel.'),
                 justify='left',anchor='nw',font=('Segoe UI',12),bg='#1c2734',fg='#d7e7fc').pack(padx=28,pady=26,fill='both')
        self.gamma.trace_add('write',lambda *_:self.refresh())
        self.levels.trace_add('write',lambda *_:self.refresh())
        self.fir.trace_add('write',lambda *_:self.refresh())
        self.pattern.trace_add('write',lambda *_:self.refresh())
        self.mask.trace_add('write',lambda *_:self.refresh())

    def btn_menu(self):
        self.menu_index = 0; self.in_effects = False; self.update_lcd()

    def btn_move(self, step):
        if self.in_effects:
            self.effect_index=(self.effect_index+step)%4
        else:
            self.menu_index=(self.menu_index+step)%len(self.menu_items)
        self.update_lcd()

    def btn_ok(self):
        if not self.in_effects and self.menu_items[self.menu_index] == 'Neo Geo (RAM)':
            self.in_effects=True; self.effect_index=0
        elif self.in_effects:
            if self.effect_index==3:self.reset()
            else:
                var=(self.gamma,self.levels,self.fir)[self.effect_index]
                var.set((int(var.get())+1)%4)
        self.update_lcd()

    def btn_back(self):
        self.in_effects=False;self.update_lcd()

    def reset(self):
        for var in (self.gamma,self.levels,self.fir):var.set(0)
        self.refresh()

    def update_lcd(self):
        if self.in_effects:
            names=('Gamma','Levels','Horizontal FIR','Reset effects')
            vals=(self.gamma.get(),self.levels.get(),self.fir.get(),'OK')
            top=names[self.effect_index]
            bottom=f'< {vals[self.effect_index]} >'
        else:
            top='NeoOSSC 1.12 SIM'
            bottom='> '+self.menu_items[self.menu_index]
        self.lcd.config(text=top[:16].ljust(16)+'\n'+bottom[:16].ljust(16))

    def refresh(self):
        try:
            self.controller.gamma=int(self.gamma.get())
            self.controller.levels=int(self.levels.get())
            self.controller.fir=int(self.fir.get())
            self.controller.pack()
        except (ValueError,tk.TclError):return
        scenario=self.signal.get()
        self.controller.source=scenario
        self.controller.locked=scenario not in ('No signal','AES instable (sim.)')
        self.controller.progressive=True
        register=self.controller.register(previous=0x01a5c0f3)
        hz = {'AES NTSC (sim.)':(15.734,59.185),'AES PAL (sim.)':(15.625,50.00),
              'AES instable (sim.)':(15.69,58.8),'No signal':(0,0),'AV2 non-RGBS':(15.734,59.185)}[scenario]
        self.update_lcd()
        self.status.config(text=(
            f'Firmware cible : OSSC classique v1.12 / PCB 1.8\n'
            f'CPU         : NON EMULE (modele Python de controle)\n'
            f'FPGA        : NON EMULE (moteur pixel entier independant)\n\n'
            f'Source      : {scenario}\n'
            f'Sync lock   : {self.controller.locked} (scenario, pas acquisition ADC)\n'
            f'Frq H       : {hz[0]:.3f} kHz (valeur scenario)\n'
            f'Frq V       : {hz[1]:.3f} Hz (valeur scenario)\n'
            f'Progressive : {self.controller.progressive}\n'
            f'Lumacode    : {self.controller.lumacode}\n\n'
            f'NEOGEO cfg  : gamma={self.controller.gamma}, levels={self.controller.levels}, FIR={self.controller.fir}\n'
            f'Config pack : 0x{self.controller.pack():02x} (bits 0..5)\n'
            f'MISC CONFIG : 0x{register:08x} (bits 26..31 si eligibles)\n'
            f'Base 26 b   : 0x{register & ((1 << 26)-1):07x}\n\n'
            f'Flash       : DESACTIVE / aucun acces materiel\n'
            f'Fidelite    : modele logiciel local, pas preuve de boot ni timing Quartus\n'
        ))
        ppm=render_frame(self.controller,self.pattern.get(),self.mask.get())
        try:
            pic=tk.PhotoImage(data=ppm,format='PPM')
            self.photo=pic.zoom(2,2)
            self.preview.configure(image=self.photo)
        except tk.TclError as exc:
            self.preview.config(text=f'Preview impossible : {exc}',fg='red')


def selftest():
    c=VirtualController()
    assert c.pack()==0
    assert c.register(0x3ffffff)==0x3ffffff
    c.gamma=3;c.levels=2;c.fir=1
    assert c.pack()==(3|8|16)
    assert c.register(0x00ca5678)==(0x00ca5678|((3|8|16)<<26))
    c.locked=False
    assert (c.register(0xfedcba98)>>26)==0
    assert c.register(0xfedcba98)&0x3ffffff == 0xfedcba98&0x3ffffff
    c.locked=True;c.lumacode=True
    assert c.register()>>26==0
    c.lumacode=False
    assert all(process_row([(x,x,x)],VirtualController())[0]==(x,x,x) for x in range(256))
    assert all(gamma_map(255,k)==255 for k in range(4))
    assert level_map(8,2)==0
    assert soften(255,0,0,2,0)==255
    row=[(20,30,40),(255,200,100),(0,10,20)]
    expected=[row[0],tuple((a+b+1)>>1 for a,b in zip(row[1],row[0])),
              tuple((a+b+1)>>1 for a,b in zip(row[2],row[1]))]
    assert process_row(row,VirtualController(fir=2))==expected
    assert process_row(row[:1],VirtualController(fir=2))==[row[0]]
    c.reset_effects(); assert c.pack()==0
    try:
        VirtualController(gamma=4).pack()
    except ValueError:pass
    else:raise AssertionError('invalid config accepted')
    frame=render_frame(VirtualController(),'RGB bars')
    assert frame.startswith(b'P6\n320 224\n255\n')
    assert len(frame)==len(b'P6\n320 224\n255\n')+WIDTH*HEIGHT*3
    print('NeoOSSC virtual host model: 14 assertions + 256 identity cases OK')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selftest',action='store_true')
    args=parser.parse_args()
    if args.selftest:selftest()
    else:Bench().mainloop()

if __name__=='__main__':main()
