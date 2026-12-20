"""Core data types shared by all modules (see CONTRACT.md).

All amounts are integers in zatoshi (1 ZEC = 100_000_000 zat).
Timestamps are ISO-8601 strings in UTC.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Literal

ZAT_PER_ZEC = 100_000_000
MAX_MONEY_ZAT = 21_000_000 * ZAT_PER_ZEC

Direction = Literal["in", "out"]
# What a ledger row is, derived from its memo by core.sync.classify_tx:
# donation (AQ1 donation memo), vote (AQ1 VOTE memo), spend (AQ1 OUT memo),
# anchor (AQ1 PROP memo on a transaction the fund sent, pins a proposal's digest),
# other (no / foreign / malformed memo, or memo kind does not match direction).
TxKind = Literal["donation", "vote", "spend", "anchor", "other", ""]


# After NU6.3 (ZIP 258) the same Orchard receiver of a Unified Address receives into the Ironwood
# pool; both pool names are the fund's incoming shielded value.
KNOWN_POOLS = ("orchard", "ironwood")
POOL_NOTE = {
    "en": "Payments to Orchard receivers can land in the Ironwood pool after NU6.3; both count as the fund's money.",
    "ru": "После NU6.3 платежи на Orchard-ресиверы могут попасть в пул Ironwood; оба пула считаются деньгами фонда.",
    "kk": "NU6.3-тен кейін Orchard-ресиверге түскен төлем Ironwood пулына түсуі мүмкін; екі пул де қордың ақшасы болып саналады.",
}


def join_pools(pools: "Iterable[Any]") -> str:
    """Normalise wallet pool names into one stable string ("ironwood", "orchard+ironwood", ...)."""
    names = sorted({str(p).strip().lower() for p in pools if p and str(p).strip()})
    return "+".join(names)


def pool_is_transparent(pool: str) -> bool:
    """True when every pool a row names is "transparent": a transparent output has no memo field on chain, so a memo
    on such a row came from the source, not from the chain, and carries no vote, ballot or vote weight."""
    names = {p for p in (pool or "").lower().split("+") if p}
    return bool(names) and names <= {"transparent"}


def pool_is_unknown(pool: str) -> bool:
    """A non-empty pool that is not Orchard or Ironwood (a warning flag, not a reason to drop)."""
    return any(p not in KNOWN_POOLS for p in (pool or "").split("+") if p)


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
    # Shielded pool(s) the value arrived in, as the wallet reports them: "orchard", "ironwood"
    # (both are the fund's money, see POOL_NOTE), "" when the adapter does not say, or a joined
    # "a+b" for a transaction that paid into several pools.
    pool: str = ""

    @property
    def pool_warning(self) -> bool:
        """True when a pool name is neither Orchard nor Ironwood: shown to the reader, never dropped."""
        return pool_is_unknown(self.pool)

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
    ``disclosure_*``: conflict-of-interest disclosure (who is related to whom,
    in the proposal's own words); empty means nothing was declared.
    ``milestones``: tranches of the amount, ``[{title_kk, title_ru, title_en,
    amount_zat}]``; a spend names one with ``M<n>|`` after ``P<id>|`` in its memo.
    ``arguments``: optional reading aid, ``{"for"|"against"|"if_approved"|"if_rejected": {kk, ru, en}}``:
    the case for and against and what follows either way, in the proposer's or the fund's words
    (governance.check_arguments).
    The last three enter the digest only when set (see governance.proposal_digest).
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
    disclosure_kk: str = ""
    disclosure_ru: str = ""
    disclosure_en: str = ""
    milestones: list[dict[str, Any]] = field(default_factory=list)
    arguments: dict[str, dict[str, str]] = field(default_factory=dict)

    def title(self, lang: str = "kk") -> str:
        return {"kk": self.title_kk, "ru": self.title_ru, "en": self.title_en}.get(lang) or self.title_en

    def disclosure(self, lang: str = "kk") -> str:
        d = {"kk": self.disclosure_kk, "ru": self.disclosure_ru, "en": self.disclosure_en}
        return d.get(lang) or self.disclosure_en or self.disclosure_ru or self.disclosure_kk

    def argument(self, kind: str, lang: str = "kk") -> str:
        d = self.arguments.get(kind) or {}
        return d.get(lang) or d.get("en") or d.get("ru") or d.get("kk") or ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if not d.get("arguments"):  # absent, not {}: tallies and packs of proposals without arguments keep their bytes
            d.pop("arguments", None)
        return d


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
