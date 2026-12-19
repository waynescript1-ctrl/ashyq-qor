"""In-memory token buckets per (endpoint group, client address).

Only kept in memory, never logged; idle buckets are dropped, so the server does
not build a list of visitor addresses. Behind a reverse proxy every visitor has
the proxy's address: then the limits act as a global brake (see SECURITY.md).
"""

from __future__ import annotations

import math
import threading
import time

# group -> (burst, seconds to refill the whole burst)
DEFAULT_LIMITS: dict[str, tuple[int, float]] = {
    "lookup": (60, 60.0),  # donor code lookups (POST /api/lookup, GET /api/lookup/...)
    "voting": (60, 60.0),  # vote info by code
    "request": (20, 60.0),  # payment requests: each one is a row in the database
    "vote": (20, 60.0),  # vote links: each costs a PBKDF2 run on the server
    "qr": (60, 60.0),  # QR rendering
    "ask": (30, 60.0),  # the offline helper: a few ms of CPU per question, nothing stored
    "report": (30, 60.0),  # report files: rebuilt from the whole ledger when it changed
    "quote": (10, 60.0),  # paid AI report quotes (each may ask the wallet for a fresh address) and demo payments
}


class RateLimiter:
    def __init__(self, limits: dict[str, tuple[int, float]] | None = None, max_clients: int = 50_000):
        self.limits = dict(limits or DEFAULT_LIMITS)
        self.max_clients = max_clients
        self._buckets: dict[tuple[str, str], tuple[float, float]] = {}  # key -> (tokens, last time)
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._buckets)

    def check(self, group: str, client: str, now: float | None = None) -> int:
        """0 if allowed (one token taken), otherwise seconds to wait before retrying."""
        if group not in self.limits:
            return 0
        burst, period = self.limits[group]
        rate = burst / period
        now = time.monotonic() if now is None else now
        key = (group, client)
        with self._lock:
            tokens, last = self._buckets.get(key, (float(burst), now))
            tokens = min(float(burst), tokens + (now - last) * rate)
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, now)
                if len(self._buckets) > self.max_clients:
                    self.forget_idle(now, locked=True)
                return 0
            self._buckets[key] = (tokens, now)
            return max(1, math.ceil((1.0 - tokens) / rate))

    def forget_idle(self, now: float | None = None, *, locked: bool = False) -> None:
        """Drop buckets that have refilled completely (their client has been quiet)."""
        now = time.monotonic() if now is None else now

        def drop() -> None:
            for key, (tokens, last) in list(self._buckets.items()):
                burst, period = self.limits[key[0]]
                if tokens + (now - last) * burst / period >= burst:
                    del self._buckets[key]

        if locked:
            drop()
        else:
            with self._lock:
                drop()
