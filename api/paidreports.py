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
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from core import inference as inf
from core import paid_report as pr
from core.chain_mock import MockChain, demo_address

from .backend import Backend, BackendError

log = logging.getLogger("ashyq.paid")

DEMO_BOOK_FILE = "paid_reports.demo.json"
MAX_QUOTES = 5_000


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
                                       "kind": q["kind"], "proposal": proposal}
        return q | {"expires_in_s": int(self.ttl), "demo": self.demo, "min_conf": self.min_conf}

    def _address(self) -> str:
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
