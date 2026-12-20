"""Wires the HTTP API to core: store, chain adapter, requests, governance.

CHAIN=mock  deterministic MockChain with demo campaigns and proposals (no network, no keys)
CHAIN=zecd  watch-only zecd wallet (core/chain_zecd.py); campaigns and proposals from FUND_FILE
CHAIN=replay  the recorded second live testnet run from its committed files (api/replay.py): read-only, not live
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

from core import address as addr_mod
from core import audit as audit_mod
from core.crowd import crowd_estimate
from core import explorer as explorer_mod
from core import health as health_mod
from core import votekey
from core import wishes as wishes_mod
from core.chain_mock import MockChain, seed_demo
from core.governance import (VOTE_AMOUNT_ZAT, VoteError, VoteRule, build_vote, check_arguments, check_disclosure,
                             check_milestones, check_recipient_codes, key_levels, load_proposal, tally_all, weights)
from core.memo import (SLUG_RE, MemoError, deleg_memo, normalize_donor_code, normalize_vote_key, validate_slug,
                       vote_memo)
from core.models import MAX_MONEY_ZAT, Campaign, Proposal, utc_now_iso
from core.zip321 import payment_uri
from core.reconcile import reconcile
from core.requests import RequestError, create_payment_request, purge_old_unpaid_requests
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
    rate_limit: bool = True  # per-client limits on lookups, requests and votes (api/ratelimit.py)
    explorer_tx: str = ""  # EXPLORER_TX_URL: https://...{txid}, "off", or "" for the network's default (core/explorer.py)
    trusted_proxies: str = ""  # proxies whose X-Forwarded-For is believed (api/clientip.py); empty: none
    require_anchor: bool = False  # a proposal must be anchored on chain to pass (core/governance.py)
    stale_tip_s: int = health_mod.STALE_TIP_S  # chain tip unchanged this long -> banner (core/health.py)
    public_demo: bool = False  # PUBLIC_DEMO=1: read-only, strict limits, banner (api/publicdemo.py)
    sandbox: bool = True  # PUBLIC_DEMO on the mock chain: per-visitor in-memory try-out (api/sandbox.py); DEMO_SANDBOX=0 turns it off
    sandbox_url: str = ""  # SANDBOX_URL: where the mock sandbox lives when this demo shows the testnet fund

    @classmethod
    def from_env(cls) -> "Settings":
        def fnum(name: str) -> float | None:
            v = os.environ.get(name, "").strip()
            return float(v) if v else None

        def flag(name: str, default: bool) -> bool:
            v = os.environ.get(name, "").strip().lower()
            return default if not v else v not in ("0", "false", "no", "off")

        bday = os.environ.get("VIEWING_KEY_BIRTHDAY", "").strip()
        replay = os.environ.get("CHAIN", "").strip().lower() == "replay"
        return cls(
            rate_limit=flag("RATE_LIMIT", True) or flag("PUBLIC_DEMO", False) or replay,  # a public demo is always limited
            public_demo=flag("PUBLIC_DEMO", False) or replay,
            sandbox=flag("DEMO_SANDBOX", True),
            sandbox_url=os.environ.get("SANDBOX_URL", "").strip(),
            explorer_tx=os.environ.get("EXPLORER_TX_URL", "").strip(),
            trusted_proxies=os.environ.get("TRUSTED_PROXIES", os.environ.get("FORWARDED_ALLOW_IPS", "")).strip(),
            require_anchor=flag("REQUIRE_ANCHOR", False),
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
            stale_tip_s=int(fnum("STALE_TIP_SECONDS") or health_mod.STALE_TIP_S),
        )


def _load_object(spec: str):
    module, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module), attr)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _mtime(path: str | Path) -> float | None:
    try:
        return Path(path).stat().st_mtime
    except OSError:
        return None


def _slug(v: Any) -> str:
    try:
        return validate_slug(v)
    except MemoError as e:
        raise ValueError(f"fund file: bad slug {v!r}: {e}") from None


def _text(d: dict, key: str, *, limit: int = 200, required: bool = True) -> str:
    v = d.get(key)
    if v is None and not required:
        return ""
    if not isinstance(v, str) or (required and not v.strip()) or len(v) > limit:
        raise ValueError(f"fund file: {key} must be a non-empty string of at most {limit} characters")
    return v


def _int(d: dict, key: str, lo: int, hi: int, default: int | None = None) -> int:
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"fund file: {key} must be an integer in {lo}..{hi}")
    return v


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
        # derived views (tallies, weights, key levels) are recomputed only when the store changed
        self._cache_lock = threading.Lock()
        self._cache: dict[str, tuple[Any, Any]] = {}
        self.network = addr_mod.network_name(settings.network)
        if chain is not None:
            self.chain = chain
        elif settings.chain_factory:
            self.chain = _load_object(settings.chain_factory)()
        elif settings.chain == "mock":
            self.chain = MockChain()
        elif settings.chain == "zecd":
            from core.chain_zecd import ZecdChain

            self.chain = ZecdChain.from_env()
        elif settings.chain == "replay":
            from .replay import ReplayChain

            self.chain = ReplayChain()
        else:
            raise ValueError(f"CHAIN must be mock, zecd or replay, got {settings.chain!r}")
        self.replay: dict | None = getattr(self.chain, "replay", None)  # the recorded run, not a live chain

        if isinstance(self.chain, MockChain):
            seed_demo(self.store, self.chain)
            self.viewing_key = settings.viewing_key or self.chain.viewing_key
            self.birthday = settings.viewing_key_birthday or self.chain.birthday
        else:
            infra = ROOT / "infra"
            self.viewing_key = settings.viewing_key or _read_text(infra / "fund.ufvk.txt") or ""
            bday = _read_text(infra / "fund.birthday.txt")
            self.birthday = settings.viewing_key_birthday or (int(bday) if bday else None)
        try:  # sync health survives a restart (core/health.py)
            self.health_state: dict = json.loads(self.store.get_meta("health") or "{}")
        except ValueError:
            self.health_state = {}
        # optional campaign rules (core.governance.VoteRule) and the codes each proposal declares (recipient,
        # conflicted), both from the fund file; none by default, and then every answer is exactly as before
        self.vote_rules: dict[str, VoteRule] = {}
        self.declared: dict[int, dict[str, list[str]]] = {}
        # report or vote per campaign, and the categories donors may name in a wish (core/wishes.py)
        self.modes: dict[str, str] = {}
        self.categories: dict[str, list[wishes_mod.Category]] = {}
        self._fund_pending: str | None = settings.fund_file or None
        self._fund_mtime: float | None = None
        self._load_pending_fund()

    def _load_pending_fund(self) -> None:
        """The watch-only wallet may still be starting: retry on every sync until it answers."""
        if not self._fund_pending:
            return
        try:
            mtime = _mtime(self._fund_pending)
            self.load_fund_file(self._fund_pending)
            self._fund_pending = None
            self._fund_mtime = mtime
        except (OSError, ValueError, KeyError):
            raise
        except Exception as exc:
            # public (/api/health): only the kind of failure; details go to the server log
            self.last_error = f"fund_file_waits_for_wallet: {type(exc).__name__}"
            log.warning("fund file waits for the wallet: %s: %s", type(exc).__name__, exc)

    def _watch_fund_file(self) -> None:
        """The fund publishes a new proposal by rewriting FUND_FILE (infra/live.py propose):
        reload it on the next sync when its modification time changed, no restart needed."""
        f = self.s.fund_file
        if f and not self._fund_pending and self._fund_mtime is not None and _mtime(f) != self._fund_mtime:
            self._fund_pending = f

    # ------------------------------------------------------------ setup
    def load_fund_file(self, path: str | Path) -> None:
        """Campaigns and proposals published by the fund (JSON).

        ``{"campaigns": [{slug, title_kk, title_ru, title_en, address, goal_zat}],
           "proposals": [{id, campaign_slug, title_*, amount_zat, recipient, deadline_height, quorum_bps?,
                          disclosure_*?, milestones?: [{title_*, amount_zat}],
                          arguments?: {for|against|if_approved|if_rejected: {kk, ru, en}}}]}``
        ``address: "auto"`` asks the watch-only wallet for a fresh diversified address once.

        Every field is checked before anything is stored (ValueError otherwise): slugs follow
        the memo grammar, texts are bounded strings, amounts are integers in range, and each
        address must take memos *on the configured network* (no main-net QR on a testnet page).
        """
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError("fund file must be a JSON object")
        camps, props = [], []
        rules: dict[str, VoteRule] = {}
        modes: dict[str, str] = {}
        cats: dict[str, list[wishes_mod.Category]] = {}
        proposed = {str(p.get("campaign_slug")) for p in doc.get("proposals", []) if isinstance(p, dict)}
        declared: dict[int, dict[str, list[str]]] = {}
        for c in doc.get("campaigns", []):
            slug = _slug(c.get("slug"))
            rule = audit_mod.vote_rule_from_dict(c.get("vote_rule"), f"fund file: campaign {slug}: vote_rule")
            if rule is not None:
                rules[slug] = rule
            try:
                cats[slug] = wishes_mod.check_categories(c.get("categories"))
                if slug in proposed or c.get("mode") is not None:
                    modes[slug] = wishes_mod.check_mode(c.get("mode"), has_proposals=slug in proposed)
            except ValueError as e:
                raise ValueError(f"fund file: campaign {slug}: {e}") from None
            addr = c.get("address", "auto")
            if addr == "auto":
                old = self.store.get_campaign(slug)
                addr = old.address if old else str(self.chain.new_address())
            try:
                addr_mod.require_memo_capable(addr, self.network)
            except addr_mod.AddressError as e:
                raise ValueError(f"campaign {slug}: {e}") from None
            camps.append(Campaign(
                slug=slug, title_kk=_text(c, "title_kk"), title_ru=_text(c, "title_ru"), title_en=_text(c, "title_en"),
                address=addr, goal_zat=_int(c, "goal_zat", 0, MAX_MONEY_ZAT),
                created_at=_text(c, "created_at", required=False) or utc_now_iso()))
        known = {c.slug for c in camps} | self.store.campaign_slugs()
        for p in doc.get("proposals", []):
            slug = _slug(p.get("campaign_slug"))
            if slug not in known:
                raise ValueError(f"proposal {p.get('id')!r} names unknown campaign {slug!r}")
            amount = _int(p, "amount_zat", 1, MAX_MONEY_ZAT)
            try:
                disclosure = {f"disclosure_{lang}": check_disclosure(p.get(f"disclosure_{lang}"))
                              for lang in ("kk", "ru", "en")}
                milestones = check_milestones(p.get("milestones"), amount)
                arguments = check_arguments(p.get("arguments"))
                codes = {k: check_recipient_codes(p.get(k), k) for k in ("recipient_codes", "conflicted_codes")}
            except ValueError as e:
                raise ValueError(f"fund file: proposal {p.get('id')!r}: {e}") from None
            if any(codes.values()):
                declared[_int(p, "id", 1, 10**9)] = {k: v for k, v in codes.items() if v}
            props.append(Proposal(
                id=_int(p, "id", 1, 10**9), campaign_slug=slug, title_kk=_text(p, "title_kk"),
                title_ru=_text(p, "title_ru"), title_en=_text(p, "title_en"),
                amount_zat=amount, recipient=_text(p, "recipient", limit=300),
                deadline_height=_int(p, "deadline_height", 0, 10**10),
                created_at=_text(p, "created_at", required=False) or utc_now_iso(),
                quorum_bps=_int(p, "quorum_bps", 0, 10_000, default=0),
                milestones=milestones, arguments=arguments, **disclosure))
        for c in camps:
            self.store.upsert_campaign(c)
        for pr in props:
            self.store.upsert_proposal(pr)
        file_slugs = {c.slug for c in camps}
        self.modes = {s: m for s, m in self.modes.items() if s not in file_slugs} | modes
        self.categories = {s: v for s, v in self.categories.items() if s not in file_slugs} | cats
        self.set_rules({s: r for s, r in self.vote_rules.items() if s not in file_slugs} | rules,
                       {i: d for i, d in self.declared.items() if i not in {pr.id for pr in props}} | declared)

    def set_rules(self, vote_rules: dict[str, VoteRule] | None = None,
                  declared: dict[int, dict[str, list[str]]] | None = None) -> None:
        """Campaign rules and declared codes (the fund file, or a test); derived views are rebuilt."""
        self.vote_rules = dict(vote_rules or {})
        self.declared = {int(k): dict(v) for k, v in (declared or {}).items()}
        with self._cache_lock:
            self._cache.clear()

    def _proposals(self, slug: str | None = None) -> list[Proposal]:
        """The store's proposals, with the codes the fund file declares for them (part of the anchored digest)."""
        out = self.store.list_proposals(slug)
        if not self.declared:
            return out
        return [load_proposal(p.to_dict() | self.declared[p.id]) if p.id in self.declared else p for p in out]

    def mode(self, slug: str) -> str:
        """``report`` (the default: what came in and what went out, no voting) or ``vote`` (core/wishes.py).
        Set by the campaign's ``mode`` in the fund file; without it, a campaign the fund publishes proposals for
        votes, any other one only reports."""
        m = self.modes.get(slug)
        if m:
            return m
        return "vote" if self.store.list_proposals(slug) else wishes_mod.DEFAULT_MODE

    def wishes(self, slug: str) -> dict:
        """Donor wishes next to actual spending, per category, from confirmed chain rows (core/wishes.py)."""
        cats = self.categories.get(slug, [])
        return self._cached(f"wishes:{slug}", lambda: wishes_mod.summarize(self.store.list_ledger(slug), slug, cats))

    def _rules(self) -> dict[str, VoteRule] | None:
        return self.vote_rules or None

    # ------------------------------------------------------------ sync
    def sync(self) -> int:
        try:
            with self._lock:
                self._watch_fund_file()
                self._load_pending_fund()
                if self._fund_pending:
                    self._health(None, "fund_file_waits_for_wallet")
                    return 0
                self._run_autopay()
                r = sync(self.chain, self.store)
                # only after a sync that succeeded: every payment the chain reports is in the ledger now
                purge_old_unpaid_requests(self.store)
            self.last_sync = r.at
            self.last_error = None
            self._health(r.tip_height, None)
            return r.inserted + r.updated
        except Exception as exc:  # chain node down must not take the page down
            # /api/health is public: show the kind of failure only (no hosts, ports or RPC text)
            self.last_error = type(exc).__name__
            self._health(None, self.last_error)
            log.warning("sync failed: %s: %s", type(exc).__name__, exc)
            return 0

    def _health(self, tip: int | None, error: str | None) -> None:
        self.health_state = health_mod.record(self.health_state, tip=tip, error=error)
        try:
            self.store.set_meta("health", json.dumps(self.health_state, sort_keys=True))
        except Exception:  # the store itself may be the problem; the in-memory state still answers
            pass

    def health(self) -> dict:
        return health_mod.assess(self.health_state, sync_interval=self.s.sync_interval,
                                 chain_moves=not isinstance(self.chain, MockChain), stale_tip=self.s.stale_tip_s)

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
    def _cached(self, name: str, build):
        """``build()`` once per store version: tallies and key checks are not redone per request."""
        key = (self.store.version, self.store.get_tip())
        with self._cache_lock:
            hit = self._cache.get(name)
            if hit is not None and hit[0] == key:
                return hit[1]
            value = build()
            self._cache[name] = (key, value)
            return value

    def _all_tallies(self) -> dict[int, dict]:
        def build() -> dict[int, dict]:
            props = self._proposals()
            if not props:
                return {}
            tip = self.store.get_tip() or 0
            res = tally_all(props, self.store.list_ledger(), tip, require_anchor=self.s.require_anchor,
                            vote_rules=self._rules())
            return {p.id: res[p.id].to_dict() for p in props}

        return self._cached("tallies", build)

    def _tallies(self, slug: str | None = None) -> list[dict]:
        all_ = self._all_tallies()
        return [t for _, t in sorted(all_.items()) if slug is None or t["proposal"]["campaign_slug"] == slug]

    def _gov_view(self) -> dict:
        """Weights per campaign and key levels per code at the current tip (for /api/voting)."""
        def build() -> dict:
            ledger = self.store.list_ledger()
            tip = self.store.get_tip() or 0
            return {
                "weights": {c.slug: weights(ledger, c.slug, tip) for c in self.store.list_campaigns()},
                "levels": key_levels(ledger),
            }

        return self._cached("gov", build)

    def regions(self, lang: str = "kk") -> dict:
        from core import regions as regions_mod

        return self._cached(f"regions:{lang}", lambda: regions_mod.summary(self.store.list_ledger(None, "in"), lang))

    def summary(self, slug: str) -> dict | None:
        c = self.store.get_campaign(slug)
        if c is None:
            return None
        t = self.store.totals(slug)
        out = {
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
            "viewing_key_sha256": audit_mod.ufvk_fingerprint(self.viewing_key) if self.viewing_key else None,
            "viewing_key_birthday": self.birthday,
            "tip_height": self.store.get_tip(),
            "crowd": crowd_estimate(self.store.list_ledger(slug, "in")),
            "mode": self.mode(slug),
            "wishes": self.wishes(slug),
        }
        if out["mode"] == "report":  # report only: no voting on this campaign, so no proposals to show
            out["proposals"] = []
        if slug in self.vote_rules:  # only for a campaign with a rule: other answers keep their keys
            out["vote_rule"] = self.vote_rules[slug].to_dict()
        return out

    def campaigns(self) -> list[dict]:
        out = []
        for c in self.store.list_campaigns():
            t = self.store.totals(c.slug)
            ins = [x for x in self.store.list_ledger(c.slug, "in") if x.confirmed]
            outs = [x for x in self.store.list_ledger(c.slug, "out") if x.confirmed and x.kind != "anchor"]
            tallies = self._tallies(c.slug) if self.mode(c.slug) == "vote" else []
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
                "mode": self.mode(c.slug),
            })
        return out

    def lookup(self, code: str) -> tuple[str, dict | None]:
        """("found", tx + reconciliation) or ("not_found", None).

        An unpaid request answers exactly like an unknown code: whether a code was
        *requested* is off-chain metadata and must not be probeable.
        """
        txs = [x for x in self.store.lookup_donor(code) if x.kind != "deleg"]  # a delegation is not a donation
        if not txs:
            return "not_found", None
        rec = reconcile(code, self.store.get_request(code), txs).to_dict()
        d = txs[0].to_dict()
        d["reconciliation"] = rec
        return "found", d

    def proposals(self, slug: str | None = None) -> list[dict]:
        if slug is not None and not SLUG_RE.match(slug):
            return []
        # a report-only campaign has no voting: its proposals are hidden here as on its page
        tallies = self._tallies(slug)
        voting = {s for s in {t["proposal"]["campaign_slug"] for t in tallies} if self.mode(s) == "vote"}
        return [t for t in tallies if t["proposal"]["campaign_slug"] in voting]

    def proposal(self, pid: int) -> dict | None:
        t = self._all_tallies().get(pid)
        return t if t is not None and self.mode(t["proposal"]["campaign_slug"]) == "vote" else None

    def voting(self, code: str) -> dict:
        view = self._gov_view()
        w = {slug: m[code] for slug, m in view["weights"].items() if m.get(code)}
        return {
            "donor_code": code,
            "next_level": view["levels"].get(code, -1) + 1,
            "chain_len": votekey.CHAIN_LEN,
            "weights": w,
            "vote_amount_zat": VOTE_AMOUNT_ZAT,
        }

    # ------------------------------------------------------------ audit, reports, receipts
    @property
    def report_network(self) -> str:
        # the same label `python -m core.audit` writes, so both produce identical bytes
        if self.replay:
            return self.chain.network
        return "demo (MockChain)" if isinstance(self.chain, MockChain) else self.s.network

    @property
    def explorer_tx(self) -> str | None:
        """Explorer URL template for the page; none on the demo chain unless set explicitly."""
        if self.replay:  # the run's txids are real testnet transactions
            return explorer_mod.tx_template(self.chain.network, self.s.explorer_tx)
        if isinstance(self.chain, MockChain) and not self.s.explorer_tx:
            return None
        return explorer_mod.tx_template(self.s.network, self.s.explorer_tx)

    def _audit(self, as_of: int | None = None):
        tip = self.store.get_tip() or 0
        h = tip if as_of is None else max(0, min(int(as_of), tip))

        def build():
            slugs = [c.slug for c in self.store.list_campaigns()]
            return audit_mod.audit(self.store.list_ledger(), slugs, self._proposals(), h,
                                   require_anchor=self.s.require_anchor, vote_rules=self._rules())

        return self._cached(f"audit:{h}", build)

    def report(self, month: str | None = None) -> dict | None:
        """Manifest of the downloadable report (whole history, or one month by block time)."""
        a = self._audit()
        months = sorted({r.seen_at[:7] for r in a.rows if r.block_height is not None and r.seen_at})
        start = 0
        if month:
            hs = audit_mod.month_heights(a.rows, month)
            if hs is None:
                return None
            start, end = hs
            a = self._audit(end)
        files = audit_mod.report_files(a, start, self.report_network)
        src = (f"--from-export {self.replay['export']} --require-anchor" if self.replay
               else "--mock" if isinstance(self.chain, MockChain) else "--zecd")
        return {
            "month": month, "months": months, "from_height": start, "as_of_height": a.as_of,
            "network": self.report_network,
            "files": {n: {"sha256": audit_mod.sha256_hex(b), "bytes": len(b)} for n, b in files.items()
                      if n != "SHA256SUMS"},
            "command": f"python -m core.audit report {src} --from-height {start} --as-of {a.as_of}",
            "_files": files,
        }

    def export_pack(self, slug: str, fmt: str) -> tuple[bytes, str, str] | None:
        """The campaign's auditor pack (core/auditpack.py) from the same recomputed audit as the report."""
        if self.store.get_campaign(slug) is None:
            return None
        from tools.export import pack_from_audit

        wallet = None
        bal = getattr(self.chain, "balance_zat", None)
        if callable(bal):
            try:
                wallet = int(bal())
            except Exception:  # wallet unreachable: the pack says "not available", never a wrong match
                wallet = None
        return pack_from_audit(self._audit(), slug, self.report_network, wallet, fmt)

    def receipt(self, code: str) -> dict | None:
        return audit_mod.receipt(self._audit(), code)

    def explain(self, slug: str, lang: str = "kk") -> dict | None:
        """The campaign's audit in plain sentences (core.explain): numbers from the recomputed audit,
        checks = invariants + this app's published numbers compared with it. Optional local-model
        rewording only with EXPLAIN_LLM=1 on the server, behind the number guard."""
        from core import explain as ex

        c = self.store.get_campaign(slug)
        if c is None:
            return None
        a = self._audit()
        s = self.summary(slug)
        extra = audit_mod.compare_with_api(a, {slug: s}, self._tallies(slug))
        sentences = ex.explain(a, slug, lang, title=c.title(lang), extra_checks=extra)
        text, source, note = " ".join(sentences), "template", "numbers from core.audit, not from a model"
        if os.environ.get("EXPLAIN_LLM") == "1":
            runtime, why = ex.find_runtime()
            res = ex.rephrase(text, lang, runtime, why_none=why)
            text, source, note = res["text"], res["source"], res["note"]
        f = ex.facts(a, slug, extra)
        return {"slug": slug, "lang": lang, "as_of_height": a.as_of, "sentences": sentences, "text": text,
                "source": source, "note": note,
                "checks": {"total": f["checks_total"], "failed": f["checks_failed"]}}

    # ------------------------------------------------------------ writes
    def payment_request(self, slug: str, amount_zat: int, note: str = "", donor_code: str | None = None,
                        lang: str = "kk", wish: str | None = None) -> dict | None:
        """``wish``: one of the campaign's category codes; it goes in front of the note as ``#<code>``
        (core/wishes.py). The fund reads it as a wish, not an order."""
        c = self.store.get_campaign(slug) if SLUG_RE.match(slug or "") else None
        if c is None:
            return None
        if wish is not None:
            if wish not in {x.code for x in self.categories.get(slug, [])}:
                raise BackendError(422, "unknown_category")
            note = wishes_mod.with_wish(wish, note)
        try:
            req = create_payment_request(c, amount_zat, text=note, lang=lang, store=self.store,
                                         donor_code=donor_code, network=self.network)
        except RequestError as e:
            raise BackendError(409 if "already used" in str(e) else 422, str(e)) from None
        if self.s.mock_autopay is not None:
            self._autopay.append((time.time() + self.s.mock_autopay, "in", amount_zat or 10_000_000, req.memo))
        out = req.to_dict()
        out["crowd"] = crowd_estimate(self.store.list_ledger(slug, "in"), req.amount_zat, req.donor_code)
        return out

    def vote_request(self, pid: int, choice: str, *, vote_key: str | None = None, level: int | None = None,
                     lang: str = "kk") -> dict | None:
        """A vote takes only the one key it reveals and its level; the seed never reaches the server (CONTRACT.md)."""
        p = self.store.get_proposal(pid)
        if p is None:
            return None
        if self.mode(p.campaign_slug) == "report":
            raise BackendError(409, "voting_off")  # the fund runs this campaign as a report, without voting
        c = self.store.get_campaign(p.campaign_slug)
        ledger = self.store.list_ledger()
        tip = self.store.get_tip() or 0
        rule = self.vote_rules.get(p.campaign_slug)
        abstain = choice == "abstain"
        try:
            if abstain and not (rule and rule.abstain):
                raise VoteError("abstain_off")  # the campaign does not count abstain: it would be no vote
            if vote_key is not None and level is not None:
                # build_vote checks the key, the weight, the level and the deadline for any choice; an abstain
                # vote differs only in the choice field of the memo
                v = build_vote(p, c, ledger, tip, "yes" if abstain else choice, vote_key=vote_key, level=level,
                               lang=lang)
            else:
                raise VoteError("vote_key_required")
        except VoteError as e:
            raise BackendError(409 if str(e) in ("voting_closed", "stale_level", "abstain_off") else 422,
                               str(e)) from None
        if abstain:
            v.choice = "abstain"
            v.memo = vote_memo(p.campaign_slug, p.id, v.donor_code, "abstain", v.level, vote_key)
            v.uri = payment_uri(c.address, v.amount_zat, v.memo, label=f"P{p.id}: {p.title(lang)}")
        if self.s.mock_autopay is not None:
            self._autopay.append((time.time() + self.s.mock_autopay, "in", v.amount_zat, v.memo))
        return v.to_dict()

    def delegate_request(self, slug: str, delegate_code: str | None, *, vote_key: str, level: int,
                         lang: str = "kk") -> dict | None:
        """A DELEG memo link (core/memo.py): the code's weight in this campaign goes with the delegate's votes,
        or back to the code itself with ``delegate_code=None``. Like a vote it takes only the one key it
        reveals; only under the campaign's VoteRule(delegation=True)."""
        c = self.store.get_campaign(slug) if SLUG_RE.match(slug or "") else None
        if c is None:
            return None
        if self.mode(slug) == "report":
            raise BackendError(409, "voting_off")
        rule = self.vote_rules.get(slug)
        if not (rule and rule.delegation):
            raise BackendError(409, "delegation_off")
        try:
            to = None if delegate_code is None else normalize_donor_code(delegate_code)
        except MemoError:
            raise BackendError(422, "bad_delegate") from None
        if not 0 <= level <= votekey.CHAIN_LEN:
            raise BackendError(422, "vote_keys_used_up" if level > votekey.CHAIN_LEN else "bad_level")
        try:
            code = votekey.code_of_base(votekey.step_n(normalize_vote_key(vote_key), level))
        except MemoError:
            raise BackendError(422, "bad_key") from None
        if to == code:
            raise BackendError(422, "self_delegation")
        ledger = self.store.list_ledger()
        tip = self.store.get_tip() or 0
        w = weights(ledger, slug, tip).get(code, 0)
        if w <= 0:
            raise BackendError(422, "no_weight")
        if level < key_levels(ledger).get(code, -1) + 1:
            raise BackendError(409, "stale_level")
        memo = deleg_memo(slug, code, to, level, vote_key)
        uri = payment_uri(c.address, VOTE_AMOUNT_ZAT, memo, label=c.title(lang))
        if self.s.mock_autopay is not None:
            self._autopay.append((time.time() + self.s.mock_autopay, "in", VOTE_AMOUNT_ZAT, memo))
        return {"campaign_slug": slug, "address": c.address, "amount_zat": VOTE_AMOUNT_ZAT, "donor_code": code,
                "delegate_code": to, "level": level, "memo": memo, "uri": uri, "weight_zat": w}


def normalize_code(code: str) -> str | None:
    try:
        return normalize_donor_code(code)
    except MemoError:
        return None
