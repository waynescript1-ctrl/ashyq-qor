"""MockChain: a deterministic, in-memory ChainAdapter with demo fixtures.

Used for tests, offline demos and UI development. The demo campaign
addresses are checksum-valid testnet Unified Address *strings* derived from
a fixed seed; they are not backed by real keys, so never send funds to them.
The real fund addresses come from infra configuration.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from . import bech32
from .memo import donation_memo, spend_memo
from .models import Campaign, LedgerTx, ZAT_PER_ZEC

GENESIS_TIME = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)
BLOCK_SECONDS = 75
BASE_HEIGHT = 3_150_000
DEMO_TIP = BASE_HEIGHT + 120
DEMO_VIEWING_KEY = "DEMO-ONLY: MockChain has no real viewing key"


def _h(*parts: object) -> bytes:
    return hashlib.sha256("|".join(map(str, parts)).encode()).digest()


def demo_address(slug: str) -> str:
    """Deterministic checksum-valid testnet UA string (not spendable)."""
    payload = (_h("ashyq-demo-ua", slug) * 3)[:80]
    return bech32.encode("utest", payload, bech32.Encoding.BECH32M)


def demo_txid(n: int | str) -> str:
    return _h("ashyq-demo-tx", n).hex()


def height_time(height: int) -> str:
    t = GENESIS_TIME + timedelta(seconds=(height - BASE_HEIGHT) * BLOCK_SECONDS)
    return t.replace(microsecond=0).isoformat()


def _zec(x: str) -> int:
    whole, _, frac = x.partition(".")
    return int(whole) * ZAT_PER_ZEC + int(frac.ljust(8, "0") or "0")


DEMO_CAMPAIGNS: list[Campaign] = [
    Campaign(
        slug="baspana-almaty",
        title_kk="Алматыдағы жануарлар баспанасына азық",
        title_ru="Корм для приюта животных в Алматы",
        title_en="Food for an animal shelter in Almaty",
        address=demo_address("baspana-almaty"),
        goal_zat=_zec("5"),
        created_at=height_time(BASE_HEIGHT),
    ),
    Campaign(
        slug="auyl-mektep",
        title_kk="Ауыл мектебіне кітаптар",
        title_ru="Книги для сельской школы",
        title_en="Books for a village school",
        address=demo_address("auyl-mektep"),
        goal_zat=_zec("3"),
        created_at=height_time(BASE_HEIGHT + 2),
    ),
    Campaign(
        slug="balalar-aurukhana",
        title_kk="Балалар ауруханасына инфузомат",
        title_ru="Инфузомат для детской больницы",
        title_en="Infusion pump for a children's hospital",
        address=demo_address("balalar-aurukhana"),
        goal_zat=_zec("12"),
        created_at=height_time(BASE_HEIGHT + 5),
    ),
]


@dataclass
class _Raw:
    txid: str
    direction: str
    amount_zat: int
    memo_raw: str
    block_height: int | None
    seen_at: str


def _demo_raw() -> list[_Raw]:
    rows: list[tuple[str, str, str, int | None]] = [
        # (direction, amount ZEC, memo, height)
        ("in", "0.5", donation_memo("baspana-almaty", "7KQ2M9XD", "Мысықтарға сәлем!"), BASE_HEIGHT + 10),
        ("in", "1.25", donation_memo("baspana-almaty", "H3VT8R1N"), BASE_HEIGHT + 14),
        ("in", "0.3", donation_memo("auyl-mektep", "QW4E9P2Z", "Балаларға табыс!"), BASE_HEIGHT + 20),
        ("in", "2", donation_memo("balalar-aurukhana", "M8F6Y0CJ", "Скорейшего выздоровления"), BASE_HEIGHT + 22),
        ("in", "0.75", donation_memo("auyl-mektep", "B5N1K7TS", "Good luck with the library"), BASE_HEIGHT + 31),
        ("in", "1", donation_memo("balalar-aurukhana", "R2D9X4HA"), BASE_HEIGHT + 40),
        ("in", "0.12345678", donation_memo("baspana-almaty", "Z9C3W5GE", "Ит-мысықтарға"), BASE_HEIGHT + 47),
        ("out", "0.9", spend_memo("baspana-almaty", "Чек №4471: 120 кг корма, оплачено поставщику"), BASE_HEIGHT + 60),
        ("in", "3.5", donation_memo("balalar-aurukhana", "T6J0V2QP", "Сауығып кетсін"), BASE_HEIGHT + 66),
        ("out", "0.6", spend_memo("auyl-mektep", "Шот-фактура 2026-118: 40 кітап, жеткізу қосылған"), BASE_HEIGHT + 80),
        # foreign memo from some other wallet: counted for the fund, no campaign
        ("in", "0.05", "thanks for the work, from a zingo user", BASE_HEIGHT + 85),
        # malformed AQ1 memo (broken donor code) for a known campaign
        ("in", "0.2", "AQ1|baspana-almaty|??BAD-CODE|", BASE_HEIGHT + 90),
        # memo names a campaign that does not exist
        ("in", "0.4", donation_memo("zhol-zhondeu", "4P8S2K6M", "for the road"), BASE_HEIGHT + 95),
        ("out", "1.5", spend_memo("balalar-aurukhana", "Аванс 25% по договору поставки инфузомата"), BASE_HEIGHT + 110),
        # in the mempool, not mined yet
        ("in", "0.8", donation_memo("auyl-mektep", "N7A3E1WD", "Сәттілік!"), None),
    ]
    out = []
    for i, (d, amount, memo, height) in enumerate(rows):
        seen = height_time(height if height is not None else DEMO_TIP + 1)
        out.append(_Raw(demo_txid(i), d, _zec(amount), memo, height, seen))
    return out


class MockChain:
    """In-memory chain. Confirmations are derived from the current tip."""

    def __init__(self, *, tip: int = DEMO_TIP, fixtures: bool = True):
        self._tip = tip
        self._txs: list[_Raw] = _demo_raw() if fixtures else []
        self._n = len(self._txs)
        self.campaigns: list[Campaign] = [replace(c) for c in DEMO_CAMPAIGNS] if fixtures else []
        self.viewing_key = DEMO_VIEWING_KEY

    # --- ChainAdapter ----------------------------------------------------

    def tip_height(self) -> int:
        return self._tip

    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]:
        out = []
        for r in self._txs:
            h = r.block_height if r.block_height is not None and r.block_height <= self._tip else None
            if since_height is not None and h is not None and h < since_height:
                continue
            out.append(
                LedgerTx(
                    txid=r.txid,
                    campaign_slug=None,
                    direction=r.direction,  # type: ignore[arg-type]
                    amount_zat=r.amount_zat,
                    memo_raw=r.memo_raw,
                    donor_code=None,
                    note="",
                    block_height=h,
                    confirmations=0 if h is None else self._tip - h + 1,
                    seen_at=r.seen_at,
                )
            )
        return out

    # --- test / demo controls ---------------------------------------------

    def add_tx(self, direction: str, amount_zat: int, memo: str, *, mined: bool = False, txid: str | None = None) -> str:
        """Add a transaction to the mempool (or mine it at the current tip)."""
        self._n += 1
        tid = txid or demo_txid(f"extra-{self._n}")
        height = self._tip if mined else None
        self._txs.append(_Raw(tid, direction, amount_zat, memo, height, height_time(self._tip + 1)))
        return tid

    def add_donation(self, slug: str, donor_code: str, amount_zat: int, text: str = "", *, mined: bool = False) -> str:
        return self.add_tx("in", amount_zat, donation_memo(slug, donor_code, text), mined=mined)

    def add_spend(self, slug: str, amount_zat: int, receipt: str, *, mined: bool = False) -> str:
        return self.add_tx("out", amount_zat, spend_memo(slug, receipt), mined=mined)

    def mine(self, blocks: int = 1) -> int:
        """Advance the tip; mempool transactions land in the first new block."""
        if blocks < 1:
            raise ValueError("blocks must be >= 1")
        first = self._tip + 1
        for r in self._txs:
            if r.block_height is None:
                r.block_height = first
        self._tip += blocks
        return self._tip

    def rewind(self, to_height: int) -> None:
        """Simulate a reorg: the tip drops; transactions above it return to the mempool."""
        self._tip = to_height
        for r in self._txs:
            if r.block_height is not None and r.block_height > to_height:
                r.block_height = None

    def drop(self, txid: str) -> None:
        self._txs = [r for r in self._txs if r.txid != txid]


def seed_demo(store, chain: MockChain | None = None) -> None:
    """Insert the demo campaigns into a store (idempotent)."""
    for c in (chain.campaigns if chain is not None else DEMO_CAMPAIGNS):
        store.upsert_campaign(c)
