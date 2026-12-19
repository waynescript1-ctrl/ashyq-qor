"""python -m tools path --live: the live testnet path (docs/runs/path-live.json) checked offline, and a changed
record, export, report or sealed file fails."""

from __future__ import annotations

import json
import shutil
import socket
from pathlib import Path

import pytest

from core.audit import canonical_json, sha256_hex
from tools import path as P

RECORD = P.LIVE_RECORD
DONATION = "37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No network in these tests, and no sibling repositories unless a test asks for them."""
    def refuse(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("ZIP321_KIT_DIR", "/nonexistent-zip321-kit")
    monkeypatch.setenv("MOR_DIR", "/nonexistent-mor")
    monkeypatch.setattr(P.importlib.util, "find_spec", lambda name: None)


def _record() -> dict:
    return json.loads(RECORD.read_text(encoding="utf-8"))


def _copy(tmp_path: Path, change=None) -> tuple[Path, Path]:
    """A copy of the record and every file it names under tmp_path (the base): change(record, base) edits it."""
    live = _record()
    f = live["fund"]
    for rel in (f["export"], f["audit_view"], f["quarterly"]["md"], f["quarterly"]["csv"]):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(P._git_bytes((P.ROOT / rel).read_bytes()))
    shutil.copytree(P.ROOT / live["seal"]["dir"], tmp_path / live["seal"]["dir"])
    if change:
        change(live, tmp_path)
    rec = tmp_path / "path-live.json"
    rec.write_text(json.dumps(live), encoding="utf-8")
    return rec, tmp_path


def _statuses(steps):
    return [s.status for s in steps]


def _step(steps, n):
    return next(s for s in steps if s.n == n)


# --- the committed record ---------------------------------------------------------------


def test_live_path_on_the_committed_record_offline():
    steps = P.run_live(RECORD, kit_dir=False, mor_dir=False)
    assert _statuses(steps) == ["SKIP", "SEPARATE", "SEPARATE", "PASS", "PASS"], [s.evidence for s in steps]
    text = "\n".join(e for s in steps for e in s.evidence)
    for needle in (DONATION[:16], "block 4763020", "115X5DVS", "auyl-mektep raised 1640000 zat",
                   "AUDIT PASS 4/4", "recomputes byte for byte", "664ba365f4461601", "block 4763093",
                   "7001c6198300ff77", "29e605fdb89f5eef", "286738d738a5", "e38f2f65851a"):
        assert needle in text, needle


def test_the_name_step_is_a_check_not_a_payment():
    s = _step(P.run_live(RECORD, kit_dir=False, mor_dir=False), 3)
    assert s.status == "SEPARATE"
    assert any("a check, not a payment" in e for e in s.evidence)
    assert any("zcashme-profile-check" in e for e in s.evidence)


def test_record_matches_the_link_file_fields():
    live = _record()
    from core.zip321 import parse_uri

    p = parse_uri(live["link"]["uri"])[0]
    assert (p.address, p.amount_zat, p.memo_text) == (live["link"]["address"], live["donation"]["amount_zat"],
                                                      live["donation"]["memo"])


def test_live_with_the_real_siblings_when_they_are_next_to_this_repo(monkeypatch):
    monkeypatch.delenv("ZIP321_KIT_DIR")
    monkeypatch.delenv("MOR_DIR")
    kit = P.find_sibling("zip321-kit", "zip321/lint.py", "ZIP321_KIT_DIR")
    mor = P.find_sibling("mor", "mor/verify.py", "MOR_DIR")
    if kit is None or mor is None:
        pytest.skip("zip321-kit or mor is not next to this checkout")
    steps = P.run_live(RECORD, kit_dir=kit, mor_dir=mor)
    assert _statuses(steps) == ["PASS", "SEPARATE", "SEPARATE", "PASS", "PASS"]
    assert sum("python -m mor verify: IN BATCH" in e for e in _step(steps, 5).evidence) == 4


# --- changed records fail ---------------------------------------------------------------


def test_a_copy_passes_like_the_original(tmp_path):
    rec, base = _copy(tmp_path)
    steps = P.run_live(rec, base=base, kit_dir=False, mor_dir=False)
    assert _statuses(steps) == ["SKIP", "SEPARATE", "SEPARATE", "PASS", "PASS"], [s.evidence for s in steps]


def test_another_amount_fails_link_wallet_and_fund(tmp_path):
    rec, base = _copy(tmp_path, lambda d, b: d["donation"].update(amount_zat=300_000))
    steps = P.run_live(rec, base=base, kit_dir=False, mor_dir=False)
    assert _step(steps, 2).status == "FAIL" and _step(steps, 4).status == "FAIL"


def test_a_link_to_another_address_than_the_record_names_fails(tmp_path):
    rec, base = _copy(tmp_path, lambda d, b: d["link"].update(address=d["link"]["address"][:-4] + "qqqq"))
    s = _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 1)
    assert s.status == "FAIL" and "another address" in s.evidence[-1]


def test_a_name_step_that_does_not_say_it_sent_nothing_fails(tmp_path):
    rec, base = _copy(tmp_path, lambda d, b: d["name"].pop("paid"))
    assert _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 3).status == "FAIL"


def test_an_export_changed_after_export_fails(tmp_path):
    def change(d, b):
        p = b / d["fund"]["export"]
        doc = json.loads(p.read_text(encoding="utf-8"))
        next(r for r in doc["rows"] if r["txid"] == DONATION)["amount_zat"] = 2_000_000
        p.write_text(json.dumps(doc), encoding="utf-8")

    rec, base = _copy(tmp_path, change)
    steps = P.run_live(rec, base=base, kit_dir=False, mor_dir=False)
    assert steps[0].status == "FAIL" and "rows_sha256" in steps[0].evidence[0]


def test_an_export_without_the_donation_fails(tmp_path):
    def change(d, b):
        p = b / d["fund"]["export"]
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["rows"] = [r for r in doc["rows"] if r["txid"] != DONATION]
        doc["rows_sha256"] = sha256_hex(canonical_json(doc["rows"]))
        p.write_text(json.dumps(doc), encoding="utf-8")

    rec, base = _copy(tmp_path, change)
    steps = P.run_live(rec, base=base, kit_dir=False, mor_dir=False)
    assert [_step(steps, n).status for n in (1, 2, 4, 5)] == ["FAIL", "FAIL", "FAIL", "FAIL"]
    assert any("path-live.audit.json differs from its sealed copy" in e for e in _step(steps, 5).evidence)


def test_a_wrong_campaign_total_fails(tmp_path):
    rec, base = _copy(tmp_path, lambda d, b: d["fund"].update(campaign_raised_zat=1_440_000))
    s = _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 4)
    assert s.status == "FAIL" and any(e.startswith("FAIL audit as of block") for e in s.evidence)


def test_an_edited_quarterly_report_fails_and_differs_from_the_seal(tmp_path):
    def change(d, b):
        p = b / d["fund"]["quarterly"]["md"]
        p.write_bytes(p.read_bytes().replace(b"0.00200000", b"0.00300000"))

    rec, base = _copy(tmp_path, change)
    steps = P.run_live(rec, base=base, kit_dir=False, mor_dir=False)
    s = _step(steps, 4)
    assert s.status == "FAIL" and any("differs from a recomputation" in e for e in s.evidence)
    assert _step(steps, 5).status == "FAIL"


def test_a_missing_cashier_payment_fails(tmp_path):
    rec, base = _copy(tmp_path, lambda d, b: d["also_paid"][0].update(txid="00" * 32))
    assert _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 4).status == "FAIL"


def test_a_changed_sealed_document_fails(tmp_path):
    def change(d, b):
        p = b / d["seal"]["dir"] / "documents" / "path-live.audit.txt"
        p.write_bytes(p.read_bytes() + b"\n")

    rec, base = _copy(tmp_path, change)
    s = _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 5)
    assert s.status == "FAIL" and any("path-live.audit.txt: changed since it was sealed" in e for e in s.evidence)


def test_a_seal_of_another_transaction_fails(tmp_path):
    rec, base = _copy(tmp_path, lambda d, b: d["seal"].update(txid="85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d"))
    assert _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 5).status == "FAIL"


def test_a_seal_before_the_donation_fails(tmp_path):
    def change(d, b):
        m = b / d["seal"]["dir"] / "manifest.json"
        doc = json.loads(m.read_text(encoding="utf-8"))
        doc["block"] = 4763000
        m.write_text(json.dumps(doc), encoding="utf-8")
        d["seal"]["block"] = 4763000

    rec, base = _copy(tmp_path, change)
    s = _step(P.run_live(rec, base=base, kit_dir=False, mor_dir=False), 5)
    assert s.status == "FAIL" and any(e.startswith("FAIL period") for e in s.evidence)


def test_not_a_live_record(tmp_path):
    rec = tmp_path / "x.json"
    rec.write_text(json.dumps({"format": "something/1"}), encoding="utf-8")
    steps = P.run_live(rec)
    assert len(steps) == 1 and steps[0].status == "FAIL"


# --- the command ------------------------------------------------------------------------


def test_cli_live_json_and_exit_code(capsys):
    assert P.main(["--live", str(RECORD), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["failed"] == 0 and out["live"].endswith("path-live.json")
    assert [s["status"] for s in out["steps"]] == ["SKIP", "SEPARATE", "SEPARATE", "PASS", "PASS"]


@pytest.mark.parametrize("lang", P.LANGS)
def test_cli_live_languages(capsys, lang):
    assert P.main(["--live", str(RECORD), "--lang", lang]) == 0
    out = capsys.readouterr().out
    assert out.startswith(P.T[lang]["head_live"]) and P.T[lang]["t4_live"] in out


def test_cli_live_missing_record_exits_one(tmp_path, capsys):
    assert P.main(["--live", str(tmp_path / "none.json")]) == 1
    assert "PATH FAIL" in capsys.readouterr().out
