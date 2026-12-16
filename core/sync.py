"""Pull transactions from a chain adapter into the store.

sync() is safe to run repeatedly: it rescans a small window below the last
cursor (to pick up late confirmations and shallow reorgs), upserts by
(txid, direction), derives campaign/donor code from the AQ1 memo, and
recomputes confirmations from the current tip. If the tip moves *down*
(a reorg or a node switched to a shorter chain) rows above the new tip go
back to unconfirmed until the chain reports them again.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .chain import ChainAdapter
from .memo import parse_memo
from .models import LedgerTx, utc_now_iso
from .store import Store

REORG_MARGIN = 10


@dataclass
class SyncResult:
    tip_height: int
    since_height: int | None
    fetched: int
    inserted: int
    updated: int
    unchanged: int
    reorg: bool
    rolled_back: int
    dropped: int
    at: str


def classify_tx(tx: LedgerTx, known_slugs: set[str]) -> LedgerTx:
    """Fill campaign_slug / donor_code / note from the memo.

    * AQ1 donation memo -> campaign + donor code;
    * AQ1 spend memo on an outgoing tx -> campaign + receipt text as note;
    * memo naming an unknown campaign -> campaign None, note explains;
    * anything else -> keeps what the adapter supplied.
    """
    pm = parse_memo(tx.memo_raw)
    slug, code, note = tx.campaign_slug, tx.donor_code, tx.note
    if pm.kind == "donation" and tx.direction == "in":
        slug, code, note = pm.campaign_slug, pm.donor_code, pm.text or note
    elif pm.kind == "spend" and tx.direction == "out":
        slug, code, note = pm.campaign_slug, None, pm.text or note
    elif pm.kind in ("donation", "spend"):
        slug = pm.campaign_slug
        note = note or f"memo kind '{pm.kind}' does not match direction '{tx.direction}'"
        code = pm.donor_code if tx.direction == "in" else None
    elif pm.kind == "foreign" and pm.campaign_slug is not None:
        slug = slug or pm.campaign_slug
        note = note or "AQ1 memo with an invalid donor code"
    elif pm.kind == "foreign" and not note:
        note = "memo not in AQ1 format"
    if slug is not None and slug not in known_slugs:
        note = f"unknown campaign '{slug}'" + (f": {note}" if note else "")
        slug = None
    return replace(tx, campaign_slug=slug, donor_code=code, note=note or "")


def sync(
    chain: ChainAdapter,
    store: Store,
    *,
    margin: int = REORG_MARGIN,
    prune_unmined: bool = False,
    now: str | None = None,
) -> SyncResult:
    tip = int(chain.tip_height())
    cursor = store.get_cursor()
    reorg = cursor is not None and tip < cursor
    rolled_back = store.unmine_above(tip) if reorg else 0
    if cursor is None:
        since = None
    else:
        since = max(0, min(cursor, tip) - margin)

    txs = chain.list_transactions(since)
    known = store.campaign_slugs()
    # the same tx may legitimately appear twice from an adapter; last wins
    unique: dict[tuple[str, str], LedgerTx] = {}
    for tx in txs:
        if tx.block_height is not None and tx.block_height > tip:
            tx = replace(tx, block_height=None, confirmations=0)
        unique[(tx.txid, tx.direction)] = classify_tx(tx, known)
    counts = store.upsert_many(unique.values())
    dropped = store.drop_unmined_missing(set(unique)) if prune_unmined else 0
    store.refresh_confirmations(tip)

    at = now or utc_now_iso()
    store.set_cursor(tip)
    store.set_meta("tip_height", str(tip))
    store.set_meta("last_sync", at)
    return SyncResult(
        tip_height=tip,
        since_height=since,
        fetched=len(txs),
        inserted=counts["inserted"],
        updated=counts["updated"],
        unchanged=counts["unchanged"],
        reorg=reorg,
        rolled_back=rolled_back,
        dropped=dropped,
        at=at,
    )
