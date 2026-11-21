import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
sys.path.insert(0, str(ROOT / "src"))

from run_alm_fanout_lot020 import load_fanout
from run_video_dsp_lot021 import load_video_dsp, unsigned_product, video_demo


def bit_list(value, width):
    return [(value >> index) & 1 for index in range(width)]


def shift_add(a, b):
    value = 0
    for bit in range(19):
        if b & (1 << bit):
            value += a << bit
    return value


class VideoDspTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((RESULTS / "video_dsp_lot021.json").read_text())
        cls.fanout = json.loads((RESULTS / "alm_fanout_lot020.json").read_text())

    def test_native_dsp_shapes_and_trimmed_operands(self):
        layouts = {"ce": {"DSP.066.017": ["0"], "DSP.066.019": ["0"]},
                   "pro": {"DSP.054.016": ["0", "1"]}}
        for side, doc in self.report.items():
            self.assertEqual(doc["native_scoped_edges_checked"], 68 if side == "ce" else 67)
            self.assertEqual(set(doc["tiles"]), set(layouts[side]))
            for tile, dsp in doc["tiles"].items():
                self.assertEqual(list(dsp["lanes"]), layouts[side][tile])
                for lane, spec in dsp["lanes"].items():
                    self.assertEqual(spec["input_register"], "BYPASS" if side == "ce" else "REG")
                    self.assertEqual(set(row["bit"] for row in dsp["outputs"].values()
                                         if str(row["lane"]) == lane), set(range(7, 20)))
                    for operand, routed, width in (("a", 8, 18), ("b", 12, 19)):
                        pins = spec["operands"][operand]
                        self.assertEqual(len(pins), width)
                        self.assertTrue(all("edge" in pin for pin in pins[:routed]))
                        self.assertTrue(all(pin["constant_with_mistral_default"] == 0 for pin in pins[routed:]))

    def test_unsigned_product_logic_and_unknowns(self):
        pairs = ((a, b) for a in (0, 1, 127, 255, (1 << 17), (1 << 18) - 1)
                 for b in (0, 1, 11, 4095, (1 << 18), (1 << 19) - 1))
        for a, b in pairs:
            self.assertEqual(unsigned_product(bit_list(a, 18), bit_list(b, 19)), shift_add(a, b))
        self.assertEqual(unsigned_product([0] * 18, [None] * 19), 0)
        self.assertIsNone(unsigned_product(bit_list(7, 18), [None] * 19))

    def test_replayed_demos_match_archive_and_keep_parent_outputs(self):
        for side in self.report:
            model = load_video_dsp(RESULTS, side)
            baseline = load_fanout(RESULTS, side)
            saved = json.loads((RESULTS / f"{side}_video_dsp_trace_lot021.json").read_text())
            frames = video_demo(model)
            self.assertEqual(frames, [entry["inputs"] for entry in saved["trace"]])
            for step, entry in zip(frames, saved["trace"], strict=True):
                output = model.step(step)
                self.assertEqual(json.loads(json.dumps(output)), entry["outputs"])
                for field, value in baseline.step(step).items():
                    self.assertEqual(output[field], value)
                for tile, spec in self.report[side]["tiles"].items():
                    for endpoint, mapping in spec["outputs"].items():
                        item = output["next_dsp_datapath"][tile][str(mapping["lane"])]
                        a = item["multiplier_input"]["a"]
                        b = item["multiplier_input"]["b"]
                        if a is not None and b is not None:
                            expected = (shift_add(a, b) >> mapping["bit"]) & 1
                            self.assertEqual(output["next_dsp_result_raw"][endpoint], expected)
                            for route in mapping["fanout"]:
                                self.assertEqual(output["next_dsp_routed_levels"][route["destination"]], 1 ^ expected)

    def test_pro_captures_holds_across_fronts_and_clears_without_clock(self):
        model = load_video_dsp(RESULTS, "pro")
        tile = "DSP.054.016"
        steps = video_demo(model)
        outputs = [model.step(step)["next_dsp_datapath"][tile] for step in steps[:5]]
        for lane in ("0", "1"):
            self.assertEqual(outputs[0][lane]["product_bits37"], 0)
            self.assertEqual(outputs[1][lane]["multiplier_input"], outputs[1][lane]["datain"])
            self.assertNotEqual(outputs[2][lane]["datain"], outputs[1][lane]["datain"])
            self.assertFalse(outputs[2][lane]["input_clock_edge"])
            self.assertTrue(outputs[3][lane]["input_clock_edge"])
            self.assertEqual(outputs[2][lane]["product_bits37"], outputs[1][lane]["product_bits37"])
            self.assertEqual(outputs[3][lane]["product_bits37"], outputs[1][lane]["product_bits37"])
            self.assertEqual(outputs[4][lane]["multiplier_input"], outputs[4][lane]["datain"])
            self.assertNotEqual(outputs[4][lane]["product_bits37"], outputs[3][lane]["product_bits37"])
        clear = model.step({"next_dsp_aclr": {tile: 1}})["next_dsp_datapath"][tile]
        self.assertEqual([clear[lane]["product_bits37"] for lane in ("0", "1")], [0, 0])

    def test_one_bank2_bit_reaches_ce_immediately_and_pro_on_front(self):
        selections = {"ce": "DSP.066.017", "pro": "DSP.054.016"}
        for side, tile in selections.items():
            model = load_video_dsp(RESULTS, side)
            lane = self.report[side]["tiles"][tile]["lanes"]["0"]
            downstream = self.fanout[side]["dsp_banks"][f"{tile}.2"]
            source_levels = {pin["edge"]["source"]: 1 ^ pin["edge"]["route_parity"]
                             for pin in lane["operands"]["a"] if "edge" in pin}
            for pin in lane["operands"]["b"][9:12]:
                edge = pin["edge"]
                source_levels[edge["source"]] = edge["route_parity"]
            low_bank_zero = {row["source"]: row["route_parity"] for row in downstream.values()
                             if row["source"] in model.parent.fanout.external}
            base = {"downstream_source_levels": low_bank_zero,
                    "downstream_aclr": dict.fromkeys(model.parent.fanout.resets, 1),
                    "next_dsp_source_levels": source_levels,
                    "next_dsp_enable": dict.fromkeys(model.registered_tiles, 1),
                    "next_dsp_aclr": dict.fromkeys(model.registered_tiles, 1)}
            base_levels = dict(low_bank_zero)
            row = downstream["2"]
            one_bit = {**base, "next_dsp_aclr": dict.fromkeys(model.registered_tiles, 0),
                       "downstream_source_levels": {**base_levels, row["source"]: 1 ^ row["route_parity"]}}
            cold = model.step(base)
            no_edge = model.step(one_bit)
            clock = self.report[side]["tiles"][tile]["clock"]["source"]
            edge = model.step({**one_bit, "rising": [clock]})
            endpoint = f"{tile}:RESULT.7"
            self.assertEqual(cold["next_dsp_result_raw"][endpoint], 0)
            self.assertEqual(no_edge["next_dsp_result_raw"][endpoint], int(side == "ce"))
            self.assertEqual(edge["next_dsp_result_raw"][endpoint], 1)
            path = edge["next_dsp_datapath"][tile]["0"]
            self.assertEqual(path["multiplier_input"], {"a": 255, "b": 4})
            self.assertEqual(path["product_bits37"], 1020)

    def test_missing_m10k_is_unknown_and_bank2_cannot_be_overridden(self):
        model = load_video_dsp(RESULTS, "ce")
        step = video_demo(model)[0]
        dsp = model.step({**step, "next_dsp_source_levels": {}})["next_dsp_datapath"]
        self.assertTrue(all(lanes["0"]["product_bits37"] is None for lanes in dsp.values()))
        source = self.fanout["ce"]["dsp_banks"]["DSP.066.017.2"]["2"]["source"]
        with self.assertRaises(ValueError):
            model.step({**step, "next_dsp_source_levels": {source: 0}})


if __name__ == "__main__":
    unittest.main()
