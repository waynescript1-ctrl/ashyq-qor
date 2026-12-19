"""Link previews: web/index.html carries Open Graph and Twitter card tags, the card image is a small 1200x630 PNG in
web/, and the static snapshot copies it."""

from __future__ import annotations

import re
import struct
from pathlib import Path

from tools import snapshot as S

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SITE = "https://ashyq-qor.pages.dev/"


def _meta(html: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for m in re.finditer(r'<meta (?:property|name)="((?:og|twitter):[\w:]+)" content="([^"]*)">', html)}


def _png_size(path: Path) -> tuple[int, int]:
    b = path.read_bytes()
    assert b[:8] == b"\x89PNG\r\n\x1a\n" and b[12:16] == b"IHDR"
    return struct.unpack(">II", b[16:24])


def test_preview_tags_exist():
    m = _meta((WEB / "index.html").read_text(encoding="utf-8"))
    assert m["og:type"] == "website" and m["og:url"] == SITE
    assert m["og:title"].startswith("Ashyq Qor") and "Zcash" in m["og:description"]
    assert m["og:image"] == SITE + "og-card.png"
    assert (m["og:image:width"], m["og:image:height"]) == ("1200", "630") and m["og:image:alt"]
    assert m["twitter:card"] == "summary_large_image"


def test_card_image_is_small_and_the_right_size():
    img = WEB / "og-card.png"
    assert _png_size(img) == (1200, 630)
    assert img.stat().st_size < 100_000


def test_snapshot_copies_the_card(tmp_path):
    S.build(tmp_path / "s", "mock")
    out = tmp_path / "s"
    assert (out / "og-card.png").read_bytes() == (WEB / "og-card.png").read_bytes()
    assert _meta((out / "index.html").read_text(encoding="utf-8"))["og:image"] == SITE + "og-card.png"
