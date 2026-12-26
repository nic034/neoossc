"""Check the actual RISC-V menu and scan geometry for 480p framing."""
from pathlib import Path
import sys

from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import RIGHT


class FrameCheck(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.keys = ([b.KEY_MENU] + [b.KEY_DOWN]*3 + [b.KEY_OK, b.KEY_DOWN,
                      b.KEY_OK] + [b.KEY_DOWN]*3 + [b.KEY_OK, b.KEY_OK,
                      b.KEY_DOWN, RIGHT])
        self.next = 130
        self.confirmed = False
        self.sent_edges = False
        self.values = []

    @staticmethod
    def geometry(bus):
        xy, xy2 = bus.scan_regs[9:11]
        x_offset = xy2 & 1023
        if x_offset & 512: x_offset -= 1024
        y_offset = (xy >> 23) & 511
        if y_offset & 256: y_offset -= 512
        return ((bus.scan_regs[7] >> 20) & 2047, xy & 4095,
                (xy >> 12) & 2047, x_offset, y_offset,
                (xy2 >> 10) & 255, (xy2 >> 18) & 63,
                bool(bus.scan_regs[11] & (1 << 24)))

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        lcd = tuple(s.strip() for s in bus.lcd.lines())
        if frame >= self.next and remote_ready and self.keys:
            self.remote.put_nowait(self.keys.pop(0))
            self.next = frame + 14
        elif (not self.confirmed and lcd[0].startswith("Keep 640x480?") and
              lcd[1].startswith("OK keep BACK") and remote_ready):
            self.values.append(("trial", self.geometry(bus)))
            self.remote.put_nowait(b.KEY_OK)
            self.confirmed = True
            self.next = frame + 32
        elif self.confirmed and not self.sent_edges and frame >= self.next and remote_ready:
            self.keys = [b.KEY_DOWN, RIGHT]*5
            self.sent_edges = True
            self.adc_writes = bus.chips['TVP7002'].writes
            self.next = frame
        elif self.sent_edges and not self.keys and frame >= self.next + 30:
            self.values.append(("final", self.geometry(bus)))
            assert bus.chips['TVP7002'].writes == self.adc_writes, 'framing reprogrammed the ADC'
            assert bus.scan_regs[11] >> 7 & 255 == 18  # source starts above the top trim
            assert bus.scan_regs[8] >> 13 & 2047 == 2  # retain source lock while moving the HDMI image
            self.stop.set()
        return super().poll(bus, cycle, remote_ready, log)


if __name__ == "__main__":
    image, directory = map(Path, sys.argv[1:3])
    directory.mkdir(parents=True, exist_ok=True)
    probe = FrameCheck()
    run_fast(image, probe, directory, frames=650)
    print(probe.values, flush=True)
    assert probe.values[0] == ("trial", (480, 640, 448, 2, 16, 0, 0, True))
    assert probe.values[1] == ("final", (480, 636, 444, 4, 20, 1, 0, True))
    print("PASS grid, move and independent edge trims", flush=True)
