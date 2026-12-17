"""/follow and /mycode notifications (bot/follow.py): detected from the ledger, delivered once, capped per hour."""

import asyncio
import re

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage
from bot_support import Harness

from bot import follow
from bot.notifier import Notifier
from core import events
from core.sync import sync

SLUG = "baspana-almaty"


def run(coro):
    return asyncio.run(coro)


def donate(h, amount=3_000_000, confirmations=1, slug=SLUG):
    code = "K7M2QX9P"
    h.backend.issued[code] = slug
    h.backend.simulate_payment(code, amount, confirmations)
    return code


def test_follow_starts_from_now_and_tells_new_donation_and_spend_once():
    async def go():
        h = Harness(language_code="en")
        n = Notifier(h.bot, h.store, h.backend)
        await h.chat.say(f"/follow {SLUG}")
        assert "from now on" in h.last_text() and h.store.is_following(1001, SLUG)
        h.clear()
        assert await n.poll_once() == 0  # what was already on the books is not replayed
        code = donate(h)
        assert await n.poll_once() == 1
        text = h.last_text()
        assert code in text and "0.03 ZEC" in text and "block" in text
        h.backend.simulate_spend(SLUG, 1_000_000, "Cement, invoice 12")
        assert await n.poll_once() == 1
        assert "Cement, invoice 12" in h.last_text() and "0.01 ZEC" in h.last_text()
        assert await n.poll_once() == 0  # nothing twice
        # a restart: new notifier, same store
        assert await Notifier(h.bot, h.store, h.backend).poll_once() == 0

    run(go())


def test_message_in_the_saved_language_and_no_address():
    async def go():
        h = Harness(language_code="ru")
        await h.chat.say(f"/follow {SLUG}")
        n = Notifier(h.bot, h.store, h.backend)
        donate(h)
        await n.poll_once()
        assert "пожертвование" in h.last_text()
        assert not re.search(r"\b(tm|zs|u|ztestsapling)1[a-z0-9]{20,}", h.last_text())
        h.store.set_lang(1001, "kk")
        donate_code = "M4N5P6Q7"
        h.backend.issued[donate_code] = SLUG
        h.backend.simulate_payment(donate_code, 2_000_000, 1)
        await n.poll_once()
        assert "түсім" in h.last_text()

    run(go())


def test_spend_flag_shown_when_paid_before_finality():
    p = {"proposal": "P1", "memo_type": "spend", "direction": "out", "txid": "t1", "amount_zat": 5,
         "block_height": 10, "receipt_text": "x", "flag": "before_finality", "donor_code": ""}
    ev = events.Event("spend:t1", "spend", "s", {"amount_zat": 5, "height": 10, "receipt": "x<b>",
                                                 "flag": "before_finality", "proposal": "P1"})
    for lang, word in (("en", "final"), ("ru", "окончательным"), ("kk", "түпкілікті")):
        s = follow.render(ev, lang, "Fund")
        assert word in s and "x&lt;b&gt;" in s
    assert "deadline" in follow.render(events.Event("k", "spend", "s", {**ev.data, "flag": "before_deadline"}), "en", "F")
    assert p  # keep the row shape documented


def test_audit_change_both_ways_and_proposal_close():
    async def go():
        h = Harness(language_code="en")
        n = Notifier(h.bot, h.store, h.backend)
        await h.chat.say(f"/follow {SLUG}")
        h.clear()
        await n.poll_once()
        chain, store = h.backend.chain, h.backend.store
        props = store.list_proposals(SLUG)
        # close every open proposal by mining past the latest deadline
        chain.mine(max(p.deadline_height for p in props) - chain.tip_height() + 1)
        sync(chain, store)
        assert await n.poll_once() >= 1
        assert any("voting on P" in x and "is over" in x for x in h.texts())
        # a spend before the finality depth is flagged and the audit fails; then it is repaired
        h.clear()
        feed_ok = await h.backend.snapshot(SLUG)
        assert feed_ok.audit_ok
        h.store.set_meta(f"audit:{SLUG}", "fail")  # the last verdict seen was FAIL: PASS now means a change
        await n.poll_once()
        assert any("FAIL → PASS" in x for x in h.texts())
        h.clear()
        h.store.set_meta(f"audit:{SLUG}", "pass")
        # force the books to FAIL by tampering the feed the backend reads
        real = h.backend.snapshot

        async def bad(slug):
            f = await real(slug)
            f.audit_ok = False
            return f

        h.backend.snapshot = bad
        await n.poll_once()
        assert any("PASS → FAIL" in x for x in h.texts())
        assert await n.poll_once() == 0

    run(go())


def test_mycode_confirmed_then_counted_in_decision():
    async def go():
        h = Harness(language_code="en")
        n = Notifier(h.bot, h.store, h.backend)
        code = donate(h, confirmations=0)
        await h.chat.say(f"/mycode {code.lower()}")
        assert code in h.last_text() and h.store.my_codes(1001) == [code]
        assert await n.poll_once() == 0  # pending rows are not on the confirmed books
        h.backend.simulate_payment(code, 3_000_000, 1)
        await n.poll_once()
        assert any(f"Your code <code>{code}</code>" in x and "confirmed" in x for x in h.texts())
        chain, store = h.backend.chain, h.backend.store
        chain.mine(max(p.deadline_height for p in store.list_proposals(SLUG)) - chain.tip_height() + 1000)
        sync(chain, store)
        h.clear()
        await n.poll_once()
        assert any("gave weight to the decision" in x for x in h.texts())
        assert await n.poll_once() == 0

    run(go())


def test_bad_mycode_and_limits():
    async def go():
        h = Harness(language_code="en")
        await h.chat.say("/mycode zzz")
        assert "not a donor code" in h.last_text() and h.store.my_codes(1001) == []
        await h.chat.say("/mycode")
        assert "8 characters" in h.last_text()
        await h.chat.say("/follow nope")
        assert "No such campaign" in h.last_text()

    run(go())


def test_hourly_cap_gives_a_digest_and_waits_when_full():
    async def go():
        h = Harness(language_code="en")
        n = Notifier(h.bot, h.store, h.backend)
        await h.chat.say(f"/follow {SLUG}")
        h.clear()
        for i in range(25):
            code = f"A{i:02d}B2C3D"[:8]
            h.backend.issued[code] = SLUG
            h.backend.simulate_payment(code, 1_000_000 + i, 1)
        assert await n.poll_once() == 1  # 25 events > 20: one digest
        assert "combined into one message" in h.last_text() and "and 10 more" in h.last_text()
        assert await n.poll_once() == 0
        # fill the hour, then a new event waits unmarked and goes out when the hour has room
        for _ in range(19):
            h.store.mark_notif(1001, [], delivered=True)
        code = donate(h, 7_000_000)
        assert await n.poll_once() == 0
        assert h.store.sent_last_hour(1001) >= 20
        assert await follow.send_due(h.bot, h.store, h.backend, now=__import__("time").time() + 3700) == 1

    run(go())


def test_failed_send_is_retried_and_blocked_bot_drops_everything():
    async def go():
        h = Harness(language_code="en")
        n = Notifier(h.bot, h.store, h.backend)
        await h.chat.say(f"/follow {SLUG}")
        await h.chat.say("/mycode K7M2QX9P")
        real = h.bot.send_message
        calls = {"n": 0}

        async def flaky(*a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("network")
            return await real(*a, **k)

        h.clear()
        h.bot.send_message = flaky
        donate(h)
        await n.poll_once()
        assert calls["n"] == 1 and not h.texts()  # the first send failed, nothing was marked
        sent = await n.poll_once()  # the failed one is tried again
        assert sent >= 1

        async def blocked(*a, **k):
            raise TelegramForbiddenError(SendMessage(chat_id=1, text="x"), "bot was blocked by the user")

        h.bot.send_message = blocked
        h.backend.simulate_spend(SLUG, 1_000_000, "again")
        await n.poll_once()
        assert h.store.follows(1001) == [] and h.store.my_codes(1001) == [] and h.store.get_lang(1001) is None

    run(go())


def test_unfollow_deletes_everything_and_forget_too():
    async def go():
        h = Harness(language_code="en")
        await h.chat.say(f"/follow {SLUG}")
        await h.chat.say("/mycode K7M2QX9P")
        h.store.mark_notif(1001, ["donation:x"])
        await h.chat.say("/following")
        assert SLUG in h.last_text() and "Your codes: 1" in h.last_text()
        await h.chat.say("/unfollow")
        assert "Everything deleted" in h.last_text()
        db = h.store.db
        for table in ("follows", "my_codes", "notif_sent", "notif_log"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        await h.chat.say(f"/follow {SLUG}")
        await h.chat.say(f"/unfollow {SLUG}")
        assert "Stopped following" in h.last_text() and h.store.follows(1001) == []
        await h.chat.say(f"/follow {SLUG}")
        await h.chat.say("/forget")
        assert h.store.follows(1001) == [] and h.store.get_lang(1001) is None

    run(go())
