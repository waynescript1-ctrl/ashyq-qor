"""Zcash Name Service: does a fund's name point at the fund's published address?

A name is resolved by a third-party JSON-RPC server, so its answer is checked before use and is
only ever compared with the address the fund publishes, never used in its place. If the resolver
cannot be reached or answers something unexpected, the result is ``unavailable``: not a match
and not a mismatch.

``resolve`` sends the name to the server. Only the standard library is used (urllib).
"""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.request
from dataclasses import dataclass, replace
from typing import Any, Callable, Literal

from .address import AddressError, Network, classify

TESTNET_URL = "https://light.zcash.me/zns-testnet"
TIMEOUT = 5.0
MAX_REPLY_BYTES = 64 * 1024

_NAME_RE = re.compile(r"[a-z0-9]{1,62}")
_SUFFIXES = (".zec", ".zcash")

# (url, request body, timeout in seconds) -> response body; raises OSError when unreachable
Transport = Callable[[str, bytes, float], bytes]


class ZnsNameError(ValueError):
    """The string is not a valid ZNS name."""


@dataclass(frozen=True)
class ZnsResolution:
    name: str
    status: Literal["found", "not_found", "unavailable"]
    address: str | None = None
    height: int | None = None
    expires_at: int | None = None  # unix seconds; None when the resolver gives no expiry
    detail: str = ""
    registry_key: str | None = None  # viewing key the resolver reports (status); None when not asked


@dataclass(frozen=True)
class ZnsBinding:
    status: Literal["match", "mismatch", "unavailable", "not_configured"]
    detail: str


def normalize(name: str) -> str:
    """``" Baspana.ZEC "`` -> ``"baspana"``. Raises ZnsNameError for anything outside [a-z0-9]."""
    n = name.strip().lower()
    for suffix in _SUFFIXES:
        if n.endswith(suffix):
            n = n[: -len(suffix)]
            break
    if not _NAME_RE.fullmatch(n):
        raise ZnsNameError(f"invalid ZNS name {name!r}: use 1-62 letters a-z and digits")
    return n


def http_transport(url: str, body: bytes, timeout: float) -> bytes:
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (configured URL)
        return resp.read(MAX_REPLY_BYTES + 1)


def _int(value: Any, field: str) -> int | None:
    """The resolver sends ``height`` as a number and ``expires_at`` as a decimal string."""
    if value is None:
        return None
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 20:
        return int(value)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise ValueError(f"bad {field}")


def _parse(raw: bytes, name: str, request_id: int, network: Network | None) -> ZnsResolution:
    """Validate a ``resolve`` reply. Raises ValueError with a readable reason."""
    if len(raw) > MAX_REPLY_BYTES:
        raise ValueError("reply is too large")
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("reply is not JSON") from None
    if not isinstance(doc, dict) or doc.get("id") != request_id:
        raise ValueError("reply is not an answer to this request")
    if doc.get("error") is not None:
        err = doc["error"]
        raise ValueError(f"resolver error {err.get('code') if isinstance(err, dict) else ''}".strip())
    if "result" not in doc:
        raise ValueError("reply has no result")
    rec = doc["result"]
    if rec is None:
        return ZnsResolution(name, "not_found", detail="name is not registered")
    if not isinstance(rec, dict) or rec.get("name") != name:
        raise ValueError("record is for another name")
    address = rec.get("address")
    try:
        info = classify(address)  # type: ignore[arg-type]
    except AddressError as e:
        raise ValueError(f"bad address: {e}") from None
    if network is not None and info.network != network:
        raise ValueError(f"address is for {info.network}net, expected {network}net")
    return ZnsResolution(name, "found", info.address, _int(rec.get("height"), "height"),
                         _int(rec.get("expires_at"), "expires_at"))


class ZnsClient:
    def __init__(self, url: str = TESTNET_URL, *, network: Network | None = "test",
                 timeout: float = TIMEOUT, transport: Transport = http_transport,
                 check_registry: bool = False):
        self.url = url
        self.check_registry = check_registry
        self.network = network
        self.timeout = timeout
        self._transport = transport
        self._id = 0

    def _call(self, method: str, params: dict[str, Any]) -> tuple[int, bytes]:
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method,
                           "params": params}).encode()
        return self._id, self._transport(self.url, body, self.timeout)

    def _registry_key(self) -> str:
        """The viewing key the resolver says its registry is scanned with (``status``)."""
        rid, raw = self._call("status", {})
        if len(raw) > MAX_REPLY_BYTES:
            raise ValueError("reply is too large")
        try:
            doc = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError("reply is not JSON") from None
        res = doc.get("result") if isinstance(doc, dict) and doc.get("id") == rid else None
        key = res.get("viewing_key") if isinstance(res, dict) else None
        if not isinstance(key, str) or not key or len(key) > 1024:
            raise ValueError("status has no viewing key")
        return key

    def resolve(self, name: str) -> ZnsResolution:
        """Look a name up. Raises ZnsNameError for an invalid name; any failure of the resolver
        is returned as ``unavailable``. With ``check_registry`` the registry key is read too."""
        name = normalize(name)
        try:
            rid, raw = self._call("resolve", {"query": name})
        except (OSError, http.client.HTTPException) as e:
            return ZnsResolution(name, "unavailable", detail=f"resolver unreachable: {e}")
        try:
            res = _parse(raw, name, rid, self.network)
            if self.check_registry:
                res = replace(res, registry_key=self._registry_key())
            return res
        except (OSError, http.client.HTTPException) as e:
            return ZnsResolution(name, "unavailable", detail=f"resolver unreachable: {e}")
        except ValueError as e:
            return ZnsResolution(name, "unavailable", detail=f"unusable reply: {e}")


def zns_binding(name: str | None, fund_address: str, resolution: ZnsResolution | None,
                *, registry_key: str | None = None, now: float | None = None) -> ZnsBinding:
    """Compare what ``name`` resolved to with the fund's published address. No I/O.

    ``match`` needs a usable answer for this very name and an identical address. A name that is
    not registered is a ``mismatch``: the fund claims a name that does not lead to it.
    An expired name (``expires_at`` not in the future) is a ``mismatch``. With ``registry_key``
    (the key the fund pinned) the resolver must report exactly that key, otherwise ``mismatch``;
    a resolution that did not read the key is ``unavailable``.
    """
    if not name or not name.strip():
        return ZnsBinding("not_configured", "the fund has no ZNS name")
    try:
        name = normalize(name)
    except ZnsNameError as e:
        return ZnsBinding("mismatch", str(e))
    if resolution is None or resolution.name != name:
        return ZnsBinding("unavailable", f"{name}.zec was not resolved")
    if resolution.status == "not_found":
        return ZnsBinding("mismatch", f"{name}.zec is not registered")
    if resolution.status != "found" or not resolution.address:
        return ZnsBinding("unavailable", f"{name}.zec not checked: {resolution.detail}")
    if registry_key is not None:
        if resolution.registry_key is None:
            return ZnsBinding("unavailable", f"{name}.zec: the registry key was not read")
        if resolution.registry_key != registry_key:
            return ZnsBinding("mismatch", f"{name}.zec: the resolver uses another registry key")
    if resolution.expires_at is not None and resolution.expires_at <= (time.time() if now is None else now):
        return ZnsBinding("mismatch", f"{name}.zec has expired")
    if resolution.address != fund_address:
        return ZnsBinding("mismatch", f"{name}.zec points to another address: {resolution.address}")
    return ZnsBinding("match", f"{name}.zec points to the fund's address")


class ZnsPayError(ValueError):
    """The name cannot be turned into a payment link; the message says why."""


def name_payment_uri(client: ZnsClient, name: str, amount_zat: int | None = None,
                     memo: str | bytes | None = None, *, expected_address: str | None = None,
                     registry_key: str | None = None, now: float | None = None) -> str:
    """ZIP 321 link for a fund given by name: resolve -> address -> ``zcash:`` URI.

    Refuses (ZnsPayError) when the name is not registered, expired, the resolver is down or uses
    another registry key, and, if ``expected_address`` (the fund's published address) is given,
    when the name points anywhere else. Nothing is guessed: no link is better than a wrong one.
    """
    from .zip321 import Zip321Error, payment_uri

    try:
        name = normalize(name)
    except ZnsNameError as e:
        raise ZnsPayError(str(e)) from None
    res = client.resolve(name)
    check_against = expected_address or res.address or ""
    b = zns_binding(name, check_against, res, registry_key=registry_key, now=now)
    if b.status != "match":
        raise ZnsPayError(b.detail)
    assert res.address
    try:
        return payment_uri(res.address, amount_zat, memo)
    except Zip321Error as e:
        raise ZnsPayError(str(e)) from None
