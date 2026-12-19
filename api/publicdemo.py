"""Public demo mode (PUBLIC_DEMO=1): a read-only face of the app that is safe to put on the internet.

What a stranger can do: read the page, the books, the audit files; look up a donor code or a vote
key they already hold (POST, so the code stays out of URLs); render a QR; ask the offline helper.
What a stranger cannot do: create payment requests, vote links or delegation links (the only routes that
make a payment link), use any other method, use CORS, read an API schema, or put a code in a URL.

Every request also passes one per-address budget on top of the per-endpoint limits. The visitor's
address is only ever used as a salted hash (salt = random per run, never stored) in the few log
lines this layer writes; nothing is logged for allowed requests.
Docs: docs/PUBLIC_DEMO.md
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from typing import Callable

log = logging.getLogger("ashyq.demo")

# POST routes that only read (a POST so that a code never appears in a URL)
READ_ONLY_POST = frozenset({"/api/lookup", "/api/voting", "/api/receipt", "/api/qr.svg",
                            "/api/reports"})  # in the demo it answers a labelled sample: nothing is written
# the routes that write a row: refused with 403 "demo_read_only"
WRITE_ROUTES = (re.compile(r"^/api/campaigns/[^/]+/request$"), re.compile(r"^/api/proposals/[0-9]+/vote$"),
                re.compile(r"^/api/campaigns/[^/]+/delegate$"))
# old GET forms that put a donor code in the URL
CODE_IN_URL = ("/api/lookup/", "/api/voting/")
MAX_PATH = 200
MAX_QUERY = 1600
BODY_LIMIT = 2048
# per address and 60 s; the whole page is ~10 files, so this is a generous reading budget
ALL_BUDGET = (240, 60.0)
DEMO_LIMITS = {"lookup": (20, 60.0), "voting": (20, 60.0), "request": (5, 60.0), "vote": (5, 60.0),
               "qr": (30, 60.0), "ask": (10, 60.0), "report": (10, 60.0), "quote": (5, 60.0),
               "demo_all": ALL_BUDGET}


def log_id(salt: bytes, client: str) -> str:
    """Short salted hash of an address for the log: stable within one run, meaningless after it."""
    return hashlib.sha256(salt + client.encode()).hexdigest()[:8]


async def _reply(send, status: int, detail: str, headers: list[tuple[bytes, bytes]] | None = None) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            *(headers or [])]})
    await send({"type": "http.response.body", "body": body})


class PublicDemo:
    """Pure ASGI. ``resolve(scope)`` gives the visitor's address; ``limiter`` is api.ratelimit.RateLimiter."""

    def __init__(self, app, *, limiter, resolve: Callable[[dict], str], salt: bytes | None = None, sandbox: bool = False):
        self.app = app
        self.sandbox = sandbox  # the write routes go to the per-visitor sandbox instead of being refused
        self.limiter = limiter
        self.resolve = resolve
        self.salt = salt or os.urandom(16)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope.get("path", "")
        query = scope.get("query_string", b"")
        client = self.resolve(scope)

        def deny(kind: str) -> None:
            log.info("denied %s %s %s", kind, log_id(self.salt, client), method)

        if len(path) > MAX_PATH or len(query) > MAX_QUERY:
            deny("too_long")
            return await _reply(send, 414, "uri_too_long")
        wait = self.limiter.check("demo_all", client)
        if wait:
            deny("rate")
            return await _reply(send, 429, "rate_limited", [(b"retry-after", str(wait).encode())])
        if method == "POST" and not self.sandbox and any(r.match(path) for r in WRITE_ROUTES):
            deny("write")
            return await _reply(send, 403, "demo_read_only")
        is_write = method == "POST" and any(r.match(path) for r in WRITE_ROUTES)
        if method == "POST" and path not in READ_ONLY_POST and not is_write or method not in ("GET", "HEAD", "POST"):
            deny("method")
            return await _reply(send, 405, "method_not_allowed", [(b"allow", b"GET, HEAD")])
        if path.startswith(CODE_IN_URL):
            deny("code_in_url")
            return await _reply(send, 404, "not_found")
        try:
            await self.app(scope, receive, send)
        except Exception as e:  # noqa: BLE001  never a stack trace to a stranger, never a log line with a value
            log.error("error %s on %s", type(e).__name__, method)
            await _reply(send, 500, "server_error")
