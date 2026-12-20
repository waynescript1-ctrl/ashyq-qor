"""#/books per order: what Overpay held, charged and released, and the margin against what the buyer paid, each
from the book's own records (an order recorded before a field existed says "not recorded", never a guess);
a day total row with income, AI spend, margin, orders and template fallbacks. The export carries the hold and
each call (fact guard, charge, idempotency key), never an order id, a prompt or a key."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_books_page import EVIL, TX, _book
from tests.test_security_web import BAD
from tools import paidreport as P

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
KEY1 = "1b4e28ba-2fa1-8d2b-a83f-0123456789ab"
KEY2 = "9c0e28ba-2fa1-8d2b-a83f-0123456789cd"


def _book_with_calls() -> dict:
    b = _book()
    r = b["reports"]["NONCE12345"]
    r.update(authorized_cents=10.0, charged_cents=0.7, source="model_retry",
             attempts=[{"guard": "rejected", "charged_cents": 0.3, "order_id": "ord-1", "idempotency_key": KEY1,
                        "reasons": ["lost numbers 4762020"]},
                       {"guard": "passed", "charged_cents": 0.4, "order_id": "ord-2", "idempotency_key": KEY2,
                        "reasons": []}])
    return b


def test_export_carries_the_hold_and_each_call_but_no_order_id():
    out = P.public_books(_book_with_calls())
    (row,) = out["orders"]
    assert row["held_cents"] == 10.0 and row["ai_cost_cents"] == 0.7 and row["calls"] == 2
    assert row["attempts"] == [{"guard": "rejected", "charged_cents": 0.3, "idempotency_key": KEY1},
                               {"guard": "passed", "charged_cents": 0.4, "idempotency_key": KEY2}]
    s = json.dumps(out)
    for secret in ("ord-1", "ord-2", "4762020", "NONCE12345", "secret-camp", "order_id", "reasons"):
        assert secret not in s, secret


def test_an_order_without_those_fields_says_nothing_rather_than_a_guess():
    (row,) = P.public_books(_book())["orders"]
    assert "held_cents" not in row and "attempts" not in row


def test_hostile_call_records_are_replaced_not_passed_through():
    row = P.public_row({"held_cents": EVIL, "attempts": [{"guard": EVIL, "charged_cents": EVIL,
                                                          "idempotency_key": EVIL, "order_id": EVIL}, EVIL]})
    assert "held_cents" not in row
    assert row["attempts"] == [{"guard": "other", "charged_cents": None, "idempotency_key": None}]
    assert EVIL not in json.dumps(row)
    assert P.public_row({"held_cents": True})  # a bool is not a number of cents
    assert "held_cents" not in P.public_row({"held_cents": True})


def test_committed_record_has_the_hold_of_the_orders_whose_book_was_kept():
    d = P.load_public()
    held = {r["txids"][0] if r["txids"] else "": r.get("held_cents") for r in d["orders"]}
    assert sorted(v for v in held.values() if v is not None) == [5.0] * 5
    assert held["e0618eac62ed5e1efcd8c763a243d87b2f52992a2b5b3d763bea876513be94c5"] is None  # ZCG: no kept book
    assert held[""] is None  # the repeat order: no payment, no kept book
    assert all(r.get("held_cents") is None or r["held_cents"] >= r["ai_cost_cents"] for r in d["orders"])


def _render(tmp_path: Path, books: dict, lang: str = "en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps({"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": books}), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(ROOT / "web"), str(f), "#/books", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


@needs_node
def test_every_order_shows_held_charged_released_and_margin(tmp_path):
    page = _render(tmp_path, P.load_public())
    for col in ("Held by Overpay, US cents", "Charged, US cents", "Released, US cents", "Margin, US cents"):
        assert f'<th scope="col" class="num">{col}</th>' in page, col
    # the first testnet report: held 5, charged 0.332, released 4.668, margin −0.332 (TAZ has no value)
    assert '<td class="num">5</td><td class="num">0.332</td>' in page
    assert '<td class="num">4.668</td><td class="num bk-m">−0.332</td>' in page
    # the mainnet sale: no ZEC price on record, so the margin is the price above which it covers its AI
    assert '<td class="num">4.5534</td><td class="num bk-m">covers its AI above $4.47 per ZEC</td>' in page
    # the ZCG review, the repeat order and the second mainnet sale (recorded by hand from the service log) have no
    # hold on record: hold and release are "not recorded", twice each
    assert page.count('<span class="bk-nr">not recorded</span>') == 6
    assert "4.1861" not in page  # never 5 − 0.8139: a hold that was not recorded is not assumed


@needs_node
def test_day_total_row(tmp_path):
    page = _render(tmp_path, P.load_public())
    assert '<tr class="bk-sum"><th scope="row" colspan="4">Day total 2026-12-19: 6 paid order(s)</th>' in page
    assert "0.005 TAZ + 0.001 ZEC" in page and '<td class="num">3.4785</td>' in page
    assert "testnet: −3.0319; mainnet: covers its AI above $4.47 per ZEC" in page
    assert '<td colspan="2">template fallbacks: 1</td>' in page


@needs_node
def test_margin_with_a_recorded_rate(tmp_path):
    d = P.load_public()
    d["usd_per_zec"] = 40
    page = _render(tmp_path, d)
    assert '<td class="num bk-m">3.5534</td>' in page  # 0.001 ZEC × $40 = 4 cents − 0.4466


@needs_node
def test_each_call_with_its_key(tmp_path):
    page = _render(tmp_path, P.public_books(_book_with_calls()))
    assert "model calls: 2" in page and "call 1: fact guard refused, 0.3 cents" in page
    assert "call 2: fact guard passed, 0.4 cents" in page and '<code title="Idempotency-Key">1b4e28ba…</code>' in page
    assert '<td class="num">10</td><td class="num">0.7</td>' in page and '<td class="num">9.3</td>' in page
    assert "ord-1" not in page


@needs_node
@pytest.mark.parametrize("lang,words", [("ru", ("Заблокировано Overpay", "Возвращено", "Итог дня 2026-12-19", "не записано",
                                                 "замен шаблоном: 1")),
                                        ("kk", ("Overpay бұғаттады", "Қайтарылды", "күнінің қорытындысы", "жазылмаған",
                                                "үлгімен ауыстыру: 1"))])
def test_kazakh_and_russian(tmp_path, lang, words):
    page = _render(tmp_path, P.load_public(), lang)
    for w in words:
        assert w in page, w
    for english in ("Held by Overpay", "Released, US cents", "Day total", "not recorded", "template fallbacks",
                    "covers its AI above"):
        assert english not in page, english


@needs_node
def test_hostile_strings_in_the_new_fields(tmp_path):
    d = P.load_public()
    d["orders"][0].update(held_cents=EVIL, attempts=[{"guard": EVIL, "charged_cents": EVIL, "idempotency_key": EVIL},
                                                     EVIL, None])
    d["orders"][1].update(day=EVIL, held_cents=-1, ai_cost_cents=EVIL)
    d["days"].append(dict(d["days"][0], day=EVIL, template=EVIL, orders=EVIL))
    d["usd_per_zec"] = EVIL
    page = _render(tmp_path, d)
    assert "&lt;img src=x" in page and 'class="bk-sum"' in page
    for bad in BAD + ("<svg onload", "<img", 'onmouseover="alert'):
        assert bad not in page, bad


@needs_node
def test_table_stays_accessible(tmp_path):
    page = _render(tmp_path, P.load_public())
    assert page.count('<caption class="sr-only">') == 4
    assert page.count('<th scope="col"') >= 11 + 7 + 8 + 6
    sums = page.split('class="bk-sum"')[1:]
    assert sums and all(s.lstrip("><").startswith('th scope="row"') for s in sums)
