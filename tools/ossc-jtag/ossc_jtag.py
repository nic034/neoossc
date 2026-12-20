"""Windows GUI for classic OSSC 1.8 and Altera USB-Blaster."""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from time import sleep
from tkinter import filedialog, messagebox, ttk

from images_flash import Problem, open_image
from programmer import CABLE_ID, SUPPORTED_PCB_REVISION, find_tools, inspect_drivers, operate, scan, setup_winusb

PAPER = "#f4f6f5"
INK = "#19302f"
SOFT = "#50665f"
TEAL = "#006954"
WHITE = "#ffffff"
DARK = "#122e2b"


def play_completion_beeps():
    if sys.platform != "win32":
        return
    import winsound

    try:
        winsound.Beep(1100, 100)
        sleep(0.10)
        winsound.Beep(1100, 100)
    except RuntimeError:
        # Audio availability does not affect a completed flash operation.
        pass


class App:
    def __init__(self, root):
        self.root = root
        root.title("OSSC JTAG — Programmer")
        root.geometry("948x700")
        root.minsize(840, 620)
        root.configure(bg=PAPER)
        self.events = queue.Queue()
        self.busy = False
        self.image = None
        self.cables = []
        self.tools = find_tools()
        self.cable_name = tk.StringVar()
        self.pcb_revision = tk.StringVar(value="Select PCB revision")
        self.target = tk.StringVar(value="Waiting for connection check")
        self.file_title = tk.StringVar(value="No file selected")
        self.file_detail = tk.StringVar(value="OSSC SD firmware, JIC image or flash backup")
        self.state = tk.StringVar(value="Check the connection or open an image to simulate programming.")
        self.tool_label = tk.StringVar(value="")
        self.driver_state = tk.StringVar(value="Connect the USB-Blaster I and check its Windows driver.")
        self.driver_setup_needed = False
        self.zadig = self.tools.exe.parent.parent.parent / "WinUSB-driver" / "zadig-2.9.exe"

        style = ttk.Style(root)
        style.theme_use("clam")
        font = ("Segoe UI", 10)
        root.option_add("*Font", font)
        style.configure(".", font=font)
        style.configure("TButton", background=WHITE, foreground=INK, padding=(12, 6), borderwidth=1)
        style.map("TButton", background=[("disabled", PAPER), ("active", "#deebe6")],
                  foreground=[("disabled", "#74827e")])
        style.configure("Write.TButton", background=TEAL, foreground=WHITE)
        style.map("Write.TButton", background=[("disabled", "#d9dfdc"), ("active", "#005240")],
                  foreground=[("disabled", "#6a7772"), ("!disabled", WHITE)])
        style.configure("TCombobox", padding=4)
        style.configure("Horizontal.TProgressbar", background=TEAL, troughcolor="#dce4df")

        header = tk.Frame(root, bg=DARK, padx=24, pady=14)
        header.pack(fill="x")
        brand = tk.Canvas(header, width=46, height=39, bg=DARK, highlightthickness=0)
        brand.pack(side="left", padx=(0, 12))
        brand.create_line(2, 26, 11, 26, 11, 11, 22, 11, 22, 26, 33, 26, 33, 11, 43, 11,
                          width=3, fill="#7ee3b8")
        self.label(header, "OSSC JTAG", 20, WHITE, bold=True).pack(side="left")
        self.label(header, "Classic OSSC  /  Revision 1.8", 10, "#c2d5ce").pack(side="right")

        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=18, pady=(10, 12))
        programmer_tab = tk.Frame(tabs, bg=PAPER)
        driver_tab = tk.Frame(tabs, bg=PAPER)
        tabs.add(programmer_tab, text="Programmer")
        tabs.add(driver_tab, text="WinUSB Driver")
        body = tk.Frame(programmer_tab, bg=PAPER)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        tool_row = tk.Frame(body, bg=PAPER)
        tool_row.pack(fill="x", pady=(0, 10))
        self.label(tool_row, self.tool_label, 10, SOFT).pack(side="left")
        columns = tk.Frame(body, bg=PAPER)
        columns.pack(fill="x")
        columns.columnconfigure((0, 1), weight=1, uniform="panels")
        conn = self.panel(columns, 0)
        firmware = self.panel(columns, 1)
        self.label(conn, "JTAG Connection", 14, INK, bold=True).pack(anchor="w")
        self.combo = ttk.Combobox(conn, textvariable=self.cable_name, state="disabled", width=25)
        self.combo.pack(fill="x", pady=(8, 3))
        self.combo.bind("<<ComboboxSelected>>", self.on_select_cable)
        self.label(conn, self.target, 10, SOFT).pack(anchor="w", fill="x", pady=(0, 9))
        checks = tk.Frame(conn, bg=WHITE)
        checks.pack(anchor="w")
        self.scan_btn = ttk.Button(checks, text="Check connection", command=self.detect)
        self.scan_btn.pack(side="left", padx=(0, 8))
        self.identify_btn = ttk.Button(checks, text="Identify flash", command=self.identify_flash)
        self.identify_btn.pack(side="left")
        self.label(conn, "Classic OSSC PCB marking", 10, INK).pack(anchor="w", pady=(10, 3))
        self.pcb_combo = ttk.Combobox(conn, textvariable=self.pcb_revision, state="readonly",
                                     values=(SUPPORTED_PCB_REVISION, "Earlier than 1.8", "Other or unknown"))
        self.pcb_combo.pack(fill="x")
        self.pcb_combo.bind("<<ComboboxSelected>>", self.on_select_revision)
        self.label(firmware, "Firmware or Backup", 14, INK, bold=True).pack(anchor="w")
        selected_file = self.label(firmware, self.file_title, 11, INK, bold=True)
        selected_file.configure(wraplength=345, justify="left")
        selected_file.pack(anchor="w", pady=(10, 3), fill="x")
        self.label(firmware, self.file_detail, 10, SOFT).pack(anchor="w", fill="x", pady=(0, 9))
        self.file_btn = ttk.Button(firmware, text="Open file…", command=self.choose_image)
        self.file_btn.pack(anchor="w")

        actions = tk.Frame(body, bg=PAPER)
        actions.pack(fill="x", pady=(14, 12))
        self.sim_btn = ttk.Button(actions, text="Simulate programming", command=lambda: self.action("simulate"))
        self.sim_btn.pack(side="left", padx=(0, 8))
        self.backup_btn = ttk.Button(actions, text="Back up flash…", command=lambda: self.action("backup"))
        self.verify_btn = ttk.Button(actions, text="Verify flash…", command=lambda: self.action("verify"))
        self.write_btn = ttk.Button(actions, text="Program and verify…", style="Write.TButton",
                                    command=lambda: self.action("write"))
        self.backup_btn.pack(side="left")
        self.verify_btn.pack(side="left", padx=8)
        self.write_btn.pack(side="right")

        self.status_label = self.label(body, self.state, 10, INK, bold=True)
        self.status_label.configure(wraplength=730, justify="left")
        self.status_label.pack(anchor="w")
        self.progress = ttk.Progressbar(body, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(6, 12))
        journal_head = tk.Frame(body, bg=PAPER)
        journal_head.pack(fill="x", pady=(0, 5))
        self.label(journal_head, "Operation Log", 12, INK, bold=True).pack(side="left")
        ttk.Button(journal_head, text="Save log…", command=self.save_log).pack(side="right")
        journal = tk.Frame(body, bg=DARK)
        journal.pack(fill="both", expand=True)
        self.console = tk.Text(journal, height=5, width=50, bg=DARK, fg="#ddede6", borderwidth=0,
                               padx=12, pady=8, font=("Consolas", 10), wrap="word",
                               state="disabled", selectbackground=TEAL)
        scroll = ttk.Scrollbar(journal, command=self.console.yview)
        scroll.pack(side="right", fill="y")
        self.console.configure(yscrollcommand=scroll.set)
        self.console.pack(side="left", fill="both", expand=True)
        self.build_driver_tab(driver_tab)
        self.show_tools()
        self.update_buttons()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(70, self.poll)
        if os.name == "nt":
            root.after_idle(self.check_driver)

    def build_driver_tab(self, tab):
        body = tk.Frame(tab, bg=PAPER)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        self.label(body, "USB-Blaster I · 09FB:6001", 14, INK, bold=True).pack(anchor="w")
        state = self.label(body, self.driver_state, 10, INK)
        state.configure(wraplength=720, justify="left")
        state.pack(anchor="w", pady=(8, 12))
        buttons = tk.Frame(body, bg=PAPER)
        buttons.pack(anchor="w", pady=(0, 12))
        self.driver_btn = ttk.Button(buttons, text="Check WinUSB driver", command=self.check_driver)
        self.driver_btn.pack(side="left", padx=(0, 8))
        self.zadig_btn = ttk.Button(buttons, text="Set up WinUSB…", command=self.install_driver)
        self.zadig_btn.pack(side="left")
        self.driver_table = ttk.Treeview(body, columns=("device", "usb", "service", "pnp"), show="headings", height=7)
        for column, heading, width in (("device", "Device", 200), ("usb", "USB hardware ID", 180),
                                       ("service", "Driver service", 100), ("pnp", "Windows status", 140)):
            self.driver_table.heading(column, text=heading)
            self.driver_table.column(column, width=width)
        self.driver_table.pack(fill="x")
        instructions = self.label(body, "WinUSB setup opens Zadig. Select USB ID 09FB:6001, then install WinUSB.",
                                  10, SOFT)
        instructions.configure(wraplength=720, justify="left")
        instructions.pack(anchor="w", pady=(12, 0))

    def check_driver(self):
        self.driver_table.delete(*self.driver_table.get_children())
        self.driver_state.set("Checking the Windows Plug and Play status…")
        self.start("driver", lambda log, _: inspect_drivers(log), "Checking the Windows USB driver…")

    def show_drivers(self, devices):
        self.driver_table.delete(*self.driver_table.get_children())
        self.driver_setup_needed = bool(len(devices) == 1 and CABLE_ID.match(devices[0].instance)
                                        and not devices[0].winusb_ready)
        for dev in devices:
            usb_id = dev.instance.split("\\")[1]
            state = "Started" if dev.ready else f"Problem code {dev.problem} · 0x{dev.flags:08X}"
            self.driver_table.insert("", "end", values=(dev.name, usb_id, dev.service or "Missing", state))
        if not devices:
            result = "Windows does not detect a USB-Blaster. Connect the cable and check again."
        elif len(devices) != 1:
            result = "Connect a single USB-Blaster to check the driver used for programming."
        elif not CABLE_ID.match(devices[0].instance):
            result = "The programmer requires USB-Blaster I with USB ID 09FB:6001."
        elif not devices[0].ready:
            result = f"Cable driver unavailable (Windows code {devices[0].problem}). Open WinUSB Driver for setup."
        elif devices[0].winusb_ready:
            result = "WinUSB is active for this cable. Use Check connection in the Programmer tab to test JTAG."
        else:
            result = f"Windows reports {devices[0].service} as the active cable driver. WinUSB is recommended."
        self.driver_state.set(result)
        return result

    def install_driver(self):
        self.driver_state.set("Approve Windows elevation for Zadig if prompted. Select 09FB:6001 and install WinUSB.")
        self.start("driver_setup", lambda log, _: setup_winusb(self.zadig, log), "Checking WinUSB before setup…")

    def label(self, parent, value, size, color, bold=False):
        param = {"textvariable": value} if isinstance(value, tk.Variable) else {"text": value}
        return tk.Label(parent, **param, anchor="w", borderwidth=0, padx=0, pady=0,
                        font=("Segoe UI", size, "bold" if bold else "normal"),
                        bg=parent.cget("bg"), fg=color)

    def panel(self, parent, col):
        panel = tk.Frame(parent, bg=WHITE, padx=15, pady=12, highlightbackground="#d9e3de",
                         highlightthickness=1)
        panel.grid(row=0, column=col, sticky="nsew", padx=(0, 5) if col == 0 else (5, 0))
        return panel

    def append(self, line):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.console.configure(state="normal")
        self.console.insert("end", f"{timestamp}  {line}\n")
        self.console.see("end")
        self.console.configure(state="disabled")

    def show_tools(self):
        self.tool_label.set("USB-Blaster I    /    JTAG    /    openFPGALoader 1.2.0")
        self.append("Check the connection to read the Windows driver status and board IDCODE.")
        if not self.tools.exe.is_file() or not self.tools.bridge.is_file():
            self.append("Engine or bridge missing. Extract the entire release to one folder.")

    def update_buttons(self):
        name = self.cable_name.get()
        matches = [c for c in self.cables if c.name == name]
        target_ok = len(matches) == 1 and matches[0].ready and self.pcb_revision.get() == SUPPORTED_PCB_REVISION
        offer_setup = os.name == "nt" and self.driver_setup_needed and self.zadig.is_file()
        for button, enabled in ((self.scan_btn, True), (self.identify_btn, target_ok),
                                (self.driver_btn, True), (self.zadig_btn, offer_setup),
                                (self.file_btn, True), (self.sim_btn, self.image),
                                (self.backup_btn, target_ok), (self.verify_btn, target_ok and self.image),
                                (self.write_btn, target_ok and self.image)):
            button.configure(state="normal" if enabled and not self.busy else "disabled")
        self.combo.configure(state="readonly" if self.cables and not self.busy else "disabled")
        self.pcb_combo.configure(state="disabled" if self.busy else "readonly")

    def on_select_revision(self, _event=None):
        if self.pcb_revision.get() == SUPPORTED_PCB_REVISION:
            self.state.set("Classic OSSC 1.8 PCB marking confirmed.")
            self.append(self.state.get())
        else:
            self.state.set("Flash access requires a Classic OSSC marked 1.8.")
        self.update_buttons()

    def set_cables(self, cables, previous=""):
        self.cables = cables
        names = [c.name for c in cables]
        self.combo.configure(values=names)
        selected = previous if previous in names else names[0] if len(names) == 1 else ""
        self.cable_name.set(selected)
        self.on_select_cable()

    def on_select_cable(self, _event=None):
        cable = next((c for c in self.cables if c.name == self.cable_name.get()), None)
        if cable:
            self.target.set(cable.status)
        else:
            self.target.set("Select a cable" if self.cables else "No target selected")
        self.update_buttons()

    def choose_image(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open an OSSC 1.8 firmware image or backup",
                                          filetypes=[("OSSC images and backups", "*.bin *.img *.jic *.dump *.osscbak"),
                                                     ("OSSC SD firmware", "*.bin *.img"), ("JTAG image", "*.jic"),
                                                     ("Flash backup", "*.dump *.osscbak"), ("All files", "*")])
        if path:
            try:
                self.image = open_image(Path(path))
            except (OSError, Problem) as exc:
                self.image = None
                self.file_title.set("File rejected")
                self.file_detail.set("Select a valid OSSC firmware image or backup")
                self.append(str(exc))
                messagebox.showerror("Invalid image", str(exc), parent=self.root)
            else:
                self.file_title.set(self.image.path.name)
                self.file_detail.set(self.image.description)
                self.append(f"File: {self.image.path} | {self.image.description} | SHA-256 {self.image.digest}")
            self.update_buttons()

    def start(self, mode, func, message):
        if self.busy:
            return
        self.busy = True
        self.status_label.configure(fg=INK)
        self.append(message)
        self.update_buttons()
        self.show_progress(message, None)

        def worker():
            def log(line):
                self.events.put(("log", line))

            def progress(stage, percent):
                self.events.put(("progress", (stage, percent)))

            try:
                result = func(log, progress)
            except Exception as exc:
                self.events.put(("error", (mode, str(exc))))
            else:
                self.events.put(("done", (mode, result)))

        threading.Thread(target=worker, daemon=False).start()

    def show_progress(self, stage, percent):
        if percent is None:
            self.state.set(stage)
            if str(self.progress["mode"]) != "indeterminate":
                self.progress.configure(mode="indeterminate", value=0)
            self.progress.start(14)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=percent)
            self.state.set(f"{stage} · {int(percent)} %")

    def detect(self):
        previous = self.cable_name.get()
        self.set_cables([])
        self.start("scan", lambda log, _: (scan(self.tools, log), previous), "Checking USB cables and JTAG targets…")

    def identify_flash(self):
        name = self.cable_name.get()
        revision = self.pcb_revision.get()
        self.start("identify", lambda log, _: operate("identify", self.tools, name, None, None, log,
                                                      pcb_revision=revision),
                   "Reading the JEDEC ID and status register. Video output may pause…")

    def action(self, mode):
        name = self.cable_name.get()
        destination = None
        image = self.image
        if mode == "simulate":
            self.start(mode, lambda log, _: operate(mode, self.tools, "", image, None, log), "Running the offline simulation…")
            return
        revision = self.pcb_revision.get()
        if mode == "backup":
            path = filedialog.asksaveasfilename(parent=self.root, title="Create a new flash backup",
                                                defaultextension=".dump", filetypes=[("OSSC flash dump", "*.dump")],
                                                initialfile=datetime.now().strftime("OSSC-1.8-%Y%m%d-%H%M%S.dump"))
            if not path:
                return
            destination = Path(path)
            if destination.exists():
                messagebox.showerror("Backup", "Choose a new backup filename.", parent=self.root)
                return
        title = {"backup": "Back up flash", "verify": "Verify flash", "write": "Program flash"}[mode]
        summary = {
            "backup": f"Read the 2 MiB flash twice and save the matched data?\n\nDestination: {destination}",
            "verify": "Compare the selected image or backup with the flash?",
            "write": "Program the selected file and verify the result?",
        }[mode]
        if mode == "write":
            effect = {"sd": "The firmware region will be updated. The remaining flash, including profiles, will be preserved.",
                      "jic": "The JIC image will replace all 2 MiB. Existing profiles and settings may be overwritten.",
                      "dump": "The backup will restore all 2 MiB, including its profiles and settings."}[image.kind]
            summary += f"\n\n{effect}"
        if image and mode != "backup":
            summary += f"\n\nFile: {image.path.name}\n{image.description}"
        summary += f"\nCable · {name}\nTarget · 020F20DD (EP4CE15 family)"
        summary += "\n\nConfirm the board is a classic OSSC 1.8."
        if mode == "write":
            summary += " Confirm the file was made for this board."
        summary += "\nThe JTAG bridge interrupts video. Keep the board powered and the cable connected until completion."
        if messagebox.askyesno(title, summary, default=messagebox.NO, parent=self.root):
            message = {"backup": "Reading and checking the backup…", "verify": "Verifying flash…",
                       "write": "Programming and verifying flash…"}[mode]
            self.start(mode, lambda log, progress: operate(mode, self.tools, name, image, destination, log, progress,
                                                          pcb_revision=revision),
                       message)

    def poll(self):
        for _ in range(160):
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.append(data)
                continue
            if kind == "progress":
                self.show_progress(*data)
                continue
            self.busy = False
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
            mode, result = data
            if kind == "error":
                self.set_cables([])
                self.status_label.configure(fg="#a03426")
                self.state.set("Operation failed. Check the log and scan again.")
                self.append(result)
                if mode in ("driver", "driver_setup"):
                    self.driver_setup_needed = False
                    self.driver_state.set(result)
                else:
                    messagebox.showerror("Operation failed", result, parent=self.root)
            elif mode == "driver":
                self.state.set(self.show_drivers(result))
            elif mode == "driver_setup":
                devices, message = result
                self.set_cables([])
                self.show_drivers(devices)
                self.driver_state.set(message)
                self.state.set(message)
                self.append(message)
            elif mode == "scan":
                cables, previous = result
                self.set_cables(cables, previous)
                if not cables:
                    self.state.set("Windows detects no USB-Blaster. Check the USB port and cable.")
                elif len(cables) == 1 and not cables[0].ready:
                    self.state.set("USB cable detected. Check the driver and JTAG details in the log.")
                elif not self.cable_name.get():
                    self.state.set("Multiple cables detected. Connect one cable and scan again.")
                elif self.pcb_revision.get() != SUPPORTED_PCB_REVISION:
                    self.state.set("JTAG connection confirmed. Select the Classic OSSC 1.8 PCB marking for flash access.")
                else:
                    self.state.set("Connection check complete")
                self.append(self.state.get())
            elif mode == "identify":
                self.status_label.configure(fg=TEAL)
                self.state.set(result.summary)
            else:
                self.status_label.configure(fg=TEAL)
                self.state.set({"simulate": "Offline simulation passed.",
                                "backup": "Backup verified and saved.",
                                "verify": "Flash comparison passed.",
                                "write": "Programming and full readback passed."}[mode])
                self.append(self.state.get())
                if mode != "simulate":
                    self.progress["value"] = 100
                    threading.Thread(target=play_completion_beeps, daemon=True).start()
                    self.append("Power off the OSSC before removing the JTAG cable, then restart the board.")
            self.update_buttons()
        self.root.after(70, self.poll)

    def save_log(self):
        path = filedialog.asksaveasfilename(parent=self.root, title="Save operation log", defaultextension=".txt",
                                            initialfile="OSSC-JTAG-log.txt", filetypes=[("UTF-8 text", "*.txt")])
        if path:
            if Path(path).suffix.lower() not in (".txt", ".log"):
                messagebox.showerror("Log", "Choose a .txt or .log filename.", parent=self.root)
                return
            try:
                Path(path).write_text(self.console.get("1.0", "end-1c"), encoding="utf-8-sig")
            except OSError as exc:
                messagebox.showerror("Log", str(exc), parent=self.root)

    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress", "Wait for the operation to finish before closing.", parent=self.root)
        else:
            self.root.destroy()


if __name__ == "__main__":
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    if os.name == "nt" and getattr(sys, "frozen", False):
        # The external engine must load DLLs from its own folder.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    App(root)
    root.mainloop()
