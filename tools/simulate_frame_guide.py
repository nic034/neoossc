#!/usr/bin/env python3
"""Illustrative 480p guide preview; no game footage or device capture."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont


def render(destination: Path) -> None:
    out = Image.new("RGB", (1280, 665), "#e8edf5")
    d = ImageDraw.Draw(out)
    root = "/usr/share/fonts/truetype/dejavu/"
    title = ImageFont.truetype(root + "DejaVuSans-Bold.ttf", 27)
    body = ImageFont.truetype(root + "DejaVuSans.ttf", 16)
    mono = ImageFont.truetype(root + "DejaVuSansMono.ttf", 17)
    d.text((50, 23), "NeoOSSC | live 480p frame guide", font=title, fill="#162b45")
    d.text((51, 60), "Preview of the colored raster, picture outline and quarter grid", font=body, fill="#486079")
    x0, y0 = 48, 105
    raster = Image.new("RGB", (640, 480), "#061129")
    r = ImageDraw.Draw(raster)
    # Simple original pixel-art style test scene, with no external footage.
    for y in range(24, 456):
        t = (y - 24) / 432
        r.line((8, y, 631, y), fill=(int(15 + 41*t), int(47 + 55*t), int(117 + 55*t)))
    for n in range(16):
        px = 12 + n*40
        peak = 155 + (n*73 % 140)
        r.polygon([(px-40, 456), (px, peak), (px+48, 456)], fill="#1d3263")
    for x in range(8, 632, 16):
        r.line((x, 405, x, 455), fill="#405baa", width=1)
    for y in range(407, 456, 16):
        r.line((8, y, 631, y), fill="#405baa", width=1)
    r.rectangle((90, 365, 550, 402), fill="#0c204b")
    r.text((110, 371), "BOTTOM STATUS: all source lines present", font=mono, fill="white")
    # Red marks the transmitted active raster. Yellow is the adjusted picture.
    r.rectangle((2, 2, 637, 477), outline="#ff4247", width=2)
    r.rectangle((8, 24, 631, 455), outline="#ffe050", width=2)
    for x in (160, 320, 480):
        r.line((x, 4, x, 475), fill="#37d9f3", width=1)
    for y in (120, 240, 360):
        r.line((4, y, 635, y), fill="#37d9f3", width=1)
    r.ellipse((315, 235, 325, 245), outline="#37d9f3", width=2)
    out.paste(raster, (x0, y0))
    d.rectangle((x0-3, y0-3, x0+642, y0+482), outline="#23364f", width=3)

    panel = (730, 105, 1235, 584)
    d.rounded_rectangle(panel, 13, fill="#0755b8", outline="#11377b", width=3)
    d.text((754, 125), "PICTURE > SCREEN SIZE", font=title, fill="white")
    rows = ["480p screen fit    Top 8 / bot 24",
            "Frame adjust >",
            "Alignment grid    On",
            "Move horizontal   +8 pixels",
            "Move vertical     -8 pixels",
            "Left edge         8 pixels",
            "Right edge        8 pixels",
            "Top edge          8 pixels",
            "Bottom edge       8 pixels",
            "Reset framing"]
    for i, row in enumerate(rows):
        y = 181 + i*37
        if i == 2:
            d.rectangle((744, y-4, 1218, y+28), fill="#184083")
        d.text((752, y), row, font=mono, fill="#dcf3ff" if i != 2 else "#fef26d")
    d.text((52, 609), "RED  output boundary", font=body, fill="#a82338")
    d.text((280, 609), "YELLOW  image window", font=body, fill="#8b6a00")
    d.text((522, 609), "CYAN  quarter grid", font=body, fill="#08798e")
    d.text((759, 609), "Illustration only; TV crop varies.", font=body, fill="#455d76")
    destination.parent.mkdir(parents=True, exist_ok=True)
    out.save(destination)


if __name__ == "__main__":
    render(Path(sys.argv[1] if len(sys.argv)>1 else "frame-guide.png"))
