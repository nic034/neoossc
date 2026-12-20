#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Model the OSSC v1.12 raw-SD copy loop; this is not hardware qualification.

Pinned source: marqs85/ossc 429b0f720178f98e96b7ab63ff79934ed6026536,
software/sys_controller/{ossc/firmware.c,memory/sdcard.c,memory/flash.h}.
The model covers SD blocks, erase addresses, byte bit reversal, and readback.
It does not execute the EPCQ HAL, configure the FPGA, or boot the board.
"""

import argparse
import hashlib
import json
from pathlib import Path
import zlib

try:
    from .check_update_image import inspect_image
except ImportError:  # Running the file directly from tools/.
    from check_update_image import inspect_image


SD_BLOCK = 512
PAGE = 256
PAGES_PER_SECTOR = 256
SECTOR = PAGE * PAGES_PER_SECTOR
BIT_REVERSE = bytes(int(f"{value:08b}"[::-1], 2) for value in range(256))


def model_stock112_copy(image: bytes, flash_bytes: int = 2 * 1024 * 1024) -> dict:
    """Return bounded in-memory copy evidence for a validated primary image."""
    layout = inspect_image(image, flash_bytes, source_firmware="1.12")
    payload = image[SD_BLOCK:]
    remaining = len(payload)
    flash = bytearray(b"\xa5" * flash_bytes)
    sd_block = 1
    flash_page = 0
    erase_starts = []

    while remaining:
        count = min(remaining, SD_BLOCK)
        chunk = image[sd_block * SD_BLOCK:sd_block * SD_BLOCK + count]
        if len(chunk) != count:
            raise ValueError("SD block is truncated")
        address = flash_page * PAGE
        if flash_page % PAGES_PER_SECTOR == 0:
            if address + SECTOR > flash_bytes:
                raise ValueError("modeled sector erase exceeds flash")
            flash[address:address + SECTOR] = b"\xff" * SECTOR
            erase_starts.append(address)
        if address + count > flash_bytes:
            raise ValueError("modeled page write exceeds flash")
        flash[address:address + count] = chunk.translate(BIT_REVERSE)
        sd_block += 1
        flash_page += count // PAGE  # Exact v1.12 copy_sd_to_flash step.
        remaining -= count

    erased_end = erase_starts[-1] + SECTOR
    readback = bytes(flash[:len(payload)]).translate(BIT_REVERSE)
    outside_unchanged = all(value == 0xA5 for value in flash[erased_end:])
    profiles_unchanged = all(value == 0xA5 for value in flash[layout["profile_area_start"]:])
    if (erased_end != layout["erase_end_exclusive"] or
            readback != payload or
            zlib.crc32(readback) != zlib.crc32(payload) or
            not outside_unchanged or not profiles_unchanged):
        raise ValueError("modeled stock 1.12 copy/readback or region guard failed")

    return {
        "scope": "Stock v1.12 copy loop modeled in memory; no EPCQ/FPGA/board execution",
        "stock_source_commit": "429b0f720178f98e96b7ab63ff79934ed6026536",
        "image_sha256": hashlib.sha256(image).hexdigest(),
        "payload_bytes": len(payload),
        "erase_starts": erase_starts,
        "erased_end_exclusive": erased_end,
        "programmed_end_exclusive": len(payload),
        "readback_crc32": f"{zlib.crc32(readback):08x}",
        "readback_matches_payload": True,
        "outside_erased_unchanged": outside_unchanged,
        "profile_area_start": layout["profile_area_start"],
        "profile_area_unchanged": profiles_unchanged,
        "modeled_flash_bytes": flash_bytes,
        "hardware_qualified": False,
        "flash_release_allowed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Complete raw-SD updater image")
    parser.add_argument("--flash-bytes", type=int, default=2 * 1024 * 1024,
                        help="Assumed flash capacity (default: 2 MiB)")
    args = parser.parse_args()
    try:
        report = model_stock112_copy(args.image.read_bytes(), args.flash_bytes)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
