"""Donors decide: proposals, votes and a tally anyone can recompute.

The fund publishes spend proposals (campaign, title, amount, recipient,
deadline height). A donor votes with a tiny shielded payment to the fund whose
memo is ``AQ1|<slug>|VOTE|P<id>|<donor_code>|<yes|no>|<level>.<vote_key>``.
The tally uses only data visible with the fund's viewing key (amounts, heights,
memos), so anyone who imports the key can run :func:`tally` and get the same
result. Rules (CONTRACT.md, "Governance"):

1. Weight of a donor code = sum of its *confirmed donations to the proposal's
   campaign* mined at or below the deadline height. Votes, spends and
   donations to other campaigns give no weight.
2. A vote counts only if it is confirmed, mined at or below the deadline, names
   a proposal of the same campaign, and its vote key verifies against the
   donor code (core/votekey.py).
3. Votes are processed in chain order (height, then txid). A verified key must
   use a higher level than every earlier verified key of the same code,
   otherwise it is a replay and is ignored. Every verified key, even one in a
   vote that does not count (late, wrong proposal), raises that level.
4. One code = one vote per proposal: the last counted vote wins.
5. After the deadline: approved if yes weight > no weight, rejected otherwise
   ("no_votes" when nobody with weight voted).

Spends may reference a proposal (``AQ1|slug|OUT|P<id>|receipt``); the tally
lists them and flags a spend that is not backed by an approved proposal or
goes over its amount.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import votekey
from .memo import MemoError, normalize_donor_code, parse_memo, vote_memo
from .models import Campaign, LedgerTx, Proposal
from .zip321 import payment_uri

VOTE_AMOUNT_ZAT = 10_000  # 0.0001 ZEC: the vote is a real (tiny) donation, so its coins are counted as raised


@dataclass
class VoteRow:
    txid: str
    donor_code: str
    choice: str
    level: int
    block_height: int | None
    weight_zat: int
    status: str  # counted | replaced | pending | late | stale_key | bad_key | no_weight | wrong_campaign | unknown_proposal
    proposal_id: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class Tally:
    proposal: Proposal
    tip_height: int
    status: str  # open | approved | rejected | no_votes
    blocks_left: int
    yes_zat: int = 0
    no_zat: int = 0
    yes_voters: int = 0
    no_voters: int = 0
    eligible_zat: int = 0  # weight of all codes that could vote now
    votes: list[VoteRow] = field(default_factory=list)
    spends: list[dict[str, Any]] = field(default_factory=list)
    spent_zat: int = 0
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        p = self.proposal.to_dict()
        p["digest"] = proposal_digest(self.proposal)
        return {
            "proposal": p,
            "tip_height": self.tip_height,
            "status": self.status,
            "blocks_left": self.blocks_left,
            "yes_zat": self.yes_zat,
            "no_zat": self.no_zat,
            "yes_voters": self.yes_voters,
            "no_voters": self.no_voters,
            "eligible_zat": self.eligible_zat,
            "votes": [v.to_dict() for v in self.votes],
            "spends": self.spends,
            "spent_zat": self.spent_zat,
            "flags": self.flags,
        }


def proposal_digest(p: Proposal) -> str:
    """sha256 of the proposal's canonical JSON, so copies of the text can be compared."""
    doc = {k: v for k, v in p.to_dict().items() if k != "created_at"}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _order(t: LedgerTx) -> tuple[int, str]:
    return (t.block_height if t.block_height is not None else 1 << 62, t.txid)


def _confirmed(t: LedgerTx) -> bool:
    return t.block_height is not None and t.confirmations > 0


def weights(ledger: Iterable[LedgerTx], campaign_slug: str, max_height: int | None = None) -> dict[str, int]:
    """donor_code -> confirmed donations to ``campaign_slug`` at height <= max_height."""
    w: dict[str, int] = {}
    for t in ledger:
        if t.direction != "in" or not _confirmed(t):
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind != "donation" or pm.campaign_slug != campaign_slug or pm.donor_code is None:
            continue
        if max_height is not None and t.block_height > max_height:
            continue
        w[pm.donor_code] = w.get(pm.donor_code, 0) + t.amount_zat
    return w


def _vote_txs(ledger: Iterable[LedgerTx]) -> list[tuple[LedgerTx, Any]]:
    out = []
    for t in ledger:
        if t.direction != "in":
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind == "vote":
            out.append((t, pm))
    out.sort(key=lambda x: _order(x[0]))
    return out


def key_levels(ledger: Iterable[LedgerTx], *, include_pending: bool = True) -> dict[str, int]:
    """donor_code -> highest verified key level seen on chain (pending votes too by default).

    A donor's next vote must use a higher level than this.
    """
    top: dict[str, int] = {}
    for t, pm in _vote_txs(ledger):
        if not include_pending and not _confirmed(t):
            continue
        if votekey.verify(pm.vote_key, pm.vote_level, pm.donor_code):
            top[pm.donor_code] = max(top.get(pm.donor_code, -1), pm.vote_level)
    return top


def tally_all(proposals: Iterable[Proposal], ledger: Iterable[LedgerTx], tip_height: int) -> dict[int, Tally]:
    """Tally every proposal at once from the fund's ledger (all campaigns, all rows)."""
    ledger = list(ledger)
    props = {p.id: p for p in proposals}
    results: dict[int, Tally] = {}
    w_cache: dict[tuple[str, int], dict[str, int]] = {}

    def weight_map(p: Proposal) -> dict[str, int]:
        k = (p.campaign_slug, p.deadline_height)
        if k not in w_cache:
            w_cache[k] = weights(ledger, p.campaign_slug, p.deadline_height)
        return w_cache[k]

    for p in props.values():
        open_ = tip_height < p.deadline_height
        eligible = weights(ledger, p.campaign_slug, min(tip_height, p.deadline_height))
        results[p.id] = Tally(
            proposal=p,
            tip_height=tip_height,
            status="open" if open_ else "no_votes",
            blocks_left=max(0, p.deadline_height - tip_height),
            eligible_zat=sum(eligible.values()),
        )

    top_level: dict[str, int] = {}
    last: dict[tuple[int, str], VoteRow] = {}
    for t, pm in _vote_txs(ledger):
        pid, code = pm.proposal_id, pm.donor_code
        p = props.get(pid)
        row = VoteRow(t.txid, code, pm.choice, pm.vote_level, t.block_height, 0, "", pid)
        if not _confirmed(t):
            row.status = "pending"
            if p is not None:
                results[pid].votes.append(row)
            continue
        if not votekey.verify(pm.vote_key, pm.vote_level, code):
            row.status = "bad_key"
        elif pm.vote_level <= top_level.get(code, -1):
            row.status = "stale_key"
        else:
            top_level[code] = pm.vote_level
            if p is None:
                row.status = "unknown_proposal"
            elif p.campaign_slug != pm.campaign_slug:
                row.status = "wrong_campaign"
            elif t.block_height > p.deadline_height:
                row.status = "late"
            else:
                row.weight_zat = weight_map(p).get(code, 0)
                if row.weight_zat <= 0:
                    row.status = "no_weight"
                else:
                    row.status = "counted"
                    prev = last.get((pid, code))
                    if prev is not None:
                        prev.status = "replaced"
                    last[(pid, code)] = row
        if p is not None:
            results[pid].votes.append(row)

    for (pid, _code), row in last.items():
        r = results[pid]
        # the weight shown while voting is open grows with later donations up to the deadline
        if row.choice == "yes":
            r.yes_zat += row.weight_zat
            r.yes_voters += 1
        else:
            r.no_zat += row.weight_zat
            r.no_voters += 1

    for r in results.values():
        if r.status != "open" and (r.yes_voters or r.no_voters):
            r.status = "approved" if r.yes_zat > r.no_zat else "rejected"

    # spends that reference proposals
    for t in sorted(ledger, key=_order):
        if t.direction != "out":
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind != "spend" or pm.proposal_id is None:
            continue
        r = results.get(pm.proposal_id)
        if r is None:
            continue
        entry = {"txid": t.txid, "amount_zat": t.amount_zat, "block_height": t.block_height,
                 "confirmations": t.confirmations, "note": pm.text}
        if pm.campaign_slug != r.proposal.campaign_slug:
            entry["flag"] = "wrong_campaign"
        elif r.status != "approved":
            entry["flag"] = "not_approved" if r.status != "open" else "before_deadline"
        r.spends.append(entry)
        if _confirmed(t) and "flag" not in entry:
            r.spent_zat += t.amount_zat
    for r in results.values():
        for s in r.spends:
            if "flag" in s and s["flag"] not in r.flags:
                r.flags.append(s["flag"])
        if r.spent_zat > r.proposal.amount_zat:
            r.flags.append("over_amount")
    return results


def tally(proposal: Proposal, ledger: Iterable[LedgerTx], tip_height: int) -> Tally:
    return tally_all([proposal], ledger, tip_height)[proposal.id]


# --- building a vote ---------------------------------------------------------


class VoteError(ValueError):
    pass


@dataclass
class VoteRequest:
    proposal_id: int
    campaign_slug: str
    address: str
    amount_zat: int
    donor_code: str
    choice: str
    level: int
    memo: str
    uri: str
    weight_zat: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def next_level(ledger: Iterable[LedgerTx], donor_code: str) -> int:
    return key_levels(ledger).get(donor_code, -1) + 1


def build_vote(
    proposal: Proposal,
    campaign: Campaign,
    ledger: Iterable[LedgerTx],
    tip_height: int,
    choice: str,
    *,
    vote_key: str,
    level: int,
    lang: str = "kk",
) -> VoteRequest:
    """Check a revealed key and build the ZIP-321 link for a vote transaction.

    The caller derives ``vote_key`` = ``votekey.key_at(seed, level)`` (the web
    page does it in the browser, so the seed never reaches the server).
    """
    ledger = list(ledger)
    if tip_height >= proposal.deadline_height:
        raise VoteError("voting_closed")
    choice = str(choice).strip().lower()
    if choice not in ("yes", "no"):
        raise VoteError("bad_choice")
    if not 0 <= level <= votekey.CHAIN_LEN:
        raise VoteError("vote_keys_used_up" if level > votekey.CHAIN_LEN else "bad_level")
    try:
        base = votekey.step_n(votekey.normalize_vote_key(vote_key), level)
    except MemoError:
        raise VoteError("bad_key") from None
    code = votekey.code_of_base(base)
    w = weights(ledger, proposal.campaign_slug, tip_height).get(code, 0)
    if w <= 0:
        raise VoteError("no_weight")
    if level < next_level(ledger, code):
        raise VoteError("stale_level")
    memo = vote_memo(proposal.campaign_slug, proposal.id, code, choice, level, vote_key)
    uri = payment_uri(campaign.address, VOTE_AMOUNT_ZAT, memo, label=f"P{proposal.id}: {proposal.title(lang)}")
    return VoteRequest(proposal.id, proposal.campaign_slug, campaign.address, VOTE_AMOUNT_ZAT, code,
                       choice, level, memo, uri, w)


def build_vote_from_seed(
    proposal: Proposal, campaign: Campaign, ledger: Iterable[LedgerTx], tip_height: int, choice: str, seed: str,
    *, lang: str = "kk",
) -> VoteRequest:
    """Server-side helper (bot): derive the next key from the seed and build the vote."""
    ledger = list(ledger)
    try:
        code = votekey.donor_code_for_seed(seed)
    except MemoError:
        raise VoteError("bad_key") from None
    lvl = next_level(ledger, code)
    if lvl > votekey.CHAIN_LEN:
        raise VoteError("vote_keys_used_up")
    return build_vote(proposal, campaign, ledger, tip_height, choice,
                      vote_key=votekey.key_at(seed, lvl), level=lvl, lang=lang)


# --- recompute from your own watch-only wallet -------------------------------


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m core.governance",
        description="Recompute proposal tallies from a watch-only zecd wallet (your own import of the fund's UFVK).",
    )
    ap.add_argument("proposals", help="proposals JSON (GET /api/proposals or infra/proposals.json)")
    ap.add_argument("--mock", action="store_true", help="use the built-in MockChain instead of zecd")
    a = ap.parse_args(argv)
    with open(a.proposals, encoding="utf-8") as fh:
        raw = json.load(fh)
    items = raw.get("proposals", raw) if isinstance(raw, dict) else raw
    props = [load_proposal(x.get("proposal", x)) for x in items]
    if a.mock:
        from .chain_mock import MockChain
        chain: Any = MockChain()
    else:
        from .chain_zecd import ZecdChain
        chain = ZecdChain.from_env()
    tip = chain.tip_height()
    results = tally_all(props, chain.list_transactions(), tip)
    for pid in sorted(results):
        r = results[pid]
        print(f"P{pid} {r.proposal.campaign_slug} [{r.status}] yes {r.yes_zat} zat ({r.yes_voters}) "
              f"no {r.no_zat} zat ({r.no_voters}) spent {r.spent_zat} zat"
              + (f" flags {','.join(r.flags)}" if r.flags else ""))
    return 0


def load_proposal(d: dict[str, Any]) -> Proposal:
    fields = Proposal.__dataclass_fields__
    return Proposal(**{k: d[k] for k in fields if k in d} | ({"created_at": d.get("created_at", "")}))


def check_code(code: str) -> str:
    try:
        return normalize_donor_code(code)
    except MemoError:
        raise VoteError("bad_code") from None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
