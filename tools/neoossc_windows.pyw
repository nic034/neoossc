"""Launch the OSSC 1.22-aud RTL bench from the Windows desktop."""

from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

ROOT = Path(__file__).resolve().parents[1]


def launch_settings(window):
    panel = ttk.Frame(window, padding=(12, 12, 12, 4))
    panel.pack(fill="x")
    panel.columnconfigure(1, weight=1)
    fields = (tk.StringVar(), tk.StringVar(), tk.StringVar(value=os.environ.get("NEOOSSC_MSYS2_ROOT", "C:/msys64")))

    def browse(field, firmware):
        if firmware:
            path = filedialog.askopenfilename(parent=window, filetypes=[("OSSC 1.22-aud", "*.bin *.jic"), ("Tous les fichiers", "*")])
        else:
            path = filedialog.askdirectory(parent=window)
        if path:
            field.set(path)

    for row, (label, field) in enumerate(zip(("Sources OSSC v1.22", "Firmware officiel", "Dossier MSYS2"), fields)):
        if row == 2 and os.name != "nt":
            break
        ttk.Label(panel, text=label).grid(row=row, column=0, padx=(0, 10), pady=4, sticky="w")
        ttk.Entry(panel, width=48, textvariable=field).grid(row=row, column=1, sticky="ew")
        ttk.Button(panel, text="Choisir la ROM" if row == 1 else "Parcourir",
                   command=lambda f=field, b=row == 1: browse(f, b)).grid(row=row, column=2, padx=(8, 0))

    def start():
        upstream, firmware, msys2 = (Path(field.get().strip()).expanduser() for field in fields)
        if not (upstream / "ip/ibex_qsys/ibex_hw.tcl").is_file():
            messagebox.showerror("Sources OSSC", "Sélectionnez le dépôt v1.22 avec ses sous-modules Git.", parent=window)
            return
        if firmware.suffix.lower() not in (".bin", ".jic") or not firmware.is_file():
            messagebox.showerror("Firmware OSSC", "Sélectionnez l’image officielle 1.22-aud BIN ou JIC.", parent=window)
            return
        if os.name == "nt":
            required = ("ucrt64/bin/verilator", "ucrt64/bin/g++.exe", "usr/bin/perl.exe",
                        "usr/bin/make.exe", "usr/bin/git.exe")
            missing = [part for part in required if not (msys2 / part).is_file()]
            if missing:
                messagebox.showerror("MSYS2 UCRT64", "Composants introuvables\n" + "\n".join(missing), parent=window)
                return
            msys2 = msys2.resolve()
            os.environ["NEOOSSC_MSYS2_ROOT"] = str(msys2)
            os.environ["MSYSTEM"] = "UCRT64"
            os.environ["PATH"] = os.pathsep.join((str(msys2 / "ucrt64/bin"), str(msys2 / "usr/bin"), os.environ.get("PATH", "")))
        elif not os.environ.get("VERILATOR") and not shutil.which("verilator"):
            messagebox.showerror("Verilator", "Installez Verilator ou renseignez la variable VERILATOR.", parent=window)
            return
        return upstream.resolve(), firmware.resolve()

    return start


def main():
    if sys.version_info < (3, 11):
        raise RuntimeError("Python 3.11 ou plus récent est nécessaire.")
    sys.path.insert(0, str(ROOT / "tests/ossc122"))
    from live_menu import SessionPanel
    from run_cosim import run

    window = tk.Tk()
    window.title("NeoOSSC · OSSC 1.22-aud")
    window.geometry("1010x670")
    settings = launch_settings(window)

    def make_runner():
        selection = settings()
        if selection is None:
            return None
        reports = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "NeoOSSC" / "sessions"
        try:
            reports.mkdir(parents=True, exist_ok=True)
            label = datetime.now().strftime("%Y-%m-%d_")
            with tempfile.NamedTemporaryFile(dir=reports, prefix=label, suffix=".session") as marker:
                output = Path(marker.name).with_suffix("")
        except OSError as exc:
            messagebox.showerror("Rapport de session", str(exc), parent=window)
            return None
        return lambda controls: run(*selection, output, 0, "av1", 1, live=controls)

    panel = SessionPanel(window, make_runner)
    window.mainloop()
    return panel.result


if __name__ == "__main__":
    raise SystemExit(main())
