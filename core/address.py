"""Lightweight Zcash address and viewing-key classification.

Checks the encoding (prefix/HRP, Bech32 or Bech32m checksum, Base58Check
checksum, payload length) and tells which network the address belongs to and
whether it can receive a memo. It does not decode Unified Address receivers
(no F4Jumble), so a checksum-valid but structurally broken UA will pass; the
wallet that builds the transaction is the final authority.

Memos can only be delivered to shielded receivers, so transparent (t1/t3/tm/t2)
and TEX addresses are rejected for memo payments.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal

from . import bech32
from .bech32 import Bech32Error, Encoding

Network = Literal["main", "test", "regtest"]
Kind = Literal["unified", "sapling", "transparent", "tex"]

_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_MAP = {c: i for i, c in enumerate(_B58_ALPHABET)}

# Bech32 / Bech32m human-readable parts: hrp -> (kind, network, encoding)
_BECH_HRPS: dict[str, tuple[Kind, Network, Encoding]] = {
    "u": ("unified", "main", Encoding.BECH32M),
    "utest": ("unified", "test", Encoding.BECH32M),
    "uregtest": ("unified", "regtest", Encoding.BECH32M),
    # ZIP 316 Revision 2 (draft) prefixes
    "zu": ("unified", "main", Encoding.BECH32M),
    "zutest": ("unified", "test", Encoding.BECH32M),
    "tu": ("unified", "main", Encoding.BECH32M),
    "tutest": ("unified", "test", Encoding.BECH32M),
    "zs": ("sapling", "main", Encoding.BECH32),
    "ztestsapling": ("sapling", "test", Encoding.BECH32),
    "zregtestsapling": ("sapling", "regtest", Encoding.BECH32),
    "tex": ("tex", "main", Encoding.BECH32M),
    "textest": ("tex", "test", Encoding.BECH32M),
    "texregtest": ("tex", "regtest", Encoding.BECH32M),
}

# Base58Check 2-byte version prefixes for transparent addresses
_T_PREFIXES: dict[bytes, tuple[Network, str]] = {
    bytes.fromhex("1cb8"): ("main", "p2pkh"),  # t1
    bytes.fromhex("1cbd"): ("main", "p2sh"),  # t3
    bytes.fromhex("1d25"): ("test", "p2pkh"),  # tm
    bytes.fromhex("1cba"): ("test", "p2sh"),  # t2
}
_SPROUT_PREFIXES = {bytes.fromhex("169a"), bytes.fromhex("16b6")}  # zc, zt

_VK_HRPS: dict[str, tuple[str, Network]] = {
    "uview": ("ufvk", "main"),
    "uviewtest": ("ufvk", "test"),
    "uviewregtest": ("ufvk", "regtest"),
    "uivk": ("uivk", "main"),
    "uivktest": ("uivk", "test"),
    "uivkregtest": ("uivk", "regtest"),
    "uvf": ("ufvk", "main"),
    "uvftest": ("ufvk", "test"),
    "uvi": ("uivk", "main"),
    "uvitest": ("uivk", "test"),
    "zxviews": ("sapling_efvk", "main"),
    "zxviewtestsapling": ("sapling_efvk", "test"),
    "zxviewregtestsapling": ("sapling_efvk", "regtest"),
}

UA_MIN_BYTES = 38
UA_MAX_BYTES = 4_194_368
MAX_ADDRESS_CHARS = 8192


class AddressError(ValueError):
    """Raised when a string is not an acceptable Zcash address."""


@dataclass(frozen=True)
class AddressInfo:
    address: str
    kind: Kind
    network: Network
    supports_memo: bool
    detail: str = ""


@dataclass(frozen=True)
class ViewingKeyInfo:
    key: str
    kind: str  # "ufvk" | "uivk" | "sapling_efvk"
    network: Network


def _b58decode(s: str) -> bytes:
    n = 0
    for ch in s:
        try:
            n = n * 58 + _B58_MAP[ch]
        except KeyError:
            raise AddressError(f"invalid Base58 character {ch!r}") from None
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\x00" * pad + raw


def _b58check_decode(s: str) -> bytes:
    raw = _b58decode(s)
    if len(raw) < 5:
        raise AddressError("Base58Check payload too short")
    body, check = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != check:
        raise AddressError("Base58Check checksum mismatch")
    return body


def _b58encode(raw: bytes) -> str:
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58_ALPHABET[r] + out
    pad = len(raw) - len(raw.lstrip(b"\x00"))
    return "1" * pad + out


def b58check_encode(body: bytes) -> str:
    """Encode bytes with Base58Check (used by tests and fixtures)."""
    return _b58encode(body + hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4])


def _classify_transparent(addr: str) -> AddressInfo:
    body = _b58check_decode(addr)
    prefix, payload = body[:2], body[2:]
    if prefix in _SPROUT_PREFIXES:
        raise AddressError("Sprout addresses are not supported")
    if prefix not in _T_PREFIXES:
        raise AddressError("unknown Base58Check address prefix")
    if len(payload) != 20:
        raise AddressError(f"transparent address payload must be 20 bytes, got {len(payload)}")
    network, script = _T_PREFIXES[prefix]
    return AddressInfo(addr, "transparent", network, supports_memo=False, detail=script)


def classify(address: str) -> AddressInfo:
    """Classify a Zcash address. Raises AddressError with a readable reason."""
    if not isinstance(address, str) or not address:
        raise AddressError("address is empty")
    addr = address.strip()
    if addr != address:
        raise AddressError("address has surrounding whitespace")
    if len(addr) > MAX_ADDRESS_CHARS:
        raise AddressError("address is too long")
    if not addr.isascii() or not addr.isalnum():
        raise AddressError("address may contain only ASCII letters and digits")

    lower = addr.lower()
    sep = lower.rfind("1")
    hrp = lower[:sep] if sep > 0 else ""
    if hrp in _VK_HRPS:
        raise AddressError("this is a viewing key, not a payment address")
    if hrp in _BECH_HRPS:
        kind, network, expected_enc = _BECH_HRPS[hrp]
        try:
            _, payload, enc = bech32.decode(addr)
        except Bech32Error as e:
            raise AddressError(f"invalid {kind} address: {e}") from None
        if enc is not expected_enc:
            raise AddressError(f"invalid {kind} address: wrong checksum variant ({enc.name})")
        if kind == "sapling" and len(payload) != 43:
            raise AddressError(f"Sapling address payload must be 43 bytes, got {len(payload)}")
        if kind == "tex" and len(payload) != 20:
            raise AddressError(f"TEX address payload must be 20 bytes, got {len(payload)}")
        if kind == "unified" and not (UA_MIN_BYTES <= len(payload) <= UA_MAX_BYTES):
            raise AddressError("Unified Address has an invalid length")
        return AddressInfo(addr, kind, network, supports_memo=kind in ("unified", "sapling"))

    if addr.startswith(("t1", "t3", "tm", "t2")):
        return _classify_transparent(addr)
    if all(ch in _B58_MAP for ch in addr):
        try:
            return _classify_transparent(addr)
        except AddressError as e:
            if "Sprout" in str(e) or "bytes" in str(e):
                raise
    raise AddressError("unrecognised Zcash address prefix")


def network_name(name: str | None) -> Network | None:
    """``testnet``/``test`` -> ``test``, ``mainnet``/``main`` -> ``main``, ``regtest``; None/'' -> None."""
    if not name:
        return None
    n = str(name).strip().lower()
    n = {"mainnet": "main", "testnet": "test"}.get(n, n)
    if n not in ("main", "test", "regtest"):
        raise AddressError(f"unknown network {name!r}")
    return n  # type: ignore[return-value]


def is_valid(address: str, network: Network | None = None) -> bool:
    try:
        info = classify(address)
    except AddressError:
        return False
    return network is None or info.network == network


def require_memo_capable(address: str, network: Network | None = None) -> AddressInfo:
    """Return AddressInfo for a shielded address or raise AddressError."""
    info = classify(address)
    if network is not None and info.network != network:
        raise AddressError(f"address is for {info.network}net, expected {network}net")
    if not info.supports_memo:
        raise AddressError(
            f"{info.kind} addresses cannot receive memos; use a shielded (Unified or Sapling) address"
        )
    return info


def classify_viewing_key(key: str) -> ViewingKeyInfo:
    """Recognise a Unified/Sapling viewing key by HRP and checksum."""
    if not isinstance(key, str) or not key or key.strip() != key:
        raise AddressError("viewing key is empty or has whitespace")
    try:
        hrp, _payload, _enc = bech32.decode(key)
    except Bech32Error as e:
        raise AddressError(f"invalid viewing key: {e}") from None
    if hrp not in _VK_HRPS:
        raise AddressError(f"unknown viewing key prefix {hrp!r}")
    kind, network = _VK_HRPS[hrp]
    return ViewingKeyInfo(key, kind, network)


def fund_use_warnings(address: str) -> list[str]:
    """Warnings (never errors) for an address a donor gives us, e.g. for a refund or a ZIP 321 link.

    The fund uses Orchard-only Unified Addresses. Sapling-only and transparent addresses are not
    used by the fund, and after NU8 (ZIP 280) nothing can be paid into Sapling. A Unified Address
    passes without a warning: its receivers are hidden by F4Jumble, which this module does not undo,
    so a Sapling receiver inside one cannot be seen here.
    """
    try:
        info = classify(address)
    except AddressError:
        return []
    if info.kind == "sapling":
        return ["Sapling-only address: the fund does not use Sapling, and after NU8 new funds cannot be "
                "paid into Sapling; use an Orchard-capable Unified Address."]
    if info.kind in ("transparent", "tex"):
        return [f"{info.kind} address: the fund does not use transparent addresses (no memo, no privacy); "
                "use an Orchard-capable Unified Address."]
    return []
