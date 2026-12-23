"""Replay a long OK press, then cancel the pause prompt in the compiled guest."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ossc122'))
import check_rgb_modes as b
from fast_session import run_fast, rgb_preview, FPS, CLOCK_HZ

BACK, RIGHT = 0x3eed, 0x3e6d
PROMPT = ('PAUSE THE IMAGE!', 'OK GO  BACK EXIT')


class Warning(b.Controls):
    def __init__(self, folder, exit_key):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.folder, self.exit_key = folder, exit_key
        self.opened = self.previous = self.repeat = None
        self.max_repeat = 0
        self.restored = False

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if not cycle:
            real_read = bus.read

            def read(addr, count, **kw):
                value = real_read(addr, count, **kw)
                if self.repeat and addr == 0x210d0 and count == 4:
                    self.max_repeat = max(self.max_repeat, self.repeat)
                    return (value & 0xff0000) | (self.repeat << 24) | b.KEY_OK
                return value
            bus.read = read
        if frame == 130:
            keys = (b.KEY_MENU, b.KEY_DOWN, b.KEY_DOWN)
            if self.exit_key == b.KEY_MENU:
                keys += (RIGHT,)
            for key in keys + (b.KEY_OK,):
                self.remote.put_nowait(key)
        lines = tuple(x.strip() for x in bus.lcd.lines())
        settings = (tuple(bus.scan_regs[3:6]), bus.chips['TVP7002'].registers[0, 4])
        config = (bus.osd_config, bus.osd_lmask, bus.osd_rmask, bus.osd_colors)
        if lines[0] == 'Neo Auto Tune' and self.opened is None and remote_ready:
            self.previous = (settings, config, lines)
        if lines == PROMPT and self.opened is None:
            self.opened = frame
        if self.opened is not None:
            age = frame - self.opened
            assert self.previous and settings == self.previous[0], (frame, settings, self.previous)
            assert not bus.pio_output >> 25, 'meter armed before confirmation'
            self.repeat = 2 + age//6 if age < 90 else None
            if age < 120:
                assert lines == PROMPT, (age, lines)
                assert bus.osd_lmask == 127 and not bus.osd_rmask and bus.osd_colors == 1
                assert bus.osd_config & 5 == 5 and (bus.osd_config >> 11) & 15 == 10
                rows = [bytes(bus.osd_chars[i*32:i*32+16]).strip(b' \0') for i in range(7)]
                assert rows == [b'IMPORTANT:', b'', b'PLEASE PAUSE', b'THE IMAGE!', b'',
                                b'OK   - START', b'BACK - CANCEL'], rows
                if age == 30:
                    raster = rgb_preview((21, 33, 54), (), 0, 0, 0)
                    preview = b.MODEL['composite_guest_osd'](raster, bus, 640, 448)
                    (self.folder/'pause.ppm').write_bytes(preview)
            if age == 120:
                self.remote.put_nowait(self.exit_key)
            if age > 136:
                assert (settings, config, lines) == self.previous, (config, lines, self.previous)
                self.restored = True
        return super().poll(bus, cycle, remote_ready, log)


if __name__ == '__main__':
    firmware, root = map(Path, sys.argv[1:])
    for name, key in [('phase-back', BACK), ('rate-menu', b.KEY_MENU)]:
        folder = root/name
        folder.mkdir(parents=True, exist_ok=True)
        probe = Warning(folder, key)
        run_fast(firmware, probe, folder, frames=360)
        assert probe.restored and probe.max_repeat >= 6
        print('PASS', name, '120 frames waiting, held OK through repeat', probe.max_repeat)
