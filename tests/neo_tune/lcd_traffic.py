"""Measure ST7032 SPI traffic during the 25 progress updates of an identical scan."""
from pathlib import Path
import sys
from cpu import Probe, run_fast
from firmware_versions import suffix_of, HOME_TUNE, RGB_PHASE


class Counter(Probe):
    def __init__(self, table):
        super().__init__(table, "apply")
        self.clears = 0
        self.readings = {}

    def poll(self, bus, cycle, remote_ready, log):
        if not cycle:
            old_receive = bus.lcd.receive

            def receive(value, is_data):
                if not is_data and value == 1:
                    self.clears += 1
                return old_receive(value, is_data)

            bus.lcd.receive = receive
        result = super().poll(bus, cycle, remote_ready, log)
        first, second = self.last
        if first == "Neo Auto Tune" and second.startswith("Hold still ") and second.endswith("/26"):
            self.readings.setdefault(int(second[11:13]),
                                     (self.clears, bus.lcd.command_count, bus.lcd.write_count))
        return result


def measure(image, out):
    out.mkdir(parents=True, exist_ok=True)
    rgb = suffix_of(image) in RGB_PHASE
    fixture = Path(__file__).with_name("breakrev-rgb.txt" if rgb else "breakrev-2700.txt")
    table = [list(map(int, row.split())) for row in
             fixture.read_text().splitlines()[:32]]
    counter = Counter(table)
    counter.home_tune = suffix_of(image) in HOME_TUNE
    run_fast(image, counter, out, frames=340)
    assert ("Phase set", "Phase 11   BACK") in counter.seen
    assert len(counter.readings) == 26
    a, b = counter.readings[1], counter.readings[26]
    diff = tuple(y-x for x,y in zip(a,b))
    print("SPI", image.name, "clears, commands, data:", diff)
    return diff


if __name__ == "__main__":
    baseline, candidate, root = map(Path, sys.argv[1:4])
    old = measure(baseline, root / "baseline")
    new = measure(candidate, root / "candidate")
    assert new[0] == 0 and new[2] < old[2] and new[1] < old[1]
