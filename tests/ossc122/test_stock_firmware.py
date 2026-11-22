"""Regression against the two official OSSC Classic 1.22-aud assets."""

import os
from pathlib import Path
import runpy
import struct
from types import SimpleNamespace
import unittest
import zlib

BENCH = runpy.run_path(str(Path(__file__).resolve().parents[2] / "tools/neoossc_riscv_bench.pyw"))
ASSETS = os.environ.get("NEOOSSC_122_ASSET_DIR")
BIN = "ossc_1.22-aud.bin"
JIC = "ossc_1.22-aud.jic"


class TimerBusTests(unittest.TestCase):
    def test_avalon_timer_word_and_halfword_access(self):
        bus = BENCH["Ossc122Bus"](b"", 32)
        bus.write(0x20008, 4, 0xDEAD1234)
        bus.write(0x2000A, 2, 0xF00D)
        bus.write(0x20009, 1, 0x56)
        self.assertEqual(bus.read(0x20008, 4), 0x5634)
        self.assertEqual(bus.read(0x2000A, 2), 0)
        bus.write(0x20004, 4, 0x04)
        bus.clock_guest(1)
        bus.write(0x20018, 4, 0)
        self.assertEqual(bus.read(0x20018, 2), 0x5615)
        with self.assertRaises(BENCH["RiscvFault"]):
            bus.read(0x20027, 2)
        with self.assertRaises(BENCH["RiscvFault"]):
            bus.read(0x20028, 4)


@unittest.skipUnless(ASSETS, "Set NEOOSSC_122_ASSET_DIR to the official .bin and .jic assets")
class StockFirmwareTests(unittest.TestCase):
    def setUp(self):
        self.bin = Path(ASSETS) / BIN
        self.jic = Path(ASSETS) / JIC

    def load(self, path):
        return BENCH["load_ossc122_cpu"](path, timer_scale=32)

    def test_identical_factory_flash_and_real_reset_instruction(self):
        extract = BENCH["inspect_ossc122_cpu_image"]
        flash_bin, info_bin = extract(self.bin.read_bytes())
        flash_jic, info_jic = extract(self.jic.read_bytes())
        self.assertEqual(flash_bin, flash_jic)
        self.assertEqual(info_bin["app_sha256"], info_jic["app_sha256"])
        self.assertEqual(info_bin["app_bytes"], 74360)
        cpu = self.load(self.bin)
        self.assertEqual(cpu.run_until(1, (0x02050080,))["status"], "BREAKPOINT")
        self.assertEqual(cpu.steps, 0)
        self.assertEqual(cpu.step(), 0x02050090)

    def test_modified_image_with_valid_crcs_cannot_execute(self):
        image = bytearray(self.bin.read_bytes())
        image[-1] ^= 1
        struct.pack_into(">I", image, 22, zlib.crc32(image[512:]))
        struct.pack_into(">I", image, 508, zlib.crc32(image[:26]))
        self.assertEqual(BENCH["inspect_ossc_bin"](image)["integrity"], "PASS")
        with self.assertRaisesRegex(BENCH["FirmwareError"], "publication officielle"):
            BENCH["inspect_ossc122_cpu_image"](image)

    def test_unknown_mmio_and_writes_cannot_modify_the_factory_flash(self):
        cpu = self.load(self.bin)
        bus = cpu.bus
        with self.assertRaisesRegex(BENCH["RiscvFault"], "read-only"):
            bus.write(0x02050080, 4, 0)
        with self.assertRaisesRegex(BENCH["RiscvFault"], "flash CSR"):
            bus.write(0x2011C, 4, 0x000003D8)
        with self.assertRaisesRegex(BENCH["RiscvFault"], "1.22 RAM"):
            bus.read(0x00014000, 4)
        self.assertEqual(bus.read(0x02050080, 4, fetch=True), 0x0100006F)

    def test_boot_both_containers_and_navigate_real_menu_commands(self):
        paths = (self.bin, self.jic)
        reports = [self.load(path).run(1_000_000) for path in paths]
        for result in reports:
            self.assertTrue(result["firmware_1_22_booted"])
            self.assertFalse(result["firmware_1_12_booted"])
            self.assertIsNone(result["blocked_reason"])
            self.assertEqual(result["avalon"]["lcd"]["lines"], (" OSSC fw. 1.22  ", "2014-2026  marqs"))
        self.assertEqual(reports[0]["trace"], reports[1]["trace"])
        self.assertEqual(reports[0]["registers"], reports[1]["registers"])
        cpu = self.load(self.bin)
        cpu.run(1_000_000)
        for key, lcd in (("m", "Video in opt."), ("Down", "Sync opt."),
                         ("Return", "Analog sync LPF"), ("Escape", "Sync opt.")):
            self.assertTrue(cpu.bus.press_remote(key))
            cpu.bus.tick()
            result = cpu.run(80_000)
            self.assertIsNone(result["blocked_reason"])
            self.assertTrue(result["menu_active"])
            self.assertTrue(result["avalon"]["lcd"]["lines"][0].startswith(lcd))
            self.assertTrue(cpu.bus.has_guest_osd())
            cpu.bus.tick()
            cpu.run(80_000)
            cpu.bus.tick()

    @unittest.skipUnless(os.environ.get("NEOOSSC_TEST_GUI"), "Set NEOOSSC_TEST_GUI for Tk integration")
    def test_gui_power_reset_keys_and_actual_guest_display(self):
        app = BENCH["BenchUI"]()
        try:
            app.update()
            self.assertTrue(app._load_firmware(str(self.bin)))
            app.toggle_power()
            self.assertTrue(app.cpu_active)
            self.assertEqual(app.cpu.pc, 0x02050080)
            self.assertIsNone(app.cpu.run(1_000_000)["blocked_reason"])
            app._update_menu()
            self.assertEqual(app.lcd_a.cget("text").strip(), "OSSC fw. 1.22")
            self.assertEqual(app._key(SimpleNamespace(widget=app, keysym="m")), "break")
            app.cpu.bus.tick()
            self.assertIsNone(app.cpu.run(80_000)["blocked_reason"])
            app._update_menu()
            app._render_video()
            self.assertIn("Video in opt.", app.menu_list.get(0))
            self.assertIn("OSD DU FIRMWARE", app.video.itemcget(app.screen_caption, "text"))
            app.reset_guest_cpu()
            self.assertEqual(app.cpu.pc, 0x02050080)
            self.assertEqual(app.cpu.steps, 0)
            self.assertFalse(app.cpu_active)
            app.toggle_power()
            self.assertFalse(app.powered)
        finally:
            app.destroy()


if __name__ == "__main__":
    unittest.main()
