import asyncio
import time
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramForbiddenError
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
