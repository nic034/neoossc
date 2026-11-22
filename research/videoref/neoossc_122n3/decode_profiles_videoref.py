#!/usr/bin/env python3
"""Read proven CRT mask and manual-crop fields of the public .rt4 profile format."""

import argparse
import binascii
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

SD_SHA256 = "c47b53a486b46fda7e8d017f50aab020b0790a0d748185bb0e779a5c383208b8"
HEADER = b"\x52\x54\x34\x4b Profile\0"
FILE_SIZE = 23004
CROP_OFFSETS = {"left": 0x594, "right": 0x494, "top": 0x694, "bottom": 0x794}
NAME_PATTERN = re.compile(r"(?<!\d)(304|320)(?!\d)")


def decode(data):
    if len(data) != FILE_SIZE or not data.startswith(HEADER):
        raise ValueError("Unknown .rt4 layout")
    stored_crc = struct.unpack_from("<H", data, 0x20)[0]
    if binascii.crc_hqx(data[0x80:], 0) != stored_crc:
        raise ValueError("Profile CRC-16 mismatch")
    mask_enabled = data[0x8c]
    if mask_enabled not in (0, 1):
        raise ValueError(f"Unknown mask enabled encoding: {mask_enabled}")
    width, height, output_width, output_height = struct.unpack_from("<4I", data, 0x0d28)
    return {
        "sha256": sha256(data).hexdigest(),
        "crc16": f"{stored_crc:04x}",
        "mask_enabled": bool(mask_enabled),
        "mask_strength_raw": struct.unpack_from("<b", data, 0x2a0)[0],
        "mask_path": data[0x90:0x190].split(b"\0", 1)[0].decode("utf-8", errors="replace"),
        "manual_crop_240p": {name: struct.unpack_from("<h", data, offset)[0]
                             for name, offset in CROP_OFFSETS.items()},
        "scaler_geometry": {"input_width": width, "input_height": height,
                            "scaled_width": output_width, "scaled_height": output_height},
    }


def inspect_sd(path):
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != SD_SHA256:
        raise ValueError("SD pack SHA-256 differs from the published 1.9.6 reference")
    report, groups, crt_examples = {}, {}, {}
    with ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            if Path(name).name in ("Consumer Slot Mask.rt4", "Consumer Trinitron.rt4", "Hi-Res Dot Mask.rt4"):
                crt_examples[name] = decode(archive.read(name))
            if not name.startswith(("profile/SNK Neo Geo AES/", "profile/SNK Neo Geo MVS/")) or not name.endswith(".rt4"):
                continue
            contents = archive.read(name)
            report[name] = decode(contents)
            bits = NAME_PATTERN.search(Path(name).name)
            if bits:
                key = str(Path(name).parent / NAME_PATTERN.sub("{width}", Path(name).name, count=1))
                groups.setdefault(key, {})[bits.group()] = contents
    diffs = {}
    for name, group in groups.items():
        if set(group) == {"304", "320"}:
            for width, profile in group.items():
                geometry = decode(profile)["scaler_geometry"]
                if (geometry["input_width"], geometry["input_height"]) != (int(width), 224):
                    raise ValueError(f"{name}: unexpected source dimensions")
                factor = re.search(r" (09|10)[xX]\b", name)
                if factor:
                    scale = int(factor[1])
                    if (geometry["scaled_width"], geometry["scaled_height"]) != (int(width) * scale, 224 * scale):
                        raise ValueError(f"{name}: unexpected integer scaling")
            diffs[name] = [f"0x{pos:04x}" for pos in range(0x80, FILE_SIZE)
                           if group["304"][pos] != group["320"][pos]]
    return {"sd_sha256": digest, "profiles": report, "crt_mask_examples": crt_examples,
            "width_pair_diff_offsets": diffs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    data = inspect_sd(args.input) if args.input.suffix.lower() == ".zip" else decode(args.input.read_bytes())
    print(json.dumps(data, indent=2))
