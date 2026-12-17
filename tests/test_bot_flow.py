import asyncio
import base64
import re
from urllib.parse import parse_qs, urlparse

from bot_support import Harness

from bot.common import zat_to_zec_str
from bot.common import zec_to_zat as zec_str_to_zat
from core import votekey
from core.chain_mock import DEMO_VOTERS, demo_voter_code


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
        req = await h.backend.create_request("baspana-almaty", 150_000_000)
        h.backend.simulate_payment(req.donor_code, 150_000_000, confirmations=3)
        h.backend.simulate_spend("baspana-almaty", 50_000_000, "test receipt")
        tot = h.backend.store.totals("baspana-almaty")
        await h.chat.press("camps")
        assert "Open campaigns" in h.last_text()
        await h.chat.press("camp:baspana-almaty")
        card = h.last_text()
        assert f"Raised: {zat_to_zec_str(tot['raised_zat'])} ZEC" in card
        assert f"Spent: {zat_to_zec_str(tot['spent_zat'])} ZEC" in card
        assert f"Balance: {zat_to_zec_str(tot['balance_zat'])} ZEC" in card
        assert tot["spent_zat"] == 140_030_000  # 0.9 fixture spend + 0.5 + fees of 3 proposal anchors
        assert "Goal: 5 ZEC (100%)" in card  # capped at 100
        assert "props:baspana-almaty" in [d for row in h.sent[-1].buttons for _, d in row]
        assert "https://fund.example/#/c/baspana-almaty" in card

    run(go())


def test_donate_preset_sends_qr_uri_and_code():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("don:baspana-almaty")
        datas = [d for row in h.sent[-1].buttons for _, d in row]
        assert "amt:baspana-almaty:5000000" in datas and "amtc:baspana-almaty" in datas
        h.clear()
        await h.chat.press("amt:baspana-almaty:5000000")
        photo = next(s for s in h.sent if s.method == "SendPhoto")
        assert photo.photo.startswith(b"\x89PNG")
        text = h.last_text()
        code = re.search(r"Ваш код: <b>([0-9A-Z]{8})</b>", text).group(1)
        uri = re.search(r"<code>(zcash:[^<]+)</code>", text).group(1).replace("&amp;", "&")
        q = parse_qs(urlparse(uri).query)
        assert q["amount"] == ["0.05"]
        memo_b64 = q["memo"][0]
        memo = base64.urlsafe_b64decode(memo_b64 + "=" * (-len(memo_b64) % 4)).decode()
        assert memo == f"AQ1|baspana-almaty|{code}|"
        key = re.search(r"Ключ для голосования: <code>([0-9A-Z-]{19})</code>", text).group(1)
        assert votekey.donor_code_for_seed(key) == code  # the code is derived from the secret key
        assert "Бот этот ключ не хранит" in text
        assert "Сохраните его" in text and "/forget" in text
        # Only chat_id <-> code is stored, nothing else about the donor.
        assert h.store.get_watch(code) == (1001, "waiting")

    run(go())


def test_custom_amount_validates_input():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("amtc:auyl-mektep")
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
        await h.chat.press("amtc:auyl-mektep")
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
        req = await h.backend.create_request("baspana-almaty", 10_000_000)
        code = req.donor_code
        await h.chat.say(f"/check {code}")
        assert "No payment with code" in h.last_text()
        assert ("Check again", f"chk:{code}") in [b for row in h.sent[-1].buttons for b in row]
        h.backend.simulate_payment(code, zec_str_to_zat("0.1"), confirmations=0)
        await h.chat.press("check")
        await h.chat.say(code.lower())
        assert "waiting for confirmation" in h.last_text() and "0.1 ZEC" in h.last_text()
        h.backend.simulate_payment(code, zec_str_to_zat("0.1"), confirmations=4)
        await h.chat.say(code)  # a bare code also works
        assert re.search(r"is confirmed in block \d+", h.last_text())
        assert "Check again" not in [label for row in h.sent[-1].buttons for label, _ in row]
        await h.chat.say("hello there")  # not a command, not in a flow: say so, then the menu
        assert "didn't get that" in h.last_text() and "What would you like to do?" in h.last_text()
        await h.chat.say("/check nope")
        assert "8 letters and digits" in h.last_text()

    run(go())


def test_verify_shows_viewing_key_and_steps():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "kk")
        await h.chat.say("/verify")
        assert "Қай жинақты" in h.last_text()
        await h.chat.press("ver:baspana-almaty")
        text = h.last_text()
        assert "DEMO-ONLY" in text and "Zodl" in text and "birthday=3150000" in text
        assert "ақша жұмсау мүмкін емес" in text

    run(go())


def test_forget_deletes_links_and_language():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("amt:baspana-almaty:1000000")
        await h.chat.press("amt:auyl-mektep:1000000")
        assert len(h.store.watches()) == 2
        await h.chat.say("/forget")
        assert "связей с кодами и напоминаний: 2" in h.last_text()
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


def test_proposals_list_shows_tally_and_vote_buttons():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "en")
        await h.chat.press("props:baspana-almaty")
        text = h.last_text()
        assert "Donors decide" in text
        assert "P1. 120 kg of dry food" in text and "Approved" in text
        assert "yes 1.95 ZEC (3) / no 0.15 ZEC (1)" in text and "Spent under this proposal: 0.9 ZEC" in text
        assert "P3." in text and "Rejected" in text
        assert "Open. Voting until block 3150200, 80 blocks left" in text
        assert "▓" in text
        datas = [d for row in h.sent[-1].buttons for _, d in row]
        assert "vote:2:yes" in datas and "vote:2:no" in datas
        assert "vote:1:yes" not in datas  # closed
        await h.chat.press("props:auyl-mektep")
        assert "No proposals" in h.last_text()

    run(go())


def test_vote_flow_sends_qr_and_vote_memo_and_forgets_key():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "ru")
        await h.chat.press("vote:2:yes")
        assert "Пришлите ключ" in h.last_text()
        h.clear()
        seed = votekey.format_seed(DEMO_VOTERS["dana"]).lower()
        await h.chat.say(seed)
        photo = next(s for s in h.sent if s.method == "SendPhoto")
        assert photo.photo.startswith(b"\x89PNG")
        text = h.last_text()
        memo = re.search(r"Memo: <code>([^<]+)</code>", text).group(1)
        code = demo_voter_code("dana")
        assert memo.startswith(f"AQ1|baspana-almaty|VOTE|P2|{code}|yes|4.")
        assert "вес 1 ZEC" in text and "0.0001" in text
        assert any(s.method == "DeleteMessage" for s in h.sent)  # the seed message is removed
        assert seed.upper() not in " ".join(h.texts()).upper()
        # the dialog state is gone: the next text is not taken as a key
        h.clear()
        await h.chat.say(seed)
        assert not any(s.method == "SendPhoto" for s in h.sent)

    run(go())


def test_vote_errors_closed_and_no_weight():
    async def go():
        h = Harness()
        h.store.set_lang(1001, "en")
        await h.chat.press("vote:1:no")
        await h.chat.say(DEMO_VOTERS["aigerim"])
        assert "Voting on this proposal has ended" in h.last_text()
        await h.chat.press("vote:2:no")
        await h.chat.say(votekey.generate_seed())
        assert "would weigh nothing" in h.last_text()
        await h.chat.press("vote:2:no")
        await h.chat.say("not a key")
        assert "couldn't read that key" in h.last_text()

    run(go())
