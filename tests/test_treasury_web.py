"""#/books Credits line (web/app.js bkCredits): kk / ru / en, known shapes only, hostile strings escaped."""

from __future__ import annotations

import pytest

from tests.test_books_page import EVIL, _render, needs_node
from tests.test_security_web import BAD
from tools import paidreport as P

TX = "cd" * 32
CREDITS = {"balance_source": "overpay", "requests": 1, "paid": 1,
           "last": {"day": "2026-12-20", "amount_zat": 5_000_000, "status": "paid_unverified", "txid": TX}}


def _page(tmp_path, credits, lang="en"):
    d = P.load_public()
    if credits is not None:
        d["credits"] = credits
    return _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": d}, lang)


@needs_node
def test_credits_line_in_english(tmp_path):
    page = _page(tmp_path, CREDITS)
    assert ("Overpay credits: balance from Overpay's own account (read-only); last reload request 2026-12-20, "
            "0.05 ZEC: paid, not checked on chain.") in page
    assert f'href="https://cipherscan.app/tx/{TX}"' in page
    assert "no reload from earned ZEC requested yet" in _page(tmp_path, None)


@needs_node
@pytest.mark.parametrize("lang,words", [("kk", "Overpay кредиттері"), ("ru", "Кредиты Overpay")])
def test_credits_line_in_kazakh_and_russian(tmp_path, lang, words):
    page = _page(tmp_path, CREDITS, lang)
    assert words in page and "Overpay credits" not in page and "not checked on chain" not in page


@needs_node
def test_credits_line_escapes_hostile_strings(tmp_path):
    page = _page(tmp_path, {"balance_source": EVIL, "last": {"day": EVIL, "amount_zat": EVIL, "status": EVIL,
                                                             "txid": 'x" onmouseover="alert(1)'}})
    assert "Overpay credits: balance not published; last reload request" in page
    for bad in BAD + ("<svg onload", "<img", 'onmouseover="alert'):
        assert bad not in page, bad
    page = _page(tmp_path, EVIL)
    assert "no reload from earned ZEC requested yet" in page and "<img" not in page
