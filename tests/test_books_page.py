"""#/books: the paid AI service's public accounts. The export (python -m tools paidreport books --json --public)
keeps no nonce, campaign, text or order id; the committed testnet record matches docs/OVERPAY.md; the page
(web/app.js renderBooks) speaks kk / ru / en, escapes hostile strings and is frozen in the static snapshot."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_security_web import BAD
from tools import paidreport as P

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
EVIL = "<img src=x onerror=alert(1)><svg onload=alert(1)> onmouseover='alert(1)' onmouseover=\"alert(1)\""
TX = "ab" * 32


def _book() -> dict:
    return {"version": 1, "network": "test", "price_zat": 100000, "waiting": {},
            "payments": {TX: {"amount_zat": 100000, "campaign": "secret-camp", "nonce": "NONCE12345", "lang": "ru",
                              "seen_at": "2026-12-19T07:41:02+00:00", "status": "counted"}},
            "reports": {"NONCE12345": {"nonce": "NONCE12345", "campaign": "secret-camp", "lang": "ru",
                                       "status": "delivered", "paid_zat": 100000, "extra_zat": 0,
                                       "created_at": "2026-12-19T07:41:51+00:00",
                                       "delivered_at": "2026-12-19T07:42:04+00:00", "charged_cents": 0.332,
                                       "source": "model", "text": "the buyer's report", "order_id": "ord-123",
                                       "note": "a note", "txids": [TX]}}}


def test_export_keeps_no_nonce_campaign_text_or_order_id():
    out = P.public_books(_book(), cap_cents=50)
    s = json.dumps(out)
    for secret in ("NONCE12345", "secret-camp", "the buyer's report", "ord-123", "a note", '"ru"'):
        assert secret not in s, secret
    (row,) = out["orders"]
    assert row == {"product": "report", "network": "test", "txids": [TX], "received_zat": 100000,
                   "paid_at": "2026-12-19T07:41:02+00:00", "day": "2026-12-19", "ai_cost_cents": 0.332,
                   "calls": 1, "source": "model", "status": "delivered"}
    assert out["totals"]["net_cents"] == -0.332 and out["mainnet_orders"] == 0 and out["daily_cap_cents"] == 50


def test_export_replaces_values_outside_their_shapes():
    row = P.public_row({"product": EVIL, "network": EVIL, "txids": [EVIL, TX, "AB" * 32], "received_zat": EVIL,
                        "paid_at": EVIL, "day": EVIL, "ai_cost_cents": EVIL, "calls": EVIL, "source": EVIL,
                        "status": EVIL, "nonce": "NONCE12345", "campaign": EVIL})
    assert EVIL not in json.dumps(row) and "NONCE12345" not in json.dumps(row)
    assert row["txids"] == [TX] and row["product"] == "report" and row["status"] == "other"


def test_cli_json_needs_public(tmp_path, capsys):
    f = tmp_path / "book.json"
    f.write_text(json.dumps(_book()), encoding="utf-8")
    assert P.main(["books", "--book", str(f), "--json"]) == 2
    capsys.readouterr()
    assert P.main(["books", "--book", str(f), "--json", "--public", "--daily-cap-cents", "50"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["format"] == P.PUBLIC_FORMAT and out["totals"]["orders"] == 1 and "NONCE12345" not in json.dumps(out)


def test_committed_record_matches_the_live_run():
    raw = json.loads(P.PUBLIC_RECORD.read_text(encoding="utf-8"))
    d = P.load_public()
    assert d is not None and d["orders"] == raw["orders"]
    assert d["networks"] == ["main", "test"] and d["mainnet_orders"] == 2
    overpay = (ROOT / "docs" / "OVERPAY.md").read_text(encoding="utf-8")
    for r in d["orders"]:
        for tx in r["txids"]:
            assert tx in overpay, tx
        assert f"{r['ai_cost_cents']:g} cents" in overpay
    t, m = d["by_network"]["test"], d["by_network"]["main"]
    assert (t["orders"], t["model_orders"], t["template"], t["received_zat"]) == (5, 6, 1, 500000)
    assert t["ai_cost_cents"] == 3.0319 and t["net_cents"] == -3.0319
    # two mainnet sales: the first with model text, the second with the template report during the Overpay outage
    assert (m["orders"], m["received_zat"], m["ai_cost_cents"], m["breakeven_usd_per_zec"]) == (2, 200000, 0.4466, 2.23)
    assert (m["model_orders"], m["template"]) == (1, 1)
    assert m["net_cents"] is None  # mainnet ZEC has a price: no net without one
    assert {k: v["orders"] for k, v in d["products"].items()} == {"report": 5, "brief": 1, "zcg": 1}
    for k in ("nonce", "campaign", "lang", "text", "order_id", "4YE739S9HN", "baspana", "auyl"):
        assert k not in P.PUBLIC_RECORD.read_text(encoding="utf-8"), k


def _render(tmp_path: Path, payload: dict, lang: str = "en", hash_: str = "#/books") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


@needs_node
def test_books_page_in_english(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": P.load_public()})
    assert "Books of the paid AI service" in page
    assert "Mainnet so far: 2 paid order(s), 0.002 ZEC received, 0.4466 US cents of AI cost." in page
    assert 'href="https://cipherscan.app/tx/5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a"' in page
    assert "<td>mainnet</td>" in page and "0.003 TAZ + 0.002 ZEC" in page
    assert "testnet coins (TAZ), which have no market value" in page
    assert "Daily AI spending cap: 50 US cents per UTC day" in page
    assert 'href="https://testnet.cipherscan.app/tx/d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2"' in page
    assert page.count("<td>testnet</td>") >= 6  # the network on every order row and every day row
    assert "Pre-vote brief (BRF)" in page and "ZCG grants review (ZCG)" in page and "−3.0319" in page
    assert page.count('<caption class="sr-only">') == 4 and '<th scope="col" class="num">' in page
    assert "4YE739S9HN" not in page


@needs_node
@pytest.mark.parametrize("lang,title,zero", [("kk", "Ақылы ЖИ қызметінің есебі", "Негізгі желіде әзірге: 2"),
                                             ("ru", "Учёт платного ИИ-сервиса", "В основной сети пока: оплаченных заказов 2")])
def test_books_page_speaks_kazakh_and_russian(tmp_path, lang, title, zero):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": P.load_public()}, lang)
    assert title in page and zero in page
    for english in ("Books of the paid AI service", "Read this first", "By product", "Every order", "Mainnet so far"):
        assert english not in page, english


@needs_node
def test_books_page_escapes_hostile_strings(tmp_path):
    d = P.load_public()
    d["orders"] = [dict(d["orders"][0], product=EVIL, network=EVIL, txids=[EVIL, 'x" onmouseover="alert(1)'],
                        day=EVIL, paid_at=EVIL, status=EVIL, source=EVIL, received_zat=EVIL, ai_cost_cents=EVIL)]
    d["days"] = [dict(d["days"][0], day=EVIL)]
    d["products"]["report"]["orders"] = EVIL
    d["daily_cap_cents"] = EVIL
    d["explorer_tx"] = {"test": 'javascript:alert(1)//{txid}', "main": 'https://a.example/"><svg onload=alert(1)>{txid}'}
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": d})
    assert "&lt;img src=x" in page and 'class="bk-table"' in page
    for bad in BAD + ("<svg onload", "<img", 'onmouseover="alert'):
        assert bad not in page, bad
    assert "cipherscan.app/tx/x" not in page  # only a 64-hex txid becomes a link
    d = P.load_public()
    d["explorer_tx"] = {"test": "javascript:alert(1)//{txid}"}
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": d})
    assert "javascript:" not in page and "<code>d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2</code>" in page


@needs_node
def test_books_page_without_data_says_so(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}})
    assert "python -m tools paidreport books --json --public" in page and "bk-table" not in page


@needs_node
def test_ai_page_links_to_the_books(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/offer": {"enabled": False}},
                   hash_="#/ai")
    assert 'href="#/books"' in page


def test_snapshot_carries_the_books(tmp_path):
    from tools import snapshot

    data = snapshot.build(tmp_path / "s", "replay")
    frozen = data[snapshot.BOOKS_KEY]
    assert frozen["status"] == 200 and json.loads(frozen["body"]) == json.loads(json.dumps(P.load_public()))
    js = (tmp_path / "s" / "snapshot-data.js").read_text(encoding="utf-8")
    assert '"/api/paid-reports/ledger"' in js and "NONCE" not in frozen["body"]


def test_zero_mainnet_orders_say_zero_buyers():
    d = P.public_books(_book())
    assert d["mainnet_orders"] == 0 and "main" not in d["by_network"]


@needs_node
def test_books_page_with_no_mainnet_order_says_zero_buyers(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/paid-reports/ledger": P.public_books(_book())})
    assert "The mainnet service has had 0 buyers so far." in page


def _snapshot_payload() -> dict:
    from tools import snapshot

    books = P.load_public()
    rec = snapshot.recorded_reports(books)
    return {"/api/meta": {"network": "testnet"}, "/api/paid-reports/offer": {"enabled": False, "why_off": "snapshot",
                                                                           "recorded": True},
            "/api/paid-reports/recorded": rec, "/api/paid-reports/books": {"reports": 1, "delivered": 1,
                                                                          "revenue_zat": 100000, "ai_cost_cents": 0.4466,
                                                                          "self_funding": "unknown"}}


def test_recorded_reports_carry_no_buyer_code():
    from tools import snapshot

    rec = snapshot.recorded_reports(P.load_public())
    s = json.dumps(rec, ensure_ascii=False)
    for nonce in ("4YE739S9HN", "G56R5D61RF", "K61H86KKC9", "JGNWWJB83H", "nonce"):
        assert nonce not in s, nonce
    by_tx = {r["txid"]: r for r in rec["reports"]}
    assert len(by_tx) == 7 and sum(bool(r["text"]) for r in rec["reports"]) == 2
    third = by_tx["49354f1e336c2571755a37576fc3d92117a3ca4b8f358190f5d7b3ef5aee3a66"]
    assert (third["campaign"], third["lang"], third["network"], third["text"]) == ("baspana-almaty", "en", "test", None)
    assert by_tx["5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a"]["network"] == "main"
    second = by_tx["1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620"]
    assert (second["network"], second["source"], second["charged_cents"], second["text"]) == ("main", "template", 0, None)


@needs_node
def test_ai_page_in_the_snapshot_shows_the_recorded_reports(tmp_path):
    page = _render(tmp_path, _snapshot_payload(), hash_="#/ai")
    assert "This is a static copy of the site" in page and "Paid reports on record" in page
    assert 'href="https://testnet.cipherscan.app/tx/49354f1e336c2571755a37576fc3d92117a3ca4b8f358190f5d7b3ef5aee3a66"' in page
    assert 'href="https://cipherscan.app/tx/5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a"' in page
    assert page.count("The text of this report is not in the committed record.") == 5
    assert "Проект «Книги для сельской школы»" in page and 'lang="kk"' in page
    assert 'id="ai-form"' not in page and "4YE739S9HN" not in page


@needs_node
def test_ai_page_escapes_hostile_recorded_reports(tmp_path):
    p = _snapshot_payload()
    r = p["/api/paid-reports/recorded"]["reports"][0]
    r.update(product=EVIL, campaign=EVIL, lang=EVIL, network=EVIL, txid=EVIL, paid_at=EVIL, text=EVIL,
             source=EVIL, charged_cents=EVIL)
    page = _render(tmp_path, p, hash_="#/ai")
    assert "&lt;img src=x" in page
    for bad in BAD + ("<svg onload", "<img"):
        assert bad not in page, bad
