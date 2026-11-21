"""Live display and remote control connected to the stock Ibex co-simulator."""

import json
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic


class LiveControls:
    def __init__(self, notify):
        self.notify = notify
        self.remote = SimpleQueue()
        self.stop = Event()
        self.last_display = None
        self.first_time = self.last_update = monotonic()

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


def launch(run, *args):
    import tkinter as tk
    from tkinter import ttk

    window = tk.Tk()
    window.title("NeoOSSC · Firmware 1.22-aud")
    panel = ttk.Frame(window, padding=16)
    panel.grid(sticky="nsew")
    window.columnconfigure(0, weight=1)
    window.rowconfigure(0, weight=1)
    panel.columnconfigure(0, weight=1)
    panel.rowconfigure(2, weight=1)
    lcd = tk.StringVar(value="Compilation du RTL…")
    rate = tk.StringVar()
    ttk.Label(panel, textvariable=lcd, font=("TkFixedFont", 14)).grid(row=0, column=0, sticky="w")
    ttk.Label(panel, textvariable=rate).grid(row=1, column=0, sticky="w", pady=(0, 8))
    osd = tk.Listbox(panel, font="TkFixedFont", width=36, height=12)
    osd.grid(row=2, column=0, sticky="nsew")
    buttons = ttk.Frame(panel)
    buttons.grid(row=3, column=0, sticky="w", pady=(10, 0))
    events = SimpleQueue()
    controls = LiveControls(lambda name, value: events.put((name, value)))
    mappings = (("AV1", "1", 0x3E29), ("Menu", "m", 0x3E4D), ("↑", "Up", 0x3E2D),
                ("↓", "Down", 0x3ECD), ("←", "Left", 0x3EAD), ("→", "Right", 0x3E6D),
                ("OK", "Return", 0x3E1D), ("Retour", "Escape", 0x3EED))
    for column, (label, key, code) in enumerate(mappings):
        def send(event=None, code=code):
            controls.remote.put(code)
            return "break"

        ttk.Button(buttons, text=label, width=max(3, len(label)), command=send).grid(row=0, column=column)
        window.bind(f"<KeyPress-{key}>", send)

    def work():
        try:
            events.put(("exit", run(*args, live=controls)))
        except Exception as exc:
            events.put(("error", str(exc)))

    ended = False
    result = 2

    def close():
        controls.stop.set()
        if ended:
            window.destroy()
        else:
            rate.set("Arrêt de la simulation…")

    def update():
        nonlocal ended, result
        while True:
            try:
                name, value = events.get_nowait()
            except Empty:
                break
            if name == "display":
                lines, rows = value
                lcd.set("\n".join(lines))
                osd.delete(0, tk.END)
                if rows:
                    osd.insert(tk.END, *rows)
            elif name == "rate" and not controls.stop.is_set():
                rate.set(f"Vitesse de simulation  {value:.2f}×")
            elif name == "exit" or name == "error":
                ended = True
                result = value if name == "exit" else 2
                if controls.stop.is_set():
                    window.destroy()
                    return
                rate.set("Simulation terminée" if name == "exit" else value)
        window.after(40, update)

    window.protocol("WM_DELETE_WINDOW", close)
    Thread(target=work, daemon=True).start()
    window.after(40, update)
    window.mainloop()
    return result
