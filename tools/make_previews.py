#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Turn EdgeTX simulator frames (PGM, from tools/edgetx-sim/run.sh) into
LCD-style previews for the docs.

    python3 tools/make_previews.py FRAMES_DIR [OUT_DIR]

Requires Pillow (dev-only). Every pixel comes from the real EdgeTX 2.12.6
LCD buffer; this script only recolours and scales it.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SCALE = 4
BG = (196, 210, 180)      # unlit pixel
GRID = (186, 200, 170)    # gap between pixels
ON = (24, 34, 28)         # lit pixel
BEZEL = (40, 44, 48)

SEQUENCES = {
    "greeting": ("intro", 0, 29),
    # name: (frame prefix, first, last)
    "disarmed": ("disarmed", 0, 47),
    "armed": ("armed", 0, 23),
    "turtle": ("turtle", 0, 11),
    "telemetry-lost": ("lost", 0, 19),
    "telemetry-recovered": ("recovered", 0, 27),
}
STILLS = {
    "greeting": "intro_03",
    "disarmed": "disarmed_08",
    "armed": "armed_04",
    "turtle": "turtle_01",
    "telemetry-lost": "lost_02",
    "telemetry-recovered": "recovered_20",
    "no-telemetry-yet": "disarmed_notelem_00",
    "missing-battery-sensor": "nobattery_00",
}


def lcd(pgm: Path) -> Image.Image:
    src = Image.open(pgm).convert("L")
    w, h = src.size
    pad = 3 * SCALE
    img = Image.new("RGB", (w * SCALE + 2 * pad, h * SCALE + 2 * pad), BEZEL)
    d = ImageDraw.Draw(img)
    d.rectangle([pad, pad, pad + w * SCALE - 1, pad + h * SCALE - 1], fill=GRID)
    px = src.load()
    for y in range(h):
        for x in range(w):
            x0, y0 = pad + x * SCALE, pad + y * SCALE
            d.rectangle([x0, y0, x0 + SCALE - 2, y0 + SCALE - 2], fill=ON if px[x, y] < 128 else BG)
    return img


def main():
    frames = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "docs" / "previews"
    out.mkdir(parents=True, exist_ok=True)
    for name, stem in STILLS.items():
        lcd(frames / f"{stem}.pgm").save(out / f"{name}.png", optimize=True)
    for name, (prefix, a, b) in SEQUENCES.items():
        imgs = [lcd(frames / f"{prefix}_{i:02d}.pgm").quantize(colors=4) for i in range(a, b + 1)]
        imgs[0].save(out / f"{name}.gif", save_all=True, append_images=imgs[1:], duration=100, loop=0, optimize=True)
    # overview sheet
    order = ["greeting", "disarmed", "armed", "turtle", "telemetry-lost", "telemetry-recovered",
             "missing-battery-sensor", "no-telemetry-yet"]
    tiles = [Image.open(out / f"{n}.png") for n in order]
    tw, th = tiles[0].size
    label_h, gap = 28, 16
    rows = (len(order) + 1) // 2
    sheet = Image.new("RGB", (2 * tw + 3 * gap, rows * (th + label_h) + (rows + 1) * gap), (250, 250, 248))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    for i, (n, t) in enumerate(zip(order, tiles)):
        x = gap + (i % 2) * (tw + gap)
        y = gap + (i // 2) * (th + label_h + gap)
        d.text((x, y + 4), n.replace("-", " ").capitalize(), fill=(30, 30, 30), font=font)
        sheet.paste(t, (x, y + label_h))
    sheet.save(out / "overview.png", optimize=True)
    for f in sorted(out.iterdir()):
        print(f"{f.stat().st_size:>8}  {f}")


if __name__ == "__main__":
    main()
