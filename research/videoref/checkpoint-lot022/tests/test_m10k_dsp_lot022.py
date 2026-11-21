import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
sys.path.insert(0, str(ROOT / "src"))

from audit_m10k_dsp_lot022 import decode_initial, read_output_bit
from run_m10k_dsp_lot022 import MixedWidthMemory, load_memory_dsp, memory_demo
from run_video_dsp_lot021 import video_demo


class MemoryDspTests(unittest.TestCase):
    def test_all_five_native_images_and_wires(self):
        report = json.loads((RESULTS / "m10k_dsp_lot022.json").read_text())
        for side, evidence in report["variants"].items():
            self.assertEqual(len(evidence["blocks"]), 2 if side == "ce" else 3)
            self.assertEqual(evidence["native_scoped_edges_checked"], 96 if side == "ce" else 126)
            edges = []
            for block in evidence["blocks"].values():
                self.assertEqual(block["raw_ram_words_hex"], ["ffffffffff"] * 256)
                self.assertEqual(block["initial_words_hex"], ["0000000000"] * 256)
                edges.extend(block["outputs"])
            self.assertEqual(len(edges), 16)
            for edge in edges:
                self.assertEqual((edge["origin_driver"]["invert"], edge["route_parity"], edge["total_invert"]),
                                 (1, 1, 0))

    def test_initialization_matches_nextpnr_bit_permutation(self):
        all_ones = (1 << 40) - 1
        self.assertEqual(decode_initial(all_ones), 0)
        self.assertEqual(decode_initial(0), all_ones)
        for part, lane in enumerate((0, 2, 1, 3)):
            for bit in range(10):
                self.assertEqual(decode_initial(all_ones ^ (1 << (4 * bit + lane))),
                                 1 << (part * 10 + bit))
        self.assertEqual(read_output_bit("M10K.062.016:DATAAOUT.19"), 19)
        self.assertEqual(read_output_bit("M10K.062.016:DATABOUT.0"), 20)

    def test_narrow_writes_and_registered_wide_reads(self):
        memory = MixedWidthMemory([0] * 256)
        capture = memory.prepare({"read_capture": 255})
        self.assertEqual(capture.output, (0, 0, 0, 0))
        self.assertEqual(memory.output, (None,) * 4)
        memory.apply(capture)
        for i, value in enumerate((0x101, 0x202, 0x303, 0x3FF)):
            write = memory.prepare({"write": {"address": 1020 + i, "data": value}})
            memory.apply(write)
            self.assertEqual(memory.output, (0, 0, 0, 0))
        read = memory.prepare({"read_capture": 255, "write": {"address": 0, "data": 1}})
        self.assertFalse(read.collision)
        self.assertEqual(read.output, (0x101, 0x202, 0x303, 0x3FF))

    def test_collision_is_visible_and_write_survives(self):
        memory = MixedWidthMemory([0] * 256)
        collision = memory.prepare({"read_capture": 0, "write": {"address": 1, "data": 73}})
        self.assertTrue(collision.collision)
        self.assertEqual(collision.output, (None,) * 4)
        memory.apply(collision)
        self.assertEqual(memory.prepare({"read_capture": 0}).output, (0, 73, 0, 0))
        memory.apply(memory.prepare({"write": {"address": 2, "data": None}}))
        self.assertEqual(memory.prepare({"read_capture": 0}).output, (0, 73, None, 0))
        self.assertEqual(memory.prepare({"read_capture": None}).output, (None,) * 4)

    def test_invalid_memory_stimuli_do_not_commit_writes(self):
        model = load_memory_dsp(RESULTS, "ce")
        first, second = model.blocks
        with self.assertRaises(ValueError):
            model.step({"m10k_transactions": {first: {"write": {"address": 0, "data": 7}},
                                             second: {"read_capture": 256}}})
        self.assertEqual(model.blocks[first].rows[0], (0, 0, 0, 0))
        with self.assertRaisesRegex(ValueError, "M10K outputs are produced"):
            model.step({"next_dsp_source_levels": {next(iter(model.memory_sources)): 1}})

    def test_stock_routing_ce_and_pro_capture_order(self):
        cases = {"ce": ("M10K.062.017", "DSP.066.017", 3, 1, 1),
                 "pro": ("M10K.049.018", "DSP.054.016", 1, 4, 4)}
        for side, (memory, dsp, address, input_word, expected_a) in cases.items():
            model = load_memory_dsp(RESULTS, side)
            step = video_demo(model.dsp)[1]
            step["next_dsp_source_levels"] = {name: bit for name, bit in step["next_dsp_source_levels"].items()
                                              if name not in model.memory_sources}
            model.step({"m10k_transactions": {name: {"read_capture": 0} for name in model.blocks},
                        "downstream_aclr": dict.fromkeys(model.dsp.parent.fanout.resets, 1),
                        "next_dsp_aclr": dict.fromkeys(model.dsp.registered_tiles, 1)})
            model.step({"m10k_transactions": {memory: {"write": {"address": address, "data": input_word}}},
                        "next_dsp_aclr": dict.fromkeys(model.dsp.registered_tiles, 0)})
            captured = model.step({**step, "m10k_transactions": {memory: {"read_capture": 0}}})
            result = captured["next_dsp_datapath"][dsp]["0"]
            self.assertEqual(result["datain"]["a"], expected_a)
            self.assertEqual(result["multiplier_input"]["a"], 0 if side == "pro" else expected_a)
            later = model.step(step)["next_dsp_datapath"][dsp]["0"]
            self.assertEqual(later["multiplier_input"]["a"], expected_a)
            self.assertEqual(later["product_bits37"], expected_a * later["multiplier_input"]["b"])

    def test_archived_traces_replay_exactly(self):
        for side in ("ce", "pro"):
            model = load_memory_dsp(RESULTS, side)
            trace = json.loads((RESULTS / f"{side}_m10k_dsp_trace_lot022.json").read_text())["trace"]
            frames = memory_demo(model)
            self.assertEqual(frames, [item["inputs"] for item in trace])
            for step, record in zip(frames, trace, strict=True):
                outputs = model.step(step)
                self.assertEqual(json.loads(json.dumps(outputs)), record["outputs"])


if __name__ == "__main__":
    unittest.main()
