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
# What a ledger row is, derived from its memo by core.sync.classify_tx:
# donation (AQ1 donation memo), vote (AQ1 VOTE memo), spend (AQ1 OUT memo),
# anchor (AQ1 PROP memo on a transaction the fund sent, pins a proposal's digest),
# other (no / foreign / malformed memo, or memo kind does not match direction).
TxKind = Literal["donation", "vote", "spend", "anchor", "other", ""]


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
    kind: str = ""

    @property
    def confirmed(self) -> bool:
        return self.block_height is not None and self.confirmations > 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Proposal:
    """A spend the fund asks its donors to approve (see core/governance.py).

    ``deadline_height``: votes mined at or below this height count; donations
    mined at or below it give weight.
    ``quorum_bps``: share of the eligible weight (basis points, 0..10000) that
    must take part for a decision; 0 means no quorum.
    """

    id: int
    campaign_slug: str
    title_kk: str
    title_ru: str
    title_en: str
    amount_zat: int
    recipient: str
    deadline_height: int
    created_at: str
    quorum_bps: int = 0

    def title(self, lang: str = "kk") -> str:
        return {"kk": self.title_kk, "ru": self.title_ru, "en": self.title_en}.get(lang) or self.title_en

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
    # Secret seed of the donor's vote keys (core/votekey.py). Returned once to the
    # donor when the server generated the code; never stored.
    vote_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
