import asyncio
import base64
import re

from bot_support import Harness

from bot._compat import zec_str_to_zat


def run(coro):
    return asyncio.run(coro)


def test_start_asks_language_then_menu_in_kazakh():
    async def go():
        h = Harness(language_code="ru")
        await h.chat.say("/start")
        first = h.sent[-1]
        assert "Choose language" in first.text
        assert [d for _, d in first.buttons[0]] == ["lang:kk", "lang:ru", "lang:en"]
        await h.chat.press("lang:kk")
        assert h.store.get_lang(1001) == "kk"
        assert "Ашық қор" in h.last_text() and "Не істейміз?" in h.last_text()
        # Second /start goes straight to the menu.
        await h.chat.say("/start")
        assert "Не істейміз?" in h.last_text()

    run(go())


def test_campaign_card_shows_raised_spent_balance():
    async def go():
        h = Harness(language_code="en", public_url="https://fund.example")
        h.store.set_lang(1001, "en")
        req = await h.backend.create_request("shelter-food", 150_000_000)
        h.backend.simulate_payment(req.donor_code, 150_000_000, confirmations=3)
        h.backend.spent["shelter-food"] = 50_000_000
        await h.chat.press("camps")
        assert "Open campaigns" in h.last_text()
        await h.chat.press("camp:shelter-food")
        card = h.last_text()
        assert "Raised: 1.5 ZEC" in card
        assert "Spent: 0.5 ZEC" in card
        assert "Balance: 1 ZEC" in card
        assert "Goal: 5 ZEC (30%)" in card
        assert "https://fund.example/?c=shelter-food" in card

    run(go())


def test_donate_preset_sends_qr_uri_and_code():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("don:shelter-food")
        datas = [d for row in h.sent[-1].buttons for _, d in row]
        assert "amt:shelter-food:5000000" in datas and "amtc:shelter-food" in datas
        h.clear()
        await h.chat.press("amt:shelter-food:5000000")
        photo = next(s for s in h.sent if s.method == "SendPhoto")
        assert photo.photo.startswith(b"\x89PNG")
        text = h.last_text()
        code = re.search(r"Ваш код: <b>([0-9A-Z]{8})</b>", text).group(1)
        uri = re.search(r"<code>(zcash:[^<]+)</code>", text).group(1).replace("&amp;", "&")
        assert "amount=0.05" in uri
        memo_b64 = uri.split("memo=")[1]
        memo = base64.urlsafe_b64decode(memo_b64 + "=" * (-len(memo_b64) % 4)).decode()
        assert memo == f"AQ1|shelter-food|{code}"
        assert "Сохраните его" in text and "/forget" in text
        # Only chat_id <-> code is stored, nothing else about the donor.
        assert h.store.get_watch(code) == (1001, "waiting")

    run(go())


def test_custom_amount_validates_input():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("amtc:school-books")
        assert "Напишите сумму" in h.last_text()
        await h.chat.say("abc")
        assert "Не понял сумму" in h.last_text()
        await h.chat.say("0")
        assert "Не понял сумму" in h.last_text()
        h.clear()
        await h.chat.say("0,25")
        assert any(s.method == "SendPhoto" for s in h.sent)
        assert "amount=0.25" in h.last_text()

    run(go())


def test_command_cancels_pending_input():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("amtc:school-books")
        await h.chat.say("/about")
        assert "открытый благотворительный фонд" in h.last_text()
        h.clear()
        await h.chat.say("0.1")  # no longer waiting for an amount
        assert not any(s.method == "SendPhoto" for s in h.sent)

    run(go())


def test_check_by_code_pending_and_confirmed():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "en")
        req = await h.backend.create_request("shelter-food", 10_000_000)
        code = req.donor_code
        await h.chat.say(f"/check {code}")
        assert "No payment with code" in h.last_text()
        h.backend.simulate_payment(code, zec_str_to_zat("0.1"), confirmations=0)
        await h.chat.press("check")
        await h.chat.say(code.lower())
        assert "waiting for confirmation" in h.last_text() and "0.1 ZEC" in h.last_text()
        h.backend.simulate_payment(code, zec_str_to_zat("0.1"), confirmations=4)
        await h.chat.say(code)  # a bare code also works
        assert "is confirmed in block 1004" in h.last_text()
        await h.chat.say("/check nope")
        assert "8 letters and digits" in h.last_text()

    run(go())


def test_verify_shows_viewing_key_and_steps():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "kk")
        await h.chat.say("/verify")
        assert "Қай жинақты" in h.last_text()
        await h.chat.press("ver:shelter-food")
        text = h.last_text()
        assert "uviewtest1demo" in text and "zcash-devtool" in text
        assert "ақша жұмсау мүмкін емес" in text

    run(go())


def test_forget_deletes_links_and_language():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("amt:shelter-food:1000000")
        await h.chat.press("amt:school-books:1000000")
        assert len(h.store.watches()) == 2
        await h.chat.say("/forget")
        assert "связей с кодами: 2" in h.last_text()
        assert h.store.watches() == [] and h.store.get_lang(1001) is None
        await h.chat.say("/forget")
        assert "ничего не хранится" in h.last_text()

    run(go())


def test_unknown_text_shows_menu_in_user_language():
    async def go():
        h = Harness(language_code="kk")
        await h.chat.say("сәлем")
        assert "Не істейміз?" in h.last_text()

    run(go())
