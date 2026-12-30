#!/usr/bin/env python3
"""Boot NeoOSSC, drive Diagnostics and scan the synthesized OSD raster with ZBar."""

import argparse
import ctypes as C
from ctypes.util import find_library
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops
from fast_session import LiveControls, run_fast

HERE = Path(__file__).resolve().parent
IP = HERE.parents[1] / "ip/osd_generator"
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from analyze_sync_qr import decode

MENU, OK, BACK, UP, RIGHT = 0x3E4D, 0x3E1D, 0x3EED, 0x3E2D, 0x3E6D
ACTIVE, WIDE_LOCK, VIDEO_INPUT, TILES = 1 << 12, 1 << 13, 1 << 1, 1 << 25

class Controls(LiveControls):
    def __init__(self, mode, evidence):
        super().__init__(lambda *_: None, pace=False)
        self.mode = mode
        self.evidence = evidence
        self.started = self.cancelled = self.cancel_requested = self.sent_exit = False
        self.capture_pass = 0
        self.status = None
        self.modern = False
        self.seconds = []
        self.report = None
        self.video_restart = False
        self.injected = None
        self.exit_after = None
        self.baseline = None
        self.entered_signal_check = False
        self.qr_pages = {}
        self.next_qr_key = None

    def dump(self, bus, label, rows, columns=16):
        grid = [bytes(bus.osd_chars[row*32:row*32+columns]) for row in range(rows)]
        (self.evidence / f"{label}.chars").write_text(
            "\n".join(" ".join(map(str, row)) for row in grid) + "\n")
        dims = ((bus.scan_regs[6] >> 12) & 4095, (bus.scan_regs[7] >> 20) & 2047)
        return grid, dict(config=bus.osd_config, dimensions=dims, rows=rows)

    def poll(self, bus, cycle, remote_ready, log):
        # The boot model has no hotplug, so QR opening must skip DDC and
        # report an unavailable EDID without reading unknown IT6613 defaults.
        row1, row2 = (text.strip() for text in bus.lcd.lines())
        tiles = bool(bus.osd_config & TILES)
        if not cycle and self.mode == "no-sync":
            bus.scan_status[0] = 0
            bus.scan_status[1] = 0
        source_ready = row2 == "NO SYNC" if self.mode == "no-sync" else (
            bus.pio_output & VIDEO_INPUT and row2.endswith("Hz")
        )
        if not self.started and bus.boot_screen_seen and source_ready:
            if self.mode != "no-sync":
                bus.scan_status[0] |= WIDE_LOCK
            self.started = True
            for key in MENU, UP, OK:
                self.remote.put(key)
        if self.started and not self.entered_signal_check and row1 == "Signal Check":
            self.entered_signal_check = True
            self.remote.put(OK)

        match = re.fullmatch(r"Capturing ([1-5])s", row2)
        if row1 == "Reproduce issue" and match:
            seconds = int(match[1])
            if not self.seconds or self.seconds[-1] != seconds:
                self.seconds.append(seconds)
            if seconds == 5 and self.baseline is None:
                self.baseline = bus.scan_status[:2]
                _, self.countdown_osd = self.dump(bus, "countdown", 2)
            if self.mode == "cancel" and seconds == 4 and not self.cancel_requested:
                self.cancel_requested = True
                self.remote.put(BACK)
            if self.mode in ("loss", "recovery") and seconds == 3 and self.injected is None:
                bus.scan_status[:2] = [263, 0x6ea11]
                self.injected = bus.scan_status[:2]
        if self.injected is not None and not bus.pio_output & VIDEO_INPUT and not self.video_restart:
            self.video_restart = True
            if self.mode == "recovery":
                bus.scan_status[:2] = self.baseline

        if self.modern and self.status is None and row2 == "OK QR   > RETEST":
            assert not tiles and bus.osd_lmask == bus.osd_rmask == (1 << 21)-1
            self.status = row1
            expected = {"loss": "SYNC LOSS", "recovery": "SYNC LOSS",
                        "steady": "STABLE", "no-sync": "NO SIGNAL"}
            assert self.status == expected[self.mode], (self.mode, self.status)
            raw = bytes(bus.osd_chars[3*32+16:4*32])
            assert (b'!' in raw) == (self.mode != "steady"), raw
            lock = bytes(bus.osd_chars[10*32+16:11*32])
            if self.mode == "loss": assert b"No lock" in lock and b"!" in lock, lock
            if self.mode == "recovery": assert b"Reacquired" in lock and b"!" in lock, lock
            if self.mode == "steady": assert b"Locked" in lock and b"\x03\x03" in lock, lock
            (self.evidence / "status.chars").write_text(
                " ".join(map(str, bus.osd_chars[:21*32]))+" "+str(bus.osd_colors))
            (self.evidence / "config").write_text(str(bus.osd_config))
            self.remote.put(OK)
        restored = (row1 in ("Diagnostics", "Signal Check") and
                    row2 == ("5s test >" if self.modern else "OK to capture") and not tiles)
        if self.mode == "cancel":
            assert not tiles, "QR opened after cancelling"
            if self.cancel_requested and restored:
                self.cancelled = True
                self.stop.set()
        if self.report is None and tiles and (row1.startswith("N3-") or self.qr_pages):
            assert bus.osd_lmask == (1 << 25) - 1
            assert bus.osd_rmask == (1 << 23) - 1
            page_match = re.search(r"([1-5])/5$", row2)
            if not page_match:
                # ST7032 writes each LCD row separately; the first row can
                # already show N3 while the second still shows the status.
                return super().poll(bus, cycle, remote_ready, log)
            page = int(page_match[1])
            if page == 5:
                assert row2 == "5/5", "The final LCD line must clear the prior page"
            if page not in self.qr_pages:
                self.qr_pages[page] = row1 + row2.rpartition(" ")[0]
                if page < 5:
                    # The prior OK may still be the last sampled press after
                    # a long QR computation. Allow a release poll before RIGHT.
                    self.next_qr_key = cycle + 3_000_000
                else:
                    token = "".join(self.qr_pages[n] for n in range(1, 6))
                    assert re.fullmatch(r"N3-[A-Z2-7]{119}", token), token
                    grid, display = self.dump(bus, "qr", 25, 32)
                    assert all(cell <= 15 for row in grid[:23] for cell in row)
                    assert grid[23][:16].rstrip(b"\0") == b"Scan with phone"
                    assert grid[24][:16].rstrip(b"\0") == b"LCD < > pages"
                    self.report = dict(token=token, baseline=self.baseline, injection=self.injected,
                                       countdown=self.seconds, countdown_osd=self.countdown_osd,
                                       finished_input=bool(bus.pio_output & VIDEO_INPUT), **display)
                    self.exit_after = cycle + 4_500_000
        if self.next_qr_key and cycle >= self.next_qr_key and remote_ready:
            self.next_qr_key = None
            self.remote.put(RIGHT)
        if self.report and not self.sent_exit and cycle >= self.exit_after:
            self.sent_exit = True
            self.remote.put(BACK)
        if self.sent_exit and restored:
            self.report["back_returns_to_diagnostics"] = True
            self.stop.set()
        return super().poll(bus, cycle, remote_ready, log)


def get_api(lib, name, args, result):
    fn = getattr(lib, name)
    fn.argtypes = args
    fn.restype = result
    return fn


def scan(img):
    lib = C.CDLL(find_library("zbar") or "libzbar.so.0")
    void = C.c_void_p
    new_scanner = get_api(lib, "zbar_image_scanner_create", [], void)
    new_image = get_api(lib, "zbar_image_create", [], void)
    destroy_scanner = get_api(lib, "zbar_image_scanner_destroy", [void], None)
    destroy_image = get_api(lib, "zbar_image_destroy", [void], None)
    fmt = get_api(lib, "zbar_image_set_format", [void, C.c_ulong], None)
    size = get_api(lib, "zbar_image_set_size", [void, C.c_uint, C.c_uint], None)
    set_data = get_api(lib, "zbar_image_set_data", [void, void, C.c_ulong, void], None)
    scan_image = get_api(lib, "zbar_scan_image", [void, void], C.c_int)
    first = get_api(lib, "zbar_image_first_symbol", [void], void)
    symbol_data = get_api(lib, "zbar_symbol_get_data", [void], C.c_char_p)
    scanner, image = new_scanner(), new_image()
    pixels = C.create_string_buffer(img.convert("L").tobytes())
    try:
        fmt(image, int.from_bytes(b"Y800", "little"))
        size(image, *img.size)
        set_data(image, pixels, img.width * img.height, None)
        assert scan_image(scanner, image) == 1, "The OSD QR code could not be decoded"
        return symbol_data(first(image)).decode("ascii")
    finally:
        destroy_image(image)
        destroy_scanner(scanner)


def render(build, out, mode, name, spec, cfg_override=None):
    pgm = build / f"single-{mode}-{name}.pgm"
    config = spec["config"] if cfg_override is None else cfg_override
    args = [str(build / "single-qr-obj/Vosd_generator_top"),
            str(out / ("single-" + mode) / f"{name}.chars"),
            str(pgm), str(config), *map(str, spec["dimensions"]), str(spec["rows"]),
            f"+neoossc_osd_font={build / 'font.mem'}"]
    if name == "qr":
        args.append(str((1 << 25) - 1))
    subprocess.run(args, check=True)
    with Image.open(pgm) as raster:
        return raster.copy()


def build_osd(build):
    records = (IP / "bin/char_rom.hex").read_text(encoding="ascii").splitlines()
    (build / "font.mem").write_text("".join(row[9:-2] + "\n" for row in records[:-1]))
    subprocess.run(shlex.split(os.environ.get("VERILATOR", "verilator")) + [
        "--cc", "--exe", "--build", "-j", "2", "-Wno-fatal",
        "--top-module", "osd_generator_top", "--Mdir", str(build / "single-qr-obj"),
        str(IP / "osd_generator_top.sv"), str(HERE / "osd_memory.sv"),
        str(HERE / "diagnostic_osd.cpp")], check=True)


def check(guest, out, build):
    build_osd(build)
    summary = {}
    for mode in ("loss", "recovery", "steady", "no-sync", "cancel"):
        evidence = out / ("single-" + mode)
        evidence.mkdir(exist_ok=True)
        controls = Controls(mode, evidence)
        controls.modern = guest.read_bytes()[6:13] in (b"n4syncm", b"n4synct", b"n4syncu", b"n4syncv")
        performance = run_fast(guest, controls, evidence, frames=1600)
        if mode == "cancel":
            assert controls.cancelled, performance
            summary[mode] = {"returned_to_menu": True, "countdown": controls.seconds}
            continue
        assert controls.report and controls.report["back_returns_to_diagnostics"], performance
        assert controls.seconds == [5, 4, 3, 2, 1], controls.seconds
        if mode in ("loss", "no-sync"):
            assert controls.report["dimensions"] == (720, 480), controls.report
            assert not controls.report["finished_input"]
        else:
            assert controls.report["finished_input"], controls.report
        if mode in ("loss", "recovery"):
            assert controls.video_restart and controls.injected is not None
        if controls.modern:
            assert controls.status
            controls.report["status"]=controls.status
        summary[mode] = controls.report
    (out / "diagnostics.json").write_text(json.dumps(summary, indent=2) + "\n")
    for mode, spec in summary.items():
        if mode == "cancel":
            continue
        image = render(build, out, mode, "qr", spec)
        token = scan(image)
        assert token == spec["token"]
        report = decode(token)
        assert not report["sink_edid"]["valid"], "No-sink DDC fixture must fail the EDID read"
        (out / ("single-" + mode) / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        sample, stable = report["sample"], report["stable_reference"]
        lost = report["loss_recorded"]
        assert lost == (mode in ("loss", "recovery"))
        assert (stable is not None) == (mode != "no-sync")
        assert sample["valid"] == (mode == "steady")
        if stable:
            status, timing = spec["baseline"]
            assert stable["lines"] == (status & 2047)
            assert stable["field_ticks"] == (timing & 0xfffff)
            assert stable["hsync_ticks"] == timing >> 20
        if lost:
            status, timing = spec["injection"]
            assert sample["lines"] == (status & 2047)
            assert sample["field_ticks"] == (timing & 0xfffff)
            assert sample["hsync_ticks"] == timing >> 20
        print(mode, token, "loss", lost, "latest", sample, "stable", stable)
        if mode == "loss":
            # The captions must use the original glyphs even while tile mode is on.
            normal = render(build, out, mode, "qr", spec, spec["config"] & ~(1 << 25))
            y_scale = 1 << ((spec["config"] >> 13) & 3)
            y_offset = (spec["config"] >> 8) & 7
            y_start = 8 * (y_offset + 23) * y_scale
            x_scale = 1 << ((spec["config"] >> 11) & 3)
            x_offset = (spec["config"] >> 5) & 7
            # Compare the caption on the left section only. The right border
            # deliberately moves when the QR's two sections are joined.
            box = (0, y_start, 8 * (x_offset + 16) * x_scale,
                   y_start + 16 * y_scale)
            white_only = lambda raster: raster.crop(box).point(lambda value: 255 if value == 255 else 0)
            assert white_only(image).getbbox()
            assert ImageChops.difference(white_only(image), white_only(normal)).getbbox() is None
            image.save(out / "NeoOSSC-Diagnostics-one-QR.png")
            render(build, out, mode, "countdown", spec["countdown_osd"]).save(out / "NeoOSSC-Diagnostics-countdown.png")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        check(args.firmware.resolve(), args.output.resolve(), Path(work))
