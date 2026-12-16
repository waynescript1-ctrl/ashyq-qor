"""Small helpers the bot needs on top of core (no copies of core logic)."""

from __future__ import annotations

from core.memo import MemoError, normalize_donor_code
from core.qr import qr_png_bytes
from core.votekey import format_seed
from core.zip321 import Zip321Error, parse_zec_amount, zat_to_zec_str

__all__ = ["norm_code", "zec_to_zat", "zat_to_zec_str", "qr_png_bytes", "format_seed"]


def norm_code(text: str) -> str | None:
    """Accept what people type (lower case, dashes, O/I/L typos); None if it is not a donor code."""
    try:
        return normalize_donor_code(text)
    except MemoError:
        return None


def zec_to_zat(text: str) -> int:
    """'0,25' or '0.25' -> 25_000_000. Raises ValueError on anything else."""
    try:
        return parse_zec_amount(text.strip().replace(",", "."))
    except Zip321Error as e:
        raise ValueError(str(e)) from None
