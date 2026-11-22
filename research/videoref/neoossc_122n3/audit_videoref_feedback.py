#!/usr/bin/env python3
"""Verify the physical input routes of the eight feedback registers from lot 023."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

CELLS = {
    "ce": {"LAB.051.023.4": "ffff00fffffffe01", "LAB.051.023.5": "fffffa05fffff00f",
           "LAB.061.018.7": "fff0fef1fffffc03"},
    "pro": {"LAB.050.021.5": "ffff00fffffff00f"},
}
RBF_SHA256 = {
    "ce": "6cbfc2814343f9b8fbc7ba3b0a308dff37b366313f54f081c4af076c52b8925a",
    "pro": "438ef1a15f6d7a24ceaec466a835317a50b7d97cc45302332e42919996a8ba8d",
}
RBF = {"ce": "videorefce_196.rbf", "pro": "videoref_196.rbf"}
PINS = {"A", "B", "C", "D", "E0", "E1", "F0", "F1"}


def audit(root, tag):
    configurations = {}
    registers = {}
    route_lines = set()
    named_routes = {}
    rbf = root / "firmware" / RBF[tag]
    digest = sha256(rbf.read_bytes()).hexdigest()
    if digest != RBF_SHA256[tag]:
        raise ValueError(f"{tag}: RBF hash does not match lot 023")
    with (root / f"{tag}.routes").open() as source:
        for number, line in enumerate(source, 1):
            parts = line.partition(";")[0].split()
            if len(parts) == 2:
                named_routes.setdefault(parts[1], []).append((parts[0], number))
    scoped = CELLS[tag]
    config = root / f"{tag}.bt"
    with config.open() as source:
        for number, line in enumerate(source, 1):
            fields = line.partition(";")[0].split()
            if len(fields) != 3:
                continue
            kind, start, end = fields
            if kind == "s" and ":" in start:
                lab, item = start.split(":")
                if "." in item:
                    field, index = item.split(".")
                    target = f"{lab}.{index}"
                    if target in scoped:
                        configurations.setdefault(target, {})[field] = (end.replace(".", ""), number)
            if kind == "r" and ":" in end:
                cell, pin = end.split(":")
                if cell not in scoped or pin not in PINS:
                    continue
                slots = registers.setdefault(cell, {})
                if pin in slots:
                    raise ValueError(f"{tag}: multiple sources for {end}")
                names = named_routes.get(end, ())
                if len(names) != 1:
                    raise ValueError(f"{tag}: expected one resolved route for {end}")
                resolved, native_line = names[0]
                local_feedback = start.endswith(("FFT0L", "FFT1L", "FFB0L", "FFB1L"))
                if local_feedback and resolved != start:
                    raise ValueError(f"{tag}: local route missing from native route list: {start} -> {end}")
                if not resolved.endswith(("FFT0", "FFT1", "FFB0", "FFB1", "FFT0L", "FFT1L", "FFB0L", "FFB1L")):
                    raise ValueError(f"{tag}: expected a register source for {end}, got {resolved}")
                route_lines.add(number)
                slots[pin] = {"raw_origin": start, "bt_line": number, "resolved_register": resolved,
                              "native_route_line": native_line,
                              "local_register_feedback": local_feedback,
                              "same_cell_feedback": resolved.split(":")[0] == cell}
    for cell, expected in scoped.items():
        if configurations[cell]["LUT_MASK"][0] != expected:
            raise ValueError(f"{tag}: LUT does not match lot 023 at {cell}")
        if (configurations[cell]["TMODE"][0], configurations[cell]["BMODE"][0]) != ("F_0", "F_1"):
            raise ValueError(f"{tag}: unexpected feedback mode at {cell}")
    return {"rbf_sha256": digest, "bt_sha256": sha256(config.read_bytes()).hexdigest(),
            "configurations": configurations, "input_routes": registers, "input_edges": len(route_lines),
            "local_feedback_edges": sum(edge["local_register_feedback"] for pins in registers.values() for edge in pins.values()),
            "self_feedback_edges": sum(edge["same_cell_feedback"] for pins in registers.values() for edge in pins.values()),
            "scope": "Active physical routes and configured LUT masks. No application role assigned."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path)
    args = parser.parse_args()
    print(json.dumps({tag: audit(args.exports, tag) for tag in CELLS}, indent=2))
