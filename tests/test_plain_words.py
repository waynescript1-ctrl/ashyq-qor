"""The page speaks plain words: jargon only behind "What is this?", wallets that work, help for every persona."""

import re
from pathlib import Path

from bot.texts import T
from tools.i18n_check import parse_web_i18n

WEB = Path(__file__).resolve().parent.parent / "web"
I18N = parse_web_i18n((WEB / "i18n.js").read_text(encoding="utf-8"))
APP = (WEB / "app.js").read_text(encoding="utf-8")
LANGS = ("kk", "ru", "en")


def test_viewing_key_is_called_audit_key_and_the_technical_name_is_one_tap_away():
    assert [I18N[lang]["vk_label"] for lang in LANGS] == ["Тексеру кілті", "Ключ для проверки", "Audit key"]
    for lang in LANGS:
        assert "UFVK" in I18N[lang]["vk_what_a"] and "viewing key" in I18N[lang]["vk_what_a"]
        # the steps a non-specialist follows never say UFVK, zecd or birthday
        for key in ("verify_lead", "v1", "v2", "v3", "chk_1", "chk_2", "chk_3"):
            assert not re.search(r"UFVK|zecd|birthday|viewing key", I18N[lang][key]), (lang, key)
    assert 'whatIs("vk_what_a"' in APP


def test_wallets_named_are_ones_that_work_and_payments_have_an_expected_time():
    for lang in LANGS:
        for key in ("wallet_a", "v2", "chk_2"):
            assert "Zingo" in I18N[lang][key] and "Zodl" in I18N[lang][key], (lang, key)
        assert "1–2" in I18N[lang]["waiting"] and "1–2" in I18N[lang]["vote_after"]
    assert not any("Zkool" in v for d in I18N.values() for v in d.values())
    assert not any("zcash-devtool" in v for e in T.values() for v in e.values())


def test_every_persona_has_a_way_in():
    # donor: the first screen says how, the campaign page has a Donate button above the fold
    assert all(k in APP for k in ('t("how_1")', 'data-goto-donate', 'walletHelp()', 'copy_both'))
    # fund volunteer: a page that explains campaign, proposal, receipt and what is public
    assert 'location.hash === "#/start"' in APP and "renderFund" in APP
    # skeptic: three steps on the audit page
    assert 't("chk_1")' in APP and 't("chk_3")' in APP
    # mixed-up code and key get a specific answer
    for lang in LANGS:
        assert I18N[lang]["code_is_key"] and I18N[lang]["ve_is_code"]


def test_bot_offers_buttons_where_it_used_to_ask_for_commands():
    for lang in LANGS:
        assert "/check" not in T["web_donate"][lang]
        assert T["btn_again"][lang] and T["fallback"][lang]
