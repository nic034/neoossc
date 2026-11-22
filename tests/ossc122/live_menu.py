"""Live display and remote control connected to the stock Ibex co-simulator."""

import json
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic

SPINNER = "-\\|/"
LED_PULSE = 0.32
LED_ON_TIME = 0.15
LED_IDLE_TIME = 0.24
TEST_PATTERNS = ("Barres RVB", "Damier", "Dégradé", "Grille", "Démo CRT")
DEMO_PATTERN = TEST_PATTERNS.index("Démo CRT")
VIDEO_TREATMENTS = ("Traité", "Brut")
PREVIEW_ZOOMS = {"Auto": 4, "1×": 2, "1,5×": 3}


def help_marker(parent, description):
    import tkinter as tk
    from tkinter import ttk

    marker = ttk.Label(parent, text="?", takefocus=True, padding=(4, 1), cursor="hand2")
    marker.pack(side="left")
    pending = bubble = None

    def show():
        nonlocal pending, bubble
        pending = None
        if bubble is not None:
            return
        bubble = tk.Toplevel(marker)
        bubble.withdraw()
        bubble.overrideredirect(True)
        bubble.attributes("-topmost", True)
        tk.Label(bubble, text=description, justify="left", wraplength=270, padx=10, pady=7,
                 bg="#20332b", fg="#f0f6ed", relief="solid", borderwidth=1).pack()
        bubble.update_idletasks()
        left = marker.winfo_rootx()
        top = marker.winfo_rooty() + marker.winfo_height() + 6
        max_x, max_y = marker.winfo_screenwidth(), marker.winfo_screenheight()
        left = max(0, min(left, max_x - bubble.winfo_reqwidth() - 6))
        if top + bubble.winfo_reqheight() > max_y:
            top = max(0, marker.winfo_rooty() - bubble.winfo_reqheight() - 6)
        bubble.geometry(f"+{left}+{top}")
        bubble.deiconify()

    def schedule(_):
        nonlocal pending
        if pending is None and bubble is None:
            pending = marker.after(300, show)

    def hide(_):
        nonlocal pending, bubble
        if pending is not None:
            marker.after_cancel(pending)
            pending = None
        if bubble is not None:
            bubble.destroy()
            bubble = None

    def escape(event):
        hide(event)
        return "break"

    for event in ("<Enter>", "<FocusIn>"):
        marker.bind(event, schedule)
    for event in ("<Leave>", "<FocusOut>", "<Destroy>"):
        marker.bind(event, hide)
    marker.bind("<Escape>", escape)


class LiveControls:
    def __init__(self, notify, *, pace=True):
        self.notify = notify
        self.pace = pace
        self.remote = SimpleQueue()
        self.stop = Event()
        self.last_display = None
        self.first_time = self.last_update = monotonic()
        self.frames = self.overlay_frames = 0
        self.last_exchange = float("-inf")
        self.preview_pattern = 0
        self.preview_processed = True

    def exchange(self):
        now = monotonic()
        if now - self.last_exchange >= 0.08:
            self.last_exchange = now
            self.notify("exchange", now)

    def frame(self, ppm, width, height, overlay_pixels):
        header = f"P6\n{width} {height}\n255\n".encode("ascii")
        if (not ppm.startswith(header) or len(ppm) != len(header) + 3 * width * height
                or not 0 <= overlay_pixels <= width * height):
            raise ValueError("Invalid raster from the OSSC video model")
        self.frames += 1
        self.overlay_frames += bool(overlay_pixels)
        self.notify("frame", ppm)

    def poll(self, bus, cycle, remote_ready, log):
        if not cycle:
            self.first_time = monotonic()
        lcd = bus.lcd.lines()
        osd = []
        for row in range(30):
            mask = 1 << row
            if (bus.osd_lmask | bus.osd_rmask) & mask:
                columns = []
                for index, flags in enumerate((bus.osd_lmask, bus.osd_rmask)):
                    start = row * 32 + index * 16
                    text = bytes(bus.osd_chars[start:start+16]).decode("cp437").rstrip("\0 ")
                    columns.append(text if flags & mask else "")
                osd.append(f"{columns[0]:16}  {columns[1]}")
        display = lcd, osd
        now = monotonic()
        if display != self.last_display:
            log.write("DISPLAY " + json.dumps({"cycle": cycle, "lcd": lcd, "osd": osd}) + "\n")
            log.flush()
            self.notify("display", display)
            self.last_display = display
        if now - self.last_update >= 0.2:
            rate = cycle * 37037e-12 / max(now - self.first_time, 0.001)
            self.notify("rate", rate)
            self.last_update = now
        if self.stop.is_set():
            return -1
        if remote_ready:
            try:
                key = self.remote.get_nowait()
            except Empty:
                return 0
            log.write(f"REMOTE {cycle} 0x{key:04x}\n")
            self.exchange()
            return key
        return 0


class SessionPanel:
    def __init__(self, window, make_runner):
        import tkinter as tk
        from tkinter import font, ttk

        self.tk = tk
        self.window = window
        self.make_runner = make_runner
        self.controls = None
        self.events = SimpleQueue()
        self.closing = False
        self.result = 0
        self.preview_image = None
        self.preview_source = None
        self.preview_scale = None
        self.fast_preview = False
        self.preview_pattern = 0
        self.preview_processed = True
        self.preview_zoom = 4
        self.lcd = tk.StringVar(value="                \n                ")
        self.rate = tk.StringVar(value="Vitesse  —")
        self.status = tk.StringVar(value="Éteint")
        self.spinner = tk.StringVar()
        self.activity = False
        self.refresh_ms = 30
        self.exchange_first = self.exchange_until = 0.0
        self.led_lit = False
        self.active_components = ()
        panel = ttk.Frame(window, padding=(12, 6, 12, 12))
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(panel)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        power_group = ttk.Frame(toolbar)
        power_group.pack(side="left")
        self.power = tk.Button(power_group, text="OFF", width=7, relief="flat", bg="#98363D",
                               fg="white", command=self.toggle)
        self.power.pack(side="left")
        help_marker(power_group, "Allume ou arrête l’OSSC simulé avec le moteur et le firmware sélectionnés.")
        surface = ttk.Style(window).lookup("TFrame", "background") or window.cget("background")
        self.led = tk.Canvas(toolbar, width=17, height=17, bg=surface, highlightthickness=0)
        self.led.pack(side="left", padx=(10, 4))
        self.led.create_oval(1, 1, 16, 16, fill="#26392d", outline="#16291d")
        self.led_face = self.led.create_oval(3, 3, 14, 14, fill="#415b48", outline="")
        self.led_reflection = self.led.create_oval(5, 4, 9, 7, fill="#607567", outline="")
        ttk.Label(toolbar, text="Activité OSSC").pack(side="left")
        ttk.Label(toolbar, textvariable=self.rate).pack(side="left", padx=14)
        ttk.Label(toolbar, textvariable=self.spinner, width=2, font="TkFixedFont").pack(side="left", anchor="n")
        ttk.Label(toolbar, textvariable=self.status, justify="left").pack(side="left", fill="x", expand=True)
        video = ttk.Frame(panel)
        video.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        self.screen = tk.Canvas(video, width=1, height=1, bg="#11151B", highlightthickness=0)
        self.screen.pack(fill="both", expand=True)
        self.picture = self.screen.create_image(0, 0)
        self.placeholder = self.screen.create_text(0, 0, fill="#D9DEE5", text="Sortie vidéo")
        self.screen.bind("<Configure>", lambda event: self.fit_preview(event.width, event.height))
        options = ttk.Frame(video)
        options.pack(fill="x", pady=(6, 0))
        ttk.Label(options, text="Mire").pack(side="left", padx=(0, 5))
        self.pattern_picker = ttk.Combobox(options, values=TEST_PATTERNS, width=12, state="disabled")
        self.pattern_picker.current(0)
        self.pattern_picker.pack(side="left")
        self.pattern_picker.bind("<<ComboboxSelected>>", self.set_test_pattern)
        help_marker(options, "Choisit la mire logicielle du moteur rapide. Le changement prend effet pendant la session.")
        ttk.Label(options, text="Zoom").pack(side="left", padx=(10, 5))
        self.zoom_picker = ttk.Combobox(options, values=tuple(PREVIEW_ZOOMS), width=6, state="disabled")
        self.zoom_picker.current(0)
        self.zoom_picker.pack(side="left")
        self.zoom_picker.bind("<<ComboboxSelected>>", self.set_video_zoom)
        help_marker(options, "Limite l’agrandissement en mode rapide. L’image se réduit si la fenêtre manque de place.")
        ttk.Label(options, text="Aperçu").pack(side="left", padx=(10, 5))
        self.treatment_picker = ttk.Combobox(options, values=VIDEO_TREATMENTS, width=8, state="disabled")
        self.treatment_picker.current(0)
        self.treatment_picker.pack(side="left")
        self.treatment_picker.bind("<<ComboboxSelected>>", self.set_treatment)
        help_marker(options, "Compare la mire brute avec les scanlines réglées par le firmware. "
                             "Le menu du firmware reste visible dans les deux modes.")
        side = ttk.Frame(panel)
        side.grid(row=1, column=1, sticky="new")
        ttk.Label(side, text="Afficheur LCD").pack(anchor="w")
        self.lcd_font = font.nametofont("TkFixedFont", root=window).copy()
        self.lcd_font.configure(size=24, weight="bold")
        self.build_lcd(side)
        self.osd = tk.Listbox(side, font="TkFixedFont", width=23, height=10)
        self.osd.pack(fill="x")
        remote = ttk.Frame(panel)
        remote.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        mappings = (("AV1", "1", 0x3E29, "Sélectionne l’entrée RGBS AV1. Raccourci 1."),
                    ("Menu", "m", 0x3E4D, "Ouvre ou ferme le menu du firmware. Raccourci M."),
                    ("Haut", "Up", 0x3E2D, "Sélectionne la ligne précédente. Flèche haut."),
                    ("Bas", "Down", 0x3ECD, "Sélectionne la ligne suivante. Flèche bas."),
                    ("Gauche", "Left", 0x3EAD, "Diminue la valeur ou choisit l’option précédente. Flèche gauche."),
                    ("Droite", "Right", 0x3E6D, "Augmente la valeur ou choisit l’option suivante. Flèche droite."),
                    ("OK", "Return", 0x3E1D, "Valide le choix ou ouvre le sous-menu. Touche Entrée."),
                    ("Retour", "Escape", 0x3EED, "Revient au niveau précédent. Touche Échap."))
        for label, key, code, info in mappings:
            def send(event=None, code=code):
                if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
                    return None
                if self.controls is not None and not self.controls.stop.is_set():
                    self.controls.remote.put(code)
                return "break"

            group = ttk.Frame(remote)
            group.pack(side="left", padx=(0, 3))
            ttk.Button(group, text=label, width=max(3, len(label)), command=send).pack(side="left")
            help_marker(group, info)
            window.bind(f"<KeyPress-{key}>", send)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(30, self.update)

    def set_preview_mode(self, fast):
        self.fast_preview = fast
        for picker in (self.pattern_picker, self.zoom_picker, self.treatment_picker):
            picker.configure(state="readonly" if fast else "disabled")

    def set_test_pattern(self, _event):
        self.preview_pattern = self.pattern_picker.current()
        if self.controls is not None:
            self.controls.preview_pattern = self.preview_pattern

    def set_treatment(self, _event):
        self.preview_processed = self.treatment_picker.current() == 0
        if self.controls is not None:
            self.controls.preview_processed = self.preview_processed

    def set_video_zoom(self, _event):
        self.preview_zoom = PREVIEW_ZOOMS[self.zoom_picker.get()]
        self.fit_preview(self.screen.winfo_width(), self.screen.winfo_height())

    def build_lcd(self, parent):
        width = self.lcd_font.measure("M" * 16) + 40
        height = 2 * self.lcd_font.metrics("linespace") + 32
        self.lcd_panel = self.tk.Canvas(parent, width=width, height=height,
                                        bg="#27342c", highlightthickness=0)
        self.lcd_panel.pack(fill="x", pady=(4, 10))
        self.lcd_panel.bind("<Configure>", lambda event: self.draw_lcd(event.width, event.height))
        self.lcd.trace_add("write", lambda *_: self.lcd_panel.itemconfigure("characters", text=self.lcd.get()))
        self.lcd_glow = False

    def draw_lcd(self, width, height):
        canvas = self.lcd_panel
        canvas.delete("all")
        if width < 24 or height < 24:
            return
        canvas.create_rectangle(2, 2, width-2, height-2, fill="#131f17", outline="#657669")
        canvas.create_rectangle(6, 6, width-6, height-6, fill="#343d2a", outline="#53613a")
        colors = (("#8fb143", "#a7c957", "#c1df77", "#d1e988", "#d5ed8e",
                   "#d1e988", "#c1df77", "#a7c957", "#8fb143") if self.lcd_glow else
                  ("#596d39", "#657b43", "#6f8649", "#748b4e", "#768e50",
                   "#748b4e", "#6f8649", "#657b43", "#596d39"))
        for band, color in enumerate(colors):
            top = 9 + band * (height-18) // len(colors)
            bottom = 9 + (band+1) * (height-18) // len(colors)
            canvas.create_rectangle(9, top, width-9, bottom, fill=color, outline="")
        canvas.create_text(20, 15, anchor="nw", text=self.lcd.get(), font=self.lcd_font,
                           fill="#1b2b11", tags="characters")

    def set_lcd_glow(self, enabled):
        if enabled != self.lcd_glow:
            self.lcd_glow = enabled
            self.draw_lcd(self.lcd_panel.winfo_width(), self.lcd_panel.winfo_height())

    def fit_preview(self, width, height):
        self.screen.coords(self.picture, width // 2, height // 2)
        self.screen.coords(self.placeholder, width // 2, height // 2)
        source = self.preview_source
        if source is None or min(width, height) <= 1:
            return
        available_w, available_h = max(1, width - 20), max(1, height - 20)
        if not self.fast_preview:
            available_w, available_h = min(720, available_w), min(480, available_h)
        w, h = source.width(), source.height()
        divisor = max(1, (w + available_w - 1) // available_w, (h + available_h - 1) // available_h)
        zoom = 1
        if self.fast_preview:
            if self.preview_zoom >= 4 and w * 2 <= available_w and h * 2 <= available_h:
                zoom = 2
            elif self.preview_zoom >= 3 and w * 3 <= available_w * 2 and h * 3 <= available_h * 2:
                zoom, divisor = 3, 2
        if (zoom, divisor) == self.preview_scale:
            return
        self.preview_scale = zoom, divisor
        self.preview_image = source.zoom(zoom, zoom) if zoom > 1 else source
        if divisor > 1:
            self.preview_image = self.preview_image.subsample(divisor, divisor)
        self.screen.itemconfigure(self.picture, image=self.preview_image)
        self.screen.itemconfigure(self.placeholder, state="hidden")

    def update_led(self):
        now = monotonic()
        lit = (self.controls is not None and not self.controls.stop.is_set()
               and now < self.exchange_until and (now - self.exchange_first) % LED_PULSE < LED_ON_TIME)
        if lit != self.led_lit:
            self.led_lit = lit
            self.led.itemconfigure(self.led_face, fill="#4df17a" if lit else "#415b48")
            self.led.itemconfigure(self.led_reflection, fill="#d5ffbc" if lit else "#607567")

    def set_status(self, text, *, active=False):
        self.activity = active
        self.status.set(text)
        self.update_spinner()

    def update_spinner(self):
        symbol = SPINNER[int(monotonic() * 8) % len(SPINNER)] if self.activity else ""
        if symbol != self.spinner.get():
            self.spinner.set(symbol)

    def toggle(self):
        if self.controls is not None:
            self.controls.stop.set()
            self.active_components = ()
            self.update_led()
            self.set_status("Arrêt demandé…", active=True)
            self.power.configure(state="disabled")
            return
        runner = self.make_runner()
        if runner is None:
            return
        self.power.configure(text="ON", bg="#267551")
        self.set_lcd_glow(True)
        self.set_status("Préparation de l’émulateur…", active=True)
        self.controls = LiveControls(lambda name, value: self.events.put((name, value)))
        self.controls.preview_pattern = self.preview_pattern
        self.controls.preview_processed = self.preview_processed
        Thread(target=self.work, args=(runner, self.controls), daemon=True).start()

    def work(self, runner, controls):
        try:
            self.events.put(("exit", runner(controls)))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def close(self):
        if self.controls is None:
            self.window.destroy()
        else:
            self.closing = True
            self.toggle()

    def update(self):
        tk = self.tk
        latest_frame = None
        while True:
            try:
                name, value = self.events.get_nowait()
            except Empty:
                break
            if name == "display":
                lines, rows = value
                self.lcd.set("\n".join(lines))
                self.osd.delete(0, tk.END)
                if rows:
                    self.osd.insert(tk.END, *rows)
                if (self.controls is not None and not self.controls.stop.is_set()
                        and any(line.strip() for line in lines) and self.activity):
                    self.set_status("Firmware en cours")
            elif name == "rate":
                self.rate.set(f"Vitesse  {value:.1%}")
            elif name == "exchange" and self.controls is not None and not self.controls.stop.is_set():
                if value >= self.exchange_until:
                    self.exchange_first = value
                self.exchange_until = value + LED_IDLE_TIME
            elif name == "components-active" and self.controls is not None and not self.controls.stop.is_set():
                self.active_components = value
            elif name == "progress":
                if self.controls is not None and not self.controls.stop.is_set():
                    self.set_status(value, active=True)
            elif name == "frame":
                latest_frame = value
            elif name in ("exit", "error"):
                self.result = value if name == "exit" else 2
                self.controls = None
                self.active_components = ()
                self.exchange_until = 0.0
                self.update_led()
                self.set_lcd_glow(False)
                self.power.configure(text="OFF", bg="#98363D", state="normal")
                self.rate.set("Vitesse  —")
                self.set_status(("Éteint" if value == 0 else "Échec de la simulation") if name == "exit" else value)
                self.lcd.set("                \n                ")
                self.osd.delete(0, tk.END)
                self.screen.itemconfigure(self.picture, image="")
                self.screen.itemconfigure(self.placeholder, state="normal")
                self.preview_source = self.preview_image = self.preview_scale = latest_frame = None
                if self.closing:
                    self.window.destroy()
                    return
        if latest_frame is not None:
            self.preview_source = tk.PhotoImage(data=latest_frame, format="PPM")
            self.preview_scale = None
            self.fit_preview(self.screen.winfo_width(), self.screen.winfo_height())
        self.update_spinner()
        self.update_led()
        self.window.after(self.refresh_ms, self.update)


def launch(run, *args):
    import tkinter as tk

    window = tk.Tk()
    window.title("NeoOSSC · Firmware 1.22-aud")
    panel = SessionPanel(window, lambda: lambda controls: run(*args, live=controls))
    panel.toggle()
    window.mainloop()
    return panel.result
