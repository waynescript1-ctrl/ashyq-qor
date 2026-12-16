"""Wires the API to storage, chain and link building.

Everything the HTTP layer needs goes through `Backend`, so switching from the
local stub to the shared `core` package touches only this file.
"""
from __future__ import annotations

import importlib
import logging
import os
import time
from dataclasses import dataclass

from . import _stub as impl

log = logging.getLogger("ashyq.api")


@dataclass
class Settings:
    chain: str = "mock"
    db_path: str = "data/ashyq.sqlite"
    sync_interval: float = 20.0
    viewing_key: str = ""
    zec_kzt: float | None = None
    network: str = "testnet"
    mock_autopay: float | None = None
    chain_factory: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        def fnum(name: str) -> float | None:
            v = os.environ.get(name, "").strip()
            return float(v) if v else None

        return cls(
            chain=os.environ.get("CHAIN", "mock").strip().lower(),
            db_path=os.environ.get("ASHYQ_DB", "data/ashyq.sqlite"),
            sync_interval=fnum("SYNC_INTERVAL") or 20.0,
            viewing_key=os.environ.get("VIEWING_KEY", "").strip(),
            zec_kzt=fnum("ZEC_KZT"),
            network=os.environ.get("ZCASH_NETWORK", "testnet"),
            mock_autopay=fnum("MOCK_AUTOPAY"),
            chain_factory=os.environ.get("CHAIN_FACTORY", "").strip(),
        )


def _load_object(spec: str):
    module, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module), attr)


class Backend:
    def __init__(self, settings: Settings):
        self.s = settings
        self.store = impl.Store(settings.db_path)
        self.last_sync: int | None = None
        self.last_error: str | None = None
        if settings.chain == "mock":
            impl.seed(self.store)
            self.chain = impl.MockChain(autopay_after=settings.mock_autopay, store=self.store)
            self.viewing_key = settings.viewing_key or impl.MOCK_VIEWING_KEY
        else:
            spec = settings.chain_factory or "infra.zecd_chain:ZecdChain"
            self.chain = _load_object(spec)()
            self.viewing_key = settings.viewing_key

    # ------------------------------------------------------------ sync
    def sync(self) -> int:
        try:
            n = impl.sync_once(self.store, self.chain)
            self.last_sync = int(time.time())
            self.last_error = None
            return n
        except Exception as exc:  # chain node down must not take the page down
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("sync failed: %s", self.last_error)
            return 0

    def tip_height(self) -> int | None:
        try:
            return self.chain.tip_height()
        except Exception:
            return None

    # ------------------------------------------------------------ reads
    def summary(self, slug: str) -> dict | None:
        c = self.store.campaign(slug)
        if c is None:
            return None
        txs = self.store.ledger(slug)
        tx_in = [t for t in txs if t.direction == "in"]
        tx_out = [t for t in txs if t.direction == "out"]
        raised = sum(t.amount_zat for t in tx_in)
        spent = sum(t.amount_zat for t in tx_out)
        return {
            "campaign": impl.to_dict(c),
            "raised_zat": raised,
            "spent_zat": spent,
            "balance_zat": raised - spent,
            "in": [impl.to_dict(t) for t in tx_in],
            "out": [impl.to_dict(t) for t in tx_out],
            "viewing_key": self.viewing_key,
        }

    def campaigns(self) -> list[dict]:
        out = []
        for c in self.store.campaigns():
            s = self.summary(c.slug)
            out.append({
                "campaign": s["campaign"],
                "raised_zat": s["raised_zat"],
                "spent_zat": s["spent_zat"],
                "balance_zat": s["balance_zat"],
                "donations": len(s["in"]),
                "spends": len(s["out"]),
                # amounts only, in time order, for the woven strip on the list page
                "in_amounts": [t["amount_zat"] for t in reversed(s["in"])],
                "out_amounts": [t["amount_zat"] for t in reversed(s["out"])],
            })
        return out

    def lookup(self, code: str) -> tuple[str, dict | None]:
        tx = self.store.find_by_code(code)
        if tx is not None:
            return "found", impl.to_dict(tx)
        pending = self.store.db.execute("SELECT 1 FROM requests WHERE donor_code=?", (code,)).fetchone()
        return ("pending" if pending else "missing"), None

    # ------------------------------------------------------------ writes
    def payment_request(self, slug: str, amount_zat: int, note: str = "") -> dict | None:
        c = self.store.campaign(slug)
        if c is None:
            return None
        req = impl.make_request(c, amount_zat, note)
        self.store.save_request(req)
        return impl.to_dict(req)
