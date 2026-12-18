import asyncio
import time
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage
from bot_support import Harness

from core.models import LedgerTx
from bot.notifier import Notifier
from bot.storage import BotStore


def run(coro):
    return asyncio.run(coro)


def test_seen_then_confirmed_then_link_deleted():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        n = Notifier(h.bot, h.store, h.backend)
        await h.chat.press("amt:baspana-almaty:5000000")
        code = h.store.watches()[0][0]
        h.clear()
        assert await n.poll_once() == 0  # nothing on chain yet

        h.backend.simulate_payment(code, 5_000_000, confirmations=0)
        assert await n.poll_once() == 1
        assert h.sent[-1].chat_id == 1001 and "Ждём подтверждения" in h.sent[-1].text
        assert await n.poll_once() == 0  # no repeat while still pending

        h.backend.simulate_payment(code, 5_000_000, confirmations=1)
        assert await n.poll_once() == 1
        assert "подтверждён" in h.sent[-1].text and "удалена" in h.sent[-1].text
        assert h.store.get_watch(code) is None

    run(go())


def test_on_tx_push_ignores_spends_and_unknown_codes():
    async def go():
        h = Harness()
        n = Notifier(h.bot, h.store, h.backend)
        h.store.add_watch("7K3QX9MD", 42)
        out = LedgerTx("t1", "shelter-food", "out", 100, "AQ1|shelter-food|OUT|receipt", None, "", 5, 3, time.time())
        other = LedgerTx("t2", "shelter-food", "in", 100, "", "AAAAAAAA", "", 5, 3, time.time())
        assert not await n.on_tx(out)
        assert not await n.on_tx(other)
        vote = LedgerTx("t4", "s", "in", 100, "", "7K3QX9MD", "", 5, 3, time.time(), kind="vote")
        assert not await n.on_tx(vote)
        mine = LedgerTx("t3", "shelter-food", "in", 100, "", "7K3QX9MD", "", 5, 3, time.time())
        assert await n.on_tx(mine)
        assert h.sent[-1].chat_id == 42 and "confirmed" in h.sent[-1].text  # no language stored -> en

    run(go())


def test_blocked_user_link_is_dropped():
    async def go():
        store = BotStore()
        store.add_watch("7K3QX9MD", 7)
        bot = AsyncMock()
        bot.send_message.side_effect = TelegramForbiddenError(
            method=SendMessage(chat_id=7, text="x"), message="blocked"
        )
        n = Notifier(bot, store, backend=AsyncMock())
        tx = LedgerTx("t", "s", "in", 1, "", "7K3QX9MD", "", None, 0, time.time())
        assert not await n.on_tx(tx)
        assert store.get_watch("7K3QX9MD") is None

    run(go())


def _gone(kind: str, chat_id: int):
    m = SendMessage(chat_id=chat_id, text="x")
    if kind == "blocked":
        return TelegramForbiddenError(method=m, message="Forbidden: bot was blocked by the user")
    return TelegramBadRequest(method=m, message="Bad Request: chat not found")


@pytest.mark.parametrize("kind", ["blocked", "chat_not_found"])
def test_a_gone_chat_loses_everything_the_bot_kept(kind):
    """README/PRIVACY: blocking the bot deletes all it keeps about the chat, not just one watch."""
    async def go():
        store = BotStore()
        store.set_lang(7, "ru")
        store.add_watch("7K3QX9MD", 7)
        store.add_watch("8K3QX9MD", 7)
        store.add_reminder(7, "baspana-almaty")
        store.add_follow(7, "baspana-almaty")
        store.add_my_code(7, "9K3QX9MD")
        store.add_watch("AAAAAAAA", 8)  # another chat is untouched
        bot = AsyncMock()
        bot.send_message.side_effect = _gone(kind, 7)
        n = Notifier(bot, store, backend=AsyncMock())
        tx = LedgerTx("t", "s", "in", 1, "", "7K3QX9MD", "", None, 0, time.time())
        assert not await n.on_tx(tx)
        assert [w[1] for w in store.watches()] == [8]
        assert store.reminders(7) == [] and store.follows(7) == [] and store.my_codes(7) == []
        assert store.get_lang(7) is None

    run(go())


def test_another_bad_request_keeps_the_chat():
    async def go():
        store = BotStore()
        store.add_watch("7K3QX9MD", 7)
        bot = AsyncMock()
        bot.send_message.side_effect = TelegramBadRequest(method=SendMessage(chat_id=7, text="x"),
                                                          message="Bad Request: message is too long")
        n = Notifier(bot, store, backend=AsyncMock())
        tx = LedgerTx("t", "s", "in", 1, "", "7K3QX9MD", "", None, 0, time.time())
        assert not await n.on_tx(tx)
        assert store.get_watch("7K3QX9MD") == (7, "waiting")

    run(go())


def test_old_links_expire():
    store = BotStore()
    store.add_watch("OLD00000", 1, now=time.time() - 8 * 24 * 3600)
    store.add_watch("NEW00000", 1)
    assert store.purge_expired() == 1
    assert [w[0] for w in store.watches()] == ["NEW00000"]


def test_store_persists_on_disk(tmp_path):
    path = tmp_path / "bot.sqlite"
    s = BotStore(path)
    s.set_lang(5, "kk")
    s.add_watch("7K3QX9MD", 5)
    s.close()
    s = BotStore(path)
    assert s.get_lang(5) == "kk" and s.get_watch("7K3QX9MD") == (5, "waiting")
    s.close()


# --- one failing chat or call never starves the others ------------------------------------------


class _FlakyBot:
    """send_message fails for the chats in ``bad`` with a non-Forbidden error (a flood wait, a network error)."""

    def __init__(self, bad):
        self.bad, self.sent = set(bad), []

    async def send_message(self, chat_id, text, **_):
        if chat_id in self.bad:
            raise RuntimeError("flood wait or network error")
        self.sent.append((chat_id, text))


def test_a_failed_send_keeps_the_watch_and_other_chats_still_hear():
    async def go():
        store = BotStore()
        store.add_watch("AAAAAAAA", 7)
        store.add_watch("BBBBBBBB", 8)
        backend = AsyncMock()
        backend.lookup.side_effect = lambda code: LedgerTx("t" + code, "s", "in", 1, "", code, "", 5, 3, time.time())
        bot = _FlakyBot(bad={7})
        n = Notifier(bot, store, backend)
        await n.poll_once()
        assert [c for c, _ in bot.sent] == [8]
        assert store.get_watch("AAAAAAAA") == (7, "waiting")  # kept for the next round
        assert store.get_watch("BBBBBBBB") is None  # confirmed and dropped
        bot.bad.clear()
        await n.poll_once()
        assert [c for c, _ in bot.sent] == [8, 7] and store.get_watch("AAAAAAAA") is None

    run(go())


def test_reminders_and_follows_run_even_when_the_watch_round_breaks():
    async def go():
        from bot import follow, reminders

        store = BotStore()
        n = Notifier(_FlakyBot(bad=()), store, backend=AsyncMock())
        calls = []

        async def broken():
            raise RuntimeError("boom")

        async def due(*_):
            calls.append(1)
            return 1

        n._watches_once = broken
        orig = reminders.send_due, follow.send_due
        reminders.send_due = follow.send_due = due
        try:
            assert await n.poll_once() == 2 and len(calls) == 2
        finally:
            reminders.send_due, follow.send_due = orig

    run(go())


def test_a_reminder_that_fails_to_send_is_not_marked_and_others_still_go():
    async def go():
        from bot import reminders

        store = BotStore()
        store.add_reminder(7, "baspana-almaty")
        store.add_reminder(8, "baspana-almaty")
        backend = AsyncMock()
        p = {"proposal": {"id": 7, "deadline_height": 1100, "title_en": "Fence"}, "status": "open",
             "blocks_left": 40, "tip_height": 1060, "yes_zat": 0, "no_zat": 0}
        backend.proposals.return_value = [p]
        bot = _FlakyBot(bad={7})
        assert await reminders.send_due(bot, store, backend) == 1
        assert [c for c, _ in bot.sent] == [8]
        assert not store.reminder_sent(7, reminders.mark(p, "1h"))
        bot.bad.clear()
        assert await reminders.send_due(bot, store, backend) == 1 and bot.sent[-1][0] == 7

    run(go())
