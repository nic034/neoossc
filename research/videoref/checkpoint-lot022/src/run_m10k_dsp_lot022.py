"""Replay the lot 021 DSPs from effective mixed-width M10K transactions."""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

from audit_m10k_dsp_lot022 import NARROW_BITS, ROW_COUNT, WIDE_BITS, WORDS_PER_ROW
from audit_sequential_controls import sha
from run_alm_fanout_lot020 import xor_bit
from run_video_dsp_lot021 import load_video_dsp, video_demo


def bounded_int(value, limit, name):
    if type(value) is not int or not 0 <= value < limit:
        raise ValueError(f"{name} must be an integer in [0, {limit})")
    return value


@dataclass(frozen=True)
class MemoryStep:
    write_address: int | None
    write_data: int | None
    capture: bool
    collision: bool | None
    output: tuple[int | None, ...]


class MixedWidthMemory:
    """Model logical 1024×10 writes and registered 256×40 reads."""

    def __init__(self, image):
        if len(image) != ROW_COUNT:
            raise ValueError(f"Expected {ROW_COUNT} initial M10K rows")
        mask = (1 << NARROW_BITS) - 1
        words = [bounded_int(word, 1 << WIDE_BITS, "initial row") for word in image]
        self.rows = [tuple((word >> (i * NARROW_BITS)) & mask for i in range(WORDS_PER_ROW))
                     for word in words]
        self.output = (None,) * WORDS_PER_ROW

    def prepare(self, operations):
        if not isinstance(operations, dict) or set(operations) - {"write", "read_capture"}:
            raise ValueError("Expected write and/or read_capture for M10K operations")
        address, data = None, None
        if "write" in operations:
            write = operations["write"]
            if not isinstance(write, dict) or write.keys() != {"address", "data"}:
                raise ValueError("Expected an M10K write address and data")
            address = bounded_int(write["address"], ROW_COUNT * WORDS_PER_ROW, "M10K write address")
            data = None if write["data"] is None else bounded_int(write["data"], 1 << NARROW_BITS, "M10K write data")

        capture = "read_capture" in operations
        output = self.output
        collision = False
        if capture:
            read = operations["read_capture"]
            if read is not None:
                bounded_int(read, ROW_COUNT, "M10K read address")
            if read is None:
                collision = None if address is not None else False
            else:
                collision = address is not None and address // WORDS_PER_ROW == read
            output = (None,) * WORDS_PER_ROW if read is None or collision else self.rows[read]
        return MemoryStep(address, data, capture, collision, output)

    def apply(self, step):
        if step.write_address is not None:
            row, part = divmod(step.write_address, WORDS_PER_ROW)
            words = list(self.rows[row])
            words[part] = step.write_data
            self.rows[row] = tuple(words)
        self.output = step.output


def output_word(parts):
    return None if None in parts else sum(value << (NARROW_BITS * part) for part, value in enumerate(parts))


class MemoryDspReplay:
    def __init__(self, dsp, evidence):
        self.dsp = dsp
        self.blocks = {
            name: MixedWidthMemory([int(word, 16) for word in block["initial_words_hex"]])
            for name, block in evidence["blocks"].items()
        }
        self.connections = {name: row["outputs"] for name, row in evidence["blocks"].items()}
        self.memory_sources = {edge["source"] for edges in self.connections.values() for edge in edges}
        if self.memory_sources != {source for source in dsp.external if source.startswith("M10K.")}:
            raise ValueError("Lot 021 M10K source set differs from the audit")

    def source_levels(self, outputs):
        levels = {}
        for name, edges in self.connections.items():
            for edge in edges:
                part, bit = divmod(edge["logical_bit"], NARROW_BITS)
                value = outputs[name][part]
                logical = None if value is None else (value >> bit) & 1
                # The DSP bank applies the existing route parity after this driver.
                levels[edge["source"]] = xor_bit(logical, edge["origin_driver"]["invert"])
        return levels

    def step(self, stimulus):
        operations = stimulus.get("m10k_transactions", {})
        if not isinstance(operations, dict) or operations.keys() - self.blocks.keys():
            raise ValueError("Unexpected M10K transaction target")
        external = stimulus.get("next_dsp_source_levels", {})
        if external.keys() & self.memory_sources:
            raise ValueError("M10K outputs are produced by the memory replay")
        old_outputs = {name: block.output for name, block in self.blocks.items()}
        prepared = {name: block.prepare(operations.get(name, {})) for name, block in self.blocks.items()}
        outputs = {name: step.output for name, step in prepared.items()}
        updated = {**external, **self.source_levels(outputs)}
        result = self.dsp.step({**stimulus, "next_dsp_source_levels": updated},
                               pre_edge_source_levels=self.source_levels(old_outputs))
        for name, step in prepared.items():
            self.blocks[name].apply(step)
        return {**result, "m10k_capture": {
            name: {"captured": step.capture, "collision": step.collision,
                   "output_word_40": output_word(step.output), "output_parts_10": step.output}
            for name, step in prepared.items()
        }}


def load_memory_dsp(results, variant, model_bypass=False):
    audit = json.loads((results / "m10k_dsp_lot022.json").read_text())["variants"][variant]
    if sha(results / "video_dsp_lot021.json") != audit["parent_sha256"]:
        raise ValueError("Changed lot 021 DSP evidence")
    return MemoryDspReplay(load_video_dsp(results, variant, model_bypass), audit)


def memory_demo(model):
    frames = video_demo(model.dsp)
    parts = {name: Counter(edge["logical_bit"] // NARROW_BITS for edge in edges).most_common(1)[0][0]
             for name, edges in model.connections.items()}
    for i, frame in enumerate(frames):
        frame["next_dsp_source_levels"] = {name: bit for name, bit in frame.get("next_dsp_source_levels", {}).items()
                                          if name not in model.memory_sources}
        if i in (0, 2, 3):
            frame["m10k_transactions"] = {name: {"read_capture": 0} for name in model.blocks}
        if i == 1:
            frame["m10k_transactions"] = {
                name: {"write": {"address": part, "data": 0x38F - 47 * index}}
                for index, (name, part) in enumerate(parts.items())
            }
        if i == 3:
            primary = next(iter(model.blocks))
            frame["m10k_transactions"][primary]["write"] = {"address": parts[primary], "data": 0x1E3}
        if i == 4:
            frame["m10k_transactions"] = {name: {"read_capture": 0} for name in model.blocks}
    frames.insert(-1, {field: value for field, value in frames[-2].items() if field != "m10k_transactions"})
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("variant", choices=("ce", "pro"))
    parser.add_argument("--model-bypass", action="store_true")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--stimuli", type=Path)
    args = parser.parse_args()
    model = load_memory_dsp(args.results, args.variant, args.model_bypass)
    frames = memory_demo(model) if args.demo else json.loads(args.stimuli.read_text())
    trace = [{"inputs": step, "outputs": model.step(step)} for step in frames]
    print(json.dumps({"variant": args.variant, "stimuli": "demo" if args.demo else "provided",
                      "hardware_verified": False, "model_bypass": args.model_bypass,
                      "trace": trace}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
