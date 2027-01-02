#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read NeoOSSC N2/N3/N4 diagnostic reports from the LCD, a QR reader or a photo."""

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
    """Decode the stable N2 prefix and the extended N3/N4 report."""
    if not text.isascii():
        raise ValueError("Expected ASCII text from a NeoOSSC report.")
    token = re.sub(r"\s+BACK$", "", text.strip().upper())
    # LCD fallback shows five 28-character fragments with page labels.
    token = re.sub(r"\s+[1-5]/5\b", "", token)
    token = "".join(token.split())
    if not re.fullmatch(r"N2-[A-Z2-7]{22}|N[34]-[A-Z2-7]{119}", token):
        raise ValueError("Expected N2- plus 22 or N3-/N4- plus 119 Base32 characters.")
    modern = token.startswith(("N3-", "N4-"))
    n4 = token.startswith("N4-")

    # Neither format uses byte-aligned Base32. N3 includes a bitwise CRC-16.
    bits = 0
    for char in token[3:]:
        bits = (bits << 5) | ALPHABET.index(char)
    remaining = 595 if modern else 110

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

    report = {
        "format": token[:2],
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
    if not modern:
        return report

    health_fields = [("duration_s", 6), ("good_samples", 10), ("sync_drops", 10),
                     ("flags", 6), ("min_field_ticks", 20), ("max_field_ticks", 20)]
    health = {name: take(width) for name, width in health_fields}
    health_flags = health.pop("flags")
    health.update({name: bool(health_flags & (1 << bit)) for bit, name in enumerate((
        "interrupted", "incomplete", "varied", "recovered", "unlocked", "interlaced"))})

    # Both counters saturate on the controller. Preserve the numeric fields
    # for existing readers and mark them as lower bounds where needed.
    for field in ("good_samples", "sync_drops"):
        health[field + "_at_limit"] = health[field] == 1023

    input_fields = [
        ("sampler_phase", 5), ("sync_vth", 5), ("vsync_thold", 8),
        ("pre_coast", 4), ("post_coast", 4), ("video_lpf", 3),
        ("sync_lpf", 3), ("stc_lpf", 3), ("ypbpr_cs", 2),
        ("wide_sync", 2), ("sync_policy", 2), ("genlock", 1),
        ("fit_480", 2), ("frame_x_bias", 6), ("frame_y_bias", 6),
        ("crop_left", 5), ("crop_right", 5), ("crop_top", 4),
        ("crop_bottom", 4), ("pm_240p", 3), ("l2_mode", 3),
        ("l3_mode", 3), ("full_vs_bypass", 1),
        ("input_h_active", 12), ("input_v_active", 11),
    ]
    settings = {name: take(width) for name, width in input_fields}
    settings["frame_x_pixels"] = settings["frame_x_bias"] - 16
    settings["frame_y_pixels"] = settings["frame_y_bias"] - 16

    output_fields = [
        ("h_active", 12), ("v_active", 11), ("h_total", 13),
        ("v_total", 12), ("pixel_clock_khz", 18),
        ("h_synclen", 8), ("v_synclen", 4),
        ("h_backporch", 12), ("v_backporch", 11), ("vic", 8),
        ("tx_mode_code", 2), ("ycbcr_setting_code", 2),
        ("ycbcr_bt709", 1), ("pq_request", 1), ("hdmi_ar", 2),
        ("pixel_repeat", 2), ("hdmi_itc", 1),
        ("audio_enabled", 1), ("output_live", 1),
        ("h_total_adj", 5), ("full_tx_setup", 1),
        ("tx_pixelrep", 2), ("hdmi_pr2x_disable", 1),
        ("audio_downsample", 1),
    ]
    output = {name: take(width) for name, width in output_fields}
    output["tx_mode"] = ("HDMI_RGB", "HDMI_YCbCr444", "DVI", "reserved")[
        output["tx_mode_code"]]
    output["ycbcr_setting"] = ("Auto", "BT.601", "BT.709", "reserved")[
        output["ycbcr_setting_code"]]
    pixels = output["h_total"] * output["v_total"]
    output["refresh_hz_estimate"] = (output["pixel_clock_khz"] * 1000 / pixels
                                      if pixels and output["output_live"] else None)
    output["h_frontporch"] = output["h_total"] - output["h_active"] - (
        output["h_backporch"] + output["h_synclen"])
    output["v_frontporch"] = output["v_total"] - output["v_active"] - (
        output["v_backporch"] + output["v_synclen"])

    edid_fields = [
        ("valid", 1), ("cta_valid", 1),
        ("cta_ycbcr444", 1), ("cta_ycbcr422", 1), ("manufacturer_raw", 16),
        ("product", 16), ("serial", 32), ("preferred_width", 12),
        ("preferred_height", 12), ("preferred_hz_x100", 15),
        ("extensions", 4), ("pcm_channels", 4), ("pcm_rates", 7),
        ("basic_audio", 1), ("pq", 1), ("hlg", 1), ("bt2020_rgb", 1),
    ]
    sink = {name: take(width) for name, width in edid_fields}
    vendor = sink["manufacturer_raw"]
    letters = ((vendor >> 10) & 31, (vendor >> 5) & 31, vendor & 31)
    sink["manufacturer"] = "".join(chr(n + 64) for n in letters) if all(
        1 <= n <= 26 for n in letters) and sink["valid"] else None
    sink["preferred_hz"] = sink["preferred_hz_x100"] / 100 if sink["valid"] else None

    fw_major, fw_minor, fw_tag = take(5), take(7), take(16)
    if n4:
        hdr_selected, hlg_request, hpll2x = take(2), take(1), take(1)
        output["hdr_selected"] = ("Off", "reserved", "PQ", "HLG")[hdr_selected]
        output["hdr_requested"] = "HLG" if hlg_request else "PQ" if output["pq_request"] else "Off"
        settings["tvp_hpll2x"] = bool(hpll2x)
        if hdr_selected == 1 or (hlg_request and output["pq_request"]):
            raise ValueError("Invalid N4 HDR state.")
    recorded_crc = take(16)
    padding = 0 if n4 else take(4)
    crc = 0xffff
    for shift in range(594, 15 if n4 else 19, -1):
        bit = (bits >> shift) & 1
        carry = bool(crc & 0x8000)
        crc = ((crc << 1) ^ (0x1021 if carry ^ bool(bit) else 0)) & 0xffff
    if remaining or padding or recorded_crc != crc:
        raise ValueError("Diagnostic CRC-16 mismatch; rescan the QR or check all LCD pages.")
    report.update({
        "health": health, "input_settings": settings, "output": output,
        "sink_edid": sink,
        "firmware": {"major": fw_major, "minor": fw_minor,
                     "suffix_tag_crc16": f"{fw_tag:04X}",
                     "known_suffix": {0xDB65: "n4syncv", 0x2A8A: "n4syncy",
                                      0x1AE9: "n4syncz", 0x87B0: "n4hdr1", 0xB7D3: "n4hdr2", 0xA7F2: "n4hdr3"}.get(fw_tag)},
    })
    return report


def describe(report):
    result = [f"NeoOSSC {report['format']}   {report['token']}"]
    if report.get("source"):
        result.append(f"Source (user label)   {report['source']}")
    wide = "on" if report["wide_enabled"] else "off"
    result.append(f"{report['input']}   Wide {wide}   "
                  f"H total {report['configured_h_total'] or 'test pattern'}   "
                  f"TVP7002 tolerance {report['line_tolerance']}")
    summary = {
        "sync_lost": "Sync lost. Timing became invalid.",
        "wide_lock_lost": "Wide lock lost. Timing remained valid.",
        "no_valid_timing": "No valid timing at the recorded sample.",
        "recent_recovery": "Recent Wide recovery reported.",
        "valid_without_stable_reference": "Valid timing without a confirmed stable reference.",
        "no_loss_recorded": "No loss recorded during capture.",
    }[report["event"]]
    if report["event"] == "no_loss_recorded" and report.get("health", {}).get("sync_drops"):
        summary = "Input drops occurred before a stable reference was available."
    result.append(summary)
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
    if report["loss_recorded"] and report["format"] == "N2":
        result.append("Sync capture freezes at the first loss. Subsequent reacquisition is unknown.")
    if report["format"] in ("N3", "N4"):
        h, cfg, out, sink = (report[key] for key in (
            "health", "input_settings", "output", "sink_edid"))
        if report["loss_recorded"]:
            result.append("The first loss is frozen. Window statistics continue until capture ends.")
        good = str(h["good_samples"]) + ("+" if h["good_samples_at_limit"] else "")
        drops = str(h["sync_drops"]) + ("+" if h["sync_drops_at_limit"] else "")
        result.append(f"Window {h['duration_s']} s with {good} good samples, "
                      f"{drops} input sync drops, field ticks "
                      f"{h['min_field_ticks']}..{h['max_field_ticks']}.")
        flags = [key for key in ("interrupted", "incomplete", "varied", "recovered",
                                "unlocked", "interlaced") if h[key]]
        if flags:
            result.append("Window flags include " + ", ".join(flags) + ".")
        result.append(f"Input settings: phase {cfg['sampler_phase']}/31, "
                      f"Wide {cfg['wide_sync']}, strategy {cfg['sync_policy']}, "
                      f"sampling {report['configured_h_total']}, "
                      f"active {cfg['input_h_active']}x{cfg['input_v_active']}, "
                      f"framing X/Y {cfg['frame_x_pixels']:+}/{cfg['frame_y_pixels']:+}, "
                      f"crop L/R/T/B {cfg['crop_left']}/{cfg['crop_right']}/"
                      f"{cfg['crop_top']}/{cfg['crop_bottom']}.")
        rate = f"{out['refresh_hz_estimate']:.3f}" if out["refresh_hz_estimate"] else "unknown"
        result.append(f"Output: {out['h_active']}x{out['v_active']} "
                      f"total {out['h_total']}x{out['v_total']}, "
                      f"{out['pixel_clock_khz']/1000:.3f} MHz, ~{rate} Hz, "
                      f"V front/back/sync {out['v_frontporch']}/{out['v_backporch']}/"
                      f"{out['v_synclen']}, H front/back/sync "
                      f"{out['h_frontporch']}/{out['h_backporch']}/{out['h_synclen']}.")
        matrix = ("BT.709" if out["ycbcr_bt709"] else "BT.601") if (
            out["tx_mode"] == "HDMI_YCbCr444") else "N/A"
        result.append(f"HDMI: {out['tx_mode']}, matrix {out['ycbcr_setting']} -> {matrix}, "
                      f"VIC {out['vic']}, PQ request {bool(out['pq_request'])}, "
                      f"audio {bool(out['audio_enabled'])}, "
                      f"ITC {bool(out['hdmi_itc'])}.")
        if report["format"] == "N4":
            result.append(f"HDR flag selected {out['hdr_selected']}; transmitter request {out['hdr_requested']}. "
                          f"Full TX setup {bool(out['full_tx_setup'])}, TVP HPLL2x allowed {cfg['tvp_hpll2x']}.")
        if sink["valid"]:
            timing = (f"{sink['preferred_width']}x{sink['preferred_height']} "
                      f"@{sink['preferred_hz']:.2f} Hz" if sink["preferred_width"]
                      else "unavailable")
            result.append(f"TV EDID {sink['manufacturer'] or 'unknown'} product "
                          f"{sink['product']:04X}, serial {sink['serial']:08X}, "
                          f"preferred timing {timing}.")
            if sink["cta_valid"]:
                result.append(f"CTA flags YCbCr444 {bool(sink['cta_ycbcr444'])}, "
                              f"YCbCr422 {bool(sink['cta_ycbcr422'])}, "
                              f"PQ {bool(sink['pq'])}, HLG {bool(sink['hlg'])}.")
            else:
                result.append("CTA unavailable. YCbCr and HDR capabilities are unknown.")
        else:
            result.append("TV EDID unavailable at QR opening. HDMI receiver state is unknown.")
        fw = report["firmware"]
        result.append(f"Firmware {fw['major']}.{fw['minor']:02d}"
                      f"{fw['known_suffix'] or ''}, suffix tag "
                      f"{fw['suffix_tag_crc16']}; diagnostic CRC-16 verified.")
        result.append("EDID is advertised capability, not a reading of the TV HDMI mode. "
                      "The OSSC cannot confirm a TV-side blackout from this QR alone.")
    return "\n".join(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("code", nargs="?", help="N2/N3/N4 text or '-' to read LCD fragments from stdin")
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
