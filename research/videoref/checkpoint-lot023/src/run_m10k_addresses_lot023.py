"""Drive RAM transactions with registered addresses reconstructed from VIDEOREF routes."""

import argparse
import json
from pathlib import Path

from audit_m10k_addresses_lot023 import reg_edges
from audit_sequential_controls import sha
from run_alm_fanout_lot020 import lut_candidates, xor_bit
from run_fft0_receivers_lot019 import settled
from run_m10k_dsp_lot022 import load_memory_dsp
from run_sequential_frontier import SequentialFrontier, register, select
from run_video_dsp_lot021 import video_demo


class AddressRegisters:
    def __init__(self, evidence):
        self.registers = evidence["registers"]
        self.driver_invert = evidence["driver_invert"]
        self.reset_pins = {reg["reset"] for reg in self.registers.values()}
        self.clock_sources = {reg["clock"]["edge"]["source"] for reg in self.registers.values() if reg["clock"]}
        self.sources = {edge["source"] for reg in self.registers.values()
                        for edge in reg_edges(reg) if not edge["destination"].split(":")[1].startswith("CLKIN.")}
        self.external = self.sources - self.registers.keys()
        self.d_inputs = {name for name, reg in self.registers.items()
                         if reg["data"] and reg["data"]["kind"] == "d_boundary"}
        self.enable_inputs = {reg["enable"]["pin"] for reg in self.registers.values()
                              if reg["enable"] and reg["enable"]["edge"] is None}
        self.q = dict.fromkeys(self.registers)

    def route_xor(self, edge):
        return self.driver_invert.get(edge["source"], 0) ^ edge["route_parity"]

    def prepare(self, step):
        check = SequentialFrontier.checked_map
        resets = check(step, "address_aclr", self.reset_pins)
        enables = check(step, "address_enable", self.enable_inputs)
        drivers = check(step, "address_source_levels", self.external)
        boundary = check(step, "address_d_at_register", self.d_inputs)
        events = step.get("address_clock_edges", {})
        if (not isinstance(events, dict) or events.keys() - self.clock_sources
                or any(phase not in ("rising", "falling") for phase in events.values())):
            raise ValueError("Unexpected physical address clock edge")
        shared = self.clock_sources.intersection(step.get("rising", ()))
        if any(events.get(source) == "falling" for source in shared):
            raise ValueError("Conflicting edge declarations for address clock")
        events = {**dict.fromkeys(shared, "rising"), **events}
        before = {name: select(resets.get(reg["reset"]), 0, self.q[name])
                  for name, reg in self.registers.items()}
        levels = {**drivers, **before}
        after = before.copy()
        clocked = {}
        for name, reg in self.registers.items():
            clock = reg["clock"]
            if clock is None or events.get(clock["edge"]["source"]) != clock["active_edge"]:
                continue
            gate = reg["enable"]
            enabled = 1
            if gate and gate["edge"]:
                enabled = xor_bit(levels.get(gate["edge"]["source"]),
                                  self.route_xor(gate["edge"]) ^ gate["local_invert"])
            elif gate:
                enabled = enables.get(gate["pin"])
            data = reg["data"]
            if data["kind"] == "packed":
                edge = data["edge"]
                d = xor_bit(levels.get(edge["source"]), self.route_xor(edge))
            elif data["kind"] == "lut5":
                pins = {pin: {**edge, "input_xor": self.route_xor(edge)} for pin, edge in data["edges"].items()}
                d = settled(lut_candidates(data, pins, levels))
            else:
                d = boundary.get(name)
            after[name] = register(before[name], d, True, enabled, resets.get(reg["reset"]))
            clocked[name] = {"enable": enabled, "d": d}
        return {"before": before, "after": after, "clocked": clocked}


def address_word(edges, levels):
    bits = [xor_bit(levels[edge["source"]], edge["total_invert"]) for edge in edges]
    known = sum(int(bit is not None) << slot for slot, bit in enumerate(bits))
    value = sum((bit or 0) << slot for slot, bit in enumerate(bits))
    return {"word": value if known == (1 << len(bits)) - 1 else None, "known_mask": known, "known_value": value}


class MemoryAddressReplay:
    def __init__(self, memory, report):
        self.memory = memory
        self.addresses = report["memory_addresses"]
        self.registers = AddressRegisters(report)
        if self.addresses.keys() != memory.blocks.keys():
            raise ValueError("Address routing targets differ from the lot 022 blocks")

    def step(self, step):
        if "m10k_transactions" in step:
            raise ValueError("Supply m10k_access so the routed address is used")
        accesses = step.get("m10k_access", {})
        if not isinstance(accesses, dict) or accesses.keys() - self.addresses.keys():
            raise ValueError("Unexpected M10K access target")
        pending = self.registers.prepare(step)
        words = {stage: {name: {port: address_word(edges, pending[stage])
                                for port, edges in ports.items()}
                         for name, ports in self.addresses.items()}
                 for stage in ("before", "after")}
        transactions = {}
        for name, access in accesses.items():
            if (not isinstance(access, dict) or access.keys() - {"read", "write_data"}
                    or "read" in access and type(access["read"]) is not bool):
                raise ValueError("M10K access requires a read flag and/or a logical 10-bit write_data")
            operation = {}
            if access.get("read"):
                operation["read_capture"] = words["before"][name]["ADDRB"]["word"]
            if "write_data" in access:
                address = words["before"][name]["ADDRA"]["word"]
                if address is None:
                    raise ValueError(f"Unknown write address at {name} before the event")
                operation["write"] = {"address": address, "data": access["write_data"]}
            transactions[name] = operation
        result = self.memory.step({**step, "m10k_transactions": transactions})
        self.registers.q = pending["after"]
        return {**result, "m10k_address_registers": pending, "m10k_routed_addresses": words,
                "m10k_routed_transactions": transactions}


def load_address_replay(results, variant, model_bypass=False):
    report = json.loads((results / "m10k_addresses_lot023.json").read_text())
    if sha(results / "m10k_dsp_lot022.json") != report["parent_sha256"]:
        raise ValueError("Changed lot 022 M10K evidence")
    return MemoryAddressReplay(load_memory_dsp(results, variant, model_bypass), report["variants"][variant])


def demo_address_controls(model):
    regs = model.registers
    levels = dict.fromkeys(sorted(regs.external), 0)
    for reg in regs.registers.values():
        data = reg["data"]
        if not data:
            continue
        edges = ([data["edge"]] if data["kind"] == "packed" else data.get("edges", {}).values())
        for edge in edges:
            if edge["source"] in levels:
                levels[edge["source"]] = edge["route_parity"]
    for reg in regs.registers.values():
        gate = reg["enable"]
        if gate and gate["edge"] and gate["edge"]["source"] in levels:
            edge = gate["edge"]
            levels[edge["source"]] = 1 ^ edge["route_parity"] ^ gate["local_invert"]
    first = next(iter(model.addresses.values()))
    owner = first["ADDRA"][1]["source"]
    target = regs.registers[owner]
    data = target["data"]
    edge = data["edge"] if data["kind"] == "packed" else next(iter(data["edges"].values()))
    levels[edge["source"]] ^= 1
    return {
        "address_source_levels": levels,
        "address_clock_edges": {target["clock"]["edge"]["source"]: target["clock"]["active_edge"]},
        "address_d_at_register": dict.fromkeys(sorted(regs.d_inputs), 0),
    }


def address_demo(model):
    frames = video_demo(model.memory.dsp)
    regs = model.registers
    for i, frame in enumerate(frames):
        frame["next_dsp_source_levels"] = {
            name: bit for name, bit in frame.get("next_dsp_source_levels", {}).items()
            if name not in model.memory.memory_sources
        }
        frame["address_aclr"] = dict.fromkeys(sorted(regs.reset_pins), int(i == 0))
        if i in (0, 3, 4):
            frame["m10k_access"] = {name: {"read": True} for name in model.addresses}
        if i == 1:
            frame.update(demo_address_controls(model))
        if i == 2:
            frame["m10k_access"] = {name: {"write_data": 0x3DF - index * 29}
                                    for index, name in enumerate(model.addresses)}
    return frames


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("variant", choices=("ce", "pro"))
    parser.add_argument("--model-bypass", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true")
    mode.add_argument("--stimuli", type=Path)
    args = parser.parse_args()
    model = load_address_replay(args.results, args.variant, args.model_bypass)
    frames = address_demo(model) if args.demo else json.loads(args.stimuli.read_text())
    trace = [{"inputs": frame, "outputs": model.step(frame)} for frame in frames]
    print(json.dumps({"variant": args.variant, "stimuli": "demo" if args.demo else "provided",
                      "hardware_verified": False, "model_bypass": args.model_bypass, "trace": trace},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
