"""Reviewer draw from a future block hash, and sealed reviewer opinions (commit, then reveal).

Optional campaign rule ``review_draw`` (:class:`core.governance.ReviewDrawRule`); docs/REVIEW_DRAW.md.

**Draw.** A proposal is pinned at block H (its first anchor ``AQ1|slug|PROP|P<id>|...``). Its reviewers are ``k``
codes of the rule's committee, drawn from the hash of block H + ``delay``: a block nobody knows when the proposal
is pinned. Codes in the proposal's ``conflicted_codes`` or ``recipient_codes`` are removed before the draw, so they
can never be drawn. Each remaining code gets the score ``sha256("ashyq-qor/review-draw/1|<block hash>|<slug>|P<id>|
<code>")``; the ``k`` lowest scores are drawn (:func:`draw_reviewers`, a pure function: anyone recomputes it from
the block hash, which every node and explorer shows).

**Opinions.** A reviewer is a code with a vote-key chain (core/votekey.py), so only its owner can speak for it.
Memos to the fund (incoming, read with the viewing key), all fields plain ASCII:

    AQ1|<slug>|REVIEW|P<id>|<code>|<approve|veto>|<level>.<key>           an opinion, in the open
    AQ1|<slug>|RCOMMIT|P<id>|<code>|<sha256 hex>|<level>.<key>             sealed: the commitment
    AQ1|<slug>|RREVEAL|P<id>|<code>|<approve|veto>|<salt>|<level>.<key>   sealed: the opening

The commitment is ``sha256("AQ1-RC|<slug>|P<id>|<code>|<opinion>|<salt>")`` (:func:`commitment`), the salt 16 to
64 characters of ``[0-9A-Za-z]``. Binding slug, proposal and code stops a reviewer from copying another's
commitment and opening it with the other's salt. Key rules as for votes: per code, a key's level must be above
every level the code revealed in earlier blocks (votes and delegations included); in one block only the code's
highest level can count, and if it appears in memos with different content none counts.

Older readers (core.memo) read these memos as ``foreign``: they give no weight and are no vote.

**Commit, then reveal** (``commit_blocks`` > 0). Commits count in blocks D+1 .. D+commit_blocks (D = H + delay).
The commit phase ends at the block where the last drawn reviewer committed, or at D+commit_blocks if one never
did. A reveal must be mined after that block and at most ``reveal_blocks`` later, and must open its own code's
commitment. A plain REVIEW memo does not count under this rule. Order inside one block is not visible with a
viewing key, so a reveal in the block that ends the commit phase is early.

Statuses of a memo. Counted: ``counted`` (REVIEW), ``committed``, ``revealed``. Flagged (an authenticated committee
member broke the rule; the audit line fails): ``not_drawn``, ``conflicted``, ``before_draw``, ``not_pinned``,
``late``, ``unsealed``, ``commit_late``, ``reveal_early``, ``reveal_late``, ``reveal_mismatch``,
``reveal_without_commit``. Ignored (anyone can send a memo; these never fail the audit): ``not_committee``,
``bad_key``, ``stale_key``, ``pending``, ``replaced``, ``duplicate``, ``other_mode``.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Iterable

from . import votekey
from .ballot import parse_commit_memo
from .governance import REVIEW_COMMIT_REVEAL, ReviewDrawRule, anchors, conflicted_codes, recipient_codes
from .memo import (CROCKFORD, MEMO_MAX_BYTES, PREFIX, SEP, SLUG_RE, MemoError, memo_to_text, normalize_donor_code,
                   normalize_vote_key, parse_dispute_memo, parse_memo, parse_proposal_id, validate_slug)
from .models import LedgerTx, Proposal

DRAW_TAG = "ashyq-qor/review-draw/1"
COMMIT_TAG = "AQ1-RC"
REVIEW_MARK, COMMIT_MARK, REVEAL_MARK = "REVIEW", "RCOMMIT", "RREVEAL"
OPINIONS = ("approve", "veto")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SALT = re.compile(r"^[0-9A-Za-z]{16,64}$")
_KEY = re.compile(rf"^([0-9]{{1,3}})\.([{CROCKFORD}]{{16}})$")
_ASCII_WS = " \t"

COUNTED = ("counted", "committed", "revealed")
DRAW_FLAGS = ("not_drawn", "conflicted", "before_draw", "not_pinned", "late")
SEAL_FLAGS = ("unsealed", "commit_late", "reveal_early", "reveal_late", "reveal_mismatch", "reveal_without_commit")
IGNORED = ("not_committee", "bad_key", "stale_key", "pending", "replaced", "duplicate", "other_mode")
WHY = {
    "not_drawn": "a committee member who was not drawn for this proposal",
    "conflicted": "a committee member declared conflicted (or the recipient): never drawn",
    "before_draw": "mined at or before the draw block: the reviewers were not known yet",
    "not_pinned": "the proposal is not pinned on chain, so it has no draw",
    "late": "mined after the proposal's deadline",
    "unsealed": "an open opinion where the campaign asks for commit, then reveal",
    "commit_late": "committed after the commit phase",
    "reveal_early": "revealed before the commit phase ended",
    "reveal_late": "revealed after the reveal window",
    "reveal_mismatch": "the reveal does not open this code's commitment",
    "reveal_without_commit": "no commitment of this code to open",
}


# --- the draw ---------------------------------------------------------------------------------------------------


def check_block_hash(h: Any) -> str:
    """A block hash as nodes print it (``getblockhash``): 64 hex characters, returned in lower case."""
    s = str(h).strip().lower() if isinstance(h, str) else ""
    if not _HEX64.match(s):
        raise ValueError("a block hash must be 64 hex characters")
    return s


def draw_score(block_hash: str, slug: str, proposal_id: int, code: str) -> str:
    return hashlib.sha256(f"{DRAW_TAG}|{check_block_hash(block_hash)}|{slug}|P{int(proposal_id)}|{code}"
                          .encode("ascii")).hexdigest()


def draw_reviewers(block_hash: str, slug: str, proposal_id: int, committee: Iterable[str], k: int,
                   excluded: Iterable[str] = ()) -> list[str]:
    """The ``k`` codes of ``committee`` minus ``excluded`` with the lowest :func:`draw_score`, lowest first.

    Fewer than ``k`` when fewer remain. A code in ``excluded`` is removed before scoring, so it is never drawn,
    whatever the hash."""
    out = sorted(set(committee) - set(excluded))
    return sorted(out, key=lambda c: (draw_score(block_hash, slug, proposal_id, c), c))[:max(0, int(k))]


def commitment(slug: str, proposal_id: int, code: str, opinion: str, salt: str) -> str:
    """sha256 hex of ``AQ1-RC|<slug>|P<id>|<code>|<opinion>|<salt>`` (opinion ``approve`` or ``veto``)."""
    if opinion not in OPINIONS or not _SALT.match(salt or ""):
        raise MemoError("opinion must be approve or veto, salt 16-64 characters of 0-9 A-Z a-z")
    return hashlib.sha256(f"{COMMIT_TAG}|{slug}|P{int(proposal_id)}|{code}|{opinion}|{salt}".encode("ascii")).hexdigest()


# --- memos ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReviewMemo:
    kind: str  # review | commit | reveal
    campaign_slug: str
    proposal_id: int
    code: str
    level: int
    key: str
    opinion: str | None = None
    digest: str | None = None  # commit
    salt: str | None = None  # reveal

    def content(self) -> tuple:
        return (self.kind, self.campaign_slug, self.proposal_id, self.opinion, self.digest, self.salt)


def _key_field(level: int, key: str) -> str:
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 999:
        raise MemoError("vote key level must be 0..999")
    return f"{level}.{normalize_vote_key(key)}"


def _head(slug: str, mark: str, pid: int, code: str) -> list[str]:
    return [PREFIX, validate_slug(slug), mark, f"P{parse_proposal_id(pid)}", normalize_donor_code(code)]


def review_memo(slug: str, proposal_id: int, code: str, opinion: str, level: int, key: str) -> str:
    if opinion not in OPINIONS:
        raise MemoError("opinion must be approve or veto")
    return SEP.join(_head(slug, REVIEW_MARK, proposal_id, code) + [opinion, _key_field(level, key)])


def commit_memo(slug: str, proposal_id: int, code: str, digest: str, level: int, key: str) -> str:
    d = str(digest).strip().lower()
    if not _HEX64.match(d):
        raise MemoError("commitment must be 64 hex characters (sha256)")
    return SEP.join(_head(slug, COMMIT_MARK, proposal_id, code) + [d, _key_field(level, key)])


def reveal_memo(slug: str, proposal_id: int, code: str, opinion: str, salt: str, level: int, key: str) -> str:
    commitment(slug, parse_proposal_id(proposal_id), normalize_donor_code(code), opinion, salt)  # validates
    return SEP.join(_head(slug, REVEAL_MARK, proposal_id, code) + [opinion, salt, _key_field(level, key)])


def parse_review_memo(memo: str | bytes | None) -> ReviewMemo | None:
    """A REVIEW, RCOMMIT or RREVEAL memo, or None for anything else (never raises)."""
    try:
        raw = memo_to_text(memo).strip()
    except Exception:  # pragma: no cover - memo_to_text is total
        return None
    if not raw or len(raw.encode("utf-8", "surrogatepass")) > MEMO_MAX_BYTES or not raw.isascii():
        return None
    f = [x.strip(_ASCII_WS) for x in raw.split(SEP)]
    if len(f) < 4 or f[0].upper() != PREFIX or not SLUG_RE.match(f[1].lower()):
        return None
    slug, mark, rest = f[1].lower(), f[2].upper(), f[3:]
    want = {REVIEW_MARK: 4, COMMIT_MARK: 4, REVEAL_MARK: 5}.get(mark)
    if want is None or len(rest) != want:
        return None
    try:
        pid = parse_proposal_id(rest[0])
        code = normalize_donor_code(rest[1])
        m = _KEY.match(rest[-1].upper())
        if not m:
            return None
        level, key = int(m.group(1)), m.group(2)
        if mark == COMMIT_MARK:
            d = rest[2].lower()
            if not _HEX64.match(d):
                return None
            return ReviewMemo("commit", slug, pid, code, level, key, digest=d)
        opinion = rest[2].lower()
        if opinion not in OPINIONS:
            return None
        if mark == REVIEW_MARK:
            return ReviewMemo("review", slug, pid, code, level, key, opinion=opinion)
        if not _SALT.match(rest[3]):
            return None
        return ReviewMemo("reveal", slug, pid, code, level, key, opinion=opinion, salt=rest[3])
    except MemoError:
        return None


# --- judging ----------------------------------------------------------------------------------------------------


def _confirmed(t: LedgerTx) -> bool:
    return t.block_height is not None and t.confirmations > 0


def _order(t: LedgerTx) -> tuple[int, str]:
    return (t.block_height if t.block_height is not None else 1 << 62, t.txid)


def _key_rules(ledger: list[LedgerTx], codes: frozenset[str]) -> dict[str, str]:
    """txid -> "" (passed the key rules) | "bad_key" | "stale_key" | "pending", for review memos of ``codes``.

    Votes and DELEG memos of the same codes take part: one key chain per code, whatever the memo says."""
    items: list[tuple[LedgerTx, str, int, str, tuple, bool]] = []  # tx, code, level, key, content, is_review
    for t in ledger:
        if t.direction != "in":
            continue
        rm = parse_review_memo(t.memo_raw)
        if rm is not None:
            if rm.code in codes:
                items.append((t, rm.code, rm.level, rm.key, rm.content(), True))
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind == "foreign" and pm.campaign_slug is not None:  # DISPUTE / RESOLVE / VCOMMIT: keys of the same chain
            pm = parse_dispute_memo(t.memo_raw) or parse_commit_memo(t.memo_raw) or pm
        if pm.kind in ("vote", "deleg", "dispute", "resolve", "vcommit") and pm.donor_code in codes:
            items.append((t, pm.donor_code, pm.vote_level, pm.vote_key,
                          (pm.kind, pm.campaign_slug, pm.proposal_id, pm.choice, pm.delegate_code, pm.text), False))
    items.sort(key=lambda x: _order(x[0]))
    out: dict[str, str] = {}
    blocks: dict[int, dict[str, list]] = {}
    for it in items:
        t, code, level, key = it[0], it[1], it[2], it[3]
        if not _confirmed(t):
            st = "pending"
        elif not votekey.verify(key, level, code):
            st = "bad_key"
        else:
            st = ""
            blocks.setdefault(t.block_height, {}).setdefault(code, []).append(it)
        if it[5]:
            out[t.txid] = st
    top: dict[str, int] = {}
    for h in sorted(blocks):
        for code, its in blocks[h].items():
            best = max(it[2] for it in its)
            stale = best <= top.get(code, -1)
            top[code] = max(best, top.get(code, -1))
            tops = sorted((it for it in its if it[2] == best), key=lambda it: it[0].txid)
            one = len({it[4] for it in tops}) == 1
            for it in its:
                if it[5] and (stale or not (one and it is tops[0])):
                    out[it[0].txid] = "stale_key"
    return out


def review_all(proposals: Iterable[Proposal], ledger: Iterable[LedgerTx], as_of: int,
               rules: dict[str, ReviewDrawRule], block_hashes: dict[int, str] | None = None) -> dict[int, dict[str, Any]]:
    """``{proposal_id: review}`` for the proposals of campaigns with a ``review_draw`` rule (others: absent).

    ``ledger``: rows as the audit sees them at ``as_of`` (``core.audit.at_height``); ``block_hashes``:
    ``{height: hash}`` from the export or the auditor's node."""
    props = [p for p in proposals if p.campaign_slug in (rules or {})]
    if not props:
        return {}
    ledger = list(ledger)
    hashes = {int(h): check_block_hash(v) for h, v in (block_hashes or {}).items()}
    pinned = anchors(ledger)
    codes = frozenset(c for r in rules.values() for c in r.committee)
    keys = _key_rules(ledger, codes)
    memos: dict[tuple[str, int], list[tuple[LedgerTx, ReviewMemo]]] = {}
    for t in sorted(ledger, key=_order):
        if t.direction == "in":
            rm = parse_review_memo(t.memo_raw)
            if rm is not None:
                memos.setdefault((rm.campaign_slug, rm.proposal_id), []).append((t, rm))
    return {p.id: _review_one(p, rules[p.campaign_slug], pinned.get((p.campaign_slug, p.id), []), hashes,
                              memos.get((p.campaign_slug, p.id), []), keys, as_of)
            for p in sorted(props, key=lambda p: p.id)}


def _review_one(p: Proposal, rule: ReviewDrawRule, found: list[dict[str, Any]], hashes: dict[int, str],
                memos: list[tuple[LedgerTx, ReviewMemo]], keys: dict[str, str], as_of: int) -> dict[str, Any]:
    excluded = sorted((conflicted_codes(p) | recipient_codes(p)) & set(rule.committee))
    r: dict[str, Any] = {"rule": rule.to_dict(), "pinned_height": None, "draw_height": None, "block_hash": None,
                         "status": "not_pinned", "excluded": excluded,
                         "eligible": len(set(rule.committee) - set(excluded)), "drawn": [], "opinions": [],
                         "approve": 0, "veto": 0, "flags": []}
    if found:
        h = found[0]["block_height"]
        dh = h + rule.delay
        r.update(pinned_height=h, draw_height=dh)
        if as_of < dh:
            r["status"] = "pending"
        elif dh not in hashes:
            r["status"] = "no_block_hash"
        else:
            r.update(status="drawn", block_hash=hashes[dh],
                     drawn=draw_reviewers(hashes[dh], p.campaign_slug, p.id, rule.committee, rule.k, excluded))
    if rule.commit_reveal and r["draw_height"] is not None:
        r["commit_until"] = r["draw_height"] + rule.commit_blocks
    drawn, dh = set(r["drawn"]), r["draw_height"]
    rows: list[dict[str, Any]] = []
    for t, rm in memos:
        row = {"txid": t.txid, "block_height": t.block_height, "code": rm.code, "kind": rm.kind,
               "opinion": rm.opinion, "status": ""}
        rows.append(row)
        if rm.code not in rule.committee:
            row["status"] = "not_committee"
        elif keys.get(t.txid):
            row["status"] = keys[t.txid]
        elif rm.code in excluded:
            row["status"] = "conflicted"
        elif dh is None:
            row["status"] = "not_pinned"
        elif t.block_height <= dh:
            row["status"] = "before_draw"
        elif r["status"] != "drawn":
            row["status"] = "pending"  # the hash is unknown here: not judged (the audit line says why)
        elif rm.code not in drawn:
            row["status"] = "not_drawn"
        elif not rule.commit_reveal:
            if rm.kind != "review":
                row["status"] = "other_mode"
            elif t.block_height > p.deadline_height:
                row["status"] = "late"
    if rule.commit_reveal:
        _seal_phase(p, rule, r, [x for x in rows if x["status"] == ""], {t.txid: rm for t, rm in memos}, as_of)
    else:
        last: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row["status"] == "":
                if row["code"] in last:
                    last[row["code"]]["status"] = "replaced"
                row["status"] = "counted"
                last[row["code"]] = row
    for row in rows:
        if row["status"] in ("counted", "revealed"):
            r[row["opinion"]] += 1
        if row["status"] in DRAW_FLAGS + SEAL_FLAGS and row["status"] not in r["flags"]:
            r["flags"].append(row["status"])
    r["opinions"] = rows
    return r


def _seal_phase(p: Proposal, rule: ReviewDrawRule, r: dict[str, Any], rows: list[dict[str, Any]],
                by_txid: dict[str, ReviewMemo], as_of: int) -> None:
    """Commit, then reveal, over the rows of drawn reviewers that passed the draw checks (chain order)."""
    until = r["commit_until"]
    commits: dict[str, tuple[dict[str, Any], ReviewMemo]] = {}
    for row in rows:
        rm = by_txid[row["txid"]]
        if rm.kind == "review":
            row["status"] = "unsealed"
        elif rm.kind == "commit":
            if row["block_height"] > until:
                row["status"] = "commit_late"
            elif rm.code in commits:
                row["status"] = "duplicate"  # the first commitment of a code binds it
            else:
                row["status"] = "committed"
                commits[rm.code] = (row, rm)
    everyone = set(r["drawn"]) <= set(commits)
    end = max(c[0]["block_height"] for c in commits.values()) if everyone and commits else until
    r["commit_end"], r["reveal_until"] = end, end + rule.reveal_blocks
    opened: set[str] = set()
    for row in rows:
        rm = by_txid[row["txid"]]
        if rm.kind != "reveal":
            continue
        c = commits.get(rm.code)
        if c is None:
            row["status"] = "reveal_without_commit"
        elif row["block_height"] <= end:
            row["status"] = "reveal_early"
        elif row["block_height"] > r["reveal_until"]:
            row["status"] = "reveal_late"
        elif commitment(p.campaign_slug, p.id, rm.code, rm.opinion, rm.salt) != c[1].digest:
            row["status"] = "reveal_mismatch"
        elif rm.code in opened:
            row["status"] = "duplicate"
        else:
            row["status"] = "revealed"
            opened.add(rm.code)
    # a commitment never opened is listed, not failed: the reviewer kept quiet (docs/REVIEW_DRAW.md, limits)
    if as_of > r["reveal_until"]:
        r["not_revealed"] = sorted(set(commits) - opened)


# --- audit lines --------------------------------------------------------------------------------------------------


def check_lines(pid: int, rv: dict[str, Any]) -> list[tuple[str, bool, str]]:
    """The audit's PASS/FAIL lines for one proposal under ``review_draw`` (same in core.audit and tools/quarterly)."""
    out = []
    st = rv["status"]
    if st == "drawn":
        out.append((f"P{pid} reviewers drawn from block hash", True,
                    f"block {rv['draw_height']} {rv['block_hash'][:16]}...: {', '.join(rv['drawn']) or 'nobody'} "
                    f"({len(rv['drawn'])} of {rv['eligible']} eligible, {len(rv['excluded'])} excluded)"))
    elif st == "pending":
        out.append((f"P{pid} reviewers drawn from block hash", True,
                    f"draw block {rv['draw_height']} not mined yet: nobody is drawn"))
    elif st == "no_block_hash":
        out.append((f"P{pid} reviewers drawn from block hash", False,
                    f"the hash of block {rv['draw_height']} is not in the data: cannot recompute the draw"))
    else:
        out.append((f"P{pid} reviewers drawn from block hash", True, "WARNING not pinned on chain: no draw"))
    bad = [f"{o['txid'][:12]} ({o['status']})" for o in rv["opinions"] if o["status"] in DRAW_FLAGS]
    ign = sum(o["status"] in IGNORED for o in rv["opinions"])
    out.append((f"P{pid} review opinions only from drawn reviewers", not bad,
                ("flagged " + ",".join(bad)) if bad else
                f"approve {rv['approve']} veto {rv['veto']}" + (f", {ign} memos ignored" if ign else "")))
    if REVIEW_COMMIT_REVEAL in rv["rule"]:
        bad = [f"{o['txid'][:12]} ({o['status']})" for o in rv["opinions"] if o["status"] in SEAL_FLAGS]
        com = sum(o["status"] == "committed" for o in rv["opinions"])
        rev = sum(o["status"] == "revealed" for o in rv["opinions"])
        out.append((f"P{pid} sealed opinions revealed after the commit phase", not bad,
                    ("flagged " + ",".join(bad)) if bad else
                    f"{com} committed, {rev} revealed" + (f", commit phase ended at {rv['commit_end']}"
                                                          if rv.get("commit_end") is not None else "")))
    return out



# --- block hashes for the export ----------------------------------------------------------------------------------


def draw_heights(proposals: Iterable[Proposal], ledger: Iterable[LedgerTx], as_of: int,
                 rules: dict[str, ReviewDrawRule]) -> list[int]:
    """Heights whose hash the draws at ``as_of`` need (anchored proposals of rule campaigns, block mined)."""
    pinned = anchors(ledger)
    out = set()
    for p in proposals:
        rule = (rules or {}).get(p.campaign_slug)
        found = pinned.get((p.campaign_slug, p.id))
        if rule is not None and found and found[0]["block_height"] + rule.delay <= as_of:
            out.add(found[0]["block_height"] + rule.delay)
    return sorted(out)


def fetch_block_hashes(chain: Any, heights: Iterable[int]) -> dict[int, str]:
    """``{height: hash}`` from the chain adapter: ``block_hashes()`` of an export, or the node's ``getblockhash``.
    Heights it cannot answer are left out (the audit line then fails and says which block is missing)."""
    heights = list(heights)
    have = chain.block_hashes() if hasattr(chain, "block_hashes") else {}
    out = {h: have[h] for h in heights if h in have}
    rpc = getattr(chain, "rpc", None)
    for h in heights:
        if h not in out and rpc is not None:
            try:
                out[h] = check_block_hash(rpc.call("getblockhash", h))
            except Exception:  # noqa: BLE001 - a node that cannot answer: the hash stays missing
                pass
    return out
