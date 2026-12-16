"""ApiBackend against a tiny fake server shaped like CONTRACT.md."""

import asyncio

import bot_support  # noqa: F401
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot.backend import ApiBackend, BackendError, VoteRejected
from core import votekey

SEED = "0123456789ABCDEF"

CAMPAIGN = {
    "slug": "shelter-food", "title_kk": "Баспанаға жем", "title_ru": "Корм приюту",
    "title_en": "Food for the shelter", "address": "utest1x", "goal_zat": 500_000_000,
    "created_at": "2026-12-19T12:00:00Z",
}
TX = {
    "txid": "ab", "campaign_slug": "shelter-food", "direction": "in", "amount_zat": 5_000_000,
    "memo_raw": "AQ1|shelter-food|7K3QX9MD", "donor_code": "7K3QX9MD", "note": "",
    "block_height": 10, "confirmations": 2, "seen_at": "2026-12-19T12:00:00Z", "extra": 1,
}


def make_app():
    app = web.Application()

    async def campaigns(_):
        return web.json_response([CAMPAIGN])

    async def detail(req):
        if req.match_info["slug"] != "shelter-food":
            raise web.HTTPNotFound()
        return web.json_response({
            "campaign": CAMPAIGN, "raised_zat": 7, "spent_zat": 2, "balance_zat": 5,
            "in": [TX], "out": [], "viewing_key": "uviewtest1real",
        })

    async def request(req):
        body = await req.json()
        code = body["donor_code"]  # derived by the bot from a seed the API never sees
        return web.json_response({
            "campaign_slug": "shelter-food", "address": "utest1x", "amount_zat": body["amount_zat"],
            "donor_code": code, "memo": f"AQ1|shelter-food|{code}",
            "uri": "zcash:utest1x?amount=0.05&memo=QQ", "qr_png_path": None, "vote_key": None,
        })

    async def lookup(req):
        if (await req.json())["donor_code"] != "7K3QX9MD":
            raise web.HTTPNotFound()
        return web.json_response(TX)

    async def voting(req):
        return web.json_response({"donor_code": (await req.json())["donor_code"], "next_level": 0,
                                  "chain_len": 64, "weights": {}, "vote_amount_zat": 10_000})

    async def boom(_):
        raise web.HTTPInternalServerError()

    app.router.add_get("/api/campaigns", campaigns)
    app.router.add_get("/api/campaigns/{slug}", detail)
    app.router.add_post("/api/campaigns/{slug}/request", request)
    app.router.add_post("/api/lookup", lookup)
    app.router.add_post("/api/voting", voting)
    async def proposals(req):
        assert req.query["campaign"] == "shelter-food"
        return web.json_response([{"proposal": {"id": 2}, "status": "open"}])

    async def vote(req):
        body = await req.json()
        if req.match_info["pid"] == "1":
            return web.json_response({"detail": "voting_closed"}, status=409)
        assert "seed" not in body and body["choice"] == "yes" and body["level"] == 0
        assert body["vote_key"] == votekey.key_at(SEED, 0)
        return web.json_response({
            "proposal_id": 2, "campaign_slug": "shelter-food", "address": "utest1x", "amount_zat": 10_000,
            "donor_code": "7K3QX9MD", "choice": "yes", "level": 0, "memo": "AQ1|shelter-food|VOTE|P2|...",
            "uri": "zcash:utest1x?amount=0.0001", "weight_zat": 5,
        })

    app.router.add_get("/api/proposals", proposals)
    app.router.add_post("/api/proposals/{pid}/vote", vote)
    app.router.add_get("/api/boom", boom)
    return app


def test_api_backend_maps_contract_json():
    async def go():
        async with TestServer(make_app()) as server:
            b = ApiBackend(str(server.make_url("")))
            try:
                [c] = await b.campaigns()
                assert c.slug == "shelter-food" and c.title_kk == "Баспанаға жем"
                s = await b.summary("shelter-food")
                assert (s.raised_zat, s.spent_zat, s.balance_zat) == (7, 2, 5)
                assert s.viewing_key == "uviewtest1real"
                assert await b.summary("nope") is None
                req = await b.create_request("shelter-food", 5_000_000)
                assert req.amount_zat == 5_000_000
                assert votekey.donor_code_for_seed(req.vote_key) == req.donor_code
                [p] = await b.proposals("shelter-food")
                assert p["proposal"]["id"] == 2
                v = await b.vote_request(2, "yes", SEED)
                assert v.weight_zat == 5 and v.amount_zat == 10_000
                try:
                    await b.vote_request(1, "yes", SEED)
                except VoteRejected as e:
                    assert e.reason == "voting_closed"
                else:
                    raise AssertionError("expected VoteRejected")
                tx = await b.lookup("7K3QX9MD")
                assert tx.confirmations == 2 and tx.amount_zat == 5_000_000
                assert await b.lookup("AAAAAAAA") is None
                try:
                    await b._request("GET", "/api/boom")
                except BackendError:
                    pass
                else:
                    raise AssertionError("expected BackendError")
            finally:
                await b.close()

    asyncio.run(go())


def test_api_backend_unreachable_raises_backend_error():
    async def go():
        b = ApiBackend("http://127.0.0.1:9", timeout=2)
        try:
            await b.campaigns()
        except BackendError:
            return
        finally:
            await b.close()
        raise AssertionError("expected BackendError")

    asyncio.run(go())
