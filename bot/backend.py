"""Where the bot gets fund data from.

ApiBackend talks to the JSON API from CONTRACT.md. DemoBackend keeps a small
in-memory fund so the bot works before the API exists (dry-run, tests, demo).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, fields
from typing import Any, Protocol

from bot._compat import Campaign, LedgerTx, PaymentRequest, make_payment_request


@dataclass
class CampaignSummary:
    campaign: Campaign
    raised_zat: int
    spent_zat: int
    balance_zat: int
    viewing_key: str | None


class FundBackend(Protocol):
    async def campaigns(self) -> list[Campaign]: ...
    async def summary(self, slug: str) -> CampaignSummary | None: ...
    async def create_request(self, slug: str, amount_zat: int) -> PaymentRequest: ...
    async def lookup(self, donor_code: str) -> LedgerTx | None: ...
    async def close(self) -> None: ...


class BackendError(RuntimeError):
    pass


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

    async def _request(self, method: str, path: str, json: Any = None) -> Any:
        session = await self._http()
        try:
            async with session.request(method, self.base_url + path, json=json) as resp:
                if resp.status == 404:
                    return None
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

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()


# Clearly fake testnet-looking addresses: the demo never touches a real wallet.
DEMO_CAMPAIGNS = [
    Campaign(
        slug="shelter-food",
        title_kk="Баспанаға жем",
        title_ru="Корм приюту",
        title_en="Food for the shelter",
        address="utest1demoshelterfood0000000000000000000000000000000000000000",
        goal_zat=5 * 100_000_000,
        created_at="2026-12-19T11:00:00+05:00",
    ),
    Campaign(
        slug="school-books",
        title_kk="Ауыл мектебіне кітап",
        title_ru="Книги сельской школе",
        title_en="Books for a village school",
        address="utest1demoschoolbooks000000000000000000000000000000000000000",
        goal_zat=3 * 100_000_000,
        created_at="2026-12-19T11:00:00+05:00",
    ),
]

DEMO_VIEWING_KEY = "uviewtest1demo-viewing-key-placeholder"


@dataclass
class DemoBackend:
    campaigns_list: list[Campaign] = field(default_factory=lambda: list(DEMO_CAMPAIGNS))
    ledger: dict[str, LedgerTx] = field(default_factory=dict)
    spent: dict[str, int] = field(default_factory=dict)
    issued: dict[str, str] = field(default_factory=dict)  # donor_code -> slug

    def _find(self, slug: str) -> Campaign | None:
        return next((c for c in self.campaigns_list if c.slug == slug), None)

    async def campaigns(self) -> list[Campaign]:
        return list(self.campaigns_list)

    async def summary(self, slug: str) -> CampaignSummary | None:
        c = self._find(slug)
        if c is None:
            return None
        raised = sum(t.amount_zat for t in self.ledger.values() if t.campaign_slug == slug)
        spent = self.spent.get(slug, 0)
        return CampaignSummary(c, raised, spent, raised - spent, DEMO_VIEWING_KEY)

    async def create_request(self, slug: str, amount_zat: int) -> PaymentRequest:
        c = self._find(slug)
        if c is None:
            raise BackendError(f"campaign {slug} not found")
        req = make_payment_request(c, amount_zat)
        self.issued[req.donor_code] = slug
        return req

    async def lookup(self, donor_code: str) -> LedgerTx | None:
        return self.ledger.get(donor_code)

    async def close(self) -> None:
        return None

    def simulate_payment(self, donor_code: str, amount_zat: int, confirmations: int = 0) -> LedgerTx:
        """Pretend the chain saw a donation. Used by dry-run and tests."""
        slug = self.issued.get(donor_code, self.campaigns_list[0].slug)
        tx = LedgerTx(
            txid=f"demo-{donor_code.lower()}",
            campaign_slug=slug,
            direction="in",
            amount_zat=amount_zat,
            memo_raw=f"AQ1|{slug}|{donor_code}",
            donor_code=donor_code,
            note="",
            block_height=1000 + confirmations if confirmations else None,
            confirmations=confirmations,
            seen_at=time.time(),
        )
        self.ledger[donor_code] = tx
        return tx
