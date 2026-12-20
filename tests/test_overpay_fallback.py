"""Overpay model fallback: when an order is rejected with ``rejection.reason_code`` "upstream_unavailable"
(the model's provider could not serve it, nothing charged), the next model of the chain is ordered with
its own idempotency key; the first delivered answer is used, and every rejection is kept in the result,
the usage counter and the order book. If every model is rejected, the template text is kept with an
honest note. Against a local fake of the order API; no network, nothing paid."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.models import LedgerTx  # noqa: E402
from tools import paidreport as tp  # noqa: E402

KEY = "op-test-SECRET-fallback-77"
TXID = "ab" * 32
PAY_TXID = "cd" * 32
EN = ("Shelter: 4.17475678 ZEC raised, donations: 8, counted up to block 3150120. "
      "P1 approved (yes 1.95 ZEC, voters: 3; no 0.15 ZEC, voters: 1), the result is final. "
      f"Spend txid {TXID}.")
GOOD = ("The shelter got 4.17475678 ZEC from 8 donations, counted up to block 3150120. "
        "P1 was approved: yes 1.95 ZEC from 3 voters, no 0.15 ZEC from 1 voter; the result is final. "
        f"Transaction {TXID}.")
UPSTREAM = "upstream_unavailable"


class Fake(BaseHTTPRequestHandler):
    """POST /api/v1/orders keyed by Idempotency-Key. ``reject``: model -> reason code for the orders of
    that model (rejected, nothing captured, as the live service answered on 2026-12-20)."""

    orders: dict = {}
    by_key: dict = {}
    posts: list = []
    reject: dict = {}

    def _send(self, code, doc):
        out = json.dumps(doc).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = json.loads(body["buyer_note"])["model"]
        idem = self.headers.get("Idempotency-Key")
        Fake.posts.append((model, idem))
        if idem not in Fake.by_key:
            oid = f"ord{len(Fake.orders) + 1}"
            code = Fake.reject.get(model)
            if code:
                o = {"id": oid, "fulfillment_status": "rejected", "payment_status": "released",
                     "authorized_cents": 5, "captured_cents": 0, "released_cents": 5,
                     "rejection": {"reason_code": code, "message": f"The model provider could not serve this "
                                   f"request on {model}. Nothing was charged. Echo: {KEY}"}}
            else:
                o = {"id": oid, "fulfillment_status": "delivered", "payment_status": "paid", "authorized_cents": 5,
                     "captured_cents": 0.4761, "released_cents": 4.5239,
                     "delivered_content": json.dumps({"description": GOOD, "charged_cents": 0.4761, "model": model,
                                                      "usage": {"prompt_tokens": 150, "completion_tokens": 90}})}
            Fake.orders[oid] = o
            Fake.by_key[idem] = oid
        self._send(201, {"data": {"id": Fake.by_key[idem], "fulfillment_status": "processing"}})

    def do_GET(self):  # noqa: N802
        self._send(200, {"data": Fake.orders[self.path.rsplit("/", 1)[1]]})

    def log_message(self, *a):
        pass


@pytest.fixture
def env(tmp_path):
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Fake.orders, Fake.by_key, Fake.posts, Fake.reject = {}, {}, [], {}
    yield {"INFERENCE_BACKEND": "overpay", "OVERPAY_API_KEY": KEY,
           "OVERPAY_BASE_URL": f"http://127.0.0.1:{srv.server_port}", "OVERPAY_POLL_SECONDS": "0.05",
           "INFERENCE_TIMEOUT": "5", "INFERENCE_DATA_DIR": str(tmp_path)}
    srv.shutdown()
    srv.server_close()


def test_the_default_chain_and_overrides():
    assert inf.overpay_models({}) == list(inf.OVERPAY_MODELS)
    assert inf.overpay_models({})[0] == inf.OVERPAY_MODEL == "openai/gpt-5-mini"
    assert inf.overpay_models({"OVERPAY_MODEL": "deepseek/deepseek-chat"})[0] == "deepseek/deepseek-chat"
    assert len(inf.overpay_models({"OVERPAY_MODEL": "deepseek/deepseek-chat"})) == 5  # no duplicate
    assert inf.overpay_models({"OVERPAY_MODELS": "~google/gemini-flash-latest"}) == ["~google/gemini-flash-latest"]
    assert inf.overpay_models({"OVERPAY_MODELS": "a/b, c/d ,bad model,a/b"}) == ["a/b", "c/d"]


def test_upstream_unavailable_moves_to_the_next_model(env, tmp_path):
    Fake.reject = {"openai/gpt-5-mini": UPSTREAM}
    with inf.paid_order("test", PAY_TXID, "AB001112CD"):
        r = inf.rephrase_result(EN, "en", env=env)
    assert r["source"] == "model" and r["text"] == GOOD
    assert [m for m, _ in Fake.posts] == ["openai/gpt-5-mini", "anthropic/claude-haiku-4.5"]
    first, second = (k for _, k in Fake.posts)
    assert first == inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first")  # the key earlier orders used
    assert second == inf.idempotency_key("test", PAY_TXID, "AB001112CD", "first@anthropic/claude-haiku-4.5")
    a = r["attempts"][0]
    assert a["model"] == "anthropic/claude-haiku-4.5" and a["idempotency_key"] == second
    assert a["rejections"] == [{"model": "openai/gpt-5-mini", "reason_code": UPSTREAM, "order_id": "ord1",
                                "idempotency_key": first, "charged_cents": 0.0}]
    assert r["charge"]["charged_cents"] == 0.4761  # only the delivered order is paid
    assert "model anthropic/claude-haiku-4.5 after 1 rejected (upstream_unavailable, 0 cents)" in r["note"]
    m = next(iter(inf.load_usage(tmp_path / inf.USAGE_FILE)["months"].values()))["overpay"]
    assert m["provider_rejected"] == 1 and m["models"] == {"anthropic/claude-haiku-4.5": 1}
    assert KEY not in json.dumps(r) and "Echo" not in json.dumps(r)  # the provider's message is not kept


def test_every_model_rejected_keeps_the_template_with_an_honest_note(env):
    Fake.reject = {m: UPSTREAM for m in inf.OVERPAY_MODELS}
    with inf.paid_order("test", PAY_TXID, "AB001112CD"):
        r = inf.rephrase_result(EN, "en", env=env)
    assert r["source"] == "template" and r["text"] == EN
    assert "Overpay rejected: upstream_unavailable on 5 models, 0 cents charged" in r["note"]
    assert [m for m, _ in Fake.posts] == list(inf.OVERPAY_MODELS)
    assert len({k for _, k in Fake.posts}) == 5  # one order and one key per model
    rej = r["attempts"][0]["rejections"]
    assert [x["model"] for x in rej] == list(inf.OVERPAY_MODELS) and r["charge"]["charged_cents"] == 0


def test_another_rejection_code_does_not_try_other_models(env):
    Fake.reject = {"openai/gpt-5-mini": "content_policy"}
    r = inf.rephrase_result(EN, "en", env=env)
    assert r["source"] == "template" and len(Fake.posts) == 1
    assert "order rejected: content_policy" in r["note"]


def test_the_same_paid_order_again_reuses_every_key(env):
    """A restart after the fallback: the same keys, so the rejected and the delivered orders are not made
    again (one delivered order, paid once)."""
    Fake.reject = {"openai/gpt-5-mini": UPSTREAM}
    for _ in range(2):
        with inf.paid_order("test", PAY_TXID, "AB001112CD"):
            assert inf.rephrase_result(EN, "en", env=env)["source"] == "model"
    assert len(Fake.orders) == 2 and len({k for _, k in Fake.posts}) == 2


def test_the_book_keeps_the_model_and_the_rejections(env, tmp_path):
    Fake.reject = {"openai/gpt-5-mini": UPSTREAM, "anthropic/claude-haiku-4.5": UPSTREAM}
    ai = inf.get_backend("overpay", env)
    memo = pr.report_memo("auyl-mektep", "en", "AB001112CD")
    tx = LedgerTx(txid=PAY_TXID, campaign_slug=None, direction="in", amount_zat=pr.PRICE_ZAT, memo_raw=memo,
                  donor_code=None, note="", block_height=100, confirmations=3, seen_at="2026-12-20T03:00:00Z")
    book = pr.empty_book()
    pr.process(book, [tx], campaigns={"auyl-mektep"}, network="test",
               make_report=lambda slug, lang: inf.rephrase_result(EN, lang, ai, env=env))
    row = book["reports"]["AB001112CD"]
    assert row["status"] == "delivered" and row["source"] == "model"
    call = row["attempts"][0]
    assert call["model"] == "deepseek/deepseek-chat" and len(call["rejections"]) == 2
    path = tmp_path / "book.json"
    pr.save_book(path, book)
    assert KEY not in path.read_text(encoding="utf-8")
    pub = tp.public_orders(book)[0]["attempts"][0]
    assert pub["model"] == "deepseek/deepseek-chat"
    assert pub["rejections"] == [{"model": "openai/gpt-5-mini", "reason_code": UPSTREAM, "charged_cents": 0.0},
                                 {"model": "anthropic/claude-haiku-4.5", "reason_code": UPSTREAM,
                                  "charged_cents": 0.0}]
    assert "order_id" not in json.dumps(pub)


def test_public_row_replaces_odd_model_and_rejection_values():
    evil = "<script>x</script>"
    row = tp.public_row({"attempts": [{"guard": "passed", "model": evil,
                                       "rejections": [{"model": evil, "reason_code": evil, "charged_cents": evil,
                                                       "order_id": evil}, evil]}]})
    a = row["attempts"][0]
    assert "model" not in a and a["rejections"] == [{"model": None, "reason_code": "other", "charged_cents": 0.0}]
