"""Which address a request comes from, for rate limits: X-Forwarded-For only from named proxies.

``TRUSTED_PROXIES`` is an explicit list of proxy addresses or networks
(``127.0.0.1,10.0.0.0/8,::1``). Empty (the default) trusts no proxy: the rate limiter sees the
TCP peer, and an ``X-Forwarded-For`` header is ignored, so a visitor cannot pick their own bucket
by sending one. ``*`` is refused: name the proxy.

When the peer is a trusted proxy, the client is the rightmost address in ``X-Forwarded-For``
that is not itself a trusted proxy. Everything to the left of it was written by the client and
proves nothing. A malformed entry at that position falls back to the proxy's own address.
"""

from __future__ import annotations

import ipaddress
from typing import Iterable

Net = ipaddress.IPv4Network | ipaddress.IPv6Network
MAX_HOPS = 32  # longer chains are cut from the left: those entries are client-written anyway


def parse_trusted(spec: str | None) -> tuple[Net, ...]:
    out: list[Net] = []
    for part in (spec or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if part == "*":
            raise ValueError("TRUSTED_PROXIES='*' would let every visitor choose their rate-limit bucket; "
                             "list the proxy addresses")
        try:
            out.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            raise ValueError(f"TRUSTED_PROXIES: {part!r} is not an IP address or network") from None
    return tuple(out)


def _ip(s: str):
    s = s.strip()
    if s.startswith("[") and "]" in s:  # [v6]:port
        s = s[1:s.index("]")]
    elif s.count(":") == 1:  # v4:port
        s = s.split(":", 1)[0]
    try:
        return ipaddress.ip_address(s)
    except ValueError:
        return None


def _trusted(addr, trusted: tuple[Net, ...]) -> bool:
    if addr is None:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return any(addr.version == n.version and addr in n for n in trusted)


def client_ip(peer: str | None, forwarded_for: Iterable[str], trusted: tuple[Net, ...]) -> str:
    peer = peer or "?"
    if not trusted or not _trusted(_ip(peer), trusted):
        return peer
    hops = [h.strip() for value in forwarded_for for h in value.split(",") if h.strip()][-MAX_HOPS:]
    for hop in reversed(hops):
        addr = _ip(hop)
        if addr is None:
            return peer
        if not _trusted(addr, trusted):
            return str(addr.ipv4_mapped or addr) if getattr(addr, "ipv4_mapped", None) else str(addr)
    return str(_ip(hops[0])) if hops else peer
