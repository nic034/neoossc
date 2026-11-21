"""Audit the DSP blocks reached from the lot 020 ALM outputs."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from audit_alm_fanout_lot020 import probe_values
from audit_alm_paths_lot015 import read_settings
from audit_carry_prefix_lot018 import receiver_routes
from audit_dsp_datain import read_route_parity
from audit_fft0_paths_lot017 import read_result
from audit_fft0_receivers_lot019 import unique_route
from audit_mixed_dsp_lot016 import PROFILE, verified_reference
from audit_sequential_controls import observed_routes, route_table, sha
from check_mistral_frontier_probe import MODELS
from port_map import pnode_to_raw

ROOT = Path(__file__).resolve().parents[1]
CONTROL_FIELDS = (
    "CLK0_SEL", "CLK0_INV", "CLK_AX17_SEL", "CLK_AYZ17_SEL", "CLK_BX17_SEL", "CLK_BYZ17_SEL",
    "CLK_OPREG_SEL", "ENABLE0_FORCE", "ENABLE0_INV", "ACLR0_SEL", "ACLR0_INV",
)
REGISTER_FIELDS = (("INREG_CTRL_AX", "INREG_CTRL_AY", "INREG_CTRL_AZ"),
                   ("INREG_CTRL_BX", "INREG_CTRL_BY", "INREG_CTRL_BZ"))
SIGN_FIELDS = ("AX_SIGNED", "AY_SIGNED", "BX_SIGNED", "BY_SIGNED")
EXPECT = {name.upper(): str(value) for name, value in PROFILE.items() if not name.startswith("inreg_ctrl")}
EXPECT.update(OREG_CTRL="BYPASS", DFT_CLK_DIS="1")
EXPECT.update(dict.fromkeys(SIGN_FIELDS, "0"))
FIELDS = set(EXPECT) | set(CONTROL_FIELDS) | {field for fields in REGISTER_FIELDS for field in fields}


def physical_inputs(routes, tile):
    inputs = {}
    for bank in range(12):
        for pin in range(9):
            endpoint = f"{tile}.{bank}:DATAIN.{pin}"
            found = observed_routes(routes, endpoint)
            if len(found) > 1:
                raise ValueError(f"Multiple drivers at {endpoint}")
            if found:
                inputs[bank, pin] = found[0]
    return inputs


def layout(reference):
    operands = {}
    outputs = {}
    for lane in range(2):
        operands[lane] = {}
        for name, width in (("a", 18), ("b", 19)):
            pins = [reference["inputs"][f"{name}{lane}[{bit}]"] for bit in range(width)]
            operands[lane][name] = [(pin["bank"], pin["bit"]) for pin in pins]
        for bit in range(37):
            pin = reference["outputs"][f"p{lane}[{bit}]"]["result"]
            if pin in outputs:
                raise ValueError(f"Duplicate calibration output number: {pin}")
            outputs[pin] = lane, bit
    inputs = [pin for lane in operands.values() for pins in lane.values() for pin in pins]
    if len(set(inputs)) != 74 or set(outputs) != set(range(74)):
        raise ValueError("Incomplete DSP operand or RESULT calibration")
    return operands, outputs


def verify_native(cli, model, firmware, settings_sha256, edges):
    expected = {edge["line"]: (edge["source"], edge["destination"]) for edge in edges}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        decoded = folder / "check.bt"
        with (folder / "routes.txt").open("w") as out:
            subprocess.run([cli, "routes", model, firmware], stdout=out, check=True, timeout=180)
        subprocess.run([cli, "decomp", model, firmware, decoded], check=True, timeout=180)
        if sha(decoded) != settings_sha256:
            raise ValueError(f"Native decompilation differs for {model}")
        with (folder / "routes.txt").open() as stream:
            for line, row in enumerate(stream, 1):
                if line in expected:
                    if tuple(row.partition(";")[0].split()) != expected.pop(line):
                        raise ValueError(f"Native route {line} differs for {model}")
    if expected:
        raise ValueError(f"Native routing did not list all scoped edges for {model}")


def audit_variant(root, side, previous, cli, probe, reference, reference_hash):
    results = root / "results"
    model, filename = MODELS[side]
    firmware = root / "firmware" / filename
    frontier = results / f"routing/{side}_frontier.txt"
    parity_path = results / f"routes_polarity/{side}_paths.csv"
    bt = f"results/routing/{side}.bt"
    tiles = {bank.rsplit(".", 1)[0] for bank in previous["dsp_banks"]}
    source_hashes = {str(path.relative_to(root)): sha(path) for path in (firmware, frontier, parity_path)}
    config = read_settings(root, bt, tiles, source_hashes)
    if any(previous["source_sha256"].get(path) != digest for path, digest in source_hashes.items()):
        raise ValueError(f"Lot 020 routing or configuration changed for {side}")
    requests = [(tile, field, None) for tile in sorted(tiles) for field in sorted(FIELDS)]
    requests.extend((tile, "DATA_INV", bank) for tile in sorted(tiles) for bank in range(12))
    settings = probe_values(probe, model, firmware, requests, config)

    routes = route_table(frontier)
    data = {tile: physical_inputs(routes, tile) for tile in tiles}
    clocks = {tile: unique_route(routes, f"{tile}:CLKIN.0") for tile in tiles}
    names = {f"{tile}:RESULT.{i}" for tile in tiles for i in range(74)}
    aliases = {pnode_to_raw(name) for name in names}
    outgoing = []
    for edges in routes.values():
        for edge in edges:
            source, dest = edge["source"], edge["destination"]
            if source in aliases:
                raise ValueError(f"Unnormalized DSP result at {source}")
            if source in names:
                outgoing.append(edge)
            if dest.split(":", 1)[0] in tiles and edge not in clocks.values():
                raise ValueError(f"Unexpected DSP control route: {edge}")

    edges = [edge for pins in data.values() for edge in pins.values()] + outgoing + list(clocks.values())
    proof = read_route_parity(parity_path, {edge["line"]: edge for edge in edges})
    verify_native(cli, model, firmware, source_hashes[bt], edges)

    def bind(edge):
        evidence = proof[edge["line"]]
        if evidence["source"] != edge["source"]:
            raise ValueError(f"Resolved source changed at frontier line {edge['line']}")
        return {**edge, "route_parity": evidence["parity"], "parity_csv_line": evidence["csv_line"]}

    fanout = receiver_routes(root, side, [bind(edge) for edge in outgoing], source_hashes)
    nodes_path = f"results/routes_polarity/{side}_nodes.csv"
    if source_hashes[nodes_path] != previous["source_sha256"][nodes_path]:
        raise ValueError(f"Lot 020 source-driver table changed for {side}")
    operand_map, output_map = layout(reference)
    domains = read_result(root, "fft0_paths_lot017")[side]["sequential"]["domains"]
    result = {}
    traced_destinations = {row["destination"] for row in fanout}
    prior_outputs = {edge["source"] for bank in previous["dsp_banks"].values() for edge in bank.values()}
    if names & prior_outputs or {edge["source"] for pins in data.values() for edge in pins.values()} & names:
        raise ValueError("A DSP feedback edge requires a separate scheduling model")
    if len(traced_destinations) != len(fanout):
        raise ValueError("Multiple outputs drive the same modeled destination")

    for tile in sorted(tiles):
        fields = {name: row["value"] for name, row in settings[tile].items() if "." not in name}
        changes = {name: fields[name] for name, value in EXPECT.items() if fields[name] != value}
        if changes:
            raise ValueError(f"Unsupported DSP profile at {tile}: {changes}")
        clock = bind(clocks[tile])
        if clock["source"] not in domains or clock["route_parity"] != 0 or (
            fields["CLK0_SEL"], fields["CLK0_INV"]) != ("0", "0"):
            raise ValueError(f"Unsupported DSP clock at {tile}")
        mask = [int(settings[tile][f"DATA_INV.{bank}"]["value"], 16) for bank in range(12)]
        if any(mask[bank] != 0x1ff ^ sum(1 << pin for b, pin in data[tile] if b == bank)
               for bank in range(12)):
            raise ValueError(f"DATA_INV does not match unused inputs at {tile}")
        outputs = {}
        for edge in fanout:
            source = edge["source"]
            if source.startswith(tile + ":"):
                lane, bit = output_map[int(source.rsplit(".", 1)[1])]
                outputs.setdefault(source, {"lane": lane, "bit": bit, "fanout": []})["fanout"].append(edge)

        lanes = {}
        consumed = set()
        for lane in sorted({row["lane"] for row in outputs.values()}):
            modes = {fields[name] for name in REGISTER_FIELDS[lane]}
            if modes not in ({"REG"}, {"BYPASS"}):
                raise ValueError(f"Mixed input register modes on {tile} lane {lane}")
            mode = modes.pop()
            clock_fields = (("CLK_AX17_SEL", "CLK_AYZ17_SEL") if lane == 0 else
                            ("CLK_BX17_SEL", "CLK_BYZ17_SEL"))
            if mode == "REG" and (any(fields[field] != "0" for field in clock_fields)
                                  or [fields[key] for key in ("ENABLE0_FORCE", "ENABLE0_INV",
                                                              "ACLR0_SEL", "ACLR0_INV")] != ["0", "0", "2", "0"]):
                raise ValueError(f"Unsupported input register controls on {tile} lane {lane}")
            operands = {}
            for operand, physical in operand_map[lane].items():
                pins = []
                for bank, bit in physical:
                    endpoint = f"{tile}.{bank}:DATAIN.{bit}"
                    data_inv = (mask[bank] >> bit) & 1
                    pin = {"endpoint": endpoint, "data_inv": data_inv}
                    edge = data[tile].get((bank, bit))
                    if edge is None:
                        pin["constant_with_mistral_default"] = 1 ^ data_inv
                    else:
                        consumed.add((bank, bit))
                        pin["edge"] = bind(edge)
                        if bank == 2:
                            saved = previous["dsp_banks"][f"{tile}.2"][str(bit)]
                            if saved != {**pin["edge"], "data_inv": data_inv}:
                                raise ValueError(f"Bank 2 changed at {endpoint}")
                            pin["lot020_bank2_bit"] = bit
                    pins.append(pin)
                operands[operand] = pins
            lanes[str(lane)] = {"input_register": mode, "operands": operands}
        if consumed != data[tile].keys():
            raise ValueError(f"Unused routed DATAIN at {tile}")
        result[tile] = {"settings": settings[tile], "clock": clock, "lanes": lanes, "outputs": outputs}
    return {"source_sha256": source_hashes, "parent_sha256": sha(results / "alm_fanout_lot020.json"),
            "reference_map_sha256": reference_hash, "reference_bitstream_sha256": reference["rbf_sha256"],
            "tiles": result, "native_scoped_edges_checked": len({edge["line"] for edge in edges}),
            "hardware_verified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mistral", "frontier_probe", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    cli, probe = args.mistral.resolve(), args.frontier_probe.resolve()
    previous = read_result(ROOT, "alm_fanout_lot020")
    result = {}
    for side in MODELS:
        reference, digest = verified_reference(ROOT / "results", side, cli, probe)
        result[side] = audit_variant(ROOT, side, previous[side], cli, probe, reference, digest)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
