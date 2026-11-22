"""Export the deterministic RGBS color bars used by the OSSC 1.22 AV1 bench."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

WIDTH, HEIGHT, PIXEL_PS = 384, 264, 165_509
ACTIVE_X, ACTIVE_Y, ACTIVE_WIDTH, ACTIVE_HEIGHT = 56, 24, 320, 224
HS_WIDTH, VS_LINES = 28, 8
BARS = (0xFFFFFF, 0xFFFF00, 0x00FFFF, 0x00FF00, 0xFF00FF, 0xFF0000, 0x0000FF, 0x000000)
INJECTION_RGB = (0x3276D6, 0x35BB6E)


def source_raster(vs_offset):
    if not 0 <= vs_offset < WIDTH:
        raise ValueError("VS offset must fit within one line")
    samples = bytearray()
    active = b"".join(rgb.to_bytes(3, "big") * (ACTIVE_WIDTH // len(BARS)) for rgb in BARS)
    line = bytes(3 * ACTIVE_X) + active + bytes(3 * (WIDTH - ACTIVE_X - ACTIVE_WIDTH))
    blank = bytes(3 * WIDTH)
    for y in range(HEIGHT):
        colors = line if ACTIVE_Y <= y < ACTIVE_Y + ACTIVE_HEIGHT else blank
        for x in range(WIDTH):
            hs = x >= HS_WIDTH
            vs = (y * WIDTH + x - vs_offset) % (WIDTH * HEIGHT) >= VS_LINES * WIDTH
            # Composite sync is serrated during vertical sync. The two ideal
            # separated outputs are retained to drive the post-ADC model.
            samples.extend(colors[3*x:3*x+3])
            samples.append((hs == vs) | (hs << 1) | (vs << 2))
    return bytes(samples), active


def export_mire(directory, vs_offset):
    directory.mkdir(parents=True, exist_ok=False)
    samples, active = source_raster(vs_offset)
    (directory / "mire_rgb.ppm").write_bytes(
        f"P6\n{ACTIVE_WIDTH} {ACTIVE_HEIGHT}\n255\n".encode() + active * ACTIVE_HEIGHT
    )
    with (directory / "mire_rgbs.csv").open("w", newline="", encoding="ascii") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("time_ps", "r_u8", "g_u8", "b_u8", "csync_n"))
        writer.writerows((i // 4 * PIXEL_PS, samples[i], samples[i+1], samples[i+2], samples[i+3] & 1)
                         for i in range(0, len(samples), 4))
    (directory / "mire.json").write_text(json.dumps({
        "id": "neoossc-rgbs-bars-v1", "origin": "synthetic", "sample_period_ps": PIXEL_PS,
        "repeat_period_ps": WIDTH * HEIGHT * PIXEL_PS, "total_samples_per_line": WIDTH,
        "lines_per_frame": HEIGHT, "vs_offset_pixels": vs_offset, "visible_width": ACTIVE_WIDTH,
        "visible_height": ACTIVE_HEIGHT, "raster_sha256": hashlib.sha256(samples).hexdigest(),
        "color_order_rgb": [f"#{value:06X}" for value in BARS],
        "scope": "Normalized RGB and logic CSYNC for a calibrated external RGBS video source",
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New output directory")
    parser.add_argument("--vs-offset", type=int, choices=range(WIDTH), default=1, metavar="PIXELS")
    args = parser.parse_args()
    export_mire(args.directory, args.vs_offset)
