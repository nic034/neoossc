"""Live display and remote control connected to the stock Ibex co-simulator."""

import json
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic


class LiveControls:
    def __init__(self, notify, *, pace=True):
        self.notify = notify
        self.pace = pace
        self.remote = SimpleQueue()
        self.stop = Event()
        self.last_display = None
        self.first_time = self.last_update = monotonic()
        self.frames = self.overlay_frames = 0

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
            return key
        return 0


class SessionPanel:
    def __init__(self, window, make_runner):
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.window = window
        self.make_runner = make_runner
        self.controls = None
        self.events = SimpleQueue()
        self.closing = False
        self.result = 0
        self.preview_image = None
        self.lcd = tk.StringVar(value="                \n                ")
        self.rate = tk.StringVar(value="Vitesse  —")
        self.status = tk.StringVar(value="Éteint")
        panel = ttk.Frame(window, padding=(12, 6, 12, 12))
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(panel)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.power = tk.Button(toolbar, text="OFF", width=7, relief="flat", bg="#98363D",
                               fg="white", command=self.toggle)
        self.power.pack(side="left")
        ttk.Label(toolbar, textvariable=self.rate).pack(side="left", padx=14)
        ttk.Label(toolbar, textvariable=self.status).pack(side="left")
        self.screen = tk.Label(panel, bg="#11151B", fg="#D9DEE5", text="Sortie vidéo")
        self.screen.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        side = ttk.Frame(panel)
        side.grid(row=1, column=1, sticky="new")
        ttk.Label(side, text="Afficheur LCD").pack(anchor="w")
        tk.Label(side, textvariable=self.lcd, width=16, height=2, anchor="nw", justify="left",
                 bg="#B3CE69", fg="#1D280F", font=("TkFixedFont", 17), padx=9, pady=6).pack(anchor="w", pady=(3, 12))
        self.osd = tk.Listbox(side, font="TkFixedFont", width=23, height=10)
        self.osd.pack(fill="x")
        remote = ttk.Frame(panel)
        remote.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        mappings = (("AV1", "1", 0x3E29), ("Menu", "m", 0x3E4D), ("↑", "Up", 0x3E2D),
                    ("↓", "Down", 0x3ECD), ("←", "Left", 0x3EAD), ("→", "Right", 0x3E6D),
                    ("OK", "Return", 0x3E1D), ("Retour", "Escape", 0x3EED))
        for label, key, code in mappings:
            def send(event=None, code=code):
                if event is not None and isinstance(event.widget, (tk.Entry, ttk.Entry)):
                    return None
                if self.controls is not None and not self.controls.stop.is_set():
                    self.controls.remote.put(code)
                return "break"

            ttk.Button(remote, text=label, width=max(3, len(label)), command=send).pack(side="left", padx=(0, 3))
            window.bind(f"<KeyPress-{key}>", send)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(30, self.update)

    def toggle(self):
        if self.controls is not None:
            self.controls.stop.set()
            self.status.set("Arrêt…")
            self.power.configure(state="disabled")
            return
        runner = self.make_runner()
        if runner is None:
            return
        self.power.configure(text="ON", bg="#267551")
        self.status.set("Compilation du RTL…")
        self.controls = LiveControls(lambda name, value: self.events.put((name, value)))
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
                if self.controls is not None and not self.controls.stop.is_set():
                    self.status.set("Firmware en cours")
            elif name == "rate":
                self.rate.set(f"Vitesse  {value:.1%}")
            elif name == "frame":
                latest_frame = value
            elif name in ("exit", "error"):
                self.result = value if name == "exit" else 2
                self.controls = None
                self.power.configure(text="OFF", bg="#98363D", state="normal")
                self.rate.set("Vitesse  —")
                self.status.set("Éteint" if name == "exit" else value)
                self.lcd.set("                \n                ")
                self.osd.delete(0, tk.END)
                self.screen.configure(image="", text="Sortie vidéo")
                self.preview_image = latest_frame = None
                if self.closing:
                    self.window.destroy()
                    return
        if latest_frame is not None:
            image = tk.PhotoImage(data=latest_frame, format="PPM")
            scale = max(1, (image.width() + 719) // 720, (image.height() + 479) // 480)
            self.preview_image = image.subsample(scale) if scale > 1 else image
            self.screen.configure(image=self.preview_image, text="")
        self.window.after(30, self.update)


def launch(run, *args):
    import tkinter as tk

    window = tk.Tk()
    window.title("NeoOSSC · Firmware 1.22-aud")
    panel = SessionPanel(window, lambda: lambda controls: run(*args, live=controls))
    panel.toggle()
    window.mainloop()
    return panel.result
