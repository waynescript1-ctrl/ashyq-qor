"""Pull transactions from a chain adapter into the store.

sync() is safe to run repeatedly: it rescans a small window below the last
cursor (to pick up late confirmations and shallow reorgs), upserts by
(txid, direction), derives campaign/donor code from the AQ1 memo, and
recomputes confirmations from the current tip. If the tip moves *down*
(a reorg or a node switched to a shorter chain) rows above the new tip go
back to unconfirmed until the chain reports them again. A reorg that keeps or raises the tip is
caught too: a row mined inside the rescanned window that the chain no longer lists goes back to
unconfirmed.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .chain import ChainAdapter
from .memo import display_text, parse_memo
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
    """Fill campaign_slug / donor_code / note / kind from the memo.

    * AQ1 donation memo on an incoming tx -> campaign + donor code, kind "donation";
    * AQ1 vote memo on an incoming tx -> campaign + donor code, kind "vote"
      (the vote itself is counted by core.governance, the coins by the totals);
    * AQ1 DELEG memo on an incoming tx -> campaign + the delegating code, kind "deleg"
      (core.governance applies it only under the campaign's delegation rule);
    * AQ1 spend memo on an outgoing tx -> campaign + receipt text as note, kind "spend";
    * memo naming an unknown campaign -> campaign None, note explains, kind "other";
    * anything else -> keeps what the adapter supplied, kind "other".

    The amount is never touched: it is what the chain says the fund received
    or paid, whatever the payment request asked for.
    """
    pm = parse_memo(tx.memo_raw)
    slug, code, note, kind = tx.campaign_slug, tx.donor_code, tx.note, "other"
    if pm.kind == "donation" and tx.direction == "in":
        slug, code, note, kind = pm.campaign_slug, pm.donor_code, pm.text or note, "donation"
    elif pm.kind == "vote" and tx.direction == "in":
        slug, code, kind = pm.campaign_slug, pm.donor_code, "vote"
        note = f"P{pm.proposal_id} {pm.choice}"
    elif pm.kind == "spend" and tx.direction == "out":
        slug, code, note, kind = pm.campaign_slug, None, pm.text or note, "spend"
    elif pm.kind == "anchor" and tx.direction == "out":
        # only the fund can send: this pins the text of proposal P<id> (core/governance.py)
        slug, code, kind = pm.campaign_slug, None, "anchor"
        note = f"P{pm.proposal_id} sha256 {pm.text}"
    elif pm.kind == "deleg" and tx.direction == "in":
        # a donor hands its weight to a delegate code (or revokes); what it does is decided by
        # core.governance under the campaign's VoteRule(delegation=True), the coins count like a vote's
        slug, code, kind = pm.campaign_slug, pm.donor_code, "deleg"
        note = f"DELEG to {pm.delegate_code}" if pm.delegate_code else "DELEG revoked"
    elif pm.kind in ("donation", "spend", "vote", "anchor", "deleg"):
        slug = pm.campaign_slug
        note = note or f"memo kind '{pm.kind}' does not match direction '{tx.direction}'"
        code = pm.donor_code if tx.direction == "in" else None
    elif pm.kind == "foreign" and pm.campaign_slug is not None:
        slug = slug or pm.campaign_slug
        note = note or "AQ1 memo with an invalid donor code or vote"
    elif pm.kind == "foreign" and not note:
        note = "memo not in AQ1 format"
    elif pm.kind == "empty" and not note:
        note = "no memo"
    if slug is not None and slug not in known_slugs:
        note = f"unknown campaign '{slug}'" + (f": {note}" if note else "")
        slug, kind = None, "other"
    if tx.direction == "out" and kind == "other" and slug is not None:
        kind = "spend"  # an outgoing tx of a campaign without a proper receipt is still a spend
    # memo text is written by whoever paid: keep memo_raw exact, make the shown note inert
    return replace(tx, campaign_slug=slug, donor_code=code, note=display_text(note or ""), kind=kind)


def sync(
    chain: ChainAdapter,
    store: Store,
    *,
    margin: int = REORG_MARGIN,
    prune_unmined: bool = False,
    now: str | None = None,
) -> SyncResult:
    # read everything from the chain first; then write in ONE transaction, so a crash or an
    # exception half-way (power cut, killed process, bad row) leaves the store as it was and
    # the next run starts from the same cursor (re-running is idempotent: upsert by txid)
    tip = int(chain.tip_height())
    cursor = store.get_cursor()
    reorg = cursor is not None and tip < cursor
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

    at = now or utc_now_iso()
    with store.transaction():
        rolled_back = store.unmine_above(tip) if reorg else 0
        if since is not None:
            # the adapter returns every row mined at >= since (CONTRACT.md); a stored row in that
            # window it no longer returns sat in a block that was replaced, even if the tip went up.
            # The edge block `since` itself is left alone, in case an adapter reads the bound as exclusive
            rolled_back += store.unmine_missing(since + 1, set(unique))
        counts = store.upsert_many(unique.values())
        dropped = store.drop_unmined_missing(set(unique)) if prune_unmined else 0
        store.refresh_confirmations(tip)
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
