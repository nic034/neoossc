"""Exercise all four Infos pages through the production firmware menu."""
from pathlib import Path
import sys
from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import cell, RIGHT, BACK
from fast_session import rgb_preview

LEFT = 0x3ead


class Infos(b.Controls):
    def __init__(self, path):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.path = path
        self.edid_fixture = False
        self.actions = [(b.KEY_MENU, "home")]
        self.actions += [(b.KEY_DOWN, "home") for _ in range(8)]
        self.actions += [(b.KEY_OK, "av1"), (RIGHT, "sync"),
                         (RIGHT, "hdmi"), (RIGHT, "system"),
                         (RIGHT, "credits"), (LEFT, "system"),
                         (BACK, "home"),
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
            assert cell(bus, 8, 0) == "Infos"
            assert bus.osd_lmask == bus.osd_rmask and bus.osd_lmask & 511 == 511, (step, hex(bus.osd_lmask), hex(bus.osd_rmask))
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
        if step == "credits":
            assert cell(bus, 2, 1) == "Markus Hiienkari"
            assert cell(bus, 9, 1) == "nic034/neoossc"
            assert cell(bus, 10, 1) == "x.com/nic0344"
            assert cell(bus, 13, 1) == "delta-island.com"
        raster = rgb_preview((20, 32, 54), (), 0, 0, 0)
        image = b.MODEL['composite_guest_osd'](raster, bus, 640, 448)
        (self.path / f"infos-{step}.ppm").write_bytes(image)


if __name__ == "__main__":
    firmware, folder = map(Path, sys.argv[1:])
    folder.mkdir(parents=True, exist_ok=True)
    probe = Infos(folder)
    run_fast(firmware, probe, folder, frames=490)
    assert not probe.actions and not probe.last
    print("PASS Infos AV1, sync, HDMI/EDID, system/audio, credits and Back")
