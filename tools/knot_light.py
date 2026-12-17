"""Build web/knot-light.webp from web/knot.webp: python -m tools.knot_light

Same render, daylight version: the matte rope becomes deep ink, the gold glints become deep amber,
and the black background turns transparent so the knot sits on the paper colour of the page.
"""

from pathlib import Path

import numpy as np
from PIL import Image

WEB = Path(__file__).resolve().parent.parent / "web"
INK = np.array([22, 19, 15], float)
INK_LIT = np.array([88, 80, 68], float)
AMBER = np.array([150, 88, 0], float)
AMBER_LIT = np.array([196, 120, 8], float)


def main() -> None:
    rgb = np.asarray(Image.open(WEB / "knot.webp").convert("RGB"), float)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    mx, mn = rgb.max(2), rgb.min(2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
    gold = np.clip((sat - 0.3) / 0.25, 0, 1) * np.clip((lum - 12) / 30, 0, 1)
    cover = np.clip((lum - 9) / 26, 0, 1) ** 0.7
    lit = np.clip(lum / 110, 0, 1)[..., None]
    body = INK + (INK_LIT - INK) * lit
    glint = AMBER + (AMBER_LIT - AMBER) * np.clip(lum / 200, 0, 1)[..., None]
    col = body * (1 - gold[..., None]) + glint * gold[..., None]
    alpha = np.maximum(cover, gold) * 255
    out = np.dstack([col, alpha]).clip(0, 255).astype("uint8")
    Image.fromarray(out, "RGBA").save(WEB / "knot-light.webp", quality=88, method=6)


if __name__ == "__main__":
    main()
