"""The payback line (front page and #/books) and "same data, reused" (docs/OVERPAY.md).

Payback: mainnet ZEC received against every cent of AI paid, from the public books, with "self-funding since
<date>", "not yet", or the ZEC price it needs when no dated price is stored. Reuse: a second paid order of the
same product, campaign, language and data gets the delivered text again with no model call and AI cost 0."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from core import paid_report as pr
from core.chain_mock import MockChain
from tests.test_security_web import BAD
from tools import paidreport as P

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
SLUG = "auyl-mektep"
EVIL = "<img src=x onerror=alert(1)>"


def row(net: str, zat: int, cents: float, at: str | None, day: str = "2026-12-19", **kw) -> dict:
    return P.public_row({"product": "report", "network": net, "txids": [], "received_zat": zat, "paid_at": at,
                         "day": day, "ai_cost_cents": cents, "calls": 1, "source": "model", "status": "delivered"} | kw)


# --- payback ------------------------------------------------------------------------------------


def test_payback_since_the_order_that_covered_the_cost():
    rows = [row("test", 100_000, 0.5, "2026-12-19T07:00:00+00:00"),
            row("main", 100_000, 0.4, "2026-12-19T14:19:00+00:00"),
            row("test", 100_000, 0.3, "2026-12-20T09:00:00+00:00", day="2026-12-20")]
    p = P.payback(rows, usd_per_zec=40.0, rate_date="2026-12-19")
    # 0.001 ZEC at $40 = 4 cents, more than 0.5 + 0.4 + 0.3 cents of AI: covered from the mainnet sale on
    assert p["status"] == "since" and p["since"] == "2026-12-19T14:19:00+00:00" and p["revenue_usd"] == 0.04
    assert p["as_of"] == "2026-12-20" and p["last_paid_at"] == "2026-12-20T09:00:00+00:00"
    assert p["ai_cost_cents"] == 1.2 and p["revenue_test_zat"] == 200_000 and p["rate_date"] == "2026-12-19"
    assert P.payback(rows, usd_per_zec=1.0)["status"] == "not_yet"  # 0.1 cents in, 1.2 out
    # a later cost above the revenue ends the run; covering it again starts a new "since"
    late = rows + [row("test", 0, 50.0, "2026-12-21T00:00:00+00:00", day="2026-12-21")]  # at $400: 40 cents in
    assert P.payback(late, usd_per_zec=400.0)["status"] == "not_yet"
    late += [row("main", 100_000, 0.0, "2026-12-22T00:00:00+00:00", day="2026-12-22")]
    assert P.payback(late, usd_per_zec=400.0)["since"] == "2026-12-22T00:00:00+00:00"


def test_payback_without_a_price_or_a_mainnet_sale():
    p = P.payback([row("main", 100_000, 0.4466, "2026-12-19T14:19:00+00:00"), row("test", 100_000, 3.0319, None)])
    assert p["status"] == "needs_price" and p["since"] is None and p["revenue_usd"] is None
    assert p["breakeven_usd_per_zec"] == 34.78  # 3.4785 cents / 0.001 ZEC, testnet AI included (it was real money)
    assert P.payback([row("test", 100_000, 0.3, None)])["status"] == "not_yet"
    assert P.payback([])["status"] == "not_yet" and P.payback([])["as_of"] is None


def test_committed_record_says_it_needs_a_price():
    """No dated ZEC price is in the repository, so the line does not guess one."""
    assert P.dated_usd_rate() is None
    p = P.load_public()["payback"]
    assert p["status"] == "needs_price" and p["revenue_main_zat"] == 100_000 and p["ai_cost_cents"] == 3.4785
    assert p["as_of"] == "2026-12-19" and p["last_paid_at"] == "2026-12-19T14:19:00+00:00"


def test_dated_rate_file_is_used_only_with_its_day(tmp_path):
    f = tmp_path / "rate.json"
    f.write_text(json.dumps({"usd_per_zec": 40, "date": "2026-12-19", "source": "x"}), encoding="utf-8")
    assert P.dated_usd_rate(f)["usd_per_zec"] == 40.0
    for bad in ({"usd_per_zec": 40}, {"usd_per_zec": True, "date": "2026-12-19"}, {"usd_per_zec": -1, "date": "2026-12-19"},
                {"usd_per_zec": 40, "date": EVIL}, []):
        f.write_text(json.dumps(bad), encoding="utf-8")
        assert P.dated_usd_rate(f) is None, bad


def test_payback_api_from_the_record_and_from_a_live_book(tmp_path):
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False,
                               paid_env={"INFERENCE_DATA_DIR": str(tmp_path)})) as c:
        p = c.get("/api/paid-reports/payback").json()
        assert p["books"] == "record" and p["status"] == "needs_price"
    env = {"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none",
           "INFERENCE_USD_PER_ZEC": "40"}
    with TestClient(create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False, paid_env=env)) as c:
        p = c.get("/api/paid-reports/payback").json()
        assert p["books"] == "live" and p["status"] == "not_yet" and p["demo"] is True and p["usd_per_zec"] == 40


def test_snapshot_freezes_the_payback_and_the_402_sample():
    from tools.snapshot import PAYBACK_KEY, freeze

    d = freeze("replay")
    assert json.loads(d[PAYBACK_KEY]["body"])["status"] == "needs_price"
    s = d["/api/reports/new"]
    assert s["status"] == 402 and json.loads(s["body"])["sample"] is True and json.loads(s["body"])["address"] is None


def _render(tmp_path: Path, payload: dict, lang: str = "en", hash_: str = "#/") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


HOME = {"/api/meta": {"network": "testnet"}, "/api/campaigns": [], "/api/health": {"tip_height": 1}}
SINCE = P.payback([row("main", 100_000, 0.4, "2026-12-19T14:19:00+00:00")], usd_per_zec=40.0, rate_date="2026-12-19")


@needs_node
@pytest.mark.parametrize("lang,words", [
    ("en", ["Paid AI service: received 0.001 ZEC + 0.005 TAZ on testnet (no market value); paid 3.4785 US cents", "Self-funding: not known without a dated ZEC price",
            "above $34.78", "As of the books of 2026-12-19.", "Last recorded payment: 2026-12-19 14:19 UTC.",
            "+ 0.005 TAZ on testnet (no market value)"]),
    ("ru", ["Платный ИИ-сервис: получено 0,001 ZEC", "неизвестно без цены ZEC с датой", "По учёту на 2026-12-19."]),
    ("kk", ["Ақылы ЖИ қызметі: түскені 0,001 ZEC", "күні көрсетілген ZEC бағасынсыз белгісіз", "2026-12-19 күнгі есеп бойынша."])])
def test_front_page_shows_the_payback_line(tmp_path, lang, words):
    page = _render(tmp_path, HOME | {"/api/paid-reports/payback": P.load_public()["payback"]}, lang)
    for w in words:
        assert w in page, w
    if lang != "en":
        assert "Paid AI service" not in page and "Self-funding" not in page


@needs_node
def test_front_page_since_and_books_page_line(tmp_path):
    page = _render(tmp_path, HOME | {"/api/paid-reports/payback": SINCE})
    assert "Self-funding since 2026-12-19 14:19 UTC." in page and "(≈ $0.04 at $40 per ZEC, price of 2026-12-19)" in page
    books = P.load_public()
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": books}, "ru", "#/books")
    assert '<p class="pb-line" role="note">' in page and "Окупает ли себя, неизвестно" in page


@needs_node
def test_payback_line_hidden_without_data_and_escapes_hostile_values(tmp_path):
    page = _render(tmp_path, HOME)
    assert "Paid AI service" not in page
    evil = dict(SINCE, since=EVIL, as_of=EVIL, last_paid_at=EVIL, rate_date=EVIL, status="since")
    page = _render(tmp_path, HOME | {"/api/paid-reports/payback": evil})
    assert "Self-funding since —." in page
    for b in BAD:
        assert b not in page, b
    page = _render(tmp_path, HOME | {"/api/paid-reports/payback": dict(SINCE, status=EVIL)})
    assert "Paid AI service" not in page and EVIL not in page


# --- same data, reused -----------------------------------------------------------------------------


def _maker(calls: list, data: dict):
    def make(slug, lang):
        calls.append((slug, lang))
        return {"text": f"text {data['v']} {lang}", "source": "model", "backend": "fake",
                "charge": {"charged_cents": 0.4}, "attempts": [{"guard": "passed", "charged_cents": 0.4}],
                "as_of_height": 7}
    make.snapshot = lambda slug, lang: pr.snapshot_digest("report", slug, lang, None, str(data["v"]))
    return make


def _pay(chain, lang="en"):
    q = pr.quote(SLUG, lang, chain.campaigns[0].address)
    chain.add_tx("in", pr.PRICE_ZAT, q["memo"], mined=True)
    return q["nonce"]


def test_second_order_of_the_same_data_is_reused_with_no_model_call():
    chain, book, calls, data = MockChain(), pr.empty_book(), [], {"v": 1}
    make = _maker(calls, data)
    a = _pay(chain)
    pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make)
    b = _pay(chain)
    ev = pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make)
    assert [e.kind for e in ev] == ["paid", "delivered"] and "same data, reused" in ev[-1].detail
    assert len(calls) == 1
    rb = book["reports"][b]
    assert rb["text"] == book["reports"][a]["text"] and rb["charged_cents"] == 0.0 and rb["attempts"] == []
    assert rb["reused"] is True and rb["reused_from"] == a and rb["source"] == "model" and rb["as_of_height"] == 7
    v = pr.public_view(book, b)
    assert v["reused"] is True and "same data, reused" in v["note"] and a not in json.dumps(v)
    assert "reused" not in pr.public_view(book, a)
    # the books: AI cost 0 for the reused order, so its margin is the whole price
    rows = {x["nonce"]: x for x in pr.books(book, usd_per_zec=40.0)["rows"]}
    assert rows[b]["charged_cents"] == 0.0 and rows[b]["margin_cents"] == 4.0 and rows[b]["reused"] is True
    assert pr.books(book)["reused"] == 1
    pub = P.public_books(book)
    assert [o.get("reused") for o in pub["orders"]] == [None, True] and pub["totals"]["reused"] == 1
    assert a not in json.dumps(pub) and b not in json.dumps(pub)


def test_other_language_or_changed_data_is_ordered_again():
    chain, book, calls, data = MockChain(), pr.empty_book(), [], {"v": 1}
    make = _maker(calls, data)
    for lang in ("en", "ru"):
        _pay(chain, lang)
        pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make)
    assert len(calls) == 2  # another language: another input
    data["v"] = 2  # a new donation changed the audit
    n = _pay(chain)
    pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make)
    assert len(calls) == 3 and not book["reports"][n].get("reused") and book["reports"][n]["text"] == "text 2 en"


def test_template_text_is_not_reused_and_a_broken_snapshot_orders_as_usual():
    chain, book, calls = MockChain(), pr.empty_book(), []

    def template(slug, lang):
        calls.append(1)
        return {"text": "t", "source": "template", "charge": {"charged_cents": 0.2}}
    template.snapshot = lambda slug, lang: pr.snapshot_digest("report", slug, lang, None, "same")
    for _ in range(2):
        _pay(chain)
        pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=template)
    assert len(calls) == 2

    def broken(slug, lang):
        raise OSError("disk")
    template.snapshot = broken
    _pay(chain)
    ev = pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=template)
    assert ev[-1].kind == "delivered" and len(calls) == 3


def test_reuse_is_not_held_by_the_daily_cap():
    chain, book, calls, data = MockChain(), pr.empty_book(), [], {"v": 1}
    make = _maker(calls, data)
    _pay(chain)
    pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make)
    n = _pay(chain)
    ev = pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make, can_order=lambda: False)
    assert [e.kind for e in ev] == ["paid", "delivered"] and book["reports"][n]["reused"] is True and len(calls) == 1
    m = _pay(chain, "kk")  # a new input still waits for the cap
    ev = pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=make, can_order=lambda: False)
    assert [e.kind for e in ev] == ["paid", "held"] and book["reports"][m]["status"] == "paid"


def test_real_makers_carry_a_snapshot_of_their_input():
    backend = P.make_backend(MockChain(), ":memory:")
    make = pr.report_maker(backend.explain, None)
    a, b = make.snapshot(SLUG, "en"), make.snapshot(SLUG, "en")
    assert a == b and a.startswith("sha256:") and make.snapshot(SLUG, "ru") != a
    assert make.snapshot("baspana-almaty", "en") != a
    assert pr.zcg_maker(pr.zcg_source(), None).snapshot("en").startswith("sha256:")
    pid = next(iter(P.proposal_map(backend)))
    slug = P.proposal_map(backend)[pid]
    assert pr.brief_maker(pr.brief_source(backend), None).snapshot(slug, pid, "en").startswith("sha256:")
    wrapped = P.other_network_note(make, "test", "main")
    assert wrapped.snapshot(SLUG, "en") == a


@needs_node
@pytest.mark.parametrize("lang,mark", [("en", "same data, reused (no model call, AI cost 0)"),
                                       ("ru", "те же данные, повтор"), ("kk", "сол деректер, қайта берілді")])
def test_books_page_marks_a_reused_order(tmp_path, lang, mark):
    d = P.load_public()
    d["orders"] = [dict(d["orders"][0], reused=True, ai_cost_cents=0.0)] + d["orders"][1:]
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": d}, lang, "#/books")
    assert page.count(mark) == 1
    d["orders"][0]["reused"] = EVIL  # only a real true marks it
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": d}, lang, "#/books")
    assert mark not in page and EVIL not in page
