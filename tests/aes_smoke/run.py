#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small AES 240p smoke bench for a built OSSC update image.

Digital tests exercise production C/RTL. The fast firmware model checks CPU
boot, remote-menu actions and modeled TVP7002/mask registers. Neither models
the analog input or a physical HDMI sink.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
STAGES = (
    ("display_preview", "tools/run_preview_bench.py"),
    ("sync_rtl", "tests/sync_rtl/run_tests.py"),
)


def run_stage(name, script, output, env, extra=()):
    try:
        result = subprocess.run([sys.executable, str(ROOT / script), *extra], cwd=ROOT,
                                env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=300)
        code, log = result.returncode, result.stdout
    except subprocess.TimeoutExpired as exc:
        captured = exc.stdout or b""
        log = (captured.decode(errors="replace") if isinstance(captured, bytes)
               else captured) + "\nTimed out\n"
        code = 124
    (output / (name + ".log")).write_text(log)
    return {"name": name, "passed": code == 0, "exit_code": code}


def navigate(firmware, cache, output):
    sources = list(cache.glob("sources-*/tests/ossc122/fast_session.py"))
    unicorns = list(cache.glob("unicorn/*/unicorn/__init__.py"))
    if not sources or not unicorns:
        raise RuntimeError("The firmware verifier did not prepare its fast engine")
    sys.path.insert(0, str(max(sources, key=lambda p: p.stat().st_mtime).parent))
    sys.path.insert(0, str(max(unicorns, key=lambda p: p.stat().st_mtime).parents[1]))
    # The bundled GUI payload predates the optional meter register. Keep its
    # session runner, but use this checkout's matching peripheral model.
    import fast_session
    model = runpy.run_path(str(ROOT / "tools/neoossc_riscv_bench.pyw"))
    fast_session.firmware_model = lambda: model
    from fast_session import LiveControls, run_fast

    menu, ok, back, up, down = 0x3E4D, 0x3E1D, 0x3EED, 0x3E2D, 0x3ECD

    class Controls(LiveControls):
        def __init__(self):
            super().__init__(self.observe, pace=False)
            self.started = False
            self.visited = []
            self.last_bus = None
            self.last_frame = None
            self.meter_injected = False
            self.meter_view = None
            self.meter_frame = None
            self.tolerance_trace = []
            self.wide_phase = 0
            self.wide_frame = None
            self.status_hidden = False
            self.no_sync_seen = False
            self.input_status = None
            self.signal_loss_card = False

        def observe(self, name, value):
            if name == "display":
                lcd, _ = value
                if not self.visited or self.visited[-1] != lcd:
                    self.visited.append(lcd)

        def poll(self, bus, cycle, remote_ready, log):
            self.last_bus = bus
            tol = bus.chips["TVP7002"].registers.get((0, 0x3D))
            if tol is not None and self.tolerance_trace[-1:] != [tol]:
                self.tolerance_trace.append(tol)
            # Restore a clean wide lock after the deliberately unlocked
            # 264p interval, leaving enough time for both decay steps.
            if self.started and tol == 112:
                bus.scan_status[0] |= 1 << 13
                bus.scan_status[0] &= ~(1 << 14)
            if not self.meter_injected:
                bus.scan_status[0] |= 0x80000000
                bus.scan_meter = 0x84000000 | (255 << 16) | (128 << 8) | 64
                self.meter_injected = True
            if bus.boot_screen_seen and not (bus.pio_output & 2) and bus.osd_lmask == bus.osd_rmask == 0:
                self.no_sync_seen = True
            if (self.meter_view is None and bus.has_guest_osd() and
                    bus.osd_lmask & (1 << 6) and bus.osd_rmask & (1 << 6) and
                    bus.osd_rmask & (1 << 5)):
                def row_text(row, section):
                    start = row * 32 + section * 16
                    return bytes(bus.osd_chars[start:start + 16]).split(b"\0")[0].decode("ascii").strip()
                self.bubble = row_text(7, 0) == "AES WIDE SYNC"
                self.meter_view = {
                    "r_voltage": row_text(3, 0), "r_adc": row_text(3, 1),
                    "g_voltage": row_text(4, 0), "g_adc": row_text(4, 1),
                    "b_voltage": row_text(5, 0), "b_adc": row_text(5, 1),
                    "s_width": row_text(6, 0), "s_lock": row_text(7 if self.bubble else 6, 1),
                    "black_panel": bool(bus.osd_config & (1 << 24)),
                }
                # Render the just-observed OSD register state. The live preview
                # callback may still hold the previous frame at this poll.
                raster = fast_session.rgb_preview((0, 0, 255), (), 0, 0, 0)
                self.meter_frame = model["composite_guest_osd"](raster, bus, 640, 448)
            if (self.meter_view is not None and bus.has_guest_osd() and
                    bus.osd_rmask & (1 << 6) and self.wide_phase < 4):
                start = (7 if self.bubble else 6) * 32 + 16
                sync_label = bytes(bus.osd_chars[start:start + 16]).split(b"\0")[0].decode("ascii").strip()
                if self.wide_phase == 0:
                    bus.scan_status[0] |= 1 << 13
                    self.wide_phase = 1
                elif self.wide_phase == 1 and sync_label == ("ON - Locked" if self.bubble else "AES WIDE SYNC"):
                    raster = fast_session.rgb_preview((0, 0, 255), (), 0, 0, 0)
                    self.wide_frame = model["composite_guest_osd"](raster, bus, 640, 448)
                    bus.scan_status[0] |= 1 << 14
                    self.wide_phase = 2
                elif self.wide_phase == 2 and sync_label == ("ON - Recovered" if self.bubble else "AES WIDE SYNC*"):
                    bus.scan_status[0] &= ~(1 << 13 | 1 << 14)
                    self.wide_phase = 3
                elif self.wide_phase == 3 and sync_label == ("ON - Armed" if self.bubble else "SYNC LOCKED"):
                    self.wide_phase = 4
            if self.meter_view is not None and not bus.has_guest_osd():
                self.status_hidden = True
            if not self.started and bus.boot_screen_seen and self.status_hidden:
                if self.input_status is None:
                    self.input_status = bus.scan_status[:]
                    bus.scan_status[0] &= ~(1 << 12)
                    bus.scan_status[1] = 0
                    return super().poll(bus, cycle, remote_ready, log)
                if not self.signal_loss_card:
                    width = (bus.scan_regs[6] >> 12) & 4095
                    height = (bus.scan_regs[7] >> 20) & 2047
                    if not (bus.pio_output & 2) and (width, height) == (720, 480) and not bus.osd_lmask:
                        self.signal_loss_card = True
                        bus.scan_status[:] = self.input_status
                    return super().poll(bus, cycle, remote_ready, log)
                if not (bus.pio_output & 2):
                    return super().poll(bus, cycle, remote_ready, log)
                self.started = True
                # Home -> AES wide sync -> home -> CRT looks -> LCD BGR.
                route = ([menu, down, ok, down, ok, back, down, down] if
                         firmware.read_bytes()[6:13] in (b"n4syncm", b"n4synct", b"n4syncu") else
                         [menu] + [down] * 5 + [ok, down, ok, back] + [up] * 2)
                for key in route + [ok, ok] + [down] * 6 + [ok]:
                    self.remote.put(key)
            return super().poll(bus, cycle, remote_ready, log)

        def frame(self, ppm, width, height, overlay_pixels):
            super().frame(ppm, width, height, overlay_pixels)
            self.last_frame = ppm

    controls = Controls()
    session = output / "navigation"
    session.mkdir(exist_ok=True)
    performance = run_fast(firmware, controls, session, frames=1000)
    bus = controls.last_bus
    register = bus.chips["TVP7002"].registers.get((0, 0x3D))
    words = list(bus.shadow_mask_ram[:3])
    actions = {
        "aes_wide_sync": any(lcd[0].strip() in ("<AES wide sync>", "AES wide sync") and
                             lcd[1].strip() == "Done" for lcd in controls.visited),
        "lcd_bgr": any(lcd[0].strip() == "<LCD BGR>" and
                       lcd[1].strip() == "Done" for lcd in controls.visited),
    }
    checks = {
        "menu_visible": performance["menu_visible"],
        "menu_actions": all(actions.values()),
        "english_lcd": all(row.isascii() for lcd in controls.visited for row in lcd),
        "wide_tolerance_register": register == 96,
        "wide_recovery_enabled": bool(bus.pio_output & (1 << 11)),
        "bgr_mask_words": words == [0x10C, 0x20C, 0x40C],
        "mask_enabled": bool(bus.scan_regs[11] & 0x8000),
        "meter_estimate": controls.meter_view is not None and
                          [controls.meter_view[key] for key in
                           ("r_voltage", "g_voltage", "b_voltage")] ==
                          ["R : ~698 mVpp", "G : ~351 mVpp", "B : ~175 mVpp"],
        "meter_adc_and_edge": controls.meter_view is not None and
                              [controls.meter_view[key] for key in
                               ("r_adc", "g_adc", "b_adc")] ==
                              ["ADC 255!", "ADC 128", "ADC 064"],
        "sync_label_and_width": controls.meter_view is not None and
                                controls.meter_view["s_width"] == "S : 4.63 us" and
                                controls.meter_view["s_lock"] == ("ON - Armed" if controls.bubble else "SYNC LOCKED"),
        "sync_black_panel": controls.meter_view is not None and controls.meter_view["black_panel"],
        "wide_status_only_when_locked": controls.wide_phase == 4,
        "startup_status_osd_hidden": controls.no_sync_seen,
        "signal_loss_returns_to_card": controls.signal_loss_card,
        "signal_reacquired_after_loss": controls.started,
        "meter_temporary": controls.status_hidden,
    }
    if b"n4sync" in firmware.read_bytes()[:16]:
        checks["adaptive_ramp_and_decay"] = controls.tolerance_trace[-5:] == [96, 104, 112, 104, 96]
    if controls.last_frame is not None:
        (session / "last_preview.ppm").write_bytes(controls.last_frame)
    if controls.meter_frame is not None:
        (session / "meter_preview.ppm").write_bytes(controls.meter_frame)
    if controls.wide_frame is not None:
        (session / "wide_preview.ppm").write_bytes(controls.wide_frame)
    result = {"tolerance_trace": controls.tolerance_trace, "checks": checks, "actions": actions, "tvp7002_register_3d": register,
              "bgr_mask_words": words, "lcd_final": performance["lcd"],
              "meter_view": controls.meter_view,
              "meter_status_hidden": controls.status_hidden,
              "sync_no_signal_seen": controls.no_sync_seen,
              "frames": performance["frames"],
              "preview": "navigation/last_preview.ppm",
              "meter_preview": "navigation/meter_preview.ppm"}
    if controls.wide_frame is not None:
        result["wide_preview"] = "navigation/wide_preview.ppm"
    (session / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path, help="Complete NeoOSSC OSSC update BIN")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, help="Reusable NeoOSSC emulator cache")
    args = parser.parse_args()
    firmware = args.firmware.resolve()
    output = args.output.resolve()
    cache = (args.cache or output / "cache").resolve()
    output.mkdir(parents=True, exist_ok=True)
    if not firmware.is_file():
        parser.error(f"Firmware image missing: {firmware}")
    environment = os.environ.copy()
    report = {"schema": 1, "firmware_sha256": hashlib.sha256(firmware.read_bytes()).hexdigest(),
              "scope": "Host C and digital RTL; CPU and modeled peripherals; no analog/HDMI hardware",
              "stages": []}
    for name, script in STAGES:
        extra = ("--output", str(output / "display_preview.png")) if name == "display_preview" else ()
        stage = run_stage(name, script, output, environment, extra)
        report["stages"].append(stage)
        print(("PASS " if stage["passed"] else "FAIL ") + name, flush=True)
    previews = [output / name for name in ("display_preview.png", "menu_preview.png",
                                         "color_preview.png")]
    report["display_preview"] = {
        "passed": all(path.is_file() and path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
                      for path in previews),
        "paths": [str(path) for path in previews],
        "bytes": [path.stat().st_size if path.is_file() else 0 for path in previews],
    }
    cache.mkdir(parents=True, exist_ok=True)
    before = set(cache.glob("diagnostics-firmware/*/diagnostic.json"))
    command = [sys.executable, str(ROOT / "NeoOSSC_Windows11.pyw"),
               "--verifier-rom", str(firmware), "--cache", str(cache)]
    with (output / "firmware_boot.log").open("w") as log:
        try:
            boot = subprocess.run(command, cwd=ROOT, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=180)
            boot_code = boot.returncode
        except subprocess.TimeoutExpired:
            log.write("Firmware verifier timed out after 180 seconds\n")
            boot_code = 124
    diagnostics = set(cache.glob("diagnostics-firmware/*/diagnostic.json")) - before
    diagnostic = json.loads(next(iter(diagnostics)).read_text()) if len(diagnostics) == 1 else {}
    report["boot"] = {"passed": boot_code == 0 and
                      diagnostic.get("status") == "pass" and
                      diagnostic.get("image", {}).get("suffix") in ("n3aesw", "n4sync", "n4syncp", "n4syncr", "n4syncw", "n4syncx", "n4syncm", "n4synct", "n4syncu"),
                      "exit_code": boot_code,
                      "diagnostic": str(next(iter(diagnostics))) if len(diagnostics) == 1 else None}
    print(("PASS " if report["boot"]["passed"] else "FAIL ") + "firmware_boot", flush=True)
    if report["boot"]["passed"]:
        try:
            report["navigation"] = navigate(firmware, cache, output)
        except (OSError, RuntimeError, ValueError, ImportError) as exc:
            report["navigation"] = {"checks": {"navigation": False}, "error": str(exc)}
    report["all_passed"] = (all(stage["passed"] for stage in report["stages"])
                            and report["display_preview"]["passed"]
                            and report["boot"]["passed"]
                            and all(report.get("navigation", {}).get("checks", {}).values()))
    report["flash_release_allowed"] = False
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(("PASS" if report["all_passed"] else "FAIL") + " AES 240p smoke bench", flush=True)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
