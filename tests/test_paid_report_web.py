"""The paid AI report on the page and inside `python -m api` (api/paidreports.py, docs/OVERPAY.md).

No network, nothing paid: the MockChain (DEMO DATA), a fake zecd watch-only wallet (tests/fake_zecd.py) and a
stubbed Overpay order API (the one in tests/test_paid_report.py)."""

import json
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from api.ratelimit import DEFAULT_LIMITS  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.chain_mock import MockChain, demo_address  # noqa: E402
from core.chain_zecd import ZecdChain, send_with_memo  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402
from test_paid_report import KEY, Overpay  # noqa: E402
from tools import paidreport as tpr  # noqa: E402

SLUG = "auyl-mektep"
NODE = shutil.which("node")
P = "<img src=x onerror=alert(1)>"


def make(tmp_path, chain=None, settings=None, **env):
    e = {"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none"} | env
    s = settings or Settings(db_path=":memory:", rate_limit=False)
    return create_app(s, run_sync_loop=False, chain=chain, paid_env=e)


def status(c, nonce):
    return c.post("/api/paid-reports/status", json={"nonce": nonce})


# --- off unless asked -------------------------------------------------------------------------


def test_off_by_default_and_in_the_public_demo(tmp_path):
    app = create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False,
                     paid_env={"INFERENCE_DATA_DIR": str(tmp_path)})
    with TestClient(app) as c:
        assert c.get("/api/paid-reports/offer").json()["enabled"] is False
        assert c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "ru"}).status_code in (404, 405)
        assert c.get("/api/paid-reports/books").status_code == 404
        assert status(c, "ZZZZZZZZZZ").status_code in (404, 405)
    demo = Settings(db_path=":memory:", rate_limit=False, public_demo=True)
    with TestClient(make(tmp_path, settings=demo)) as c:
        o = c.get("/api/paid-reports/offer").json()
        assert o["enabled"] is False and o["why_off"] == "public_demo"
        assert c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "ru"}).status_code in (403, 404, 405)
    assert "quote" in DEFAULT_LIMITS


# --- the demo flow: quote -> simulate -> waiting -> paid -> delivered ------------------------------


def test_demo_flow_quote_simulate_deliver_and_books(tmp_path):
    app = make(tmp_path)
    paid = app.state.paid
    with TestClient(app) as c:
        o = c.get("/api/paid-reports/offer").json()
        assert o["enabled"] and o["demo"] and o["price_zat"] == pr.PRICE_ZAT and o["cap_reached"] is False
        q = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "ru"}).json()
        n = q["nonce"]
        assert q["demo"] is True and q["memo"] == f"AQ1 RPT {SLUG} ru {n}"
        assert q["uri"].startswith("zcash:") and "amount=0.001" in q["uri"] and "&memo=" in q["uri"]
        assert status(c, n).json()["status"] == "quoted"
        assert c.post("/api/paid-reports/quote", json={"campaign": "no-such", "lang": "ru"}).status_code == 404
        assert c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "de"}).status_code == 422

        assert c.post("/api/paid-reports/simulate", json={"nonce": n}).json() == {"ok": True, "demo": True}
        assert c.post("/api/paid-reports/simulate", json={"nonce": n}).status_code == 409  # one payment per quote
        assert [e.kind for e in paid.run_once()] == ["waiting"]
        v = status(c, n).json()
        assert v["status"] == "waiting" and v["confirmations"] == 0 and v["needs_confirmations"] == 1
        assert [e.kind for e in paid.run_once()] == ["paid", "delivered"]  # the demo chain mined a block
        v = status(c, n.lower()).json()
        assert v["status"] == "delivered" and v["demo"] is True and v["source"] == "template"
        assert v["text"] and v["as_of_height"] and v["charged_cents"] == 0.0 and v["confirmations"] == 1
        assert "txids" not in v
        assert c.get(f"/api/reports/{n}").json()["status"] == "delivered"  # the old reader sees the same book

        b = c.get("/api/paid-reports/books").json()
        assert b["demo"] is True and b["reports"] == 1 and b["delivered"] == 1 and b["revenue_zat"] == pr.PRICE_ZAT
        assert "rows" not in b and n not in json.dumps(b)  # aggregates only, nobody's nonce
    # DEMO DATA never lands in the live book
    assert paid.path.name == "paid_reports.demo.json" and (tmp_path / "paid_reports.demo.json").exists()
    assert not (tmp_path / pr.BOOK_FILE).exists()


def test_report_is_visible_only_with_its_nonce(tmp_path):
    app = make(tmp_path)
    with TestClient(app) as c:
        q = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "en"}).json()
        c.post("/api/paid-reports/simulate", json={"nonce": q["nonce"]})
        app.state.paid.run_once()
        app.state.paid.run_once()
        for bad in ("ZZZZZZZZZZ", "NOT-A-NONCE", "", q["nonce"][:-1]):
            r = status(c, bad)
            assert r.status_code in (404, 422) and "text" not in r.text
        assert status(c, q["nonce"] + "XXXXXXX").status_code == 422  # longer than a nonce
        r = c.get(f"/api/paid-reports/status?nonce={q['nonce']}")  # never read from a URL
        assert r.status_code in (404, 405) and "text" not in r.text


# --- abuse limits -------------------------------------------------------------------------------


def test_pending_quotes_per_address_and_expiry(tmp_path):
    app = make(tmp_path, PAID_REPORTS_MAX_PENDING="2", PAID_REPORTS_QUOTE_TTL="60")
    paid = app.state.paid
    now = [1000.0]
    paid.clock = lambda: now[0]
    with TestClient(app) as c:
        a = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "en"}).json()
        c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "kk"})
        r = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "ru"})
        assert r.status_code == 429 and r.json()["detail"] == "too_many_pending"
        assert paid.quote(SLUG, "ru", "198.51.100.7")["nonce"]  # another address has its own slots

        c.post("/api/paid-reports/simulate", json={"nonce": a["nonce"]})
        paid.run_once()  # a paid quote no longer counts as pending
        assert c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "ru"}).status_code == 200

        now[0] += 61  # the quotes expire
        assert status(c, paid_nonces(paid, "testclient")[-1]).json()["status"] == "expired"
        assert c.post("/api/paid-reports/simulate", json={"nonce": paid_nonces(paid, "testclient")[-1]}).status_code == 404
        for lang in ("en", "kk"):
            assert c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": lang}).status_code == 200


def paid_nonces(paid, client):
    return [n for n, q in paid.quotes.items() if q["client"] == client]


def test_quote_rate_limit(tmp_path):
    app = make(tmp_path, settings=Settings(db_path=":memory:", rate_limit=True), PAID_REPORTS_MAX_PENDING="100")
    with TestClient(app) as c:
        codes = [c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "en"}).status_code for _ in range(12)]
        assert codes[:10] == [200] * 10 and codes[-1] == 429


@pytest.fixture
def overpay(tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), Overpay)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Overpay.orders, Overpay.mode = {}, "echo"
    yield {"INFERENCE_BACKEND": "overpay", "OVERPAY_API_KEY": KEY,
           "OVERPAY_BASE_URL": f"http://127.0.0.1:{srv.server_port}", "OVERPAY_POLL_SECONDS": "0.05",
           "INFERENCE_TIMEOUT": "5"}
    srv.shutdown()
    srv.server_close()


def test_daily_spend_cap_stops_ordering_and_says_so(tmp_path, overpay):
    app = make(tmp_path, PAID_REPORTS_DAILY_CAP_CENTS="0.5", PAID_REPORTS_MAX_PENDING="9", **overpay)
    paid = app.state.paid
    with TestClient(app) as c:
        assert c.get("/api/paid-reports/offer").json()["paid_model"] is True
        # three languages: three different inputs (the same one twice would be reused, with no model call)
        qs = [c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": lang}).json() for lang in ("en", "ru", "kk")]
        for q in qs:
            c.post("/api/paid-reports/simulate", json={"nonce": q["nonce"]})
        paid.run_once()
        kinds = [e.kind for e in paid.run_once()]
        # 0.3986 cents per order: the first two are ordered (spent < cap before each), the third waits
        assert kinds.count("delivered") == 2 and kinds.count("held") == 1 and len(Overpay.orders) == 2
        views = [status(c, q["nonce"]).json() for q in qs]
        held = [v for v in views if v["status"] == "paid"]
        assert len(held) == 1 and held[0]["held"] == "daily_cap"
        delivered = [v for v in views if v["status"] == "delivered"]
        assert all(v["source"] == "model" and v["charged_cents"] == 0.3986 for v in delivered)
        o = c.get("/api/paid-reports/offer").json()
        assert o["cap_reached"] is True
        r = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "en"})
        assert r.status_code == 503 and r.json()["detail"] == "daily_cap_reached"
        b = c.get("/api/paid-reports/books").json()
        assert b["spent_today_cents"] == round(2 * 0.3986, 4) and b["cap_reached"] and b["daily_cap_cents"] == 0.5
        assert [e.kind for e in paid.run_once()] == []  # held stays quiet, no new order
        assert len(Overpay.orders) == 2
        for text in (json.dumps(views), json.dumps(b), paid.path.read_text(encoding="utf-8")):
            assert KEY not in text


def test_cli_serve_once_honours_the_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("PAID_REPORTS_FILE", str(tmp_path / "b.json"))
    chain = MockChain()
    backend = tpr.make_backend(chain, ":memory:")
    book = pr.empty_book()
    book["reports"]["SPENT00000"] = {"nonce": "SPENT00000", "campaign": SLUG, "lang": "en", "status": "delivered",
                                     "paid_zat": pr.PRICE_ZAT, "extra_zat": 0, "txids": [], "created_at": "",
                                     "delivered_at": pr._now(), "charged_cents": 1.0}
    pr.save_book(tmp_path / "b.json", book)
    q = pr.quote(SLUG, "en", demo_address("paid-report"))
    chain.add_tx("in", pr.PRICE_ZAT, q["memo"], mined=True)
    ai = tpr.inf.get_backend("none", {})
    ev = tpr.serve_once(backend, ai, tmp_path / "b.json", min_conf=1, cap_cents=0.5)
    assert [e.kind for e in ev] == ["paid", "held"]
    ev = tpr.serve_once(backend, ai, tmp_path / "b.json", min_conf=1, cap_cents=None)
    assert [e.kind for e in ev] == ["delivered"]
    monkeypatch.setenv("PAID_REPORTS_DAILY_CAP_CENTS", "2.5")
    assert tpr.daily_cap() == 2.5 and tpr.daily_cap(0) is None


# --- against the zecd watch-only backend (fake wallets): no simulate, a real payment with the memo ---------


def test_zecd_watch_only_flow(tmp_path):
    world = World()
    w = wallets(world)
    world.credit("donor", 100_000_000)
    shutil.copy(ROOT / "infra" / "fund.json", tmp_path / "fund.json")
    s = Settings(chain="zecd", db_path=":memory:", fund_file=str(tmp_path / "fund.json"), network="test",
                 rate_limit=False)
    app = make(tmp_path, chain=ZecdChain(w["watch"]), settings=s)
    paid = app.state.paid
    with TestClient(app) as c:
        o = c.get("/api/paid-reports/offer").json()
        assert o["enabled"] and o["demo"] is False
        q = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "kk"}).json()
        assert q["demo"] is False and world.addr_owner[q["address"]] == "fund"  # a fresh address of the watched wallet
        assert "getnewaddress" in w["watch"].calls
        assert c.post("/api/paid-reports/simulate", json={"nonce": q["nonce"]}).status_code == 404  # demo only
        send_with_memo(w["donor"], q["address"], q["amount_zat"], q["memo"])
        assert [e.kind for e in paid.run_once()] == ["waiting"]
        assert status(c, q["nonce"]).json()["status"] == "waiting"
        world.mine()
        app.state.backend.sync()
        assert [e.kind for e in paid.run_once()] == ["paid", "delivered"]
        v = status(c, q["nonce"]).json()
        assert v["status"] == "delivered" and v["demo"] is False and v["lang"] == "kk"
        assert paid.path.name == pr.BOOK_FILE


# --- hands-off: one `python -m api` delivers by itself ----------------------------------------------


def test_background_watcher_delivers_with_nobody_at_the_keyboard(tmp_path):
    e = {"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none",
         "PAID_REPORTS_INTERVAL": "0.05"}
    app = create_app(Settings(db_path=":memory:", rate_limit=False, sync_interval=0.2), paid_env=e)
    with TestClient(app) as c:
        q = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "en"}).json()
        c.post("/api/paid-reports/simulate", json={"nonce": q["nonce"]})
        seen, deadline = [], time.time() + 15
        while time.time() < deadline:
            st = status(c, q["nonce"]).json()["status"]
            if not seen or seen[-1] != st:
                seen.append(st)
            if st == "delivered":
                break
            time.sleep(0.02)
        assert seen[-1] == "delivered", seen
        assert app.state.paid.last_error is None
    assert app.state.paid.stopping is True  # the watcher stops with the server


# --- the page --------------------------------------------------------------------------------------


def _drive(tmp_path, payload, lang="en"):
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "ai_page_harness.js"), str(ROOT / "web"), str(f), lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


CAMPS = [{"campaign": {"slug": SLUG, "title_kk": "Ауыл", "title_ru": "Аул", "title_en": "Village school " + P,
                       "address": "x", "goal_zat": 1}, "raised_zat": 0, "spent_zat": 0, "balance_zat": 0,
          "pending_in_zat": 0, "donations": 0, "spends": 0, "in_amounts": [], "out_amounts": [], "proposals": 0,
          "proposals_open": 0}]
NONCE = "AB12CD34EF"
QUOTE = {"nonce": NONCE, "campaign": SLUG, "lang": "ru", "amount_zat": 100_000, "address": "utest1demo",
         "memo": f"AQ1 RPT {SLUG} ru {NONCE}", "uri": "zcash:utest1demo?amount=0.001&memo=QVEx", "demo": True,
         "expires_in_s": 3600, "min_conf": 1}
BOOKS = {"reports": 1, "delivered": 1, "revenue_zat": 100_000, "ai_cost_cents": 0.3986, "self_funding": "yes",
         "revenue_cents": 4.0, "demo": True, "daily_cap_cents": 50, "spent_today_cents": 0.3986}
DELIVERED = {"nonce": NONCE, "status": "delivered", "campaign": SLUG, "lang": "ru", "text": "Отчёт " + P,
             "source": "model", "backend": "overpay", "note": "guard passed " + P, "as_of_height": 3_100_000,
             "charged_cents": 0.3986, "demo": True, "confirmations": 1, "needs_confirmations": 1}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_page_demo_flow_waiting_paid_delivered(tmp_path):
    offer = {"enabled": True, "demo": True, "price_zat": 100_000, "cap_reached": False, "min_conf": 1}
    r = _drive(tmp_path, {
        "/api/meta": {"network": "testnet", "chain": "mock"}, "/api/paid-reports/offer": offer,
        "/api/campaigns": CAMPS, "/api/paid-reports/books": BOOKS, "/api/paid-reports/quote": QUOTE,
        "/api/paid-reports/simulate": {"ok": True, "demo": True},
        "/api/paid-reports/status": {"__seq": [
            {"nonce": NONCE, "status": "waiting", "confirmations": 0, "needs_confirmations": 1, "demo": True},
            {"nonce": NONCE, "status": "paid", "confirmations": 1, "needs_confirmations": 1, "demo": True},
            DELIVERED]},
        "__steps": ["submit", "simulate", "poll", "poll"],
    })
    page = "\n".join(r["html"])
    assert "Buy an AI report" in page and 'id="ai-camp"' in page and "Price: 0.001 ZEC" in page
    assert "DEMO DATA" in page and "Simulate payment (demo)" in page
    assert f'data-qr="{QUOTE["uri"].replace("&", "&amp;")}"' in page and QUOTE["memo"] in page and NONCE in page
    seq = [t.split(" (")[0].split(":")[0] for t in r["texts"] if t]
    assert seq == ["Payment seen", "Paid and confirmed", "Paid and delivered. Your report is below."], seq
    assert "Checked against the audit" in page and "3,100,000" in page and "AI cost: 0.3986 US cents" in page
    assert "Reworded by a language model (overpay)" in page and 'lang="ru"' in page
    assert "<img src=x" not in page and "&lt;img src=x onerror=alert(1)&gt;" in page  # API strings are escaped
    assert r["polling"] is False  # stops once delivered
    # the nonce travels in POST bodies only, never in a URL
    assert all(NONCE not in s["url"] for s in r["sent"])
    assert any(s["url"] == "/api/paid-reports/status" and s["method"] == "POST" and NONCE in s["body"] for s in r["sent"])
    assert any(s["url"] == "/api/paid-reports/quote" and json.loads(s["body"]) == {"campaign": SLUG, "lang": "ru"}
               for s in r["sent"])


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_page_live_mode_has_no_simulate_and_books_have_no_nonce(tmp_path):
    offer = {"enabled": True, "demo": False, "price_zat": 100_000, "cap_reached": False}
    r = _drive(tmp_path, {
        "/api/meta": {"network": "testnet", "chain": "zecd"}, "/api/paid-reports/offer": offer,
        "/api/campaigns": CAMPS, "/api/paid-reports/books": dict(BOOKS, demo=False),
        "/api/paid-reports/quote": dict(QUOTE, demo=False),
        "/api/paid-reports/status": {"nonce": NONCE, "status": "quoted", "demo": False},
        "__steps": ["submit", "poll"],
    }, lang="kk")
    page = "\n".join(r["html"])
    assert "ЖИ есебін сатып алу" in page and "ДЕМО" not in page and "ai-sim" not in page
    books = [h.split('id="ai-books-h"', 1)[1].split("</section>", 1)[0] for h in r["html"] if "ai-books-h" in h]
    assert books and all(NONCE not in h for h in books)
    assert r["polling"] is True  # still waiting for the payment


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_page_says_when_off_or_over_the_cap(tmp_path):
    r = _drive(tmp_path, {"/api/meta": {}, "/api/paid-reports/offer": {"enabled": False, "why_off": "off"}}, lang="ru")
    assert "PAID_REPORTS=1" in "\n".join(r["html"])
    offer = {"enabled": True, "demo": False, "price_zat": 100_000, "cap_reached": True}
    r = _drive(tmp_path, {"/api/meta": {}, "/api/paid-reports/offer": offer, "/api/campaigns": CAMPS,
                          "/api/paid-reports/books": BOOKS})
    page = "\n".join(r["html"])
    assert "Today's AI budget is used up" in page and "disabled" in page
    r = _drive(tmp_path, {"/api/meta": {}, "/api/paid-reports/offer": dict(offer, cap_reached=False),
                          "/api/campaigns": CAMPS, "/api/paid-reports/books": BOOKS,
                          "/api/paid-reports/quote": {"__status": 429, "detail": "too_many_pending"},
                          "__steps": ["submit"]})
    assert "You already have unpaid quotes" in "\n".join(r["texts"])


def test_page_texts_and_accessibility():
    from tools.a11y_check import check_templates
    from tools.i18n_check import check_table, parse_web_i18n

    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    table = parse_web_i18n((ROOT / "web" / "i18n.js").read_text(encoding="utf-8"))
    used = {k for k in re.findall(r'\bt\("(ai_[a-z_0-9]+|nav_ai)"', app) if not k.endswith("_")}
    used |= {f"ai_lang_{x}" for x in pr.LANGS}
    for lang in pr.LANGS:
        assert not [k for k in used if not table[lang].get(k)], lang
    assert all(c.status == "PASS" for c in check_table("page", table)), [c for c in check_table("page", table)]
    ai = app[app.index("paid AI report (#/ai"):]
    ai = ai[:ai.index("// theme:")]
    assert all(c.status == "PASS" for c in check_templates(ai)[:2])  # labels and alt text
    assert 'role="status" aria-live="polite"' in ai and 'role="alert"' in ai
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert html.count('href="#/ai"') == 2  # header (hidden on narrow phones) and footer
