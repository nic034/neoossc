"""Read the five M10K images and verify their connections to the lot 021 DSPs."""

import argparse
import json
from pathlib import Path

from audit_alm_fanout_lot020 import probe_values
from audit_alm_paths_lot015 import read_settings
from audit_carry_prefix_lot018 import receiver_routes
from audit_dsp_datain import read_route_parity
from audit_sequential_controls import observed_routes, route_table, sha
from audit_video_dsp_lot021 import verify_native
from check_mistral_frontier_probe import MODELS

ROOT = Path(__file__).resolve().parents[1]
ROW_COUNT = 256
WIDE_BITS = 40
NARROW_BITS = 10
WORDS_PER_ROW = WIDE_BITS // NARROW_BITS

# nextpnr bitstream.cc and pack.cc at the referenced revision.
REFERENCE = {
    "revision": "15b77f5f42e86b915820261533817de1e902095d",
    "bitstream_blob": "b46a9f6b38ab6c59a2ca9e0dff910adef4fa3f94",
    "packer_blob": "5dae4034c01c66c132f6223bbab08d03f0400176",
}
PROFILE = {
    "A_DATA_WIDTH": "10", "B_DATA_WIDTH": "40", "A_OUTPUT_SEL": "REG", "B_OUTPUT_SEL": "REG",
    "TRUE_DUAL_PORT": "0", "PACK_MODE": "0", "DISABLE_UNUSED": "0",
    "A_DATA_FLOW_THRU": "0", "B_DATA_FLOW_THRU": "0",
    "A_FAST_WRITE": "FAST", "B_FAST_WRITE": "FAST",
}
CLOCK_FIELDS = (
    "TOP_CLK_SEL", "TOP_CLK_INV", "TOP_CORECLK_SEL", "TOP_INCLK_SEL", "TOP_OUTCLK_SEL",
    "BOT_CLK_SEL", "BOT_CLK_INV", "BOT_CORECLK_SEL", "BOT_INCLK_SEL", "BOT_OUTCLK_SEL",
    "BOT_1_CORECLK_SEL", "BOT_1_INCLK_SEL", "BOT_1_OUTCLK_SEL",
)
CONTROL_FIELDS = (
    "TOP_R_SEL", "TOP_R_INV", "TOP_W_SEL", "TOP_W_INV", "TOP_CLR_SEL",
    "TOP_CE0_SEL", "TOP_CE1_SEL", "BOT_R_SEL", "BOT_R_INV", "BOT_W_SEL", "BOT_W_INV",
    "BOT_CLR_SEL", "BOT_CE0_SEL", "BOT_CE1_SEL",
)


def decode_initial(stored):
    """Decode one inverted, interleaved 40-bit nextpnr RAM row."""
    return sum((1 ^ ((stored >> bit) & 1)) << (10 * (0, 2, 1, 3)[bit % 4] + bit // 4)
               for bit in range(WIDE_BITS))


def read_output_bit(source):
    _, pin = source.split(":")
    port, index = pin.split(".")
    offset = {"DATAAOUT": 0, "DATABOUT": 20}[port]
    if not 0 <= int(index) < 20:
        raise ValueError(f"Unexpected M10K output: {source}")
    return offset + int(index)


def dsp_edges(previous):
    return [pin["edge"] for tile in previous["tiles"].values() for lane in tile["lanes"].values()
            for pins in lane["operands"].values() for pin in pins
            if pin.get("edge", {}).get("source", "").startswith("M10K.")]


def audit_variant(root, side, cli, probe, previous):
    model, name = MODELS[side]
    results = root / "results"
    firmware = root / "firmware" / name
    frontier = results / f"routing/{side}_frontier.txt"
    parity_path = results / f"routes_polarity/{side}_paths.csv"
    bt = f"results/routing/{side}.bt"
    output_edges = dsp_edges(previous)
    tiles = sorted({edge["source"].split(":")[0] for edge in output_edges})
    hashes = {str(path.relative_to(root)): sha(path) for path in (firmware, frontier, parity_path)}
    config = read_settings(root, bt, tiles, hashes)
    if any(previous["source_sha256"].get(path) != value for path, value in hashes.items()):
        raise ValueError(f"Lot 021 input hashes changed on {side}")

    requests = [(tile, field, None) for tile in tiles
                for field in sorted((*PROFILE, *CLOCK_FIELDS, *CONTROL_FIELDS))]
    requests.extend((tile, "RAM", row) for tile in tiles for row in range(ROW_COUNT))
    for tile in tiles:
        for row in range(ROW_COUNT):
            raw = config[tile].get(f"RAM.{row}")
            if raw:
                raw["value"] = raw["value"].replace(".", "")
    settings = probe_values(probe, model, firmware, requests, config)

    routes = route_table(frontier)
    inputs = {}
    for tile in tiles:
        inputs[tile] = {}
        ranges = {"ADDRA": range(12), "ADDRB": range(12), "DATAAIN": range(20), "DATABIN": range(20),
                  "CLKIN": range(8), "ENABLE": range(4), "RDEN": range(2), "WREN": range(2),
                  "ACLR": range(2), "BYTEENABLEA": range(2), "BYTEENABLEB": range(2)}
        ports = [f"{group}.{pin}" for group, bounds in ranges.items() for pin in bounds]
        ports.extend(("ADDRSTALLA", "ADDRSTALLB"))
        for port in ports:
            matches = observed_routes(routes, f"{tile}:{port}")
            if len(matches) > 1:
                raise ValueError(f"Multiple route drivers at {tile}:{port}")
            if matches:
                inputs[tile][port] = matches[0]
        for port, pins in (("ADDRA", range(2, 12)), ("ADDRB", range(4, 12)), ("CLKIN", range(2))):
            if {p for p in inputs[tile] if p.startswith(port + ".")} != {f"{port}.{i}" for i in pins}:
                raise ValueError(f"Incomplete {port} routing at {tile}")
        if any(port.split(".")[0] not in {"ADDRA", "ADDRB", "DATAAIN", "CLKIN"}
               for port in inputs[tile]):
            raise ValueError(f"Unexpected RAM control route at {tile}")

    all_edges = {edge["line"]: edge for pins in inputs.values() for edge in pins.values()}
    all_edges.update((edge["line"], edge) for edge in output_edges)
    proof = read_route_parity(parity_path, all_edges)
    verify_native(cli, model, firmware, hashes[bt], all_edges.values())

    def bind(edge):
        native = proof[edge["line"]]
        if native["source"] != edge["source"]:
            raise ValueError(f"Routing source changed at line {edge['line']}")
        return {**edge, "route_parity": native["parity"], "parity_csv_line": native["csv_line"]}

    for edge in output_edges:
        if edge != bind(edge):
            raise ValueError(f"Changed DSP route from {edge['source']}")
    bound_outputs = receiver_routes(root, side, output_edges, hashes)
    nodes = f"results/routes_polarity/{side}_nodes.csv"
    if hashes[nodes] != previous["source_sha256"][nodes]:
        raise ValueError(f"Source output driver model changed on {side}")

    blocks = {}
    for tile in tiles:
        report = settings[tile]
        if any(report[field]["value"] != expected for field, expected in PROFILE.items()):
            raise ValueError(f"Unsupported M10K profile at {tile}")
        raw = [report.pop(f"RAM.{row}") for row in range(ROW_COUNT)]
        if any(len(record["value"]) != WIDE_BITS // 4 for record in raw):
            raise ValueError(f"Unexpected RAM image width at {tile}")
        words = [decode_initial(int(record["value"], 16)) for record in raw]
        blocks[tile] = {
            "settings": report, "inputs": {port: bind(edge) for port, edge in inputs[tile].items()},
            "initial_words_hex": [f"{word:010x}" for word in words],
            "raw_ram_words_hex": [record["value"] for record in raw],
            "outputs": [{**edge, "logical_bit": read_output_bit(edge["source"])}
                        for edge in bound_outputs if edge["source"].startswith(tile + ":")],
        }
    return {"blocks": blocks, "source_sha256": hashes, "native_scoped_edges_checked": len(all_edges),
            "parent_sha256": sha(results / "video_dsp_lot021.json")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mistral", "frontier_probe", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prior = json.loads((ROOT / "results/video_dsp_lot021.json").read_text())
    reports = {side: audit_variant(ROOT, side, args.mistral.resolve(), args.frontier_probe.resolve(), prior[side])
               for side in MODELS}
    result = {"hardware_verified": False, "nextpnr_reference": REFERENCE, "variants": reports}
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
