# SPDX-License-Identifier: GPL-3.0-or-later
"""N2 wire format, LCD, command line and optional photo tests."""

from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from analyze_sync_qr import decode, describe, scan_photo

OSD = Path(__file__).with_name("osd-example.png")
LOSS = "N2-4AIHN2QRAAMAYDCCDOTID5"
STEADY = "N2-NQIIN2NAPUMAYDCCDOTID5"
EXTENDED = ("N3-4AIHN2QRAAN5YDCCDOTQDN6ACQASTOTQDOTQDAAAAAAAQAAAAAAAAAAAAAPAFUBDUGGBUL"
            "AIBAEYA4ABEAQAOIGWIKRIAAAAAB4AIOAXOAAABAJMERUTHKQ")
EXTENDED_LIMIT = ("N3-4AIHN2QRAAN5YDCCDOTQDN6ACQASTOTQDOTQDAAAAAAAQIECCAAAAAAAAA6AFUEHAGGBUL"
                  "AID2AAA4ABEAZQOIGWIKRIAAAAAB4AIOC5YAAABAJMERUY76Q")


def fixture(flags, lines, ticks, *, lost=False, stable_bits=0, have_stable=False):
    """Synthetic timing vectors, with distinct H total, tolerance and pulse width."""
    bits = (f"{int(lost):01b}{int(have_stable):01b}{flags:07b}{lines:011b}{ticks:020b}"
            f"{108:08b}{864:012b}{65:07b}{stable_bits:043b}")
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    return "N2-" + "".join(alphabet[int(bits[i:i+5], 2)] for i in range(0, 110, 5))


class DiagnosticTests(unittest.TestCase):
    def test_extended_controller_vector(self):
        report = decode(EXTENDED)
        self.assertEqual(report["format"], "N3")
        self.assertEqual(report["event"], "sync_lost")
        self.assertEqual(report["health"]["duration_s"], 60)
        self.assertEqual(report["health"]["sync_drops"], 1)
        self.assertEqual(report["input_settings"]["sampler_phase"], 12)
        self.assertEqual(report["output"]["tx_mode"], "HDMI_YCbCr444")
        self.assertEqual(report["output"]["ycbcr_setting"], "Auto")
        self.assertEqual(report["output"]["v_active"], 720)
        self.assertEqual(report["output"]["h_frontporch"], 40)
        self.assertEqual(report["sink_edid"]["preferred_height"], 2160)
        self.assertTrue(report["sink_edid"]["pq"])
        self.assertEqual(report["sink_edid"]["cta_ycbcr444"], 1)
        self.assertEqual(report["sink_edid"]["cta_ycbcr422"], 0)
        self.assertEqual(report["firmware"]["suffix_tag_crc16"], "1234")
        at_limit = decode(EXTENDED_LIMIT)
        self.assertEqual(at_limit["input_settings"]["frame_x_bias"], 32)
        self.assertEqual(at_limit["input_settings"]["frame_y_bias"], 32)
        self.assertEqual(at_limit["input_settings"]["crop_left"], 16)
        self.assertEqual(at_limit["input_settings"]["crop_right"], 16)
        self.assertEqual(at_limit["output"]["v_synclen"], 15)
        self.assertEqual(at_limit["output"]["h_backporch"], 1024)
        self.assertEqual(at_limit["output"]["h_total_adj"], 19)
        self.assertEqual(at_limit["sink_edid"]["preferred_hz_x100"], 24000)
        # Five fragments remain readable from the LCD when HDMI is black.
        lcd = "\n".join(EXTENDED[i:i+16] + "\n" +
                        EXTENDED[i+16:i+28] + f" {(i//28)+1}/5"
                        for i in range(0, len(EXTENDED), 28))
        self.assertEqual(decode(lcd), report)
        for bad in (EXTENDED[:-1] + "B", EXTENDED[:-3] + "B" + EXTENDED[-2:]):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_partial_report(self):
        report = decode(EXTENDED)
        self.assertIn("Window statistics continue", describe(report))
        report["health"].update(good_samples=1023, good_samples_at_limit=True)
        report["sink_edid"].update(cta_valid=False, preferred_width=0)
        report.update(event="no_loss_recorded", loss_recorded=False)
        text = describe(report)
        self.assertIn("1023+ good samples", text)
        self.assertIn("preferred timing unavailable", text)
        self.assertIn("HDR capabilities are unknown", text)
        self.assertNotIn("No loss recorded", text)
        self.assertNotIn("PQ False", text)

    def test_n4_hdr_and_hpll2x_vector(self):
        # Captured from the production C encoder after adding four fields.
        token = ("N4-4AIHN2QRAAN5YDCCDOTQDN6ACQASTOTQDOTQDAAAAAAAQAAAAAAAAAAAAAPAFUBDUGGBUL"
                 "AIBAEYA4ABEAQAOIGWIKRIAAAAAB4AIOAXOAAABAJMERU77MW")
        report = decode(token)
        self.assertEqual(report["format"], "N4")
        self.assertEqual(report["output"]["hdr_selected"], "HLG")
        self.assertEqual(report["output"]["hdr_requested"], "HLG")
        self.assertTrue(report["input_settings"]["tvp_hpll2x"])
        self.assertFalse(report["output"]["pq_request"])
        self.assertIn("HDR flag selected HLG", describe(report))
        with self.assertRaises(ValueError):
            decode(token[:-1] + "A")
        self.assertEqual(decode(EXTENDED)["format"], "N3")

    def test_controller_c_vectors(self):
        # Literal outputs from tests/sync_transition/test_sync_diagnostic.c.
        report = decode("N2-4AIHN2QRAAN5YDCCDOTQDN")
        self.assertEqual(report["event"], "sync_lost")
        self.assertEqual(report["configured_h_total"], 445)
        self.assertEqual(report["stable_reference"]["field_ticks"], 0x6E9C0)
        self.assertEqual(report["stable_reference"]["hsync_ticks"], 109)
        self.assertEqual(report["sample"]["field_ticks"], 0x6EA11)
        for key in ("vertical_hz", "horizontal_hz", "hsync_us"):
            self.assertIsNone(report["sample"][key])
        absent = decode("N2-AEAAAAAAAAAAYAAAAAAAAA")
        self.assertEqual(absent["input"], "AV3")
        self.assertEqual(absent["event"], "no_valid_timing")
        self.assertIsNone(absent["stable_reference"])

    def test_lcd_and_progressive(self):
        self.assertEqual(decode(LOSS[:14] + "\n" + LOSS[14:] + " BACK"), decode(LOSS))
        report = decode(STEADY.lower())
        self.assertEqual(report["token"], STEADY)
        self.assertEqual(report["event"], "no_loss_recorded")
        self.assertEqual(report["input"], "AV1")
        self.assertTrue(report["wide_enabled"])
        self.assertEqual(report["line_tolerance"], 96)
        self.assertEqual(report["sample"], report["stable_reference"])
        self.assertAlmostEqual(report["sample"]["vertical_hz"], 27_000_000 / 453024)
        self.assertAlmostEqual(report["sample"]["hsync_us"], 125 / 27)

    def test_pal_fields(self):
        report = decode(fixture(14, 625, 540000))
        self.assertEqual(report["event"], "valid_without_stable_reference")
        self.assertEqual(report["sample"]["vertical_hz"], 50)
        self.assertEqual(report["sample"]["horizontal_hz"], 15625)
        self.assertIn("fields/s", describe(report))

    def test_wide_loss_and_recovery(self):
        ref = (6 << 39) | (264 << 28) | (453024 << 8) | 125
        token = fixture(72, 264, 453024, stable_bits=ref, have_stable=True, lost=True)
        self.assertEqual(decode(token)["event"], "wide_lock_lost")
        self.assertEqual(decode(fixture(120, 264, 453024))["event"], "recent_recovery")

    def test_reject_inconsistent_reports(self):
        for token in (LOSS[:-1], LOSS + "A", LOSS.replace("N2-", "N1-"), LOSS[:-1] + "0",
                      fixture(3, 0, 0), fixture(8, 264, 0), fixture(12, 264, 453024),
                      fixture(0, 0, 0, lost=True), fixture(0, 0, 0, stable_bits=1),
                      fixture(0, 0, 0, have_stable=True)):
            with self.subTest(token=token), self.assertRaises(ValueError):
                decode(token)

    def test_cli_offline_archive(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "report.json"
            cmd = [sys.executable, "-S", str(ROOT / "tools/analyze_sync_qr.py"), "-",
                   "--source", "AES 24 MHz", "--json", "--save", str(output)]
            result = subprocess.run(cmd, input=LOSS, text=True, capture_output=True, check=True)
            data = json.loads(result.stdout)
            self.assertEqual(data["source"], "AES 24 MHz")
            self.assertNotEqual(subprocess.run(cmd, input=STEADY, text=True, capture_output=True).returncode, 0)
            self.assertEqual(json.loads(output.read_text()), data)

    def test_extended_cli_archive(self):
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "philips-report.json"
            result = subprocess.run([
                sys.executable, "-S", str(ROOT / "tools/analyze_sync_qr.py"), EXTENDED,
                "--source", "Philips HDMI 1", "--json", "--save", str(output),
            ], text=True, capture_output=True, check=True)
            report = json.loads(result.stdout)
            self.assertEqual(report["source"], "Philips HDMI 1")
            self.assertEqual(report["output"]["tx_mode"], "HDMI_YCbCr444")
            self.assertEqual(report["sink_edid"]["cta_ycbcr444"], 1)
            self.assertEqual(json.loads(output.read_text()), report)

    @unittest.skipUnless(find_spec("PIL") and find_spec("zxingcpp"), "Install Pillow and zxing-cpp")
    def test_photo(self):
        from PIL import Image
        self.assertEqual(scan_photo(OSD), LOSS)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "phone.jpg"
            with Image.open(OSD) as img:
                img.convert("RGB").rotate(90, expand=True).save(path, quality=80)
            self.assertEqual(scan_photo(path), LOSS)
            Image.new("L", (400, 400), 255).save(path)
            with self.assertRaises(ValueError):
                scan_photo(path)


if __name__ == "__main__":
    unittest.main()
