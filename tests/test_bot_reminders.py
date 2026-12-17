"""Vote-deadline reminders (bot/reminders.py): opt-in per chat and campaign, no donor codes."""

import asyncio

from bot_support import Harness

from bot import reminders
from bot.notifier import Notifier
from core.sync import sync


def run(coro):
    return asyncio.run(coro)


def tally(status, left, tip=1000, deadline=1100, pid=7):
    return {"proposal": {"id": pid, "deadline_height": deadline, "title_en": "Fence", "title_ru": "Забор"},
            "status": status, "blocks_left": left, "tip_height": tip, "yes_zat": 10**8, "no_zat": 0}


def test_windows():
    assert reminders.kind_due(tally("open", 2000)) is None
    assert reminders.kind_due(tally("open", 1152)) == "24h"
    assert reminders.kind_due(tally("open", 49)) == "24h"
    assert reminders.kind_due(tally("open", 48)) == "1h"
    assert reminders.kind_due(tally("approved", 0, tip=1100)) == "closed"
    assert reminders.kind_due(tally("approved", 0, tip=1100 + 1152)) == "closed"
    assert reminders.kind_due(tally("approved", 0, tip=1100 + 1153)) is None  # no late catch-up
    assert reminders.mark(tally("open", 40), "1h") == "P7:1h:1100"


def test_texts_estimate_hours_and_escape_titles():
    p = tally("open", 80)
    p["proposal"]["title_en"] = "<b>x</b>"
    s = reminders.text(p, "24h", "en")
    assert "about 2 h" in s and "block 1100" in s and "&lt;b&gt;x&lt;/b&gt;" in s and "estimate" in s
    assert "одобрено" in reminders.text(tally("approved", 0), "closed", "ru").lower()


def test_opt_in_reminds_once_per_window_then_result():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        n = Notifier(h.bot, h.store, h.backend)
        assert await n.poll_once() == 0  # nobody asked
        await h.chat.press("props:baspana-almaty")
        assert any(d == "remon:baspana-almaty" for row in h.sent[-1].buttons for _, d in row)
        await h.chat.press("remon:baspana-almaty")
        assert "not your code" in h.last_text()
        assert h.store.reminders() == [(1001, "baspana-almaty")]
        h.clear()
        first = await n.poll_once()  # P2 open with 80 blocks left (24h window); P1 and P3 just closed
        texts = h.texts()
        again = await n.poll_once()
        chain, store = h.backend.chain, h.backend.store
        chain.mine(40)  # 40 blocks left: the 1h window
        sync(chain, store)
        h.clear()
        third = await n.poll_once()
        third_texts = h.texts()
        chain.mine(45)  # past the deadline
        sync(chain, store)
        h.clear()
        last = await n.poll_once()
        return first, texts, again, third, third_texts, last, h

    first, texts, again, third, third_texts, last, h = run(go())
    assert first == 3 and again == 0 and third == 1 and last == 1
    assert any("P2." in s and "closes in about" in s for s in texts)
    assert any("P1." in s and "Approved" in s for s in texts) and any("P3." in s and "Rejected" in s for s in texts)
    assert "P2." in third_texts[0] and "about 1 h" in third_texts[0]
    assert "P2." in h.last_text() and "has closed" in h.last_text()


def test_opt_out_forget_and_forged_slugs():
    async def go():
        h = Harness(language_code="ru")
        h.store.set_lang(1001, "ru")
        await h.chat.press("remon:no-such-campaign")
        await h.chat.press("remon:../x")
        assert h.store.reminders() == []
        await h.chat.press("remon:auyl-mektep")
        await h.chat.press("remon:baspana-almaty")
        await h.chat.say("/remind")
        listing = h.last_text()
        await h.chat.press("remoff:auyl-mektep")
        assert h.store.reminders() == [(1001, "baspana-almaty")]
        h.store.mark_reminder(1001, "P2:24h:3150200")
        await h.chat.say("/forget")
        return h, listing

    h, listing = run(go())
    assert "Книги для сельской школы" in listing and "Корм для приюта" in listing
    assert h.store.reminders() == [] and not h.store.reminder_sent(1001, "P2:24h:3150200")
    assert h.store.get_lang(1001) is None


def test_reminders_store_no_donor_code():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        await h.chat.press("remon:baspana-almaty")
        return h

    h = run(go())
    cols = {r[1] for r in h.store.db.execute("PRAGMA table_info(reminders)")}
    cols |= {r[1] for r in h.store.db.execute("PRAGMA table_info(reminders_sent)")}
    assert cols == {"chat_id", "campaign_slug", "created_at", "mark"}
