"""Info bubble after manual tuning and when switching sync families."""
from pathlib import Path
import sys
from cpu import Probe, b, run_fast, FPS, CLOCK_HZ
from fast_session import rgb_preview
from firmware_versions import suffix_of, RGB_PHASE

BACK, RIGHT = 0x3eed, 0x3e6d


def cell(bus, row, section=1):
    start = row * 32 + 16 * section
    return bytes(bus.osd_chars[start:start+16]).strip(b' \0').decode('ascii')


class Result(Probe):
    def __init__(self, table, case):
        super().__init__(table, case)
        self.home_tune = True
        self.preview = None
        self.closing = False

    def poll(self, bus, cycle, remote_ready, log):
        result = super().poll(bus, cycle, remote_ready, log)
        bus.scan_status[0] |= 0x80002000
        bus.scan_meter = 0x80e0d0c0
        if not self.closing and self.last[0] in ('Phase set', 'Unstable'):
            self.closing = True
            self.remote.put_nowait(BACK)
            self.remote.put_nowait(b.KEY_MENU)
        if self.closing and bus.osd_config & (1 << 24) and bus.has_guest_osd() and cell(bus, 0) == 'NEO AUTO TUNE':
            if cell(bus, 2) in ('Phase set OK', 'measures'):
                assert not bus.pio_output >> 25
                if self.case == 'apply':
                    assert cell(bus, 1) == 'Phase 11/31'
                    self.outcome = cell(bus, 2)
                else:
                    assert cell(bus, 0, 0) == 'Phase 16/31'
                    assert cell(bus, 1, 0) == 'AV1_RGBS 264-p'
                    self.outcome = cell(bus, 1) + ' ' + cell(bus, 2)
                assert cell(bus, 7) == 'ON - Locked', cell(bus, 7)
                assert bus.osd_rmask == bus.osd_lmask == 255
                # Check raw cells as the glyph ROM does, including trailing bytes.
                assert cell(bus, 6, 0) == "S : 4.63 us"
                assert [cell(bus, i) for i in (3, 4, 5)] == ["ADC 224", "ADC 208", "ADC 192"]
                assert all(cell(bus, i, 0).endswith("mVpp") for i in (3, 4, 5))
                raster = rgb_preview((20, 52, 164), (), 0, 0, 0)
                self.preview = b.MODEL['composite_guest_osd'](raster, bus, 640, 448)
        return result


class Family(b.Controls):
    def __init__(self, pal):
        signal = (312, False, 6e6 / (384 * 312)) if pal else (262, False, 8e6 / (512 * 262))
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), signal)
        self.pal = pal
        self.states = set()

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if frame == 105:
            keys = (b.KEY_MENU, b.KEY_DOWN, b.KEY_OK)
            keys += (b.KEY_DOWN,)*(3 if self.pal else 2) + (b.KEY_OK,)
            if self.pal:
                keys += (b.KEY_DOWN, RIGHT)
            for key in keys + (b.KEY_MENU,):
                self.remote.put_nowait(key)
        result = super().poll(bus, cycle, remote_ready, log)
        if frame > 230:
            # Even stale lock/recovery bits must not enable an arcade preset.
            bus.scan_status[0] |= 0x6000 if frame > 255 else 0x2000
            assert bus.osd_config & (1 << 24) and cell(bus, 7, 0) == 'AES WIDE SYNC'
            self.states.add((cell(bus, 6), cell(bus, 7)))
        return result


if __name__ == '__main__':
    firmware, root = map(Path, sys.argv[1:])
    rgb = suffix_of(firmware) in RGB_PHASE
    fixture = Path(__file__).with_name("breakrev-rgb.txt" if rgb else "breakrev-2700.txt")
    table = [list(map(int, row.split())) for row in
             fixture.read_text().splitlines()]
    for case in ('apply', 'unstable', 'pal', 'arcade'):
        folder = root/case
        folder.mkdir(parents=True, exist_ok=True)
        if case in ('apply', 'unstable'):
            probe = Result(table, case)
            run_fast(firmware, probe, folder, frames=360)
            assert probe.preview and probe.outcome == ('Phase set OK' if case == 'apply' else 'Unstable measures')
            (folder/'status.ppm').write_bytes(probe.preview)
            print('PASS', case, probe.outcome)
        else:
            probe = Family(case == 'pal')
            run_fast(firmware, probe, folder, frames=280)
            if probe.pal:
                assert probe.states == {('312p Slow lock', s) for s in
                                         ('ON - Armed', 'ON - Locked', 'ON - Recovered')}, probe.states
            else:
                assert probe.states == {('Standard sync', 'OFF')}, probe.states
            print('PASS', case, sorted(probe.states))
