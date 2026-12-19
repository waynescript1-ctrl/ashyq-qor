"""Paid once: a paid order maps to one Overpay idempotency key, so a resend after a cut connection, the
next pass after a service restart, or the same call made again never pays a second time. The fact-guard
retry is a deliberate second call with its own key. Against a local fake of the order API that keeps
orders by Idempotency-Key as the header promises; no network, nothing paid."""

import json
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.models import LedgerTx  # noqa: E402

KEY = "op-test-SECRET-paid-once-31"
TXID = "ab" * 32
PAY_TXID = "cd" * 32
EN = ("Shelter: 4.17475678 ZEC raised, donations: 8, counted up to block 3150120. "
      "P1 approved (yes 1.95 ZEC, voters: 3; no 0.15 ZEC, voters: 1), the result is final. "
      f"Spend txid {TXID}.")
GOOD = ("The shelter got 4.17475678 ZEC from 8 donations, counted up to block 3150120. "
        "P1 was approved: yes 1.95 ZEC from 3 voters, no 0.15 ZEC from 1 voter; the result is final. "
        f"Transaction {TXID}.")
BAD = GOOD + " Also 999 ZEC."  # the guard refuses it: a number that is not in the text


class Fake(BaseHTTPRequestHandler):
    """POST /api/v1/orders keyed by Idempotency-Key (a known key returns its order, nothing new is
    charged); GET /api/v1/orders/{id}. ``drops``: how many accepted POSTs get no answer (the connection
    is cut after the order exists). ``answers``: the model's text per new order, in order."""

    orders: dict = {}   # id -> order
    by_key: dict = {}   # Idempotency-Key -> id
    posts: list = []
    drops = 0
    answers: list = []

    def _send(self, code, doc):
        out = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):  # noqa: N802
        json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        idem = self.headers.get("Idempotency-Key")
        Fake.posts.append(idem)
        if idem not in Fake.by_key:
            oid = f"ord{len(Fake.orders) + 1}"
            answer = Fake.answers.pop(0) if Fake.answers else GOOD
            Fake.orders[oid] = {"id": oid, "fulfillment_status": "delivered", "payment_status": "paid",
                                "authorized_cents": 5, "captured_cents": 0.4761, "released_cents": 4.5239,
                                "delivered_content": json.dumps({"description": answer, "charged_cents": 0.4761,
                                                                 "usage": {"prompt_tokens": 150,
                                                                           "completion_tokens": 90}})}
            Fake.by_key[idem] = oid
        if Fake.drops:
            Fake.drops -= 1
            self.close_connection = True  # accepted and paid, but the answer never reaches the caller
            return
        self._send(201, {"data": {"id": Fake.by_key[idem], "fulfillment_status": "processing"}})

    def do_GET(self):  # noqa: N802
        self._send(200, {"data": Fake.orders[self.path.rsplit("/", 1)[1]]})

    def log_message(self, *a):
        pass


def charged() -> float:
    total = 0.0
    for o in Fake.orders.values():
        total = inf.add_cents(total, o["captured_cents"])
    return total


@pytest.fixture
def env(tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Fake.orders, Fake.by_key, Fake.posts, Fake.drops, Fake.answers = {}, {}, [], 0, []
    yield {"INFERENCE_BACKEND": "overpay", "OVERPAY_API_KEY": KEY,
           "OVERPAY_BASE_URL": f"http://127.0.0.1:{srv.server_port}", "OVERPAY_POLL_SECONDS": "0.05",
           "INFERENCE_TIMEOUT": "5", "INFERENCE_DATA_DIR": str(tmp_path)}
    srv.shutdown()
    srv.server_close()


def test_key_is_derived_from_the_payment():
    k = inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first")
    assert k == inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first")  # the same order, the same key
    assert uuid.UUID(k).version == 8 and len(k) == 36  # shaped like the random UUID it replaces
    others = {inf.idempotency_key("main", PAY_TXID, "AB001112CD", "first"),
              inf.idempotency_key("test", TXID, "AB001112CD", "first"),
              inf.idempotency_key("test", PAY_TXID, "AB001112CE", "first"),
              inf.idempotency_key("test", PAY_TXID, "AB001112CD", "retry1")}
    assert k not in others and len(others) == 4
    assert PAY_TXID not in k and "AB001112CD" not in k
    assert inf.current_key() is None  # outside a paid order there is no derived key
    with inf.paid_order("test", PAY_TXID, "AB001112CD"):
        assert inf.current_key() == k
    assert inf.current_key() is None


def test_dropped_after_accept_the_resend_returns_the_same_order_charged_once(env):
    Fake.drops = 1
    with inf.paid_order("test", PAY_TXID, "AB001112CD"):
        r = inf.rephrase_result(EN, "en", env=env)
    want = inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first")
    assert r["source"] == "model" and r["text"] == GOOD
    assert Fake.posts == [want, want]  # sent twice, the same key both times
    assert list(Fake.orders) == ["ord1"] and charged() == 0.4761  # one order, paid once
    assert r["charge"]["order_id"] == "ord1" and r["attempts"][0]["idempotency_key"] == want


def test_the_same_paid_call_made_again_is_the_same_order(env):
    for _ in range(3):  # a crash before the book was saved: the next pass asks again
        with inf.paid_order("test", PAY_TXID, "AB001112CD"):
            assert inf.rephrase_result(EN, "en", env=env)["charge"]["order_id"] == "ord1"
    assert len(set(Fake.posts)) == 1 and len(Fake.orders) == 1 and charged() == 0.4761


def test_the_fact_guard_retry_is_a_separate_key(env):
    Fake.answers = [BAD, GOOD]
    with inf.paid_order("test", PAY_TXID, "AB001112CD"):
        r = inf.rephrase_result(EN, "en", env=env)
    first, retry = (inf.idempotency_key("test", PAY_TXID, "AB001112CD", k) for k in ("first", "retry1"))
    assert r["source"] == "model_retry" and Fake.posts == [first, retry]
    assert [a["idempotency_key"] for a in r["attempts"]] == [first, retry]
    assert len(Fake.orders) == 2 and r["charge"]["charged_cents"] == charged() == 0.9522  # both calls are paid


def test_a_failed_call_still_records_its_key(env):
    env = env | {"OVERPAY_BASE_URL": "http://127.0.0.1:9", "INFERENCE_TIMEOUT": "1"}  # nothing listens there
    with inf.paid_order("test", PAY_TXID, "AB001112CD"):
        r = inf.rephrase_result(EN, "en", env=env)
    assert r["source"] == "template"
    assert r["attempts"][0]["idempotency_key"] == inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first")


def test_outside_a_paid_order_the_resend_still_keeps_one_key(env):
    Fake.drops = 1
    r = inf.rephrase_result(EN, "en", env=env)
    assert r["source"] == "model" and len(Fake.posts) == 2 and Fake.posts[0] == Fake.posts[1]
    assert len(Fake.orders) == 1


def _paid_tx(memo):
    return LedgerTx(txid=PAY_TXID, campaign_slug=None, direction="in", amount_zat=pr.PRICE_ZAT, memo_raw=memo,
                    donor_code=None, note="", block_height=100, confirmations=3, seen_at="2026-12-19T10:00:00Z")


def test_a_restart_mid_order_does_not_pay_twice(env, tmp_path):
    """The service orders, then stops before it saves the book: on disk the report is still "paid".
    The next start reads the same book and orders again with the same key: the same order, paid once."""
    memo = pr.report_memo("auyl-mektep", "en", "AB001112CD")
    path = tmp_path / "paid_reports.json"
    ai = inf.get_backend("overpay", env)

    def make(slug, lang):
        return inf.rephrase_result(EN, lang, ai, env=env)

    book = pr.empty_book()
    pr.process(book, [_paid_tx(memo)], campaigns={"auyl-mektep"}, make_report=make, network="test",
               can_order=lambda: False)  # read and paid, not yet ordered
    pr.save_book(path, book)
    assert book["reports"]["AB001112CD"]["status"] == "paid" and not Fake.orders

    crashed = pr.load_book(path)  # this run orders, then the process dies: its book is never saved
    ev = pr.process(crashed, [], campaigns={"auyl-mektep"}, make_report=make, network="test")
    assert [e.kind for e in ev] == ["delivered"] and len(Fake.orders) == 1

    again = pr.load_book(path)  # the restart
    assert again["reports"]["AB001112CD"]["status"] == "paid"
    ev = pr.process(again, [_paid_tx(memo)], campaigns={"auyl-mektep"}, make_report=make, network="test")
    assert [e.kind for e in ev] == ["delivered"]
    assert len(Fake.orders) == 1 and charged() == 0.4761 and len(set(Fake.posts)) == 1  # paid once
    row = again["reports"]["AB001112CD"]
    want = inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first")
    assert row["order_id"] == "ord1" and row["attempts"][0]["idempotency_key"] == want  # the key is in the book
    pr.save_book(path, again)
    assert want in path.read_text(encoding="utf-8") and KEY not in path.read_text(encoding="utf-8")
