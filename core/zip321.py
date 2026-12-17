"""ZIP 321 payment request URIs (``zcash:``), build and parse.

Spec: https://zips.z.cash/zip-0321

* amounts are decimal ZEC with at most 8 fractional digits, converted to/from
  integer zatoshi without floats;
* memos are base64url without padding, at most 512 bytes decoded, and only
  allowed for shielded addresses;
* label/message are percent-encoded UTF-8 (``qchar``);
* multiple payments use ``paramindex`` suffixes ``.1`` .. ``.9999``;
* unknown ``req-`` parameters make the URI invalid, other unknown parameters
  are kept in ``Payment.other`` and otherwise ignored.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote_to_bytes

from . import address as addr_mod
from .models import MAX_MONEY_ZAT, ZAT_PER_ZEC

SCHEME = "zcash:"
MEMO_MAX_BYTES = 512

_AMOUNT_RE = re.compile(r"^([0-9]+)(?:\.([0-9]{1,8}))?$")
_B64URL_RE = re.compile(r"^[A-Za-z0-9_-]*$")
_ADDR_RE = re.compile(r"^[A-Za-z0-9]+$")
_PARAM_KEY_RE = re.compile(r"^(?P<name>[A-Za-z][A-Za-z0-9+-]*)(?:\.(?P<idx>[1-9][0-9]{0,3}))?$")
_QCHAR_RE = re.compile(r"^(?:[A-Za-z0-9\-._~!$'()*+,;:@]|%[0-9A-Fa-f]{2})*$")
# characters left unescaped when building qchar values (unreserved + safe delims)
_QCHAR_SAFE = "-._~!$'()*,;:@"


class Zip321Error(ValueError):
    """The URI (or a value going into one) does not follow ZIP 321."""


@dataclass
class Payment:
    address: str
    amount_zat: int | None = None
    memo: bytes | None = None
    label: str | None = None
    message: str | None = None
    other: dict[str, str | None] = field(default_factory=dict)

    @property
    def memo_text(self) -> str | None:
        if self.memo is None:
            return None
        return self.memo.rstrip(b"\x00").decode("utf-8", errors="replace")


# --- amounts ---------------------------------------------------------------


def zat_to_zec_str(zat: int) -> str:
    """1_50000000 -> '1.5'; 0 -> '0'. No float arithmetic."""
    if isinstance(zat, bool) or not isinstance(zat, int):
        raise Zip321Error("amount must be an integer number of zatoshi")
    if zat < 0:
        raise Zip321Error("amount must not be negative")
    if zat > MAX_MONEY_ZAT:
        raise Zip321Error("amount exceeds 21000000 ZEC")
    whole, frac = divmod(zat, ZAT_PER_ZEC)
    if not frac:
        return str(whole)
    return f"{whole}.{frac:08d}".rstrip("0")


def parse_zec_amount(value: str) -> int:
    """'0.5' -> 50_000_000 zat. Strict ZIP 321 grammar."""
    if not isinstance(value, str):
        raise Zip321Error("amount must be a string")
    m = _AMOUNT_RE.match(value)
    if not m:
        raise Zip321Error(
            f"invalid amount {value!r}: use digits with an optional '.' and 1-8 decimals (e.g. 0.5)"
        )
    whole, frac = m.group(1), m.group(2) or ""
    zat = int(whole) * ZAT_PER_ZEC + int(frac.ljust(8, "0") or "0")
    if zat > MAX_MONEY_ZAT:
        raise Zip321Error("amount exceeds 21000000 ZEC")
    return zat


# --- memo ------------------------------------------------------------------


def encode_memo(memo: bytes | str) -> str:
    data = memo.encode("utf-8") if isinstance(memo, str) else bytes(memo)
    if len(data) > MEMO_MAX_BYTES:
        raise Zip321Error(f"memo is {len(data)} bytes; the limit is {MEMO_MAX_BYTES}")
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def decode_memo(value: str) -> bytes:
    if not _B64URL_RE.match(value):
        raise Zip321Error("memo must be base64url without padding ('+', '/', '=' are not allowed)")
    if len(value) % 4 == 1:
        raise Zip321Error("memo has an impossible base64url length")
    data = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if base64.urlsafe_b64encode(data).decode("ascii").rstrip("=") != value:
        raise Zip321Error("memo is not canonical base64url")
    if len(data) > MEMO_MAX_BYTES:
        raise Zip321Error(f"memo decodes to {len(data)} bytes; the limit is {MEMO_MAX_BYTES}")
    return data


# --- qchar -----------------------------------------------------------------


def _qencode(text: str) -> str:
    return quote(text, safe=_QCHAR_SAFE)


def _qdecode(value: str, what: str) -> str:
    if not _QCHAR_RE.match(value):
        raise Zip321Error(f"{what} contains characters that must be percent-encoded")
    try:
        return unquote_to_bytes(value).decode("utf-8")
    except UnicodeDecodeError:
        raise Zip321Error(f"{what} is not valid UTF-8 after percent-decoding") from None


# --- build -----------------------------------------------------------------


def _check_address(address: str, validate: bool) -> addr_mod.AddressInfo | None:
    if not isinstance(address, str) or not _ADDR_RE.match(address):
        raise Zip321Error("address must be non-empty ASCII letters and digits")
    if not validate:
        return None
    try:
        return addr_mod.classify(address)
    except addr_mod.AddressError as e:
        raise Zip321Error(f"invalid address: {e}") from None


def _payment_params(p: Payment, suffix: str, validate: bool, include_address: bool) -> list[str]:
    info = _check_address(p.address, validate)
    out: list[str] = []
    if include_address:
        out.append(f"address{suffix}={p.address}")
    if p.amount_zat is not None:
        out.append(f"amount{suffix}={zat_to_zec_str(p.amount_zat)}")
    if p.memo is not None:
        if info is not None and not info.supports_memo:
            raise Zip321Error(f"{info.kind} address cannot receive a memo")
        out.append(f"memo{suffix}={encode_memo(p.memo)}")
    # an empty label/message ("label=") is refused by Zodl's parser: leave it out instead
    if p.label:
        out.append(f"label{suffix}={_qencode(p.label)}")
    if p.message:
        out.append(f"message{suffix}={_qencode(p.message)}")
    for key, val in p.other.items():
        if not re.match(r"^[A-Za-z][A-Za-z0-9+-]*$", key) or key.lower().startswith("req-"):
            raise Zip321Error(f"cannot emit extra parameter {key!r}")
        out.append(f"{key}{suffix}" if val is None else f"{key}{suffix}={_qencode(val)}")
    return out


def build_uri(payments: Payment | list[Payment], *, validate_addresses: bool = True) -> str:
    """Build a ZIP 321 URI. One payment puts the address in the hier-part."""
    plist = [payments] if isinstance(payments, Payment) else list(payments)
    if not plist:
        raise Zip321Error("at least one payment is required")
    if len(plist) > 10_000:
        raise Zip321Error("too many payments")
    if len(plist) == 1:
        params = _payment_params(plist[0], "", validate_addresses, include_address=False)
        return SCHEME + plist[0].address + ("?" + "&".join(params) if params else "")
    params = []
    for i, p in enumerate(plist):
        params += _payment_params(p, f".{i}" if i else "", validate_addresses, include_address=True)
    return SCHEME + "?" + "&".join(params)


def payment_uri(
    address: str,
    amount_zat: int | None = None,
    memo: str | bytes | None = None,
    label: str | None = None,
    message: str | None = None,
) -> str:
    """Convenience wrapper for the common single-payment case."""
    m = memo.encode("utf-8") if isinstance(memo, str) else memo
    return build_uri(Payment(address, amount_zat, m, label, message))


# --- parse -----------------------------------------------------------------


def parse_uri(uri: str, *, validate_addresses: bool = True) -> list[Payment]:
    """Parse a ZIP 321 URI into payments ordered by paramindex (empty first)."""
    if not isinstance(uri, str):
        raise Zip321Error("URI must be a string")
    if uri[: len(SCHEME)].lower() != SCHEME:
        raise Zip321Error("URI must start with 'zcash:'")
    rest = uri[len(SCHEME) :]
    if rest.startswith("/"):
        raise Zip321Error("'zcash://' is not allowed; use 'zcash:<address>'")
    if "#" in rest:
        raise Zip321Error("URI fragments are not allowed")
    hier, sep, query = rest.partition("?")
    if not hier and not sep:
        raise Zip321Error("URI has neither an address nor parameters")

    fields: dict[int, dict[str, str | None]] = {}
    if hier:
        if not _ADDR_RE.match(hier):
            raise Zip321Error("address in 'zcash:<address>' must be letters and digits only")
        fields.setdefault(0, {})["address"] = hier

    if sep:
        for part in query.split("&"):
            if part == "":
                continue
            key, eq, value = part.partition("=")
            m = _PARAM_KEY_RE.match(key)
            if not m:
                raise Zip321Error(f"invalid parameter name {key!r}")
            name, idx = m.group("name"), int(m.group("idx") or 0)
            slot = fields.setdefault(idx, {})
            lname = name.lower()
            if lname in slot:
                raise Zip321Error(f"duplicate parameter {key!r}")
            slot[lname] = value if eq else None

    if not fields:
        raise Zip321Error("URI contains no payments")

    payments: list[Payment] = []
    for idx in sorted(fields):
        payments.append(_build_payment(idx, fields[idx], validate_addresses))
    return payments


def _build_payment(idx: int, slot: dict[str, str | None], validate: bool) -> Payment:
    sfx = f".{idx}" if idx else ""
    address = slot.pop("address", None)
    if address is None:
        raise Zip321Error(f"parameters with index '{sfx or '(none)'}' have no address{sfx}=")
    if not _ADDR_RE.match(address):
        raise Zip321Error(f"address{sfx} must be letters and digits only")
    info = _check_address(address, validate)
    p = Payment(address)

    for name in ("amount", "memo", "label", "message"):
        if name in slot and slot[name] is None:
            raise Zip321Error(f"{name}{sfx} needs a value")

    if "req-asset" in slot:
        raise Zip321Error("req-asset (custom asset payments) is not supported by this wallet")
    if (v := slot.pop("amount", None)) is not None:
        p.amount_zat = parse_zec_amount(v)
    if (v := slot.pop("memo", None)) is not None:
        if info is None:  # not validating: still refuse memos to recognisable t-addresses
            try:
                info = addr_mod.classify(address)
            except addr_mod.AddressError:
                info = None
        if info is not None and not info.supports_memo:
            raise Zip321Error(f"memo{sfx} is not allowed for a {info.kind} address")
        p.memo = decode_memo(v)
    if (v := slot.pop("label", None)) is not None:
        p.label = _qdecode(v, f"label{sfx}")
    if (v := slot.pop("message", None)) is not None:
        p.message = _qdecode(v, f"message{sfx}")
    for name, v in slot.items():
        if name.startswith("req-"):
            raise Zip321Error(f"unsupported required parameter '{name}{sfx}'")
        p.other[name] = None if v is None else _qdecode(v, f"{name}{sfx}")
    return p


def donor_warnings(uri: str) -> list[str]:
    """Warnings (not errors) for a ZIP 321 link a donor or caller supplies: Sapling-only and transparent
    recipients are not used by the fund. An unparseable link gives no warnings here (parse_uri reports it)."""
    try:
        payments = parse_uri(uri)
    except Zip321Error:
        return []
    out: list[str] = []
    for p in payments:
        out += addr_mod.fund_use_warnings(p.address)
    return out


# --- wallet compatibility ----------------------------------------------------

# Parameters every wallet we checked understands (Zodl/Zashi Android+iOS, Zingo mobile+PC,
# librustzcash zip321). Zingo refuses a URI with any other parameter name.
WALLET_PARAMS = ("amount", "memo", "label", "message")
# Address prefixes the Zodl parsers know (Kotlin org.zecdev.zip321 / Swift ZcashPaymentURI).
# ZIP 316 revision 2 prefixes (zu, zutest, tu, tutest) are not in their lists yet.
WALLET_HRPS = ("u", "utest", "zs", "ztestsapling")


def wallet_compat_issues(uri: str) -> list[str]:
    """Why a valid ZIP 321 URI may still fail in Zodl (Zashi) or Zingo; [] means none known.

    Checks what the wallets actually accept (infra/README.md, "Wallet QR compatibility"):
    exactly one payment with the address after ``zcash:``, lower-case parameter names from
    :data:`WALLET_PARAMS` only (no ``req-``), no empty values, a ``u``/``utest`` (or Sapling)
    address and a non-zero amount. (Memo only to a shielded address is already enforced by
    :func:`parse_uri`.)
    """
    try:
        payments = parse_uri(uri)
    except Zip321Error as e:
        return [f"not a valid ZIP 321 URI: {e}"]
    issues: list[str] = []
    if not uri.startswith(SCHEME):
        issues.append("scheme is not lower-case 'zcash:' (librustzcash requires it exactly)")
    if len(payments) != 1:
        issues.append(f"{len(payments)} payments: Zodl and Zingo mobile accept only one recipient")
    rest = uri[len(SCHEME):]
    hier, _, query = rest.partition("?")
    if not hier:
        issues.append("address is in an address= parameter, not after 'zcash:'")
    for part in filter(None, query.split("&")):
        key, eq, value = part.partition("=")
        name = key.split(".")[0]
        if name != name.lower():
            issues.append(f"parameter {key!r} is not lower case (librustzcash ignores it)")
        if name.lower() not in WALLET_PARAMS and name.lower() != "address":
            issues.append(f"parameter {key!r} is unknown to Zingo (it refuses the whole URI)")
        if not eq or value == "":
            issues.append(f"parameter {key!r} has an empty value (Zodl refuses it)")
    p = payments[0]
    hrp = p.address.lower().rpartition("1")[0]
    if hrp not in WALLET_HRPS:
        issues.append(f"address prefix {hrp!r} is not known to Zodl's URI parser; use a u/utest address")
    if p.amount_zat == 0:
        issues.append("amount is 0")
    return issues
