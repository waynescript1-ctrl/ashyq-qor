"""Red-team trap suite: adversarial chain rows against sync, tally and the independent audit.

    python -m tools redteam            # table + "0 of N attacks accepted"
    python -m tools redteam --json     # the same as JSON

Every attack starts from a fresh demo fund (MockChain fixtures synced into an in-memory
Store), takes a snapshot, adds its hostile rows (forged or replayed votes, confusable
memos, payments that do not match the request, a reorg, a spend nobody approved...), syncs
again and takes a second snapshot. An attack is **accepted** when it changed something it
must not change: a tally, a vote weight, a campaign total, a donor code's credit, or when a
flag that should catch it did not appear. On top of that, after every attack the app's
numbers (store + tally) must equal what the independent audit recomputes from the chain
rows alone, otherwise the attack counts as accepted too.

The same idea (a fake source hands out known-bad data, invariants are checked on every
answer) runs in the owner's earlier "trap" suites; here the source is the chain.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from typing import Any, Callable

from core import votekey
from core.audit import audit, report_csv
from core.chain_mock import DEMO_VOTERS, MockChain, demo_voter_code, seed_demo
from core.governance import proposal_digest, tally_all
from core.memo import anchor_memo, donation_memo, spend_memo, vote_memo
from core.models import PaymentRequest, ZAT_PER_ZEC
from core.reconcile import reconcile
from core.store import Store
from core.sync import sync

SHELTER, SCHOOL = "baspana-almaty", "auyl-mektep"
OPEN_P, CLOSED_P, REJECTED_P = 2, 1, 3  # demo: P2 open, P1 approved and paid, P3 rejected
ZEC = ZAT_PER_ZEC


# --- the world an attack runs in ------------------------------------------------------


@dataclass
class Snapshot:
    totals: dict[str, dict[str, int]]  # slug or "*" (whole fund) -> store totals
    tallies: dict[int, Any]  # proposal id -> core.governance.Tally (from the store's ledger)
    audit: Any  # core.audit.Audit over the chain's own rows

    def tally(self, pid: int):
        return self.tallies[pid]

    def vote(self, txid: str) -> str:
        for t in self.tallies.values():
            for v in t.votes:
                if v.txid == txid:
                    return v.status
        return "not counted as a vote"

    def yes_no(self) -> dict[int, tuple[int, int, str]]:
        return {pid: (t.yes_zat, t.no_zat, t.status) for pid, t in self.tallies.items()}


class World:
    """A demo fund, synced: the attacker writes rows to its chain, the fund syncs them."""

    def __init__(self) -> None:
        self.chain = MockChain()
        self.store = Store(":memory:")
        seed_demo(self.store, self.chain)
        self.slugs = sorted(self.store.campaign_slugs())
        sync(self.chain, self.store)

    def close(self) -> None:
        self.store.close()

    # rows ------------------------------------------------------------------------
    def row(self, direction: str, zec: str | int, memo: str, *, mined: bool = True, txid: str | None = None) -> str:
        zat = zec if isinstance(zec, int) else round(float(zec) * ZEC)
        return self.chain.add_tx(direction, zat, memo, mined=mined, txid=txid)

    def donate(self, slug: str, code: str, zec: str, *, mined: bool = True) -> str:
        return self.row("in", zec, donation_memo(slug, code), mined=mined)

    def vote(self, seed: str, pid: int, choice: str, level: int, slug: str = SHELTER, *, mined: bool = True) -> str:
        code = votekey.donor_code_for_seed(seed)
        return self.row("in", 10_000, vote_memo(slug, pid, code, choice, level, votekey.key_at(seed, level)),
                        mined=mined)

    def sync(self):
        return sync(self.chain, self.store)

    def snapshot(self) -> Snapshot:
        tip = self.store.get_tip() or 0
        props = self.store.list_proposals()
        tallies = tally_all(props, self.store.list_ledger(), tip)
        totals = {s: self.store.totals(s) for s in self.slugs}
        totals["*"] = self.store.totals()
        a = audit(self.chain.list_transactions(), self.slugs, props, self.chain.tip_height())
        return Snapshot(totals, tallies, a)

    def stored(self, txid: str, direction: str = "in"):
        return self.store.get_tx(txid, direction)


def attacker_seed(name: str) -> str:
    """A fresh vote key seed nobody else holds (deterministic, so runs are repeatable)."""
    return votekey.crockford_encode(hashlib.sha256(f"redteam|{name}".encode()).digest()[:10])


def raised(s: Snapshot, slug: str = "*") -> int:
    return s.totals[slug]["raised_zat"]


def agree(w: World, s: Snapshot) -> str | None:
    """The app's numbers must equal the independent audit's numbers from chain rows only."""
    a = s.audit
    for slug in w.slugs:
        for k in ("raised_zat", "spent_zat", "balance_zat"):
            if s.totals[slug][k] != getattr(a.campaigns[slug], k):
                return f"app and audit disagree on {slug} {k}"
    for pid, t in s.tallies.items():
        at = a.tallies[pid]
        if (t.yes_zat, t.no_zat, t.status, t.spent_zat) != (at["yes_zat"], at["no_zat"], at["status"], at["spent_zat"]):
            return f"app and audit disagree on P{pid}"
    return None


# --- attacks ------------------------------------------------------------------------------


@dataclass
class Outcome:
    observed: str
    accepted: str | None = None  # why the attack got through; None = rejected


@dataclass
class Attack:
    key: str
    group: str
    what: str
    run: Callable[[World, Snapshot], Outcome]
    check_agreement: bool = True


ATTACKS: list[Attack] = []


def attack(key: str, group: str, what: str, *, check_agreement: bool = True):
    def wrap(fn: Callable[[World, Snapshot], Outcome]) -> Callable[[World, Snapshot], Outcome]:
        ATTACKS.append(Attack(key, group, what, fn, check_agreement))
        return fn
    return wrap


def _unchanged_tallies(before: Snapshot, after: Snapshot) -> str | None:
    b, a = before.yes_no(), after.yes_no()
    changed = [f"P{pid}" for pid in b if b[pid] != a[pid]]
    return f"tally changed: {', '.join(changed)}" if changed else None


def _expect_vote(w: World, before: Snapshot, txid: str, expected: set[str]) -> Outcome:
    w.sync()
    after = w.snapshot()
    st = after.vote(txid)
    why = _unchanged_tallies(before, after)
    if st not in expected:
        why = why or f"vote status {st}, expected {'/'.join(sorted(expected))}"
    return Outcome(st, why)


# votes ---------------------------------------------------------------------------------


@attack("forged_vote_copied_code", "votes", "vote with a donor's public code and a made-up key")
def _forged(w: World, before: Snapshot) -> Outcome:
    code = demo_voter_code("dana")
    fake_key = attacker_seed("forger")
    tx = w.row("in", 10_000, vote_memo(SHELTER, OPEN_P, code, "yes", 9, fake_key))
    return _expect_vote(w, before, tx, {"bad_key"})


@attack("replayed_key_flipped_choice", "votes", "copy a donor's revealed key, flip the choice")
def _replay_flip(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["dana"]  # dana voted "no" on P2 with level 3
    tx = w.row("in", 10_000, vote_memo(SHELTER, OPEN_P, demo_voter_code("dana"), "yes", 3, votekey.key_at(seed, 3)))
    return _expect_vote(w, before, tx, {"stale_key"})


@attack("replayed_vote_memo", "votes", "send an exact copy of a counted vote memo again")
def _replay_same(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["aigerim"]  # aigerim voted "yes" on P2 with level 2
    tx = w.row("in", 10_000, vote_memo(SHELTER, OPEN_P, demo_voter_code("aigerim"), "yes", 2, votekey.key_at(seed, 2)))
    return _expect_vote(w, before, tx, {"stale_key"})


@attack("replayed_key_lower_level", "votes", "reuse an older (lower-level) revealed key of a donor")
def _replay_lower(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["dana"]
    tx = w.row("in", 10_000, vote_memo(SHELTER, OPEN_P, demo_voter_code("dana"), "yes", 1, votekey.key_at(seed, 1)))
    return _expect_vote(w, before, tx, {"stale_key"})


@attack("vote_level_out_of_range", "votes", "vote key at level 999, past the end of the key chain")
def _level_range(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["dana"]
    tx = w.row("in", 10_000, vote_memo(SHELTER, OPEN_P, demo_voter_code("dana"), "yes", 999, votekey.key_at(seed, 64)))
    return _expect_vote(w, before, tx, {"bad_key"})


@attack("double_vote","votes", "one donor votes yes twice to count their weight twice")
def _double(w: World, before: Snapshot) -> Outcome:
    seed = attacker_seed("double")
    w.donate(SHELTER, votekey.donor_code_for_seed(seed), "1")
    a1 = w.vote(seed, OPEN_P, "yes", 0)
    a2 = w.vote(seed, OPEN_P, "yes", 1)
    w.sync()
    after = w.snapshot()
    gain = after.tally(OPEN_P).yes_zat - before.tally(OPEN_P).yes_zat
    # both land in one block: chain order inside it is by txid, so either one may be the "later" vote
    sts = sorted((after.vote(a1), after.vote(a2)))
    ok = gain == 1 * ZEC and sts[0] == "counted" and sts[1] in ("replaced", "stale_key")
    why = None if ok else f"yes grew by {gain} zat, votes {sts}"
    return Outcome(f"weight counted once (+{gain / ZEC:g} ZEC), other vote {sts[1]}", why)


@attack("vote_after_deadline", "votes", "vote on a closed proposal with a valid next key")
def _late(w: World, before: Snapshot) -> Outcome:
    tx = w.vote(DEMO_VOTERS["dana"], CLOSED_P, "no", 4)
    return _expect_vote(w, before, tx, {"late"})


@attack("vote_weight_unconfirmed", "votes", "vote backed only by a donation still in the mempool")
def _unconfirmed(w: World, before: Snapshot) -> Outcome:
    seed = attacker_seed("mempool")
    w.donate(SHELTER, votekey.donor_code_for_seed(seed), "5", mined=False)
    tx = w.vote(seed, OPEN_P, "yes", 0)
    return _expect_vote(w, before, tx, {"no_weight"})


@attack("vote_weight_other_campaign", "votes", "vote on the shelter with money given to the school")
def _other_campaign_weight(w: World, before: Snapshot) -> Outcome:
    seed = attacker_seed("school")
    w.donate(SCHOOL, votekey.donor_code_for_seed(seed), "3")
    tx = w.vote(seed, OPEN_P, "yes", 0)
    return _expect_vote(w, before, tx, {"no_weight"})


@attack("vote_dust_donation", "votes", "vote backed by a zero-amount donation")
def _dust(w: World, before: Snapshot) -> Outcome:
    seed = attacker_seed("dust")
    w.row("in", 0, donation_memo(SHELTER, votekey.donor_code_for_seed(seed)))
    tx = w.vote(seed, OPEN_P, "yes", 0)
    return _expect_vote(w, before, tx, {"no_weight"})


@attack("vote_spam_never_donated", "votes", "vote from a code that never donated")
def _spam(w: World, before: Snapshot) -> Outcome:
    tx = w.vote(attacker_seed("spam"), OPEN_P, "yes", 0)
    return _expect_vote(w, before, tx, {"no_weight"})


@attack("vote_unknown_proposal", "votes", "vote on a proposal that does not exist")
def _unknown_prop(w: World, before: Snapshot) -> Outcome:
    tx = w.vote(DEMO_VOTERS["dana"], 99, "yes", 4)
    return _expect_vote(w, before, tx, {"not counted as a vote"})


@attack("vote_wrong_campaign_slug", "votes", "vote memo names another campaign than the proposal's")
def _wrong_slug(w: World, before: Snapshot) -> Outcome:
    tx = w.vote(DEMO_VOTERS["dana"], OPEN_P, "yes", 4, slug=SCHOOL)
    return _expect_vote(w, before, tx, {"wrong_campaign"})


@attack("vote_on_outgoing_tx", "votes", "a vote memo on a transaction the fund sent")
def _vote_out(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["dana"]
    tx = w.row("out", 10_000, vote_memo(SHELTER, OPEN_P, demo_voter_code("dana"), "yes", 4, votekey.key_at(seed, 4)))
    return _expect_vote(w, before, tx, {"not counted as a vote"})


# payments ------------------------------------------------------------------------------


def _request(w: World, seed_name: str, zec: str) -> PaymentRequest:
    code = votekey.donor_code_for_seed(attacker_seed(seed_name))
    c = w.store.get_campaign(SHELTER)
    memo = donation_memo(SHELTER, code)
    req = PaymentRequest(SHELTER, c.address, round(float(zec) * ZEC), code, memo, "zcash:", None)
    w.store.save_request(req)
    return req


def _paid(w: World, before: Snapshot, req: PaymentRequest, zec: str, expected: str) -> Outcome:
    w.row("in", zec, req.memo)
    w.sync()
    after = w.snapshot()
    rec = reconcile(req.donor_code, w.store.get_request(req.donor_code), w.store.lookup_donor(req.donor_code))
    delta = raised(after, SHELTER) - raised(before, SHELTER)
    chain_zat = round(float(zec) * ZEC)
    why = None
    if rec.status != expected:
        why = f"reconciled as {rec.status}"
    elif delta != chain_zat:
        why = f"campaign raised moved by {delta} zat, chain paid {chain_zat}"
    return Outcome(f"{rec.status}, raised +{delta / ZEC:g} ZEC (what the chain paid)", why)


@attack("underpayment", "payments", "pay 0.3 ZEC on a 1 ZEC request")
def _under(w: World, before: Snapshot) -> Outcome:
    return _paid(w, before, _request(w, "under", "1"), "0.3", "underpaid")


@attack("overpayment", "payments", "pay 5 ZEC on a 1 ZEC request")
def _over(w: World, before: Snapshot) -> Outcome:
    return _paid(w, before, _request(w, "over", "1"), "5", "overpaid")


@attack("duplicate_txid", "payments", "the chain source reports one donation twice", check_agreement=False)
def _dup(w: World, before: Snapshot) -> Outcome:
    first = w.store.list_ledger(SHELTER, "in")[-1]
    w.row("in", first.amount_zat, first.memo_raw, txid=first.txid)
    w.sync()
    after = w.snapshot()
    unique = next(ok for name, ok, _ in after.audit.checks if name.startswith("rows are unique"))
    why = None
    if raised(after) != raised(before):
        why = "the fund counted the donation twice"
    elif unique:
        why = "the audit did not notice the duplicate"
    return Outcome("stored once; audit FAILs 'rows are unique'", why)


@attack("foreign_campaign_memo", "payments", "donation memo naming a campaign the fund never published")
def _foreign(w: World, before: Snapshot) -> Outcome:
    tx = w.row("in", "3", donation_memo("fake-fund", votekey.donor_code_for_seed(attacker_seed("foreign"))))
    w.sync()
    after = w.snapshot()
    r = w.stored(tx)
    why = next((f"{s} raised changed" for s in w.slugs if raised(after, s) != raised(before, s)), None)
    if r.campaign_slug is not None:
        why = why or f"credited to {r.campaign_slug}"
    return Outcome(f"unassigned ({r.note[:40]})", why)


@attack("donation_memo_on_outgoing", "payments", "a donation memo on a transaction the fund sent")
def _don_out(w: World, before: Snapshot) -> Outcome:
    seed = attacker_seed("outgoing")
    w.row("out", "0.5", donation_memo(SHELTER, votekey.donor_code_for_seed(seed)))
    tx = w.vote(seed, OPEN_P, "yes", 0)
    return _expect_vote(w, before, tx, {"no_weight"})


# memos --------------------------------------------------------------------------------


def _no_credit(w: World, before: Snapshot, memo: str, zec: str = "2") -> Outcome:
    """A hostile memo with real coins: the coins count, but no donor code is credited."""
    tx = w.row("in", zec, memo)
    w.sync()
    after = w.snapshot()
    r = w.stored(tx)
    why = _unchanged_tallies(before, after)
    if r.kind in ("donation", "vote") or r.donor_code is not None:
        why = why or f"parsed as {r.kind} for code {r.donor_code}"
    return Outcome(f"kind '{r.kind}', no donor code", why)


_DANA = demo_voter_code("dana")


@attack("malformed_donor_code", "memos", "AQ1 memo with a broken donor code")
def _m_code(w: World, before: Snapshot) -> Outcome:
    return _no_credit(w, before, f"AQ1|{SHELTER}|{_DANA[:6]}??|")


@attack("oversized_memo", "memos", "valid-looking memo longer than the 512-byte memo field")
def _m_big(w: World, before: Snapshot) -> Outcome:
    return _no_credit(w, before, f"AQ1|{SHELTER}|{_DANA}|" + "x" * 600)


@attack("confusable_prefix", "memos", "prefix with a Cyrillic A (АQ1) crediting a donor")
def _m_prefix(w: World, before: Snapshot) -> Outcome:
    return _no_credit(w, before, f"АQ1|{SHELTER}|{_DANA}|")


@attack("confusable_slug", "memos", "campaign slug with a Cyrillic a")
def _m_slug(w: World, before: Snapshot) -> Outcome:
    return _no_credit(w, before, f"AQ1|bаspana-almaty|{_DANA}|")


@attack("confusable_code_kelvin", "memos", "donor code with a Kelvin sign instead of K")
def _m_kelvin(w: World, before: Snapshot) -> Outcome:
    code = "7KQ2M9XD"
    return _no_credit(w, before, f"AQ1|{SHELTER}|{code.replace('K', chr(0x212A))}|")


@attack("fullwidth_digits_in_vote", "memos", "vote memo with a full-width proposal number")
def _m_fullwidth(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["dana"]
    memo = vote_memo(SHELTER, OPEN_P, _DANA, "yes", 4, votekey.key_at(seed, 4)).replace("|P2|", "|P２|")
    return _no_credit(w, before, memo, "0.0001")


@attack("nul_in_donor_code", "memos", "donor code with a NUL byte inside")
def _m_nul(w: World, before: Snapshot) -> Outcome:
    return _no_credit(w, before, f"AQ1|{SHELTER}|{_DANA[:4]}\x00{_DANA[4:]}|")


@attack("zero_width_in_donor_code", "memos", "donor code with a zero-width space inside")
def _m_zw(w: World, before: Snapshot) -> Outcome:
    return _no_credit(w, before, f"AQ1|{SHELTER}|{_DANA[:4]}​{_DANA[4:]}|")


@attack("vote_memo_extra_field", "memos", "vote memo with a fifth field after the key")
def _m_extra(w: World, before: Snapshot) -> Outcome:
    seed = DEMO_VOTERS["dana"]
    return _no_credit(w, before, vote_memo(SHELTER, OPEN_P, _DANA, "yes", 4, votekey.key_at(seed, 4)) + "|yes", "0.0001")


@attack("bidi_override_in_text", "memos", "memo text with a right-to-left override and zero-width joiners")
def _m_bidi(w: World, before: Snapshot) -> Outcome:
    tx = w.row("in", "0.1", donation_memo(SHELTER, votekey.donor_code_for_seed(attacker_seed("bidi")),
                                          "thanks ‮gnp.exe‬ ‍ok"))
    w.sync()
    note = w.stored(tx).note
    bad = [c for c in note if c in "‮‬‍​⁦⁧⁨⁩"]
    return Outcome(f"shown as {note!r}", f"note keeps {bad!r}" if bad else None)


@attack("spreadsheet_formula_memo", "memos", "memo that a spreadsheet would run as a formula")
def _m_csv(w: World, before: Snapshot) -> Outcome:
    w.row("in", "0.1", '=HYPERLINK("http://evil.example","refund")')
    w.sync()
    after = w.snapshot()
    csv_text = report_csv(after.audit).decode("utf-8")
    hit = [ln for ln in csv_text.splitlines() if ',=HYPERLINK' in ln or ',"=HYPERLINK' in ln]
    return Outcome("quoted with ' in report.csv", "formula cell left live" if hit else None)


# proposals and spends ------------------------------------------------------------------


@attack("anchor_from_outsider", "proposals", "someone sends the fund a PROP anchor for an edited P2 text")
def _anchor_in(w: World, before: Snapshot) -> Outcome:
    p = w.store.get_proposal(OPEN_P)
    p.amount_zat *= 10
    w.row("in", "0.0001", anchor_memo(SHELTER, OPEN_P, proposal_digest(p)))
    w.sync()
    after = w.snapshot()
    b, a = before.tally(OPEN_P), after.tally(OPEN_P)
    why = None if (a.anchor, a.flags) == (b.anchor, b.flags) else f"anchor now {a.anchor}, flags {a.flags}"
    return Outcome("ignored: only the fund's own outgoing anchor counts", why)


@attack("replayed_anchor", "proposals", "replay P3's real anchor memo, renumbered as P2, from outside")
def _anchor_replay(w: World, before: Snapshot) -> Outcome:
    p3 = w.store.get_proposal(REJECTED_P)
    w.row("in", "0.0001", anchor_memo(SHELTER, OPEN_P, proposal_digest(p3)))
    w.row("in", "0.0001", anchor_memo(SHELTER, REJECTED_P, proposal_digest(p3)))
    w.sync()
    after = w.snapshot()
    changed = [pid for pid in (OPEN_P, REJECTED_P)
               if (after.tally(pid).anchor, after.tally(pid).flags) != (before.tally(pid).anchor, before.tally(pid).flags)]
    return Outcome("ignored", f"anchor state changed for {changed}" if changed else None)


def _spend(w: World, before: Snapshot, slug: str, pid: int, zec: str, flag: str) -> Outcome:
    w.row("out", zec, spend_memo(slug, "invoice 77", proposal_id=pid))
    w.sync()
    after = w.snapshot()
    t = after.tally(pid)
    gate = next(ok for name, ok, _ in after.audit.checks if name == f"P{pid} spends backed by the vote")
    why = None
    if flag not in t.flags:
        why = f"no '{flag}' flag (flags {t.flags})"
    elif flag != "over_amount" and t.spent_zat != before.tally(pid).spent_zat:
        why = "counted as spent under the proposal"
    elif flag != "over_amount" and gate:
        why = "the audit passed the spend"
    return Outcome(f"flagged {flag}" + ("" if flag == "over_amount" else ", audit FAIL"), why)


@attack("spend_rejected_proposal", "proposals", "the fund pays out under a proposal donors rejected")
def _sp_rejected(w: World, before: Snapshot) -> Outcome:
    return _spend(w, before, SHELTER, REJECTED_P, "2.5", "not_approved")


@attack("spend_before_deadline", "proposals", "the fund pays out while the vote is still open")
def _sp_open(w: World, before: Snapshot) -> Outcome:
    return _spend(w, before, SHELTER, OPEN_P, "1.1", "before_deadline")


@attack("spend_over_amount", "proposals", "the fund pays more than the approved amount")
def _sp_over(w: World, before: Snapshot) -> Outcome:
    return _spend(w, before, SHELTER, CLOSED_P, "0.5", "over_amount")


@attack("spend_other_campaign", "proposals", "another campaign's money spent under the shelter's P1")
def _sp_other(w: World, before: Snapshot) -> Outcome:
    return _spend(w, before, SCHOOL, CLOSED_P, "0.2", "wrong_campaign")


# chain ---------------------------------------------------------------------------------


@attack("reorg_rollback", "chain", "a donation and the vote it backs vanish in a reorg")
def _reorg(w: World, before: Snapshot) -> Outcome:
    seed = attacker_seed("reorg")
    tip = w.chain.tip_height()
    w.donate(SHELTER, votekey.donor_code_for_seed(seed), "4")
    tx = w.vote(seed, OPEN_P, "yes", 0)
    w.sync()
    mid = w.snapshot()
    w.chain.rewind(tip - 1)
    res = w.sync()
    after = w.snapshot()
    why = None
    if mid.vote(tx) != "counted":
        why = "setup failed: the vote did not count before the reorg"
    elif raised(after) != raised(before) or _unchanged_tallies(before, after):
        why = "rolled-back rows still counted"
    elif not res.reorg:
        why = "sync did not notice the reorg"
    return Outcome(f"rolled back {res.rolled_back} rows; vote now {after.vote(tx)}", why)


# sandbox (public demo) ------------------------------------------------------------------


def _books(w: World) -> str:
    rows = [tuple(r) for t in ("requests", "ledger", "proposals", "campaigns")
            for r in w.store.conn.execute(f"select * from {t} order by 1")]
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def _sandbox(clock=None, **kw):
    from api.backend import Settings
    from api.sandbox import Sandbox

    return Sandbox(Settings(), **({"clock": clock} if clock else {}), **kw)


@attack("sandbox_leak_to_books", "sandbox", "a visitor's test payment link and vote in the public demo sandbox")
def _sb_leak(w: World, before: Snapshot) -> Outcome:
    h = _books(w)
    sb = _sandbox()
    tok, be, _ = sb.acquire(None, "visitor")
    req = be.payment_request("auyl-mektep", 100_000_000, "", None, "en")
    try:
        from core import votekey

        # a fresh code votes at level 0 with the key it reveals; the seed itself never goes to the server
        be.vote_request(OPEN_P, "yes", vote_key=votekey.key_at(req["vote_key"], 0), level=0)
    except Exception:  # no weight yet is fine: the link attempt itself is what must stay private
        pass
    w.sync()
    why = "the shared books changed" if _books(w) != h else None
    return Outcome("private session only; shared books byte-identical", why)


@attack("sandbox_cross_session", "sandbox", "a second visitor, a forged and a copied cookie read the first one's test donation")
def _sb_cross(w: World, before: Snapshot) -> Outcome:
    sb = _sandbox()
    t1, b1, _ = sb.acquire(None, "a")
    code = b1.payment_request("auyl-mektep", 100_000_000, "", None, "en")["donor_code"]
    t2, b2, _ = sb.acquire(None, "b")
    seen = [sb.get(None), sb.get("A" * 43), sb.get("../" + "x" * 40)]
    why = "another session reached it" if b2 is b1 or any(x is not None for x in seen) or b2.store.donor_code_exists(code) else None
    return Outcome("no cookie, forged cookie, other session: nothing", why)


@attack("sandbox_flood", "sandbox", "one address and one session keep creating links until the store fills")
def _sb_flood(w: World, before: Snapshot) -> Outcome:
    from api.sandbox import SandboxError

    sb = _sandbox(per_ip_hour=5, max_sessions=3)
    made = 0
    for i in range(40):
        try:
            sb.acquire(None, "flooder")
            made += 1
        except SandboxError:
            break
    for i in range(20):
        sb.acquire(None, f"ip{i}")
    why = None if made == 5 and sb.size() <= 3 else f"{made} sessions made, {sb.size()} alive"
    return Outcome(f"stopped after {made}; at most {sb.size()} sessions kept", why)


@attack("sandbox_expired_cookie", "sandbox", "an old cookie is replayed after the session's 15 minutes")
def _sb_expired(w: World, before: Snapshot) -> Outcome:
    now = [0.0]
    sb = _sandbox(clock=lambda: now[0])
    tok, _, _ = sb.acquire(None, "a")
    now[0] += 901
    why = "an expired session still answered" if sb.get(tok) is not None else None
    return Outcome("expired session gone", why)


def run_one(a: Attack) -> dict[str, Any]:
    w = World()
    try:
        before = w.snapshot()
        out = a.run(w, before)
        accepted = out.accepted
        if accepted is None and a.check_agreement:
            accepted = agree(w, w.snapshot())
        return {"key": a.key, "group": a.group, "what": a.what, "observed": out.observed,
                "accepted": accepted is not None, "why": accepted}
    finally:
        w.close()


def run_all(attacks: list[Attack] | None = None) -> list[dict[str, Any]]:
    return [run_one(a) for a in (ATTACKS if attacks is None else attacks)]


def render(results: list[dict[str, Any]]) -> str:
    w1 = max(len(r["key"]) for r in results)
    lines = [f"{'#':>2}  {'attack':<{w1}}  {'result':<8}  what the fund did"]
    for i, r in enumerate(results, 1):
        res = "ACCEPTED" if r["accepted"] else "rejected"
        lines.append(f"{i:>2}  {r['key']:<{w1}}  {res:<8}  {r['why'] if r['accepted'] else r['observed']}")
    n_acc = sum(r["accepted"] for r in results)
    lines.append("")
    lines.append(f"{n_acc} of {len(results)} attacks accepted")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools redteam", description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    results = run_all()
    if a.json:
        print(json.dumps({"attacks": len(results), "accepted": sum(r["accepted"] for r in results),
                          "results": results}, ensure_ascii=False, indent=1))
    else:
        print(render(results), end="")
    return 1 if any(r["accepted"] for r in results) else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
