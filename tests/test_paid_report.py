"""Paid AI report end to end on the MockChain with a stubbed Overpay order API (no network, nothing paid):
quote -> payment with the memo -> confirmation -> Overpay order -> fact guard -> report by nonce -> books.
The live path (zecd watch-only wallet + real Overpay) needs the wallets running: docs/OVERPAY.md."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.chain_mock import MockChain, demo_address  # noqa: E402
from core.memo import parse_memo  # noqa: E402
from tools import paidreport as tpr  # noqa: E402

KEY = "op-test-SECRET-never-printed-77"
SLUG = "auyl-mektep"
ADDR = demo_address("paid-report")


# --- memo ---------------------------------------------------------------------------------


def test_memo_round_trip_and_tolerance():
    q = pr.quote(SLUG, "ru", ADDR, nonce="ab0o1il2cd")
    assert q["memo"] == f"AQ1 RPT {SLUG} ru AB001112CD" and q["amount_zat"] == pr.PRICE_ZAT == 100_000
    assert q["uri"].startswith(f"zcash:{ADDR}?amount=0.001&memo=")
    assert pr.parse_report_memo(q["memo"]) == (SLUG, "ru", "AB001112CD")
    assert pr.parse_report_memo(f"  aq1  rpt {SLUG.upper()} RU ab001112cd\x00\x00") == (SLUG, "ru", "AB001112CD")
    assert pr.parse_report_memo(q["memo"].encode()) == (SLUG, "ru", "AB001112CD")


@pytest.mark.parametrize("memo", [
    "", None, b"\xf6", "AQ1|auyl-mektep|RPT|ru|AB001112CD", f"AQ1 RPT {SLUG} de AB001112CD",
    f"AQ1 RPT {SLUG} ru AB0011", f"AQ1 RPT {SLUG} ru AB0011U2CD", "AQ1 RPT -bad- ru AB0011U2CD",
    f"AQ1 RPT {SLUG} ru АВ0011120D",  # Cyrillic look-alikes
    f"AQ1 RPT {SLUG} ru AB001112CD extra",
])
def test_bad_memos_are_not_report_payments(memo):
    assert pr.parse_report_memo(memo) is None


def test_report_payment_is_never_a_donation_or_vote():
    p = parse_memo(pr.report_memo(SLUG, "en", "AB001112CD"))
    assert p.kind == "foreign" and p.campaign_slug is None and p.donor_code is None


# --- a stubbed Overpay (POST /api/v1/orders, GET /api/v1/orders/{id}) ---------------------------


class Overpay(BaseHTTPRequestHandler):
    orders: dict = {}
    mode = "echo"

    def _send(self, code, doc):
        out = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.headers["Authorization"] == "Bearer " + KEY
        oid = f"ord{len(Overpay.orders) + 1}"
        text = json.loads(body["buyer_note"])["prompt"].split("\n\n", 1)[1]
        answer = "In plain words: " + text if Overpay.mode == "echo" else text + " Also 999 ZEC."
        Overpay.orders[oid] = {"id": oid, "fulfillment_status": "delivered", "payment_status": "paid",
                               "authorized_cents": body["authorization_cents"], "captured_cents": 0.3986,
                               "released_cents": 4.6014, "settled_amount_cents": 0.3986,
                               "delivered_content": json.dumps({"description": answer, "charged_cents": 0.3986,
                                                                "usage": {"prompt_tokens": 300,
                                                                          "completion_tokens": 200}})}
        self._send(201, {"data": {"id": oid, "fulfillment_status": "processing"}, "payment": {"status": "fully_paid"}})

    def do_GET(self):  # noqa: N802
        self._send(200, {"data": Overpay.orders[self.path.rsplit("/", 1)[1]]})

    def log_message(self, *a):
        pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Overpay)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Overpay.orders, Overpay.mode = {}, "echo"
    env = {"OVERPAY_API_KEY": KEY, "OVERPAY_BASE_URL": f"http://127.0.0.1:{srv.server_port}",
           "OVERPAY_POLL_SECONDS": "0.05", "INFERENCE_TIMEOUT": "5", "INFERENCE_DATA_DIR": str(tmp_path)}
    book = tmp_path / "paid_reports.json"
    monkeypatch.setenv("PAID_REPORTS_FILE", str(book))
    chain = MockChain()
    backend = tpr.make_backend(chain, ":memory:")
    ai = inf.get_backend("overpay", env)

    def run():
        return [(e.kind, e.nonce) for e in tpr.serve_once(backend, ai, book, min_conf=1, env=env)]

    yield chain, run, book
    srv.shutdown()
    srv.server_close()


def test_end_to_end_paid_report(world, capsys):
    chain, run, book = world
    raised_before = tpr.make_backend(MockChain(), ":memory:").summary(SLUG)["raised_zat"]
    q = pr.quote(SLUG, "en", chain.campaigns[1].address)
    n = q["nonce"]
    app = create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False, chain=MockChain())
    with TestClient(app) as c:
        assert c.get(f"/api/reports/{n}").status_code == 404  # unpaid: the same 404 as unknown
        chain.add_tx("in", q["amount_zat"], q["memo"])  # in the mempool
        assert run() == [("waiting", n)] and Overpay.orders == {}  # nothing is ordered before a confirmation
        assert c.get(f"/api/reports/{n}").json()["status"] == "waiting"
        chain.mine()
        assert run() == [("paid", n), ("delivered", n)] and len(Overpay.orders) == 1
        v = c.get(f"/api/reports/{n.lower()}").json()
        assert v["status"] == "delivered" and v["source"] == "model" and v["text"].startswith("In plain words: ")
        assert v["charged_cents"] == 0.3986 and v["paid_zat"] == 100_000 and "txids" not in v
        assert "2,1" in v["text"] or "2.1" in v["text"]  # the audit's numbers, checked by the guard
        assert c.get("/api/reports/NOTANONCE!").status_code in (404, 422)
        assert c.get("/api/reports/ZZZZZZZZZZ").status_code == 404

    assert run() == [] and len(Overpay.orders) == 1  # a rescan replays the same txid: read once, no new order
    chain.add_tx("in", q["amount_zat"], q["memo"], mined=True)  # the same memo paid again
    assert run() == [("duplicate", n)] and len(Overpay.orders) == 1
    chain.add_tx("in", q["amount_zat"], pr.report_memo(SLUG, "ru", n), mined=True)  # same nonce, other report
    assert run() == [("conflict", n)] and len(Overpay.orders) == 1

    # underpaid, then topped up with the same memo
    u = pr.quote(SLUG, "kk", ADDR, nonce="PART1A1000")
    chain.add_tx("in", 60_000, u["memo"], mined=True)
    assert run() == [("underpaid", u["nonce"])] and len(Overpay.orders) == 1
    assert pr.public_view(pr.load_book(book), u["nonce"])["missing_zat"] == 40_000
    chain.add_tx("in", 40_000, u["memo"], mined=True)
    assert run() == [("paid", u["nonce"]), ("delivered", u["nonce"])] and len(Overpay.orders) == 2

    # a campaign that does not exist: kept, nothing ordered
    x = pr.quote("no-such-fund", "en", ADDR)
    chain.add_tx("in", pr.PRICE_ZAT, x["memo"], mined=True)
    assert run() == [("unknown_campaign", x["nonce"])] and len(Overpay.orders) == 2

    # the model adds a number: the guard rejects it, the template is published, the call is still paid for
    Overpay.mode = "lie"
    r = pr.quote(SLUG, "ru", ADDR)  # ru: an en report of the same data would be reused (no model call)
    chain.add_tx("in", pr.PRICE_ZAT, r["memo"], mined=True)
    assert run() == [("paid", r["nonce"]), ("delivered", r["nonce"])]
    v = pr.public_view(pr.load_book(book), r["nonce"])
    assert v["source"] == "template" and "999" not in v["text"] and "rejected by the guard" in v["note"]

    # report payments never count as donations of the campaign
    assert tpr.make_backend(chain, ":memory:").summary(SLUG)["raised_zat"] == raised_before

    b = pr.books(pr.load_book(book), usd_per_zec=40.0)
    assert b["reports"] == 4 and b["delivered"] == 3 and b["ai_cost_cents"] == round(4 * 0.3986, 4)  # the lie was retried once
    assert b["revenue_zat"] == 6 * pr.PRICE_ZAT  # every ZEC received, duplicates and the stray one included
    assert b["revenue_cents"] == 24.0 and b["self_funding"] == "yes"
    assert pr.books(pr.load_book(book), usd_per_zec=0.001)["self_funding"] == "no"
    assert pr.books(pr.load_book(book))["self_funding"] == "unknown"

    assert tpr.main(["books", "--usd-per-zec", "40"]) == 0
    out = capsys.readouterr().out
    assert "self-funding: yes" in out and "AI cost: 1.5944 US cents" in out and "credits" in out
    assert "model 2, model after one retry 0, template 1; model share 67%" in out
    assert tpr.main(["show", n]) == 0 and "In plain words" in capsys.readouterr().out
    assert tpr.main(["show", "ZZZZZZZZZZ"]) == 1
    usage = json.loads((book.parent / inf.USAGE_FILE).read_text(encoding="utf-8"))["months"]
    assert next(iter(usage.values()))["overpay"]["charged_cents"] == round(4 * 0.3986, 4)
    for text in (book.read_text(encoding="utf-8"), out):
        assert KEY not in text


def test_a_failed_build_is_retried_not_lost(tmp_path):
    chain = MockChain()
    q = pr.quote(SLUG, "en", ADDR)
    chain.add_tx("in", pr.PRICE_ZAT, q["memo"], mined=True)
    book, calls = pr.empty_book(), []

    def broken(slug, lang):
        calls.append(slug)
        raise OSError("disk")

    ev = pr.process(book, chain.list_transactions(), campaigns={SLUG}, make_report=broken)
    assert [e.kind for e in ev] == ["paid", "error"] and book["reports"][q["nonce"]]["status"] == "paid"
    ev = pr.process(book, chain.list_transactions(), campaigns={SLUG},
                    make_report=lambda s, lang: {"text": "t", "source": "template"})
    assert [e.kind for e in ev] == ["delivered"] and len(calls) == 1


def test_book_file_survives_garbage(tmp_path):
    p = tmp_path / "b.json"
    p.write_text("{not json", encoding="utf-8")
    assert pr.load_book(p)["reports"] == {}
    pr.save_book(p, pr.empty_book())
    assert pr.load_book(p)["price_zat"] == pr.PRICE_ZAT


def test_cli_demo_runs_offline(capsys, monkeypatch):
    monkeypatch.delenv("INFERENCE_BACKEND", raising=False)
    assert tpr.main(["demo", SLUG, "--lang", "ru"]) == 0
    out = capsys.readouterr().out
    assert "DEMO DATA" in out and "delivered" in out and "duplicate" in out
