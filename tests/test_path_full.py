"""python -m tools path --full: one donor through five projects, checked offline from committed records.

No network: zip321-kit and Mor are switched off (kit_dir=False, mor_dir=False) so the result does not depend on
sibling repositories; the steps they would re-run are NOT CHECKED or recomputed here, never PASS by default."""

from __future__ import annotations

import json
import shutil
import socket
from pathlib import Path

import pytest

from tools import path_full as pf

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def guard(*a, **k):
        raise AssertionError("tests/test_path_full.py must not open a socket")

    monkeypatch.setattr(socket, "create_connection", guard)
    monkeypatch.setattr(socket.socket, "connect", guard)


def _files(rec: dict) -> list[str]:
    st = rec["steps"]
    m = st["seal"]
    d = Path(m["dir"])
    spend = json.loads((ROOT / d / m["record"]).read_text(encoding="utf-8"))
    return [rec["export"], rec["fund_file"], st["link"]["uri_file"], st["link"]["policy"], st["link"]["verdict"],
            str(d / m["report"]), str(d / m["record"]), str(d / (m["record"] + ".mor.json")), str(d / m["seals"]),
            str((d / m["record"]).parent / spend["receipt_file"]), st["report"]["status_file"]] + (
            [str(d / m["explorer_log"])] if m.get("explorer_log") else [])


@pytest.fixture()
def copy(tmp_path):
    """The record and every file it names, copied under tmp_path, so a test can change one of them."""
    rec = json.loads(pf.RECORD.read_text(encoding="utf-8"))
    for rel in _files(rec):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dst)
    path = tmp_path / "record.json"
    path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return tmp_path, rec, path


def run(path: Path, base: Path) -> dict[str, pf.FStep]:
    return {s.key: s for s in pf.run_full(path, base=base, kit_dir=False, mor_dir=False)}


def save(path: Path, rec: dict) -> None:
    path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


def test_committed_record_passes_the_chain_steps():
    st = {s.key: s for s in pf.run_full(pf.RECORD, kit_dir=False, mor_dir=False)}
    assert [s for s in st] == ["link", "donation", "vote", "payout", "seal", "report", "cashier", "name"]
    for k in ("donation", "vote", "payout"):
        assert st[k].status == pf.PASS, (k, st[k].evidence)
        assert st[k].txid and len(st[k].txid) == 64
    rec = json.loads(pf.RECORD.read_text(encoding="utf-8"))
    # sealed on 20 Dec in a3f14616...: PASS, recomputed here without Mor
    assert rec["steps"]["seal"]["txid"] and st["seal"].status == pf.PASS, st["seal"].evidence
    assert st["seal"].txid == "a3f146160f7f26bdddcce2b97b91dddb087b49d298d50e42f796e15a9b3f66fb"
    # without zip321-kit the guard is not re-run: NOT CHECKED, not PASS
    assert st["link"].status == pf.NOT
    assert all(not e.startswith("FAIL") for e in st["link"].evidence)
    assert st["cashier"].status == pf.NOT and st["name"].status == pf.NOT
    assert any("checked on a device: no" in e for e in st["name"].evidence)


def test_overpay_is_fail_unless_delivered(copy):
    base, rec, path = copy
    st = run(path, base)
    status = json.loads((base / rec["steps"]["report"]["status_file"]).read_text(encoding="utf-8"))
    assert st["report"].status == (pf.PASS if status.get("outcome") == "delivered" else pf.FAIL)
    status["outcome"] = "delivered"
    status["reason_codes"] = []
    (base / rec["steps"]["report"]["status_file"]).write_text(json.dumps(status), encoding="utf-8")
    assert run(path, base)["report"].status == pf.PASS


@pytest.mark.parametrize("step", ["donation", "vote", "payout", "seal"])
def test_a_substituted_txid_fails(copy, step):
    base, rec, path = copy
    assert rec["steps"][step]["txid"]
    rec["steps"][step]["txid"] = "ab" * 32
    save(path, rec)
    assert run(path, base)[step].status == pf.FAIL


def test_another_anchor_txid_fails(copy):
    base, rec, path = copy
    rec["steps"]["vote"]["anchor_txid"] = "cd" * 32
    save(path, rec)
    assert run(path, base)["vote"].status == pf.FAIL


def test_export_changed_after_export_fails(copy):
    base, rec, path = copy
    ex = base / rec["export"]
    doc = json.loads(ex.read_text(encoding="utf-8"))
    row = next(r for r in doc["rows"] if r["txid"] == rec["steps"]["donation"]["txid"])
    row["amount_zat"] += 1
    ex.write_text(json.dumps(doc), encoding="utf-8")
    st = run(path, base)
    assert st["donation"].status == pf.FAIL
    assert st["payout"].status == pf.FAIL


def test_a_forged_frost_signature_fails(copy):
    base, rec, path = copy
    ff = base / rec["fund_file"]
    doc = json.loads(ff.read_text(encoding="utf-8"))
    for a in doc["frost"]["authorizations"]:
        sig = bytearray.fromhex(a["signature"])
        sig[5] ^= 1
        a["signature"] = sig.hex()
    ff.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    assert run(path, base)["payout"].status == pf.FAIL


def test_a_changed_spend_record_or_report_fails_the_seal(copy):
    base, rec, path = copy
    m = rec["steps"]["seal"]
    p = base / m["dir"] / m["record"]
    p.write_bytes(p.read_bytes().replace(b'"amount"', b'"amount" ', 1))
    assert run(path, base)["seal"].status == pf.FAIL


def test_a_changed_payout_report_fails_the_seal(copy):
    base, rec, path = copy
    m = rec["steps"]["seal"]
    spend = json.loads((base / m["dir"] / m["record"]).read_text(encoding="utf-8"))
    inv = (base / m["dir"] / m["record"]).parent / spend["receipt_file"]
    inv.write_bytes(inv.read_bytes() + b"x")
    assert run(path, base)["seal"].status == pf.FAIL


def _seal_file(base: Path, rec: dict, name: str) -> Path:
    m = rec["steps"]["seal"]
    return base / m["dir"] / name


def test_another_salt_fails_the_seal(copy):
    base, rec, path = copy
    m = rec["steps"]["seal"]
    p = _seal_file(base, rec, m["record"] + ".mor.json")
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["salt"] = "00" * 32
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert run(path, base)["seal"].status == pf.FAIL


@pytest.mark.parametrize("change", ["digest", "memo", "height_before_payout", "drop"])
def test_a_seal_list_that_does_not_show_this_seal_fails(copy, change):
    base, rec, path = copy
    m = rec["steps"]["seal"]
    p = _seal_file(base, rec, m["seals"])
    doc = json.loads(p.read_text(encoding="utf-8"))
    s = next(x for x in doc["seals"] if x["txid"] == m["txid"])
    if change == "digest":
        s["digest"] = "ab" * 32
    elif change == "memo":
        s["memo"] = "MOR1|" + "ab" * 32 + "|S"
    elif change == "height_before_payout":  # a seal mined before the payout it names cannot be its record
        s["height"] = rec["steps"]["seal"]["block"] = 4765100
        save(path, rec)
    else:
        doc["seals"] = [x for x in doc["seals"] if x is not s]
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert run(path, base)["seal"].status == pf.FAIL


def test_an_explorer_log_without_the_seal_tx_fails(copy):
    base, rec, path = copy
    m = rec["steps"]["seal"]
    p = _seal_file(base, rec, m["explorer_log"])
    short = f"{m['txid'][:8]}…{m['txid'][-4:]}"
    p.write_text(p.read_text(encoding="utf-8").replace(short, "00000000…0000"), encoding="utf-8")
    assert run(path, base)["seal"].status == pf.FAIL


def test_the_seal_is_recomputed_by_mors_own_code_when_mor_is_next_to_this_repository():
    from tools.path import find_sibling

    mor = find_sibling("mor", "mor/verify.py", "MOR_DIR")
    if mor is None:
        pytest.skip("Mor repository not found next to this one (or $MOR_DIR)")
    st = {s.key: s for s in pf.run_full(pf.RECORD, kit_dir=False, mor_dir=mor)}["seal"]
    assert st.status == pf.PASS, st.evidence
    assert any(e.startswith("PASS Mor's own code") and "SEALED e9b3c847" in e for e in st.evidence)


def test_a_link_to_another_address_fails(copy):
    base, rec, path = copy
    pol = base / rec["steps"]["link"]["policy"]
    doc = json.loads(pol.read_text(encoding="utf-8"))
    doc["payees"][0]["address"] = "utest1" + "q" * 100
    pol.write_text(json.dumps(doc), encoding="utf-8")
    assert run(path, base)["link"].status == pf.FAIL


def test_a_denied_verdict_fails(copy):
    base, rec, path = copy
    v = base / rec["steps"]["link"]["verdict"]
    doc = json.loads(v.read_text(encoding="utf-8"))
    doc["verdict"] = "DENY"
    v.write_text(json.dumps(doc), encoding="utf-8")
    assert run(path, base)["link"].status == pf.FAIL


def test_a_wallet_step_is_not_pass_without_a_device_check(copy):
    base, rec, path = copy
    rec["steps"]["cashier"]["txid"] = rec["steps"]["donation"]["txid"]
    save(path, rec)
    st = run(path, base)["cashier"]
    assert st.status == pf.NOT  # a txid alone does not say it was paid on a device


# --- the saved log -------------------------------------------------------------------------------


def test_the_committed_log_parses_and_matches_a_fresh_run():
    text = pf.LOG.read_text(encoding="utf-8")
    rows = pf.parse_log(text)
    assert [r["n"] for r in rows] == list(range(1, 9))
    steps = pf.run_full(pf.RECORD, kit_dir=False, mor_dir=False)
    assert pf.check_log(text, steps) == []
    rec = json.loads(pf.RECORD.read_text(encoding="utf-8"))
    for r in rows:
        if r["txid"]:
            assert r["txid"] == rec["steps"][r["key"]]["txid"]


def test_a_log_with_a_substituted_txid_is_caught():
    text = pf.LOG.read_text(encoding="utf-8")
    rec = json.loads(pf.RECORD.read_text(encoding="utf-8"))
    real = rec["steps"]["payout"]["txid"]
    fake = text.replace(real, "ef" * 32)
    assert fake != text
    problems = pf.check_log(fake, pf.run_full(pf.RECORD, kit_dir=False, mor_dir=False))
    assert any("payout" in p and "ef" * 32 in p for p in problems)


def test_a_log_that_turns_fail_into_pass_is_caught():
    steps = pf.run_full(pf.RECORD, kit_dir=False, mor_dir=False)
    text = pf.render(steps, "en", evidence=False)
    if not any(s.status == pf.FAIL for s in steps):
        pytest.skip("no FAIL step on record")
    lines = [ln[:-4] + "PASS" if ln.rstrip().endswith(" FAIL") else ln for ln in text.splitlines()]
    assert pf.check_log("\n".join(lines), steps)


def test_render_languages_and_parse_back():
    steps = pf.run_full(pf.RECORD, kit_dir=False, mor_dir=False)
    for lang in ("en", "ru", "kk"):
        text = pf.render(steps, lang)
        assert pf.check_log(text, steps) == []
    assert "НЕ ПРОВЕРЕНО" in pf.render(steps, "ru")


def test_cli_full_json(capsys, monkeypatch):
    monkeypatch.setenv("ZIP321_KIT_DIR", str(ROOT / "no-such-kit"))
    monkeypatch.setenv("MOR_DIR", str(ROOT / "no-such-mor"))
    from tools.path import main

    code = main(["--full", "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert code == (1 if doc["fail"] and not doc["upstream_outage_only"] else 0)
    assert [s["key"] for s in doc["steps"]][:5] == ["link", "donation", "vote", "payout", "seal"]
    assert doc["transactions"] >= 3


def test_an_unsealed_record_is_not_checked_not_pass(copy):
    base, rec, path = copy
    rec["steps"]["seal"]["txid"] = None
    rec["steps"]["seal"]["why"] = "the sealer wallet was stopped"
    save(path, rec)
    st = run(path, base)["seal"]
    assert st.status == pf.NOT
    assert any("the sealer wallet was stopped" in e for e in st.evidence)


def test_a_recorded_upstream_outage_alone_exits_0_but_any_other_fail_exits_1(copy):
    base, rec, path = copy
    steps = list(run(path, base).values())
    rep = next(s for s in steps if s.key == "report")
    others = [s for s in steps if s.key != "report"]
    rep.status, rep.outage = pf.FAIL, True
    for s in others:
        s.status = pf.PASS if s.status == pf.FAIL else s.status
    assert pf.only_outage(steps)
    assert "recorded upstream outage" in pf.render(steps, "en")
    rep.outage = False  # a refusal that is not upstream_unavailable, or a charge: a real FAIL
    assert not pf.only_outage(steps)
    assert pf.render(steps, "en").splitlines()[-1].startswith("FULL PATH FAIL")
    rep.outage = True
    others[0].status = pf.FAIL  # an outage does not cover a failure of another step
    assert not pf.only_outage(steps)
