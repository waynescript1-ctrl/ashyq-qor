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
import urllib.request
from dataclasses import dataclass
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
                 timeout: float = TIMEOUT, transport: Transport = http_transport):
        self.url = url
        self.network = network
        self.timeout = timeout
        self._transport = transport
        self._id = 0

    def resolve(self, name: str) -> ZnsResolution:
        """Look a name up. Raises ZnsNameError for an invalid name; any failure of the resolver
        is returned as ``unavailable``."""
        name = normalize(name)
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": "resolve",
                           "params": {"query": name}}).encode()
        try:
            raw = self._transport(self.url, body, self.timeout)
        except (OSError, http.client.HTTPException) as e:
            return ZnsResolution(name, "unavailable", detail=f"resolver unreachable: {e}")
        try:
            return _parse(raw, name, self._id, self.network)
        except ValueError as e:
            return ZnsResolution(name, "unavailable", detail=f"unusable reply: {e}")


def zns_binding(name: str | None, fund_address: str,
                resolution: ZnsResolution | None) -> ZnsBinding:
    """Compare what ``name`` resolved to with the fund's published address. No I/O.

    ``match`` needs a usable answer for this very name and an identical address. A name that is
    not registered is a ``mismatch``: the fund claims a name that does not lead to it.
    Expiry is not judged here; see ``ZnsResolution.expires_at``.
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
    if resolution.address != fund_address:
        return ZnsBinding("mismatch", f"{name}.zec points to another address: {resolution.address}")
    return ZnsBinding("match", f"{name}.zec points to the fund's address")
