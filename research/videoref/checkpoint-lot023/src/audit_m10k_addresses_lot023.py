"""Resolve the registered M10K address sources and their local clock muxes."""

import argparse
import json
from pathlib import Path

from audit_alm_fanout_lot020 import AXES, MUX, active_axes, probe_values, read_permutation, unpack_lut5
from audit_alm_paths_lot015 import read_settings
from audit_carry_prefix_lot018 import receiver_routes
from audit_dsp_datain import read_route_parity
from audit_sequential_controls import observed_routes, route_table, sha
from audit_video_dsp_lot021 import verify_native
from check_mistral_frontier_probe import MODELS

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ("CLKA_SEL", "CLKB_SEL", "ACLR0_SEL", "ACLR0_INV")
CLOCK = tuple(f"CLK{i}_{field}" for i in range(3) for field in ("SEL", "INV"))
ENABLE = tuple(f"EN{i}_{field}" for i in range(3) for field in ("EN", "NINV"))
CELL = ("TMODE", "BMODE", "ARITH_SEL", "SHARE", "LUT_MASK") + tuple(
    half + field for half in ("T", "B")
    for field in ("CLK_SEL", "CLR_SEL", "PKREG0", "PKREG1", "EF_SEL", "SCLR_DIS", "SLOAD_EN")
) + tuple(MUX[port] for port in ("FFT0", "FFT1", "FFB0", "FFB1"))
ENABLE_PIN = ("DATAIN.2", "DATAIN.3", "DATAIN.0")


def select_address_edges(report):
    addresses, clocks = {}, {}
    for name, block in report["blocks"].items():
        addresses[name] = {kind: [block["inputs"][f"{kind}.{pin}"] for pin in range(first, 12)]
                           for kind, first in (("ADDRA", 2), ("ADDRB", 4))}
        clocks[name] = [block["inputs"][f"CLKIN.{pin}"] for pin in (0, 1)]
    return addresses, clocks


def register_fields(endpoint, settings):
    cell, port = endpoint.split(":")
    owner, index = cell.rsplit(".", 1)
    whole = {key: item["value"] for key, item in settings[owner].items() if "." not in key}
    values = {field: settings[owner][f"{field}.{index}"]["value"] for field in CELL}
    half = "T" if port.startswith("FFT") else "B"
    if (values[MUX[port]], values[half + "CLR_SEL"], values[half + "SCLR_DIS"],
        values[half + "SLOAD_EN"], whole["ACLR0_SEL"], whole["ACLR0_INV"]) != (
            "REG", "0", "1", "0", "ACLR0", "0"):
        raise ValueError(f"Unsupported register controls at {endpoint}")
    return cell, owner, half, values, whole


def single_route(routes, port, optional=False):
    matches = observed_routes(routes, port)
    if len(matches) > 1 or not optional and not matches:
        raise ValueError(f"Expected one driver for {port}")
    return matches[0] if matches else None


def data_path(endpoint, cell, half, values, whole, routes, perm):
    port = endpoint.split(":")[1]
    # nextpnr's Cyclone V encoder maps physical PKREG1 to FF output 0.
    packed = values[half + "PKREG" + str(1 - int(port[-1]))] == "1"
    if packed:
        ef = values[half + "EF_SEL"]
        pin = {"T": {"E": "E0", "F": "F1"}, "B": {"E": "E1", "F": "F0"}}[half][ef]
        edge = single_route(routes, f"{cell}:{pin}", optional=True)
        if edge is not None:
            return {"kind": "packed", "pin": pin, "edge": edge}
    if (not packed and (values["TMODE"], values["BMODE"], values["ARITH_SEL"], values["SHARE"])
            == ("E_0", "E_1", "LUT", "0")
            and (not cell.startswith("MLAB.") or (whole["RAM_DIS"], whole["WRITE_EN"]) == ("1", "0"))):
        index = int(half == "B")
        mask = unpack_lut5(int(values["LUT_MASK"], 16), perm if cell.startswith("MLAB.") else range(64))[index]
        axes = AXES[index]
        support = active_axes(mask, axes)
        edges = {pin: single_route(routes, f"{cell}:{pin}", optional=True) for pin in support}
        if all(edge is not None for edge in edges.values()):
            return {"kind": "lut5", "mask_hex": f"{mask:08x}", "axes": axes,
                    "active_axes": support, "edges": edges}
    return {"kind": "d_boundary"}


def register_path(endpoint, settings, routes, perm):
    cell, owner, half, values, whole = register_fields(endpoint, settings)
    reset = f"{owner}:ACLR.0"
    if single_route(routes, reset, optional=True) is not None:
        raise ValueError(f"Unexpected active reset route at {reset}")
    clock = values[half + "CLK_SEL"]
    result = {"clock_select": clock, "reset": reset, "clock": None, "enable": None, "data": None}
    if clock == "OFF":
        return result
    index = int(clock[-1])
    line = whole[f"{clock}_SEL"]
    ingress = whole[f"{line}_SEL"]
    try:
        pin = {"CIN0": 0, "CIN1": 1, "CLKI0": 0, "CLKI1": 1}[ingress]
    except KeyError as error:
        raise ValueError(f"Unsupported data-sourced ALM clock at {endpoint}") from error
    clock_route = single_route(routes, f"{owner}:CLKIN.{pin}")
    result["clock"] = {"edge": clock_route, "local_invert": int(whole[f"{clock}_INV"])}
    if whole[f"EN{index}_EN"] == "1":
        enable_pin = f"{owner}:{ENABLE_PIN[index]}"
        result["enable"] = {"edge": single_route(routes, enable_pin, optional=True),
                            "local_invert": int(whole[f"EN{index}_NINV"]), "pin": enable_pin}
    result["data"] = data_path(endpoint, cell, half, values, whole, routes, perm)
    return result


def reg_edges(register):
    if register["clock"] is None:
        return []
    edges = [register["clock"]["edge"]]
    if register["enable"] and register["enable"]["edge"]:
        edges.append(register["enable"]["edge"])
    data = register["data"]
    if data["kind"] == "packed":
        edges.append(data["edge"])
    elif data["kind"] == "lut5":
        edges.extend(data["edges"].values())
    return edges


def audit_side(root, side, cli, probe, parent):
    model, name = MODELS[side]
    firmware = root / "firmware" / name
    frontier = root / "results/routing" / f"{side}_frontier.txt"
    csv = root / "results/routes_polarity" / f"{side}_paths.csv"
    bt = f"results/routing/{side}.bt"
    addresses, clocks = select_address_edges(parent)
    address_edges = [edge for ports in addresses.values() for pins in ports.values() for edge in pins]
    clock_edges = [edge for pins in clocks.values() for edge in pins]
    outputs = sorted({edge["source"] for edge in address_edges})
    cells = sorted({out.split(":")[0] for out in outputs})
    owners = {cell.rsplit(".", 1)[0] for cell in cells}
    sources = {str(path.relative_to(root)): sha(path) for path in (firmware, frontier, csv)}
    config = read_settings(root, bt, owners, sources)
    if any(parent["source_sha256"].get(path) != value for path, value in sources.items()):
        raise ValueError(f"Lot 022 routing or firmware changed on {side}")
    requests = [(owner, field, None) for owner in sorted(owners) for field in (*BLOCK, *CLOCK, *ENABLE)]
    requests.extend((owner, field, None) for owner in sorted(owners) if owner.startswith("MLAB.")
                    for field in ("RAM_DIS", "WRITE_EN"))
    for cell in cells:
        owner, index = cell.rsplit(".", 1)
        requests.extend((owner, field, int(index)) for field in CELL)
    settings = probe_values(probe, model, firmware, requests, config)
    perm_file = root / "reference/polarity/nextpnr_lab.cc"
    perm = read_permutation(perm_file)
    sources[str(perm_file.relative_to(root))] = sha(perm_file)
    routes = route_table(frontier)
    regs = {out: register_path(out, settings, routes, perm) for out in outputs}
    all_edges = {edge["line"]: edge for edge in address_edges + clock_edges
                 + [edge for reg in regs.values() for edge in reg_edges(reg)]}
    proof = read_route_parity(csv, all_edges)
    verify_native(cli, model, firmware, sources[bt], all_edges.values())
    for edge in all_edges.values():
        record = proof[edge["line"]]
        if record["source"] != edge["source"]:
            raise ValueError(f"Changed route at line {edge['line']}")
        for field, value in (("route_parity", record["parity"]), ("parity_csv_line", record["csv_line"])):
            if field in edge and edge[field] != value:
                raise ValueError(f"Changed route metadata at line {edge['line']}")
            edge[field] = value
    bound = receiver_routes(root, side, address_edges, sources)
    drivers = {edge["source"]: edge["origin_driver"]["invert"] for edge in bound}
    bound_by_line = {edge["line"]: edge for edge in bound}
    for ports in addresses.values():
        for kind, edges in ports.items():
            ports[kind] = [bound_by_line[edge["line"]] for edge in edges]
    for reg in regs.values():
        clock = reg["clock"]
        if clock:
            clock["active_edge"] = "falling" if clock["edge"]["route_parity"] ^ clock["local_invert"] else "rising"
    return {"registers": regs, "driver_invert": drivers, "memory_addresses": addresses,
            "memory_clock_routes": clocks, "settings": settings, "source_sha256": sources,
            "native_scoped_edges_checked": len(all_edges)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mistral", "frontier_probe", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    parent_file = ROOT / "results/m10k_dsp_lot022.json"
    doc = json.loads(parent_file.read_text())["variants"]
    variants = {side: audit_side(ROOT, side, args.mistral.resolve(), args.frontier_probe.resolve(), doc[side])
                for side in MODELS}
    output = {"variants": variants, "parent_sha256": sha(parent_file), "hardware_verified": False}
    args.output.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
