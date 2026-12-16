"""HTTP API and public page for Ashyq Qor.

Run:  uvicorn api.main:app --port 8000
Env:  CHAIN=mock|zecd  ASHYQ_DB=data/ashyq.sqlite  SYNC_INTERVAL=20
      VIEWING_KEY=uview...  ZEC_KZT=<approx rate, optional>  MOCK_AUTOPAY=<seconds>
"""
from __future__ import annotations

import asyncio
import io
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import _stub as impl
from .backend import Backend, Settings

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAX_ZAT = 21_000_000 * impl.ZAT_PER_ZEC
CODE_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{8}$")


class RequestIn(BaseModel):
    amount_zat: int = Field(gt=0, le=MAX_ZAT)
    note: str = Field(default="", max_length=120)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        # memo fields are '|'-separated; keep the donor's words, drop control chars
        v = "".join(ch for ch in v if ch.isprintable()).replace("|", "/").strip()
        return v


def create_app(settings: Settings | None = None, *, run_sync_loop: bool = True) -> FastAPI:
    settings = settings or Settings.from_env()
    backend = Backend(settings)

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
        req = backend.payment_request(slug, body.amount_zat, body.note)
        if req is None:
            raise HTTPException(404, "campaign_not_found")
        if len(req["memo"].encode()) > 512:
            raise HTTPException(422, "memo_too_long")
        return req

    @app.get("/api/lookup/{donor_code}")
    def lookup(donor_code: str):
        code = impl.normalize_code(donor_code)
        if not CODE_RE.match(code):
            raise HTTPException(404, "bad_code")
        status, tx = backend.lookup(code)
        if tx is None:
            return JSONResponse({"detail": status}, status_code=404)
        return tx

    @app.get("/api/health")
    def health():
        return {
            "tip_height": backend.tip_height(),
            "last_sync": backend.last_sync,
            "chain": settings.chain,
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
        import qrcode
        import qrcode.image.svg

        img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage,
                          error_correction=qrcode.constants.ERROR_CORRECT_M, border=2)
        buf = io.BytesIO()
        img.save(buf)
        return Response(buf.getvalue(), media_type="image/svg+xml",
                        headers={"Cache-Control": "no-store"})

    if WEB_DIR.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


app = create_app()
