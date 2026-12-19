"""Sealed donor votes: commit before the deadline, reveal after it (optional campaign rule ``secret_ballot``).

Without the rule a vote memo ``AQ1|slug|VOTE|P<id>|<code>|<yes|no>|<level>.<key>`` shows its choice to every holder
of the fund's viewing key the moment it reaches the mempool, so the running tally is public while voting is open.
Under ``secret_ballot`` (:class:`core.governance.SecretBallotRule`, applied by :func:`core.governance.tally_all`
as ``ballot_rules={slug: rule}``) a donor votes in two memos to the fund:

    AQ1|<slug>|VCOMMIT|P<id>|<code>|<sha256 hex>|<level>.<key>    until the deadline: the sealed vote
    AQ1|<slug>|VREVEAL|P<id>|<code>|<yes|no|abstain>|<salt>       after the deadline: the opening

The commitment is ``sha256("AQ1-VC|<slug>|P<id>|<code>|<choice>|<salt>")`` (:func:`commitment`), the salt 22 to 64
characters of ``[0-9A-Za-z]`` (at least 128 bits when random, :func:`new_salt`), so nobody can try the three choices
against the hash. Slug, proposal and code inside the hash stop a donor from copying another's commitment.

Rules (what :func:`core.governance.tally_all` does under the rule):

* A commit is authenticated like a vote: it reveals a key of the code's vote-key chain, and the key rules of votes
  apply to commits, votes, delegations and disputes together (one chain per code). It must be mined at or below the
  deadline (else ``late``). A code's last commit for a proposal binds; earlier ones are ``replaced``.
* A reveal carries no key: only whoever holds the salt can open a commitment, and a copied reveal is the same
  opening. A reveal counts when it is mined in deadline+1 .. deadline+``reveal_blocks`` and opens its code's binding
  commitment. Otherwise it is ``reveal_early`` (mined at or before the deadline: the voter made the choice public
  while voting was open), ``reveal_late``, ``reveal_mismatch`` (opens nothing: a wrong salt or choice, an earlier
  commit, or someone else's opening), ``reveal_without_commit`` or ``duplicate`` (the code was already opened).
* The revealed choice is then judged as a plain vote (weight at the deadline, cap, self votes, conflicts, abstain,
  delegation). A binding commit never opened in the window is ``not_revealed`` and does not count; until the window
  closes it is ``sealed``. A plain VOTE memo is ``unsealed`` and does not count.
* The proposal stays ``open`` until deadline+``reveal_blocks``; a payout mined before that block is
  ``before_deadline``, before 10 more blocks ``before_finality``, as for any vote.

Older readers (core.memo.parse_memo) read both memos as ``foreign``: they give no weight and are no vote.

What it hides, and what it does not (docs/THREAT_MODEL.md, docs/GOVERNANCE_FIT.md): every choice and the running
tally stay hidden from everyone, the fund's operator included, until the deadline; the choice of a donor who never
reveals stays hidden for good (and does not count). That a code voted, when, and its weight stay public, and after
the reveal its choice is public and linked to the code, as a plain vote is. A voter can still prove a choice by
showing the salt, so it does not stop vote buying. Zero-knowledge ballots (one unlinkable vote per holder) need
circuits; this rule needs none.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from typing import Any

from .memo import (CHOICE_ALIASES, CHOICES, CROCKFORD, MEMO_MAX_BYTES, PREFIX, SEP, SLUG_RE, MemoError, ParsedMemo,
                   memo_to_text, normalize_donor_code, normalize_vote_key, parse_proposal_id, validate_slug)

SECRET_BALLOT = "secret_ballot"  # the campaign rule's name (fund file, export, docs)
COMMIT_MARK, REVEAL_MARK = "VCOMMIT", "VREVEAL"
COMMIT_TAG = "AQ1-VC"
SALT_MIN, SALT_MAX = 22, 64
_SALT_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_SALT = re.compile(rf"^[0-9A-Za-z]{{{SALT_MIN},{SALT_MAX}}}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_KEY = re.compile(rf"^([0-9]{{1,3}})\.([{CROCKFORD}]{{16}})$")
_ASCII_WS = " \t"

# statuses of a reveal (Tally.ballot["reveals"]); only "revealed" counts
REVEALED = "revealed"
REVEAL_FLAGS = ("reveal_early", "reveal_late", "reveal_mismatch", "reveal_without_commit", "duplicate")
# statuses of a vote row under the rule (besides the usual ones)
SEALED, NOT_REVEALED, UNSEALED = "sealed", "not_revealed", "unsealed"
WHY = {
    SEALED: "a sealed vote: its choice is hidden until it is revealed after the deadline",
    NOT_REVEALED: "a sealed vote that was never opened in the reveal window: not counted",
    UNSEALED: "a plain vote where the campaign asks for a sealed one: not counted",
    "reveal_early": "revealed at or before the deadline, while voting was open",
    "reveal_late": "revealed after the reveal window",
    "reveal_mismatch": "does not open this code's binding commitment",
    "reveal_without_commit": "no binding commitment of this code to open",
    "duplicate": "this code's commitment was already opened",
}


def normalize_choice(choice: str) -> str:
    c = str(choice).strip().lower()
    c = CHOICE_ALIASES.get(c, c)
    if c not in CHOICES:
        raise MemoError("vote choice must be 'yes' (for), 'no' (against) or 'abstain'")
    return c


def new_salt(n: int = 32) -> str:
    """A random salt of ``n`` characters of [0-9A-Za-z] (32 characters: about 190 bits)."""
    if not SALT_MIN <= n <= SALT_MAX:
        raise ValueError(f"a salt has {SALT_MIN} to {SALT_MAX} characters")
    return "".join(secrets.choice(_SALT_ALPHABET) for _ in range(n))


def commitment(slug: str, proposal_id: int, code: str, choice: str, salt: str) -> str:
    """sha256 hex of ``AQ1-VC|<slug>|P<id>|<code>|<choice>|<salt>`` (choice yes, no or abstain)."""
    c = normalize_choice(choice)
    if not isinstance(salt, str) or not _SALT.match(salt):
        raise MemoError(f"salt must be {SALT_MIN}-{SALT_MAX} characters of 0-9 A-Z a-z")
    return hashlib.sha256(f"{COMMIT_TAG}|{validate_slug(slug)}|P{parse_proposal_id(proposal_id)}|"
                          f"{normalize_donor_code(code)}|{c}|{salt}".encode("ascii")).hexdigest()


def _key_field(level: int, key: str) -> str:
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 999:
        raise MemoError("vote key level must be 0..999")
    return f"{level}.{normalize_vote_key(key)}"


def commit_memo(slug: str, proposal_id: int, code: str, digest: str, level: int, key: str) -> str:
    """``AQ1|<slug>|VCOMMIT|P<id>|<code>|<sha256 hex>|<level>.<key>``: the sealed vote."""
    d = str(digest).strip().lower()
    if not _HEX64.match(d):
        raise MemoError("commitment must be 64 hex characters (sha256)")
    return SEP.join((PREFIX, validate_slug(slug), COMMIT_MARK, f"P{parse_proposal_id(proposal_id)}",
                     normalize_donor_code(code), d, _key_field(level, key)))


def reveal_memo(slug: str, proposal_id: int, code: str, choice: str, salt: str) -> str:
    """``AQ1|<slug>|VREVEAL|P<id>|<code>|<choice>|<salt>``: the opening (no key: the salt is the secret)."""
    commitment(slug, proposal_id, code, choice, salt)  # validates every field
    return SEP.join((PREFIX, validate_slug(slug), REVEAL_MARK, f"P{parse_proposal_id(proposal_id)}",
                     normalize_donor_code(code), normalize_choice(choice), salt))


def _fields(memo: str | bytes | None, mark: str, n: int) -> tuple[str, list[str]] | None:
    try:
        raw = memo_to_text(memo).strip()
    except Exception:  # pragma: no cover - memo_to_text is total
        return None
    if not raw or len(raw.encode("utf-8", "surrogatepass")) > MEMO_MAX_BYTES or not raw.isascii():
        return None
    f = [x.strip(_ASCII_WS) for x in raw.split(SEP)]
    if len(f) != 3 + n or f[0].upper() != PREFIX or not SLUG_RE.match(f[1].lower()) or f[2].upper() != mark:
        return None
    return f[1].lower(), f[3:]


def parse_commit_memo(memo: str | bytes | None) -> ParsedMemo | None:
    """A VCOMMIT memo as a :class:`ParsedMemo` (kind ``vcommit``, ``text`` the commitment), or None (never raises)."""
    got = _fields(memo, COMMIT_MARK, 4)
    if got is None:
        return None
    slug, rest = got
    try:
        pid, code = parse_proposal_id(rest[0]), normalize_donor_code(rest[1])
    except MemoError:
        return None
    d, m = rest[2].lower(), _KEY.match(rest[3].upper())
    if not _HEX64.match(d) or not m:
        return None
    return ParsedMemo("vcommit", slug, code, d, memo_to_text(memo), proposal_id=pid, vote_level=int(m.group(1)),
                      vote_key=m.group(2))


def parse_reveal_memo(memo: str | bytes | None) -> ParsedMemo | None:
    """A VREVEAL memo as a :class:`ParsedMemo` (kind ``vreveal``, ``choice``, ``text`` the salt), or None."""
    got = _fields(memo, REVEAL_MARK, 4)
    if got is None:
        return None
    slug, rest = got
    try:
        pid, code, choice = parse_proposal_id(rest[0]), normalize_donor_code(rest[1]), normalize_choice(rest[2])
    except MemoError:
        return None
    if not _SALT.match(rest[3]):
        return None
    return ParsedMemo("vreveal", slug, code, rest[3], memo_to_text(memo), proposal_id=pid, choice=choice)


# --- audit lines (kk / ru / en) -----------------------------------------------------------------------------------

LANGS = ("en", "ru", "kk")
TEXT = {
    "hidden": {"en": "P{pid} sealed ballots: no choice public before the deadline",
               "ru": "P{pid} тайные бюллетени: до дедлайна ни один выбор не публичен",
               "kk": "P{pid} жабық бюллетеньдер: мерзімге дейін ешбір таңдау ашық емес"},
    "hidden_ok": {"en": "{c} sealed, {r} revealed in blocks {a}..{b}, {n} not revealed",
                  "ru": "запечатано {c}, раскрыто {r} в блоках {a}..{b}, не раскрыто {n}",
                  "kk": "{c} мөрленді, {a}..{b} блоктарында {r} ашылды, {n} ашылмады"},
    "hidden_open": {"en": "{c} sealed so far, reveals from block {a}",
                    "ru": "пока запечатано {c}, раскрытие с блока {a}",
                    "kk": "әзірге {c} мөрленді, ашу {a} блоктан басталады"},
    "self_leak": {"en": "WARNING {k} voters made their choice public early ({w}): not counted",
                  "ru": "ВНИМАНИЕ: {k} голосующих раскрыли выбор раньше срока ({w}): не засчитано",
                  "kk": "НАЗАР: {k} дауыс беруші таңдауын мерзімнен бұрын ашты ({w}): есептелмеді"},
    "opens": {"en": "P{pid} counted ballots open their commitments",
              "ru": "P{pid} засчитанные бюллетени открывают свои обязательства",
              "kk": "P{pid} есептелген бюллетеньдер өз міндеттемелерін ашады"},
    "opens_ok": {"en": "{k} counted, each re-hashed to its commitment",
                 "ru": "засчитано {k}, каждый пересчитан до своего хэша",
                 "kk": "{k} есептелді, әрқайсысы өз хэшіне қайта есептелді"},
    "opens_bad": {"en": "does not open: {items}", "ru": "не открывают: {items}", "kk": "ашпайды: {items}"},
    "ignored": {"en": "; ignored reveals: {items}", "ru": "; отброшенные раскрытия: {items}",
                "kk": "; еленбеген ашулар: {items}"},
}


def _t(key: str, lang: str, **kw: Any) -> str:
    return TEXT[key][lang if lang in LANGS else "en"].format(**kw)


def check_lines(pid: int, t: dict[str, Any], lang: str = "en") -> list[tuple[str, bool, str]]:
    """The audit's PASS/FAIL lines for one proposal under ``secret_ballot`` (``t``: ``Tally.to_dict()``).

    The second line recomputes every counted vote from the tally's own lists: its binding commitment, the reveal
    that opens it (sha256 again here) and the reveal's height inside the window. Reveals that do not count are
    listed, never failed: a reveal carries no key, so anyone can send a wrong one."""
    b = t["ballot"]
    dl, until = t["proposal"]["deadline_height"], b["reveal_until"]
    rows = [v for v in t["votes"] if v.get("ballot")]
    sealed = sum(v["status"] not in ("replaced", "late", "bad_key", "stale_key", "pending", "no_weight",
                                     "wrong_campaign", UNSEALED) for v in rows)
    revealed = [x for x in b["reveals"] if x["status"] == REVEALED]
    if t["tip_height"] <= dl:
        detail = _t("hidden_open", lang, c=sealed, a=dl + 1)
    else:
        detail = _t("hidden_ok", lang, c=sealed, r=len(revealed), a=dl + 1, b=until, n=len(b.get("not_revealed", [])))
    leaks = [v for v in t["votes"] if v["status"] == UNSEALED] + [x for x in b["reveals"]
                                                                   if x["status"] == "reveal_early"]
    if leaks:
        kinds = sorted({x["status"] for x in leaks})
        detail += "; " + _t("self_leak", lang, k=len({x.get("donor_code") or x.get("code") for x in leaks}),
                            w=", ".join(kinds))
    out = [(_t("hidden", lang, pid=pid), True, detail)]
    by_commit = {c["txid"]: c for c in b["commits"]}
    opened = {x["code"]: x for x in revealed}
    bad = []
    counted = [v for v in rows if v["status"] == "counted"]
    for v in counted:
        c, x = by_commit.get(v["txid"]), opened.get(v["donor_code"])
        try:
            ok = (c is not None and x is not None and x["choice"] == v["choice"] and dl < x["block_height"] <= until
                  and commitment(t["proposal"]["campaign_slug"], pid, v["donor_code"], x["choice"], x["salt"])
                  == c["digest"])
        except MemoError:
            ok = False
        if not ok:
            bad.append(v["txid"][:12])
    detail = _t("opens_bad", lang, items=",".join(bad)) if bad else _t("opens_ok", lang, k=len(counted))
    ign: dict[str, int] = {}
    for x in b["reveals"]:
        if x["status"] in REVEAL_FLAGS:
            ign[x["status"]] = ign.get(x["status"], 0) + 1
    if ign:
        detail += _t("ignored", lang, items=", ".join(f"{k} {n}" for k, n in sorted(ign.items())))
    out.append((_t("opens", lang, pid=pid), not bad, detail))
    return out


# --- a donor's two memos, from the command line ---------------------------------------------------------------------


def _main(argv: list[str] | None = None) -> int:
    import argparse

    from . import votekey

    ap = argparse.ArgumentParser(prog="python -m core.ballot",
                                 description="Build the two memos of a sealed vote (campaign rule secret_ballot).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("commit", help="a new salt and the VCOMMIT memo; keep the salt until the reveal")
    for p in (c, sub.add_parser("reveal", help="the VREVEAL memo, to send after the deadline")):
        p.add_argument("--slug", required=True)
        p.add_argument("--proposal", type=int, required=True)
        p.add_argument("--choice", required=True, help="yes | no | abstain")
    c.add_argument("--seed", required=True, help="your vote-key seed (stays on this machine)")
    c.add_argument("--level", type=int, required=True, help="the next key level of your code (python -m tools myvote)")
    r = sub.choices["reveal"]
    r.add_argument("--code", required=True)
    r.add_argument("--salt", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "commit":
        code = votekey.donor_code_for_seed(a.seed)
        salt = new_salt()
        d = commitment(a.slug, a.proposal, code, a.choice, salt)
        print(f"salt (keep it, you need it to reveal): {salt}")
        print(commit_memo(a.slug, a.proposal, code, d, a.level, votekey.key_at(a.seed, a.level)))
    else:
        print(reveal_memo(a.slug, a.proposal, a.code, a.choice, a.salt))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
