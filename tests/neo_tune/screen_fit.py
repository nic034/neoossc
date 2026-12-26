"""Exercise the compiled firmware's 480p position selector and trial rollback."""
from pathlib import Path
import sys

from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import BACK, RIGHT, cell

LEFT = 0x3ead


class FitCheck(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.keys = [b.KEY_MENU] + [b.KEY_DOWN]*3 + [b.KEY_OK, b.KEY_DOWN,
                    b.KEY_OK] + [b.KEY_DOWN]*2 + [RIGHT]
        self.next = 130
        self.trials = []
        self.stage = "adjust"
        self.prompt_frame = None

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
        prompt = lcd[0] == "Keep framing?" and lcd[1].startswith("OK keep BACK")
        if self.stage=="adjust":
            assert not prompt
        if frame >= self.next and remote_ready and self.keys:
            self.remote.put_nowait(self.keys.pop(0))
            self.next = frame + 19
        elif self.stage=="adjust" and not self.keys and frame >= self.next and remote_ready:
            assert cell(bus,2,0) == "480p screen fit"
            self.trials.append(self.raster(bus))
            if len(self.trials)<3:
                self.keys=[RIGHT]
            else:
                self.keys=[BACK]
                self.stage="keep"
        elif self.stage=="keep" and prompt and remote_ready:
            assert self.raster(bus)==self.trials[-1]
            self.remote.put_nowait(b.KEY_OK)
            self.stage="reopen"
            self.next=frame+25
        elif self.stage=="reopen" and not prompt and frame>=self.next:
            self.keys=[b.KEY_OK, LEFT, BACK]
            self.stage="timeout"
        elif self.stage=="timeout" and prompt:
            if self.prompt_frame is None:
                self.prompt_frame=frame
            assert self.raster(bus)==(640,480,448,8)
        elif self.stage=="timeout" and self.prompt_frame is not None and not prompt:
            assert 296<=frame-self.prompt_frame<=309
            self.stage="restored"
            self.next=frame+20
        elif self.stage=="restored" and frame>=self.next:
            assert self.raster(bus)==self.trials[-1]
            self.stop.set()
        return super().poll(bus, cycle, remote_ready, log)


if __name__ == "__main__":
    image, directory = map(Path, sys.argv[1:3])
    directory.mkdir(parents=True, exist_ok=True)
    probe = FitCheck()
    run_fast(image, probe, directory, frames=820)
    print("previews", probe.trials, flush=True)
    assert [r[1:] for r in probe.trials] == [(480, 448, 16),
                                              (480, 448, 8), (480, 448, 0)]
    assert probe.stop.is_set(), probe.stage
    print("PASS 480p presets preview in-menu, confirm on exit and roll back after 5 s", flush=True)
