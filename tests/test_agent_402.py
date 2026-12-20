"""An AI agent buys the paid report by itself (tools/agent_buy.py, tools/mcp_agent.py, docs/AGENT_402.md), on
the simulated chain: the real API answers 402 with a ZIP 321 challenge, the agent pays only the pinned address
within its cap, its ledger keeps a retry from paying twice, an underpayment stays 402 and a paid order is 200.
Nothing real is paid: the payer puts the payment in the MockChain's mempool."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import paid_report as pr  # noqa: E402
from core.chain_mock import demo_address  # noqa: E402
from core.zip321 import parse_uri  # noqa: E402
from tools import agent_buy as ab  # noqa: E402
from tools import mcp_agent  # noqa: E402
from tools.buyer import Refused  # noqa: E402

SLUG, LANG = "auyl-mektep", "en"
OTHER = demo_address("agent-402-somebody-else")


@pytest.fixture
def sim(tmp_path):
    s = ab.SimService(str(tmp_path))
    yield s
    s.close()


def run(sim, tmp_path, **kw):
    args = {"pay": sim.pay, "pin": ab.sim_address(), "cap_zat": pr.PRICE_ZAT,
            "ledger": ab.Ledger(tmp_path / "ledger.json"), "http": sim.http, "sleep": sim.tick, "poll_s": 1,
            "timeout_s": 30, "log": lambda _m: None} | kw
    return ab.buy("http://sim/", SLUG, LANG, **args)


def test_unpaid_order_is_402_with_a_valid_zip321_challenge(sim):
    r = sim.client.post("/api/paid-report/order", json={"campaign": SLUG, "lang": LANG})
    assert r.status_code == 402
    b = r.json()
    assert b["order_id"] == b["nonce"] and b["payTo"] == ab.sim_address() and b["network"] == "test"
    (p,) = parse_uri(b["zip321"])
    assert (p.address, p.amount_zat, p.memo.decode()) == (b["payTo"], b["amount_zat"], b["memo"])
    assert pr.parse_paid_memo(b["memo"])["nonce"] == b["order_id"]
    g = sim.client.get(f"/api/paid-report/{b['order_id']}")
    assert g.status_code == 402 and g.json()["payTo"] == b["payTo"]


def test_paid_order_is_200_with_the_report_and_the_ledger_says_delivered(sim, tmp_path):
    rec = run(sim, tmp_path)
    assert rec["result"] == "verified" and rec["polls"][-1]["http"] == 200 and rec["text"]
    assert len(sim.sent) == 1
    (row,) = ab.Ledger(tmp_path / "ledger.json").load()
    assert row["status"] == "delivered" and row["txid"] == rec["txid"]


def test_another_address_than_the_pinned_one_is_refused(sim, tmp_path):
    with pytest.raises(Refused, match="pinned"):
        run(sim, tmp_path, pin=OTHER)
    assert sim.sent == [] and ab.Ledger(tmp_path / "ledger.json").load() == []


def test_over_the_cap_is_refused(sim, tmp_path):
    with pytest.raises(Refused, match="cap"):
        run(sim, tmp_path, cap_zat=pr.PRICE_ZAT - 1)
    assert sim.sent == []


def test_a_retry_never_pays_twice(sim, tmp_path):
    first = run(sim, tmp_path)
    again = run(sim, tmp_path)  # the same request: the ledger has it, the agent polls the paid order
    assert again["resumed"] and again["result"] == "verified" and again["txid"] == first["txid"]
    assert len(sim.sent) == 1
    # a payer that was cut off mid-send: the next run refuses instead of paying again
    led = ab.Ledger(tmp_path / "stuck.json")
    led.put("ABCDEFGHJK", request=ab.request_key("http://sim/", SLUG, LANG, None), address=ab.sim_address(),
            amount_zat=pr.PRICE_ZAT, status="paying")
    with pytest.raises(Refused, match="not paying again"):
        run(sim, tmp_path, ledger=led)
    assert len(sim.sent) == 1


def test_guarded_pay_refuses_an_order_already_in_the_ledger(tmp_path):
    sent = []
    led = ab.Ledger(tmp_path / "l.json")
    pay = ab.guarded_pay(lambda *a: sent.append(a) or "tx1", ledger=led, pin=ab.sim_address(), cap_zat=pr.PRICE_ZAT,
                         log=lambda _m: None)
    memo = pr.report_memo(SLUG, LANG, "ABCDEFGHJK")
    assert pay(ab.sim_address(), pr.PRICE_ZAT, memo) == "tx1"
    with pytest.raises(Refused, match="twice"):
        pay(ab.sim_address(), pr.PRICE_ZAT, memo)
    assert len(sent) == 1


def test_an_underpayment_stays_402(sim):
    b = sim.client.post("/api/paid-report/order", json={"campaign": SLUG, "lang": LANG}).json()
    sim.pay(b["payTo"], b["amount_zat"] // 2, b["memo"])
    for _ in range(3):
        sim.tick()
    r = sim.client.get(f"/api/paid-report/{b['order_id']}")
    assert r.status_code == 402 and r.json()["amount_zat"] < b["amount_zat"]
    sim.pay(b["payTo"], b["amount_zat"] - b["amount_zat"] // 2, b["memo"])  # the rest: now delivered
    for _ in range(3):
        sim.tick()
    assert sim.client.get(f"/api/paid-report/{b['order_id']}").status_code == 200


def test_mcp_tools_list_has_the_three_tools_and_buys_once(tmp_path):
    def rpc(tools, *msgs):
        out = io.StringIO()
        mcp_agent.serve_stdio(tools, io.StringIO("\n".join(json.dumps(m) for m in msgs) + "\n"), out)
        return [json.loads(x) for x in out.getvalue().splitlines()]

    sim = ab.SimService(str(tmp_path))
    try:
        tools = mcp_agent.AgentTools("http://sim/", pay=sim.pay, pin=ab.sim_address(), cap_zat=pr.PRICE_ZAT,
                                     ledger=ab.Ledger(tmp_path / "mcp.json"), http=sim.http, tick=sim.tick)
        init, listed = rpc(tools, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                           {"jsonrpc": "2.0", "method": "notifications/initialized"},
                           {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert init["result"]["serverInfo"]["name"] == "ashyq-qor-agent"
        assert {t["name"] for t in listed["result"]["tools"]} == {"request_report", "pay_order", "fetch_report"}

        def call(name, **args):
            (r,) = rpc(tools, {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                               "params": {"name": name, "arguments": args}})
            return json.loads(r["result"]["content"][0]["text"])

        q = call("request_report", campaign=SLUG, lang=LANG)
        assert q["http"] == 402 and q["will_pay"] and q["zip321"].startswith("zcash:")
        assert call("fetch_report", order_id=q["order_id"])["http"] == 402
        p = call("pay_order", order_id=q["order_id"])
        assert p["paid"] and p["txid"]
        assert call("pay_order", order_id=q["order_id"])["paid"] is False  # a retry: the ledger has it
        got = call("fetch_report", order_id=q["order_id"])
        assert got["http"] == 200 and got["verified"] and got["text"]
        assert len(sim.sent) == 1
        strict = mcp_agent.AgentTools("http://sim/", pay=sim.pay, pin=OTHER, cap_zat=pr.PRICE_ZAT,
                                      ledger=ab.Ledger(tmp_path / "other.json"), http=sim.http, tick=sim.tick)
        q2 = strict.request_report(SLUG, LANG)
        assert q2["will_pay"] is False and strict.pay_order(q2["order_id"])["paid"] is False
        assert len(sim.sent) == 1
    finally:
        sim.close()


def test_the_published_pin_is_a_shielded_testnet_address():
    from core.address import classify

    info = classify(ab.pinned_address("test"))
    assert info.network == "test" and info.supports_memo
