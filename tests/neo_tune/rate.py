"""Remote/menu regression. Synthetic CPS2 timing and replayed contrast bins.
No claim of CPS2 picture quality. The RISC-V executes the compiled firmware.
"""
from pathlib import Path
import sys
from cpu import Probe, b, run_fast
from firmware_versions import suffix_of, HOME_TUNE, RGB_PHASE

RIGHT, BACK = 0x3e6d, 0x3eed


class RateProbe(Probe):
    def __init__(self, table, case):
        super().__init__(table, case)
        self.signal = (264, False, 59.59) if case in ("aes", "aes_keep", "aes_undo", "wrong") else (262, False, 8e6 / (512 * 262))
        self.timings = []
        self.pending = False
        self.outage = 0

    def menu_keys(self):
        if self.home_tune:
            down, up, ok = b.KEY_DOWN, b.KEY_UP, b.KEY_OK
            if self.case in ("aes_keep", "aes_undo"):
                # Picture > Screen size > Line multiply > AES timing
                return ((b.KEY_MENU, down, down, down, ok, down, ok, down, ok, up, ok, RIGHT)
                        + (BACK,)*4 + (up, RIGHT, ok))
            if self.case in ("aes", "preset"):
                return (b.KEY_MENU, down, down) + (RIGHT,)*(1 if self.case=="aes" else 2) + (ok,)
            return (b.KEY_MENU, down, ok, down, down, ok, BACK, down, RIGHT, RIGHT, ok)
        menu = (b.KEY_MENU, b.KEY_UP, b.KEY_UP, b.KEY_OK)
        if self.case in ("aes_keep", "aes_undo"):
            # Change AES horizontal total from 384 to 385 using the real
            # advanced timing menu, then request the profile-based repair.
            return (b.KEY_MENU, b.KEY_DOWN, b.KEY_DOWN, b.KEY_OK,
                    b.KEY_DOWN, b.KEY_OK, b.KEY_UP, b.KEY_OK, RIGHT,
                    BACK, BACK, BACK, b.KEY_DOWN, b.KEY_DOWN, b.KEY_DOWN,
                    b.KEY_OK, b.KEY_UP, RIGHT, b.KEY_OK)
        if self.case == "aes":
            return menu + (b.KEY_UP, RIGHT, b.KEY_OK)
        if self.case == "preset":
            return menu + (b.KEY_UP, RIGHT, RIGHT, b.KEY_OK)
        return menu + (b.KEY_DOWN, b.KEY_DOWN, b.KEY_OK) + (b.KEY_UP,)*3 + (RIGHT, RIGHT, b.KEY_OK)

    def poll(self, bus, cycle, remote_ready, log):
        if self.outage:
            self.outage -= 1
            if not self.outage:
                bus.scan_status[0] = 262 | (1 << 12)
        result = super().poll(bus, cycle, remote_ready, log)
        timing = (bus.scan_regs[3] & 4095, bus.scan_regs[3] >> 12 & 4095)
        if not self.timings or self.timings[-1] != timing:
            self.timings.append(timing)
        if not self.pending and self.last[0].startswith(("H512 P", "H384 P")) and self.last[1] == "OK yes   BACK no":
            self.pending = True
            if self.case in ("keep", "undo", "aes_keep", "aes_undo"):
                self.remote.put_nowait(b.KEY_OK if self.case.endswith("keep") else BACK)
            if self.case == "loss":
                bus.scan_status[0] = 0
                self.outage = 20
        return result


if __name__ == "__main__":
    firmware, output = map(Path, sys.argv[1:3])
    rgb = suffix_of(firmware) in RGB_PHASE
    fixture = Path(__file__).with_name("breakrev-rgb.txt" if rgb else "breakrev-2700.txt")
    table = [list(map(int, row.split())) for row in
             fixture.read_text().splitlines()]
    for case in sys.argv[3:] or ("keep", "undo", "cancel", "timeout", "unstable", "wrong", "preset", "aes", "aes_keep", "aes_undo", "loss", "expire"):
        out = output / case
        out.mkdir(parents=True, exist_ok=True)
        probe = RateProbe(table, case)
        probe.home_tune = suffix_of(firmware) in HOME_TUNE
        run_fast(firmware, probe, out, frames=1150 if case == "expire" else 500)
        print(case, probe.timings, probe.last, probe.pending, flush=True)
        assert not probe.pio >> 25
        if case in ("wrong", "preset"):
            expected = "Need 262p CPS2" if case == "wrong" else "Use Arcade RGBS"
            assert any(line == expected for _, line in probe.seen)
            assert (512, 384) not in probe.timings
            if probe.home_tune: assert not probe.prompt_seen
        elif case in ("aes_keep", "aes_undo"):
            assert probe.pending
            assert probe.timings[:4] == [(0, 0), (384, 320), (385, 320), (384, 320)]
            assert probe.timings[-1] == ((384, 320) if case == "aes_keep" else (385, 320))
        elif case == "aes":
            assert probe.timings[-1] == (384, 320)
            assert any(a == "Phase set" for a, _ in probe.seen)
        else:
            assert (512, 384) in probe.timings and (858, 720) in probe.timings
            assert probe.pending == (case in ("keep", "undo", "loss", "expire"))
            assert probe.timings[-1] == ((512, 384) if case == "keep" else (858, 720))
            if case in ("timeout", "unstable"):
                assert any(a == case.title() and "Restored" in line for a, line in probe.seen)
        print("PASS", case, flush=True)
