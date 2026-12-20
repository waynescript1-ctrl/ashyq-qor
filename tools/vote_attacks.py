"""Vote attack lab: named attacks on donor voting, each run against the real counting code.

    python -m tools vote-attacks          # table: CAUGHT / MISSED per attack, PASS / FAIL per honest case
    python -m tools vote-attacks --json

Two kinds of votes are attacked:

* pseudonymous votes (``AQ1|slug|VOTE|P<id>|<code>|<choice>|<level>.<key>``, docs/GOVERNANCE_FIT.md): the attack
  writes rows to a demo fund's MockChain (the same ``World`` as ``tools/redteam.py``), the fund syncs them, and the
  result is read from ``core.governance.tally_all`` and the independent ``core.audit.audit``;
* anonymous ballots (``AQ1|slug|AVOTE|R<id>|P<pid>|<choice>|<token>|<sig>``, docs/ANON_VOTE.md): a club round with
  ten members, blind-signed tokens (RSABSSA, RFC 9474, a 2048-bit key made for the run) and ``core.anonvote.tally``.

The published-tally attacks change a copy of the committed pages (docs/club/live.json, docs/club/anon.json) in
memory and run the separate recount (``tools/retally.py``) against it; nothing on disk is written.

Each attack names the check that has to catch it, and is CAUGHT only when that check fired and the result did not
move. Each honest case has to pass the same checks. Exit 0 when every attack is caught and every honest case
passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from dataclasses import dataclass, field
from typing import Any, Callable

from core import anonvote as av
from core import blindsig as bs
from core import votekey
from core.chain_mock import DEMO_VOTERS, demo_voter_code
from core.memo import donation_memo, spend_memo, vote_memo

from . import redteam
from .redteam import CLOSED_P, OPEN_P, REJECTED_P, SHELTER, ZEC, World, attacker_seed

CLUB = "klub-lab"
ROUND_PROPS = (10, 11)  # round 1: two proposals; round 2: proposal 12
VOTES_FROM, DEADLINE = 120, 200


# --- results ---------------------------------------------------------------------------------------------------------


@dataclass
class Case:
    key: str
    kind: str  # "attack" | "honest"
    mode: str  # "pseudonymous" | "anonymous" | "published tally"
    what: str
    check: str  # the check that must catch it (attack) or that it must pass (honest)
    run: Callable[[], tuple[bool, str]]  # -> (caught / passed, what the code did)


CASES: list[Case] = []


def case(key: str, kind: str, mode: str, what: str, check: str):
    def wrap(fn: Callable[[], tuple[bool, str]]) -> Callable[[], tuple[bool, str]]:
        CASES.append(Case(key, kind, mode, what, check, fn))
        return fn
    return wrap


# --- the pseudonymous world (demo fund, synced) ---------------------------------------------------------------------


def _with_world(fn: Callable[[World, redteam.Snapshot], tuple[bool, str]]) -> tuple[bool, str]:
    w = World()
    try:
        return fn(w, w.snapshot())
    finally:
        w.close()


def _status_and_gain(w: World, before: redteam.Snapshot, tx: str, pid: int) -> tuple[str, int, int]:
    w.sync()
    after = w.snapshot()
    b, a = before.tally(pid), after.tally(pid)
    return after.vote(tx), a.yes_zat - b.yes_zat, a.no_zat - b.no_zat


def _audit_line(s: redteam.Snapshot, name: str) -> tuple[bool, str]:
    for n, ok, detail in s.audit.checks:
        if n == name:
            return ok, detail
    return True, "(line absent)"


# --- the anonymous world (a club round, real blind signatures) ------------------------------------------------------


_SK: list[bs.PrivateKey] = []


def round_key() -> bs.PrivateKey:
    if not _SK:
        _SK.append(bs.generate(2048))
    return _SK[0]


def _row(txid: str, h: int, memo: str, amount: int = 10_000, direction: str = "in", pool: str = "") -> dict[str, Any]:
    return {"txid": txid, "direction": direction, "block_height": h, "amount_zat": amount, "memo_raw": memo,
            "pool": pool}


def _tx(*parts: Any) -> str:
    return hashlib.sha256("|".join(map(str, ("vote-lab",) + parts)).encode()).hexdigest()


@dataclass
class Club:
    rnd: av.Round
    rnd2: av.Round
    members: list[dict[str, Any]]
    rows: list[dict[str, Any]]
    props: dict[int, dict[str, Any]]
    extra: list[dict[str, Any]] = field(default_factory=list)

    def ballot(self, m: int, pid: int, choice: str, h: int, *, rnd: av.Round | None = None, tok: dict | None = None,
               pool: str = "", tag: str = "") -> str:
        r = rnd or self.rnd
        t = tok or self.members[m]["token" if r is self.rnd else "token2"]
        tx = _tx(m, pid, choice, h, r.id, tag)
        self.extra.append(_row(tx, h, av.ballot_memo(r, pid, choice, t), pool=pool))
        return tx

    def raw(self, memo: str, h: int, tag: str) -> str:
        tx = _tx("raw", tag, h)
        self.extra.append(_row(tx, h, memo))
        return tx

    def count(self, tip: int = 210, rounds: list[av.Round] | None = None, **kw: Any) -> dict[str, Any]:
        return av.tally(rounds or [self.rnd, self.rnd2], self.props, self.rows + self.extra, tip, **kw)

    @staticmethod
    def status(res: dict[str, Any], tx: str) -> str:
        return next((b["status"] for b in res["ballots"] if b["txid"] == tx), "not a ballot")

    @staticmethod
    def votes(res: dict[str, Any], pid: int) -> tuple[int, int, int]:
        for r in res["rounds"]:
            for p in r["proposals"]:
                if p["id"] == pid:
                    return p["yes"], p["no"], p["abstain"]
        raise KeyError(pid)


def club(n: int = 10) -> Club:
    """``n`` members with dues; round 1 (P10, P11) and round 2 (P12) under one key, one token each per round."""
    sk = round_key()
    ms = []
    for i in range(n):
        seed = votekey.crockford_encode(hashlib.sha256(f"vote-lab|member|{i}".encode()).digest()[:10])
        ms.append({"seed": seed, "code": votekey.donor_code_for_seed(seed)})
    rows = [_row(_tx("dues", i), 100 + i, donation_memo(CLUB, m["code"], "dues"), 100_000) for i, m in enumerate(ms)]
    rnd = av.Round(1, CLUB, list(ROUND_PROPS), sk.public, votes_from=VOTES_FROM)
    rnd2 = av.Round(2, CLUB, [12], sk.public, votes_from=VOTES_FROM)
    for r, lvl, name in ((rnd, 1, "token"), (rnd2, 2, "token2")):
        for i, m in enumerate(ms):
            p = av.request_token(r, hashlib.sha256(f"vote-lab|token|{r.id}|{i}".encode()).digest())
            bsig, entry = av.issue(r, sk, code=m["code"], level=lvl, key=votekey.key_at(m["seed"], lvl),
                                   blinded=p.blinded, rows=rows, tip=115, revealed=av.revealed_levels([rnd]))
            r.issued.append(entry)
            m[name] = av.finish_token(r, p, bsig)
    props = {pid: {"id": pid, "campaign_slug": CLUB, "deadline_height": DEADLINE,
                   "disclosure_en": (rnd2 if pid == 12 else rnd).pin_text()} for pid in (10, 11, 12)}
    return Club(rnd, rnd2, ms, rows, props)


# === attacks: pseudonymous ==========================================================================================


@case("ballot_stuffing", "attack", "pseudonymous", "a code that never donated votes yes",
      "core.governance._vote_rows: code not among confirmed donors -> no_weight")
def _stuffing() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        tx = w.vote(attacker_seed("lab-stuffer"), OPEN_P, "yes", 0)
        st, dy, dn = _status_and_gain(w, before, tx, OPEN_P)
        return st == "no_weight" and dy == dn == 0, f"status {st}, P{OPEN_P} yes +{dy} zat"
    return _with_world(go)


@case("double_vote", "attack", "pseudonymous", "one donor votes yes twice (next key level) to count twice",
      "core.governance.tally_all: one counted vote per code and proposal, the other replaced / stale_key")
def _double() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        w.chain.mine(1)  # the demo's mempool lands first, so only the attack moves the tally
        w.sync()
        before = w.snapshot()
        seed = attacker_seed("lab-double")
        w.donate(SHELTER, votekey.donor_code_for_seed(seed), "1")
        a1 = w.vote(seed, OPEN_P, "yes", 0)
        w.chain.mine(1)
        a2 = w.vote(seed, OPEN_P, "yes", 1)
        st, dy, _ = _status_and_gain(w, before, a2, OPEN_P)
        st1 = w.snapshot().vote(a1)
        return dy == ZEC and {st1, st} == {"replaced", "counted"}, f"first {st1}, second {st}, yes +{dy / ZEC:g} ZEC"
    return _with_world(go)


@case("vote_over_weight", "attack", "pseudonymous", "donate 0.1 ZEC, then send the vote memo with 10 ZEC attached",
      "core.governance.weights: weight = confirmed donation memos only, a vote tx's own amount is no weight")
def _over_weight() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        seed = attacker_seed("lab-heavy")
        code = votekey.donor_code_for_seed(seed)
        w.donate(SHELTER, code, "0.1")
        tx = w.row("in", 10 * ZEC, vote_memo(SHELTER, OPEN_P, code, "yes", 0, votekey.key_at(seed, 0)))
        st, dy, _ = _status_and_gain(w, before, tx, OPEN_P)
        return st == "counted" and dy == ZEC // 10, f"status {st}, yes +{dy / ZEC:g} ZEC (not 10)"
    return _with_world(go)


@case("vote_after_deadline", "attack", "pseudonymous", "a donor votes on a closed proposal with a valid next key",
      "core.governance.tally_all: vote mined above deadline_height -> late")
def _late_p() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        tx = w.vote(DEMO_VOTERS["dana"], CLOSED_P, "no", 4)
        st, dy, dn = _status_and_gain(w, before, tx, CLOSED_P)
        return st == "late" and dy == dn == 0, f"status {st}"
    return _with_world(go)


@case("reused_vote_key", "attack", "pseudonymous", "copy a donor's revealed vote key from the chain, flip the choice",
      "core.governance._vote_rows: level not above the code's highest revealed level -> stale_key")
def _reused_key() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        seed = DEMO_VOTERS["dana"]  # dana voted no on P2 at level 3
        tx = w.row("in", 10_000, vote_memo(SHELTER, OPEN_P, demo_voter_code("dana"), "yes", 3, votekey.key_at(seed, 3)))
        st, dy, dn = _status_and_gain(w, before, tx, OPEN_P)
        return st == "stale_key" and dy == dn == 0, f"status {st}"
    return _with_world(go)


@case("vote_on_transparent_tx", "attack", "pseudonymous",
      "a source reports a vote memo on a transparent receive (no memo exists there on chain)",
      "core.governance._vote_txs: rows whose pool is only 'transparent' carry no vote")
def _transparent_p() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        seed = attacker_seed("lab-transparent")
        code = votekey.donor_code_for_seed(seed)
        w.chain.add_tx("in", ZEC, donation_memo(SHELTER, code), mined=True, pool="orchard")
        tx = w.chain.add_tx("in", 10_000, vote_memo(SHELTER, OPEN_P, code, "yes", 0, votekey.key_at(seed, 0)),
                            mined=True, pool="transparent")
        st, dy, dn = _status_and_gain(w, before, tx, OPEN_P)
        return st == "not counted as a vote" and dy == dn == 0, f"status {st}, yes +{dy} zat"
    return _with_world(go)


@case("spend_against_vote", "attack", "pseudonymous", "the treasurer pays out under a proposal donors rejected",
      "core.audit: 'P3 spends backed by the vote' FAIL, tally flag not_approved")
def _spend_against() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        w.row("out", "2.5", spend_memo(SHELTER, "invoice 77", proposal_id=REJECTED_P))
        w.sync()
        after = w.snapshot()
        ok, detail = _audit_line(after, f"P{REJECTED_P} spends backed by the vote")
        t = after.tally(REJECTED_P)
        return not ok and "not_approved" in t.flags, f"audit FAIL ({detail}), flags {t.flags}"
    return _with_world(go)


@case("changed_proposal_text", "attack", "pseudonymous", "after the vote, the approved proposal's amount is edited x10",
      "core.audit: 'P1 text pinned on chain' FAIL (anchor sha256 != published text)")
def _changed_text() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        props = w.store.list_proposals()
        p = next(x for x in props if x.id == CLOSED_P)
        p.amount_zat *= 10
        a = redteam.audit(w.chain.list_transactions(), w.slugs, props, w.chain.tip_height())
        ok, detail = next(((ok, d) for n, ok, d in a.checks if n == f"P{CLOSED_P} text pinned on chain"),
                          (True, "(line absent)"))
        return not ok, f"audit FAIL: {detail[:60]}"
    return _with_world(go)


# === attacks: anonymous =============================================================================================


@case("anon_stuffing_no_dues", "attack", "anonymous", "a non-member asks the issuer for a voting token",
      "core.anonvote.issue: no confirmed dues before issuance closed -> refused no_dues")
def _anon_stuffing() -> tuple[bool, str]:
    c = club()
    seed = attacker_seed("lab-outsider")
    p = av.request_token(c.rnd)
    try:
        av.issue(c.rnd, round_key(), code=votekey.donor_code_for_seed(seed), level=1, key=votekey.key_at(seed, 1),
                 blinded=p.blinded, rows=c.rows, tip=115)
    except av.AnonError as e:
        return str(e) == "no_dues", f"refused: {e}"
    return False, "a token was signed"


@case("anon_double_vote", "attack", "anonymous", "a member spends the same token twice on one proposal, other choice",
      "core.anonvote.tally: nullifier already counted in an earlier block -> double_vote")
def _anon_double() -> tuple[bool, str]:
    c = club()
    c.ballot(0, 10, "yes", 130)
    tx = c.ballot(0, 10, "no", 140)
    r = c.count()
    return c.status(r, tx) == "double_vote" and c.votes(r, 10) == (1, 0, 0), \
        f"status {c.status(r, tx)}, P10 yes/no/abstain {c.votes(r, 10)}"


@case("anon_extra_tokens", "attack", "anonymous", "a member with dues for one token asks for a second one",
      "core.anonvote.issue: tokens_for(dues) already issued -> refused already_issued; "
      "check_issued flags a log with more tokens than dues")
def _anon_extra() -> tuple[bool, str]:
    c = club()
    m = c.members[0]
    p = av.request_token(c.rnd)
    try:
        av.issue(c.rnd, round_key(), code=m["code"], level=3, key=votekey.key_at(m["seed"], 3), blinded=p.blinded,
                 rows=c.rows, tip=115)
        refused = ""
    except av.AnonError as e:
        refused = str(e)
    padded = av.Round(c.rnd.id, CLUB, c.rnd.proposals, c.rnd.key, VOTES_FROM,
                      issued=c.rnd.issued + [dict(c.rnd.issued[0], level=3, blinded_sha256="0" * 64)])
    probs = [x for x in av.check_issued(padded, c.rows) if "tokens for" in x]
    return refused == "already_issued" and bool(probs), f"refused {refused}; issuer log check: {probs[0] if probs else '-'}"


@case("replay_other_proposal", "attack", "anonymous",
      "copy a member's counted P10 ballot from the chain and cast its token on P11 of the same round",
      "core.anonvote.tally: token already on chain in an earlier block of the round -> token_reused")
def _replay_prop() -> tuple[bool, str]:
    c = club()
    c.ballot(0, 10, "yes", 130)
    tx = c.ballot(0, 11, "no", 135, tag="thief")  # the token is public since block 130
    r = c.count()
    return c.status(r, tx) == "token_reused" and c.votes(r, 11) == (0, 0, 0), \
        f"status {c.status(r, tx)}, P11 yes/no/abstain {c.votes(r, 11)}"


@case("replay_other_proposal_outside_round", "attack", "anonymous",
      "a counted round-1 ballot renumbered to P12, a proposal of round 2",
      "core.anonvote.tally: proposal not in the round named by the ballot -> wrong_proposal")
def _replay_prop_out() -> tuple[bool, str]:
    c = club()
    c.ballot(1, 10, "yes", 130)
    tx = c.ballot(1, 12, "yes", 131)
    r = c.count()
    return c.status(r, tx) == "wrong_proposal" and c.votes(r, 12) == (0, 0, 0), f"status {c.status(r, tx)}"


@case("replay_other_round", "attack", "anonymous", "a valid round-1 token cast as a round-2 ballot (same key)",
      "core.anonvote.tally: RSASSA-PSS verify over 'AQ1-anon-token|slug|R2|token' fails -> bad_signature")
def _replay_round() -> tuple[bool, str]:
    c = club()
    tx = c.ballot(2, 12, "yes", 130, rnd=c.rnd2, tok=c.members[2]["token"])
    r = c.count()
    return c.status(r, tx) == "bad_signature" and c.votes(r, 12) == (0, 0, 0), f"status {c.status(r, tx)}"


@case("forged_blind_signature", "attack", "anonymous",
      "a ballot with a made-up token signed by the attacker's own RSA key, and one with random signature bytes",
      "core.anonvote.tally: RSASSA-PSS verify under the round's pinned key fails -> bad_signature")
def _forged() -> tuple[bool, str]:
    c = club()
    own = bs.generate(1024 * 2)
    fake = av.Round(1, CLUB, c.rnd.proposals, own.public, VOTES_FROM)
    p = av.request_token(fake)
    tok = av.finish_token(fake, p, bs.blind_sign(own, p.blinded))
    t1 = c.ballot(0, 10, "yes", 130, tok=tok, tag="selfsigned")
    rnd_sig = {"t": c.members[3]["token"]["t"], "s": av.b64e(hashlib.sha512(b"x").digest() * 4)}
    t2 = c.ballot(3, 10, "yes", 131, tok=rnd_sig, tag="random")
    r = c.count()
    sts = (c.status(r, t1), c.status(r, t2))
    return sts == ("bad_signature", "bad_signature") and c.votes(r, 10) == (0, 0, 0), f"statuses {sts}"


@case("ballot_after_deadline", "attack", "anonymous", "a valid token cast one block after the deadline",
      "core.anonvote.tally: block > deadline_height -> late")
def _late_a() -> tuple[bool, str]:
    c = club()
    tx = c.ballot(4, 10, "yes", DEADLINE + 1)
    r = c.count()
    return c.status(r, tx) == "late" and c.votes(r, 10) == (0, 0, 0), f"status {c.status(r, tx)}"


@case("ballot_before_window", "attack", "anonymous", "a ballot mined while tokens are still issued (links by time)",
      "core.anonvote.tally: block <= votes_from -> too_early")
def _early_a() -> tuple[bool, str]:
    c = club()
    tx = c.ballot(4, 10, "yes", VOTES_FROM)
    r = c.count()
    return c.status(r, tx) == "too_early" and c.votes(r, 10) == (0, 0, 0), f"status {c.status(r, tx)}"


@case("reused_token_same_block", "attack", "anonymous",
      "a copied token sent in the same block as the owner's ballot, other choice",
      "core.anonvote.tally: one nullifier twice in one block with different choices -> conflict (neither counts)")
def _reused_same_block() -> tuple[bool, str]:
    c = club()
    a = c.ballot(5, 10, "yes", 150)
    b = c.ballot(5, 10, "no", 150, tag="copy")
    r = c.count()
    sts = (c.status(r, a), c.status(r, b))
    return sts == ("conflict", "conflict") and c.votes(r, 10) == (0, 0, 0), f"statuses {sts}"


@case("anon_ballot_on_transparent_tx", "attack", "anonymous",
      "a source reports a ballot memo on a transparent receive",
      "core.anonvote.tally: rows whose pool is only 'transparent' carry no ballot")
def _transparent_a() -> tuple[bool, str]:
    c = club()
    tx = c.ballot(6, 10, "yes", 150, pool="transparent")
    r = c.count()
    return c.status(r, tx) == "not a ballot" and c.votes(r, 10) == (0, 0, 0), f"status {c.status(r, tx)}"


@case("anon_changed_proposal_text", "attack", "anonymous",
      "after the vote, the proposal text is edited to drop the round's key and window",
      "core.anonvote.tally(anchors, digests): pinned sha256 != text, or text lacks key and window -> not_anchored")
def _anon_changed() -> tuple[bool, str]:
    c = club()
    for i in range(6):
        c.ballot(i, 10, "yes", 130 + i)
    pinned = {pid: hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest() for pid, p in c.props.items()}
    anchors = {(CLUB, pid): d for pid, d in pinned.items()}
    c.props[10] = dict(c.props[10], disclosure_en="Anonymous vote.")
    digests = {pid: hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest() for pid, p in c.props.items()}
    r = c.count(anchors=anchors, digests=digests)
    st = next(p for p in r["rounds"][0]["proposals"] if p["id"] == 10)["status"]
    return st == "not_anchored", f"P10 status {st} (6 yes)"


@case("issuer_extra_ballots", "attack", "anonymous",
      "the issuer signs two tokens for itself off the log and votes them when every member voted",
      "core.anonvote.tally: counted ballots > logged tokens -> more_ballots_than_tokens, approval flagged")
def _issuer_extra() -> tuple[bool, str]:
    c = club(4)
    for i in range(4):
        c.ballot(i, 10, "no" if i < 3 else "yes", 130 + i)
    for j in range(3):
        p = av.request_token(c.rnd)
        tok = av.finish_token(c.rnd, p, bs.blind_sign(round_key(), p.blinded))
        c.ballot(0, 10, "yes", 140 + j, tok=tok, tag=f"issuer{j}")
    r = c.count()
    rr = r["rounds"][0]
    st = next(p for p in rr["proposals"] if p["id"] == 10)["status"]
    return "more_ballots_than_tokens" in rr["flags"] and st == "flagged", \
        f"flags {rr['flags']}, P10 status {st} (limit: caught only above the logged token count)"


# === attacks: published tally =======================================================================================


def _retally():
    from . import retally
    return retally


@case("tampered_tally_club", "attack", "published tally",
      "the page's published yes weight of the club vote (docs/club/live.json) is raised by 1 zat",
      "tools/retally.compare: recount from the export != published -> FAIL line")
def _tampered_club() -> tuple[bool, str]:
    rt = _retally()
    load = lambda f: json.loads(f.read_text(encoding="utf-8"))  # noqa: E731
    mine = rt.recount(load(rt.EXPORT), load(rt.FUND))
    pub = copy.deepcopy(load(rt.PUBLISHED))
    pub["proposals"][0]["yes_zat"] += 1
    bad = [(n, d) for n, ok, d in rt.compare(mine, pub) if not ok]
    return bool(bad) and bad[0][0].endswith("yes_zat"), f"FAIL {bad[0][0]}: {bad[0][1]}" if bad else "all PASS"


@case("tampered_tally_anon", "attack", "published tally",
      "the anonymous round's published count (docs/club/anon.json) gets one more yes",
      "tools/retally.anon_compare: recount with RFC 8017 PSS written again != published -> FAIL line")
def _tampered_anon() -> tuple[bool, str]:
    rt = _retally()
    load = lambda f: json.loads(f.read_text(encoding="utf-8"))  # noqa: E731
    mine = rt.anon_recount(load(rt.ANON_EXPORT), load(rt.ANON_FUND))
    pub = copy.deepcopy(load(rt.ANON_PUBLISHED))
    pub["rounds"][0]["proposals"][0]["yes"] += 1
    bad = [(n, d) for n, ok, d in rt.anon_compare(mine, pub) if not ok]
    return bool(bad) and bad[0][0].endswith(" yes"), f"FAIL {bad[0][0]}: {bad[0][1]}" if bad else "all PASS"


# === honest cases ===================================================================================================


@case("honest_donor_vote", "honest", "pseudonymous", "a donor gives 2 ZEC and votes yes with key level 0",
      "counted with the donation's weight")
def _h_vote() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        seed = attacker_seed("lab-honest")
        w.donate(SHELTER, votekey.donor_code_for_seed(seed), "2")
        tx = w.vote(seed, OPEN_P, "yes", 0)
        st, dy, _ = _status_and_gain(w, before, tx, OPEN_P)
        return st == "counted" and dy == 2 * ZEC and redteam.agree(w, w.snapshot()) is None, \
            f"status {st}, yes +{dy / ZEC:g} ZEC, app = audit"
    return _with_world(go)


@case("honest_payout", "honest", "pseudonymous", "the fund's approved, paid P1 and its pinned text",
      "core.audit: 'P1 spends backed by the vote' and 'P1 text pinned on chain' PASS")
def _h_payout() -> tuple[bool, str]:
    def go(w: World, before: redteam.Snapshot) -> tuple[bool, str]:
        ok1, d1 = _audit_line(before, f"P{CLOSED_P} spends backed by the vote")
        ok2, _ = _audit_line(before, f"P{CLOSED_P} text pinned on chain")
        return ok1 and ok2 and before.tally(CLOSED_P).status == "approved", f"PASS ({d1}), text pinned"
    return _with_world(go)


@case("honest_anon_round", "honest", "anonymous", "nine members vote once each inside the window",
      "every ballot counted, no flags")
def _h_anon() -> tuple[bool, str]:
    c = club()
    txs = [c.ballot(i, 10, "yes" if i < 6 else "no", 130 + i) for i in range(9)]
    r = c.count()
    ok = all(c.status(r, t) == "counted" for t in txs) and c.votes(r, 10) == (6, 3, 0) and not r["rounds"][0]["flags"]
    return ok, f"9 counted, P10 {c.votes(r, 10)}"


@case("honest_two_proposals_one_block", "honest", "anonymous",
      "a member votes on both proposals of the round in one block (one token, two nullifiers)",
      "both counted")
def _h_two() -> tuple[bool, str]:
    c = club()
    a, b = c.ballot(7, 10, "yes", 150), c.ballot(7, 11, "no", 150)
    r = c.count()
    sts = (c.status(r, a), c.status(r, b))
    return sts == ("counted", "counted"), f"statuses {sts}"


@case("honest_published_tallies", "honest", "published tally",
      "the committed club and anonymous pages against the separate recount", "tools/retally: every line PASS")
def _h_pub() -> tuple[bool, str]:
    rt = _retally()
    a, b = rt.run(), rt.anon_run()
    return a["ok"] and b["ok"], f"club {a['passed']}/{a['checks']}, anon {b['passed']}/{b['checks']}"


# --- running ---------------------------------------------------------------------------------------------------------


def run_one(c: Case) -> dict[str, Any]:
    try:
        ok, observed = c.run()
    except Exception as e:  # an attack that crashes the counter is not caught
        ok, observed = False, f"error: {type(e).__name__}: {e}"
    return {"key": c.key, "kind": c.kind, "mode": c.mode, "what": c.what, "check": c.check, "ok": ok,
            "observed": observed}


def run_all(cases: list[Case] | None = None) -> list[dict[str, Any]]:
    return [run_one(c) for c in (CASES if cases is None else cases)]


def render(results: list[dict[str, Any]]) -> str:
    lines = []
    atk = [r for r in results if r["kind"] == "attack"]
    hon = [r for r in results if r["kind"] == "honest"]
    lines.append(f"Vote attack lab: {len(atk)} attacks, {len(hon)} honest cases, real counting code\n")
    for i, r in enumerate(atk, 1):
        lines.append(f"{i:>2}. {'CAUGHT' if r['ok'] else 'MISSED'}  {r['key']}  [{r['mode']}]")
        lines.append(f"     attack: {r['what']}")
        lines.append(f"     check:  {r['check']}")
        lines.append(f"     result: {r['observed']}")
    lines.append("")
    for i, r in enumerate(hon, 1):
        lines.append(f"H{i}. {'PASS' if r['ok'] else 'FAIL'}  {r['key']}  [{r['mode']}]: {r['what']} -> {r['observed']}")
    caught, passed = sum(r["ok"] for r in atk), sum(r["ok"] for r in hon)
    lines.append("")
    lines.append(f"{caught} of {len(atk)} attacks caught, {passed} of {len(hon)} honest cases pass")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools vote-attacks", description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    results = run_all()
    if a.json:
        print(json.dumps({"attacks": sum(r["kind"] == "attack" for r in results),
                          "caught": sum(r["ok"] for r in results if r["kind"] == "attack"),
                          "honest": sum(r["kind"] == "honest" for r in results),
                          "honest_pass": sum(r["ok"] for r in results if r["kind"] == "honest"),
                          "results": results}, ensure_ascii=False, indent=1))
    else:
        print(render(results), end="")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
