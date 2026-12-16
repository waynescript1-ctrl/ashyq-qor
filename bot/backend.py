"""Where the bot gets fund data from.

ApiBackend talks to the JSON API from CONTRACT.md. DemoBackend runs core in
memory (MockChain + Store + sync), so the bot shows the same demo campaigns,
proposals and votes as the API in mock mode, without a server.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any, Protocol

from core.chain_mock import DEMO_VIEWING_KEY, MockChain, seed_demo
from core.governance import VoteError, VoteRequest, build_vote_from_seed, tally_all
from core.models import Campaign, LedgerTx, PaymentRequest
from core.requests import RequestError, create_payment_request
from core.store import Store
from core.sync import sync


@dataclass
class CampaignSummary:
    campaign: Campaign
    raised_zat: int
    spent_zat: int
    balance_zat: int
    viewing_key: str | None
    viewing_key_birthday: int | None = None


class FundBackend(Protocol):
    async def campaigns(self) -> list[Campaign]: ...
    async def summary(self, slug: str) -> CampaignSummary | None: ...
    async def create_request(self, slug: str, amount_zat: int) -> PaymentRequest: ...
    async def lookup(self, donor_code: str) -> LedgerTx | None: ...
    async def proposals(self, slug: str) -> list[dict[str, Any]]: ...
    async def proposal(self, pid: int) -> dict[str, Any] | None: ...
    async def vote_request(self, pid: int, choice: str, seed: str, lang: str = "kk") -> VoteRequest: ...
    async def close(self) -> None: ...


class BackendError(RuntimeError):
    pass


class VoteRejected(BackendError):
    """The fund refused to build the vote; ``reason`` is the API detail (voting_closed, no_weight, ...)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _build(cls: type, data: dict[str, Any]) -> Any:
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


class ApiBackend:
    def __init__(self, base_url: str, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = None

    async def _http(self):
        import aiohttp

        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout)
            )
        return self._session

    async def _request(self, method: str, path: str, json: Any = None, params: Any = None) -> Any:
        session = await self._http()
        try:
            async with session.request(method, self.base_url + path, json=json, params=params) as resp:
                if resp.status == 404:
                    return None
                if resp.status in (409, 422) and path.endswith("/vote"):
                    try:
                        detail = (await resp.json()).get("detail")
                    except Exception:
                        detail = None
                    raise VoteRejected(detail if isinstance(detail, str) else "rejected")
                if resp.status >= 400:
                    raise BackendError(f"{method} {path}: HTTP {resp.status}")
                return await resp.json()
        except BackendError:
            raise
        except Exception as exc:  # network errors, bad JSON
            raise BackendError(f"{method} {path}: {exc}") from exc

    async def campaigns(self) -> list[Campaign]:
        data = await self._request("GET", "/api/campaigns") or []
        if isinstance(data, dict):
            data = data.get("campaigns", [])
        out = []
        for item in data:
            if "campaign" in item:
                item = item["campaign"]
            out.append(_build(Campaign, item))
        return out

    async def summary(self, slug: str) -> CampaignSummary | None:
        data = await self._request("GET", f"/api/campaigns/{slug}")
        if not data:
            return None
        return CampaignSummary(
            campaign=_build(Campaign, data["campaign"]),
            raised_zat=int(data.get("raised_zat", 0)),
            spent_zat=int(data.get("spent_zat", 0)),
            balance_zat=int(data.get("balance_zat", 0)),
            viewing_key=data.get("viewing_key"),
            viewing_key_birthday=data.get("viewing_key_birthday"),
        )

    async def create_request(self, slug: str, amount_zat: int) -> PaymentRequest:
        data = await self._request(
            "POST", f"/api/campaigns/{slug}/request", json={"amount_zat": amount_zat}
        )
        if not data:
            raise BackendError(f"campaign {slug} not found")
        return _build(PaymentRequest, data)

    async def lookup(self, donor_code: str) -> LedgerTx | None:
        data = await self._request("GET", f"/api/lookup/{donor_code}")
        return _build(LedgerTx, data) if data else None

    async def proposals(self, slug: str) -> list[dict[str, Any]]:
        return await self._request("GET", "/api/proposals", params={"campaign": slug}) or []

    async def proposal(self, pid: int) -> dict[str, Any] | None:
        return await self._request("GET", f"/api/proposals/{pid}")

    async def vote_request(self, pid: int, choice: str, seed: str, lang: str = "kk") -> VoteRequest:
        data = await self._request(
            "POST", f"/api/proposals/{pid}/vote", json={"choice": choice, "seed": seed, "lang": lang}
        )
        if not data:
            raise VoteRejected("proposal_not_found")
        return _build(VoteRequest, data)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()


class DemoBackend:
    """core in memory: the MockChain demo fund (never touches a real wallet)."""

    def __init__(self) -> None:
        self.chain = MockChain()
        self.store = Store(":memory:")
        seed_demo(self.store, self.chain)
        sync(self.chain, self.store)
        self.issued: dict[str, str] = {}  # donor_code -> slug, for dry-run "!pay last"
        self._txids: dict[str, str] = {}

    async def campaigns(self) -> list[Campaign]:
        return self.store.list_campaigns()

    async def summary(self, slug: str) -> CampaignSummary | None:
        c = self.store.get_campaign(slug)
        if c is None:
            return None
        t = self.store.totals(slug)
        return CampaignSummary(c, t["raised_zat"], t["spent_zat"], t["balance_zat"],
                               self.chain.viewing_key, self.chain.birthday)

    async def create_request(self, slug: str, amount_zat: int) -> PaymentRequest:
        c = self.store.get_campaign(slug)
        if c is None:
            raise BackendError(f"campaign {slug} not found")
        try:
            req = create_payment_request(c, amount_zat, store=self.store)
        except RequestError as e:
            raise BackendError(str(e)) from None
        self.issued[req.donor_code] = slug
        return req

    async def lookup(self, donor_code: str) -> LedgerTx | None:
        found = self.store.lookup_donor(donor_code)
        return found[0] if found else None

    def _tallies(self, props) -> list[dict[str, Any]]:
        if not props:
            return []
        res = tally_all(props, self.store.list_ledger(), self.store.get_tip() or 0)
        return [res[p.id].to_dict() for p in props]

    async def proposals(self, slug: str) -> list[dict[str, Any]]:
        return self._tallies(self.store.list_proposals(slug))

    async def proposal(self, pid: int) -> dict[str, Any] | None:
        p = self.store.get_proposal(pid)
        return self._tallies([p])[0] if p else None

    async def vote_request(self, pid: int, choice: str, seed: str, lang: str = "kk") -> VoteRequest:
        p = self.store.get_proposal(pid)
        if p is None:
            raise VoteRejected("proposal_not_found")
        c = self.store.get_campaign(p.campaign_slug)
        try:
            return build_vote_from_seed(p, c, self.store.list_ledger(), self.store.get_tip() or 0,
                                        choice, seed, lang=lang)
        except VoteError as e:
            raise VoteRejected(str(e)) from None

    async def close(self) -> None:
        return None

    def simulate_payment(self, donor_code: str, amount_zat: int, confirmations: int = 0) -> LedgerTx:
        """Pretend the chain saw a donation (once per code), then mine up to ``confirmations``."""
        slug = self.issued.get(donor_code, self.store.list_campaigns()[0].slug)
        if donor_code not in self._txids:
            self._txids[donor_code] = self.chain.add_donation(slug, donor_code, amount_zat)
        sync(self.chain, self.store)
        tx = self.store.lookup_donor(donor_code)[0]
        if confirmations > tx.confirmations:
            self.chain.mine(confirmations - tx.confirmations)
            sync(self.chain, self.store)
        return self.store.lookup_donor(donor_code)[0]

    def simulate_spend(self, slug: str, amount_zat: int, receipt: str) -> None:
        self.chain.add_spend(slug, amount_zat, receipt, mined=True)
        sync(self.chain, self.store)


__all__ = ["ApiBackend", "BackendError", "CampaignSummary", "DemoBackend", "FundBackend", "VoteRejected",
           "DEMO_VIEWING_KEY"]
