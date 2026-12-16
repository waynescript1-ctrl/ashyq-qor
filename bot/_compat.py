"""Temporary stand-ins for core/ (see CONTRACT.md).

The bot imports models and helpers only from here. When core/ is present,
its versions are used; the local ones below are the fallback so the bot
can run and be tested on its own. Delete the fallbacks once core/ lands.
"""

from __future__ import annotations

import base64
import secrets
import time
from dataclasses import dataclass, field
from decimal import Decimal

ZAT_PER_ZEC = 100_000_000
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
MEMO_PREFIX = "AQ1"
MEMO_MAX_BYTES = 512

try:  # pragma: no cover - depends on whether core/ is merged
    from core.models import Campaign, LedgerTx, PaymentRequest  # type: ignore
except ImportError:

    @dataclass
    class Campaign:  # type: ignore[no-redef]
        slug: str
        title_kk: str
        title_ru: str
        title_en: str
        address: str
        goal_zat: int
        created_at: float = field(default_factory=time.time)

    @dataclass
    class LedgerTx:  # type: ignore[no-redef]
        txid: str
        campaign_slug: str | None
        direction: str  # "in" | "out"
        amount_zat: int
        memo_raw: str
        donor_code: str | None
        note: str
        block_height: int | None
        confirmations: int
        seen_at: float

    @dataclass
    class PaymentRequest:  # type: ignore[no-redef]
        campaign_slug: str
        address: str
        amount_zat: int
        donor_code: str
        memo: str
        uri: str
        qr_png_path: str | None = None


def new_donor_code() -> str:
    """8 random Crockford base32 chars. Not derived from anything about the donor."""
    return "".join(secrets.choice(CROCKFORD) for _ in range(8))


def normalize_donor_code(text: str) -> str | None:
    """Accept what people actually type: lower case, dashes, spaces, O/I/L typos."""
    s = text.strip().upper().replace("-", "").replace(" ", "")
    s = s.replace("O", "0").replace("I", "1").replace("L", "1")
    if len(s) != 8 or any(ch not in CROCKFORD for ch in s):
        return None
    return s


def build_memo(campaign_slug: str, donor_code: str, text: str = "") -> str:
    memo = f"{MEMO_PREFIX}|{campaign_slug}|{donor_code}"
    if text:
        memo += f"|{text}"
    if len(memo.encode("utf-8")) > MEMO_MAX_BYTES:
        raise ValueError("memo longer than 512 bytes")
    return memo


def zat_to_zec_str(amount_zat: int) -> str:
    """12_345_000 -> '0.12345'. No trailing zeros, no exponent."""
    value = Decimal(amount_zat) / ZAT_PER_ZEC
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def zec_str_to_zat(text: str) -> int:
    value = Decimal(text.strip().replace(",", "."))
    zat = value * ZAT_PER_ZEC
    if zat != zat.to_integral_value():
        raise ValueError("more than 8 decimal places")
    return int(zat)


def build_uri(address: str, amount_zat: int, memo: str) -> str:
    """ZIP-321 payment URI. Memo is base64url without padding."""
    memo_b64 = base64.urlsafe_b64encode(memo.encode("utf-8")).decode("ascii").rstrip("=")
    return f"zcash:{address}?amount={zat_to_zec_str(amount_zat)}&memo={memo_b64}"


def make_payment_request(campaign: Campaign, amount_zat: int) -> PaymentRequest:
    code = new_donor_code()
    memo = build_memo(campaign.slug, code)
    return PaymentRequest(
        campaign_slug=campaign.slug,
        address=campaign.address,
        amount_zat=amount_zat,
        donor_code=code,
        memo=memo,
        uri=build_uri(campaign.address, amount_zat, memo),
        qr_png_path=None,
    )


def qr_png_bytes(data: str, scale: int = 8) -> bytes:
    import io

    import segno

    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="png", scale=scale, border=4)
    return buf.getvalue()
