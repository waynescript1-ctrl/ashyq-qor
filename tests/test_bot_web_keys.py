"""With a public page the bot never makes, sees or asks for a vote key: it relays deep links."""

import asyncio

import pytest

from bot_support import Harness

from bot.app import build_dispatcher
from bot.backend import DemoBackend
from bot.storage import BotStore

URL = "https://fund.example"


def run(coro):
    return asyncio.run(coro)


def buttons(h):
    return [b for rec in h.sent for row in rec.buttons for b in row]


def spy_seeds(h, monkeypatch):
    """Fail the test if anything in the bot process makes or uses a vote-key seed."""
    from core import votekey

    calls = []
    for name in ("generate_seed", "donor_code_for_seed", "key_at"):
        real = getattr(votekey, name)
        monkeypatch.setattr(votekey, name, lambda *a, _n=name, _r=real, **k: calls.append(_n) or _r(*a, **k))

    async def no_create(*a, **k):
        calls.append("create_request")
        raise AssertionError("the bot must not build a payment request with a seed in web mode")

    async def no_vote(*a, **k):
        calls.append("vote_request")
        raise AssertionError("the bot must not take a seed in web mode")

    monkeypatch.setattr(h.backend, "create_request", no_create)
    monkeypatch.setattr(h.backend, "vote_request", no_vote)
    return calls


def test_donate_is_a_deep_link_to_the_page_and_no_seed_is_made(monkeypatch):
    async def go():
        h = Harness(language_code="en", public_url=URL)
        calls = spy_seeds(h, monkeypatch)
        await h.chat.press("don:baspana-almaty")
        assert ("Donate on the page", f"{URL}/#/c/baspana-almaty/donate") in buttons(h)
        assert "never reaches the bot" in h.last_text()
        assert ("Check my donation", "check") in buttons(h)  # a button, not a /check command to remember
        assert "/check" not in h.last_text()
        # old preset and custom-amount buttons (or forged ones) lead to the same link, not to a seed
        for data in ("amt:baspana-almaty:25000000", "amtc:baspana-almaty"):
            h.clear()
            await h.chat.press(data)
            assert ("Donate on the page", f"{URL}/#/c/baspana-almaty/donate") in buttons(h)
        assert not [s for s in h.sent if s.photo]
        assert calls == []

    run(go())


def test_proposals_link_each_open_vote_to_the_page(monkeypatch):
    async def go():
        h = Harness(language_code="en", public_url=URL)
        calls = spy_seeds(h, monkeypatch)
        await h.chat.press("props:baspana-almaty")
        b = buttons(h)
        assert ("P2: vote on the page", f"{URL}/#/c/baspana-almaty/vote/2") in b
        assert not [d for _, d in b if d.startswith("vote:")]  # no in-bot yes/no buttons
        assert "only used in your browser" in h.last_text()
        assert calls == []

    run(go())


def test_an_old_vote_button_never_asks_for_the_key(monkeypatch):
    async def go():
        h = Harness(language_code="en", public_url=URL)
        calls = spy_seeds(h, monkeypatch)
        await h.chat.press("vote:2:yes")
        assert ("P2: vote on the page", f"{URL}/#/c/baspana-almaty/vote/2") in buttons(h)
        # a key typed now is just text: nothing derives a key from it or sends it anywhere
        await h.chat.say("ABCD-EFGH-JKMN-PQRS")
        assert calls == []
        for forged in ("vote:999999:yes", "vote:x:yes", "vote:2", "vote:2:maybe"):
            await h.chat.press(forged)
        assert calls == []

    run(go())


def test_bot_mode_is_explicit_and_keeps_the_old_flow():
    async def go():
        h = Harness(language_code="en", public_url=URL, keys_mode="bot")
        await h.chat.press("props:baspana-almaty")
        assert any(d == "vote:2:yes" for _, d in buttons(h))

    run(go())


def test_without_a_page_the_bot_keeps_the_seed_flow():
    async def go():
        h = Harness(language_code="en")
        await h.chat.press("props:baspana-almaty")
        assert any(d == "vote:2:yes" for _, d in buttons(h))

    run(go())


def test_keys_mode_comes_from_the_environment_and_is_validated(monkeypatch):
    monkeypatch.setenv("BOT_VOTE_KEYS", "bot")
    assert build_dispatcher(BotStore(":memory:"), DemoBackend(), URL)["keys_mode"] == "bot"
    monkeypatch.setenv("BOT_VOTE_KEYS", "server")
    with pytest.raises(ValueError):
        build_dispatcher(BotStore(":memory:"), DemoBackend(), URL)
    monkeypatch.delenv("BOT_VOTE_KEYS")
    assert build_dispatcher(BotStore(":memory:"), DemoBackend(), URL)["keys_mode"] == "web"
