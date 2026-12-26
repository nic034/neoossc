"""Check the actual RISC-V menu and scan geometry for 480p framing."""
from pathlib import Path
import sys

from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import BACK, RIGHT


class FrameCheck(b.Controls):
    def __init__(self, result="keep", exit_key=BACK):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.keys = ([b.KEY_MENU] + [b.KEY_DOWN]*3 + [b.KEY_OK, b.KEY_DOWN,
                      b.KEY_OK] + [b.KEY_DOWN]*3 + [b.KEY_OK, b.KEY_OK,
                      b.KEY_DOWN, RIGHT])
        self.next = 130
        self.result = result
        self.exit_key = exit_key
        self.stage = "move"
        self.prompt_start = None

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
        prompt = lcd[0] == "Keep framing?" and lcd[1].startswith("OK keep BACK")
        if self.stage in ("move", "edges"):
            assert not prompt, "countdown started before leaving the menu"
        if frame >= self.next and remote_ready and self.keys:
            self.remote.put_nowait(self.keys.pop(0))
            self.next = frame + 14
        elif self.stage=="move" and not self.keys and frame >= self.next + 320:
            # The live preview must survive more than the confirmation timer.
            assert self.geometry(bus) == (480,640,448,2,16,0,0,True)
            self.keys = [b.KEY_DOWN, RIGHT]*5
            self.stage = "edges"
            self.adc_writes = bus.chips['TVP7002'].writes
            self.next = frame
        elif self.stage=="edges" and not self.keys and frame >= self.next + 30 and remote_ready:
            assert self.geometry(bus) == (480,636,444,4,20,1,0,True)
            assert bus.chips['TVP7002'].writes == self.adc_writes, 'framing reprogrammed the ADC'
            assert bus.scan_regs[11] >> 7 & 255 == 18  # source starts above the top trim
            assert bus.scan_regs[8] >> 13 & 2047 == 2  # retain source lock while moving the HDMI image
            if self.result=="lost":
                bus.scan_status[0] &= ~(1<<12)
                self.stage = "lost"
                self.next = frame + 40
            else:
                self.stage = "exit"
                self.remote.put_nowait(self.exit_key)
        elif self.stage=="lost":
            assert not prompt
            if frame >= self.next:
                bus.scan_status[0] |= 1<<12
                self.stage = "verify"
                self.next = frame + 40
        elif self.stage=="exit" and prompt:
            assert lcd[1].endswith('5s')
            self.prompt_start = frame
            self.stage = "confirm"
        elif self.stage=="confirm" and prompt and self.result!="timeout" and remote_ready:
            self.remote.put_nowait(b.KEY_OK if self.result=="keep" else BACK)
            self.stage = "verify"
            self.next = frame + 30
        elif self.stage=="confirm" and not prompt:
            assert self.result=="timeout" and 296 <= frame-self.prompt_start <= 309
            self.stage = "verify"
            self.next = frame + 30
        elif self.stage=="verify" and frame >= self.next:
            expected = (480,636,444,4,20,1,0,True) if self.result=="keep" else (448,640,448,0,0,0,0,True)
            assert self.geometry(bus) == expected, self.geometry(bus)
            assert bool(bus.osd_config & 4) == (self.exit_key==BACK)
            self.stop.set()
        return super().poll(bus, cycle, remote_ready, log)


if __name__ == "__main__":
    image, directory = map(Path, sys.argv[1:3])
    directory.mkdir(parents=True, exist_ok=True)
    for result, key in (("keep", BACK), ("timeout", b.KEY_MENU), ("cancel", BACK), ("lost", BACK)):
        folder = directory / result
        folder.mkdir(exist_ok=True)
        probe = FrameCheck(result, key)
        run_fast(image, probe, folder, frames=1320)
        assert probe.stop.is_set(), (result, probe.stage)
        print("PASS live framing and confirmation on exit:", result, flush=True)
