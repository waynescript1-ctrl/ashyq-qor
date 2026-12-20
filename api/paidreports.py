"""The paid AI report inside the web server (docs/OVERPAY.md): quotes, status, books, and the watcher.
A quote with a ``proposal`` sells a pre-vote brief of that proposal instead (same price, book, cap, watcher).

Off unless ``PAID_REPORTS=1``. Then one ``python -m api`` takes quotes from the page, watches the service's
wallet in the background (the same ChainAdapter the API syncs: zecd watch-only, or the MockChain) and
delivers every paid report with nobody at the keyboard. core/paid_report.py does the work; this module adds
what a public web page needs on top of it:

* who may see what: a report (and its status) only to whoever holds its nonce; the books only as
  aggregates (count, revenue, AI cost, self-funding), never a list of nonces;
* abuse limits: at most ``PAID_REPORTS_MAX_PENDING`` unpaid quotes per client address (memory only, never
  stored), quotes expire after ``PAID_REPORTS_QUOTE_TTL`` seconds, at most ``MAX_QUOTES`` held in memory;
* a daily spend cap: once the model charged ``PAID_REPORTS_DAILY_CAP_CENTS`` US cents on a UTC day, new
  quotes are refused (``daily_cap_reached``) and paid reports wait for the next day (``held``);
* demo mode on the MockChain: the book is a separate file, every answer says ``demo: true`` (DEMO DATA),
  and only there a "simulate payment" adds the payment to the in-memory chain.

An expired quote only frees its slot: the watcher reads memos, so a payment that arrives late with the
quoted memo is still delivered.

HTTP 402 (docs/OVERPAY.md#http-402-payment-required): ``POST /api/reports`` (or ``GET /api/reports/new``) answers
**402 Payment Required** with the nonce, the amount, a fresh address, the memo, the ZIP 321 link and the
expiry; ``GET /api/reports/<nonce>`` answers 402 with the same while unpaid, 202 once the payment is seen,
200 with the report and its :func:`receipt` once delivered and 409 on a conflict (:func:`report_resource`). A server that sells
nothing (the replay, the public demo, the static snapshot) answers 402 with a :data:`SAMPLE`: no nonce, no
address, no link, ``payable: false``.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core import inference as inf
from core import paid_report as pr
from core.chain_mock import MockChain, demo_address

from .backend import Backend, BackendError

log = logging.getLogger("ashyq.paid")

DEMO_BOOK_FILE = "paid_reports.demo.json"
MAX_QUOTES = 5_000
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
POLL_AFTER_S = 15  # Retry-After of a 202 (payment seen, report being made)

# What a server that sells nothing answers to POST /api/reports: shaped like a quote, never payable.
SAMPLE: dict[str, Any] = {
    "sample": True, "payable": False, "status": "sample", "detail": "payment_required",
    "note": "SAMPLE ONLY: this server is a read-only replay or demo and sells nothing. There is no nonce, no "
            "address and no link to pay. A server run with PAID_REPORTS=1 answers the same request with a real "
            "quote: a fresh address of its watch-only wallet, the memo and a ZIP 321 link.",
    "nonce": None, "amount_zat": pr.PRICE_ZAT, "amount_zec": "0.001", "address": None, "memo": None,
    "zip321": None, "uri": None, "expires_at": None,
    "memo_format": "AQ1 RPT <campaign> <lang> <nonce>",
    "fields": ["nonce", "amount_zat", "amount_zec", "address", "memo", "zip321", "expires_at"],
}


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def zec_text(zat: int) -> str:
    return f"{zat / 100_000_000:.8f}".rstrip("0").rstrip(".")


def memo_of(row: dict[str, Any], nonce: str) -> str:
    """The memo that pays for a book row (a report, a brief or a ZCG review)."""
    kind, slug, lang, pid = pr._what(row)
    if kind == "zcg":
        return pr.zcg_memo(lang, nonce)
    if kind == "brief":
        return pr.brief_memo(slug, int(pid), lang, nonce)
    return pr.report_memo(slug, lang, nonce)


def payment_info(nonce: str, *, amount_zat: int, memo: str, address: str | None, expires: float | None,
                 now: float, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """The body of a 402: what to pay, where, with which memo, until when. No txid, no client address."""
    from core.zip321 import payment_uri

    uri = payment_uri(address, amount_zat, memo) if address else None
    out = {"detail": "payment_required", "nonce": nonce, "order_id": nonce, "amount_zat": amount_zat,
           "amount_zec": zec_text(amount_zat), "address": address, "payTo": address, "memo": memo, "zip321": uri, "uri": uri,
           "expires_at": iso(expires) if expires is not None else None,
           "expires_in_s": max(0, int(expires - now)) if expires is not None else None,
           "poll": f"/api/reports/{nonce}"}
    return out | (extra or {})


def text_sha256(text: str | None) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def receipt(view: dict[str, Any]) -> dict[str, Any]:
    """What a delivered report was sold as: the order (nonce, product, what was paid) and the sha256 of the
    report text, so a buyer program can check the text it got and keep the receipt. No txid, no address."""
    out = {k: view.get(k) for k in ("nonce", "kind", "campaign", "lang", "paid_zat", "price_zat", "as_of_height",
                                    "delivered_at")}
    if view.get("kind") == "brief":
        out["proposal"] = view.get("proposal")
    return out | {"text_sha256": text_sha256(view.get("text"))}


def _quote_what(q: dict[str, Any]) -> tuple:
    return (q.get("kind") or "report", q["campaign"], q["lang"], q.get("proposal"))


def report_resource(book: dict[str, Any], nonce: str, quote: dict[str, Any] | None = None, *,
                    now: float | None = None) -> tuple[int, dict[str, Any], dict[str, str]] | None:
    """(HTTP status, body, headers) of ``GET /api/reports/<nonce>``; None for a nonce never quoted or paid.

    402 while unpaid (quoted, expired, underpaid: the payment info), 202 once the payment is seen (waiting for
    a confirmation, paid, held by the daily cap), 200 with the report once delivered, 409 when the nonce was
    paid for another product than it was quoted for, paid twice for different products, or names no campaign
    or proposal of this fund (kept, no report)."""
    n = pr.normalize_nonce(nonce)
    if n is None:
        return None
    now = time.time() if now is None else now
    v = pr.public_view(book, n)
    row = (book.get("reports") or {}).get(n)
    conflicts = sum(1 for p in (book.get("payments") or {}).values()
                    if isinstance(p, dict) and p.get("nonce") == n and p.get("status") == "conflict")
    if v is None:
        if quote is None:
            return None
        expired = now > quote["expires"]
        return 402, payment_info(n, amount_zat=quote["amount_zat"], memo=quote["memo"], address=quote["address"],
                                 expires=quote["expires"], now=now,
                                 extra=_quote_fields(quote) | {"status": "expired" if expired else "quoted"}), {}
    if quote is not None and row is not None and _quote_what(quote) != pr._what(row):
        return 409, {"detail": "conflict", "nonce": n, "status": "conflict",
                     "reason": "the nonce was paid for another product than it was quoted for"}, {}
    st = v["status"]
    if st == "delivered":
        rc = receipt(v)
        return 200, v | {"receipt": rc} | ({"conflicting_payments": conflicts} if conflicts else {}), {
            "X-Report-SHA256": rc["text_sha256"]}
    if conflicts or st in ("unknown_campaign", "unknown_proposal"):
        return 409, v | {"detail": "conflict", "conflicting_payments": conflicts}, {}
    if st == "underpaid":
        missing = int(v.get("missing_zat") or 0)
        return 402, v | payment_info(n, amount_zat=missing, memo=memo_of(row, n),
                                     address=(quote or {}).get("address"), expires=None, now=now), {}
    return 202, v, {"Retry-After": str(POLL_AFTER_S)}


def _quote_fields(q: dict[str, Any]) -> dict[str, Any]:
    out = {"kind": q.get("kind") or "report", "campaign": q["campaign"], "lang": q["lang"],
           "network": q.get("network"), "coin": pr.coin_name(q.get("network") or "test")}
    if q.get("proposal") is not None:
        out["proposal"] = q["proposal"]
    return out


def _num(env: dict[str, str], name: str, default: float) -> float:
    try:
        v = float(env.get(name, "").strip() or default)
    except ValueError:
        return default
    return v if v >= 0 else default


class PaidReports:
    def __init__(self, backend: Backend, env: dict[str, str] | None = None, *, public_demo: bool = False,
                 clock: Callable[[], float] = time.time):
        env = dict(os.environ) if env is None else dict(env)
        self.env = env
        self.backend = backend
        self.clock = clock
        self.demo = isinstance(backend.chain, MockChain)
        flag = env.get("PAID_REPORTS", "").strip().lower() in ("1", "true", "yes", "on")
        # the public demo is read-only and replays are recordings: no quotes there
        self.enabled = flag and not public_demo and backend.replay is None
        self.why_off = "" if self.enabled else ("public_demo" if flag else "off")
        self.max_pending = int(_num(env, "PAID_REPORTS_MAX_PENDING", 3))
        # one published address for every quote instead of a fresh one each time (docs/AGENT_402.md): an agent can
        # pin it; the watcher matches payments by the memo's order code, so the address only has to be ours
        self.pay_to = (env.get("PAID_REPORTS_PAY_TO") or "").strip() or None
        if self.pay_to:
            from core.address import classify

            if not classify(self.pay_to).supports_memo:  # AddressError on a malformed one: fail at start
                raise ValueError("PAID_REPORTS_PAY_TO must be a shielded address (the memo carries the order code)")
        self.ttl = _num(env, "PAID_REPORTS_QUOTE_TTL", 3600)
        cap = _num(env, "PAID_REPORTS_DAILY_CAP_CENTS", 50)
        self.cap_cents: float | None = cap if cap > 0 else None
        self.min_conf = max(1, int(_num(env, "PAID_REPORTS_MIN_CONF", pr.MIN_CONF)))
        self.interval = _num(env, "PAID_REPORTS_INTERVAL", 3 if self.demo else 15) or 3
        if env.get("PAID_REPORTS_FILE"):
            self.path = Path(env["PAID_REPORTS_FILE"])
        else:  # DEMO DATA never lands in the live book
            self.path = inf.data_dir(env) / (DEMO_BOOK_FILE if self.demo else pr.BOOK_FILE)
        self.ai = inf.get_backend(None, env)
        self.lock = threading.Lock()  # the quotes in memory
        self.book_lock = threading.Lock()  # one writer of the book in this process (a pass may wait on the model)
        self.wake = threading.Event()
        self.stopping = False
        self.quotes: dict[str, dict[str, Any]] = {}  # nonce -> campaign, lang, address, memo, client, expires
        self.idem: dict[tuple[str, str], tuple[tuple, str]] = {}  # (client, Idempotency-Key) -> (request, nonce)
        self.last_error: str | None = None
        self.last_pass: float | None = None

    # --- the money side ----------------------------------------------------------------------

    def _book(self) -> dict[str, Any]:
        return pr.load_book(self.path)

    def spent_today(self, book: dict[str, Any] | None = None) -> float:
        return pr.spent_on(book if book is not None else self._book(), pr.utc_day())

    def cap_reached(self, book: dict[str, Any] | None = None) -> bool:
        return self.cap_cents is not None and self.spent_today(book) >= self.cap_cents

    def usd_per_zec(self) -> float | None:
        v = _num(self.env, "INFERENCE_USD_PER_ZEC", 0)
        return v or None

    # --- what the page asks ------------------------------------------------------------------

    def offer(self) -> dict[str, Any]:
        out: dict[str, Any] = {"enabled": self.enabled, "demo": self.demo, "why_off": self.why_off,
                               "price_zat": pr.PRICE_ZAT, "langs": list(pr.LANGS), "kinds": list(pr.KINDS)}
        if self.enabled:
            book = self._book()
            out |= {"price_zat": int(book.get("price_zat") or pr.PRICE_ZAT), "min_conf": self.min_conf,
                    "quote_ttl_s": int(self.ttl), "daily_cap_cents": self.cap_cents,
                    "cap_reached": self.cap_reached(book), "model": self.ai.name,
                    "paid_model": self.ai.call is not None and self.ai.name in inf.PAID}
        return out

    def _prune(self, now: float) -> None:
        # expired quotes older than a day are forgotten (their status falls back to the book)
        for n, q in list(self.quotes.items()):
            if now > q["expires"] + 86_400:
                del self.quotes[n]
        for k, (_, n) in list(self.idem.items()):
            if n not in self.quotes:
                del self.idem[k]

    def quote(self, slug: str, lang: str, client: str, proposal: int | None = None) -> dict[str, Any]:
        if not self.enabled:
            raise BackendError(404, "paid_reports_off")
        if self.backend.store.get_campaign(slug) is None:
            raise BackendError(404, "campaign_not_found")
        if proposal is not None:
            p = self.backend.store.get_proposal(proposal)
            if p is None or p.campaign_slug != slug:
                raise BackendError(404, "proposal_not_found")
        now = self.clock()
        book = self._book()  # written atomically by the watcher: a read needs no lock
        with self.lock:
            if self.cap_reached(book):
                raise BackendError(503, "daily_cap_reached")
            self._prune(now)
            seen = set(book.get("reports", {})) | set(book.get("waiting", {}))
            pending = [n for n, q in self.quotes.items()
                       if q["client"] == client and q["expires"] > now and n not in seen]
            if len(pending) >= self.max_pending:
                raise BackendError(429, "too_many_pending")
            if len(self.quotes) >= MAX_QUOTES:
                raise BackendError(503, "busy")
            address = self._address()
            q = pr.quote(slug, lang, address, int(book.get("price_zat") or pr.PRICE_ZAT), proposal=proposal)
            self.quotes[q["nonce"]] = {"campaign": slug, "lang": lang, "address": address, "memo": q["memo"],
                                       "amount_zat": q["amount_zat"], "client": client, "expires": now + self.ttl,
                                       "kind": q["kind"], "proposal": proposal, "network": q["network"]}
        return q | {"expires_in_s": int(self.ttl), "demo": self.demo, "min_conf": self.min_conf}

    def create(self, slug: str, lang: str, client: str, proposal: int | None = None,
               idempotency_key: str | None = None) -> tuple[dict[str, Any], bool]:
        """The body of a 402 for a new quote (``POST /api/reports``), and whether it repeats an earlier one.

        With an ``Idempotency-Key`` the same client sending the same request again gets the same quote back
        (no second nonce, no second slot); the same key with another request is a 409."""
        if not self.enabled:
            raise BackendError(404, "paid_reports_off")
        request = (slug, lang, proposal)
        if idempotency_key is not None:
            if not IDEMPOTENCY_KEY_RE.match(idempotency_key):
                raise BackendError(422, "bad_idempotency_key")
            with self.lock:
                hit = self.idem.get((client, idempotency_key))
                q = self.quotes.get(hit[1]) if hit else None
            if hit and hit[0] != request:
                raise BackendError(409, "idempotency_key_reused")
            if q is not None:
                return self._info(hit[1], q), True
        n = self.quote(slug, lang, client, proposal)["nonce"]
        with self.lock:
            if idempotency_key is not None:
                self.idem[(client, idempotency_key)] = (request, n)
            q = self.quotes[n]
        return self._info(n, q), False

    def _info(self, n: str, q: dict[str, Any]) -> dict[str, Any]:
        now = self.clock()
        return payment_info(n, amount_zat=q["amount_zat"], memo=q["memo"], address=q["address"], expires=q["expires"],
                            now=now, extra=_quote_fields(q) | {"status": "expired" if now > q["expires"] else "quoted",
                                                              "demo": self.demo, "min_conf": self.min_conf,
                                                              "sample": False, "payable": True})

    def resource(self, nonce: str) -> tuple[int, dict[str, Any], dict[str, str]] | None:
        """``GET /api/reports/<nonce>`` (:func:`report_resource`) with the quote this server holds in memory."""
        n = pr.normalize_nonce(nonce)
        if n is None:
            return None
        book = self._book() if self.enabled else pr.load_book(pr.book_path())
        out = report_resource(book, n, self.quotes.get(n) if self.enabled else None, now=self.clock())
        if out is not None and self.enabled:
            out[1]["demo"] = self.demo
        return out

    def _address(self) -> str:
        if self.pay_to:
            return self.pay_to
        if self.demo:
            return demo_address("paid-report")  # DEMO DATA: not backed by a key, never pay it
        new = getattr(self.backend.chain, "new_address", None)
        if new is None:
            raise BackendError(503, "no_address")
        return str(new())  # a fresh diversified address of the service's watch-only wallet

    def status(self, nonce: str) -> dict[str, Any] | None:
        n = pr.normalize_nonce(nonce)
        if n is None or not self.enabled:
            return None
        v = pr.public_view(self._book(), n)
        q = self.quotes.get(n)
        if v is None and q is not None:
            expired = self.clock() > q["expires"]
            v = {"nonce": n, "status": "expired" if expired else "quoted", "campaign": q["campaign"],
                 "lang": q["lang"], "price_zat": q["amount_zat"], "kind": q.get("kind", "report"),
                 "expires_in_s": max(0, int(q["expires"] - self.clock()))}
            if q.get("proposal") is not None:
                v["proposal"] = q["proposal"]
        if v is None:
            return None
        if v["status"] == "paid" and v.get("held") is None and self.cap_reached():
            v["held"] = "daily_cap"
        return v | {"demo": self.demo, "needs_confirmations": v.get("needs_confirmations", self.min_conf)}

    def books(self) -> dict[str, Any]:
        if not self.enabled:
            raise BackendError(404, "paid_reports_off")
        book = self._book()
        b = pr.books_public(book, self.usd_per_zec())
        return b | {"demo": self.demo, "price_zat": int(book.get("price_zat") or pr.PRICE_ZAT),
                    "daily_cap_cents": self.cap_cents, "spent_today_cents": self.spent_today(book),
                    "cap_reached": self.cap_reached(book), "model": self.ai.name}

    def payback(self) -> dict[str, Any]:
        """The payback line (tools.paidreport.payback): from this server's own book when it sells reports (at
        INFERENCE_USD_PER_ZEC, if set), else from the committed public record; 404 if neither exists."""
        from tools import paidreport as tp

        if self.enabled:
            return tp.public_books(self._book(), usd_per_zec=self.usd_per_zec())["payback"] | {
                "demo": self.demo, "books": "live"}
        d = tp.load_public()
        if d is None:
            raise BackendError(404, "not_found")
        return d["payback"] | {"books": "record"}

    def simulate(self, nonce: str) -> dict[str, Any]:
        """DEMO DATA only: the quoted payment appears in the MockChain's mempool; the watcher confirms it."""
        n = pr.normalize_nonce(nonce)
        if not self.enabled or not self.demo:
            raise BackendError(404, "not_found")
        q = self.quotes.get(n or "")
        if q is None or self.clock() > q["expires"]:
            raise BackendError(404, "not_found")
        if q.get("simulated"):
            raise BackendError(409, "already_paid")
        with self.backend._lock:  # the sync loop reads the same in-memory chain
            self.backend.chain.add_tx("in", q["amount_zat"], q["memo"])
        q["simulated"] = True
        self.wake.set()
        return {"ok": True, "demo": True}

    # --- the watcher -------------------------------------------------------------------------

    def run_once(self) -> list[pr.Event]:
        """One pass: read the wallet, deliver what is paid (core.paid_report.process), save the book."""
        if not self.enabled:
            return []
        with self.backend._lock:
            txs = self.backend.chain.list_transactions()
        campaigns = {c.slug for c in self.backend.store.list_campaigns()}
        with self.book_lock:
            book = self._book()
            can = None if self.cap_cents is None else (lambda: pr.spent_on(book, pr.utc_day()) < self.cap_cents)
            proposals = {p.id: p.campaign_slug for p in self.backend.store.list_proposals()}
            source = pr.brief_source(self.backend)
            events = pr.process(book, txs, campaigns=campaigns,
                                make_report=pr.report_maker(self.backend.explain, self.ai, self.env),
                                min_conf=self.min_conf, can_order=can, proposals=proposals,
                                make_brief=pr.brief_maker(source, self.ai, self.env))
            pr.save_book(self.path, book)
        if self.demo and any(e.kind == "waiting" for e in events):
            with self.backend._lock:  # DEMO DATA: the next block arrives at once
                self.backend.chain.mine()  # shown as "waiting" until the next pass, then paid and delivered
        self.last_pass = self.clock()
        self.last_error = None
        for e in events:
            log.info("paid report: %s", e.line())
        return events

    def loop(self) -> None:
        """The background watcher: a pass every ``interval`` seconds (sooner after a simulated payment)."""
        while not self.stopping:
            try:
                self.run_once()
            except Exception as e:  # noqa: BLE001 - a wallet that is down must not stop the loop; no message text
                self.last_error = type(e).__name__
                log.warning("paid report pass failed: %s", self.last_error)
            self.wake.wait(self.interval)
            self.wake.clear()

    def start(self) -> threading.Thread | None:
        if not self.enabled:
            return None
        t = threading.Thread(target=self.loop, name="paid-reports", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self.stopping = True
        self.wake.set()
