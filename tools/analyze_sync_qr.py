#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read one NeoOSSC N2 sync report from the LCD, a QR reader or a photo."""

import argparse
import json
from pathlib import Path
import re
import sys

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
CLOCK_HZ = 27_000_000


def scan_photo(path):
    """Keep image dependencies optional for users copying the LCD text."""
    try:
        from PIL import Image, ImageOps
        import zxingcpp
    except ImportError as exc:
        raise ValueError("Photo support requires: python -m pip install Pillow zxing-cpp") from exc

    try:
        with Image.open(path) as image:
            if image.width * image.height > 50_000_000:
                raise ValueError("Crop the photo to the QR code (maximum 50 megapixels).")
            pixels = ImageOps.exif_transpose(image).convert("L")
            codes = zxingcpp.read_barcodes(pixels, formats=zxingcpp.BarcodeFormat.QRCode)
    except Image.DecompressionBombError as exc:
        raise ValueError("Image too large. Crop the photo to the QR code.") from exc
    if len(codes) != 1:
        raise ValueError(f"Found {len(codes)} QR codes. Include exactly one code and its white border.")
    return codes[0].bytes.decode("ascii")


def measurement(flags, lines, ticks, width):
    """Convert counters only when the frontend considers this timing valid."""
    valid = bool(flags & 8)
    interlaced = bool(flags & 4)
    if valid and (not ticks or lines < (400 if interlaced else 200)):
        raise ValueError("Timing marked valid with impossible period or line count.")
    vertical = CLOCK_HZ / ticks if valid else None
    return {
        "valid": valid,
        "interlaced": interlaced,
        "wide_locked": bool(flags & 16),
        "recent_recovery": bool(flags & 32),
        "lines": lines,
        "field_ticks": ticks,
        "hsync_ticks": width,
        "vertical_hz": vertical,
        "horizontal_hz": vertical * lines / (2 if interlaced else 1) if valid else None,
        "hsync_us": width * 1_000_000 / CLOCK_HZ if valid and width else None,
    }


def decode(text):
    """Decode append_bits() in software/sys_controller/src/sync_diagnostic.c."""
    if not text.isascii():
        raise ValueError("Expected ASCII text from a NeoOSSC N2 report.")
    token = re.sub(r"\s+BACK$", "", text.strip().upper())
    token = "".join(token.split())
    if not re.fullmatch(r"N2-[A-Z2-7]{22}", token):
        raise ValueError("Expected N2- followed by 22 letters A-Z or digits 2-7.")

    # N2 packs exactly 110 bits. Standard byte-aligned Base32 loses the tail.
    bits = 0
    for char in token[3:]:
        bits = (bits << 5) | ALPHABET.index(char)
    remaining = 110

    def take(width):
        nonlocal remaining
        remaining -= width
        return (bits >> remaining) & ((1 << width) - 1)

    lost, have_stable = bool(take(1)), bool(take(1))
    flags = take(7)
    if (flags & 3) == 3:
        raise ValueError("Unsupported input identifier in N2 report.")
    sample = measurement(flags, take(11), take(20), take(8))
    h_total, tolerance = take(12), take(7)
    stable = None
    if have_stable:
        stable = measurement(take(4) << 2, take(11), take(20), take(8))
        if not stable["valid"] or stable["recent_recovery"]:
            raise ValueError("Inconsistent stable reference.")
    elif lost or take(43):
        raise ValueError("Missing or inconsistent stable reference.")

    wide_loss = bool(stable and stable["wide_locked"] and not sample["wide_locked"])
    if lost != bool(stable and (not sample["valid"] or wide_loss)):
        raise ValueError("Loss flag disagrees with the two measurements.")
    if lost:
        event = "wide_lock_lost" if sample["valid"] else "sync_lost"
    elif not sample["valid"]:
        event = "no_valid_timing"
    elif sample["recent_recovery"]:
        event = "recent_recovery"
    elif not stable:
        event = "valid_without_stable_reference"
    else:
        event = "no_loss_recorded"

    return {
        "format": "N2",
        "token": token,
        "input": ("AV1", "AV2", "AV3")[flags & 3],
        "wide_enabled": bool(flags & 64),
        "configured_h_total": h_total,
        "line_tolerance": tolerance,
        "event": event,
        "loss_recorded": lost,
        "sample": sample,
        "stable_reference": stable,
    }


def describe(report):
    result = [f"NeoOSSC N2   {report['token']}"]
    if report.get("source"):
        result.append(f"Source (user label)   {report['source']}")
    wide = "on" if report["wide_enabled"] else "off"
    result.append(f"{report['input']}   Wide {wide}   "
                  f"H total {report['configured_h_total'] or 'test pattern'}   "
                  f"TVP7002 tolerance {report['line_tolerance']}")
    result.append({
        "sync_lost": "Sync lost. Timing became invalid.",
        "wide_lock_lost": "Wide lock lost. Timing remained valid.",
        "no_valid_timing": "No valid timing at the recorded sample.",
        "recent_recovery": "Recent Wide recovery reported.",
        "valid_without_stable_reference": "Valid timing without a confirmed stable reference.",
        "no_loss_recorded": "No loss recorded during capture.",
    }[report["event"]])
    for label, sample in (("Stable reference", report["stable_reference"]),
                          ("First loss" if report["loss_recorded"] else "Last sample", report["sample"])):
        if sample is None:
            continue
        if not sample["valid"]:
            result.append(f"{label}   Invalid timing. Counters may be stale.")
            continue
        mode = "i" if sample["interlaced"] else "p"
        rate = "fields/s" if sample["interlaced"] else "frames/s"
        width = f"{sample['hsync_us']:.3f} us" if sample["hsync_us"] else "unavailable"
        lock = "locked" if sample["wide_locked"] else "unlocked"
        result.append(f"{label}   {sample['lines']}{mode} total   {sample['vertical_hz']:.3f} {rate}   "
                      f"{sample['horizontal_hz']/1000:.3f} kHz   HSYNC {width}   Wide {lock}")
    if report["loss_recorded"]:
        result.append("N2 freezes at the first loss. Subsequent reacquisition is unknown.")
    return "\n".join(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("code", nargs="?", help="N2 text or '-' to read the LCD lines from stdin")
    source.add_argument("--image", type=Path, help="PNG or JPEG containing one QR code")
    parser.add_argument("--source", help="Optional console or board label for tracking")
    parser.add_argument("--json", action="store_true", help="Print all counters and derived values as JSON")
    parser.add_argument("--save", type=Path, help="Save a new JSON report without replacing an existing file")
    args = parser.parse_args()
    try:
        if args.image:
            text = scan_photo(args.image)
        else:
            text = sys.stdin.read() if args.code == "-" else args.code
        report = decode(text)
        if args.source:
            report["source"] = args.source
        data = json.dumps(report, indent=2, ensure_ascii=True)
        if args.save:
            with args.save.open("x", encoding="utf-8") as output:
                output.write(data + "\n")
        print(data if args.json else describe(report))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
