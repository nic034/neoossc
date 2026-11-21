"""Replay the M18X19 DSPs connected to the lot 020 DATAIN banks."""

import argparse
import hashlib
import json
from pathlib import Path

from audit_sequential_controls import sha
from run_alm_fanout_lot020 import fanout_demo, load_fanout, xor_bit
from run_sequential_frontier import SequentialFrontier, register


def word(bits):
    return None if None in bits else sum(bit << index for index, bit in enumerate(bits))


def unsigned_product(a, b):
    left, right = word(a), word(b)
    if left == 0 or right == 0:
        return 0
    return None if left is None or right is None else left * right


class VideoDspReplay:
    def __init__(self, parent, evidence):
        self.parent = parent
        self.tiles = evidence["tiles"]
        self.external = {
            pin["edge"]["source"] for tile in self.tiles.values() for lane in tile["lanes"].values()
            for pins in lane["operands"].values() for pin in pins
            if "edge" in pin and "lot020_bank2_bit" not in pin
        }
        consumed_bank2 = {pin["endpoint"] for tile in self.tiles.values() for lane in tile["lanes"].values()
                          for pins in lane["operands"].values() for pin in pins if "lot020_bank2_bit" in pin}
        prior_sinks = parent.fanout.sinks
        for port in consumed_bank2 & prior_sinks.keys():
            if prior_sinks[port]["source"] not in parent.fanout.registers:
                raise ValueError(f"A changing ALM output requires an explicit pre-edge snapshot at {port}")
        if self.external & (parent.upstream.external | parent.fanout.external):
            raise ValueError("A new DSP source overlaps the parent stimulus")
        self.state = {}
        for tile, dsp in self.tiles.items():
            for lane, spec in dsp["lanes"].items():
                if spec["input_register"] == "REG":
                    self.state[tile, lane] = {name: [None] * len(pins) for name, pins in spec["operands"].items()}
                elif spec["input_register"] != "BYPASS":
                    raise ValueError("Unsupported DSP input register mode")
        self.registered_tiles = {tile for tile, _ in self.state}

    def step(self, stimulus, *, pre_edge_source_levels=None):
        check = SequentialFrontier.checked_map
        levels = check(stimulus, "next_dsp_source_levels", self.external)
        capture_levels = levels if pre_edge_source_levels is None else {
            **levels, **check({"pre_edge_source_levels": pre_edge_source_levels},
                              "pre_edge_source_levels", self.external),
        }
        enable = check(stimulus, "next_dsp_enable", self.registered_tiles)
        reset = check(stimulus, "next_dsp_aclr", self.registered_tiles)
        rising = set(stimulus.get("rising", ()))
        previous = self.parent.step(stimulus)
        banks = previous["ffb_consumer_dsp_datain"]
        datapath, outputs, routed = {}, {}, {}

        def level(pin, bank2, source_levels):
            if "lot020_bank2_bit" in pin:
                # The parent already applied both the route and DATA_INV.
                return bank2[pin["lot020_bank2_bit"]]
            if "edge" not in pin:
                return pin["constant_with_mistral_default"]
            edge = pin["edge"]
            return xor_bit(source_levels.get(edge["source"]), edge["route_parity"] ^ pin["data_inv"])

        for tile, dsp in self.tiles.items():
            datapath[tile] = {}
            bank2 = banks[f"{tile}.2"]["bits_lsb_first"]
            for lane, spec in dsp["lanes"].items():
                datain = {operand: [level(pin, bank2, levels) for pin in pins]
                          for operand, pins in spec["operands"].items()}
                effective = datain
                key = tile, lane
                edge_seen = key in self.state and dsp["clock"]["source"] in rising
                if key in self.state:
                    sampled = datain
                    if edge_seen and capture_levels is not levels:
                        sampled = {operand: [level(pin, bank2, capture_levels) for pin in pins]
                                   for operand, pins in spec["operands"].items()}
                    effective = {name: [register(old, new, edge_seen, enable.get(tile), reset.get(tile))
                                        for old, new in zip(self.state[key][name], pins, strict=True)]
                                 for name, pins in sampled.items()}
                    self.state[key] = effective
                datapath[tile][lane] = {
                    "input_register": spec["input_register"], "input_clock_edge": edge_seen,
                    "datain": {name: word(pins) for name, pins in datain.items()},
                    "multiplier_input": {name: word(pins) for name, pins in effective.items()},
                    "product_bits37": unsigned_product(effective["a"], effective["b"]),
                }
            for endpoint, spec in dsp["outputs"].items():
                product = datapath[tile][str(spec["lane"])]["product_bits37"]
                value = None if product is None else (product >> spec["bit"]) & 1
                outputs[endpoint] = value
                for route in spec["fanout"]:
                    routed[route["destination"]] = xor_bit(value, route["total_invert"])
        return {**previous, "next_dsp_datapath": datapath, "next_dsp_result_raw": outputs,
                "next_dsp_routed_levels": routed}


def load_video_dsp(results, variant, model_bypass=False):
    evidence = json.loads((results / "video_dsp_lot021.json").read_text())[variant]
    sources = (
        ("alm_fanout_lot020.json", "parent_sha256"),
        (f"{variant}_reference_map.json", "reference_map_sha256"),
        (f"reference_{variant}/dsp18x19.rbf", "reference_bitstream_sha256"),
    )
    for name, field in sources:
        if sha(results / name) != evidence[field]:
            raise ValueError(f"Changed DSP replay evidence: {name}")
    return VideoDspReplay(load_fanout(results, variant, model_bypass), evidence)


def video_demo(model):
    steps = fanout_demo(model.parent)
    for frame, step in enumerate(steps):
        if frame < len(steps) - 1:
            step["next_dsp_source_levels"] = {
                source: hashlib.sha256(f"{frame}/{source}".encode()).digest()[0] & 1
                for source in sorted(model.external)
            }
        step["next_dsp_enable"] = dict.fromkeys(model.registered_tiles, int(frame != 3))
        step["next_dsp_aclr"] = dict.fromkeys(model.registered_tiles, int(frame == 0))
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("variant", choices=("ce", "pro"))
    parser.add_argument("--model-bypass", action="store_true")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--stimuli", type=Path)
    args = parser.parse_args()
    model = load_video_dsp(args.results, args.variant, args.model_bypass)
    frames = video_demo(model) if args.demo else json.loads(args.stimuli.read_text())
    trace = [{"inputs": step, "outputs": model.step(step)} for step in frames]
    print(json.dumps({"variant": args.variant, "hardware_verified": False, "model_bypass": args.model_bypass,
                      "stimuli": "demo" if args.demo else "provided", "trace": trace}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
