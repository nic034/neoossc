"""Exercise all five Infos pages through the production firmware menu."""
import json
from pathlib import Path
import sys
from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import cell, RIGHT, BACK
from fast_session import rgb_preview

LEFT = 0x3ead


class Infos(b.Controls):
    def __init__(self, path, logic=None):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.path = path
        self.logic = logic
        self.edid_fixture = False
        self.actions = [(b.KEY_MENU, "home"), (b.KEY_UP, "home"),
                        (b.KEY_OK, "diagnostics"), (b.KEY_DOWN, "diagnostics"),
                        (b.KEY_OK, "av1"), (RIGHT, "sync"),
                         (RIGHT, "hdmi"), (RIGHT, "system"),
                         (RIGHT, "credits"), (LEFT, "system"),
                         (BACK, "diagnostics"), (BACK, "home"),
                         (BACK, "closed")]
        self.next = 130
        self.last = None

    def poll(self, bus, cycle, remote_ready, log):
        if not self.edid_fixture:
            # Explicitly model an absent DDC sink. The generic I2C register
            # shadow intentionally traps on unknown IT6613 status reads.
            bus.chips['IT6613'].registers.update({
                (0, 0x06): 0, (0, 0x16): 0x20,
                (0, 0x04): 0, (0, 0x20): 0, (0, 0x10): 0,
            })
            self.edid_fixture = True
        frame = round(cycle*FPS/CLOCK_HZ)
        if frame >= self.next and remote_ready:
            if self.last:
                self.check(bus, self.last)
                self.last = None
            if self.actions:
                key, self.last = self.actions.pop(0)
                self.remote.put_nowait(key)
                self.next = frame + 16
        return super().poll(bus, cycle, remote_ready, log)

    def check(self, bus, step):
        if step == "closed":
            assert not bus.osd_config & 4
            return
        assert bus.osd_config & 4
        if step == "home":
            assert cell(bus, 7, 0) == "Diagnostics >"
            assert bus.osd_lmask == bus.osd_rmask == 255, (step, hex(bus.osd_lmask), hex(bus.osd_rmask))
            return
        if step == "diagnostics":
            assert cell(bus, 0, 0) == "Signal Check"
            assert cell(bus, 1, 0) == "Infos"
            assert bus.osd_lmask == bus.osd_rmask == 3
            return
        expected = {"av1": ("AV1 / SCART", "INFO 1/5"),
                    "sync": ("SYNC / QUALITY", "INFO 2/5"),
                    "hdmi": ("HDMI OUTPUT", "INFO 3/5"),
                    "system": ("SYSTEM / AUDIO", "INFO 4/5"),
                    "credits": ("CREDITS", "INFO 5/5")}[step]
        assert cell(bus, 0, 0) == expected[0], (step, cell(bus, 0, 0))
        assert cell(bus, 0, 1) == expected[1], (step, cell(bus, 0, 1))
        assert bus.osd_lmask == bus.osd_rmask == (1 << 19) - 1
        assert cell(bus, 18, 0) == "< Prev OK Read"
        if step == "system" and self.logic is not None:
            total = self.logic["capacity"]
            free = total - self.logic["used"]
            percent = (free * 10000 + total // 2) // total
            assert cell(bus, 13, 0) == "FPGA LE free"
            assert cell(bus, 13, 1) == f"{free} / {total}"
            assert cell(bus, 14, 0) == "FPGA free (%)"
            assert cell(bus, 14, 1) == f"{percent // 100}.{percent % 100:02d}%"
        if step == "credits":
            assert cell(bus, 2, 1) == "Markus Hiienkari"
            assert cell(bus, 9, 1) == "nic034/neoossc"
            assert cell(bus, 10, 1) == "x.com/nic0344"
            assert cell(bus, 13, 1) == "delta-island.com"
        raster = rgb_preview((20, 32, 54), (), 0, 0, 0)
        image = b.MODEL['composite_guest_osd'](raster, bus, 640, 448)
        (self.path / f"infos-{step}.ppm").write_bytes(image)


if __name__ == "__main__":
    firmware, folder = map(Path, sys.argv[1:3])
    logic = None
    if len(sys.argv) > 3:
        report = json.loads(Path(sys.argv[3]).read_text())
        logic = report["quartus_resources"]["fitted_resources"]["logic_elements"]
    folder.mkdir(parents=True, exist_ok=True)
    probe = Infos(folder, logic)
    run_fast(firmware, probe, folder, frames=490)
    assert not probe.actions and not probe.last
    print("PASS Infos AV1, sync, HDMI/EDID, system/audio, credits and Back")
    if logic is not None:
        print(f'PASS system FPGA LE free: {logic["capacity"] - logic["used"]} / {logic["capacity"]}')
