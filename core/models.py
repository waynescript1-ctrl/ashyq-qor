"""Core data types shared by all modules (see CONTRACT.md).

All amounts are integers in zatoshi (1 ZEC = 100_000_000 zat).
Timestamps are ISO-8601 strings in UTC.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Literal

ZAT_PER_ZEC = 100_000_000
MAX_MONEY_ZAT = 21_000_000 * ZAT_PER_ZEC

Direction = Literal["in", "out"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Campaign:
    slug: str
    title_kk: str
    title_ru: str
    title_en: str
    address: str
    goal_zat: int
    created_at: str

    def title(self, lang: str = "kk") -> str:
        return {"kk": self.title_kk, "ru": self.title_ru, "en": self.title_en}.get(lang) or self.title_en

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LedgerTx:
    txid: str
    campaign_slug: str | None
    direction: Direction
    amount_zat: int
    memo_raw: str
    donor_code: str | None
    note: str
    block_height: int | None
    confirmations: int
    seen_at: str

    @property
    def confirmed(self) -> bool:
        return self.block_height is not None and self.confirmations > 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PaymentRequest:
    campaign_slug: str
    address: str
    amount_zat: int | None
    donor_code: str
    memo: str
    uri: str
    qr_png_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
