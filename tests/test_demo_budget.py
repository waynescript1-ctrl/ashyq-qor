"""python -m tools paidreport demo --max-spend-cents: the session AI budget of the demo a reviewer runs with
their own Overpay key (README, "Test the Overpay integration yourself"). Against the stubbed Overpay of
tests/test_paid_report.py: no network, nothing paid; the stub charges 0.3986 cents per order."""

import threading
from http.server import HTTPServer

import pytest

from tests.test_paid_report import KEY, Overpay
from tools import paidreport as tpr


@pytest.fixture
def stub(tmp_path, monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Overpay)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Overpay.orders, Overpay.mode = {}, "echo"
    for k, v in {"OVERPAY_API_KEY": KEY, "OVERPAY_BASE_URL": f"http://127.0.0.1:{srv.server_port}",
                 "OVERPAY_POLL_SECONDS": "0.05", "INFERENCE_TIMEOUT": "5",
                 "INFERENCE_DATA_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("OVERPAY_MAX_CENTS", raising=False)
    yield Overpay
    srv.shutdown()
    srv.server_close()


def test_demo_env_caps_each_hold_at_the_budget():
    assert tpr.demo_env(5.0, {})["OVERPAY_MAX_CENTS"] == "5"
    assert tpr.demo_env(2.5, {"OVERPAY_MAX_CENTS": "5"})["OVERPAY_MAX_CENTS"] == "2"
    assert tpr.demo_env(0.3, {})["OVERPAY_MAX_CENTS"] == "1"  # Overpay holds whole cents: at least 1
    assert tpr.demo_env(50.0, {"OVERPAY_MAX_CENTS": "3"})["OVERPAY_MAX_CENTS"] == "3"  # never raised
    assert "OVERPAY_MAX_CENTS" not in tpr.demo_env(None, {})


def test_demo_with_a_key_orders_once_inside_the_default_budget(stub, capsys):
    assert tpr.main(["demo", "--backend", "overpay"]) == 0
    out = capsys.readouterr().out
    assert "session AI budget 5 US cents, each Overpay call holds at most 5 cents" in out
    assert "delivered" in out and "model via overpay, AI cost 0.3986 cents" in out
    assert "duplicate" in out and KEY not in out
    assert [o["authorized_cents"] for o in stub.orders.values()] == [5]  # the duplicate payment orders nothing


def test_budget_stops_the_retry_and_lowers_the_hold(stub, capsys):
    stub.mode = "bad"  # the stub adds "Also 999 ZEC.": the fact guard refuses, a retry is wanted
    assert tpr.main(["demo", "--backend", "overpay", "--max-spend-cents", "1"]) == 0
    capsys.readouterr()
    assert [o["authorized_cents"] for o in stub.orders.values()] == [1, 1]  # 0.3986 < 1: one retry, then template
    stub.orders = {}
    assert tpr.main(["demo", "--backend", "overpay", "--max-spend-cents", "0.3"]) == 0
    out = capsys.readouterr().out
    assert [o["authorized_cents"] for o in stub.orders.values()] == [1]  # 0.3986 is over 0.3: no retry
    assert "delivered" in out and "template via overpay" in out


def test_demo_without_a_key_says_why_and_spends_nothing(monkeypatch, capsys):
    monkeypatch.delenv("OVERPAY_API_KEY", raising=False)
    assert tpr.main(["demo", "--backend", "overpay"]) == 0
    out = capsys.readouterr().out
    assert "model: overpay (overpay backend not configured: set OVERPAY_API_KEY)" in out
    assert "template via overpay, AI cost 0.0 cents" in out
