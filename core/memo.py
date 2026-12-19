"""AQ1 memo format and donor codes.

Donation:  ``AQ1|<campaign_slug>|<donor_code>|<optional short text>``
Spend:     ``AQ1|<campaign_slug>|OUT|<receipt text>``
           ``AQ1|<campaign_slug>|OUT|P<proposal_id>|<receipt text>`` (spend under an approved proposal)
           ``AQ1|<campaign_slug>|OUT|P<proposal_id>|M<n>|<receipt text>`` (milestone n of it; the
           ``M<n>|`` label stays in the text here, core/governance.py reads it)
           Any spend's receipt may end with the word ``SEAL:<seal txid>:<manifest root>``: the Mör seal of the last
           reporting period's public outputs (campaign rule ``payout_needs_period_seal``, docs/SEALING.md;
           :func:`period_seal_word`, :func:`parse_period_seal`)
Vote:     ``AQ1|<campaign_slug>|VOTE|P<proposal_id>|<donor_code>|<yes|no|abstain>|<level>.<vote_key>``
Anchor:    ``AQ1|<campaign_slug>|PROP|P<proposal_id>|<sha256 hex of the proposal>`` (sent by the fund)
Veto:      ``AQ1|<campaign_slug>|VETO|P<proposal_id>|<sha256 hex of the reason>`` (sent by the fund)
Report:    ``AQ1|<campaign_slug>|RPT|P<proposal_id>|M<n>|<sha256 hex of the milestone report>`` (sent by the fund)
Delegate:  ``AQ1|<campaign_slug>|DELEG|<donor_code>|<delegate_code or none>|<level>.<vote_key>`` (``none`` revokes;
           it reveals a vote key like a vote does, so only the code's owner can send it; core/governance.py)

Dispute:   ``AQ1|<campaign_slug>|DISPUTE|P<proposal_id>|<donor_code>|<reason>|<level>.<vote_key>`` (a donor disputes
           the proposal's last payout; optional campaign rule ``dispute_window``, docs/DISPUTES.md)
Resolve:   ``AQ1|<campaign_slug>|RESOLVE|P<proposal_id>|<committee code>|<uphold|reverse>|<MOR1:txid:sha256 or none>|
           <level>.<vote_key>`` (a committee member closes a dispute, naming the Mör seal of the written reasoning)
           Both are read by :func:`parse_dispute_memo` only; :func:`parse_memo` reads them as ``foreign`` (older readers
           give them no weight and no vote).

A vote's choice may also be ``abstain``; it counts under the ``zip1016`` rule or a ``VoteRule(abstain=True)``
(core/governance.py). Readers also take ``for`` and ``against`` (as ZCG votes are worded) and read them as
``yes`` and ``no``; senders write ``yes`` / ``no`` so that older readers still understand every vote.

The memo is UTF-8 and at most 512 bytes (a Zcash memo field). Donor codes are
8 random Crockford base32 characters, generated per payment request and never
linked to a person.

Parsing is tolerant: memos written by other wallets or by hand never raise,
they come back as ``kind="foreign"`` with empty fields. The structural fields
(prefix, slug, marker, code, proposal id, choice, key, digest) must be plain
ASCII: a memo that only matches after Unicode case folding (Kelvin sign,
dotless i, full-width digits) is ``foreign``, so an auditor who implements this
format byte for byte gets exactly the same ledger as this code. A "memo" longer
than the 512-byte memo field cannot come from the chain and is ``foreign`` too.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from dataclasses import dataclass
from typing import Literal

MEMO_MAX_BYTES = 512
PREFIX = "AQ1"
SPEND_MARK = "OUT"
VOTE_MARK = "VOTE"
ANCHOR_MARK = "PROP"
VETO_MARK = "VETO"
REPORT_MARK = "RPT"
DELEG_MARK = "DELEG"
REVOKE = "none"  # the delegate field of a DELEG memo that revokes the code's delegation
DISPUTE_MARK = "DISPUTE"
RESOLVE_MARK = "RESOLVE"
# why a donor disputes a payout (one word; the reasoning itself is published elsewhere)
DISPUTE_REASONS = ("not_delivered", "poor_quality", "over_paid", "wrong_recipient", "false_report", "conflict", "other")
RESOLUTIONS = ("uphold", "reverse")  # uphold: the payout stands, the hold lifts; reverse: the disputers are right
NO_SEAL = "none"
_SEAL_FIELD_RE = re.compile(r"^MOR1:([0-9a-f]{64}):([0-9a-f]{64})$")
PERIOD_SEAL_MARK = "SEAL"  # the last word of a spend's receipt: SEAL:<seal txid>:<manifest root>
_PERIOD_SEAL_RE = re.compile(r"(?:^|[ \t|])SEAL:([0-9a-f]{64}):([0-9a-f]{64})$")
SEP = "|"
_ASCII_WS = " \t"
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_MILESTONE_REF_RE = re.compile(r"^[Mm]([1-9][0-9]?)$")
CHOICES = ("yes", "no", "abstain")  # abstain counts only under a rule that says so (core/governance.py)
CHOICE_ALIASES = {"for": "yes", "against": "no"}  # read (and accepted by vote_memo) as yes / no; never written
VOTE_KEY_LEN = 16

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_CHECK_SYMBOLS = CROCKFORD + "*~$=U"
DONOR_CODE_LEN = 8

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?$")
_CODE_RE = re.compile(rf"^[{CROCKFORD}]{{{DONOR_CODE_LEN}}}$")
_PROPOSAL_RE = re.compile(r"^[Pp]?([1-9][0-9]{0,8})$")
_SPEND_REF_RE = re.compile(r"^[Pp]([1-9][0-9]{0,8})[ \t]*\|[ \t]*(.*)$", re.S)
_VOTE_KEY_RE = re.compile(rf"^([0-9]{{1,3}})\.([{CROCKFORD}]{{{VOTE_KEY_LEN}}})$")
_NORMALIZE = str.maketrans({"I": "1", "L": "1", "O": "0", "-": None, " ": None})

MemoKind = Literal["donation", "spend", "vote", "anchor", "veto", "report", "deleg", "foreign", "empty",
                   "dispute", "resolve", "vcommit", "vreveal"]  # dispute/resolve only from parse_dispute_memo,
# vcommit/vreveal only from core.ballot (parse_memo reads all four as "foreign")


class MemoError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedMemo:
    kind: MemoKind
    campaign_slug: str | None
    donor_code: str | None
    text: str
    raw: str
    proposal_id: int | None = None  # spend under a proposal, or the proposal a vote is for
    choice: str | None = None  # vote: "yes" (for) | "no" (against) | "abstain"
    vote_level: int | None = None  # vote: position of the revealed key in the donor's key chain
    vote_key: str | None = None  # vote: the revealed key (16 Crockford chars)
    milestone: int | None = None  # report: the milestone M<n> it reports on
    delegate_code: str | None = None  # deleg: the code that votes with this code's weight (None: revoked)


# --- donor codes -----------------------------------------------------------


def generate_donor_code() -> str:
    """8 cryptographically random Crockford base32 characters (40 bits)."""
    return "".join(secrets.choice(CROCKFORD) for _ in range(DONOR_CODE_LEN))


def check_symbol(code: str) -> str:
    """Crockford mod-37 check symbol for a code (optional, for printed codes)."""
    value = 0
    for ch in normalize_donor_code(code, strict=False):
        value = value * 32 + CROCKFORD.index(ch)
    return _CHECK_SYMBOLS[value % 37]


def normalize_donor_code(code: str, strict: bool = True) -> str:
    """Upper-case, map I/L->1 and O->0, drop hyphens/spaces.

    With ``strict`` the result must be exactly 8 valid characters, otherwise
    MemoError is raised. An extra 9th check symbol is accepted and verified.
    """
    if not isinstance(code, str):
        raise MemoError("donor code must be a string")
    c = code.strip().upper().translate(_NORMALIZE)
    if not strict:
        if any(ch not in CROCKFORD for ch in c):
            raise MemoError("donor code contains invalid characters")
        return c
    if len(c) == DONOR_CODE_LEN + 1 and _CODE_RE.match(c[:DONOR_CODE_LEN]):
        if check_symbol(c[:DONOR_CODE_LEN]) != c[-1]:
            raise MemoError("donor code check symbol does not match")
        c = c[:DONOR_CODE_LEN]
    if not _CODE_RE.match(c):
        raise MemoError(f"donor code must be {DONOR_CODE_LEN} Crockford base32 characters")
    return c


def is_donor_code(code: str) -> bool:
    try:
        normalize_donor_code(code)
        return True
    except MemoError:
        return False


# --- encoding --------------------------------------------------------------


def _clean_text(text: str) -> str:
    # Memo is one logical line; keep pipes in the free text (parser splits 3 times).
    return " ".join(text.replace("\x00", "").split())


def _fit(prefix: str, text: str, truncate: bool, suffix: str = "") -> str:
    """``prefix + text + suffix`` within the memo field; with ``truncate`` only ``text`` is cut."""
    memo = prefix + text + suffix
    if len(memo.encode("utf-8")) <= MEMO_MAX_BYTES:
        return memo
    if not truncate:
        raise MemoError(f"memo is {len(memo.encode('utf-8'))} bytes; the limit is {MEMO_MAX_BYTES}")
    budget = MEMO_MAX_BYTES - len(prefix.encode("utf-8")) - len(suffix.encode("utf-8"))
    if budget < 0:
        raise MemoError("memo prefix alone exceeds the limit")
    cut = text.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    return prefix + (cut.rstrip() + suffix).lstrip()


def validate_slug(slug: str) -> str:
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise MemoError("campaign slug must be 1-48 chars of a-z, 0-9 and '-' (not at the ends)")
    return slug


def donation_memo(campaign_slug: str, donor_code: str, text: str = "", *, truncate: bool = False) -> str:
    validate_slug(campaign_slug)
    code = normalize_donor_code(donor_code)
    return _fit(SEP.join((PREFIX, campaign_slug, code, "")), _clean_text(text), truncate)


def parse_proposal_id(value: str | int) -> int:
    """``3``, ``"3"``, ``"P3"`` -> 3."""
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 1:
            raise MemoError("proposal id must be a positive integer")
        return value
    m = _PROPOSAL_RE.match(str(value).strip())
    if not m:
        raise MemoError("proposal id must look like P<number>")
    return int(m.group(1))


def period_seal_word(seal_txid: str, manifest_root: str) -> str:
    """``SEAL:<seal txid>:<manifest root>``, lower-case hex: the word a payout's receipt ends with under the campaign
    rule ``payout_needs_period_seal`` (the Mör seal of the last ended period's public outputs, docs/SEALING.md)."""
    txid, root = str(seal_txid).strip().lower(), str(manifest_root).strip().lower()
    if not (_DIGEST_RE.match(txid) and _DIGEST_RE.match(root)):
        raise MemoError("seal txid and manifest root must be 64 hex characters each")
    return f"{PERIOD_SEAL_MARK}:{txid}:{root}"


def parse_period_seal(receipt: str | None) -> tuple[str, str] | None:
    """``(seal txid, manifest root)`` when the receipt's LAST word is ``SEAL:<64 hex>:<64 hex>`` (lower-case hex,
    after a space, a tab or a ``|``, as after the ``M<n>|`` label, or the whole receipt); otherwise None. A ``SEAL:``
    word anywhere else is plain text."""
    m = _PERIOD_SEAL_RE.search((receipt or "").rstrip(_ASCII_WS + "\r\n\x00"))
    return (m.group(1), m.group(2)) if m else None


def spend_memo(
    campaign_slug: str, receipt_text: str, *, proposal_id: int | None = None, milestone: int | None = None,
    truncate: bool = False, period_seal: tuple[str, str] | None = None,
) -> str:
    """``AQ1|<slug>|OUT|[P<id>|[M<n>|]]<receipt>[ SEAL:<txid>:<root>]``; a milestone needs a proposal.

    ``period_seal``: ``(seal txid, manifest root)`` appended as the receipt's last word (:func:`period_seal_word`);
    with ``truncate`` the receipt is cut, never the seal word."""
    validate_slug(campaign_slug)
    text = _clean_text(receipt_text)
    if not text:
        raise MemoError("a spend memo needs a receipt text")
    suffix = " " + period_seal_word(*period_seal) if period_seal is not None else ""
    parts = [PREFIX, campaign_slug, SPEND_MARK]
    if proposal_id is not None:
        parts.append(f"P{parse_proposal_id(proposal_id)}")
    if milestone is not None:
        if proposal_id is None or isinstance(milestone, bool) or not isinstance(milestone, int) \
                or not 1 <= milestone <= 99:
            raise MemoError("milestone must be 1..99 and needs a proposal id")
        parts.append(f"M{milestone}")
    return _fit(SEP.join((*parts, "")), text, truncate, suffix)


def vote_memo(campaign_slug: str, proposal_id: int, donor_code: str, choice: str, level: int, vote_key: str) -> str:
    """``AQ1|<slug>|VOTE|P<id>|<donor_code>|<yes|no>|<level>.<vote_key>``."""
    validate_slug(campaign_slug)
    pid = parse_proposal_id(proposal_id)
    code = normalize_donor_code(donor_code)
    choice = str(choice).strip().lower()
    choice = CHOICE_ALIASES.get(choice, choice)
    if choice not in CHOICES:
        raise MemoError("vote choice must be 'yes' (for), 'no' (against) or 'abstain'")
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 999:
        raise MemoError("vote key level must be 0..999")
    key = normalize_vote_key(vote_key)
    return SEP.join((PREFIX, campaign_slug, VOTE_MARK, f"P{pid}", code, choice, f"{level}.{key}"))


def deleg_memo(campaign_slug: str, donor_code: str, delegate_code: str | None, level: int, vote_key: str) -> str:
    """``AQ1|<slug>|DELEG|<donor_code>|<delegate_code or none>|<level>.<vote_key>``.

    Hands the code's weight in this campaign to ``delegate_code`` (``None`` revokes). Like a vote it reveals
    the key at ``level`` of the donor's chain, so nobody else can delegate the code's weight.
    """
    validate_slug(campaign_slug)
    code = normalize_donor_code(donor_code)
    to = REVOKE if delegate_code is None else normalize_donor_code(delegate_code)
    if to == code:
        raise MemoError("a code cannot delegate to itself")
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 999:
        raise MemoError("vote key level must be 0..999")
    return SEP.join((PREFIX, campaign_slug, DELEG_MARK, code, to, f"{level}.{normalize_vote_key(vote_key)}"))


def anchor_memo(campaign_slug: str, proposal_id: int, digest: str) -> str:
    """``AQ1|<slug>|PROP|P<id>|<sha256 hex>``: the fund pins a proposal's text on chain.

    The fund sends it to its own address; only the holder of the spending key can
    create an outgoing transaction, so an anchor cannot be forged by donors.
    """
    validate_slug(campaign_slug)
    pid = parse_proposal_id(proposal_id)
    d = str(digest).strip().lower()
    if not _DIGEST_RE.match(d):
        raise MemoError("proposal digest must be 64 hex characters (sha256)")
    return SEP.join((PREFIX, campaign_slug, ANCHOR_MARK, f"P{pid}", d))


def _digest(value: str, what: str) -> str:
    d = str(value).strip().lower()
    if not _DIGEST_RE.match(d):
        raise MemoError(f"{what} digest must be 64 hex characters (sha256)")
    return d


def veto_memo(campaign_slug: str, proposal_id: int, reason_digest: str) -> str:
    """``AQ1|<slug>|VETO|P<id>|<sha256 hex of the reason>``: the fund vetoes a proposal.

    Like an anchor, it counts only on a transaction the fund sends (outgoing, visible with the viewing key);
    the reason text is published elsewhere and pinned by its hash.
    """
    validate_slug(campaign_slug)
    return SEP.join((PREFIX, campaign_slug, VETO_MARK, f"P{parse_proposal_id(proposal_id)}",
                     _digest(reason_digest, "veto reason")))


def report_memo(campaign_slug: str, proposal_id: int, milestone: int, report_digest: str) -> str:
    """``AQ1|<slug>|RPT|P<id>|M<n>|<sha256 hex of the report>``: the fund pins the recipient's milestone report."""
    validate_slug(campaign_slug)
    if isinstance(milestone, bool) or not isinstance(milestone, int) or not 1 <= milestone <= 99:
        raise MemoError("milestone must be 1..99")
    return SEP.join((PREFIX, campaign_slug, REPORT_MARK, f"P{parse_proposal_id(proposal_id)}", f"M{milestone}",
                     _digest(report_digest, "report")))


def _key_field(level: int, vote_key: str) -> str:
    if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 999:
        raise MemoError("vote key level must be 0..999")
    return f"{level}.{normalize_vote_key(vote_key)}"


def dispute_memo(campaign_slug: str, proposal_id: int, donor_code: str, reason: str, level: int, vote_key: str) -> str:
    """``AQ1|<slug>|DISPUTE|P<id>|<donor_code>|<reason>|<level>.<vote_key>``: a donor disputes the proposal's last
    payout. It reveals a key of the donor's chain like a vote, so only the code's owner can dispute with its weight."""
    validate_slug(campaign_slug)
    r = str(reason).strip().lower()
    if r not in DISPUTE_REASONS:
        raise MemoError(f"dispute reason must be one of {', '.join(DISPUTE_REASONS)}")
    return SEP.join((PREFIX, campaign_slug, DISPUTE_MARK, f"P{parse_proposal_id(proposal_id)}",
                     normalize_donor_code(donor_code), r, _key_field(level, vote_key)))


def resolve_memo(campaign_slug: str, proposal_id: int, committee_code: str, decision: str,
                 seal: tuple[str, str] | None, level: int, vote_key: str) -> str:
    """``AQ1|<slug>|RESOLVE|P<id>|<code>|<uphold|reverse>|MOR1:<seal txid>:<commitment>|<level>.<vote_key>``.

    A committee member closes the proposal's open dispute. ``seal`` is the Mör seal of the written reasoning
    (``(txid, sha256 commitment)``, lower-case hex); ``None`` writes ``none``, which readers accept and the audit
    flags (a resolution must name a sealed reasoning)."""
    validate_slug(campaign_slug)
    d = str(decision).strip().lower()
    if d not in RESOLUTIONS:
        raise MemoError("resolution must be 'uphold' or 'reverse'")
    if seal is None:
        ref = NO_SEAL
    else:
        ref = f"MOR1:{str(seal[0]).strip().lower()}:{str(seal[1]).strip().lower()}"
        if not _SEAL_FIELD_RE.match(ref):
            raise MemoError("seal txid and commitment must be 64 hex characters each")
    return SEP.join((PREFIX, campaign_slug, RESOLVE_MARK, f"P{parse_proposal_id(proposal_id)}",
                     normalize_donor_code(committee_code), d, ref, _key_field(level, vote_key)))


def parse_dispute_memo(memo: str | bytes | None) -> ParsedMemo | None:
    """A DISPUTE or RESOLVE memo as a :class:`ParsedMemo` (kind ``dispute`` / ``resolve``), or None (never raises).

    Dispute: ``choice`` is the reason. Resolve: ``choice`` is ``uphold`` / ``reverse`` and ``text`` the seal field
    (``MOR1:<txid>:<commitment>`` with lower-case hex, or ``none``). Same tolerance as votes: spaces and tabs around
    fields, case of prefix, marker, slug, code, words, hex and key. Fields are plain ASCII."""
    try:
        raw = memo_to_text(memo)
    except Exception:  # pragma: no cover - memo_to_text is total
        return None
    s = raw.strip()
    if not s or _over_field(memo, raw) or not s.isascii():
        return None
    f = [x.strip(_ASCII_WS) for x in s.split(SEP)]
    if len(f) < 4 or f[0].upper() != PREFIX or not SLUG_RE.match(f[1].lower()):
        return None
    slug, mark, rest = f[1].lower(), f[2].upper(), f[3:]
    want = {DISPUTE_MARK: 4, RESOLVE_MARK: 5}.get(mark)
    if want is None or len(rest) != want:
        return None
    try:
        pid = parse_proposal_id(rest[0])
        code = normalize_donor_code(rest[1])
    except MemoError:
        return None
    word = rest[2].lower()
    m = _VOTE_KEY_RE.match(rest[-1].upper())
    if not m or word not in (DISPUTE_REASONS if mark == DISPUTE_MARK else RESOLUTIONS):
        return None
    text = ""
    if mark == RESOLVE_MARK:
        seal = rest[3]
        if seal.lower() == NO_SEAL:
            text = NO_SEAL
        elif seal[:5].upper() == "MOR1:" and _SEAL_FIELD_RE.match("MOR1:" + seal[5:].lower()):
            text = "MOR1:" + seal[5:].lower()
        else:
            return None
    return ParsedMemo("dispute" if mark == DISPUTE_MARK else "resolve", slug, code, text, raw, proposal_id=pid,
                      choice=word, vote_level=int(m.group(1)), vote_key=m.group(2))


_DROP_CATEGORIES = {"Cc", "Cf", "Co", "Cs", "Cn"}


def display_text(text: str, limit: int = MEMO_MAX_BYTES) -> str:
    """Memo text made safe to show: no control, format (bidi, zero-width) or unassigned
    characters, whitespace collapsed to single spaces, at most ``limit`` characters.

    Only for display (the ``note`` column); ``memo_raw`` keeps the exact chain bytes.
    HTML escaping stays the job of whoever renders it.
    """
    out = []
    for ch in str(text or ""):
        if ch.isspace():
            out.append(" ")
        elif unicodedata.category(ch) not in _DROP_CATEGORIES:
            out.append(ch)
    return " ".join("".join(out).split())[:limit]


def normalize_vote_key(key: str) -> str:
    """16 Crockford chars; accepts lower case, hyphens, spaces and O/I/L typos."""
    if not isinstance(key, str):
        raise MemoError("vote key must be a string")
    k = key.strip().upper().translate(_NORMALIZE)
    if len(k) != VOTE_KEY_LEN or any(ch not in CROCKFORD for ch in k):
        raise MemoError(f"vote key must be {VOTE_KEY_LEN} Crockford base32 characters")
    return k


# --- parsing ---------------------------------------------------------------


def memo_to_text(memo: str | bytes | None) -> str:
    """Turn a raw memo (512-byte field, hex-less bytes or str) into text.

    Per ZIP 302, a first byte 0xF6 means "no memo" and bytes >= 0xF5 mark
    non-text memos; both become an empty string. Trailing NULs are removed.
    """
    if memo is None:
        return ""
    if isinstance(memo, (bytes, bytearray, memoryview)):
        b = bytes(memo)
        if not b or b[0] >= 0xF5:
            return ""
        return b.rstrip(b"\x00").decode("utf-8", errors="replace")
    if isinstance(memo, str):
        return memo.rstrip("\x00")
    return ""


def _over_field(memo: str | bytes | None, text: str) -> bool:
    if isinstance(memo, (bytes, bytearray, memoryview)):
        return len(bytes(memo).rstrip(b"\x00")) > MEMO_MAX_BYTES
    return len(text.encode("utf-8", "surrogatepass")) > MEMO_MAX_BYTES


def parse_memo(memo: str | bytes | None) -> ParsedMemo:
    """Parse any memo. Never raises."""
    try:
        raw = memo_to_text(memo)
    except Exception:  # pragma: no cover - defensive, memo_to_text is total
        raw = ""
    stripped = raw.strip()
    if not stripped:
        return ParsedMemo("empty", None, None, "", raw)
    if _over_field(memo, raw):
        # a Zcash memo field holds 512 bytes: a longer "memo" did not come from the chain
        # (a broken or hostile source), so it credits nobody
        return ParsedMemo("foreign", None, None, stripped, raw)
    parts = stripped.split(SEP, 3)
    if len(parts) < 3 or not all(p.isascii() for p in parts[:3]) or parts[0].strip(_ASCII_WS).upper() != PREFIX:
        return ParsedMemo("foreign", None, None, stripped, raw)
    slug = parts[1].strip(_ASCII_WS).lower()
    marker = parts[2].strip(_ASCII_WS)
    text = parts[3].strip() if len(parts) == 4 else ""
    if not SLUG_RE.match(slug):
        return ParsedMemo("foreign", None, None, stripped, raw)
    if marker.upper() == SPEND_MARK:
        ref = _SPEND_REF_RE.match(text)
        if ref:
            return ParsedMemo("spend", slug, None, ref.group(2).strip(), raw, proposal_id=int(ref.group(1)))
        return ParsedMemo("spend", slug, None, text, raw)
    if marker.upper() == VOTE_MARK:
        return _parse_vote(slug, text, stripped, raw)
    if marker.upper() == ANCHOR_MARK:
        return _parse_anchor(slug, text, stripped, raw)
    if marker.upper() == DELEG_MARK:
        return _parse_deleg(slug, text, stripped, raw)
    if marker.upper() in (VETO_MARK, REPORT_MARK):
        return _parse_fund_note(marker.upper(), slug, text, stripped, raw)
    try:
        code = normalize_donor_code(marker)
    except MemoError:
        return ParsedMemo("foreign", slug, None, stripped, raw)
    return ParsedMemo("donation", slug, code, text, raw)


def _parse_anchor(slug: str, rest: str, stripped: str, raw: str) -> ParsedMemo:
    """``P<id>|<64 lower-case hex>``; anything else is 'foreign' for this campaign."""
    f = [x.strip(_ASCII_WS) for x in rest.split(SEP)]
    try:
        if len(f) != 2 or not rest.isascii() or not _DIGEST_RE.match(f[1]):
            raise MemoError("anchor memo needs P<id>|<sha256 hex>")
        pid = parse_proposal_id(f[0])
    except MemoError:
        return ParsedMemo("foreign", slug, None, stripped, raw)
    return ParsedMemo("anchor", slug, None, f[1], raw, proposal_id=pid)


def _parse_fund_note(marker: str, slug: str, rest: str, stripped: str, raw: str) -> ParsedMemo:
    """VETO ``P<id>|<sha256 hex>`` or RPT ``P<id>|M<n>|<sha256 hex>``; anything else is 'foreign'."""
    f = [x.strip(_ASCII_WS) for x in rest.split(SEP)]
    want = 2 if marker == VETO_MARK else 3
    try:
        if len(f) != want or not rest.isascii() or not _DIGEST_RE.match(f[-1]):
            raise MemoError(f"{marker} memo needs P<id>|{'M<n>|' if want == 3 else ''}<sha256 hex>")
        pid = parse_proposal_id(f[0])
        ms = None
        if want == 3:
            m = _MILESTONE_REF_RE.match(f[1])
            if not m:
                raise MemoError("bad milestone")
            ms = int(m.group(1))
    except MemoError:
        return ParsedMemo("foreign", slug, None, stripped, raw)
    if marker == VETO_MARK:
        return ParsedMemo("veto", slug, None, f[-1], raw, proposal_id=pid)
    return ParsedMemo("report", slug, None, f[-1], raw, proposal_id=pid, milestone=ms)


def _parse_deleg(slug: str, rest: str, stripped: str, raw: str) -> ParsedMemo:
    """``<code>|<delegate code or none>|<level>.<key>``; malformed, or a code naming itself, is 'foreign'."""
    f = [x.strip(_ASCII_WS) for x in rest.split(SEP)]
    try:
        if not rest.isascii() or len(f) != 3:
            raise MemoError("deleg memo needs 3 fields after DELEG")
        code = normalize_donor_code(f[0])
        to = None if f[1].lower() == REVOKE else normalize_donor_code(f[1])
        if to == code:
            raise MemoError("self delegation")
        m = _VOTE_KEY_RE.match(f[2].upper())
        if not m:
            raise MemoError("bad vote key")
    except MemoError:
        return ParsedMemo("foreign", slug, None, stripped, raw)
    return ParsedMemo("deleg", slug, code, "", raw, vote_level=int(m.group(1)), vote_key=m.group(2), delegate_code=to)


def _parse_vote(slug: str, rest: str, stripped: str, raw: str) -> ParsedMemo:
    """``P<id>|<code>|<yes|no|abstain|for|against>|<level>.<key>``; anything malformed is 'foreign' for this campaign."""
    f = [x.strip(_ASCII_WS) for x in rest.split(SEP)]
    try:
        if not rest.isascii():
            raise MemoError("vote fields must be ASCII")
        if len(f) != 4:
            raise MemoError("vote memo needs 4 fields after VOTE")
        pid = parse_proposal_id(f[0])
        code = normalize_donor_code(f[1])
        choice = f[2].lower()
        choice = CHOICE_ALIASES.get(choice, choice)
        if choice not in CHOICES:
            raise MemoError("bad choice")
        m = _VOTE_KEY_RE.match(f[3].upper())
        if not m:
            raise MemoError("bad vote key")
    except MemoError:
        return ParsedMemo("foreign", slug, None, stripped, raw)
    return ParsedMemo(
        "vote", slug, code, "", raw, proposal_id=pid, choice=choice, vote_level=int(m.group(1)), vote_key=m.group(2)
    )
