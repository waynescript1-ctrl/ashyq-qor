"""Anonymous club vote: blind-signed voting tokens (RSABSSA, RFC 9474) spent in shielded memos.

The club keeps both modes. Pseudonymous (core/governance.py): a vote memo names the member's donor code.
Anonymous (this file): the member proves the right to vote once, to the issuer, and gets a token the issuer
signed without seeing it; the ballot memo carries only the token and its signature, so nobody, the issuer
included, can tell which member cast it.

A round (key ``anon_rounds`` of the fund file):

    {"id": 1, "campaign_slug": "klub-anon", "proposals": [10], "key": {variant, n, e}, "key_id": sha256,
     "votes_from": H, "unit_zat": 100000, "max_tokens": 1, "issued": [log entries]}

1. The issuer makes an RSA key (``blindsig.generate``) and publishes the round. Each proposal of the round
   names ``key_id`` and ``votes_from`` in its text (``disclosure_en``), and that text is pinned on chain by
   the usual anchor memo ``AQ1|slug|PROP|P<id>|<sha256>``: the key and the window cannot change later.
2. Issuance, below height ``votes_from`` (off chain): the member sends its donor code, a vote key of its
   chain (``core.votekey``, the same proof as a pseudonymous vote) and ``blinded = Blind(pk, prefix||msg)``,
   ``msg = "AQ1-anon-token|<slug>|R<id>|" + token`` with 32 random bytes ``token``. The issuer checks the
   key and the code's confirmed dues to the campaign, signs ``blinded`` (``tokens_for(dues)`` times at most:
   one member one vote with equal dues; one token per ``unit_zat`` of dues if ``max_tokens`` > 1) and logs
   ``{code, level, key, blinded_sha256, tokens}``. The log is public: every entry can be checked against
   the chain (the key opens the code, the code paid dues).
3. Ballot, mined in (votes_from, deadline]: ``AQ1|slug|AVOTE|R<id>|P<pid>|<choice>|<b64url prefix+token>|
   <b64url signature>`` (at most 512 bytes with a 2048-bit key), paid to the fund from any wallet.
4. Count: a ballot counts if its signature verifies under the round key over the prepared message, it is
   in the window, and its nullifier ``sha256("AQ1-anon-null|slug|R<id>|P<pid>|" + token)`` was not used in
   an earlier block. Same nullifier in the same block with different choices: none counts (``conflict``).
   Counted ballots above the logged token count make the round ``more_ballots_than_tokens``.

   A token is public once a ballot carrying it is on chain. In a round with several proposals its ballots on
   the other proposals therefore count only in the block of its first counted ballot; a later one is
   ``token_reused`` (anyone who reads the chain could have copied the token to a proposal its owner had not
   voted on yet). A member votes on all proposals of a round in one block.
   Rows whose pool is only "transparent" carry no ballot: a transparent output has no memo on chain.

Statuses of a ballot: counted, double_vote, conflict, token_reused, bad_signature, too_early, late, unknown_round,
wrong_proposal, malformed. A rejected ballot does not use its nullifier up.

Against linking by time: ballots before ``votes_from`` are rejected (``too_early``), so every token was
issued before any ballot can count, and ``send_height`` picks a uniformly random height in the window
for each voter (``tools/anonvote.py`` uses it). What this does not hide: see docs/ANON_VOTE.md.
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import secrets
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import blindsig as bs
from . import votekey
from .memo import MEMO_MAX_BYTES, parse_memo
from .models import pool_is_transparent

MARK = "AVOTE"
TOKEN_LEN = 32
CHOICES = ("yes", "no", "abstain")
STATUSES = ("counted", "double_vote", "conflict", "token_reused", "bad_signature", "too_early", "late",
            "unknown_round", "wrong_proposal", "malformed")
_B64 = re.compile(r"^[A-Za-z0-9_-]+$")


class AnonError(ValueError):
    pass


def b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def b64d(s: str) -> bytes:
    if not _B64.match(s or ""):
        raise AnonError("not base64url")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def token_message(slug: str, round_id: int, token: bytes) -> bytes:
    return f"AQ1-anon-token|{slug}|R{round_id}|".encode("ascii") + token


def nullifier(slug: str, round_id: int, pid: int, token: bytes) -> str:
    return hashlib.sha256(f"AQ1-anon-null|{slug}|R{round_id}|P{pid}|".encode("ascii") + token).hexdigest()


def tokens_for(dues_zat: int, unit_zat: int, max_tokens: int = 1) -> int:
    """Tokens a member may get: one per ``unit_zat`` of dues, at most ``max_tokens``."""
    if unit_zat <= 0 or dues_zat < unit_zat:
        return 0
    return min(max_tokens, dues_zat // unit_zat)


@dataclass
class Round:
    id: int
    campaign_slug: str
    proposals: list[int]
    key: bs.PublicKey
    votes_from: int
    unit_zat: int = 100_000
    max_tokens: int = 1
    issued: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Round":
        key = bs.PublicKey.from_dict(d["key"])
        if d.get("key_id") and d["key_id"] != key.key_id():
            raise AnonError("key_id does not match the key")
        return cls(int(d["id"]), str(d["campaign_slug"]), [int(x) for x in d["proposals"]], key,
                   int(d["votes_from"]), int(d.get("unit_zat", 100_000)), int(d.get("max_tokens", 1)),
                   list(d.get("issued") or []))

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "campaign_slug": self.campaign_slug, "proposals": self.proposals,
                "key": self.key.to_dict(), "key_id": self.key.key_id(), "votes_from": self.votes_from,
                "unit_zat": self.unit_zat, "max_tokens": self.max_tokens, "issued": self.issued}

    def pin_text(self) -> str:
        """The sentence each proposal of the round carries in ``disclosure_en`` (pinned by its anchor)."""
        return (f"Anonymous vote, round R{self.id}: tokens blind-signed by RSABSSA key sha256 {self.key.key_id()}; "
                f"ballots count from height {self.votes_from + 1} to the deadline.")

    def tokens_issued(self) -> int:
        return sum(int(e.get("tokens", 1)) for e in self.issued)


def issued_digest(log: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(log, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# --- the member's side -----------------------------------------------------------------------------

@dataclass
class Pending:
    """What a member keeps between the request and the issuer's answer (never sent anywhere)."""
    token: bytes
    input_msg: bytes
    inv: int
    blinded: bytes


def request_token(rnd: Round, token: bytes | None = None) -> Pending:
    token = secrets.token_bytes(TOKEN_LEN) if token is None else token
    if len(token) != TOKEN_LEN:
        raise AnonError("token must be 32 bytes")
    input_msg = bs.prepare(token_message(rnd.campaign_slug, rnd.id, token))
    blinded, inv = bs.blind(rnd.key, input_msg)
    return Pending(token, input_msg, inv, blinded)


def finish_token(rnd: Round, p: Pending, blind_sig: bytes) -> dict[str, str]:
    """The member's voting token: {"t": b64url(prefix + token), "s": b64url(signature)}."""
    sig = bs.finalize(rnd.key, p.input_msg, blind_sig, p.inv)
    return {"t": b64e(p.input_msg[:bs.PREFIX_LEN] + p.token), "s": b64e(sig)}


def ballot_memo(rnd: Round, pid: int, choice: str, tok: dict[str, str]) -> str:
    if choice not in CHOICES:
        raise AnonError(f"choice must be one of {CHOICES}")
    memo = "|".join(("AQ1", rnd.campaign_slug, MARK, f"R{rnd.id}", f"P{pid}", choice, tok["t"], tok["s"]))
    if len(memo.encode()) > MEMO_MAX_BYTES:
        raise AnonError(f"ballot memo is {len(memo.encode())} bytes, over {MEMO_MAX_BYTES}")
    return memo


def send_height(votes_from: int, deadline: int, rng: random.Random | None = None, margin: int = 3) -> int:
    """A uniformly random height in (votes_from, deadline - margin] for a voter to send at: ballots then arrive
    spread over the window, not in the order the tokens were issued."""
    lo, hi = votes_from + 1, max(votes_from + 1, deadline - margin)
    return (rng or random.SystemRandom()).randint(lo, hi)


# --- the issuer's side -----------------------------------------------------------------------------

def dues_by_code(rows: Iterable[dict[str, Any]], slug: str, upto: int | None = None) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        h = r.get("block_height")
        if r.get("direction") != "in" or h is None or (upto is not None and h > upto) or \
                pool_is_transparent(r.get("pool") or ""):
            continue
        pm = parse_memo(r.get("memo_raw") or "")
        if pm.kind == "donation" and pm.campaign_slug == slug and pm.donor_code:
            out[pm.donor_code] = out.get(pm.donor_code, 0) + int(r["amount_zat"])
    return out


def revealed_levels(rounds: Iterable[Round]) -> dict[str, int]:
    """code -> the highest vote-key level any published issuance log has revealed (all rounds)."""
    out: dict[str, int] = {}
    for r in rounds:
        for e in r.issued:
            out[e["code"]] = max(out.get(e["code"], -1), int(e.get("level", -1)))
    return out


def issue(rnd: Round, sk: bs.PrivateKey, *, code: str, level: int, key: str, blinded: bytes,
          rows: Iterable[dict[str, Any]], tip: int, revealed: dict[str, int] | None = None) -> tuple[bytes, dict[str, Any]]:
    """Check the member's right and sign the blinded token. Returns (blind_sig, log entry); the caller
    appends the entry to ``rnd.issued``. Raises AnonError with the reason when refused.

    ``revealed``: the highest key level of each code already published (``revealed_levels`` over every round,
    and the levels of the code's pseudonymous votes): a key the log has shown once is public, so the request
    must use a higher level, or anyone could ask for a token with it."""
    if sk.public != rnd.key:
        raise AnonError("this is not the round's key")
    if tip >= rnd.votes_from:
        raise AnonError("issuance_closed")
    if not votekey.verify(key, level, code):
        raise AnonError("bad_key")
    dues = dues_by_code(rows, rnd.campaign_slug, tip).get(code, 0)
    allowed = tokens_for(dues, rnd.unit_zat, rnd.max_tokens)
    had = sum(int(e.get("tokens", 1)) for e in rnd.issued if e.get("code") == code)
    if allowed == 0:
        raise AnonError("no_dues")
    if had >= allowed:
        raise AnonError("already_issued")
    if any(e.get("level", -1) >= level for e in rnd.issued if e.get("code") == code) or \
            level <= (revealed or {}).get(code, -1):
        raise AnonError("stale_key")
    blind_sig = bs.blind_sign(sk, blinded)
    entry = {"code": code, "level": level, "key": key, "blinded_sha256": hashlib.sha256(blinded).hexdigest(),
             "tokens": 1, "height": tip}
    return blind_sig, entry


def check_levels(rounds: list[Round]) -> list[str]:
    """A key level used by one code in two issuance entries (any rounds): the later one used a public key."""
    seen: dict[tuple[str, int], int] = {}
    probs = []
    for r in rounds:
        for e in r.issued:
            k = (e.get("code", ""), int(e.get("level", -1)))
            if k in seen:
                probs.append(f"{k[0]}: key level {k[1]} used in R{seen[k]} and R{r.id}")
            seen[k] = r.id
    return probs


def check_issued(rnd: Round, rows: list[dict[str, Any]]) -> list[str]:
    """Problems of the published issuance log: a key that does not open its code, a code without dues, more
    tokens than its dues allow, an entry at or after votes_from. Empty list: the log is consistent."""
    probs, per = [], {}
    dues = dues_by_code(rows, rnd.campaign_slug, rnd.votes_from)
    for i, e in enumerate(rnd.issued):
        c = e.get("code", "")
        if not votekey.verify(e.get("key", ""), int(e.get("level", -1)), c):
            probs.append(f"entry {i}: key does not open {c}")
        if int(e.get("height", rnd.votes_from)) >= rnd.votes_from:
            probs.append(f"entry {i}: issued at or after votes_from")
        per[c] = per.get(c, 0) + int(e.get("tokens", 1))
    for c, n in per.items():
        if n > tokens_for(dues.get(c, 0), rnd.unit_zat, rnd.max_tokens):
            probs.append(f"{c}: {n} tokens for {dues.get(c, 0)} zat of dues")
    return probs


# --- the count -------------------------------------------------------------------------------------

def parse_ballot(raw: str) -> dict[str, Any] | None:
    """None if the memo is not an AVOTE memo at all; {"bad": reason} if it is one but malformed."""
    parts = (raw or "").strip().split("|")
    if len(parts) < 3 or parts[0].strip().upper() != "AQ1" or parts[2].strip().upper() != MARK:
        return None
    slug = parts[1].strip().lower()
    f = [x.strip() for x in parts[3:]]
    try:
        if len(f) != 5:
            raise AnonError("fields")
        rm, pm = re.match(r"^R([0-9]{1,6})$", f[0]), re.match(r"^P([0-9]{1,9})$", f[1], re.I)
        if not rm or not pm or f[2] not in CHOICES:
            raise AnonError("round, proposal or choice")
        tp, sig = b64d(f[3]), b64d(f[4])
        if len(tp) != bs.PREFIX_LEN + TOKEN_LEN:
            raise AnonError("token length")
    except (AnonError, ValueError) as e:
        return {"slug": slug, "bad": str(e)}
    return {"slug": slug, "round": int(rm.group(1)), "pid": int(pm.group(1)), "choice": f[2],
            "prefix": tp[:bs.PREFIX_LEN], "token": tp[bs.PREFIX_LEN:], "sig": sig}


def tally(rounds: list[Round], proposals: dict[int, dict[str, Any]], rows: Iterable[dict[str, Any]], tip: int,
          anchors: dict[tuple[str, int], str] | None = None, digests: dict[int, str] | None = None) -> dict[str, Any]:
    """Count every AVOTE memo of ``rows`` (export rows: txid, direction, block_height, amount_zat, memo_raw).

    ``anchors``: (slug, pid) -> sha256 pinned on chain at or below the deadline; ``digests``: pid -> sha256 of
    the proposal's text. When both are given, a round whose proposal is not pinned, or whose pinned text does
    not name the round's key and window, is ``not_anchored``."""
    by_round = {(r.campaign_slug, r.id): r for r in rounds}
    seen: set[tuple[str, str]] = set()
    mined = []
    for r in sorted(rows, key=lambda r: (r.get("block_height") or 1 << 62, r["txid"])):
        if (r["txid"], r["direction"]) in seen or r["direction"] != "in":
            continue
        seen.add((r["txid"], r["direction"]))
        h = r.get("block_height")
        if h is None or h > tip or pool_is_transparent(r.get("pool") or ""):
            continue
        b = parse_ballot(r.get("memo_raw") or "")
        if b is not None:
            mined.append((r, b))
    ballots: list[dict[str, Any]] = []
    used: dict[str, int] = {}  # nullifier -> block of the counted ballot
    by_block: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for r, b in mined:
        out = {"txid": r["txid"], "height": r["block_height"], "slug": b["slug"], "round": b.get("round"),
               "proposal": b.get("pid"), "choice": b.get("choice"), "nullifier": None, "status": ""}
        ballots.append(out)
        if "bad" in b:
            out["status"] = "malformed"
            continue
        rnd = by_round.get((b["slug"], b["round"]))
        if rnd is None:
            out["status"] = "unknown_round"
            continue
        p = proposals.get(b["pid"])
        if b["pid"] not in rnd.proposals or p is None or p.get("campaign_slug") != rnd.campaign_slug:
            out["status"] = "wrong_proposal"
            continue
        if len(b["sig"]) != rnd.key.modulus_len:
            out["status"] = "malformed"  # a signature of the wrong length (cut short, padded)
            continue
        out["_token"] = (rnd.campaign_slug, rnd.id, b["token"])
        out["nullifier"] = nullifier(rnd.campaign_slug, rnd.id, b["pid"], b["token"])
        msg = b["prefix"] + token_message(rnd.campaign_slug, rnd.id, b["token"])
        if not bs.verify(rnd.key, msg, b["sig"]):
            out["status"] = "bad_signature"
        elif r["block_height"] <= rnd.votes_from:
            out["status"] = "too_early"
        elif r["block_height"] > int(p["deadline_height"]):
            out["status"] = "late"
        else:
            by_block.setdefault((r["block_height"], out["nullifier"]), []).append(out)
    token_at: dict[tuple[str, int, bytes], int] = {}  # token -> block of its first counted ballot
    for (h, nf), group in sorted(by_block.items()):
        if nf in used:
            for o in group:
                o["status"] = "double_vote"
            continue
        first = token_at.get(group[0]["_token"])
        if first is not None and first < h:
            for o in group:
                o["status"] = "token_reused"
            continue
        if len({o["choice"] for o in group}) > 1:
            for o in group:
                o["status"] = "conflict"
            continue
        used[nf] = h
        token_at.setdefault(group[0]["_token"], h)
        group = sorted(group, key=lambda o: o["txid"])
        group[0]["status"] = "counted"
        for o in group[1:]:
            o["status"] = "double_vote"
    for o in ballots:
        o.pop("_token", None)
    results = []
    for rnd in rounds:
        counted = [b for b in ballots if b["status"] == "counted" and b["round"] == rnd.id
                   and b["slug"] == rnd.campaign_slug]
        flags = []
        if len({b["nullifier"] for b in counted}) > rnd.tokens_issued() * max(1, len(rnd.proposals)) or \
                any(sum(1 for b in counted if b["proposal"] == pid) > rnd.tokens_issued() for pid in rnd.proposals):
            flags.append("more_ballots_than_tokens")
        props = []
        for pid in rnd.proposals:
            p = proposals.get(pid) or {}
            c = {k: sum(1 for b in counted if b["proposal"] == pid and b["choice"] == k) for k in CHOICES}
            dl = int(p.get("deadline_height") or 0)
            if tip < dl:
                status = "open"
            elif not (c["yes"] + c["no"] + c["abstain"]):
                status = "no_votes"
            else:
                status = "approved" if c["yes"] > c["no"] else "rejected"
            pinned = None
            if anchors is not None and digests is not None:
                pinned = anchors.get((rnd.campaign_slug, pid)) == digests.get(pid) and \
                    rnd.key.key_id() in str(p.get("disclosure_en", "")) and \
                    f"from height {rnd.votes_from + 1}" in str(p.get("disclosure_en", ""))
                if status == "approved" and not pinned:
                    status = "not_anchored"
            if "more_ballots_than_tokens" in flags and status == "approved":
                status = "flagged"
            props.append({"id": pid, "yes": c["yes"], "no": c["no"], "abstain": c["abstain"], "status": status,
                          "deadline_height": dl, "pinned": pinned})
        results.append({"round": rnd.id, "slug": rnd.campaign_slug, "key_id": rnd.key.key_id(),
                        "votes_from": rnd.votes_from, "tokens_issued": rnd.tokens_issued(),
                        "members_issued": len({e.get("code") for e in rnd.issued}),
                        "issued_sha256": issued_digest(rnd.issued), "counted": len(counted),
                        "flags": flags, "proposals": props})
    return {"as_of": tip, "rounds": results, "ballots": ballots,
            "rejected": {s: sum(1 for b in ballots if b["status"] == s) for s in STATUSES if s != "counted"}}
