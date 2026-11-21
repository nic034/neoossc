"""Synthetic fixtures for the capture comparator, separate from board evidence."""

import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from compare_board import compare, compare_symbol_line, compare_tvp_line, decode_active_word


def pulse_rows(signal, period, width, count, active):
    for index in range(count):
        start = index * period
        yield (start, signal, active)
        yield (start + width, signal, 1 - active)


def write_capture(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("time_ps", "signal", "level"))
        writer.writerows(sorted(rows))


class CaptureComparisonTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.board = self.root / "board.csv"
        common = [*pulse_rows("tvp_hs", 1000, 80, 110, 0),
                  *pulse_rows("tvp_vs", 20000, 1500, 5, 0)]
        sim = common + [*pulse_rows("parallel_hs", 500, 60, 210, 0),
                        *pulse_rows("parallel_vs", 20000, 1600, 5, 0),
                        *pulse_rows("parallel_de", 500, 350, 210, 1)]
        self.board_rows = common + [*pulse_rows("tmds_hs", 500, 60, 210, 0),
                                    *pulse_rows("tmds_vs", 20000, 1600, 5, 0),
                                    *pulse_rows("tmds_de", 500, 350, 210, 1),
                                    *pulse_rows("rgbs_csync", 1000, 80, 110, 0),
                                    *pulse_rows("tvp_dataclk", 10, 5, 40, 1)]
        self.metadata = {"source": "hardware", "pcb_revision": "1.8", "mode": "av1",
                         "acquisition_id": "synthetic-fixture-for-comparator-schema",
                         "instrument": "test-fixture", "firmware_cpu_sha256": "a" * 64,
                         "timing_tolerance_ppm": 0, "edge_uncertainty_ps": 0,
                         "hardware_window_ps": [0, 110000], "pixel_repetition": 1,
                         "active_levels": dict.fromkeys(
                             ("rgbs_csync", "tvp_hs", "tvp_vs", "tmds_hs", "tmds_vs"), 0)}
        simulation = {"pass": True, "mode": "av1", "av1_digital_lock": True,
                      "firmware_sha256": "a" * 64, "stable_window_ps": [0, 110000],
                      "it6613_register_model": {"pixel_repetition": 1},
                      "totals": {"last_tvp_dataclk_period_ps": 10, "last_output_pclk_period_ps": 5}}
        write_capture(self.root / "edges.csv", sim)
        (self.root / "cosim.json").write_text(json.dumps(simulation))

    def make_board(self, tmds_period):
        write_capture(self.board, self.board_rows + list(pulse_rows("tmds_clock", tmds_period, 2, 40, 1)))
        self.metadata["capture_sha256"] = hashlib.sha256(self.board.read_bytes()).hexdigest()

    def test_clock_comparison_pass_and_mismatch(self):
        self.make_board(5)
        self.assertTrue(compare(self.root, self.board, self.metadata)["timing_match"])
        self.make_board(6)
        result = compare(self.root, self.board, self.metadata)
        self.assertFalse(result["timing_match"])
        self.assertEqual(result["metrics"]["tmds_clock_period_ps"]["delta"], 1)

    def test_reject_wrong_firmware_checksum_and_synthetic_origin(self):
        self.make_board(5)
        self.metadata["firmware_cpu_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "same decoded firmware"):
            compare(self.root, self.board, self.metadata)
        self.metadata["firmware_cpu_sha256"] = "a" * 64
        self.metadata["capture_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "checksum"):
            compare(self.root, self.board, self.metadata)
        self.metadata["source"] = "synthetic"
        with self.assertRaisesRegex(ValueError, "hardware capture"):
            compare(self.root, self.board, self.metadata)

    def test_tmds_decoder_and_distinct_word_and_pixel_deltas(self):
        self.assertEqual(decode_active_word(0x100), 0)
        self.assertEqual(decode_active_word(0x200), 255)
        with self.assertRaisesRegex(ValueError, "active video"):
            decode_active_word(0b1101010100)
        reference = self.root / "reference.csv"
        reference.write_text("x,y,rgb,d0,d1,d2\n0,1,255,512,256,256\n")
        capture = self.root / "words.csv"
        capture.write_text("x,y,d0,d1,d2\n0,1,512,1023,256\n")
        self.metadata["symbol_capture_sha256"] = hashlib.sha256(capture.read_bytes()).hexdigest()
        result = compare_symbol_line(reference, capture, self.metadata)
        self.assertEqual((result["different_words"], result["different_pixels"]), (1, 0))

    def test_tvp_rgb_channel_deltas(self):
        reference = self.root / "reference.csv"
        reference.write_text("x,r,g,b\n0,255,0,0\n1,0,255,0\n")
        capture = self.root / "tvp.csv"
        capture.write_text("x,r,g,b\n0,244,1,2\n1,0,255,0\n")
        self.metadata.update(tvp_capture_sha256=hashlib.sha256(capture.read_bytes()).hexdigest(),
                             tvp_rgb_tolerance_lsb=4)
        result = compare_tvp_line(reference, capture, self.metadata)
        self.assertEqual(result["samples_outside_tolerance"], 1)
        self.assertEqual(result["max_error_rgb_lsb"], [11, 1, 2])
        self.assertEqual(result["mean_error_rgb_lsb"], [5.5, 0.5, 1])


if __name__ == "__main__":
    unittest.main()
