"""App icons for the installable page: python -m tools.icons

Draws the shanyraq of web/favicon.svg (navy tile, gold ring and spokes) as PNGs with Pillow, drawn 4x larger
and scaled down for smooth edges:

  web/icon-192.png, web/icon-512.png   "any" icons of web/manifest.webmanifest (rounded tile, like the favicon)
  web/icon-maskable-512.png            "maskable": full-bleed square, the mark inside the 80 % safe circle
  web/apple-touch-icon.png             180 x 180, full square (iOS rounds the corners itself)

The files are committed; run this again only when the mark changes. tests/test_pwa.py checks the sizes.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NAVY = (0x1B, 0x23, 0x33, 255)  # the favicon's tile
GOLD = (0xE0, 0xA8, 0x2E, 255)  # the favicon's ring
ICONS = {  # file: (size, mark scale relative to the favicon's 28-unit box, rounded tile)
    "icon-192.png": (192, 1.0, True),
    "icon-512.png": (512, 1.0, True),
    "icon-maskable-512.png": (512, 0.80, False),
    "apple-touch-icon.png": (180, 0.92, False),
}


def draw(size: int, scale: float, rounded: bool):
    from PIL import Image, ImageDraw

    k = 4
    big = size * k
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = big / 28  # one unit of the favicon's viewBox
    if rounded:
        d.rounded_rectangle((0, 0, big - 1, big - 1), radius=6 * u, fill=NAVY)
    else:
        d.rectangle((0, 0, big, big), fill=NAVY)
    m = u * scale  # the mark's unit
    c = big / 2

    def p(x: float, y: float) -> tuple[float, float]:
        return (c + (x - 14) * m, c + (y - 14) * m)

    def ring(r: float, w: float, fill=None) -> None:
        x0, y0 = p(14 - r - w / 2, 14 - r - w / 2)
        x1, y1 = p(14 + r + w / 2, 14 + r + w / 2)
        d.ellipse((x0, y0, x1, y1), fill=GOLD)
        x0, y0 = p(14 - r + w / 2, 14 - r + w / 2)
        x1, y1 = p(14 + r - w / 2, 14 + r - w / 2)
        d.ellipse((x0, y0, x1, y1), fill=fill or NAVY)

    ring(10, 2.4)
    for a, b in (((5.5, 14), (22.5, 14)), ((14, 5.5), (14, 22.5)), ((8, 8), (20, 20)), ((20, 8), (8, 20))):
        d.line((p(*a), p(*b)), fill=GOLD, width=max(1, round(1.5 * m)))
    ring(4.2, 2)
    return img.resize((size, size), Image.LANCZOS)


def main(argv: list[str] | None = None) -> int:
    for name, (size, scale, rounded) in ICONS.items():
        draw(size, scale, rounded).save(WEB / name, optimize=True)
        print(f"web/{name}: {size}x{size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
