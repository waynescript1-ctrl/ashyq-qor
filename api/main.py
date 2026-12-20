"""HTTP API and public page for Ashyq Qor.

Run:  python -m api                 (uvicorn without access logs: no IP next to a donor code)
Env:  CHAIN=mock|zecd|replay  ASHYQ_DB=data/ashyq.sqlite  SYNC_INTERVAL=20  FUND_FILE=infra/fund.json
      VIEWING_KEY=uview...  VIEWING_KEY_BIRTHDAY=<height>  ZEC_KZT=<approx rate>  MOCK_AUTOPAY=<seconds>
      ZCASH_NETWORK=testnet|mainnet|regtest  RATE_LIMIT=1|0  REQUIRE_ANCHOR=0|1
      TRUSTED_PROXIES=<ip or cidr, ...>  (X-Forwarded-For is believed only from these; default none)
      PAID_REPORTS=1  (sell AI reports and deliver them from a background watcher: api/paidreports.py)

Hardening (SECURITY.md): strict CSP and other security headers on every response, request
bodies capped at MAX_BODY_BYTES, strict JSON types, per-client rate limits on endpoints that
take a donor code or cost CPU/storage, constant answers for unknown codes, validation errors
that never echo the submitted values, and donor codes accepted in POST bodies so they stay
out of URLs (proxy logs, history, Referer).
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Path as PathParam, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

from core import ask as ask_mod
from core.chain_mock import MockChain
from core.memo import SLUG_RE
from core.models import MAX_MONEY_ZAT
from core.qr import qr_svg as make_qr_svg

from .backend import Backend, BackendError, Settings, normalize_code
from .clientip import client_ip, parse_trusted
from .sandbox import COOKIE, Sandbox, SandboxError, TTL_S
from .publicdemo import BODY_LIMIT, DEMO_LIMITS, PublicDemo
from .paidreports import SAMPLE as SAMPLE_402, PaidReports
from .ratelimit import RateLimiter

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
# the installable page's manifest (web/manifest.webmanifest): Python before 3.13 does not know the type
mimetypes.add_type("application/manifest+json", ".webmanifest")
ZCG_DATA = Path(__file__).resolve().parent.parent / "docs" / "zcg_replay" / "grants.json"
_zcg_cache: dict = {}
CLUB_PAGE = Path(__file__).resolve().parent.parent / "docs" / "club" / "page.json"
CLUB_LIVE = Path(__file__).resolve().parent.parent / "docs" / "club" / "live.json"  # live run 6 (python -m tools club live)
CLUB_ANON = Path(__file__).resolve().parent.parent / "docs" / "club" / "anon.json"  # anonymous round (python -m tools anonvote page)
OVERPAY_STATUS = Path(__file__).resolve().parent.parent / "docs" / "runs" / "overpay-status.json"  # tools/overpay_status.py


def overpay_status_page(path: Path = OVERPAY_STATUS) -> dict[str, Any] | None:
    """The last Overpay inference probe (python -m tools overpay-status) for the page #/ai: only these fields."""
    if not path.is_file():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    keep = ("probed_at", "service", "outcome", "model", "answer", "reason_codes", "charged_cents", "command")
    return {k: d.get(k) for k in keep} | {
        "attempts": [{k: a.get(k) for k in ("model", "outcome", "reason_code", "order_id", "charged_cents")}
                     for a in (d.get("attempts") or [])],
        "history": [{k: h.get(k) for k in ("probed_at", "outcome", "charged_cents")} for h in (d.get("history") or [])]}


def zcg_page() -> dict | None:
    """The ZCG grants replay for the page #/zcg (tools/zcg_replay.py on docs/zcg_replay/grants.json, no network);
    None where the data file is not shipped (the Docker image carries no docs/)."""
    if "page" not in _zcg_cache:
        from tools.zcg_replay import page_json

        _zcg_cache["page"] = page_json(json.loads(ZCG_DATA.read_text(encoding="utf-8"))) if ZCG_DATA.is_file() else None
    return _zcg_cache["page"]
Lang = Literal["kk", "ru", "en"]
MAX_BODY_BYTES = 8 * 1024
MAX_ID = 10**9

CSP = "; ".join([
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "manifest-src 'self'",
    "worker-src 'self'",  # web/sw.js, the offline copy of the page (docs/DEVICES.md)
    "base-uri 'none'",
    "form-action 'none'",
    "frame-ancestors 'none'",
])
SECURITY_HEADERS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
]


class StrictModel(BaseModel):
    # no "100" -> 100, no 1e8 -> 100000000, no true -> 1, no unknown fields
    model_config = ConfigDict(strict=True, extra="forbid")


class RequestIn(StrictModel):
    amount_zat: int = Field(gt=0, le=MAX_MONEY_ZAT)
    note: str = Field(default="", max_length=120)
    donor_code: str | None = Field(default=None, max_length=12)
    lang: Lang = "kk"
    wish: str | None = Field(default=None, max_length=12)  # a category code of the campaign (core/wishes.py)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        # memo fields are '|'-separated; keep the donor's words, drop control chars
        v = "".join(ch for ch in v if ch.isprintable()).replace("|", "/").strip()
        return v


class VoteIn(StrictModel):
    choice: Literal["yes", "no", "abstain"]  # abstain only where the campaign's rule counts it (409 abstain_off)
    vote_key: str | None = Field(default=None, max_length=24)
    level: int | None = Field(default=None, ge=0, le=999)
    lang: Lang = "kk"


class DelegateIn(StrictModel):
    delegate_code: str | None = Field(max_length=12)  # null: revoke the delegation
    vote_key: str = Field(max_length=24)
    level: int = Field(ge=0, le=999)
    lang: Lang = "kk"


class CodeIn(StrictModel):
    donor_code: str = Field(max_length=24)


class ReportQuoteIn(StrictModel):
    campaign: str = Field(max_length=64)
    lang: Lang = "kk"
    proposal: int | None = Field(default=None, ge=1, le=MAX_ID)  # a pre-vote brief of this proposal


class NonceIn(StrictModel):
    nonce: str = Field(max_length=16)


class QrIn(StrictModel):
    data: str = Field(max_length=1200)


class StaticGzip(GZipMiddleware):
    """gzip for the static page only. /api answers stay uncompressed: a response that mixes a donor's
    input with secrets must not be compressed (BREACH), and they are small."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path", "").startswith("/api/"):
            return await self.app(scope, receive, send)
        await super().__call__(scope, receive, send)


STATIC_LONG_CACHE = (".woff2", ".webp", ".svg")  # fonts and pictures change rarely; scripts and CSS revalidate by ETag


class SecurityHeaders:
    """Pure ASGI: security headers on every response (API and static files); no caching of /api."""

    def __init__(self, app, extra: list[tuple[bytes, bytes]] | None = None):
        self.app = app
        self.extra = extra or []

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_api = scope.get("path", "").startswith("/api/")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = [h for h in message.get("headers", []) if h[0].lower() != b"cache-control" or not is_api]
                headers += SECURITY_HEADERS + self.extra
                if is_api:
                    headers.append((b"cache-control", b"no-store"))
                elif not any(h[0].lower() == b"cache-control" for h in headers):
                    long = scope.get("path", "").endswith(STATIC_LONG_CACHE)
                    headers.append((b"cache-control", b"public, max-age=604800" if long else b"no-cache"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


class BodyLimit:
    """Pure ASGI: refuse request bodies over ``limit`` bytes (declared or streamed) with 413."""

    def __init__(self, app, limit: int = MAX_BODY_BYTES):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    too_big = int(value) > self.limit
                except ValueError:
                    too_big = True
                if too_big:
                    return await _too_large(send)
        seen = 0

        async def limited_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:
                    raise _BodyTooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await _too_large(send)


class _BodyTooLarge(Exception):
    pass


async def _too_large(send) -> None:
    body = json.dumps({"detail": "body_too_large"}).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def create_app(settings: Settings | None = None, *, run_sync_loop: bool = True, chain=None,
               paid_env: dict[str, str] | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if settings.chain == "replay":  # a recording is never written to: always the read-only public face, in memory
        settings = dataclasses.replace(settings, public_demo=True, db_path=":memory:", require_anchor=True,
                                       network="testnet")
    trusted = parse_trusted(settings.trusted_proxies)  # a bad value stops the start, it is never guessed
    backend = Backend(settings, chain=chain)
    backend.explorer_tx  # noqa: B018  an invalid EXPLORER_TX_URL stops the start too
    demo = settings.public_demo
    sbx = Sandbox(settings) if demo and settings.sandbox and isinstance(backend.chain, MockChain) else None
    limiter = RateLimiter(DEMO_LIMITS if demo else None)
    paid = PaidReports(backend, paid_env, public_demo=demo)  # off unless PAID_REPORTS=1

    async def sync_loop() -> None:
        while True:
            await asyncio.to_thread(backend.sync)
            limiter.forget_idle()
            await asyncio.sleep(settings.sync_interval)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(sync_loop()) if run_sync_loop else None
        if task is None:
            backend.sync()
        watcher = paid.start() if run_sync_loop else None  # hands-off delivery of paid reports
        yield
        if task:
            task.cancel()
        if watcher:
            paid.stop()

    # Swagger UI and ReDoc load scripts from a CDN: off (the page makes no third-party requests).
    app = FastAPI(title="Ashyq Qor", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None if demo else "/api/openapi.json")
    app.state.backend = backend
    app.state.limiter = limiter
    app.state.sandbox = sbx
    app.state.paid = paid
    # outermost last: headers wrap everything, then the demo gate, then the body cap
    app.add_middleware(BodyLimit, limit=BODY_LIMIT if demo else MAX_BODY_BYTES)
    if demo:
        def resolve(scope) -> str:
            peer = (scope.get("client") or (None,))[0]
            xff = [v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"x-forwarded-for"]
            return client_ip(peer, xff, trusted)

        app.add_middleware(PublicDemo, limiter=limiter, resolve=resolve, sandbox=sbx is not None)
    app.add_middleware(StaticGzip, minimum_size=500)
    app.add_middleware(SecurityHeaders, extra=[(b"strict-transport-security", b"max-age=31536000")] if demo else None)

    @app.exception_handler(Exception)
    async def crashed(_request: Request, _exc: Exception):
        return JSONResponse({"detail": "server_error"}, status_code=500)  # no trace, no message

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, exc: RequestValidationError):
        # never echo the submitted values back (they may be vote keys or seeds)
        fields = sorted({".".join(str(x) for x in e.get("loc", ())) for e in exc.errors()})
        return JSONResponse({"detail": "invalid_request", "fields": fields}, status_code=422)

    def limit(group: str):
        def dep(request: Request) -> None:
            if not settings.rate_limit:
                return
            client = client_ip(request.client.host if request.client else None,
                               request.headers.getlist("x-forwarded-for"), trusted)
            wait = limiter.check(group, client)
            if wait:
                raise HTTPException(429, "rate_limited", headers={"Retry-After": str(wait)})

        return Depends(dep)

    def peer(request: Request) -> str:
        return client_ip(request.client.host if request.client else None, request.headers.getlist("x-forwarded-for"), trusted)

    def be(request: Request) -> Backend:
        """The visitor's private sandbox if the cookie names a live one, else the shared books."""
        return (sbx.get(request.cookies.get(COOKIE)) if sbx else None) or backend

    def write_backend(request: Request, response: Response) -> Backend:
        """Where a payment link or a vote is created: the sandbox in the public demo (cookie set), else the books."""
        if sbx is None:
            return backend
        try:
            token, b, new = sbx.acquire(request.cookies.get(COOKIE), peer(request))
        except SandboxError as e:
            raise HTTPException(e.status, e.detail) from None
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        response.set_cookie(COOKIE, token, max_age=TTL_S, httponly=True, samesite="lax", path="/",
                            secure=proto == "https")
        return b

    def fail(e: BackendError):
        raise HTTPException(e.status, e.detail)

    def not_found_code() -> JSONResponse:
        # same answer for an unknown, unpaid or malformed code
        return JSONResponse({"detail": "not_found"}, status_code=404)

    @app.get("/api/campaigns")
    def list_campaigns(request: Request):
        return be(request).campaigns()

    @app.get("/api/regions")
    def regions(request: Request, lang: Lang = "kk"):
        """Where help comes from (core/regions.py): opt-in tags, a region shown from 3 donor codes up."""
        return be(request).regions(lang)

    @app.get("/api/campaigns/{slug}")
    def get_campaign(slug: str, request: Request):
        data = be(request).summary(slug) if SLUG_RE.match(slug) else None
        if data is None:
            raise HTTPException(404, "campaign_not_found")
        return data

    @app.get("/api/campaigns/{slug}/explain", dependencies=[limit("report")])
    def explain(slug: str, request: Request, lang: Lang = "kk"):
        # plain sentences built from the recomputed audit; a model, if enabled, only rewords them
        data = be(request).explain(slug, lang) if SLUG_RE.match(slug) else None
        if data is None:
            raise HTTPException(404, "campaign_not_found")
        return data

    @app.get("/api/ask", dependencies=[limit("ask")])
    def ask(q: str = Query(min_length=1, max_length=ask_mod.MAX_QUESTION_CHARS), lang: Lang | None = None):
        # offline helper (core/ask.py): retrieval over knowledge/qa.jsonl, no language model; an answer always
        # carries its sources, and a question with no close match gets "I do not know" and where to look
        return ask_mod.ask(q, lang)

    @app.post("/api/campaigns/{slug}/request", dependencies=[limit("request")])
    def create_request(slug: str, body: RequestIn, request: Request, response: Response):
        b = write_backend(request, response)
        try:
            req = b.payment_request(slug, body.amount_zat, body.note, body.donor_code, body.lang, body.wish)
        except BackendError as e:
            fail(e)
        if req is None:
            raise HTTPException(404, "campaign_not_found")
        return req

    def _lookup(raw: str, request: Request):
        code = normalize_code(raw)
        if code is None:
            return not_found_code()
        _status, tx = be(request).lookup(code)
        return tx if tx is not None else not_found_code()

    @app.post("/api/lookup", dependencies=[limit("lookup")])
    def lookup_post(body: CodeIn, request: Request):
        return _lookup(body.donor_code, request)

    @app.get("/api/lookup/{donor_code}", dependencies=[limit("lookup")])
    def lookup(donor_code: str, request: Request):
        """Kept for old clients; prefer POST /api/lookup (the code stays out of the URL)."""
        return _lookup(donor_code, request)

    @app.get("/api/proposals")
    def list_proposals(request: Request, campaign: str | None = None):
        return be(request).proposals(campaign)

    @app.get("/api/proposals/{pid}")
    def get_proposal(request: Request, pid: int = PathParam(ge=1, le=MAX_ID)):
        data = be(request).proposal(pid)
        if data is None:
            raise HTTPException(404, "proposal_not_found")
        return data

    @app.post("/api/proposals/{pid}/vote", dependencies=[limit("vote")])
    def vote(body: VoteIn, request: Request, response: Response, pid: int = PathParam(ge=1, le=MAX_ID)):
        b = write_backend(request, response)
        try:
            v = b.vote_request(pid, body.choice, vote_key=body.vote_key, level=body.level, lang=body.lang)
        except BackendError as e:
            fail(e)
        if v is None:
            raise HTTPException(404, "proposal_not_found")
        return v

    @app.post("/api/campaigns/{slug}/delegate", dependencies=[limit("vote")])
    def delegate(slug: str, body: DelegateIn, request: Request, response: Response):
        """A DELEG memo link (one level, revocable); only where the campaign's rule allows delegation."""
        if not SLUG_RE.match(slug):
            raise HTTPException(404, "campaign_not_found")
        b = write_backend(request, response)
        try:
            d = b.delegate_request(slug, body.delegate_code, vote_key=body.vote_key, level=body.level, lang=body.lang)
        except BackendError as e:
            fail(e)
        if d is None:
            raise HTTPException(404, "campaign_not_found")
        return d

    def _voting(raw: str, request: Request):
        code = normalize_code(raw)
        if code is None:
            raise HTTPException(404, "bad_code")
        return be(request).voting(code)

    @app.post("/api/voting", dependencies=[limit("voting")])
    def voting_post(body: CodeIn, request: Request):
        return _voting(body.donor_code, request)

    @app.get("/api/voting/{donor_code}", dependencies=[limit("voting")])
    def voting(donor_code: str, request: Request):
        """Kept for old clients; prefer POST /api/voting."""
        return _voting(donor_code, request)

    # --- public report: the books as files anyone can reproduce byte for byte (core/audit.py) ---
    Month = Query(default=None, pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")

    def _report(month: str | None, request: Request) -> dict:
        r = be(request).report(month)
        if r is None:
            raise HTTPException(404, "empty_period")
        return r

    @app.get("/api/report", dependencies=[limit("report")])
    def report_manifest(request: Request, month: str | None = Month):
        r = _report(month, request)
        return {k: v for k, v in r.items() if not k.startswith("_")}

    @app.get("/api/report/{name}", dependencies=[limit("report")])
    def report_file(name: Literal["report.csv", "report.json", "SHA256SUMS"], request: Request, month: str | None = Month):
        r = _report(month, request)
        period = month or "all"
        media = {"report.csv": "text/csv; charset=utf-8", "report.json": "application/json",
                 "SHA256SUMS": "text/plain; charset=utf-8"}[name]
        fname = f"ashyq-qor-{period}-{r['as_of_height']}-{name}"
        return Response(r["_files"][name], media_type=media,
                        headers={"content-disposition": f'attachment; filename="{fname}"'})

    # --- HTTP 402 Payment Required: a quote, then the report under its nonce (docs/OVERPAY.md) ---
    def _new_report(campaign: str, lang: str, proposal: int | None, request: Request, created: bool) -> JSONResponse:
        if not SLUG_RE.match(campaign) or backend.store.get_campaign(campaign) is None:
            raise HTTPException(404, "campaign_not_found")
        if not paid.enabled:  # the replay, the public demo, a server that sells nothing: a labelled sample
            return JSONResponse(SAMPLE_402, status_code=402)
        try:
            body, _again = paid.create(campaign, lang, peer(request), proposal,
                                       request.headers.get("idempotency-key"))
        except BackendError as e:
            fail(e)
        headers = {"Location": body["poll"]} if created else {}
        return JSONResponse(body, status_code=402, headers=headers)

    @app.post("/api/reports", dependencies=[limit("quote")])
    def new_report_post(body: ReportQuoteIn, request: Request):
        """402 Payment Required: nonce, amount, a fresh address, memo, ZIP 321 link, expiry. Send the same
        Idempotency-Key header again to get the same quote back."""
        return _new_report(body.campaign, body.lang, body.proposal, request, True)

    @app.get("/api/reports/new", dependencies=[limit("quote")])
    def new_report_get(request: Request, campaign: str = Query(max_length=64), lang: Lang = "kk",
                       proposal: int | None = Query(default=None, ge=1, le=MAX_ID)):
        """The same as POST /api/reports, for clients that can only GET."""
        return _new_report(campaign, lang, proposal, request, False)

    @app.post("/api/paid-report/order", dependencies=[limit("quote")])
    def new_paid_report_order(body: ReportQuoteIn, request: Request):
        """The same 402 as POST /api/reports under the name an agent looks for (docs/AGENT_402.md): order_id,
        network, payTo, amount_zat, memo (the order code), zip321."""
        return _new_report(body.campaign, body.lang, body.proposal, request, True)

    @app.get("/api/paid-report/{order_id}", dependencies=[limit("lookup")])
    def paid_report_order(order_id: str = PathParam(max_length=16)):
        """The same as GET /api/reports/<nonce>: 402 while unpaid or underpaid, 202 once seen, 200 with the report."""
        return paid_report(order_id)

    @app.get("/api/reports/{nonce}", dependencies=[limit("lookup")])
    def paid_report(nonce: str = PathParam(max_length=16)):
        """A paid AI report by its nonce (core/paid_report.py, docs/OVERPAY.md): 402 with the payment info while
        unpaid, 202 once the payment is seen, 200 with the report, 409 on a conflict; the same 404 for unknown
        and malformed nonces."""
        out = paid.resource(nonce)
        if out is None:
            return not_found_code()
        code, body, headers = out
        return JSONResponse(body, status_code=code, headers=headers)

    # --- the paid AI report on the page (api/paidreports.py, docs/OVERPAY.md) ---
    @app.get("/api/paid-reports/offer")
    def paid_offer():
        return paid.offer()

    if paid.enabled:  # the POST routes exist only when the server sells reports (never in the public demo)
        @app.post("/api/paid-reports/quote", dependencies=[limit("quote")])
        def paid_quote(body: ReportQuoteIn, request: Request):
            if not SLUG_RE.match(body.campaign):
                raise HTTPException(404, "campaign_not_found")
            try:
                return paid.quote(body.campaign, body.lang, peer(request), body.proposal)
            except BackendError as e:
                fail(e)

        @app.post("/api/paid-reports/status", dependencies=[limit("lookup")])
        def paid_status(body: NonceIn):
            """The report or its status, only to whoever holds the nonce (POST: the nonce stays out of URLs)."""
            v = paid.status(body.nonce)
            return v if v is not None else not_found_code()

        @app.post("/api/paid-reports/simulate", dependencies=[limit("quote")])
        def paid_simulate(body: NonceIn):
            """DEMO DATA only (MockChain): pretend the buyer's wallet paid the quote."""
            try:
                return paid.simulate(body.nonce)
            except BackendError as e:
                fail(e)

    @app.get("/api/paid-reports/books", dependencies=[limit("report")])
    def paid_books():
        """Aggregates only: how many reports, ZEC received, AI cost, self-funding; never a nonce."""
        try:
            return paid.books()
        except BackendError as e:
            fail(e)

    @app.get("/api/paid-reports/payback", dependencies=[limit("report")])
    def paid_payback():
        """One line: mainnet ZEC received against every cent of AI paid, self-funding since when (or not yet)."""
        try:
            return paid.payback()
        except BackendError as e:
            fail(e)

    @app.get("/api/campaigns/{slug}/export", dependencies=[limit("report")])
    def campaign_export(slug: str, request: Request, format: Literal["zip", "csv", "json"] = "zip"):
        r = be(request).export_pack(slug, format)
        if r is None:
            raise HTTPException(404, "campaign_not_found")
        body, media, fname = r
        return Response(body, media_type=media, headers={"content-disposition": f'attachment; filename="{fname}"'})

    @app.post("/api/receipt", dependencies=[limit("lookup")])
    def receipt(body: CodeIn, request: Request):
        code = normalize_code(body.donor_code)
        doc = be(request).receipt(code) if code else None
        return doc if doc is not None else not_found_code()

    @app.get("/api/health")
    def health():
        h = backend.health()
        return {
            "status": h["status"],  # ok | starting | down | stale_tip (core/health.py)
            "health": h,
            "tip_height": backend.tip_height(),
            "last_sync": backend.last_sync,
            "chain": settings.chain if not settings.chain_factory else "custom",
            "network": settings.network,
            "error": None if demo else backend.last_error,
        }

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}  # liveness only: nothing about the chain, the keys or the database

    @app.get("/api/meta")
    def meta():
        chain = "mock" if backend.report_network.startswith("demo") else settings.chain
        from tools.paidreport import dated_kzt_rate  # a ZEC-to-tenge rate stored with its date and source

        return {"replay": backend.replay,"zec_kzt": settings.zec_kzt, "kzt_rate": dated_kzt_rate(),
                "network": settings.network, "chain": chain,
                "viewing_key_birthday": backend.birthday, "explorer_tx": backend.explorer_tx,
                "public_demo": demo, "sandbox": sbx is not None, "sandbox_ttl_min": TTL_S // 60,
                "sandbox_url": settings.sandbox_url if demo and sbx is None else ""}

    @app.get("/api/zcg", dependencies=[limit("report")])
    def zcg():
        """Zcash Community Grants read by this fund's milestone rules: public data, a model, not ZCG's process."""
        d = zcg_page()
        if d is None:
            raise HTTPException(404, "not_found")
        return d

    @app.get("/api/club", dependencies=[limit("report")])
    def club():
        """The student club's budget round for the page #/club: the live testnet round (live run 6, ``"demo": false``,
        python -m tools club live) when its file is there, otherwise the DEMO DATA of python -m tools club page."""
        for f in (CLUB_LIVE, CLUB_PAGE):
            if f.is_file():
                return json.loads(f.read_text(encoding="utf-8"))
        raise HTTPException(404, "not_found")

    @app.get("/api/overpay-status", dependencies=[limit("report")])
    def overpay_status():
        """The last real Overpay inference probe, as recorded (python -m tools overpay-status), for #/ai."""
        d = overpay_status_page()
        if d is None:
            raise HTTPException(404, "not_found")
        return d

    @app.get("/api/club/demo", dependencies=[limit("report")])
    def club_demo():
        """The DEMO DATA budget round (MockChain), kept next to the live round: python -m tools club page."""
        if not CLUB_PAGE.is_file():
            raise HTTPException(404, "not_found")
        return json.loads(CLUB_PAGE.read_text(encoding="utf-8"))

    @app.get("/api/club/anon", dependencies=[limit("report")])
    def club_anon():
        """The anonymous club round (blind-signed tokens, docs/ANON_VOTE.md) for #/club/anon: python -m tools anonvote page."""
        if not CLUB_ANON.is_file():
            raise HTTPException(404, "not_found")
        return json.loads(CLUB_ANON.read_text(encoding="utf-8"))

    def _qr(data: str) -> Response:
        if not data.startswith("zcash:"):
            raise HTTPException(422, "only zcash: URIs")
        return Response(make_qr_svg(data, border=2), media_type="image/svg+xml")

    @app.post("/api/qr.svg", dependencies=[limit("qr")])
    def qr_svg_post(body: QrIn):
        return _qr(body.data)

    @app.get("/api/qr.svg", dependencies=[limit("qr")])
    def qr_svg(data: str = Query(max_length=1200)):
        """Kept for old clients; the page uses POST so the payment link (with the code) is not in a URL."""
        return _qr(data)

    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def __getattr__(name: str):
    # `uvicorn api.main:app` still works; importing the module does not build an app
    if name == "app":
        return create_app()
    raise AttributeError(name)
