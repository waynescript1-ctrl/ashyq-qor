"""Wires the HTTP API to core: store, chain adapter, requests, governance.

CHAIN=mock  deterministic MockChain with demo campaigns and proposals (no network, no keys)
CHAIN=zecd  watch-only zecd wallet (core/chain_zecd.py); campaigns and proposals from FUND_FILE
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core import votekey
from core.chain_mock import MockChain, seed_demo
from core.governance import VOTE_AMOUNT_ZAT, VoteError, build_vote, build_vote_from_seed, key_levels, tally_all, weights
from core.memo import MemoError, normalize_donor_code
from core.models import Campaign, Proposal, utc_now_iso
from core.reconcile import reconcile
from core.requests import RequestError, create_payment_request
from core.store import Store
from core.sync import sync

log = logging.getLogger("ashyq.api")
ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    chain: str = "mock"
    db_path: str = "data/ashyq.sqlite"
    sync_interval: float = 20.0
    viewing_key: str = ""
    viewing_key_birthday: int | None = None
    zec_kzt: float | None = None
    network: str = "testnet"
    mock_autopay: float | None = None
    chain_factory: str = ""
    fund_file: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        def fnum(name: str) -> float | None:
            v = os.environ.get(name, "").strip()
            return float(v) if v else None

        bday = os.environ.get("VIEWING_KEY_BIRTHDAY", "").strip()
        return cls(
            chain=os.environ.get("CHAIN", "mock").strip().lower(),
            db_path=os.environ.get("ASHYQ_DB", "data/ashyq.sqlite"),
            sync_interval=fnum("SYNC_INTERVAL") or 20.0,
            viewing_key=os.environ.get("VIEWING_KEY", "").strip(),
            viewing_key_birthday=int(bday) if bday else None,
            zec_kzt=fnum("ZEC_KZT"),
            network=os.environ.get("ZCASH_NETWORK", "testnet"),
            mock_autopay=fnum("MOCK_AUTOPAY"),
            chain_factory=os.environ.get("CHAIN_FACTORY", "").strip(),
            fund_file=os.environ.get("FUND_FILE", "").strip(),
        )


def _load_object(spec: str):
    module, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module), attr)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


class BackendError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class Backend:
    def __init__(self, settings: Settings, chain: Any = None):
        self.s = settings
        self.store = Store(settings.db_path)
        self.last_sync: str | None = None
        self.last_error: str | None = None
        self._autopay: list[tuple[float, str, int, str]] = []  # (due, direction, amount, memo), mock only
        self._lock = threading.Lock()
        if chain is not None:
            self.chain = chain
        elif settings.chain_factory:
            self.chain = _load_object(settings.chain_factory)()
        elif settings.chain == "mock":
            self.chain = MockChain()
        elif settings.chain == "zecd":
            from core.chain_zecd import ZecdChain

            self.chain = ZecdChain.from_env()
        else:
            raise ValueError(f"CHAIN must be mock or zecd, got {settings.chain!r}")

        if isinstance(self.chain, MockChain):
            seed_demo(self.store, self.chain)
            self.viewing_key = settings.viewing_key or self.chain.viewing_key
            self.birthday = settings.viewing_key_birthday or self.chain.birthday
        else:
            infra = ROOT / "infra"
            self.viewing_key = settings.viewing_key or _read_text(infra / "fund.ufvk.txt") or ""
            bday = _read_text(infra / "fund.birthday.txt")
            self.birthday = settings.viewing_key_birthday or (int(bday) if bday else None)
        self._fund_pending: str | None = settings.fund_file or None
        self._load_pending_fund()

    def _load_pending_fund(self) -> None:
        """The watch-only wallet may still be starting: retry on every sync until it answers."""
        if not self._fund_pending:
            return
        try:
            self.load_fund_file(self._fund_pending)
            self._fund_pending = None
        except (OSError, ValueError, KeyError):
            raise
        except Exception as exc:
            self.last_error = f"fund file waits for the wallet: {type(exc).__name__}: {exc}"
            log.warning(self.last_error)

    # ------------------------------------------------------------ setup
    def load_fund_file(self, path: str | Path) -> None:
        """Campaigns and proposals published by the fund (JSON).

        ``{"campaigns": [{slug, title_kk, title_ru, title_en, address, goal_zat}],
           "proposals": [{id, campaign_slug, title_*, amount_zat, recipient, deadline_height}]}``
        ``address: "auto"`` asks the watch-only wallet for a fresh diversified address once.
        """
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        for c in doc.get("campaigns", []):
            addr = c.get("address", "auto")
            if addr == "auto":
                old = self.store.get_campaign(c["slug"])
                addr = old.address if old else str(self.chain.new_address())
            self.store.upsert_campaign(Campaign(
                slug=c["slug"], title_kk=c["title_kk"], title_ru=c["title_ru"], title_en=c["title_en"],
                address=addr, goal_zat=int(c["goal_zat"]), created_at=c.get("created_at") or utc_now_iso()))
        for p in doc.get("proposals", []):
            self.store.upsert_proposal(Proposal(
                id=int(p["id"]), campaign_slug=p["campaign_slug"], title_kk=p["title_kk"], title_ru=p["title_ru"],
                title_en=p["title_en"], amount_zat=int(p["amount_zat"]), recipient=p["recipient"],
                deadline_height=int(p["deadline_height"]), created_at=p.get("created_at") or utc_now_iso()))

    # ------------------------------------------------------------ sync
    def sync(self) -> int:
        try:
            with self._lock:
                self._load_pending_fund()
                if self._fund_pending:
                    return 0
                self._run_autopay()
                r = sync(self.chain, self.store)
            self.last_sync = r.at
            self.last_error = None
            return r.inserted + r.updated
        except Exception as exc:  # chain node down must not take the page down
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("sync failed: %s", self.last_error)
            return 0

    def _run_autopay(self) -> None:
        """Mock demo only: pretend the donor's wallet paid after MOCK_AUTOPAY seconds."""
        if self.s.mock_autopay is None or not isinstance(self.chain, MockChain):
            return
        if any(r.block_height is None for r in self.chain._txs):
            self.chain.mine()  # what was paid at the last sync confirms now
        now = time.time()
        due = [x for x in self._autopay if x[0] <= now]
        self._autopay = [x for x in self._autopay if x[0] > now]
        for _, direction, amount, memo in due:
            self.chain.add_tx(direction, amount, memo)

    def tip_height(self) -> int | None:
        try:
            return int(self.chain.tip_height())
        except Exception:
            return self.store.get_tip()

    # ------------------------------------------------------------ reads
    def _tallies(self, slug: str | None = None) -> list[dict]:
        props = self.store.list_proposals(slug)
        if not props:
            return []
        tip = self.store.get_tip() or 0
        res = tally_all(props, self.store.list_ledger(), tip)
        return [res[p.id].to_dict() for p in props]

    def summary(self, slug: str) -> dict | None:
        c = self.store.get_campaign(slug)
        if c is None:
            return None
        t = self.store.totals(slug)
        return {
            "campaign": c.to_dict(),
            "raised_zat": t["raised_zat"],
            "spent_zat": t["spent_zat"],
            "balance_zat": t["balance_zat"],
            "pending_in_zat": t["pending_in_zat"],
            "pending_out_zat": t["pending_out_zat"],
            "votes_zat": t["votes_zat"],
            "in": [x.to_dict() for x in self.store.list_ledger(slug, "in")],
            "out": [x.to_dict() for x in self.store.list_ledger(slug, "out")],
            "proposals": self._tallies(slug),
            "viewing_key": self.viewing_key,
            "viewing_key_birthday": self.birthday,
            "tip_height": self.store.get_tip(),
        }

    def campaigns(self) -> list[dict]:
        out = []
        for c in self.store.list_campaigns():
            t = self.store.totals(c.slug)
            ins = [x for x in self.store.list_ledger(c.slug, "in") if x.confirmed]
            outs = [x for x in self.store.list_ledger(c.slug, "out") if x.confirmed]
            tallies = self._tallies(c.slug)
            out.append({
                "campaign": c.to_dict(),
                "raised_zat": t["raised_zat"],
                "spent_zat": t["spent_zat"],
                "balance_zat": t["balance_zat"],
                "pending_in_zat": t["pending_in_zat"],
                "donations": t["donations"],
                "spends": len(outs),
                # amounts only, in time order, for the woven strip on the list page
                "in_amounts": [x.amount_zat for x in reversed(ins)],
                "out_amounts": [x.amount_zat for x in reversed(outs)],
                "proposals": len(tallies),
                "proposals_open": sum(1 for x in tallies if x["status"] == "open"),
            })
        return out

    def lookup(self, code: str) -> tuple[str, dict | None]:
        txs = self.store.lookup_donor(code)
        req = self.store.get_request(code)
        rec = reconcile(code, req, txs).to_dict()
        if txs:
            d = txs[0].to_dict()
            d["reconciliation"] = rec
            return "found", d
        return ("pending" if req else "missing"), None

    def proposals(self, slug: str | None = None) -> list[dict]:
        return self._tallies(slug)

    def proposal(self, pid: int) -> dict | None:
        p = self.store.get_proposal(pid)
        if p is None:
            return None
        tip = self.store.get_tip() or 0
        return tally_all([p], self.store.list_ledger(), tip)[pid].to_dict()

    def voting(self, code: str) -> dict:
        ledger = self.store.list_ledger()
        tip = self.store.get_tip() or 0
        w = {}
        for c in self.store.list_campaigns():
            z = weights(ledger, c.slug, tip).get(code, 0)
            if z:
                w[c.slug] = z
        return {
            "donor_code": code,
            "next_level": key_levels(ledger).get(code, -1) + 1,
            "chain_len": votekey.CHAIN_LEN,
            "weights": w,
            "vote_amount_zat": VOTE_AMOUNT_ZAT,
        }

    # ------------------------------------------------------------ writes
    def payment_request(self, slug: str, amount_zat: int, note: str = "", donor_code: str | None = None,
                        lang: str = "kk") -> dict | None:
        c = self.store.get_campaign(slug)
        if c is None:
            return None
        try:
            req = create_payment_request(c, amount_zat, text=note, lang=lang, store=self.store,
                                         donor_code=donor_code)
        except RequestError as e:
            raise BackendError(409 if "already used" in str(e) else 422, str(e)) from None
        if self.s.mock_autopay is not None:
            self._autopay.append((time.time() + self.s.mock_autopay, "in", amount_zat or 10_000_000, req.memo))
        return req.to_dict()

    def vote_request(self, pid: int, choice: str, *, vote_key: str | None = None, level: int | None = None,
                     seed: str | None = None, lang: str = "kk") -> dict | None:
        p = self.store.get_proposal(pid)
        if p is None:
            return None
        c = self.store.get_campaign(p.campaign_slug)
        ledger = self.store.list_ledger()
        tip = self.store.get_tip() or 0
        try:
            if seed:
                v = build_vote_from_seed(p, c, ledger, tip, choice, seed, lang=lang)
            elif vote_key is not None and level is not None:
                v = build_vote(p, c, ledger, tip, choice, vote_key=vote_key, level=level, lang=lang)
            else:
                raise VoteError("vote_key_required")
        except VoteError as e:
            raise BackendError(409 if str(e) in ("voting_closed", "stale_level") else 422, str(e)) from None
        if self.s.mock_autopay is not None:
            self._autopay.append((time.time() + self.s.mock_autopay, "in", v.amount_zat, v.memo))
        return v.to_dict()


def normalize_code(code: str) -> str | None:
    try:
        return normalize_donor_code(code)
    except MemoError:
        return None
