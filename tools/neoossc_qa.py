#!/usr/bin/env python3
"""Repeatable performance and regression benches for the NeoOSSC fast engine."""

import argparse
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys
from time import perf_counter
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / ".neoossc-bench-cache"
STOCK = ("ossc_1.22-aud.bin", "ossc_1.22-aud.jic")
CUSTOM = ROOT / "tests/fixtures/neoossc_122n3_cpu_lab.bin"
CPU_FIXTURE_MAGIC = b"NEOSIM1\0"
CUSTOM_HOME = ("NEO GEO RGBS", "RGBS source >", "Framing / zoom >", "CRT rendering >", "Color >",
               "RGBS settings >", "Neo Geo presets>")
CUSTOM_STEPS = (
    ("OSSC fw. 1.22n3", None, None), ("AV1_RGBS 264-p", None, 0x3E4D),
    ("RGBS source >", "Neo Geo 1/6", 0x3E1D), ("AV1 SCART", "", 0x3E1D),
    ("AV1 SCART", "Done", 0x3EED), ("RGBS source >", "Neo Geo 1/6", 0x3ECD),
    ("Framing / zoom >", "Neo Geo 2/6", 0x3ECD), ("CRT rendering >", "Neo Geo 3/6", 0x3E1D),
    ("Quick looks >", "", 0x3E1D), ("<Clean pixels>", "", 0x3ECD),
    ("<Arcade lines>", "", 0x3ECD), ("<RGB grille>", "", 0x3E1D),
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def percentile_95(values):
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def load_launcher(args):
    launcher = runpy.run_path(str(args.launcher))
    runtime = args.cache / f"sources-{launcher['PAYLOAD_SHA256'][:12]}"
    with launcher["cache_lock"](runtime):
        launcher["unpack_payload"](runtime)
    sys.path.insert(0, str(runtime / "tests/ossc122"))
    settings = SimpleNamespace(cache=args.cache, assets=args.assets)
    progress = launcher["Progress"](lambda *_: None, STOCK, fast=True)
    assets = launcher["prepare_fast"](settings, progress, roms=STOCK)
    return launcher, runtime, assets


def run_case(label, firmware, directory, frames, *, pace, custom=False, green=False):
    from fast_session import FastMenuCheck, run_fast


    class Probe(FastMenuCheck):
        def __init__(self):
            super().__init__()
            self.pace = pace
            self.signal_color = int(green)
            self.bus = None
            self.home_seen = False
            self.finished = False
            self.frame_times = []
            self.last_time = None
            self.previews = set()

        def observe(self, name, data):
            if not custom:
                super().observe(name, data)
                return
            if name != "display":
                return
            lcd, osd = data
            self.home_seen |= tuple(row[:16].strip() for row in osd) == CUSTOM_HOME
            if len(self.visited) == len(CUSTOM_STEPS):
                self.finished |= lcd[0].strip() == "<RGB grille>" and lcd[1].strip() == "Done"
                return
            title, detail, key = CUSTOM_STEPS[len(self.visited)]
            if lcd[0].strip().startswith(title) and (detail is None or lcd[1].strip() == detail):
                self.visited.append(title)
                if key is not None:
                    self.remote.put(key)

        def poll(self, bus, cycle, remote_ready, log):
            self.bus = bus
            now = perf_counter()
            if cycle and self.last_time is not None:
                self.frame_times.append((now - self.last_time) * 1000)
            self.last_time = now
            return super().poll(bus, cycle, remote_ready, log)

        def frame(self, ppm, width, height, overlay_pixels):
            super().frame(ppm, width, height, overlay_pixels)
            if len(self.previews) < 32:
                self.previews.add(sha256(ppm))

    directory.mkdir()
    probe = Probe()
    report = run_fast(firmware, probe, directory, frames=frames)
    require(report["frames"] == frames and report["boot_seconds"] is not None, f"{label}: démarrage ou cadence incomplets")
    require(report["speed_ratio"] >= 0.99, f"{label}: cadence mesurée sous le temps réel")
    require(probe.overlay_frames > 0, f"{label}: OSD absent")
    if custom:
        require(len(probe.visited) == len(CUSTOM_STEPS) and probe.home_seen and probe.finished,
                f"{label}: navigation custom incomplète: {probe.visited}")
        require(probe.bus.scan_regs[11] & 0x8000 and any(probe.bus.shadow_mask_ram),
                f"{label}: le firmware n’a pas activé ni écrit le masque RVB")
    else:
        require(len(probe.visited) == len(probe.steps), f"{label}: navigation stock incomplète: {probe.visited}")
    return {
        "case": label, "firmware_sha256": sha256(firmware.read_bytes()),
        "frames": report["frames"], "fps": report["frames_per_second"],
        "p95_frame_interval_ms": percentile_95(probe.frame_times),
        "late_frames": report["missed_deadlines"], "max_lag_ms": report["max_lag_ms"],
        "boot_seconds": report["boot_seconds"], "lcd_states": probe.visited,
        "overlay_frames": probe.overlay_frames, "distinct_previews_sample": len(probe.previews),
        "session_sha256": sha256((directory / "session.log").read_bytes()),
    }


def check_rejection(firmware, inspect, error_type):
    contents = bytearray(firmware.read_bytes())
    contents[-1] ^= 1
    try:
        inspect(bytes(contents))
    except error_type:
        return
    raise RuntimeError(f"{firmware.name}: image altérée acceptée")


def check_injection(model):
    from fast_session import PREVIEW_HEIGHT, PREVIEW_WIDTH, VideoPreview

    bus = model["Ossc122Bus"](b"", 32)
    preview = VideoPreview(SimpleNamespace(model=model, bus=bus))
    blue, _ = preview.render(0)
    green, _ = preview.render(1)
    require(blue != green, "L’injection ne change pas la couleur du signal")
    bus.scan_regs[12] = 0x01000007
    processed, _ = preview.render(1)
    raw, _ = preview.render(1, processed=False)
    require(raw == green and processed != raw, "Comparaison brut/traité incorrecte")
    bus.osd_chars[0] = ord("A")
    bus.osd_lmask = bus.osd_writes = bus.osd_colors = 1
    bus.osd_config = 5 | (3 << 5) | (3 << 8)
    raw_osd, active = preview.render(1, processed=False)
    processed_osd, _ = preview.render(1)
    require(active and raw_osd != raw, "Texte OSD absent")
    header = f"P6\n{PREVIEW_WIDTH} {PREVIEW_HEIGHT}\n255\n".encode()
    for y in range(24, 32):
        start = len(header) + 3 * (y * PREVIEW_WIDTH + 24)
        require(raw_osd[start:start + 24] == processed_osd[start:start + 24],
                "L’OSD change entre brut et traité")


def check_firmware_diagnosis(args, launcher, model):
    magic = model["FW122_SIM_MAGIC"]
    header = len(magic) + 32
    data = args.custom.read_bytes()
    _, image = model["inspect_ossc122_cpu_image"](data)
    target = image["reset_target"] - model["FW122_RESET_VECTOR"] + 0x80
    verify = launcher["verify_firmware"]
    args.banc_cpu = True
    healthy, _ = verify(args, args.custom, lambda *_: None)
    require(healthy["status"] == "pass", f"Diagnostic custom: {healthy}")
    require(healthy["sd_installation"]["status"] == "blocked", "Le BIN de simulation doit être refusé pour la SD")
    unsupported_mmio = bytes.fromhex("b7 62 02 00 03 a3 02 00")  # lw from unmapped Avalon 0x26000
    variants = (
        ("vecteur-invalide", 0x80, b"\0" * 4, "format-integrity", "Vecteur"),
        ("instruction-invalide", target, b"\0" * 4, "guest-boot-menu", "CPU 0x"),
        ("peripherique-inconnu", target, unsupported_mmio, "guest-boot-menu", "0x00026000"),
        ("attente-au-demarrage", target, b"\x6f\0\0\0", "guest-boot-menu", "Aucun écran"),
    )
    stages = {}
    for label, offset, replacement, expected, detail in variants:
        app = bytearray(data[header:])
        app[offset:offset + len(replacement)] = replacement
        path = args.output / f"{label}.bin"
        path.write_bytes(magic + hashlib.sha256(app).digest() + app)
        report, _ = verify(args, path, lambda *_: None)
        require(report["status"] != "pass" and report["stage"] == expected and detail in report["message"],
                f"Diagnostic {label}: {report}")
        stages[label] = report["message"]
    return stages


def regression(args, launcher, runtime, assets):
    from fast_session import FPS, firmware_model

    model = firmware_model()
    for firmware in (assets / STOCK[0], assets / STOCK[1], args.custom):
        check_rejection(firmware, model["inspect_ossc122_cpu_image"], model["FirmwareError"])
    check_injection(model)
    diagnostics = check_firmware_diagnosis(args, launcher, model)
    cases = (("stock-bin", assets / STOCK[0], False, False),
             ("stock-jic", assets / STOCK[1], False, False),
             ("custom-green", args.custom, True, True))
    trials = [run_case(label, firmware, args.output / label, 10 * FPS, pace=True, custom=custom, green=green)
              for label, firmware, custom, green in cases]
    require(trials[0]["session_sha256"] == trials[1]["session_sha256"],
            "Les deux images officielles donnent des journaux de session différents")
    # Unit tests and CPU model self-tests use the extracted launcher sources.
    tests = unittest.defaultTestLoader.discover(str(runtime / "tests/ossc122"))
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    require(result.wasSuccessful(), "Échec des tests de non-régression")
    with (args.output / "cpu-self-test.log").open("w", encoding="utf-8") as log:
        subprocess.run([sys.executable, str(runtime / "tools/neoossc_riscv_bench.pyw"), "--self-test"],
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    return {"cases": trials, "unit_tests": result.testsRun, "skipped": len(result.skipped),
            "corrupted_images_rejected": 3, "firmware_diagnostics": diagnostics, "pass": True}


def performance(args, assets):
    from fast_session import FPS, firmware_model

    scenarios = [("stock", assets / STOCK[0], False, False), ("custom", args.custom, True, False)]
    scenarios.append(("custom-green", args.custom, True, True))
    frames = FPS * args.seconds
    groups = {label: [] for label, *_ in scenarios}
    for index in range(1, args.repetitions + 1):
        for label, firmware, custom, green in scenarios:
            groups[label].append(run_case(label, firmware, args.output / f"{label}-{index}",
                                          frames, pace=False, custom=custom, green=green))

    model = firmware_model()
    bus = model["Ossc122Bus"](b"", 32)
    bus.osd_config = 5 | (3 << 5) | (3 << 8)
    bus.osd_lmask, bus.osd_rmask = 0x7f, 1
    bus.osd_colors, bus.osd_writes = 5, 1
    for row, label in enumerate(CUSTOM_HOME):
        bus.osd_chars[row * 32:row * 32 + len(label)] = label.encode("ascii")
    frame = model["frame_ppm"](0, {}, True)
    overlay = model["composite_guest_osd"]
    timings = []
    composed = overlay(frame, bus)
    samples = 200
    for _ in range(args.repetitions):
        start = perf_counter()
        for _ in range(samples):
            overlay(frame, bus)
        timings.append((perf_counter() - start) * 1000 / samples)
    return {"frames_per_trial": frames, "repetitions": args.repetitions,
            "cases": {label: {"fps_median": median(trial["fps"] for trial in trials), "trials": trials}
                      for label, trials in groups.items()},
            "osd": {"median_ms_per_image": median(timings), "ppm_sha256": sha256(composed)},
            "pass": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("performance", "bugs"))
    parser.add_argument("--launcher", type=Path, default=ROOT / "NeoOSSC_Windows11.pyw")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--assets", type=Path, help="Dossier contenant le BIN et le JIC officiels")
    parser.add_argument("--custom", type=Path, default=CUSTOM,
                        help="Image compatible avec le scénario n3. Le mode bugs exige une fixture CPU NEOSIM1.")
    parser.add_argument("--output", type=Path, required=True, help="Nouveau dossier pour les rapports")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--seconds", type=int, default=15, help="Secondes simulées par essai de performance")
    args = parser.parse_args()
    if not 1 <= args.repetitions <= 15 or not 8 <= args.seconds <= 120:
        parser.error("Le nombre de répétitions doit être entre 1 et 15, et la durée entre 8 et 120 secondes.")
    for option in ("launcher", "cache", "assets", "custom", "output"):
        path = getattr(args, option)
        if path is not None:
            setattr(args, option, path.resolve())
    if not args.launcher.is_file() or not args.custom.is_file():
        parser.error("Le lanceur et le firmware custom doivent être accessibles.")
    if args.mode == "bugs":
        with args.custom.open("rb") as image:
            if image.read(len(CPU_FIXTURE_MAGIC)) != CPU_FIXTURE_MAGIC:
                parser.error("Le mode bugs modifie une fixture CPU NEOSIM1. Utilisez --verifier-rom pour un BIN complet.")
    args.output.mkdir(parents=True)
    launcher, runtime, assets = load_launcher(args)
    os.environ["NEOOSSC_122_ASSET_DIR"] = str(assets)
    if args.mode == "bugs":
        report = regression(args, launcher, runtime, assets)
    else:
        report = performance(args, assets)
    report.update(mode=args.mode, launcher_sha256=sha256(args.launcher.read_bytes()),
                  platform=platform.platform(), python=sys.version.split()[0])
    output = args.output / "summary.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
