# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""NeoOSSC • LCD 16x2. Python 3.10+ with Tk. No hardware access."""
import base64
import binascii
import re
import sys
import tkinter as tk
from tkinter import simpledialog

COLS = 16
SCROLL_MAX = 32
STEP_MS, STATUS_MS, BOOT_MS = 180, 5000, 500
GAP = "   "
FIRMWARE = ("AV1_RGBS 264-p", "Nic034 / Delta Island")
NO_SIGNAL = ("AV1_RGBS NO SYNC", FIRMWARE[1])
MENU = ("RGBS source >", "Neo Geo 1/7")
BOOT = ("OSSC fw. 1.22n4s", FIRMWARE[1][:COLS])
STATUS = ("AV1_RGBS 264-p", "15.73kHz 59.59Hz")
ORIGINAL = (" OSSC fw. 1.22  ", "2014-2026  marqs")
SIGNATURE = ("    Nic034 /", "  Delta Island")
# Approximate 5x7 dot patterns in 5x8 cells, least significant bit at top.
# Omit \, ~ and ` because character ROM variants use other symbols.
GLYPHS = {
    ' ': '0000000000', '!': '00005f0000', '"': '0007000700', '#': '147f147f14',
    '$': '242a7f2a12', '%': '2313086462', '&': '3649552250', "'": '0000030000',
    '(': '001c224100', ')': '0041221c00', '*': '14083e0814', '+': '08083e0808',
    ',': '0050300000', '-': '0808080808', '.': '0060600000', '/': '2010080402',
    '0': '3e5149453e', '1': '00427f4000', '2': '4261514946', '3': '2141454b31',
    '4': '1814127f10', '5': '2745454539', '6': '3c4a494930', '7': '0171090503',
    '8': '3649494936', '9': '064949291e', ':': '0036360000', ';': '0056360000',
    '<': '0814224100', '=': '1414141414', '>': '0041221408', '?': '0201510906',
    '@': '3e415d551e', 'A': '7e1111117e', 'B': '7f49494936', 'C': '3e41414122',
    'D': '7f4141221c', 'E': '7f49494941', 'F': '7f09090901', 'G': '3e41495172',
    'H': '7f0808087f', 'I': '00417f4100', 'J': '2040413f01', 'K': '7f08142241',
    'L': '7f40404040', 'M': '7f020c027f', 'N': '7f0408107f', 'O': '3e4141413e',
    'P': '7f09090906', 'Q': '3e4151215e', 'R': '7f09192946', 'S': '2649494932',
    'T': '01017f0101', 'U': '3f4040403f', 'V': '1f2040201f', 'W': '3f4038403f',
    'X': '6314081463', 'Y': '0304780403', 'Z': '6151494543', '[': '007f414100',
    ']': '0041417f00', '^': '0402010204', '_': '4040404040',
    'a': '2054545478', 'b': '7f48444438', 'c': '3844444420', 'd': '384444487f',
    'e': '3854545418', 'f': '087e090102', 'g': '0c5252523e', 'h': '7f08040478',
    'i': '00447d4000', 'j': '2040443d00', 'k': '7f10284400', 'l': '00417f4000',
    'm': '7c04180478', 'n': '7c08040478', 'o': '3844444438', 'p': '7c14141408',
    'q': '081414187c', 'r': '7c08040408', 's': '4854545420', 't': '043f444020',
    'u': '3c4040207c', 'v': '1c2040201c', 'w': '3c4030403c', 'x': '4428102844',
    'y': '0c5050503c', 'z': '4464544c44', '{': '0008364100', '|': '00007f0000',
    '}': '0041360800'
}
DOTS = {k: bytes.fromhex(v) for k, v in GLYPHS.items()}


def problem(value, limit=COLS):
    if len(value) > limit:
        return f"{len(value) - limit} caractère(s) en trop"
    for char in value:
        if char not in DOTS:
            return f"Caractère non pris en charge {char!r}"
    return ""


def windows(rows, step):
    def window(text):
        if len(text) <= COLS:
            return text
        ribbon = text + GAP
        start = step % len(ribbon)
        return (ribbon + text)[start:start + COLS]
    return tuple(window(text) for text in rows)


def encode(rows, scroll=False):
    width = SCROLL_MAX if scroll else COLS
    if len(rows) != 2 or any(problem(row,width) for row in rows):
        raise ValueError("Deux lignes valides sont nécessaires.")
    if scroll:
        data = (rows[0] + "\0" + rows[1]).encode("ascii")
    else:
        data = "".join(row.ljust(COLS) for row in rows).encode("ascii")
    crc = binascii.crc_hqx(data, 0xffff).to_bytes(2, "big")
    payload = base64.b32encode(data + crc).decode("ascii").rstrip("=")
    return ("LCD2-" if scroll else "LCD1-") + payload


def decode(token):
    token = "".join(token.upper().split())
    if not re.fullmatch(r"LCD1-[A-Z2-7]{55}|LCD2-[A-Z2-7]{5,108}", token):
        raise ValueError("Code LCD incomplet ou format incorrect.")
    try:
        raw = base64.b32decode(token[5:] + "=" * (-len(token[5:]) % 8))
        scroll = token.startswith("LCD2-")
        text = raw[:-2].decode("ascii")
        rows = tuple(text.split("\0")) if scroll else (text[:16],text[16:])
        if encode(rows, scroll) == token:
            return rows
    except (ValueError, binascii.Error):
        pass
    raise ValueError("Code altéré. Recopiez le code complet.")


def align(value, operation):
    if len(value) > COLS:
        return value
    text = value.strip(" ")
    if not text:
        return ""
    free = COLS - len(text)
    start = len(value) - len(value.lstrip(" "))
    offset = {"left": 0, "center": free // 2, "right": free,
              "-1": max(0, start - 1), "+1": min(free, start + 1)}
    return " " * offset[operation] + text


BG, CARD, EDIT = "#10161f", "#1a2431", "#0e141e"
FG, MUTED, ACCENT, BAD = "#f1f5fb", "#a4b7ce", "#6ce7ce", "#ff947f"
BUTTON, HOVER = "#283649", "#384e68"
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
LCD = [("#092167", "#143587", "#cefbff"), ("#afc366", "#a4b85e", "#162819")]


class Editor:
    def __init__(self, root):
        self.root = root
        root.title("NeoOSSC  •  LCD Studio")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.rows = [tk.StringVar(value=s) for s in FIRMWARE]
        self.code = tk.StringVar()
        self.color = 0
        self.geo = None
        self.scroll = True
        self.overlay = None
        self.step = 0
        self.timer = None
        self.entries, self.counts = [], []
        self.focus_row = 0
        scale = max(0.75, min(root.winfo_screenheight() / 850, root.winfo_screenwidth() / 1080,
                              root.winfo_fpixels("1i") / 96, 1.6))
        self.px = lambda n: round(n * scale)
        self.font = lambda n, bold=False, mono=False: (
            MONO if mono else FONT, -self.px(n), "bold" if bold else "normal")
        p = self.px
        main = tk.Frame(root, bg=BG)
        main.pack(padx=p(26), pady=p(21), fill="both", expand=True)
        head = self.strip(main, BG)
        logo = tk.Canvas(head, width=p(39), height=p(35), bg=BG, highlightthickness=0)
        logo.pack(side="left", padx=(0, p(9)))
        for y, blocks in enumerate(("11001", "11101", "10101", "10111", "10011")):
            for x, bit in enumerate(blocks):
                if bit == "1":
                    logo.create_rectangle(p(x*7), p(y*7), p(x*7+6), p(y*7+6),
                                          fill=ACCENT if y<3 else "#4ea8e7", outline="")
        self.label(head, "NeoOSSC", 23, True).pack(side="left")
        self.label(head, "  /  LCD Studio", 20, color=MUTED).pack(side="left")
        self.label(head, "Nic034 / Delta Island", 13, color=MUTED).pack(side="right")
        panel = self.strip(main, CARD, (19, 0))
        title = self.strip(panel, CARD, (12, 8), 18)
        self.label(title, "APERÇU LCD    16 × 2", 12, True, color=ACCENT).pack(side="left")
        self.theme = self.button(title,"Écran vert",self.toggle)
        self.theme.pack(side="right")
        self.menu_btn=self.button(title,"Ouvrir le menu",self.toggle_menu)
        self.menu_btn.pack(side="right",padx=p(7))
        self.button(title,"Simuler le démarrage",self.replay).pack(side="right")
        self.canvas = tk.Canvas(panel, width=p(760), height=p(176), bg=CARD,
                                highlightthickness=0, cursor="xterm")
        self.canvas.pack(fill="x", padx=p(12), pady=(0,p(9)))
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<Button-1>", self.place)
        presets = self.strip(main, BG, (14,14))
        for name, pair in [("En jeu", FIRMWARE), ("Sans signal", NO_SIGNAL),
                           ("Signature", SIGNATURE), ("OSSC 1.22", ORIGINAL)]:
            self.button(presets, name, lambda pair=pair:self.load(pair, len(pair[1])>COLS)).pack(side="left",padx=(0,p(6)))
        self.button(presets,"Tout effacer",lambda:self.load(("", ""))).pack(side="right")
        self.button(presets,"Inverser les lignes",lambda:self.load(self.values()[::-1],self.scroll)).pack(side="right",padx=p(6))
        controls = self.strip(main, CARD)
        for i, var in enumerate(self.rows):
            row = self.strip(controls, CARD, (16,0),16)
            self.label(row, f"Ligne {i+1}",14,True).pack(side="left",padx=(0,p(13)))
            entry = tk.Entry(row, font=self.font(19,True,True), width=18, textvariable=var,
                             insertbackground=ACCENT, selectbackground="#326699",
                             bg=EDIT, fg=FG, relief="flat", highlightthickness=1,
                             highlightbackground=BUTTON, highlightcolor=ACCENT)
            entry.pack(side="left", fill="x", expand=True, ipady=p(7),ipadx=p(6))
            entry.bind("<Return>", lambda e,i=i: self.entries[1-i].focus_set())
            entry.bind("<FocusIn>", lambda e,i=i: self.focus(i))
            for event in ("<KeyRelease>", "<ButtonRelease-1>"):
                entry.bind(event, lambda e: self.cursor())
            self.entries.append(entry)
            count = self.label(row,"",13,True,MONO, MUTED)
            count.configure(width=7)
            count.pack(side="left",padx=(p(3),p(7)))
            self.counts.append(count)
            for title, action in [("-1","-1"),("+1","+1"),("Gauche","left"),("Centrer","center"),("Droite","right")]:
                self.button(row,title,lambda i=i,action=action:self.move(i,action)).pack(side="left",padx=(p(4),0))
            var.trace_add("write",self.refresh)
        foot=self.strip(controls,CARD,(12,12),16)
        self.scroll_btn=self.button(foot,"Défilement OFF",self.toggle_scroll)
        self.scroll_btn.pack(side="left")
        self.hint=self.label(foot,"",13,color=MUTED)
        self.hint.configure(wraplength=p(600),justify="left")
        self.hint.pack(side="left",padx=p(12))
        bar = self.strip(main, BG, (18,7))
        self.label(bar,"CODE DE PLACEMENT",12,True,color=ACCENT).pack(side="left")
        self.info=self.label(bar,"",12,color=MUTED)
        self.info.pack(side="right")
        export=self.strip(main, BG)
        self.copy_btn=self.button(export,"Copier le code",self.copy,primary=True)
        self.copy_btn.pack(side="right")
        self.button(export,"Importer",self.restore).pack(side="right",padx=p(8))
        self.token=tk.Entry(export,textvariable=self.code,state="readonly",readonlybackground=EDIT,
                       fg=FG,font=self.font(14,False,True),relief="flat",width=62)
        self.token.pack(fill="x",expand=True,ipady=p(9),ipadx=p(6))
        self.status=self.label(main,"",13,color=MUTED)
        self.status.pack(anchor="w",pady=(p(11),0))
        root.bind("<Control-Return>",lambda e:self.copy())
        self.refresh()
        self.entries[0].icursor("end")
        self.entries[0].focus_set()

    def strip(self,parent,color,pad=(0,0),x=0):
        row=tk.Frame(parent,bg=color)
        row.pack(fill="x",pady=tuple(map(self.px,pad)),padx=self.px(x))
        return row

    def label(self,parent,text,size,bold=False,family=None,color=FG):
        return tk.Label(parent,text=text,font=self.font(size,bold,family==MONO),
                        bg=parent["bg"],fg=color,padx=0,pady=0)

    def button(self,parent,text,command,primary=False):
        bg,over,fg=(ACCENT,"#98f8dc",BG) if primary else (BUTTON,HOVER,FG)
        b=tk.Button(parent,text=text,command=command,font=self.font(13,True),
                    relief="flat",bd=0,highlightthickness=0,padx=self.px(10),pady=self.px(8),
                    bg=bg,fg=fg,activebackground=over,activeforeground=fg,cursor="hand2",
                    disabledforeground=MUTED,takefocus=1)
        b.bind("<Enter>",lambda e:b.configure(bg=over) if b["state"]!="disabled" else None)
        b.bind("<Leave>",lambda e:b.configure(bg=bg) if b["state"]!="disabled" else None)
        return b

    def focus(self,i):
        self.focus_row=i
        self.draw()

    def values(self):
        return tuple(v.get() for v in self.rows)

    def load(self,rows,scroll=False):
        self.scroll=scroll
        for v,text in zip(self.rows,rows):
            v.set(text if scroll else text.rstrip(" "))
        for entry in self.entries:
            entry.xview(0)
        self.entries[0].focus_set()
        self.entries[0].icursor("end")
        self.cursor()

    def cursor(self):
        if not self.geo: return
        c=self.canvas
        c.delete("caret")
        x,y,dx,pitch=self.geo
        if self.overlay is not None: return
        text=self.rows[self.focus_row].get()
        j=self.entries[self.focus_row].index("insert")
        if len(text)>COLS:
            if j==len(text): return
            j=(j-self.step)%(len(text)+len(GAP))
        if 0<=j<COLS:
            left=x+j*dx
            top=y+(8+9*self.focus_row)*pitch
            c.create_rectangle(left+pitch//2,top,left+dx-pitch//2,top+2,
                               fill=ACCENT if not self.color else "#264022",outline="",tags="caret")

    def move(self,i,action):
        var=self.rows[i]
        var.set(align(var.get(),action))
        self.entries[i].focus_set()
        self.entries[i].icursor("end")
        self.cursor()

    def toggle(self):
        self.color=1-self.color
        self.theme.configure(text="Écran bleu" if self.color else "Écran vert")
        self.draw()

    def toggle_scroll(self):
        self.scroll=not self.scroll
        self.refresh()

    def cancel(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer=None

    def preview(self):
        return self.overlay or windows(self.values(),self.step if self.scroll else 0)

    def show(self, rows, message, duration=0, callback=None):
        self.cancel()
        self.overlay=rows
        self.hint.configure(text=message,fg=ACCENT)
        self.menu_btn.configure(text="Fermer le menu" if rows==MENU else "Ouvrir le menu")
        self.draw()
        if callback:
            self.timer=self.root.after(duration,callback)

    def replay(self):
        # The startup preset is transient. Preserve the user's edit and code.
        self.show(BOOT,"Démarrage   /   version et signature pendant 0,5 s",BOOT_MS,self.show_status)

    def show_status(self):
        status=("AV1_RGBS","    NO SYNC") if self.values()[0]==NO_SIGNAL[0] else STATUS
        self.show(status,f"État de l’entrée pendant {STATUS_MS//1000} s, puis reprise de l’aperçu.",STATUS_MS,self.refresh)

    def toggle_menu(self):
        if self.overlay==MENU:
            self.show_status()
        else:
            self.show(MENU,"Menu ouvert   /   défilement suspendu")

    def advance(self):
        self.step+=1
        self.timer=self.root.after(STEP_MS,self.advance)
        self.draw()

    def refresh(self,*_):
        self.cancel()
        if self.overlay != MENU:
            self.overlay=None
            self.menu_btn.configure(text="Ouvrir le menu")
        self.step=0
        limit=SCROLL_MAX if self.scroll else COLS
        last=max(0,max(map(len,self.values()))-COLS)
        self.scroll_btn.configure(text="Défilement ON" if self.scroll else "Défilement OFF",
                                  fg=ACCENT if self.scroll else FG)
        self.info.configure(text="Texte complet  /  défilement" if self.scroll else "32 cases  /  espaces inclus")
        errors=[]
        for i,row in enumerate(self.values()):
            error=problem(row,limit)
            self.counts[i].configure(text=f"{len(row)}/{limit}",fg=BAD if error else MUTED)
            if error:
                errors.append(f"Ligne {i+1}  •  {error}")
        hint="Cliquez dans l’écran pour placer le curseur. -1 et +1 décalent le texte."
        if self.scroll:
            hint="Au-delà de 16 caractères, la ligne défile vers la gauche."
            if last and not errors and self.overlay != MENU:
                hint=f"Boucle continue   /   {STEP_MS} ms par case   /   pause dans le menu"
                self.timer=self.root.after(STEP_MS,self.advance)
        elif last:
            hint="Activez le défilement pour dépasser 16 caractères."
        if self.overlay == MENU:
            hint="Menu ouvert   /   défilement suspendu"
        self.hint.configure(text="    ".join(errors)+(f". {hint}" if last and not self.scroll else "") if errors else hint,
            fg=BAD if errors else MUTED)
        self.code.set("" if errors else encode(self.values(),self.scroll))
        self.token.configure(font=self.font(12 if len(self.code.get())>60 else 14,False,True))
        self.token.xview(0)
        self.copy_btn.configure(state="disabled" if errors else "normal",bg=BUTTON if errors else ACCENT)
        self.status.configure(text="Corrigez la saisie avant de copier." if errors else
                              "Copiez le code puis collez-le dans la conversation.   Ctrl + Entrée",
                              fg=BAD if errors else MUTED)
        self.draw()

    def draw(self,event=None):
        c,p=self.canvas,self.px
        w,h=c.winfo_width(),c.winfo_height()
        if w<100: return
        c.delete("all")
        bg,off,on=LCD[self.color]
        pitch=min((w-p(52))//(COLS*6),(h-p(46))//18)
        if pitch<2: return
        dx=pitch*6
        x0=(w-dx*COLS)//2
        y0=p(35)
        self.geo=x0,y0,dx,pitch
        c.create_rectangle(x0-p(16),y0-p(11),w-x0+p(16),y0+pitch*17+p(10),
                           fill="#070e19",outline="#364558",width=2)
        c.create_rectangle(x0-p(9),y0-p(5),w-x0+p(9),y0+pitch*17+p(4),
                           fill=bg,outline="")
        visible=self.preview()
        for j in range(COLS):
            x=x0+j*dx
            c.create_text(x+dx/2,y0-p(24),text=f"{j+1:02d}",fill=MUTED,font=self.font(12,False,True))
            for i,text in enumerate(visible):
                ch=text.ljust(COLS)[j]
                y=y0+i*pitch*9
                glyph=DOTS.get(ch,DOTS["?"])
                for col,bits in enumerate(glyph):
                    for row in range(8):
                        xx=x+col*pitch+pitch//2
                        yy=y+row*pitch
                        ink=(on if ch in DOTS else BAD) if bits & 1<<row else off
                        c.create_rectangle(xx,yy,xx+pitch-1,yy+pitch-1,fill=ink,outline="")
        for i in range(2):
            c.create_text(x0-p(29),y0+(4+9*i)*pitch,text=str(i+1),
                          font=self.font(13,True,True),fill=ACCENT if i==self.focus_row else MUTED)

        self.cursor()

    def place(self,event):
        if self.overlay is not None or not self.geo: return
        x,y,dx,pitch=self.geo
        j=int((event.x-x)//dx)
        i=int((event.y-y+pitch//2)//(pitch*9))
        if not (0<=i<2 and 0<=j<COLS): return
        v=self.rows[i]
        if self.scroll and len(v.get())>COLS:
            j=min(len(v.get()),(j+self.step)%(len(v.get())+len(GAP)))
        if len(v.get())<j:
            v.set(v.get().ljust(j))
        entry=self.entries[i]
        entry.focus_set()
        entry.selection_clear()
        entry.icursor(j)
        entry.xview(max(0,j-15))
        self.cursor()

    def copy(self):
        if not self.code.get(): return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.code.get())
            self.status.configure(text="Code copié. Collez-le dans la conversation avec Ctrl + V.",fg=ACCENT)
        except tk.TclError:
            self.token.focus_set()
            self.token.selection_range(0,"end")
            self.status.configure(text="Presse-papiers indisponible. Copiez le texte sélectionné avec Ctrl + C.",fg=BAD)

    def restore(self):
        token=simpledialog.askstring("Importer un placement","Collez le code LCD1 reçu ou enregistré.",
                                     parent=self.root)
        if token is not None:
            try:
                self.load(decode(token),token.strip().upper().startswith("LCD2-"))
                self.status.configure(text="Placement importé.",fg=ACCENT)
            except ValueError as exc:
                self.status.configure(text=str(exc),fg=BAD)


if __name__=="__main__":
    if sys.platform=="win32":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    window=tk.Tk()
    app=Editor(window)
    window.mainloop()
