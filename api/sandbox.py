"""Public demo sandbox: a visitor may "pay" and vote on the mock chain without touching the shared books.

Each visitor gets a private, in-memory copy of the demo (its own mock chain and store, never a file) that
lives behind a random HttpOnly cookie. Requests made there never reach the real store, the ledger, fund.json,
zecd or Telegram; the mock chain "pays" the link a few seconds later, so the whole donor path can be tried.
Everything is bounded: sessions (LRU), time to live, creations per address hash and hour, creations overall.
Docs: docs/PUBLIC_DEMO.md
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import threading
import time
from collections import OrderedDict, deque

COOKIE = "aq_sandbox"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
TTL_S = 15 * 60
MAX_SESSIONS = 64  # least recently used goes first
PER_SESSION = 8  # payment links and vote links in one session
PER_IP_HOUR = 12
GLOBAL_HOUR = 300
AUTOPAY_S = 3.0


class SandboxError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class Sandbox:
    def __init__(self, settings, *, ttl: float = TTL_S, max_sessions: int = MAX_SESSIONS, per_session: int = PER_SESSION,
                 per_ip_hour: int = PER_IP_HOUR, global_hour: int = GLOBAL_HOUR, clock=time.time):
        self.settings = settings
        self.ttl, self.max_sessions, self.per_session = ttl, max_sessions, per_session
        self.per_ip_hour, self.global_hour, self.clock = per_ip_hour, global_hour, clock
        self._salt = os.urandom(16)  # never stored: an address hash means nothing after a restart
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, dict] = OrderedDict()  # sha256(token) -> {backend, expires, made, synced}
        self._by_ip: dict[str, deque] = {}
        self._all: deque = deque()

    # ------------------------------------------------------------ helpers
    def _key(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _ip(self, client: str) -> str:
        return hashlib.sha256(self._salt + client.encode()).hexdigest()[:16]

    def _drop(self, key: str) -> None:
        s = self._sessions.pop(key, None)
        if s is not None:
            s["backend"].store.close()

    def _expire(self, now: float) -> None:
        for k in [k for k, s in self._sessions.items() if s["expires"] <= now]:
            self._drop(k)
        while len(self._all) and self._all[0] <= now - 3600:
            self._all.popleft()
        for h in [h for h, q in self._by_ip.items() if not q or q[-1] <= now - 3600]:
            del self._by_ip[h]

    def size(self) -> int:
        with self._lock:
            self._expire(self.clock())
            return len(self._sessions)

    def _new_backend(self):
        from .backend import Backend, Settings

        s = self.settings
        chain = "replay" if s.chain == "replay" else "mock"  # replay: the visitor's copy of the recorded run
        return Backend(Settings(chain=chain, db_path=":memory:", network=s.network, mock_autopay=AUTOPAY_S,
                                rate_limit=False, public_demo=False, require_anchor=s.require_anchor,
                                zec_kzt=s.zec_kzt, sync_interval=s.sync_interval))

    # ------------------------------------------------------------ sessions
    def get(self, token: str | None):
        """The visitor's private backend, or None (no cookie, a malformed one, an expired or evicted session)."""
        if not token or not TOKEN_RE.match(token):
            return None
        with self._lock:
            now = self.clock()
            self._expire(now)
            s = self._sessions.get(self._key(token))
            if s is None:
                return None
            self._sessions.move_to_end(self._key(token))
            be = s["backend"]
        if now - s["synced"] >= 0.5:  # pays the link when its few seconds are up
            s["synced"] = now
            be.sync()
        return be

    def acquire(self, token: str | None, client: str):
        """(token, backend, is_new) for a creation: counts against the caps, makes a session if needed."""
        with self._lock:
            now = self.clock()
            self._expire(now)
            if len(self._all) >= self.global_hour:
                raise SandboxError(503, "sandbox_busy")
            q = self._by_ip.setdefault(self._ip(client), deque())
            if len(q) >= self.per_ip_hour:
                raise SandboxError(429, "rate_limited")
            key = self._key(token) if token and TOKEN_RE.match(token) else None
            s = self._sessions.get(key) if key else None
            new = s is None
            if new:
                token = secrets.token_urlsafe(32)
                key = self._key(token)
                while len(self._sessions) >= self.max_sessions:
                    self._drop(next(iter(self._sessions)))  # least recently used
                s = {"backend": self._new_backend(), "made": 0, "synced": 0.0}
                self._sessions[key] = s
            elif s["made"] >= self.per_session:
                raise SandboxError(429, "sandbox_limit")
            s["made"] += 1
            s["expires"] = now + self.ttl
            self._sessions.move_to_end(key)
            q.append(now)
            self._all.append(now)
            return token, s["backend"], new
