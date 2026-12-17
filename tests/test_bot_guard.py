"""Secret guard (bot/guard.py): pasted seeds, spending keys, private viewing keys and bot tokens."""

import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path

import pytest
from aiogram.types import Message, Update

from bot_support import Harness

from bot import guard
from bot.dryrun import _ids
from core import votekey
from core.chain_mock import DEMO_VOTERS

ROOT = Path(__file__).resolve().parent.parent
BECH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def run(coro):
    return asyncio.run(coro)


def words(n, start=0):
    wl = sorted(guard.bip39_words())
    return [wl[(start + 97 * i) % len(wl)] for i in range(n)]


# secrets are built at runtime so this file never trips the repository's own secret scan
SEED12 = " ".join(["abandon"] * 11 + ["about"])
SEED24 = " ".join(words(24, 5))
SAPLING_SK = "secret-extended-key-" + "test1" + (BECH * 4)[:120]
USK = "usk" + "test1" + (BECH * 6)[:180]
UVIEW = "uview" + "test1" + (BECH * 12)[:300]
TOKEN = "1234567890:" + "AA" + "Bb3_-" * 6 + "xyz"
WIF = "5HueCGU8rMjxEXxiPuD5BDku4MkFqeZyd4dZ1jvhTVqvbTLvyTJ"


def test_wordlist_is_the_bip39_english_list():
    data = (ROOT / "bot" / "bip39_english.txt").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == "2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda"
    assert len(guard.bip39_words()) == 2048


@pytest.mark.parametrize("text,kind", [
    (SEED12, "spending"),
    (SEED24, "spending"),
    ("\n".join(f"{i}. {w}" for i, w in enumerate(words(24, 9), 1)), "spending"),
    (", ".join(words(12, 3)).upper(), "spending"),
    ("my seed is " + " ".join(words(18, 1)) + " please help", "spending"),
    (SAPLING_SK, "spending"),
    (USK, "spending"),
    (WIF, "spending"),
    (UVIEW, "viewing"),
    ("key:\n" + UVIEW[:100] + "\n" + UVIEW[100:], "viewing"),
    ("uivk" + "test1" + (BECH * 3)[:90], "viewing"),
    (TOKEN, "token"),
], ids=lambda v: v if v in ("spending", "viewing", "token") else str(len(v)) + "chars")
def test_detects_secrets(text, kind):
    f = guard.detect(text)
    assert f is not None and f.kind == kind
    assert text not in repr(f) and text[:12] not in f.label


@pytest.mark.parametrize("text", [
    "7KQ2M9XD", "0123-4567-89AB-CDEF", DEMO_VOTERS["dana"], votekey.format_seed(DEMO_VOTERS["bolat"]),
    "zcash:utest1" + (BECH * 4)[:110] + "?amount=0.1&memo=QVExfGJhc3BhbmEtYWxtYXR5fDdLUTJNOVhEfA",
    "utest1" + (BECH * 4)[:110], "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU",
    " ".join(words(11)),  # one word short of a seed
    "Could you check whether my payment arrived today, please? Thank you very much for the shelter work.",
    "Сәлеметсіз бе! Төлемім келді ме? Рақмет, баспанаға сәттілік!",
    "Здравствуйте, подскажите, пожалуйста, дошёл ли мой платёж на приют для собак в Алматы?",
    "123456:DRY-RUN-NOT-A-REAL-TOKEN", "", None,
])
def test_ordinary_messages_pass(text):
    assert guard.detect(text) is None


def test_the_funds_own_viewing_key_is_not_a_leak():
    published = (ROOT / "infra" / "fund.ufvk.txt").read_text(encoding="ascii").strip()
    assert guard.detect(published).kind == "viewing"
    assert guard.detect(published, {published}) is None
    assert guard.detect("here: " + published[:80] + "\n" + published[80:], {published}) is None
    assert guard.detect(UVIEW, {published}).kind == "viewing"


def _texts_with(h, needle):
    return [s for s in h.sent if needle in (s.text or "")]


@pytest.mark.parametrize("lang,head", [("ru", "сид-фразу"), ("kk", "құпия сөз тізбегіне"), ("en", "seed phrase")])
def test_bot_deletes_a_pasted_seed_and_warns(lang, head, caplog):
    async def go():
        h = Harness(language_code=lang)
        h.store.set_lang(1001, lang)
        with caplog.at_level(logging.DEBUG):
            await h.chat.say(SEED24)
        return h

    h = run(go())
    methods = [s.method for s in h.sent]
    assert methods == ["DeleteMessage", "SendMessage"]
    assert head in h.last_text() and SEED24.split()[0] not in h.last_text()
    assert not any(w in caplog.text for w in SEED24.split()[:3])
    assert h.store.watches() == []


def test_seed_pasted_instead_of_vote_key_is_not_used_or_kept():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        await h.chat.press("vote:2:yes")
        h.clear()
        await h.chat.say(SEED12)
        state = await h.dp.fsm.get_context(h.bot, 1001, 1001).get_state()
        return h, state

    h, state = run(go())
    assert state is None
    assert [s.method for s in h.sent] == ["DeleteMessage", "SendMessage"]  # no vote QR, no API call


@pytest.mark.parametrize("secret,key", [(SAPLING_SK, "secret_spending"), (TOKEN, "secret_token"),
                                        (UVIEW, "secret_viewing")],
                         ids=["sapling-key", "bot-token", "viewing-key"])
def test_other_secret_kinds_get_their_own_warning(secret, key):
    from bot.texts import t

    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        await h.chat.say("here you go " + secret)
        return h

    h = run(go())
    assert h.last_text().startswith(t(key, "en"))


def test_a_secret_added_by_editing_a_message_is_caught():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        msg = Message(message_id=next(_ids), date=datetime.now(timezone.utc), chat=h.chat.chat,
                      from_user=h.chat.user, text=SEED12, edit_date=1)
        await h.dp.feed_update(h.bot, Update(update_id=next(_ids), edited_message=msg))
        msg2 = msg.model_copy(update={"text": "hello", "message_id": next(_ids)})
        await h.dp.feed_update(h.bot, Update(update_id=next(_ids), edited_message=msg2))
        return h

    h = run(go())
    assert [s.method for s in h.sent] == ["DeleteMessage", "SendMessage"]
    assert "edited_message" in h.dp.resolve_used_update_types()


def test_when_telegram_refuses_to_delete_the_donor_is_told_to_do_it():
    async def go():
        h = Harness(language_code="ru")
        h.store.set_lang(1001, "ru")
        real = h.session.make_request

        async def refuse(bot, method, timeout=None):
            if type(method).__name__ == "DeleteMessage":
                raise RuntimeError("message can't be deleted")
            return await real(bot, method, timeout)

        h.session.make_request = refuse
        await h.chat.say(SEED12)
        return h

    h = run(go())
    assert "удалите его сами" in h.last_text()


def test_the_funds_published_key_pasted_in_chat_is_left_alone():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        h.backend.chain.viewing_key = UVIEW
        await h.chat.say(UVIEW)
        return h

    h = run(go())
    assert "DeleteMessage" not in [s.method for s in h.sent]


def test_a_flood_of_secrets_is_still_deleted_but_not_answered_every_time():
    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        for _ in range(20):
            await h.chat.say(SEED12)
        return h

    h = run(go())
    methods = [s.method for s in h.sent]
    assert methods.count("DeleteMessage") == 20 and methods.count("SendMessage") <= 10
