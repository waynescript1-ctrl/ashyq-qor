"""python -m tools verify-all: every sub-check runs, one PASS/FAIL line with numbers, exit 1 on any FAIL; the
buyer-guard record check catches a changed log or record."""

from __future__ import annotations

import copy
import json

import pytest

from tools import verify_all as V
from tools.__main__ import main as tools_main

TXT = V.GUARD_TXT.read_text(encoding="utf-8")
REC = json.loads(V.GUARD_JSON.read_text(encoding="utf-8"))


def _ok(n=3):
    return lambda: V.Result(True, n, n, f"{n} of {n}")


def test_all_pass_exit_0(monkeypatch, capsys):
    monkeypatch.setattr(V, "checks", lambda offline=False: [("a", _ok()), ("b", _ok(5))])
    assert V.main([]) == 0
    out = capsys.readouterr().out
    assert "PASS  a" in out and "3/3" in out and "5/5" in out
    assert out.strip().endswith("VERIFY-ALL PASS 2/2")


@pytest.mark.parametrize("bad", ["txids", "audit-ccf", "audit-run6", "path", "buyer-guard", "retally", "retally-anon"])
def test_any_fail_exit_1_and_named(monkeypatch, capsys, bad):
    real = V.checks()
    assert [n for n, _ in real] == ["txids", "audit-ccf", "audit-run6", "path", "buyer-guard", "retally", "retally-anon"]
    items = [(n, (lambda: V.Result(False, 1, 2, "1 of 2")) if n == bad else _ok()) for n, _ in real]
    monkeypatch.setattr(V, "checks", lambda offline=False: items)
    assert V.main([]) == 1
    out = capsys.readouterr().out
    assert f"FAIL  {bad}" in out
    assert out.strip().endswith(f"VERIFY-ALL FAIL 6/7: {bad}")


def test_a_check_that_crashes_is_a_fail(monkeypatch, capsys):
    def boom():
        raise ConnectionError("explorer down")

    monkeypatch.setattr(V, "checks", lambda offline=False: [("txids", boom), ("path", _ok())])
    assert V.main([]) == 1
    out = capsys.readouterr().out
    assert "FAIL  txids" in out and "could not run: ConnectionError" in out
    assert "VERIFY-ALL FAIL 1/2: txids" in out


def test_sub_check_output_is_kept_out(monkeypatch, capsys):
    def noisy():
        print("lots of rows")
        return V.Result(True, 1, 1, "fine")

    monkeypatch.setattr(V, "checks", lambda offline=False: [("x", noisy)])
    assert V.main([]) == 0
    assert "lots of rows" not in capsys.readouterr().out


def test_txids_unreachable_explorer_is_a_fail():
    def down(network, txid):
        raise OSError("no network")

    r = V.check_txids(fetch=down)
    assert not r.ok and r.passed == 0 and r.total >= 100 and "explorer unreachable" in r.detail


def test_txids_one_missing_is_a_fail():
    calls = []

    def fake(network, txid):  # the explorer's answer shape; the first txid asked is "not found" on both networks
        calls.append(txid)
        return None if txid == calls[0] else {"txid": txid, "blockHeight": 1, "confirmations": 5}

    r = V.check_txids(fetch=fake)
    assert not r.ok and r.passed == r.total - 1 and "1 not found" in r.detail


def test_txids_offline_counts():
    r = V.check_txids(offline=True)
    assert r.ok and r.total >= 100 and r.passed == r.total


def test_real_offline_checks_pass():
    for fn in (V.check_audit_ccf, V.check_audit_run6, V.check_path, V.check_buyer_guard, V.check_retally,
               V.check_retally_anon):
        r = fn()
        assert r.ok and r.passed == r.total > 0, (fn.__name__, r)
    assert V.check_audit_ccf().total == 24


def test_buyer_guard_record_holds():
    assert all(ok for _, ok in V.guard_log_lines(TXT, REC))
    assert all(ok for _, ok in V.guard_log_lines(TXT.replace("\n", "\r\n"), REC))  # CRLF checkout


@pytest.mark.parametrize("change, broken", [
    (lambda t, r: (t.replace("refused, nothing paid", "paid: txid " + "ab" * 32), r), "DENY: nothing paid"),
    (lambda t, r: (t.replace("exit 3", "exit 0"), r), "DENY: exit 3"),
    (lambda t, r: (t, r | {"txid": "cd" * 32}), "record: same txid as the log"),
    (lambda t, r: (t, r | {"text": r["text"] + " "}), "report text sha256 = receipt"),
    (lambda t, r: (t, r | {"amount_zat": r["cap_zat"] + 1}), "record: amount within the cap"),
    (lambda t, r: (t, r | {"kit_guard": {"verdict": "DENY", "reasons": ["X"]}}), "record: kit verdict ALLOW"),
    (lambda t, r: (t, r | {"result": "mismatch"}), "record: result verified"),
])
def test_buyer_guard_changed_record_fails(change, broken):
    t, r = change(TXT, copy.deepcopy(REC))
    lines = dict(V.guard_log_lines(t, r))
    assert lines[broken] is False


def test_buyer_guard_check_on_files(tmp_path):
    (tmp_path / "g.txt").write_text(TXT.replace("exit 3", "exit 0"), encoding="utf-8")
    (tmp_path / "g.json").write_text(json.dumps(REC), encoding="utf-8")
    r = V.check_buyer_guard(tmp_path / "g.txt", tmp_path / "g.json")
    assert not r.ok and r.passed == r.total - 1 and "DENY: exit 3" in r.detail


def test_wired_into_python_m_tools(monkeypatch, capsys):
    monkeypatch.setattr(V, "checks", lambda offline=False: [("a", lambda: V.Result(False, 0, 1, "no"))])
    assert tools_main(["verify-all"]) == 1
    assert "VERIFY-ALL FAIL 0/1: a" in capsys.readouterr().out
    tools_main(["--help"])
    assert "verify-all" in capsys.readouterr().out
