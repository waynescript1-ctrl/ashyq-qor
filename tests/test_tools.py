"""python -m tools: doctor, demo, bench, i18n, secrets."""

import json
import os
from pathlib import Path

import pytest

from tools import a11y_check, bench, demo, doctor, i18n_check, secrets_scan
from tools.__main__ import main as tools_main
from tools.report import Check, emit

ROOT = Path(__file__).resolve().parent.parent


def test_emit_exit_codes(capsys):
    assert emit([Check("PASS", "a"), Check("WARN", "b")]) == 0
    assert emit([Check("PASS", "a"), Check("FAIL", "b")]) == 1
    capsys.readouterr()
    assert emit([Check("PASS", "a")], as_json=True) == 0
    assert json.loads(capsys.readouterr().out) == [{"status": "PASS", "name": "a", "detail": ""}]


def test_doctor_has_no_failures_here(tmp_path, monkeypatch):
    real_data_check = doctor.check_data_dir

    def data_check_in_tmp():  # the write probe goes to a temp data/, never the repo's real one
        with monkeypatch.context() as m:
            m.setattr(doctor, "ROOT", tmp_path)
            return real_data_check()

    monkeypatch.setattr(doctor, "check_data_dir", data_check_in_tmp)
    checks = doctor.run_checks(port=1)  # port 1: nothing to bind, just reported
    assert (tmp_path / "data").is_dir() and not (tmp_path / "data" / ".doctor-probe").exists()
    names = {c.name for c in checks}
    assert {"Python", "deps: requirements.txt", "public UFVK (infra/fund.ufvk.txt)",
            "page loads nothing from third parties", "no secret files tracked"} <= names
    assert not [c for c in checks if c.status == "FAIL"], [c for c in checks if c.status == "FAIL"]


def test_doctor_reads_pins():
    p = doctor.pins(ROOT / "requirements.txt")
    assert p["fastapi"] and p["qrcode"]


def test_doctor_flags_external_page_assets(tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<script src="https://cdn.example/x.js"></script>', encoding="utf-8")
    monkeypatch.setattr(doctor, "ROOT", tmp_path)
    assert doctor.check_page().status == "FAIL"


def test_doctor_zecd_skipped_when_not_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("ZECD_URL", raising=False)
    monkeypatch.delenv("ZECD_RPC_PASSWORD", raising=False)
    monkeypatch.setattr(doctor, "ROOT", tmp_path)
    assert doctor.check_zecd().status == "SKIP"


def test_secret_patterns_are_caught():
    # built at runtime so this file itself never matches the scanner
    sapling = "secret-extended-key-" + "test1" + "q" * 40
    pem = "-----BEGIN " + "PRIVATE KEY-----"
    tg = "1234567890:" + "AA" + "b" * 33
    assert secrets_scan.scan_text(sapling) == ["Zcash Sapling spending key"]
    assert secrets_scan.scan_text(pem) == ["PEM private key"]
    assert secrets_scan.scan_text(tg) == ["Telegram bot token"]
    assert secrets_scan.scan_text("uviewtest1" + "q" * 400) == []


@pytest.mark.parametrize("path,bad", [
    (".env", True), ("infra/.env", True), ("bot/prod.env", True), ("wallets/fund/x", True),
    ("data/ashyq.sqlite", True), ("a/fund.seed", True), ("donor.mnemonic", True),
    (".env.example", False), ("bot/env.example", False), ("infra/fund.ufvk.txt", False), ("core/memo.py", False),
])
def test_forbidden_files(path, bad):
    assert secrets_scan.forbidden(path) is bad


def test_secret_scan_of_a_tree(tmp_path):
    (tmp_path / "infra").mkdir()
    (tmp_path / "infra" / "fund.ufvk.txt").write_text("uviewtest1abc", encoding="ascii")
    (tmp_path / "leak.py").write_text("K = '" + "secret-extended-key-" + "main1" + "z" * 40 + "'", encoding="utf-8")
    checks = secrets_scan.scan(tmp_path, ["leak.py", ".env", "infra/fund.ufvk.txt"])
    status = {c.name: c.status for c in checks}
    assert status == {"no secret files tracked": "FAIL", "no secrets inside tracked files": "FAIL",
                      "published key is a viewing key": "PASS"}


def test_repository_has_no_secrets():
    assert all(c.status == "PASS" for c in secrets_scan.scan())


def test_i18n_complete_for_page_and_bot():
    checks = i18n_check.run_checks()
    assert not [c for c in checks if c.status != "PASS"], [c for c in checks if c.status != "PASS"]


def test_i18n_parser_reads_every_language():
    t = i18n_check.parse_web_i18n((ROOT / "web" / "i18n.js").read_text(encoding="utf-8"))
    assert set(t) == {"kk", "ru", "en"} and len(t["en"]) > 100
    assert t["kk"]["brand"] == "Ашық қор"


def test_i18n_catches_gaps():
    table = {"kk": {"a": "Сәлем {n}", "b": "x"}, "ru": {"a": "Привет {n}", "b": ""},
             "en": {"a": "Hi {m}", "b": "y", "c": "Привет"}}
    bad = {c.name.split(": ", 1)[1]: c.status for c in i18n_check.check_table("t", table)}
    assert bad["every key in kk, ru, en"] == "FAIL" and bad["no empty strings"] == "FAIL"
    assert bad["same {placeholders}"] == "FAIL" and bad["English has no Cyrillic"] == "WARN"


def test_bench_quick_numbers_are_sane():
    s = bench.bench_sync(300)
    assert s["first_inserted"] == 300 and s["rescan_unchanged"] == 300
    t = bench.bench_tally(200, 10)
    assert t["votes"] == 200 and t["spam_rejected"] == 200 and t["valid_votes"] == 200
    p = bench.bench_page()
    assert "web/index.html" in p["files"] and "web/app.js" in p["files"] and p["third_party_requests"] == 0
    text = bench.render({"machine": "m", "python": "3", "sync": s, "tally": t, "page": p})
    assert "| Tally 200 vote memos from 10 donors, cold |" in text


def test_demo_prepares_a_fresh_labelled_database(tmp_path, capsys, monkeypatch):
    db = tmp_path / "d" / "demo.sqlite"
    db.parent.mkdir()
    (db.parent / "demo.sqlite-wal").write_text("old", encoding="ascii")
    for k in ("CHAIN", "ASHYQ_DB", "MOCK_AUTOPAY", "SYNC_INTERVAL", "MOCK_FLAGGED_SPENDS"):
        monkeypatch.setenv(k, os.environ.get(k, ""))
    assert demo.main(["--dry-run", "--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert "DEMO DATA" in out and "aigerim" in out and not (db.parent / "demo.sqlite-wal").exists()
    assert os.environ["CHAIN"] == "mock" and os.environ["ASHYQ_DB"] == str(db)


def test_demo_labels_the_flagged_spends_moment_as_mock(tmp_path, capsys, monkeypatch):
    for k in ("CHAIN", "ASHYQ_DB", "MOCK_AUTOPAY", "SYNC_INTERVAL", "MOCK_FLAGGED_SPENDS"):
        monkeypatch.setenv(k, os.environ.get(k, ""))
    assert demo.main(["--dry-run", "--db", str(tmp_path / "d.sqlite")]) == 0
    out = capsys.readouterr().out
    assert "MOCK MOMENT" in out and "before_finality" in out and "not_approved" in out
    assert os.environ["MOCK_FLAGGED_SPENDS"] == "1"
    monkeypatch.setenv("MOCK_FLAGGED_SPENDS", "")
    assert demo.main(["--dry-run", "--plain", "--db", str(tmp_path / "e.sqlite")]) == 0
    assert "MOCK MOMENT" not in capsys.readouterr().out and os.environ["MOCK_FLAGGED_SPENDS"] == ""


def test_tools_dispatch(capsys):
    assert tools_main(["--help"]) == 0
    assert "doctor" in capsys.readouterr().out
    assert tools_main(["nope"]) == 2
    assert tools_main(["secrets"]) == 0


def test_a11y_all_checks_pass():
    checks = a11y_check.run_checks()
    assert not [c for c in checks if c.status != "PASS"], [c for c in checks if c.status != "PASS"]


def test_contrast_math():
    assert round(a11y_check.contrast("#000000", "#FFFFFF"), 1) == 21.0
    assert a11y_check.contrast("#777777", "#FFFFFF") < 4.5 < a11y_check.contrast("#595959", "#FFFFFF")


def test_a11y_catches_problems():
    bad = {c.name: c.status for c in a11y_check.check_templates('<input id="x"> <img src="a.png">')}
    assert bad["form fields have labels"] == "FAIL" and bad["images have alt text"] == "FAIL"
    ok = {c.name: c.status for c in a11y_check.check_templates('<label for="x">X</label><input id="x"><img alt="" src="a">')}
    assert ok["form fields have labels"] == "PASS" and ok["images have alt text"] == "PASS"
    html = {c.name: c.status for c in a11y_check.check_html('<meta name="viewport" content="width=device-width, user-scalable=no">')}
    assert html["zoom not blocked"] == "FAIL" and html["page language set"] == "FAIL"


def test_readme_placeholders_flag_comments_and_if_any_slots():
    ok = "x <!--n:tests_passed-->1<!--/n--> y\n<!--timeline:begin-->\n<!--timeline:end-->\n"
    assert doctor.readme_placeholders(ok) == []
    left = doctor.readme_placeholders(ok + "- Name: A <!-- full name as registered -->\n- Name: (second member, if any)\n<owner>")
    assert "<owner>" in left and "(second member, if any)" in left and any("full name" in x for x in left)
