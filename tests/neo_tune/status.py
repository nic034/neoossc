"""Replay passive phase hints on the compiled RISC-V guest, without a ROM."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ossc122"))
import check_rgb_modes as b
from fast_session import run_fast, rgb_preview
from firmware_versions import suffix_of, PASSIVE_HINTS, RGB_PHASE, PHASE_LABELS

LABELS = {
    "center": "Auto Tune: OK", "offset": "Phase offset?", "flat": "Low detail",
    "moving": "Image moving", "equal": "Auto Tune: ?", "timeout": "Phase: N/A",
}


class Status(b.Controls):
    def __init__(self, case, table):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.case = case
        self.table = table
        self.taps = []
        self.labels = []
        self.settings = set()
        self.preview = None
        self.alert_seen = False
        self.expected_phase = 16
        self.expected_sync = "ON - Locked"
        self.expected_mode = "264p Adaptive"

    def poll(self, bus, cycle, remote_ready, log):
        if not cycle:
            real_read, real_write = bus.read, bus.write

            def write(addr, count, value, *args, **kw):
                previous = bus.pio_output
                result = real_write(addr, count, value, *args, **kw)
                if bus.pio_output & 0x40000000 and not previous & 0x40000000:
                    self.taps.append((bus.pio_output >> 25) & 3)
                return result

            def read(addr, count, **kw):
                ctrl = bus.pio_output
                if addr != 0x2203c or not ctrl >> 31:
                    return real_read(addr, count, **kw)
                if not ctrl & (1 << 30) or self.case == "timeout":
                    return 0
                index = (ctrl >> 27) & 7
                offset = 8 if self.case == "offset" else 0
                tap = (ctrl >> 25) & 3
                delta = (0, -8, 8)[tap] if self.case != "equal" else 0
                value = self.table[(11 + offset + delta) % 32][index]
                if self.case == "flat":
                    value = 0
                if self.case == "moving" and len(self.taps) > 3:
                    value //= 2
                return 0x50000000 | (index << 22) | value

            bus.read, bus.write = read, write
        if bus.osd_alert:
            self.alert_seen = True
            assert self.case == "offset" and len(self.taps)>=7, (self.case, self.taps)
        if bus.pio_output >> 31:
            self.settings.add((bus.scan_regs[5], bus.chips["TVP7002"].registers[0, 4]))
        if bus.osd_config & 1 and bus.osd_rmask & 1 and bus.osd_config & (1 << 24):
            def cell(row, side=1):
                start = row * 32 + side * 16
                return bytes(bus.osd_chars[start:start+16]).split(b'\0')[0].decode("ascii").strip()
            bubble = cell(0) == "NEO AUTO TUNE"
            text = cell(2) if bubble else cell(0)
            if text == "Not checked":
                text = ""
            if bubble and text == LABELS[self.case]:
                assert cell(1) == f"Phase {self.expected_phase:02d}/31", cell(1)
                assert cell(7, 0) == "AES WIDE SYNC"
                assert cell(6) == self.expected_mode, cell(6)
                assert cell(7) == self.expected_sync, cell(7)
                assert bus.osd_lmask == bus.osd_rmask == 255
            if text and self.labels[-1:] != [text]:
                self.labels.append(text)
            if text == LABELS[self.case] and self.preview is None and bus.osd_rmask & 8:
                raster = rgb_preview((20, 52, 164), (), 0, 0, 0)
                self.preview = b.MODEL["composite_guest_osd"](raster, bus, 640, 448)
        result = super().poll(bus, cycle, remote_ready, log)
        bus.scan_status[0] |= 0x80002000
        bus.scan_meter = 0x80e0d0c0
        self.pio = bus.pio_output
        return result


if __name__ == "__main__":
    firmware, output = map(Path, sys.argv[1:3])
    if suffix_of(firmware) not in PASSIVE_HINTS:
        LABELS["offset"] = "Try Auto Tune"
    rgb = suffix_of(firmware) in RGB_PHASE
    fixture = Path(__file__).with_name("breakrev-rgb.txt" if rgb else "breakrev-2700.txt")
    if rgb:
        # Earlier LAB images share the same seven-byte suffix.
        updated = suffix_of(firmware) in PHASE_LABELS and "--legacy" not in sys.argv[3:]
        LABELS["center"] = "Local peak" if updated else "Phase looks OK"
        if updated:
            LABELS["equal"] = "Inconclusive"
    table = [list(map(int, row.split())) for row in
             fixture.read_text().splitlines()[:32]]
    for case, label in LABELS.items():
        probe = Status(case, table)
        folder = output / case
        folder.mkdir(parents=True, exist_ok=True)
        run_fast(firmware, probe, folder, frames=180)
        print(case, probe.labels, probe.taps, probe.settings, flush=True)
        assert probe.labels == ["Checking phase", label]
        assert len(probe.settings) == 1 and not probe.pio >> 25
        if case in ("center", "offset", "equal"):
            assert probe.taps == [0, 1, 2, 0, 2, 1, 0]
        assert probe.alert_seen == (case=="offset")
        assert probe.preview is not None
        (folder / "status.ppm").write_bytes(probe.preview)
