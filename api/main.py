"""HTTP API and public page for Ashyq Qor.

Run:  python -m api                 (uvicorn without access logs: no IP next to a donor code)
Env:  CHAIN=mock|zecd  ASHYQ_DB=data/ashyq.sqlite  SYNC_INTERVAL=20  FUND_FILE=infra/fund.json
      VIEWING_KEY=uview...  VIEWING_KEY_BIRTHDAY=<height>  ZEC_KZT=<approx rate>  MOCK_AUTOPAY=<seconds>
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from core.models import MAX_MONEY_ZAT
from core.qr import qr_svg as make_qr_svg

from .backend import Backend, BackendError, Settings, normalize_code

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
Lang = Literal["kk", "ru", "en"]


class RequestIn(BaseModel):
    amount_zat: int = Field(gt=0, le=MAX_MONEY_ZAT)
    note: str = Field(default="", max_length=120)
    donor_code: str | None = Field(default=None, max_length=12)
    lang: Lang = "kk"

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        # memo fields are '|'-separated; keep the donor's words, drop control chars
        v = "".join(ch for ch in v if ch.isprintable()).replace("|", "/").strip()
        return v


class VoteIn(BaseModel):
    choice: Literal["yes", "no"]
    vote_key: str | None = Field(default=None, max_length=24)
    level: int | None = Field(default=None, ge=0, le=999)
    seed: str | None = Field(default=None, max_length=24)
    lang: Lang = "kk"


def create_app(settings: Settings | None = None, *, run_sync_loop: bool = True, chain=None) -> FastAPI:
    settings = settings or Settings.from_env()
    backend = Backend(settings, chain=chain)

    async def sync_loop() -> None:
        while True:
            await asyncio.to_thread(backend.sync)
            await asyncio.sleep(settings.sync_interval)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(sync_loop()) if run_sync_loop else None
        if task is None:
            backend.sync()
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Ashyq Qor", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.backend = backend

    def fail(e: BackendError):
        raise HTTPException(e.status, e.detail)

    @app.get("/api/campaigns")
    def list_campaigns():
        return backend.campaigns()

    @app.get("/api/campaigns/{slug}")
    def get_campaign(slug: str):
        data = backend.summary(slug)
        if data is None:
            raise HTTPException(404, "campaign_not_found")
        return data

    @app.post("/api/campaigns/{slug}/request")
    def create_request(slug: str, body: RequestIn):
        try:
            req = backend.payment_request(slug, body.amount_zat, body.note, body.donor_code, body.lang)
        except BackendError as e:
            fail(e)
        if req is None:
            raise HTTPException(404, "campaign_not_found")
        return req

    @app.get("/api/lookup/{donor_code}")
    def lookup(donor_code: str):
        code = normalize_code(donor_code)
        if code is None:
            raise HTTPException(404, "bad_code")
        status, tx = backend.lookup(code)
        if tx is None:
            return JSONResponse({"detail": status}, status_code=404)
        return tx

    @app.get("/api/proposals")
    def list_proposals(campaign: str | None = None):
        return backend.proposals(campaign)

    @app.get("/api/proposals/{pid}")
    def get_proposal(pid: int):
        data = backend.proposal(pid)
        if data is None:
            raise HTTPException(404, "proposal_not_found")
        return data

    @app.post("/api/proposals/{pid}/vote")
    def vote(pid: int, body: VoteIn):
        try:
            v = backend.vote_request(pid, body.choice, vote_key=body.vote_key, level=body.level,
                                     seed=body.seed, lang=body.lang)
        except BackendError as e:
            fail(e)
        if v is None:
            raise HTTPException(404, "proposal_not_found")
        return v

    @app.get("/api/voting/{donor_code}")
    def voting(donor_code: str):
        code = normalize_code(donor_code)
        if code is None:
            raise HTTPException(404, "bad_code")
        return backend.voting(code)

    @app.get("/api/health")
    def health():
        return {
            "tip_height": backend.tip_height(),
            "last_sync": backend.last_sync,
            "chain": settings.chain if not settings.chain_factory else "custom",
            "network": settings.network,
            "error": backend.last_error,
        }

    @app.get("/api/meta")
    def meta():
        return {"zec_kzt": settings.zec_kzt, "network": settings.network, "chain": settings.chain}

    @app.get("/api/qr.svg")
    def qr_svg(data: str = Query(max_length=1200)):
        if not data.startswith("zcash:"):
            raise HTTPException(422, "only zcash: URIs")
        return Response(make_qr_svg(data, border=2), media_type="image/svg+xml",
                        headers={"Cache-Control": "no-store"})

    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def __getattr__(name: str):
    # `uvicorn api.main:app` still works; importing the module does not build an app
    if name == "app":
        return create_app()
    raise AttributeError(name)
