"""QR codes for payment URIs: PNG (via qrcode[pil]) and dependency-free SVG."""

from __future__ import annotations

import io
from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_M


def _matrix(data: str, border: int) -> list[list[bool]]:
    if not data:
        raise ValueError("QR data is empty")
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=border)
    qr.add_data(data)
    qr.make(fit=True)
    return qr.get_matrix()


def qr_png_bytes(data: str, *, box_size: int = 8, border: int = 4) -> bytes:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=box_size, border=border)
    if not data:
        raise ValueError("QR data is empty")
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def qr_png(data: str, path: str | Path, *, box_size: int = 8, border: int = 4) -> Path:
    """Write a PNG QR code to ``path`` (parent dirs are created)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(qr_png_bytes(data, box_size=box_size, border=border))
    return p


def qr_svg(data: str, *, border: int = 4, dark: str = "#000", light: str = "#fff", title: str | None = None) -> str:
    """Return a compact, scalable SVG QR code (one path, 1 unit per module)."""
    m = _matrix(data, border)
    n = len(m)
    d = []
    for y, row in enumerate(m):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                d.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    t = ""
    if title:
        esc = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        t = f"<title>{esc}</title>"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" '
        f'shape-rendering="crispEdges" role="img">{t}'
        f'<rect width="{n}" height="{n}" fill="{light}"/>'
        f'<path fill="{dark}" d="{"".join(d)}"/></svg>'
    )
