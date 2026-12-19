"""Disputes after a payout, and the committee's sealed resolution (optional campaign rule ``dispute_window``).

The rule itself is :class:`core.governance.DisputeRule`; docs/DISPUTES.md explains it in words. An appeal never
rewrites the original decision: the approval, the votes and the payout stay exactly as the tally found them, and
disputes and resolutions are added next to them.

**Dispute.** After a payout of proposal P (a spend ``AQ1|slug|OUT|P<id>|...`` that the tally counted) is mined at
height h, the campaign's donors may send ``AQ1|slug|DISPUTE|P<id>|<code>|<reason>|<level>.<key>`` mined in
h+1 .. h+blocks. The key is a key of the code's chain, as for a vote (core/votekey.py), and the key rules are the
vote's (one chain per code: votes, delegations, disputes and resolutions together). A dispute's weight is the
code's confirmed donations to the campaign mined at or below h, capped by the campaign's ``VoteRule.weight_cap_zat``.
One dispute per code per payout counts (the first, in chain order). It names the proposal, not a payout: it
belongs to the proposal's latest payout whose window holds its block.

**Disputed.** When the counted disputing weight of a payout reaches ``DisputeRule.threshold`` (of the weight that
could dispute it, i.e. the campaign's capped donated weight at h), the payout is ``disputed`` from that block on and
the proposal gets the flag ``disputed``. Then every later payout of the proposal (the next milestone, or any other
payment under it) mined in a later block is ``paid_during_dispute``: not counted, and the audit line fails.

**Resolution.** ``AQ1|slug|RESOLVE|P<id>|<code>|<uphold|reverse>|MOR1:<seal txid>:<commitment>|<level>.<key>`` from
a committee code, mined after the block where the payout became disputed, closes the earliest open dispute of the
proposal if the named Mör seal checks (``MorSeals.verify``: Merkle path, root in the seal transaction's memo, seal
mined before the resolution). ``uphold``: the payout stands and the hold lifts for payouts in later blocks.
``reverse``: the disputers are right; the proposal's later payouts stay held (``paid_after_reverse``): the money
can only move again under a new proposal. A resolution without a verified seal is ``unsealed``, one by a committee
code declared conflicted on the proposal (or the recipient's) is ``conflicted``: both fail the audit line and
close nothing.

Order inside one block is not visible with a viewing key, so an event counts only for payouts in later blocks.

Statuses of a memo. Counted: ``counted`` (dispute), ``upheld`` / ``reversed`` (resolution). Flagged (fail the
audit): ``unsealed``, ``conflicted``. Ignored (anyone can send a memo; these never fail the audit):
``not_donor``, ``duplicate``, ``late``, ``no_payout``, ``not_committee``, ``no_open_dispute``, ``wrong_campaign``,
``bad_key``, ``stale_key``, ``pending``.
"""

from __future__ import annotations

from typing import Any, Iterable

from .governance import (DISPUTED, PAID_AFTER_REVERSE, PAID_DURING_DISPUTE, DisputeRule, Tally, VoteRule,
                         _confirmed, _order, _vote_rows, _vote_txs, conflicted_codes, recipient_codes, seal_reference,
                         weights)
from .memo import NO_SEAL, ParsedMemo
from .models import LedgerTx

FLAGGED = ("unsealed", "conflicted")
IGNORED = ("not_donor", "duplicate", "late", "no_payout", "not_committee", "no_open_dispute", "wrong_campaign",
           "bad_key", "stale_key", "pending")
HOLD_FLAGS = (PAID_DURING_DISPUTE, PAID_AFTER_REVERSE)
WHY = {
    "no_rule": "this campaign has no dispute_window rule: the memo has no effect",
    "unknown_proposal": "no such proposal in this campaign",
    "not_donor": "the code gave nothing to this campaign by the payout's block",
    "duplicate": "the code already disputed this payout",
    "late": "mined after the dispute window of the proposal's payouts",
    "no_payout": "no counted payout of this proposal before it",
    "not_committee": "a resolution from a code outside the committee",
    "no_open_dispute": "a resolution with no open dispute of this proposal before it",
    "wrong_campaign": "the memo names another campaign",
    "unsealed": "a resolution whose reasoning has no verified Mör seal",
    "conflicted": "a resolution by a committee member declared conflicted on this proposal",
}


def _seal_check(seal: Any, ref: tuple[str, str] | None, height: int) -> dict[str, Any]:
    if ref is None:
        return {"ok": False, "why": "no_reference"}
    if seal is None:
        return {"ok": False, "why": "no_evidence"}
    fn = getattr(seal, "verify", seal)
    res = dict(fn(ref, height))
    res.setdefault("why", "")
    return res


def _key_txs(ledger: list[LedgerTx]) -> list[tuple[LedgerTx, Any]]:
    """Every incoming memo that reveals a key, in chain order: votes, delegations, disputes, resolutions, and the
    reviewer memos of core/draw.py (a committee code that reviews and resolves has one chain: a key copied from
    its REVIEW memo must not pass as a RESOLVE)."""
    from .draw import parse_review_memo

    out = _vote_txs(ledger)
    for t in ledger:
        if t.direction == "in":
            rm = parse_review_memo(t.memo_raw)
            if rm is not None:
                out.append((t, ParsedMemo("review", rm.campaign_slug, rm.code, f"{rm.kind}|{rm.digest}|{rm.salt}",
                                          t.memo_raw, proposal_id=rm.proposal_id, choice=rm.opinion,
                                          vote_level=rm.level, vote_key=rm.key)))
    out.sort(key=lambda x: _order(x[0]))
    return out


def apply_disputes(results: dict[int, Tally], ledger: list[LedgerTx], tip_height: int,
                   rules: dict[str, DisputeRule], seal: Any = None, vote_rules: dict[str, VoteRule] | None = None,
                   donors: set[str] | None = None) -> None:
    """Judge disputes and resolutions of the proposals whose campaign has a rule; mutates ``results``.

    Called by :func:`core.governance.tally_all` after the spends are judged and before flags are gathered: a held
    payout gets its ``flag`` and leaves ``spent_zat`` (and its milestone's), and ``Tally.disputes`` is set for every
    proposal of such a campaign (others are untouched, so their output keeps its bytes)."""
    props = {pid: r for pid, r in results.items() if r.proposal.campaign_slug in rules}
    if not props:
        return
    vote_rules = vote_rules or {}
    committee = {c for r in rules.values() for c in r.committee}
    keyed = _vote_rows(_key_txs(ledger), set(donors or ()) | committee)
    memos: dict[int, list[tuple[LedgerTx, Any, str]]] = {}
    for t, pm, row in keyed:
        if pm.kind in ("dispute", "resolve") and pm.proposal_id in props:
            memos.setdefault(pm.proposal_id, []).append((t, pm, row.status))
    w_cache: dict[tuple[str, int], dict[str, int]] = {}
    for pid in sorted(props):
        r = props[pid]
        slug = r.proposal.campaign_slug
        vr = vote_rules.get(slug)

        def wmap(h: int) -> dict[str, int]:
            if (slug, h) not in w_cache:
                raw = weights(ledger, slug, h)
                w_cache[(slug, h)] = {c: (vr.cap(w) if vr is not None else w) for c, w in raw.items()}
            return w_cache[(slug, h)]

        _judge(r, rules[slug], memos.get(pid, []), tip_height, seal, wmap)


def _judge(r: Tally, rule: DisputeRule, memos: list[tuple[LedgerTx, Any, str]], tip: int, seal: Any, wmap) -> None:
    p = r.proposal
    excluded = conflicted_codes(p) | recipient_codes(p)
    # events in chain order: spends of the proposal and its dispute / resolve memos, block by block
    events: list[tuple[int, int, str, Any]] = []
    for s in r.spends:
        h =s["block_height"] if s.get("confirmations", 0) > 0 and s["block_height"] is not None else tip + 1
        events.append((h, 0, s["txid"], ("spend", s)))
    for t, pm, key_status in memos:
        h = t.block_height if _confirmed(t) else tip + 1
        events.append((h, 1, t.txid, ("memo", (t, pm, key_status))))
    events.sort(key=lambda e: (e[0], e[1], e[2]))
    payouts: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for h, _, _, (what, item) in events:
        if what == "spend":
            s = item
            if "flag" not in s:
                held = _hold(payouts, h)
                if held:
                    s["flag"] = held
                    if s.get("confirmations", 0) > 0:
                        r.spent_zat -= s["amount_zat"]
                        if "milestone" in s:
                            r.milestones[s["milestone"] - 1]["spent_zat"] -= s["amount_zat"]
                elif s.get("confirmations", 0) > 0 and s["block_height"] is not None:
                    elig = wmap(h)
                    payouts.append({"txid": s["txid"], "block_height": h, "milestone": s.get("milestone"),
                                    "amount_zat": s["amount_zat"], "window_until": h + rule.blocks,
                                    "eligible_zat": sum(elig.values()),
                                    "threshold_zat": rule.threshold(sum(elig.values())),
                                    "disputed_zat": 0, "disputers": 0, "status": "window_open",
                                    "disputed_height": None, "resolution": None, "_codes": set()})
            continue
        t, pm, key_status = item
        row: dict[str, Any] = {"txid": t.txid, "block_height": t.block_height, "kind": pm.kind,
                               "code": pm.donor_code, "word": pm.choice}
        rows.append(row)
        if pm.campaign_slug != p.campaign_slug:
            row["status"] = "wrong_campaign"
        elif key_status:
            row["status"] = "not_donor" if key_status == "no_weight" else key_status
        elif pm.kind == "dispute":
            _dispute(row, payouts, pm.donor_code, h, wmap)
        else:
            row["seal_ref"] = pm.text
            _resolve(row, payouts, rule, excluded, pm, h, seal)
    for pay in payouts:
        if pay["status"] == "window_open" and tip >= pay["window_until"]:
            pay["status"] = "below_threshold"
        pay.pop("_codes")
    disputed = [pay for pay in payouts if pay["disputed_height"] is not None]
    for s in r.spends:
        for pay in disputed:
            if s["txid"] == pay["txid"]:
                s["dispute"] = pay["status"]
    if disputed and DISPUTED not in r.flags:
        r.flags.append(DISPUTED)
    r.disputes = {"rule": rule.to_dict(), "payouts": payouts, "memos": rows,
                  "open": sum(1 for pay in payouts if pay["status"] == DISPUTED)}


def _hold(payouts: list[dict[str, Any]], h: int) -> str | None:
    """The flag of a payout mined at ``h``: held by an earlier payout disputed (and not upheld) before block h."""
    for pay in payouts:
        dh = pay["disputed_height"]
        if dh is None or dh >= h:
            continue
        res = pay["resolution"]
        if res is None or res["block_height"] >= h:
            return PAID_DURING_DISPUTE
        if res["decision"] == "reverse":
            return PAID_AFTER_REVERSE
    return None


def _dispute(row: dict[str, Any], payouts: list[dict[str, Any]], code: str, h: int, wmap) -> None:
    before = [pay for pay in payouts if pay["block_height"] < h]
    if not before:
        row["status"] = "no_payout"
        return
    live = [pay for pay in before if h <= pay["window_until"]]
    if not live:
        row["status"] = "late"
        return
    pay = live[-1]  # the proposal's latest payout whose window holds this block
    row["payout"] = pay["txid"]
    w = wmap(pay["block_height"]).get(code, 0)
    if w <= 0:
        row["status"] = "not_donor"
        return
    if code in pay["_codes"]:
        row["status"] = "duplicate"
        return
    pay["_codes"].add(code)
    row.update(status="counted", weight_zat=w)
    pay["disputed_zat"] += w
    pay["disputers"] += 1
    if pay["disputed_height"] is None and pay["disputed_zat"] >= pay["threshold_zat"]:
        pay.update(disputed_height=h, status=DISPUTED)


def _resolve(row: dict[str, Any], payouts: list[dict[str, Any]], rule: DisputeRule, excluded: frozenset[str],
             pm: Any, h: int, seal: Any) -> None:
    code = pm.donor_code
    if code not in rule.committee:
        row["status"] = "not_committee"
        return
    open_ = [pay for pay in payouts if pay["status"] == DISPUTED and pay["disputed_height"] < h]
    if not open_:
        row["status"] = "no_open_dispute"
        return
    pay = open_[0]
    row["payout"] = pay["txid"]
    if code in excluded:
        row["status"] = "conflicted"
        return
    ref = seal_reference(pm.text) if pm.text != NO_SEAL else None
    check = _seal_check(seal, ref, h)
    row["seal"] = check
    if not check.get("ok"):
        row["status"] = "unsealed"
        return
    decision = pm.choice
    row["status"] = "upheld" if decision == "uphold" else "reversed"
    pay["status"] = row["status"]
    pay["resolution"] = {"txid": row["txid"], "block_height": h, "code": code, "decision": decision,
                         "seal_txid": check.get("txid", ref[0] if ref else ""),
                         "commitment": check.get("commitment", ref[1] if ref else "")}


# --- audit lines ----------------------------------------------------------------------------------------------


def check_lines(pid: int, t: dict[str, Any]) -> list[tuple[str, bool, str]]:
    """The two audit lines of one proposal of a campaign with the rule (``t``: the tally's ``to_dict``)."""
    d = t["disputes"]
    held = [s for s in t["spends"] if s.get("flag") in HOLD_FLAGS]
    parts = []
    for pay in d["payouts"]:
        if pay["disputed_height"] is None:
            continue
        m = f"M{pay['milestone']} " if pay.get("milestone") else ""
        what = (f"{m}payout {pay['txid'][:12]} disputed at block {pay['disputed_height']} by {pay['disputers']} "
                f"donor(s), {pay['disputed_zat']} of threshold {pay['threshold_zat']} zat")
        res = pay["resolution"]
        if res is None:
            what += ", WARNING open, no sealed resolution yet"
        else:
            what += f", {pay['status']} at block {res['block_height']}"
        parts.append(what)
    detail = "; ".join(parts) or f"no payout disputed ({len(d['payouts'])} payout(s) under the rule)"
    if held:
        detail = ("paid while held: " + ", ".join(f"{s['txid'][:12]} ({s['flag']})" for s in held) + "; " + detail)
    out = [(f"P{pid} payouts held while disputed", not held, detail)]
    bad = [m for m in d["memos"] if m["status"] in FLAGGED]
    res_ok = [m for m in d["memos"] if m["status"] in ("upheld", "reversed")]
    ign = sum(1 for m in d["memos"] if m["status"] in IGNORED)
    if bad:
        out.append((f"P{pid} dispute resolutions sealed", False,
                    ", ".join(f"{m['txid'][:12]} {m['code']} ({m['status']}"
                              + (f": {m['seal'].get('why')}" if m.get("seal") else "") + ")" for m in bad)))
    else:
        out.append((f"P{pid} dispute resolutions sealed", True,
                    (f"{len(res_ok)} resolution(s), each with a verified seal" if res_ok else "no resolutions")
                    + (f"; {ign} memo(s) ignored" if ign else "")))
    return out


def own_disputes(proposals: Iterable[Any], ledger: Iterable[LedgerTx], tip_height: int, code: str,
                 campaign_slug: str | None, rules: dict[str, DisputeRule]) -> list[dict[str, Any]]:
    """The DISPUTE memos of one donor code, each with what the rule made of it (``no_rule``: its campaign has no
    ``dispute_window``, so it is a memo without effect). For ``python -m tools myvote``."""
    from .governance import tally_all, unique_rows
    from .memo import parse_dispute_memo

    ledger = unique_rows(ledger)
    props = [p for p in proposals if campaign_slug is None or p.campaign_slug == campaign_slug]
    judged: dict[str, dict[str, Any]] = {}
    if rules:
        res = tally_all(props, ledger, tip_height, dispute_rules=rules)
        for r in res.values():
            for m in (r.disputes or {}).get("memos", []):
                judged[m["txid"]] = m
    out = []
    for t in sorted(ledger, key=_order):
        pm = parse_dispute_memo(t.memo_raw) if t.direction == "in" else None
        if pm is None or pm.kind != "dispute" or pm.donor_code != code:
            continue
        if campaign_slug is not None and pm.campaign_slug != campaign_slug:
            continue
        m = judged.get(t.txid, {})
        status = m.get("status", "no_rule" if pm.campaign_slug not in rules else "unknown_proposal")
        out.append({"txid": t.txid, "campaign": pm.campaign_slug, "proposal_id": pm.proposal_id, "reason": pm.choice,
                    "block_height": t.block_height, "status": status, "weight_zat": m.get("weight_zat", 0),
                    "why": WHY.get(status, "")})
    return out


def rules_of(campaigns: Iterable[dict[str, Any]]) -> dict[str, DisputeRule]:
    """``{slug: DisputeRule}`` for the campaigns of a fund file that declare ``dispute_window``."""
    return {str(c.get("slug")): DisputeRule.from_dict(c["dispute_window"], f"campaign {c.get('slug')!r}: dispute_window")
            for c in campaigns if isinstance(c, dict) and c.get("dispute_window") is not None}
