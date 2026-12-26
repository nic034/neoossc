"""Exercise the compiled firmware's 480p position selector and trial rollback."""
from pathlib import Path
import sys

from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import RIGHT, cell

LEFT = 0x3ead


class FitCheck(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.keys = [b.KEY_MENU] + [b.KEY_DOWN]*3 + [b.KEY_OK, b.KEY_DOWN,
                    b.KEY_OK] + [b.KEY_DOWN]*2 + [RIGHT]
        self.next = 130
        self.trials = []
        self.acked = False
        self.timeout_started = False
        self.rollback = None
        self.final = None

    @staticmethod
    def raster(bus):
        width = (bus.scan_regs[6] >> 12) & 4095
        height = (bus.scan_regs[7] >> 20) & 2047
        y_size = (bus.scan_regs[9] >> 12) & 2047
        raw = (bus.scan_regs[9] >> 23) & 511
        y_offset = raw - 512 if raw & 256 else raw
        return width, height, y_size, y_offset

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        lcd = tuple(s.strip() for s in bus.lcd.lines())
        if frame >= self.next and remote_ready and self.keys:
            self.remote.put_nowait(self.keys.pop(0))
            self.next = frame + 19
        elif lcd[0].startswith("Keep ") and lcd[1].startswith("OK keep BACK"):
            raster = self.raster(bus)
            if self.timeout_started:
                if self.rollback is None:
                    self.rollback = raster
                    print("rollback trial", frame, raster, flush=True)
            elif not self.trials or self.trials[-1] != raster:
                self.trials.append(raster)
                print("trial", frame, lcd, raster, flush=True)
                assert raster[1:] in ((480, 448, 16), (480, 448, 8), (480, 448, 0))
                assert cell(bus, 2, 0) == "480p screen fit"
                self.acked = False
                self.next = frame + 9
            if not self.timeout_started and frame >= self.next and remote_ready and not self.acked:
                self.remote.put_nowait(b.KEY_OK)
                self.acked = True
                self.next = frame + 35
        elif self.acked and frame >= self.next and remote_ready and len(self.trials) < 3:
            self.remote.put_nowait(RIGHT)
            self.acked = False
            self.next = frame + 15
        elif len(self.trials) == 3 and self.acked and not self.timeout_started and frame >= self.next and remote_ready:
            self.remote.put_nowait(LEFT)
            self.timeout_started = True
            self.next = frame + 330
        if self.timeout_started and frame >= self.next:
            self.final = self.raster(bus)
        return super().poll(bus, cycle, remote_ready, log)


if __name__ == "__main__":
    image, directory = map(Path, sys.argv[1:3])
    directory.mkdir(parents=True, exist_ok=True)
    probe = FitCheck()
    run_fast(image, probe, directory, frames=820)
    print("trials", probe.trials, "final", probe.final, flush=True)
    assert [r[1:] for r in probe.trials] == [(480, 448, 16),
                                              (480, 448, 8), (480, 448, 0)]
    assert probe.rollback == (640, 480, 448, 8)
    assert probe.final == probe.trials[-1]
    print("PASS 480p fit keeps all game lines and rolls back after 5 s", flush=True)
