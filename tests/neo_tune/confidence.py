"""Verify acquisition hints and Signal Check with the linked Line2x guest."""
from pathlib import Path
import sys
from cpu import b, run_fast, CLOCK_HZ, FPS
from bubble import Result, cell
from status import Status, LABELS

# Signal Check marks. Only an accepted scan earns a heart.
CASES = {
    'center': ('Local peak', '-'),
    'offset': ('Try tuning', '!'),
    'equal': ('Inconclusive', '-'),
    'moving': ('Moving', '-'),
    'flat': ('Low detail', '-'),
    'recovering': ('Inconclusive', '-'),
    'apply': ('Scan passed', '\x03'),
}


def scenario(firmware, out, case):
    rows = Path(__file__).with_name('breakrev-rgb.txt').read_text().splitlines()
    table = [list(map(int, row.split())) for row in rows[:32]]
    manual = case == 'apply'
    base = Result if manual else Status
    wanted, grade = CASES[case]

    class Review(base):
        checked = sent = injected = saw_recovery = relocked = False

        def poll(self, bus, cycle, remote_ready, log):
            frame = round(cycle * FPS / CLOCK_HZ)
            if case == 'recovering' and self.injected:
                # The overlay refresh is asynchronous to the injected status.
                sync = cell(bus, 7)
                if sync == 'ON - Recovered':
                    self.saw_recovery = True
                if sync == 'ON - Locked' and self.saw_recovery:
                    self.relocked = True
                self.expected_sync = 'ON - Recovered' if self.saw_recovery and not self.relocked else 'ON - Locked'
            res = super().poll(bus, cycle, remote_ready, log)
            if case == 'recovering':
                # One transient in the middle of an otherwise centred scan.
                if 2 <= len(self.taps) < 6 and not self.injected:
                    self.injected = True
                    bus.scan_status[0] |= 1 << 14
                else:
                    bus.scan_status[0] &= ~(1 << 14)
            if frame >= (350 if manual else 190) and not self.sent:
                assert self.preview is not None, case
                if not manual:
                    assert self.labels == ['Checking phase', LABELS[case]], self.labels
                    assert self.alert_seen == (case == 'offset')
                    assert len(self.settings) == 1
                    # Line2x output on the default 264p preset samples at 4x.
                    reg, _ = next(iter(self.settings))
                    assert ((reg >> 24) & 15) == 3, hex(reg)
                    if case == 'recovering':
                        assert self.relocked and 2 <= len(self.taps) < 7, self.taps
                for key in [b.KEY_MENU] + [b.KEY_UP] * (3 if manual else 1) + [b.KEY_OK]:
                    self.remote.put_nowait(key)
                self.sent = True
            if bus.lcd.lines()[1].strip() == 'OK QR   > RETEST':
                msg = cell(bus, 15)
                print(case, repr(msg), flush=True)
                assert cell(bus, 3).startswith('STABLE')
                assert msg[:-1].strip(' \0') == wanted and msg[-1] == grade, (case, repr(msg))
                assert not bus.pio_output >> 25 and not bus.osd_alert
                self.checked = True
                self.stop.set()
            return res

    probe = Review(table, case) if manual else Review(case, table)
    folder = out / case
    folder.mkdir(exist_ok=True, parents=True)
    run_fast(firmware, probe, folder, frames=830)
    assert probe.checked, case
    print('PASS Signal Check', case, flush=True)


if __name__ == '__main__':
    image, out = map(Path, sys.argv[1:3])
    LABELS.update(center='Local peak', equal='Inconclusive', recovering='Inconclusive')
    for scenario_name in sys.argv[3:] or CASES:
        scenario(image, out, scenario_name)
