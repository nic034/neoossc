#!/usr/bin/env python3
"""Boot the linked custom RISC-V image and open its menu in the current bus model."""
from pathlib import Path
import sys
from fast_session import FirmwareBootCheck, run_fast


def verify(image: Path, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    probe = FirmwareBootCheck()
    result = run_fast(image, probe, folder, frames=220)
    assert probe.boot_lcd and probe.boot_lcd[0].strip().startswith('OSSC fw. 1.22'), probe.boot_lcd
    assert probe.menu_lcd and probe.menu_lcd[0].strip(), probe.menu_lcd
    print('PASS linked RISC-V boot, LCD and menu', probe.boot_lcd, probe.menu_lcd, result['frames'])


if __name__ == '__main__':
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
