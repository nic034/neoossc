import json
from collections import Counter
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
sys.path.insert(0, str(ROOT / "src"))

from run_m10k_addresses_lot023 import address_demo, demo_address_controls, load_address_replay


def reset(model, level):
    return {"address_aclr": dict.fromkeys(model.registers.reset_pins, level)}


class MemoryAddressesTests(unittest.TestCase):
    def test_native_routes_and_shared_address_fanout(self):
        evidence = json.loads((RESULTS / "m10k_addresses_lot023.json").read_text())["variants"]
        for side, audit in evidence.items():
            self.assertEqual(audit["native_scoped_edges_checked"], 57 if side == "ce" else 74)
            self.assertEqual(len(audit["registers"]), 18)
            found = Counter(reg["data"]["kind"] if reg["data"] else "off" for reg in audit["registers"].values())
            expected = {"packed": 5, "lut5": 3, "d_boundary": 6, "off": 4} if side == "ce" else {
                "packed": 3, "lut5": 6, "d_boundary": 2, "off": 7,
            }
            self.assertEqual(found, expected)
            buses = audit["memory_addresses"].values()
            for bus, width, offset in (("ADDRA", 10, 2), ("ADDRB", 8, 4)):
                references = set()
                for ports in buses:
                    self.assertEqual(len(ports[bus]), width)
                    self.assertEqual([int(edge["destination"].rsplit(".", 1)[1]) for edge in ports[bus]],
                                     list(range(offset, 12)))
                    self.assertEqual({edge["total_invert"] for edge in ports[bus]}, {0})
                    references.add(tuple(edge["source"] for edge in ports[bus]))
                self.assertEqual(len(references), 1)

    def test_address_bit_respects_physical_edge_and_enable(self):
        for side in ("ce", "pro"):
            model = load_address_replay(RESULTS, side)
            model.step(reset(model, 1))
            primary = next(iter(model.addresses.values()))["ADDRA"][1]["source"]
            controls = demo_address_controls(model)
            clock, = controls["address_clock_edges"]
            self.assertEqual(controls["address_clock_edges"][clock], "rising")
            wrong = {clock: "falling"}
            result = model.step({**reset(model, 0), **controls, "address_clock_edges": wrong})
            self.assertEqual(result["m10k_address_registers"]["after"][primary], 0)
            gate = model.registers.registers[primary]["enable"]
            levels = controls["address_source_levels"]
            source = gate["edge"]["source"]
            result = model.step({**reset(model, 0), **controls,
                                 "address_source_levels": {**levels, source: levels[source] ^ 1}})
            self.assertEqual(result["m10k_address_registers"]["clocked"][primary], {"enable": 0, "d": 1})
            self.assertEqual(result["m10k_address_registers"]["after"][primary], 0)
            result = model.step({**reset(model, 0), **controls})
            self.assertEqual(result["m10k_address_registers"]["clocked"][primary], {"enable": 1, "d": 1})
            self.assertEqual(result["m10k_address_registers"]["after"][primary], 1)

    def test_write_uses_previous_address_when_register_updates(self):
        for side in ("ce", "pro"):
            model = load_address_replay(RESULTS, side)
            model.step(reset(model, 1))
            block = next(iter(model.addresses))
            out = model.step({**reset(model, 0), **demo_address_controls(model),
                              "m10k_access": {block: {"write_data": 91}}})
            self.assertEqual(out["m10k_routed_addresses"]["after"][block]["ADDRA"]["word"], 2)
            self.assertEqual(out["m10k_routed_transactions"][block]["write"]["address"], 0)
            out = model.step({**reset(model, 0), "m10k_access": {block: {"write_data": 117}}})
            self.assertEqual(out["m10k_routed_transactions"][block]["write"]["address"], 2)
            out = model.step({**reset(model, 0), "m10k_access": {block: {"read": True}}})
            self.assertEqual(out["m10k_capture"][block]["output_parts_10"], (91, 0, 117, 0))

    def test_read_uses_old_address_then_new_address(self):
        for side in ("ce", "pro"):
            model = load_address_replay(RESULTS, side)
            model.step(reset(model, 1))
            name = next(iter(model.addresses))
            target = model.addresses[name]["ADDRB"][0]["source"]
            reg = model.registers.registers[target]
            self.assertEqual(reg["data"]["kind"], "d_boundary")
            clock = reg["clock"]["edge"]["source"]
            self.assertEqual(reg["clock"]["active_edge"], "falling")
            controls = demo_address_controls(model)
            boundary = {**controls["address_d_at_register"], target: 1}
            out = model.step({**reset(model, 0), **controls, "address_d_at_register": boundary,
                              "address_clock_edges": {clock: "falling"},
                              "m10k_access": {name: {"read": True}}})
            self.assertEqual(out["m10k_routed_transactions"][name]["read_capture"], 0)
            out = model.step({**reset(model, 0), "m10k_access": {name: {"read": True}}})
            self.assertEqual(out["m10k_routed_transactions"][name]["read_capture"], 1)

    def test_unsettled_address_is_visible_and_write_is_rejected(self):
        model = load_address_replay(RESULTS, "pro")
        first = next(iter(model.addresses))
        with self.assertRaisesRegex(ValueError, "Unknown write address"):
            model.step({"m10k_access": {first: {"write_data": 9}}})
        self.assertEqual(model.memory.blocks[first].rows[0], (0, 0, 0, 0))
        self.assertTrue(all(level is None for level in model.registers.q.values()))
        result = model.step({"m10k_access": {first: {"read": True}}})
        self.assertIsNone(result["m10k_routed_transactions"][first]["read_capture"])
        self.assertEqual(result["m10k_routed_addresses"]["before"][first]["ADDRB"]["known_mask"], 0)
        self.assertIsNone(result["m10k_capture"][first]["output_word_40"])

    def test_off_register_can_clear_but_has_no_capture_edge(self):
        model = load_address_replay(RESULTS, "ce")
        target = "LAB.058.016.1:FFB1"
        self.assertEqual(model.registers.registers[target]["clock_select"], "OFF")
        model.step(reset(model, 1))
        out = model.step({**reset(model, 0), **demo_address_controls(model)})
        self.assertNotIn(target, out["m10k_address_registers"]["clocked"])
        self.assertEqual(out["m10k_address_registers"]["after"][target], 0)

    def test_replayed_ce_and_pro_stimuli_reproduce_the_traces(self):
        for side in ("ce", "pro"):
            model = load_address_replay(RESULTS, side)
            trace = json.loads((RESULTS / f"{side}_m10k_address_trace_lot023.json").read_text())["trace"]
            frames = address_demo(model)
            self.assertEqual(frames, [item["inputs"] for item in trace])
            for step, row in zip(frames, trace, strict=True):
                self.assertEqual(json.loads(json.dumps(model.step(step))), row["outputs"])


if __name__ == "__main__":
    unittest.main()
