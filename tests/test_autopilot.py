"""python -m tools autopilot: one cycle runs fund, orders, recount, credits, status; a failing step is logged with
its type only and the next step still runs; mainnet and port 18282 are refused; the committed testnet run
shows unattended cycles that delivered a paid order after Overpay rejected every model."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

from tools import autopilot as A

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "docs" / "runs" / "autopilot-2026-12-20.txt"


def test_a_failing_step_is_logged_by_type_and_the_next_still_runs():
    lines: list[str] = []

    def boom():
        raise ConnectionError("http://127.0.0.1:18272/ password=secret")

    r = A.run_cycle(1, [("fund", boom), ("recount", lambda: ("ok", "4 of 4")), ("odd", lambda: ("maybe", "x"))],
                    lines.append, stamp=lambda: "T")
    assert [s["status"] for s in r["steps"]] == ["fail", "ok", "fail"] and r["ok"] is False
    assert r["steps"][0]["detail"] == "ConnectionError"
    assert not any("secret" in x or "18272" in x for x in lines)
    assert lines[1].startswith("T cycle 1 recount  ok   4 of 4")


def test_loop_runs_the_cycles_apart_and_the_status_step_sees_the_steps_so_far(tmp_path):
    slept, lines = [], []
    status = tmp_path / "s.json"

    def make(holder):
        def st():
            A.write_status(status, holder["cycle"])
            return "ok", "wrote"
        return [("fund", lambda: ("ok", "tip 1")), ("credits", lambda: ("skip", "no key")), ("status", st)]

    res = A.loop(make, cycles=3, every=90, log=lines.append, sleep=slept.append)
    assert [r["cycle"] for r in res] == [1, 2, 3] and slept == [90, 90] and all(r["ok"] for r in res)
    d = json.loads(status.read_text(encoding="utf-8"))
    assert d["cycle"] == 3 and [s["step"] for s in d["steps"]] == ["fund", "credits"]
    assert not list(tmp_path.glob(".autopilot.*"))  # the temporary file was renamed, not left behind


def test_mainnet_and_the_mainnet_watch_port_are_refused():
    assert A.refuse_mainnet({"ZECD_URL": "http://127.0.0.1:18282/"})
    assert A.refuse_mainnet({"PAYMENT_ZECD_URL": "http://127.0.0.1:18282/"})
    assert A.refuse_mainnet({"ZCASH_NETWORK": "mainnet"})
    assert A.refuse_mainnet({"ZECD_URL": "http://127.0.0.1:18272/"}) is None
    env = A.testnet_env({})
    assert env["ZCASH_NETWORK"] == "testnet" and env["ZECD_URL"].endswith(":18272/")
    assert env["PAID_REPORTS_FILE"].endswith("paid_reports.autopilot.test.json")


def test_main_refuses_mainnet_before_touching_anything(monkeypatch, capsys):
    monkeypatch.setenv("ZCASH_NETWORK", "mainnet")
    assert A.main(["--once"]) == 2
    assert "testnet only" in capsys.readouterr().err


def test_order_summary_names_the_text_source_and_the_rejections():
    book = {"reports": {"N1": {"source": "template", "charged_cents": 0, "txids": ["ab" * 32],
                               "attempts": [{"rejections": [{"reason_code": "upstream_unavailable"}] * 5}]}}}
    ev = [SimpleNamespace(kind="paid", nonce="N1", txid=""), SimpleNamespace(kind="delivered", nonce="N1", txid="")]
    s = A.order_summary(ev, book)
    assert s.startswith("delivered 1, paid 1") and "tx abababababab" in s
    assert "text template" in s and "Overpay rejected 5 model order(s): upstream_unavailable" in s
    assert A.order_summary([], book) == "no new payment"


def test_committed_run_shows_cycles_and_a_paid_order():
    text = RUN.read_text(encoding="utf-8")
    cycles = re.findall(r"^\S+ cycle (\d+) status   ok", text, re.M)
    assert len(cycles) >= 4
    for step in A.STEPS:
        assert re.search(rf"cycle \d+ {step:<8} ok", text), step
    # a buyer paid during the loop; the autopilot delivered it unattended, Overpay rejected, template went out
    assert re.search(r"cycle \d+ orders   ok   model overpay: delivered 1, paid 1; \w+ tx dadbabc127c5", text)
    assert "upstream_unavailable" in text and "reload decision (dry run)" in text
    assert "18282" not in text
    assert not re.search(r"(?i)password|secret|api[_-]?key", text)


def test_registered_in_python_m_tools():
    src = (ROOT / "tools" / "__main__.py").read_text(encoding="utf-8")
    assert 'cmd == "autopilot"' in src and "  autopilot " in src
