"""AQ1 memo format and donor codes.

Donation:  ``AQ1|<campaign_slug>|<donor_code>|<optional short text>``
Spend:     ``AQ1|<campaign_slug>|OUT|<receipt text>``

The memo is UTF-8 and at most 512 bytes (a Zcash memo field). Donor codes are
8 random Crockford base32 characters, generated per payment request and never
linked to a person.

Parsing is tolerant: memos written by other wallets or by hand never raise,
they come back as ``kind="foreign"`` with empty fields.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from typing import Literal

MEMO_MAX_BYTES = 512
PREFIX = "AQ1"
SPEND_MARK = "OUT"
SEP = "|"

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_CHECK_SYMBOLS = CROCKFORD + "*~$=U"
DONOR_CODE_LEN = 8

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?$")
_CODE_RE = re.compile(rf"^[{CROCKFORD}]{{{DONOR_CODE_LEN}}}$")
_NORMALIZE = str.maketrans({"I": "1", "L": "1", "O": "0", "-": None, " ": None})

MemoKind = Literal["donation", "spend", "foreign", "empty"]


class MemoError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedMemo:
    kind: MemoKind
    campaign_slug: str | None
    donor_code: str | None
    text: str
    raw: str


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


def _fit(prefix: str, text: str, truncate: bool) -> str:
    memo = prefix + text
    if len(memo.encode("utf-8")) <= MEMO_MAX_BYTES:
        return memo
    if not truncate:
        raise MemoError(f"memo is {len(memo.encode('utf-8'))} bytes; the limit is {MEMO_MAX_BYTES}")
    budget = MEMO_MAX_BYTES - len(prefix.encode("utf-8"))
    if budget < 0:
        raise MemoError("memo prefix alone exceeds the limit")
    cut = text.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    return prefix + cut.rstrip()


def validate_slug(slug: str) -> str:
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise MemoError("campaign slug must be 1-48 chars of a-z, 0-9 and '-' (not at the ends)")
    return slug


def donation_memo(campaign_slug: str, donor_code: str, text: str = "", *, truncate: bool = False) -> str:
    validate_slug(campaign_slug)
    code = normalize_donor_code(donor_code)
    return _fit(SEP.join((PREFIX, campaign_slug, code, "")), _clean_text(text), truncate)


def spend_memo(campaign_slug: str, receipt_text: str, *, truncate: bool = False) -> str:
    validate_slug(campaign_slug)
    text = _clean_text(receipt_text)
    if not text:
        raise MemoError("a spend memo needs a receipt text")
    return _fit(SEP.join((PREFIX, campaign_slug, SPEND_MARK, "")), text, truncate)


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


def parse_memo(memo: str | bytes | None) -> ParsedMemo:
    """Parse any memo. Never raises."""
    try:
        raw = memo_to_text(memo)
    except Exception:  # pragma: no cover - defensive, memo_to_text is total
        raw = ""
    stripped = raw.strip()
    if not stripped:
        return ParsedMemo("empty", None, None, "", raw)
    parts = stripped.split(SEP, 3)
    if len(parts) < 3 or parts[0].strip().upper() != PREFIX:
        return ParsedMemo("foreign", None, None, stripped, raw)
    slug = parts[1].strip().lower()
    marker = parts[2].strip()
    text = parts[3].strip() if len(parts) == 4 else ""
    if not SLUG_RE.match(slug):
        return ParsedMemo("foreign", None, None, stripped, raw)
    if marker.upper() == SPEND_MARK:
        return ParsedMemo("spend", slug, None, text, raw)
    try:
        code = normalize_donor_code(marker)
    except MemoError:
        return ParsedMemo("foreign", slug, None, stripped, raw)
    return ParsedMemo("donation", slug, code, text, raw)
