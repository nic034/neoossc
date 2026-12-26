#!/usr/bin/env python3
"""Draw the 448-line Neo Geo image in three unscaled 480p positions.

The simulated 24-line TV crop is deliberately illustrative: the firmware
cannot measure how much a particular television overscans its HDMI input.
"""

from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont


def render(destination: Path, tv_crop: int = 24) -> None:
    assert 0 <= tv_crop <= 32
    width, height = 1150, 695
    image = Image.new("RGB", (width, height), "#eef3fb")
    draw = ImageDraw.Draw(image)
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    bold_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    title = ImageFont.truetype(bold_path, 28)
    heading = ImageFont.truetype(bold_path, 18)
    body = ImageFont.truetype(font_path, 14)
    small = ImageFont.truetype(font_path, 12)
    draw.text((38, 22), "480p screen fit: 448 game lines, no scaling", font=title, fill="#142237")
    draw.text((39, 62), f"Example TV crop: bottom {tv_crop} lines. Actual TV crop is unknown.", font=body, fill="#45556b")

    options = [("Centered", 16, 16), ("Up 8 lines", 8, 24), ("Up 16 lines", 0, 32)]
    for index, (name, top, bottom) in enumerate(options):
        left = 37 + index * 376
        draw.rounded_rectangle((left, 102, left + 346, 626), radius=13, fill="white", outline="#d9e2ef", width=2)
        draw.text((left + 17, 119), name, font=heading, fill="#183252")
        draw.text((left + 17, 147), f"480p: top {top} / bottom {bottom}", font=small, fill="#596d83")
        # 480 output lines are represented at exact 1:1 vertical scale.
        x0, y0 = left + 63, 180
        x1 = x0 + 220
        draw.rectangle((x0 - 4, y0 - 4, x1 + 4, y0 + 484), fill="#0e1520")
        draw.rectangle((x0, y0, x1, y0 + 480), fill="#05090f")
        draw.rectangle((x0, y0 + top, x1, y0 + top + 448), fill="#2346ab")
        # Synthetic video detail and a status line at the last source lines.
        for n in range(0, 448, 32):
            yy = y0 + top + n
            draw.rectangle((x0, yy, x1, yy + 7), fill="#3060d2" if n % 64 else "#477de7")
            draw.line((x0 + 12, yy + 13, x1 - 14, yy + 21), fill="#f3bb5b", width=3)
        draw.rectangle((x0, y0 + top + 427, x1, y0 + top + 447), fill="#17316e")
        draw.text((x0 + 12, y0 + top + 429), "BOTTOM STATUS", font=small, fill="white")
        # TV masks its last N lines. Red hatching denotes the invisible area.
        clip_y = y0 + 480 - tv_crop
        if tv_crop:
            draw.rectangle((x0, clip_y, x1, y0 + 480), fill="#44232c")
            for h in range(clip_y + 3, y0 + 480, 6):
                draw.line((x0, h, x1, h), fill="#b94648", width=1)
            draw.line((x0 - 10, clip_y, x1 + 10, clip_y), fill="#d02835", width=3)
        hidden = max(0, top + 448 - (480 - tv_crop))
        draw.text((left + 18, 668), f"Game lines hidden: {hidden}", font=heading,
                  fill="#b62439" if hidden else "#16724b")

    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)


if __name__ == "__main__":
    render(Path(sys.argv[1] if len(sys.argv) > 1 else "480p-screen-fit.png"))
