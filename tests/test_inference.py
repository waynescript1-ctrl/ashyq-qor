"""core.inference: the guard, the fallbacks, the http backend against a local stub, the usage counter,
the --cost report and the draft proposal for paying the helper's inference. No network."""

import json
import logging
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
from core.chain_mock import DEMO_TIP, MockChain, demo_address  # noqa: E402
from core.governance import load_proposal  # noqa: E402
from tools import explain as tex  # noqa: E402

KEY = "sk-test-SECRET-do-not-leak-4242"
TXID = "ab" * 32
EN = ("Shelter: 4.17475678 ZEC raised, donations: 8, counted up to block 3150120. "
      "P1 approved (yes 1.95 ZEC, voters: 3; no 0.15 ZEC, voters: 1), the result is final. "
      f"Spend txid {TXID}.")
GOOD = ("The shelter got 4.17475678 ZEC from 8 donations, counted up to block 3150120. "
        "P1 was approved: yes 1.95 ZEC from 3 voters, no 0.15 ZEC from 1 voter; the result is final. "
        f"Transaction {TXID}.")


# --- the guard ------------------------------------------------------------------------


def test_guard_accepts_same_facts():
    assert inf.guard(EN, GOOD, "en") == (True, [])


@pytest.mark.parametrize("bad, why", [
    (GOOD.replace("4.17475678", "4.17"), "lost numbers 4.17475678"),
    (GOOD.replace("from 8 donations", "from 9 donations"), "added numbers 9"),
    (GOOD.replace("4.17475678", "4,17475678"), "lost numbers 4.17475678"),
    (GOOD.replace("approved", "rejected"), "added verdict words rejected"),
    (GOOD.replace("the result is final", "it is settled"), "lost verdict words the result is final"),
    (GOOD.replace(TXID, "cd" * 32), "lost txids"),
    (GOOD + " Donor K7M2Q9XA voted.", "added donor codes K7M2Q9XA"),
    ("", "empty answer"),
])
def test_guard_rejects_changed_facts(bad, why):
    ok, reasons = inf.guard(EN, bad, "en")
    assert not ok and any(why in r for r in reasons), reasons


def test_guard_keeps_donor_codes_of_the_template():
    t = "Code K7M2Q9XA gave 0.5 ZEC."
    assert inf.guard(t, "K7M2Q9XA donated 0.5 ZEC.", "en")[0]
    assert not inf.guard(t, "A donor gave 0.5 ZEC.", "en")[0]


def test_verdict_words_in_ru_and_kk():
    t = "P3 — отклонено (за 0,1 ZEC), итог окончательный."
    assert not inf.guard(t, "P3 одобрено, за 0,1 ZEC, итог окончательный.", "ru")[0]
    assert inf.guard("P2 — кворум жоқ, 0,2 ZEC.", "P2: кворум жоқ, 0,2 ZEC.", "kk")[0]


def test_nothing_identifying_is_sent():
    assert inf.outbound_problem("Donor K7M2Q9XA gave 1 ZEC") == "text holds a donor code"
    assert inf.outbound_problem("key 3.ABCDEFGHJKMNPQRS") == "text holds a vote key"
    assert inf.outbound_problem("uviewtest1" + "q" * 40) == "text holds a viewing key"
    assert inf.outbound_problem("x" * (inf.MAX_INPUT_CHARS + 1)).startswith("text longer")
    assert inf.outbound_problem(EN) is None
    for slug in ("baspana-almaty", "auyl-mektep", "balalar-aurukhana"):
        for lang in ("kk", "ru", "en"):
            text = " ".join(tex.build(slug, lang)[0])
            assert inf.outbound_problem(text) is None, (slug, lang)
            assert inf.guard(text, text, lang)[0]


# --- backends and fallbacks ------------------------------------------------------------


def _fake(answer, usage=None, remote=False):
    calls = []

    def call(prompt):
        calls.append(prompt)
        if isinstance(answer, Exception):
            raise answer
        return answer, usage
    return inf.Backend("fake", call, "a fake model", remote=remote), calls


def test_default_backend_is_none_and_sends_nothing(tmp_path):
    b = inf.get_backend(None, {})
    assert b.name == "none" and b.call is None
    r = inf.rephrase_result(EN, "en", env={"INFERENCE_DATA_DIR": str(tmp_path)})
    assert r["text"] == EN and r["source"] == "template" and not (tmp_path / inf.USAGE_FILE).exists()


def test_unknown_backend_and_lang():
    with pytest.raises(ValueError):
        inf.get_backend("cloud", {})
    with pytest.raises(ValueError):
        inf.rephrase_result(EN, "de", inf.get_backend("none", {}))


def test_local_backend_without_model_falls_back(tmp_path):
    b = inf.get_backend("local", {"EXPLAIN_LLM_MODEL": str(tmp_path / "missing.gguf")})
    assert b.call is None and "no local model" in b.why
    assert inf.rephrase(EN, "en", b) == EN


def test_http_backend_needs_all_settings_and_https():
    assert inf.get_backend("http", {}).call is None
    b = inf.get_backend("http", {"INFERENCE_BASE_URL": "http://example.com/v1", "INFERENCE_MODEL": "m",
                                 "INFERENCE_API_KEY": KEY})
    assert b.call is None and "https" in b.why and KEY not in b.why


def test_rejected_and_failed_answers_fall_back_and_are_counted(tmp_path):
    usage = tmp_path / "u.json"
    b, _ = _fake(GOOD.replace("1.95", "2"))
    r = inf.rephrase_result(EN, "en", b, usage_file=usage)
    assert r["text"] == EN and r["source"] == "template" and "rejected by the guard" in r["note"]
    b, _ = _fake(RuntimeError("boom"))
    r = inf.rephrase_result(EN, "en", b, usage_file=usage)
    assert r["text"] == EN and "model failed (RuntimeError)" in r["note"]
    b, _ = _fake("<think>hm</think>" + GOOD, {"prompt_tokens": 100, "completion_tokens": 50})
    r = inf.rephrase_result(EN, "en", b, usage_file=usage)
    assert r["text"] == GOOD and r["source"] == "model"
    m = next(iter(inf.load_usage(usage)["months"].values()))["fake"]
    # the refused answer was asked once more with the guard's reasons (core/inference.py MAX_ATTEMPTS): 2 calls
    assert (m["calls"], m["accepted"], m["rejected"], m["failed"]) == (4, 1, 2, 1)
    assert "Shelter" not in usage.read_text(encoding="utf-8")  # counts only, never text


def test_remote_backend_does_not_send_donor_codes(tmp_path):
    b, calls = _fake(GOOD, remote=True)
    r = inf.rephrase_result(EN + " Donor K7M2Q9XA.", "en", b, usage_file=tmp_path / "u.json")
    assert calls == [] and r["source"] == "template" and "not sent (text holds a donor code)" in r["note"]


# --- the http backend against a local OpenAI-compatible stub ---------------------------


class Stub(BaseHTTPRequestHandler):
    seen: list = []
    mode = "ok"

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Stub.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if Stub.mode == "error":  # a careless provider echoing the header back
            self.send_response(401)
            self.end_headers()
            self.wfile.write(f"bad key {self.headers.get('Authorization')}".encode())
            return
        if Stub.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/steal")
            self.end_headers()
            return
        answer = GOOD if Stub.mode == "ok" else GOOD.replace("3150120", "3150121")
        out = json.dumps({"choices": [{"message": {"content": answer}}],
                          "usage": {"prompt_tokens": 120, "completion_tokens": 80}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def stub():
    srv = HTTPServer(("127.0.0.1", 0), Stub)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    Stub.seen, Stub.mode = [], "ok"
    yield f"http://127.0.0.1:{srv.server_port}/v1"
    srv.shutdown()
    srv.server_close()


def _env(base, tmp_path):
    return {"INFERENCE_BACKEND": "http", "INFERENCE_BASE_URL": base, "INFERENCE_MODEL": "test-model",
            "INFERENCE_API_KEY": KEY, "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_TIMEOUT": "5"}


def test_http_backend_rewords_through_stub(stub, tmp_path):
    env = _env(stub, tmp_path)
    r = inf.rephrase_result(EN, "en", env=env)
    assert r["source"] == "model" and r["text"] == GOOD and r["backend"] == "http"
    [req] = Stub.seen
    assert req["path"] == "/v1/chat/completions" and req["auth"] == "Bearer " + KEY
    assert req["body"]["model"] == "test-model" and req["body"]["max_tokens"] == inf.MAX_TOKENS
    assert req["body"]["messages"][0]["content"].endswith(EN)  # the fixed instruction plus the public text, nothing else
    usage = (tmp_path / inf.USAGE_FILE).read_text(encoding="utf-8")
    assert '"tokens": 200' in usage and KEY not in usage


def test_http_guard_failure_falls_back(stub, tmp_path):
    Stub.mode = "changed"
    r = inf.rephrase_result(EN, "en", env=_env(stub, tmp_path))
    assert r["text"] == EN and "lost numbers 3150120" in r["note"] and "added numbers 3150121" in r["note"]


@pytest.mark.parametrize("mode, kind", [("error", "HTTP 401"), ("redirect", "HTTP 302")])
def test_api_key_never_in_notes_logs_or_output(stub, tmp_path, caplog, capsys, monkeypatch, mode, kind):
    Stub.mode = mode
    caplog.set_level(logging.DEBUG)
    r = inf.rephrase_result(EN, "en", env=_env(stub, tmp_path))
    assert r["text"] == EN and kind in r["note"]
    assert len(Stub.seen) == 1  # the redirect is not followed with the key
    for k, v in _env(stub, tmp_path).items():
        monkeypatch.setenv(k, v)
    assert tex.main(["auyl-mektep", "--lang", "en"]) == 0
    out = capsys.readouterr()
    for text in (json.dumps(r), caplog.text, out.out, out.err, (tmp_path / inf.USAGE_FILE).read_text(encoding="utf-8")):
        assert KEY not in text


# --- the overpay backend against a local stub of its documented order API --------------


class OverpayStub(BaseHTTPRequestHandler):
    """POST /api/v1/orders -> 201 {"data": order, "payment": ...}; GET /api/v1/orders/{id} -> {"data": order}
    (docs/reference/orders); the delivery is a JSON string with error, model, usage, description,
    reason_code, charged_cents (docs/services/inference)."""

    seen: list = []
    mode = "ok"
    polls = 0

    def _send(self, code, doc):
        out = json.dumps(doc).encode() if not isinstance(doc, bytes) else doc
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def _order(self, status, content=None):
        # the money fields as a live order shows them (2026-12-19): fractional cents, null/0 until delivered
        done = status == "delivered" and OverpayStub.mode != "delivery_error"
        o = {"id": "ord_123", "payment_status": "paid", "fulfillment_status": status, "free": False,
             "created_at": "2026-12-19T07:04:38.721Z",
             "authorized_cents": OverpayStub.seen[0]["body"]["authorization_cents"],
             "captured_cents": 0.4761 if done else None, "released_cents": 4.5239 if done else None,
             "settled_amount_cents": 0.4761 if done else 0}
        if content is not None:
            o["delivered_content"] = json.dumps(content)
        return o

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        OverpayStub.seen.append({"method": "POST", "path": self.path, "auth": self.headers.get("Authorization"),
                                 "idem": self.headers.get("Idempotency-Key"), "body": body})
        if OverpayStub.mode == "no_credits":
            return self._send(402, f'{{"error": "no credits for {self.headers.get("Authorization")}", '
                                   f'"code": "insufficient_credits"}}'.encode())
        status = "failed" if OverpayStub.mode == "failed" else "processing"
        self._send(201, {"data": self._order(status), "payment": {"status": "paid"}})

    def do_GET(self):  # noqa: N802
        OverpayStub.seen.append({"method": "GET", "path": self.path, "auth": self.headers.get("Authorization")})
        if not self.path.startswith("/api/v1/orders/"):
            return self.do_GET_list()
        OverpayStub.polls += 1
        if OverpayStub.polls < 2:
            return self._send(200, {"data": self._order("processing")})
        prompt = json.loads(OverpayStub.seen[0]["body"]["buyer_note"])["prompt"]
        answer = GOOD if prompt.endswith(EN) else ""
        if OverpayStub.mode == "delivery_error":
            content = {"error": True, "model": "openai/gpt-5-mini", "usage": {}, "tool_calls": [], "description": "",
                       "reason_code": "upstream_error", "charged_cents": 0}
        else:
            content = {"error": False, "model": "openai/gpt-5-mini", "usage": {"prompt_tokens": 150,
                       "completion_tokens": 90, "cost": 0.0002}, "tool_calls": [], "description": answer,
                       "reason_code": "ok", "charged_cents": 0.4761}
        self._send(200, {"data": self._order("delivered", content)})

    def do_GET_list(self):  # GET /api/v1/orders and /api/v1/merchant_credits (the account statement)
        if self.path.startswith("/api/v1/merchant_credits"):
            return self._send(200, {"data": [{"balance_cents": 120, "core": False},
                                             {"balance_cents": 4998.7181, "core": True}]})
        orders = [{"id": f"o{i}", "created_at": f"2026-12-19T07:0{i}:00Z", "authorized_cents": 5,
                   "captured_cents": c, "released_cents": 5 - c, "settled_amount_cents": c}
                  for i, c in enumerate((0.4761, 0.3458, 0.46))]
        orders.append({"id": "old", "created_at": "2026-11-30T00:00:00Z", "authorized_cents": 5, "captured_cents": 2})
        if "cursor=" in self.path:
            return self._send(200, {"data": orders[2:], "next_cursor": None})
        self._send(200, {"data": orders[:2], "next_cursor": "c2"})

    def log_message(self, *a):
        pass


@pytest.fixture
def overpay():
    srv = HTTPServer(("127.0.0.1", 0), OverpayStub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    OverpayStub.seen, OverpayStub.mode, OverpayStub.polls = [], "ok", 0
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def _op_env(base, tmp_path, **kw):
    return {"INFERENCE_BACKEND": "overpay", "OVERPAY_BASE_URL": base, "OVERPAY_API_KEY": KEY,
            "OVERPAY_POLL_SECONDS": "0.05", "INFERENCE_TIMEOUT": "5", "INFERENCE_DATA_DIR": str(tmp_path)} | kw


def test_overpay_needs_a_key_and_https():
    assert inf.get_backend("overpay", {}).call is None
    b = inf.get_backend("overpay", {"OVERPAY_API_KEY": KEY, "OVERPAY_BASE_URL": "http://overpay.example"})
    assert b.call is None and KEY not in b.why
    b = inf.get_backend("overpay", {"OVERPAY_API_KEY": KEY})
    assert b.call is not None and b.remote and "overpay.com" in b.why  # built, never called here


def test_overpay_order_paid_polled_and_guarded(overpay, tmp_path):
    r = inf.rephrase_result(EN, "en", env=_op_env(overpay, tmp_path))
    assert r["source"] == "model" and r["text"] == GOOD and r["backend"] == "overpay"
    post, *gets = OverpayStub.seen
    assert post["path"] == "/api/v1/orders" and post["auth"] == "Bearer " + KEY and post["idem"]
    assert post["body"]["listing_id"] == inf.OVERPAY_LISTING and post["body"]["pay"] == "merchant_credits"
    assert post["body"]["authorization_cents"] == inf.OVERPAY_MAX_CENTS == 5
    note = json.loads(post["body"]["buyer_note"])
    assert note["model"] == inf.OVERPAY_MODEL and note["prompt"].endswith(EN) and set(note) == {"model", "prompt"}
    assert [g["path"] for g in gets] == ["/api/v1/orders/ord_123"] * 2
    m = next(iter(inf.load_usage(tmp_path / inf.USAGE_FILE)["months"].values()))["overpay"]
    assert (m["calls"], m["accepted"], m["tokens"], m["authorized_cents"]) == (1, 1, 240, 5)
    assert m["charged_cents"] == 0.4761  # a real charge is a fraction of a cent: it used to be truncated to 0
    assert r["charge"] == {"charged_cents": 0.4761, "authorized_cents": 5, "order_id": "ord_123"}


@pytest.mark.parametrize("order, delivery, want", [
    ({"captured_cents": 0.4761, "settled_amount_cents": 0.4761}, {"charged_cents": 0.4761}, 0.4761),
    ({"captured_cents": None, "settled_amount_cents": 0}, {"charged_cents": 0.3458}, 0.3458),  # not settled yet
    ({"captured_cents": None, "settled_amount_cents": 0.46}, {}, 0.46),
    ({"captured_cents": 0, "settled_amount_cents": 0}, {"charged_cents": 0}, 0.0),
    ({}, {}, None),
    ({"captured_cents": "0.06"}, None, 0.06),
    ({"captured_cents": True, "settled_amount_cents": -1}, {"charged_cents": float("nan")}, None),
])
def test_charge_of_reads_fractional_cents(order, delivery, want):
    assert inf.charge_of(order, delivery) == want


def test_counter_adds_fractional_cents_exactly(tmp_path):
    usage = tmp_path / "u.json"
    for c in (0.4761, 0.3458, 0.46):  # the three live calls of 2026-12-19
        inf.record(usage, "overpay", "accepted", "p", "a", {"prompt_tokens": 1, "charged_cents": c,
                                                            "authorized_cents": 5}, month="2026-12")
    m = inf.load_usage(usage)["months"]["2026-12"]["overpay"]
    assert (m["charged_cents"], m["authorized_cents"]) == (1.2819, 15)
    r = inf.cost_report(inf.load_usage(usage), "2026-12", zec_per_1k_tokens=None, fund_balance_zat=None,
                        usd_per_zec=40.0)
    assert r["charged_cents"] == 1.2819 and r["cost_zat"] == 32048  # $0.012819 at $40/ZEC


def test_cost_cli_reads_the_overpay_account(overpay, tmp_path, monkeypatch, capsys):
    """--from-overpay: GET /api/v1/orders (two pages) and /api/v1/merchant_credits, nothing ordered."""
    for k, v in _op_env(overpay, tmp_path).items():
        monkeypatch.setenv(k, v)
    inf.record(tmp_path / inf.USAGE_FILE, "overpay", "accepted", "p", "a",
               {"prompt_tokens": 5, "charged_cents": 0, "authorized_cents": 15}, month="2026-12")
    assert tex.main(["--cost", "--month", "2026-12", "--from-overpay"]) == 0
    out = capsys.readouterr()
    assert "overpay account, 2026-12: 3 orders, US cents authorized 15, captured 1.2819 (= $0.012819)" in out.out
    assert "released 13.7181, core credits left 4998.7181" in out.out and "the local counter says 0" in out.out
    assert {s["method"] for s in OverpayStub.seen} == {"GET"} and KEY not in out.out + out.err


def test_overpay_authorization_cap_is_sent(overpay, tmp_path):
    inf.rephrase_result(EN, "en", env=_op_env(overpay, tmp_path, OVERPAY_MAX_CENTS="3",
                                              OVERPAY_MODEL="deepseek/deepseek-chat"))
    body = OverpayStub.seen[0]["body"]
    assert body["authorization_cents"] == 3 and json.loads(body["buyer_note"])["model"] == "deepseek/deepseek-chat"


@pytest.mark.parametrize("mode, kind", [("no_credits", "HTTP 402"), ("failed", "ProviderError: order failed"),
                                        ("delivery_error", "ProviderError: delivery error upstream_error")])
def test_overpay_failures_fall_back_without_the_key(overpay, tmp_path, caplog, mode, kind):
    OverpayStub.mode = mode
    caplog.set_level(logging.DEBUG)
    r = inf.rephrase_result(EN, "en", env=_op_env(overpay, tmp_path))
    assert r["text"] == EN and r["source"] == "template" and kind in r["note"]
    for text in (json.dumps(r), caplog.text, (tmp_path / inf.USAGE_FILE).read_text(encoding="utf-8")):
        assert KEY not in text


def test_overpay_timeout_falls_back(overpay, tmp_path):
    OverpayStub.polls = -10**6  # never delivered
    r = inf.rephrase_result(EN, "en", env=_op_env(overpay, tmp_path, INFERENCE_TIMEOUT="1"))
    assert r["text"] == EN and "TimeoutError" in r["note"]


def test_cost_from_overpay_charges(tmp_path):
    usage = tmp_path / "u.json"
    for _ in range(50):
        inf.record(usage, "overpay", "accepted", "p", "a", {"prompt_tokens": 150, "completion_tokens": 90,
                                                            "charged_cents": 1}, month="2026-12")
    r = inf.cost_report(inf.load_usage(usage), "2026-12", zec_per_1k_tokens=None, fund_balance_zat=900_000_000,
                        usd_per_zec=50.0)
    assert r["charged_cents"] == 50 and r["cost_zat"] == 1_000_000  # $0.50 at $50/ZEC = 0.01 ZEC
    assert r["share_of_fund"] == pytest.approx(1 / 900)
    assert inf.cost_report(inf.load_usage(usage), "2026-12", zec_per_1k_tokens=None,
                           fund_balance_zat=1)["cost_zat"] is None  # no ZEC price: unknown, not guessed


# --- cost and the draft proposal --------------------------------------------------------


def test_cost_report_share_of_fund(tmp_path):
    usage = tmp_path / "u.json"
    for _ in range(4):
        inf.record(usage, "http", "accepted", "p", "a", {"prompt_tokens": 600, "completion_tokens": 400}, month="2026-12")
    inf.record(usage, "local", "accepted", "p", "a", None, month="2026-12")
    r = inf.cost_report(inf.load_usage(usage), "2026-12", zec_per_1k_tokens=0.001, fund_balance_zat=100_000_000)
    assert r["paid_calls"] == 4 and r["paid_tokens"] == 4000 and r["cost_zat"] == 400_000
    assert r["share_of_fund"] == pytest.approx(0.004)
    assert inf.cost_report({}, "2026-11", zec_per_1k_tokens=None, fund_balance_zat=1)["cost_zat"] == 0  # no calls, nothing to pay


def test_cost_cli_offline(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INFERENCE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("INFERENCE_ZEC_PER_1K_TOKENS", "0.002")
    inf.record(tmp_path / inf.USAGE_FILE, "http", "accepted", "p", "a",
               {"prompt_tokens": 700, "completion_tokens": 300}, month="2026-12")
    assert tex.main(["--cost", "--month", "2026-12"]) == 0
    out = capsys.readouterr().out
    assert "http: 1 calls" in out and "cost: 0.002 ZEC for 1 paid calls, 1000 tokens" in out
    assert "8.97445678 ZEC" in out and "% of the fund's balance" in out and "PLACEHOLDER" in out


def test_draft_proposal_validates_with_the_fund_file_parser(tmp_path):
    doc = inf.load_draft()
    d = doc["draft"]
    assert not inf.draft_ready(d) and "PLACEHOLDER" in d["recipient"]
    assert "overpay.com/credits/load" in d["recipient"] and "credits/load" in doc["_comment"]
    assert load_proposal(d | {"deadline_height": DEMO_TIP + 40}).amount_zat == d["amount_zat"]

    class Watch(MockChain):
        def new_address(self):
            return demo_address("ai-helper")

    fund = {"campaigns": [doc["campaign"]], "proposals": [d | {"deadline_height": DEMO_TIP + 40}]}
    f = tmp_path / "fund.json"
    f.write_text(json.dumps(fund, ensure_ascii=False), encoding="utf-8")
    s = Settings(db_path=":memory:", fund_file=str(f))
    with TestClient(create_app(s, run_sync_loop=False, chain=Watch(fixtures=False, tip=DEMO_TIP))) as c:
        [t] = c.get("/api/proposals").json()
        assert t["proposal"]["id"] == d["id"] and t["proposal"]["recipient"] == d["recipient"]
        assert t["status"] == "open" and t["blocks_left"] == 40
