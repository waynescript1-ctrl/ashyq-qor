"""Security review of the Telegram bot (findings in docs/SECURITY_REVIEW.md)."""

import asyncio
import json

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot_support import Harness

from bot.backend import ApiBackend, BackendError
from core import votekey
from core.models import Proposal


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize("data", [
    "amt:baspana-almaty:abc", "amt:baspana-almaty:-5", "amt:baspana-almaty:" + "9" * 40, "amt:x",
    "amt:../../api/lookup/7KQ2M9XD:5000000", "camp:<b>x</b>", "don:../x", "props:'; DROP TABLE x;--",
    "vote:1:yes:extra", "vote:abc:yes", "lang:", "lang:xx", "chk:", "ver:<script>", "amtc:" + "a" * 500,
])
def test_forged_callback_data_never_crashes(data):
    """F-17: callback data comes from the client and can be forged; handlers must not raise."""
    async def go():
        h = Harness()
        h.store.set_lang(1001, "en")
        await h.chat.press(data)

    run(go())


def test_campaign_slug_from_callback_is_validated_before_the_api_call():
    seen = []

    async def go():
        app = web.Application()

        async def any_get(req):
            seen.append(req.path)
            return web.json_response({"detail": "x"}, status=404)

        app.router.add_route("*", "/{tail:.*}", any_get)
        async with TestServer(app) as server:
            b = ApiBackend(str(server.make_url("")))
            try:
                assert await b.summary("../lookup/7KQ2M9XD") is None
                assert await b.proposals("../lookup/7KQ2M9XD") == []
                with pytest.raises(BackendError):
                    await b.create_request("../lookup/7KQ2M9XD", 5_000_000)
            finally:
                await b.close()

    run(go())
    assert seen == []


def test_hostile_proposal_and_campaign_texts_are_escaped():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        st = h.backend.store
        st.upsert_proposal(Proposal(id=9, campaign_slug="baspana-almaty", title_kk="<b>x", title_ru="<b>x",
                                    title_en="<a href='tg://evil'>click</a>", amount_zat=1,
                                    recipient="</code><b>", deadline_height=10**9, created_at=""))
        c = st.get_campaign("baspana-almaty")
        c.title_en = "<i>shelter</i>"
        st.upsert_campaign(c)
        await h.chat.press("props:baspana-almaty")
        text = h.last_text()
        assert "&lt;a href=&#x27;tg://evil&#x27;&gt;click&lt;/a&gt;" in text and "</code><b>" not in text
        await h.chat.press("camp:baspana-almaty")
        assert "&lt;i&gt;shelter&lt;/i&gt;" in h.last_text()

    run(go())


def test_new_proposal_statuses_render():
    from bot.handlers import proposal_text

    for status in ("no_quorum", "not_anchored", "something_new<b>"):
        p = {"proposal": {"id": 1, "title_en": "t", "amount_zat": 1, "recipient": "r", "deadline_height": 5},
             "status": status, "blocks_left": 0, "yes_zat": 0, "no_zat": 0, "yes_voters": 0, "no_voters": 0}
        text = proposal_text(p, "en")
        assert "<b>" not in text.replace("<b>P1. t</b>", "")


def test_flood_from_one_chat_is_throttled():
    """F-18: one chat could make the bot do unbounded backend work (each code lookup hits the API)."""
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        for _ in range(40):
            await h.chat.say("7KQ2M9XD")
        replies = [s for s in h.sent if s.method == "SendMessage"]
        assert 1 <= len(replies) <= 12
        assert any("slow down" in (s.text or "").lower() for s in replies)
        # another chat is not affected
        from bot.dryrun import FakeChat

        other = FakeChat(h.dp, h.bot, chat_id=2002, language_code="en")
        before = len(h.sent)
        await other.say("7KQ2M9XD")
        assert len(h.sent) > before

    run(go())


def test_forget_also_drops_throttle_state():
    async def go():
        h = Harness(language_code="en")
        await h.chat.say("hello")
        throttle = h.dp["throttle"]
        assert 1001 in throttle
        await h.chat.say("/forget")
        assert 1001 not in throttle and h.store.get_lang(1001) is None and h.store.watches() == []

    run(go())


def _recording_api(log):
    seed_holder = {}

    async def record(req):
        body = await req.read()
        log.append((req.method, req.path_qs, body.decode()))

    async def request(req):
        await record(req)
        body = await req.json()
        code = body["donor_code"]
        return web.json_response({"campaign_slug": "shelter-food", "address": "utest1x", "amount_zat": body["amount_zat"],
                                  "donor_code": code, "memo": f"AQ1|shelter-food|{code}|", "uri": "zcash:utest1x",
                                  "qr_png_path": None, "vote_key": None})

    async def lookup(req):
        await record(req)
        return web.json_response({"detail": "not_found"}, status=404)

    async def voting(req):
        await record(req)
        return web.json_response({"donor_code": (await req.json())["donor_code"], "next_level": 3, "chain_len": 64,
                                  "weights": {"shelter-food": 5}, "vote_amount_zat": 10_000})

    async def vote(req):
        await record(req)
        body = await req.json()
        seed_holder["body"] = body
        return web.json_response({"proposal_id": 2, "campaign_slug": "shelter-food", "address": "utest1x",
                                  "amount_zat": 10_000, "donor_code": "X", "choice": body["choice"],
                                  "level": body["level"], "memo": "m", "uri": "zcash:utest1x", "weight_zat": 5})

    app = web.Application()
    app.router.add_post("/api/campaigns/{slug}/request", request)
    app.router.add_post("/api/lookup", lookup)
    app.router.add_post("/api/voting", voting)
    app.router.add_post("/api/proposals/{pid}/vote", vote)
    return app, seed_holder


def test_api_backend_keeps_seeds_and_codes_out_of_the_api_and_urls():
    """F-19: the API server never needs the seed; donor codes travel in bodies, not URLs."""
    log = []
    app, holder = _recording_api(log)
    seed = "0123456789ABCDEF"

    async def go():
        async with TestServer(app) as server:
            b = ApiBackend(str(server.make_url("")))
            try:
                req = await b.create_request("shelter-food", 5_000_000)
                assert req.vote_key and votekey.donor_code_for_seed(req.vote_key) == req.donor_code
                assert await b.lookup(req.donor_code) is None
                v = await b.vote_request(2, "yes", seed)
                assert v.level == 3
            finally:
                await b.close()
        return req

    req = run(go())
    sent = json.dumps(log)
    assert seed not in sent and req.vote_key not in sent and votekey.format_seed(seed) not in sent
    assert holder["body"] == {"choice": "yes", "vote_key": votekey.key_at(seed, 3), "level": 3, "lang": "kk"}
    for _method, url, _body in log:
        assert req.donor_code not in url and votekey.donor_code_for_seed(seed) not in url


def test_backend_errors_do_not_carry_donor_codes():
    async def go():
        b = ApiBackend("http://127.0.0.1:9", timeout=2)
        try:
            with pytest.raises(BackendError) as e:
                await b.lookup("7KQ2M9XD")
        finally:
            await b.close()
        return str(e.value)

    assert "7KQ2M9XD" not in run(go())
