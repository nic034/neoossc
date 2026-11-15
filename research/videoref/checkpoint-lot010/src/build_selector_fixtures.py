"""Build one-bit programmable-inverter fixtures with pinned Mistral."""
import argparse
import csv
import hashlib
import json
import subprocess
from pathlib import Path

import extract
import validate_integrity

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "selectors" / "fixtures"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*args):
    subprocess.run(list(map(str, args)), check=True, stdout=subprocess.DEVNULL)


def expected_flat_bit(die, meta, x, y):
    model = extract.MODELS[die]
    quotient, remainder = divmod(y + meta["padding"] - 32, model["frame"] - 7)
    position = 224 + (31 ^ quotient) + 32 * remainder
    return x * meta["frame_bytes"] * 8 + position


def build_one(mistral, key, die, model, rbf_name):
    rows = list(csv.DictReader((ROOT / "results" / "selectors" / f"{key}_used_selectors.csv").open()))
    selected = next(row for row in rows if ":CLOCK_CHIPID" in row["node"])
    original_bt = ROOT / "results" / "routing" / f"{key}.bt"
    directory = OUT / key
    directory.mkdir(parents=True, exist_ok=True)
    mutated_bt = directory / "selector_active.bt"
    mutated_bt.write_text(original_bt.read_text() + f"i {selected['node']} 1\n")
    mutated_rbf = directory / "selector_active.rbf"
    decompiled_bt = directory / "selector_active_decompiled.bt"
    roundtrip_rbf = directory / "selector_active_roundtrip.rbf"
    run(mistral, "comp", mutated_bt, mutated_rbf)
    run(mistral, "decomp", model, mutated_rbf, decompiled_bt)
    run(mistral, "comp", decompiled_bt, roundtrip_rbf)

    record = f"i {selected['node']} 1"
    decompiled_records = [line.split(";", 1)[0].rstrip() for line in decompiled_bt.read_text().splitlines()]
    if record not in decompiled_records:
        raise AssertionError((key, record))

    original = ROOT / "firmware" / rbf_name
    original_framed, meta = extract.load_rbf(original.read_bytes(), die)
    mutated_framed, mutated_meta = extract.load_rbf(mutated_rbf.read_bytes(), die)
    if meta["frame_bytes"] != mutated_meta["frame_bytes"]:
        raise AssertionError("frame geometry changed")
    changed = []
    for byte_index, (before, after) in enumerate(zip(original_framed, mutated_framed)):
        difference = before ^ after
        for bit in range(8):
            if difference & (1 << bit):
                changed.append(byte_index * 8 + bit)
    expected = expected_flat_bit(die, meta, int(selected["cram_x"]), int(selected["cram_y"]))
    frame_bits = meta["frame_bytes"] * 8
    if {bit // frame_bits for bit in changed} != {int(selected["cram_x"])}:
        raise AssertionError((key, "changes escaped target CRAM frame", changed))
    def integrity_bit(bit):
        local = bit % frame_bits
        return frame_bits - 64 <= local < frame_bits - 32 or frame_bits - 16 <= local < frame_bits
    data_changes = [bit for bit in changed if not integrity_bit(bit)]
    if data_changes != [expected]:
        raise AssertionError((key, data_changes, expected))
    validate_integrity.validate(mutated_rbf.read_bytes(), die)
    if sha(mutated_rbf) != sha(roundtrip_rbf):
        raise AssertionError((key, "mutated roundtrip mismatch"))
    (directory / "mutation_record.txt").write_text(record + "\n")
    mutated_bt.unlink()
    decompiled_bt.unlink()
    roundtrip_rbf.unlink()
    return {
        "node": selected["node"],
        "raw_node": selected["raw_node"],
        "cram_coordinate": [int(selected["cram_x"]), int(selected["cram_y"])],
        "original_selection_bit": 0,
        "mutated_selection_bit": 1,
        "changed_uncompressed_cram_bits_total": len(changed),
        "changed_data_bits": 1,
        "changed_integrity_bits": len(changed) - 1,
        "changed_flat_data_bit": data_changes[0],
        "expected_flat_data_bit": expected,
        "mutated_integrity_valid": True,
        "decompiler_emits_active_record": True,
        "mutated_rbf_sha256": sha(mutated_rbf),
        "mutated_roundtrip_byte_exact": True,
        "hardware_loaded": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mistral", type=Path)
    args = parser.parse_args()
    result = {
        "ce": build_one(args.mistral, "ce", "gt75f", "5CEBA5F23C7", "videorefce_196.rbf"),
        "pro": build_one(args.mistral, "pro", "gt150f", "5CEBA7F23C7", "videoref_196.rbf"),
        "scope": "one-bit differential fixtures in pinned Mistral software model",
        "hardware_verified": False,
    }
    (OUT / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
