"""HTTP 402 Payment Required (docs/OVERPAY.md#http-402-payment-required): POST /api/reports and
GET /api/reports/new answer 402 with what to pay; GET /api/reports/<nonce> answers 402 while unpaid, 202 once
the payment is seen, 200 with the report, 409 on a conflict, 404 for anything never quoted. A server that sells
nothing answers a labelled sample that cannot be paid."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from api.paidreports import SAMPLE, report_resource  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.zip321 import parse_uri  # noqa: E402

SLUG = "auyl-mektep"
EVIL = "<img src=x onerror=alert(1)>"


def make(tmp_path, settings=None, **env):
    e = {"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none"} | env
    s = settings or Settings(db_path=":memory:", rate_limit=False)
    return create_app(s, run_sync_loop=False, paid_env=e)


def test_post_answers_402_with_the_payment_info(tmp_path):
    app = make(tmp_path)
    with TestClient(app) as c:
        r = c.post("/api/reports", json={"campaign": SLUG, "lang": "ru"})
        assert r.status_code == 402
        b = r.json()
        n = b["nonce"]
        assert r.headers["location"] == f"/api/reports/{n}" and r.headers["cache-control"] == "no-store"
        assert b["amount_zat"] == pr.PRICE_ZAT and b["amount_zec"] == "0.001"
        assert b["memo"] == f"AQ1 RPT {SLUG} ru {n}" and b["status"] == "quoted" and b["payable"] is True
        assert b["zip321"] == b["uri"] and b["zip321"].startswith("zcash:") and "amount=0.001" in b["zip321"]
        assert b["expires_at"].endswith("Z") and 0 < b["expires_in_s"] <= 3600 and b["demo"] is True
        assert b["sample"] is False and b["address"] and b["poll"] == f"/api/reports/{n}"
        # the GET form gives the same shape, and a brief carries its proposal
        g = c.get(f"/api/reports/new?campaign={SLUG}&lang=en")
        assert g.status_code == 402 and g.json()["memo"].startswith(f"AQ1 RPT {SLUG} en ") and "location" not in g.headers


def test_zip321_link_carries_the_amount_memo_and_address(tmp_path):
    with TestClient(make(tmp_path)) as c:
        b = c.post("/api/reports", json={"campaign": SLUG, "lang": "kk"}).json()
    (p,) = parse_uri(b["zip321"], validate_addresses=False)
    assert p.address == b["address"] and p.amount_zat == pr.PRICE_ZAT and p.memo.decode() == b["memo"]


def test_unpaid_then_seen_then_delivered(tmp_path):
    app = make(tmp_path)
    paid = app.state.paid
    with TestClient(app) as c:
        n = c.post("/api/reports", json={"campaign": SLUG, "lang": "en"}).json()["nonce"]
        r = c.get(f"/api/reports/{n}")
        assert r.status_code == 402 and r.json()["memo"] == f"AQ1 RPT {SLUG} en {n}" and r.json()["status"] == "quoted"
        c.post("/api/paid-reports/simulate", json={"nonce": n})
        paid.run_once()  # in the mempool: seen, not yet confirmed
        r = c.get(f"/api/reports/{n}")
        assert r.status_code == 202 and r.json()["status"] == "waiting" and r.headers["retry-after"] == "15"
        paid.run_once()
        r = c.get(f"/api/reports/{n.lower()}")
        assert r.status_code == 200 and r.json()["status"] == "delivered" and r.json()["text"]
        assert "txids" not in r.json() and "address" not in r.json()


def test_expired_quote_still_402_with_its_expiry(tmp_path):
    app = make(tmp_path, PAID_REPORTS_QUOTE_TTL="60")
    now = [1000.0]
    app.state.paid.clock = lambda: now[0]
    with TestClient(app) as c:
        n = c.post("/api/reports", json={"campaign": SLUG, "lang": "en"}).json()["nonce"]
        now[0] += 61
        r = c.get(f"/api/reports/{n}")
        assert r.status_code == 402 and r.json()["status"] == "expired" and r.json()["expires_in_s"] == 0


def test_underpaid_asks_for_the_rest_and_conflicts_are_409():
    n = "4YE739S9HN"
    row = {"nonce": n, "campaign": SLUG, "lang": "ru", "status": "underpaid", "paid_zat": 40_000, "extra_zat": 0,
           "txids": ["aa" * 32], "created_at": "2026-12-19T07:41:51+00:00"}
    book = pr.empty_book() | {"reports": {n: row}}
    code, body, _ = report_resource(book, n, now=0)
    assert code == 402 and body["amount_zat"] == 60_000 and body["memo"] == f"AQ1 RPT {SLUG} ru {n}"
    assert body["address"] is None and body["zip321"] is None  # no quote in memory: the memo still pays
    book["payments"]["bb" * 32] = {"nonce": n, "campaign": "other", "lang": "ru", "status": "conflict"}
    assert report_resource(book, n, now=0)[0] == 409
    # quoted for one product, paid first for another
    quote = {"campaign": SLUG, "lang": "en", "kind": "report", "proposal": None, "expires": 10, "amount_zat": 1,
             "memo": "x", "address": "y"}
    code, body, _ = report_resource(pr.empty_book() | {"reports": {n: dict(row, status="delivered")}}, n, quote, now=0)
    assert code == 409 and body["status"] == "conflict" and "text" not in body
    # delivered stays 200 even if someone paid the nonce again for something else
    book = pr.empty_book() | {"reports": {n: dict(row, status="delivered", text="t")}}
    book["payments"]["cc" * 32] = {"nonce": n, "status": "conflict"}
    code, body, _ = report_resource(book, n, now=0)
    assert code == 200 and body["conflicting_payments"] == 1
    for st in ("unknown_campaign", "unknown_proposal"):
        assert report_resource(pr.empty_book() | {"reports": {n: dict(row, status=st)}}, n, now=0)[0] == 409
    assert report_resource(pr.empty_book(), n, now=0) is None


def test_idempotency_key_returns_the_same_quote(tmp_path):
    app = make(tmp_path, PAID_REPORTS_MAX_PENDING="1")
    with TestClient(app) as c:
        h = {"Idempotency-Key": "order-7f3a"}
        a = c.post("/api/reports", json={"campaign": SLUG, "lang": "ru"}, headers=h)
        b = c.post("/api/reports", json={"campaign": SLUG, "lang": "ru"}, headers=h)
        assert a.status_code == b.status_code == 402 and a.json()["nonce"] == b.json()["nonce"]
        assert len(app.state.paid.quotes) == 1  # no second nonce, no second slot (the limit is 1)
        r = c.post("/api/reports", json={"campaign": SLUG, "lang": "en"}, headers=h)
        assert r.status_code == 409 and r.json()["detail"] == "idempotency_key_reused"
        r = c.post("/api/reports", json={"campaign": SLUG, "lang": "ru"}, headers={"Idempotency-Key": EVIL})
        assert r.status_code == 422 and EVIL not in r.text
        r = c.post("/api/reports", json={"campaign": SLUG, "lang": "ru"})  # no key: a new quote, over the limit
        assert r.status_code == 429 and r.json()["detail"] == "too_many_pending"


def test_hostile_input_is_refused_without_echo(tmp_path):
    with TestClient(make(tmp_path)) as c:
        for body in ({"campaign": EVIL, "lang": "ru"}, {"campaign": "no-such", "lang": "ru"},
                     {"campaign": SLUG, "lang": "de"}, {"campaign": SLUG, "lang": "ru", "x": 1},
                     {"campaign": SLUG, "lang": "ru", "proposal": "1"}, {"campaign": SLUG, "lang": "ru", "proposal": 0},
                     {"campaign": "a" * 65, "lang": "ru"}, {"campaign": 5}):
            r = c.post("/api/reports", json=body)
            assert r.status_code in (404, 422) and EVIL not in r.text and "nonce" not in r.json(), body
        r = c.post("/api/reports", content=b"{not json", headers={"content-type": "application/json"})
        assert r.status_code == 422
        assert c.post("/api/reports", json={"campaign": SLUG, "lang": "ru", "proposal": 999}).status_code == 404
        for path in (f"/api/reports/new?campaign={EVIL}", "/api/reports/new?campaign=auyl-mektep&lang=xx",
                     "/api/reports/new", "/api/reports/new?campaign=auyl-mektep&proposal=-1"):
            r = c.get(path)
            assert r.status_code in (404, 422) and EVIL not in r.text, path
        for n in ("ZZZZZZZZZZ", "NOT-A-NONCE", "%3Cimg%3E", "A" * 16):
            assert c.get(f"/api/reports/{n}").status_code == 404
        assert c.get("/api/reports/" + "A" * 17).status_code == 422


def test_quote_creation_is_rate_limited(tmp_path):
    app = make(tmp_path, settings=Settings(db_path=":memory:", rate_limit=True), PAID_REPORTS_MAX_PENDING="100")
    with TestClient(app) as c:
        codes = [c.post("/api/reports", json={"campaign": SLUG, "lang": "en"}).status_code for _ in range(11)]
        codes += [c.get(f"/api/reports/new?campaign={SLUG}").status_code]
    assert codes[:10] == [402] * 10 and codes[-2:] == [429, 429]


def test_daily_cap_refuses_new_quotes(tmp_path):
    app = make(tmp_path)
    app.state.paid.cap_reached = lambda book=None: True
    with TestClient(app) as c:
        r = c.post("/api/reports", json={"campaign": SLUG, "lang": "en"})
    assert r.status_code == 503 and r.json()["detail"] == "daily_cap_reached"


def test_a_server_that_sells_nothing_answers_a_labelled_sample(tmp_path):
    for s in (Settings(db_path=":memory:", rate_limit=False),
              Settings(db_path=":memory:", rate_limit=False, public_demo=True),
              Settings(db_path=":memory:", rate_limit=False, chain="replay")):
        app = create_app(s, run_sync_loop=False, paid_env={"INFERENCE_DATA_DIR": str(tmp_path)})
        slug = "baspana-almaty" if s.chain == "replay" else SLUG
        with TestClient(app) as c:
            for r in (c.post("/api/reports", json={"campaign": slug, "lang": "ru"}),
                      c.get(f"/api/reports/new?campaign={slug}&lang=ru")):
                assert r.status_code == 402, s
                b = r.json()
                assert b == SAMPLE and b["sample"] is True and b["payable"] is False
                assert b["nonce"] is None and b["address"] is None and b["zip321"] is None and "SAMPLE" in b["note"]
            assert c.post("/api/reports", json={"campaign": "no-such", "lang": "ru"}).status_code == 404


def test_no_secret_or_client_address_in_any_answer(tmp_path):
    app = make(tmp_path, OVERPAY_API_KEY="sk-test-secret-value")
    with TestClient(app) as c:
        b = c.post("/api/reports", json={"campaign": SLUG, "lang": "en"}, headers={"x-forwarded-for": "203.0.113.9"})
        g = c.get(f"/api/reports/{b.json()['nonce']}")
    for r in (b, g):
        text = r.text
        for bad in ("sk-test-secret-value", "testclient", "203.0.113.9", "uview", "secret-extended", "client"):
            assert bad not in text, bad
        assert "client" not in json.loads(text)
