#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise NeoOSSC profile menus with synthetic stock 1.12 sectors.

The functional CPU runs production code; modeled flash rejects write commands.
This checks that the legacy guard returns a menu error before any flash write.
It cannot establish physical flash behavior or profile migration.
"""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[2]
BIT_REVERSE = bytes(int(f"{value:08b}"[::-1], 2) for value in range(256))


def stock_header(minor, kind, reverse):
    header = bytearray(24)
    header[:8] = b"USRDATA\0"
    header[8:11] = bytes((1, minor, kind))
    header[23] = 72  # An apparent 1.22 item count if the old header is misread.
    result = bytes(header)
    return result.translate(BIT_REVERSE) if reverse else result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    firmware = args.firmware.resolve()
    cache = args.cache.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    sources = list(cache.glob("sources-*/tests/ossc122/fast_session.py"))
    unicorns = list(cache.glob("unicorn/*/unicorn/__init__.py"))
    if not sources or not unicorns:
        parser.error("The emulator cache has no fast engine or Unicorn")
    sys.path.insert(0, str(max(sources, key=lambda p: p.stat().st_mtime).parent))
    sys.path.insert(0, str(max(unicorns, key=lambda p: p.stat().st_mtime).parents[1]))
    import fast_session
    sys.path.insert(0, str(ROOT / "tests/ossc122"))
    from firmware_versions import suffix_of, HOME_TUNE
    model = runpy.run_path(str(ROOT / "tools/neoossc_riscv_bench.pyw"))
    fast_session.firmware_model = lambda: model

    menu, ok, down = 0x3E4D, 0x3E1D, 0x3ECD

    compact = suffix_of(firmware) in HOME_TUNE

    class LegacyControls(fast_session.LiveControls):
        def __init__(self, item_index):
            super().__init__(self.observe, pace=False)
            self.item_index = item_index
            self.started = False
            self.visited = []

        def observe(self, name, value):
            if name == "display":
                lcd, _ = value
                if not self.visited or self.visited[-1] != lcd:
                    self.visited.append(lcd)

        def poll(self, bus, cycle, remote_ready, log):
            if not self.started and bus.boot_screen_seen:
                self.started = True
                if compact:
                    keys = [menu] + [down]*4 + [ok] + ([down, ok, ok] if self.item_index==9 else [ok])
                else:
                    keys = [menu, down, ok, down, ok] + [down] * self.item_index + [ok]
                for key in keys:
                    self.remote.put(key)
            return super().poll(bus, cycle, remote_ready, log)

    flash, metadata = model["inspect_ossc122_cpu_image"](
        firmware.read_bytes(), allow_custom_update=True)
    checks = {}
    for label, reverse in (("plain_header", False),
                           ("bit_reversed_header", True)):
        scenario_flash = bytearray(flash)
        scenario_flash[0x100000:0x100018] = stock_header(12, 1, reverse)
        scenario_flash[0x1f0000:0x1f0018] = stock_header(0, 0, reverse)
        for action, item_index, expected_message in (
                ("save", 9, "1.12 slot kept"),
                ("load", 8, "1.12 not loaded")):
            cpu_image = model["Ossc122CPU"](
                bytes(scenario_flash), metadata,
                timer_scale=model["FW122_GUI_TIMER_SCALE"])
            controls = LegacyControls(item_index)
            directory = output / f"{label}_{action}"
            directory.mkdir(exist_ok=True)
            result = fast_session.run_fast(firmware, controls, directory,
                                           frames=400, cpu_image=cpu_image)
            checks[f"{label}_{action}"] = bool(
                result["menu_visible"] and
                any("<1.12 saved>" in lcd[1] for lcd in controls.visited) and
                any(lcd[0].strip() == (f"{action.capitalize()} profile" if compact else f"<{action.capitalize()} profile >") and
                    lcd[1].strip() == expected_message
                    for lcd in controls.visited))

    report = {
        "scope": "Synthetic legacy sectors; production CPU with modeled read-only flash",
        "firmware_sha256": hashlib.sha256(firmware.read_bytes()).hexdigest(),
        "checks": checks,
        "all_passed": all(checks.values()),
        "profile_migration_validated": False,
        "physical_flash_write_validated": False,
        "flash_release_allowed": False,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
