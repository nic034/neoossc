"""OSSC v1.12 RTL-derived DIGITAL pin witness, not full HDL/analog/HDMI PHY."""
from pathlib import Path
import runpy
import unittest

m = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                       "tools" / "neoossc_riscv_bench.pyw"))


def setup_bus():
    bus = m["Ossc112Bus"]()
    # h_total=12, active=6, HS=2, back=1;
    # v_total=8, active=3, VS=1, back=1; viewport 6x3.
    bus.access(0x22018, 4, write=(2 << 24) | (6 << 12) | 12)
    bus.access(0x2201c, 4, write=(3 << 20) | (8 << 9) | 1)
    bus.access(0x22020, 4, write=1 | (1 << 4))
    bus.access(0x22024, 4, write=6 | (3 << 12))
    return bus


def feed_two_frames(bus):
    for frame in range(2):
        for y in range(8):
            for x in range(12):
                hs, vs = (0 if x < 2 else 1), (0 if y == 0 else 1)
                de = int(3 <= x < 9 and 2 <= y < 5)
                bus.feed_tvp_parallel((x * 10, y * 20, 123), hs, vs, de)


class PinTests(unittest.TestCase):
    def test_digital_input_periods_and_mmio_status(self):
        bus = setup_bus()
        feed_two_frames(bus)
        v = bus.video_pin
        self.assertEqual(v.input_htotal, 12)
        self.assertEqual(v.input_vtotal, 8)
        self.assertEqual(bus.access(0x22000,4) & 2047, 8)
        self.assertTrue(bus.access(0x22000,4) & (1 << 12))
        # Field count cannot be derived from 27MHz CLK_MEAS by this witness.
        self.assertEqual(bus.access(0x22004,4), 0)
        self.assertEqual(bus.access(0x22008,4), 0)

    def test_fpga_to_hdmi_parallel_timing_and_rgb(self):
        bus = setup_bus()
        feed_two_frames(bus)
        samples = [bus.clock_hdmi_parallel() for _ in range(12 * 8 + 13)]
        active = [p for p in samples if p["DE"]]
        self.assertEqual(len(active),18)
        self.assertEqual((active[0]["R"],active[0]["G"],active[0]["B"]),
                         (30,40,123))
        self.assertEqual((active[-1]["R"],active[-1]["G"],active[-1]["B"]),
                         (80,80,123))
        self.assertEqual(samples[13]["HS"],0)  # first clock of line 0
        self.assertEqual(samples[13]["VS"],0)  # first line VS is active-low
        self.assertEqual(samples[40]["DE"],1) # x=3,y=2 + 13 regs
        self.assertEqual(samples[40]["provenance"],
                         "RTL_TIMING_EQUATIONS_IDEALIZED_RGB_PARALLEL_ONLY")

    def test_osd_overlay_replaces_parallel_rgb(self):
        bus = setup_bus()
        feed_two_frames(bus)
        samples = [bus.clock_hdmi_parallel(osd_enable=True,osd_color=0b101)
                   for _ in range(14)]
        self.assertEqual(tuple(samples[-1][name] for name in ("R","G","B")),
                         (255,0,255))

    def test_invalid_timing_fails_closed(self):
        bus = m["Ossc112Bus"]()
        with self.assertRaises(m["RiscvFault"]):
            bus.clock_hdmi_parallel()

    def test_crt_mask_and_scanline_not_falsely_claimed(self):
        bus = setup_bus()
        bus.access(0x22030, 4, write=1)  # RTL scanline configuration
        with self.assertRaises(m["RiscvFault"]):
            bus.clock_hdmi_parallel()

    def test_interlace_phase_rejected(self):
        bus = setup_bus()
        bus.access(0x2201c, 4, write=(1 << 31) | (3 << 20) | (8 << 9) | 1)
        with self.assertRaises(m["RiscvFault"]):
            bus.clock_hdmi_parallel()

    def test_full_neo_geo_aes_early_and_late_digital_timing(self):
        for master, expected in ((24_000_000, 59.185606),
                                 (24_167_829, 59.599484)):
            bus = setup_bus()
            report = bus.inject_neogeo_aes_digital(master_clock_hz=master,frames=2)
            self.assertEqual(report["pixels_per_line"],384)
            self.assertEqual(report["active_size"],[320,224])
            self.assertEqual(bus.video_pin.input_htotal,384)
            self.assertEqual(bus.video_pin.input_vtotal,264)
            self.assertEqual(bus.video_pin.input_pixels,320*224*2)
            self.assertEqual(len(bus.video_pin.src_rows),224)
            self.assertEqual(bus.access(0x22000,4) & 2047,264)
            self.assertAlmostEqual(report["nominal_vertical_hz"],expected,places=4)
            self.assertFalse(report["tvp7002_analog_sync_separator_emulated"])

    def test_unverified_neo_geo_clock_refused(self):
        bus = setup_bus()
        with self.assertRaises(m["RiscvFault"]):
            bus.inject_neogeo_aes_digital(master_clock_hz=25_000_000,frames=2)
        with self.assertRaises(m["RiscvFault"]):
            bus.inject_neogeo_aes_digital(master_clock_hz=24_000_000,frames=1)

    def test_it6613_parallel_clock_rates_are_computed_not_measured(self):
        bus = setup_bus()
        rate = bus.analyze_hdmi_parallel_timing(96_000)
        self.assertEqual(rate["nominal_horizontal_hz"], 8000)
        self.assertEqual(rate["nominal_vertical_hz"], 1000)
        self.assertEqual(rate["active_size"], [6,3])
        self.assertFalse(rate["physical_clock_measured"])
        self.assertFalse(rate["it6613_configuration_verified"])
        self.assertFalse(rate["tmds_emulated"])

    def test_bad_pixel_clock_cannot_claim_hdmi_timings(self):
        bus = setup_bus()
        for value in (0, -1, float('nan'), float('inf'), "6000000", True):
            with self.assertRaises(m["RiscvFault"]):
                bus.analyze_hdmi_parallel_timing(value)

    def test_no_claim_of_tvp_adc_fpga_or_tmds(self):
        bus = setup_bus()
        feed_two_frames(bus)
        info = bus.summary()
        self.assertFalse(info["input_adc_emulated"])
        self.assertFalse(info["fpga_video_emulated"])
        self.assertFalse(info["hdmi_emulated"])
        self.assertFalse(info["video_pin"]["it6613_tmds_serialized"])
        self.assertFalse(info["video_pin"]["flash_permission"])


if __name__ == "__main__":
    unittest.main()
