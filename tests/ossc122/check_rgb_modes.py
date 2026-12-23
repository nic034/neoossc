#!/usr/bin/env python3
"""Exercise the v1.22 update/restore layout and RGBS mode changes in the CPU bench."""

import argparse
import json
from pathlib import Path
import runpy
import subprocess
import sys

import fast_session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ossc-jtag"))
from images_flash import SIZE, open_image, sha

MODEL = runpy.run_path(str(ROOT / "tools/neoossc_riscv_bench.pyw"))
fast_session.firmware_model = lambda: MODEL
KEY_AV1 = 0x3E29
KEY_MENU, KEY_DOWN, KEY_UP, KEY_OK = 0x3E4D, 0x3ECD, 0x3E2D, 0x3E1D
STOCK_LCD = ("OSSC fw. 1.22", "2014-2026  marqs")
LAB_LCD = ("OSSC fw. 1.22n3a", "2014-2026  marqs")
PROFILES = 0x100000


def update_primary(flash, image):
    # Model the completed v1.22 primary update after container validation.
    assert image.kind == "sd" and image.version.startswith("1.22-")
    padded = image.program_data
    assert 0 < len(padded) <= 0x80000 and len(image.raw) % 4 == 0
    return padded + flash[len(padded):]


class Controls(fast_session.LiveControls):
    def __init__(self, boot_lcd, taps, signal):
        super().__init__(self.observe, pace=False)
        self.boot_lcd = boot_lcd
        self.taps = taps
        self.signal = signal
        self.screens = []
        self.started = False

    def observe(self, name, value):
        if name == "display":
            screen = tuple(row.strip() for row in value[0])
            if not self.screens or self.screens[-1] != screen:
                self.screens.append(screen)

    def poll(self, bus, cycle, remote_ready, log):
        if cycle == 0:
            lines, interlaced, field_rate = self.signal
            width_clocks = bus.scan_status[1] & ~0xfffff
            bus.scan_status[:] = [lines | (int(interlaced) << 11) | (1 << 12),
                                  width_clocks | round(27000000 / field_rate), 0]
        if not self.started and tuple(row.strip() for row in bus.lcd.lines()) == self.boot_lcd:
            self.started = True
            bus.boot_screen_seen = True
            for key in self.taps:
                self.remote.put_nowait(key)
        return super().poll(bus, cycle, remote_ready, log)

def boot(path, physical, target, label, directory, signal, *, taps=()):
    _, meta = MODEL["inspect_ossc122_cpu_image"](path.read_bytes(), allow_custom_update=True)
    controls = Controls(target, taps, signal)
    cpu = MODEL["Ossc122CPU"](physical, meta, timer_scale=MODEL["FW122_GUI_TIMER_SCALE"])
    result_dir = directory / label
    result_dir.mkdir()
    fast_session.run_fast(path, controls, result_dir, frames=210, cpu_image=cpu)
    assert controls.started and cpu.bus.flash_status == 0x5c, label
    scan = cpu.bus.scan_regs
    transmitter = cpu.bus.chips["IT6613"].registers
    return {
        "boot": controls.boot_lcd,
        "external_video": bool(cpu.bus.pio_output & 2),
        "wide_flags": cpu.bus.pio_output & ((1 << 11) | (3 << 16)),
        "screen": controls.screens[-1],
        "source": signal,
        "active_output": [(scan[6] >> 12) & 4095, (scan[7] >> 20) & 2047],
        "output_interlaced": bool(scan[7] >> 31),
        "output_timing_registers": scan[6:9],
        "scaler_registers": scan[3:15],
        "transmitter_clock_control": transmitter.get((0, 0x59)),
        "avi_infoframe": [transmitter.get((1, index)) for index in range(0x58, 0x5d)],
        "flash_status": cpu.bus.flash_status,
        "empty_secondary_rejected": any((label, "Failed (-1)") in controls.screens for label in ("<Launch 2nd FW >", "Boot 2nd image")),
    }


def run_video_bridge(directory, cases):
    from run_cosim import verilator_command

    here = Path(__file__).resolve().parent
    rtl = ROOT / "rtl"
    object_dir = directory / "rtl-obj"
    paths = [rtl / name for name in ("tvp7002_frontend.v", "scanconverter.v", "linebuf_top.v",
                                    "linebuf.v", "videogen.v", "neogeo_pixel.v")]
    paths.extend([ROOT / "tests/video_rtl/lpm_mult_model.sv",
                  ROOT / "tests/video_integrated_rtl/altsyncram_linebuf_behavior.sv",
                  here / "hdl_util_hdmi/tmds_channel.sv", here / "video_bridge.sv", here / "video_bridge.cpp"])
    with (directory / "rtl-build.log").open("w") as log:
        subprocess.run([*verilator_command(), "--cc", "--exe", "--build", "-j", "4", "-Wno-fatal",
                        "--top-module", "video_bridge", "--Mdir", str(object_dir), f"-I{rtl}",
                        *map(str, paths)], stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
    executable = next(object_dir.glob("Vvideo_bridge.exe"), object_dir / "Vvideo_bridge")
    for label, case in cases.items():
        candidate = case["candidate"]
        if not candidate["external_video"]:
            continue
        config = directory / f"{label}-bridge.txt"
        lines, interlaced, frequency = candidate["source"]
        config.write_text(f"{lines} {int(interlaced)} {frequency}\n" +
                          " ".join(map(str, candidate["scaler_registers"])) + "\n")
        preview = directory / f"{label}-bridge.ppm"
        result = subprocess.run([str(executable), str(config), str(preview)], check=True,
                                stdout=subprocess.PIPE, text=True, timeout=60)
        case["video_bridge"] = dict(item.split("=", 1) for item in result.stdout.split())
        case["video_bridge"]["parallel_preview"] = preview.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("official", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--backup", type=Path, help="Use the tail of a verified PCB 1.8 backup")
    parser.add_argument("--rtl", action="store_true", help="Drive the production video RTL and reference TMDS encoder")
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    baseline = open_image(args.backup).raw if args.backup else b"\xff" * SIZE
    official = open_image(args.official)
    candidate = open_image(args.candidate)
    signature = "Nic034 / Delta I" if candidate.version.endswith(("n4sync", "n4syncp", "n4syncr", "n4syncw", "n4syncx", "n4syncm", "n4synct", "n4syncu")) else LAB_LCD[1]
    expected_lcd = ("OSSC fw. " + candidate.version.replace("-", ""))[:16], signature
    original = update_primary(baseline, official)
    updated = update_primary(original, candidate)
    restored = update_primary(updated, official)
    assert original == restored
    assert updated[PROFILES:] == original[PROFILES:]
    cases = (
        ("neogeo", (264, False, 59.59), (640, 448), "264-p"),
        ("neogeo-mame", (264, False, 6_000_000 / (384 * 264)), (640, 448), "264-p"),
        ("pal-progressive", (312, False, 50), (720, 576), "312-p"),
        ("525i", (525, True, 59.94), (720, 480), "525-i"),
        ("625i", (625, True, 50), (720, 576), "625-i"),
    )
    results = {}
    for label, signal, output, lcd in cases:
        stock = boot(args.official, original, STOCK_LCD, "official-" + label, args.output, signal,
                     taps=(KEY_AV1,))
        lab = boot(args.candidate, updated, expected_lcd, "candidate-" + label, args.output, signal)
        assert stock["screen"][0].endswith(lcd), stock
        if signal[1] and candidate.version.endswith(("n4sync", "n4syncp", "n4syncr", "n4syncw", "n4syncx", "n4syncm", "n4synct", "n4syncu")):
            assert lab["screen"][1] == "Progressive only" and not lab["external_video"], lab
            results[label] = {"official": stock, "candidate": lab}
            continue
        assert lab["screen"][0].endswith(lcd) and lab["external_video"], lab
        assert lab["active_output"] == list(output) and not lab["output_interlaced"], lab
        if not label.startswith("neogeo"):
            for field in ("output_timing_registers", "transmitter_clock_control", "avi_infoframe"):
                assert stock[field] == lab[field], (label, field, stock[field], lab[field])
        results[label] = {"official": stock, "candidate": lab}
    if candidate.version.endswith(("n4sync", "n4syncp", "n4syncr", "n4syncw", "n4syncx", "n4syncm", "n4synct", "n4syncu")):
        # MAME cps1.h and cps2.cpp: 8 MHz, 512 clocks x 262 lines.
        # Use the actual remote path, not injected profile fields.
        sync_menu = ((KEY_MENU, KEY_DOWN, KEY_OK) if candidate.version.endswith(("n4syncm", "n4synct", "n4syncu"))
                     else (KEY_MENU, KEY_UP, KEY_UP, KEY_OK))
        for label, signal, keys, flags in (
            ("arcade-cps2", (262, False, 8e6 / (512 * 262)), (KEY_DOWN,)*2 + (KEY_OK,), 0),
            ("aes-pal-slow", (312, False, 6e6 / (384 * 312)),
             (KEY_DOWN,)*3 + (KEY_OK, KEY_DOWN, 0x3E6D), (1 << 11) | (3 << 16)),
        ):
            lab = boot(args.candidate, updated, expected_lcd, label, args.output, signal,
                       taps=sync_menu + keys)
            assert lab["external_video"] and lab["wide_flags"] == flags, lab
            assert lab["active_output"] == [720, 480 if signal[0] == 262 else 576], lab
            results[label] = {"candidate": lab}
    recovered = boot(args.official, restored, STOCK_LCD, "restored-525i", args.output,
                     results["525i"]["official"]["source"], taps=(KEY_AV1,))
    assert recovered == results["525i"]["official"], recovered
    if all(byte == 0xff for byte in updated[0x80000:PROFILES]):
        empty_secondary = boot(args.candidate, updated, expected_lcd, "empty-secondary", args.output, cases[0][1],
                               taps=((KEY_MENU,) + (KEY_UP,)*(3 if candidate.version.endswith(("n4synct", "n4syncu")) else 2)
                                     + (KEY_OK, KEY_UP, KEY_OK, KEY_DOWN, KEY_OK)
                                     if candidate.version.endswith(("n4syncm", "n4synct", "n4syncu")) else
                                     (KEY_MENU, KEY_DOWN, KEY_OK, KEY_DOWN, KEY_OK, KEY_UP, KEY_OK)))
        assert empty_secondary["empty_secondary_rejected"], empty_secondary
    else:
        empty_secondary = None
    if args.rtl:
        run_video_bridge(args.output, results)
    report = {
        "scope": "RISC-V execution, modeled peripherals and completed primary slot copy in memory",
        "digital_video_rtl_checked": args.rtl,
        "candidate_sha256": sha(args.candidate.read_bytes()),
        "official_sha256": sha(args.official.read_bytes()),
        "booted_restored_official": True,
        "full_flash_restored_byte_for_byte": True,
        "preserved_profiles": True,
        "empty_secondary_rejected": empty_secondary is not None,
        "physical_hardware_qualified": False,
        "cases": results,
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("CPU boot, RGBS input timings and restored official firmware passed in the model.")


if __name__ == "__main__":
    main()
