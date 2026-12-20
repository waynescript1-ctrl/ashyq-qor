"""python -m tools report-check: a treasurer's written report against every outgoing payment."""

import json
from pathlib import Path

import pytest

from tools import report_check as rc
from tools.__main__ import main as tools_main

ROOT = Path(__file__).resolve().parent.parent
EX = ROOT / "docs" / "examples"
T = {k: k * 64 for k in "abcdef"}


def _spends():
    return [rc.Spend(T["a"], 100, 3010000, "2026-12-19", "food", 1, "invoice 12: 30 kg dry food"),
            rc.Spend(T["b"], 101, 160000, "2026-12-19", "lamps", 5, "invoice 41: 4 desk lamps"),
            rc.Spend(T["c"], 102, 160000, "2026-12-20", "club", 7, "invoice 61: robot kit"),
            rc.Spend(T["d"], None, 110000, "2026-12-20", "books", 4, "M2|invoice 32: other 15 books")]


def _report(tmp_path, rows, name="r.csv"):
    p = tmp_path / name
    p.write_text("date,amount,currency,campaign,payee,purpose,txid\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return p


def _verdicts(tmp_path, rows, spends=None):
    return [(v.verdict, v.line.n if v.line else None, v.spend.txid[0] if v.spend else None)
            for v in rc.check(_report(tmp_path, rows), spends or _spends(), rate={"kzt_per_zec": 313296})]


HONEST = ['2026-12-19,0.0301,ZEC,food,Shop,"dry food, invoice 12",',
          '2026-12-19,0.0016,ZEC,lamps,Shop,"desk lamps, invoice 41",',
          '2026-12-20,0.0016,ZEC,club,Shop,"robot kit, invoice 61",',
          '2026-12-20,0.0011,ZEC,books,Shop,"other 15 books, invoice 32",']


def test_honest_report_all_matched(tmp_path):
    assert _verdicts(tmp_path, HONEST) == [("MATCHED", 1, "a"), ("MATCHED", 2, "b"), ("MATCHED", 3, "c"), ("MATCHED", 4, "d")]


def test_equal_amounts_go_to_the_right_invoice(tmp_path):
    # robot kit listed first: the two 0.0016 payments still pair by invoice number
    rows = [HONEST[2], HONEST[1], HONEST[0], HONEST[3]]
    assert [v[2] for v in _verdicts(tmp_path, rows)] == ["c", "b", "a", "d"]


def test_inflated_line_is_amount_differs(tmp_path):
    rows = [*HONEST[:1], '2026-12-19,0.0026,ZEC,lamps,Shop,"desk lamps, invoice 41",', *HONEST[2:]]
    vs = rc.check(_report(tmp_path, rows), _spends())
    v = vs[1]
    assert (v.verdict, v.spend.txid[0], v.delta_zat) == ("AMOUNT DIFFERS", "b", 100000)


def test_invented_line_is_not_on_chain(tmp_path):
    rows = [*HONEST, '2026-12-20,0.0045,ZEC,club,Paint shop,"paint, invoice 63",']
    assert _verdicts(tmp_path, rows)[-1] == ("NOT ON CHAIN", 5, None)


def test_hidden_payment_is_unreported(tmp_path):
    assert _verdicts(tmp_path, HONEST[:3])[-1] == ("UNREPORTED SPEND", None, "d")


def test_same_payment_twice_is_duplicate(tmp_path):
    rows = [*HONEST, HONEST[0]]
    assert _verdicts(tmp_path, rows)[-1] == ("DUPLICATE CLAIM", 5, "a")


def test_duplicate_with_other_amount_is_still_duplicate(tmp_path):
    rows = [*HONEST, '2026-12-21,0.02,ZEC,food,Shop,"dry food again, invoice 12",']
    assert _verdicts(tmp_path, rows)[-1] == ("DUPLICATE CLAIM", 5, "a")


def test_txid_column(tmp_path):
    rows = [f'2026-12-19,0.0301,ZEC,,,,{T["a"][:12]}', f'2026-12-19,0.5,ZEC,,,,{T["b"]}',
            f'2026-12-19,0.0301,ZEC,,,,{T["a"]}', f'2026-12-19,0.1,ZEC,,,,{"9" * 64}']
    assert [v[0] for v in _verdicts(tmp_path, rows)[:4]] == ["MATCHED", "AMOUNT DIFFERS", "DUPLICATE CLAIM", "NOT ON CHAIN"]


def test_tenge_within_tolerance(tmp_path):
    # 0.0016 ZEC at 313296 ₸/ZEC = 501.27 ₸; 500 ₸ is within 2 %, 600 ₸ is not
    ok = _verdicts(tmp_path, ['2026-12-19,500,₸,lamps,Shop,"desk lamps, invoice 41",'])
    assert ok[0] == ("MATCHED", 1, "b")
    bad = _verdicts(tmp_path, ['2026-12-19,600 ₸,,lamps,Shop,"desk lamps, invoice 41",'])
    assert bad[0][0] == "AMOUNT DIFFERS"


def test_markdown_and_json_reports(tmp_path):
    md = tmp_path / "r.md"
    md.write_text("# Q4\n\n| Date | Amount | Payee | Purpose |\n|---|---:|---|---|\n"
                  "| 2026-12-19 | 0.0301 ZEC | Shop | invoice 12 |\n", encoding="utf-8")
    js = tmp_path / "r.json"
    js.write_text(json.dumps({"lines": [{"date": "2026-12-19", "amount": "0.0016", "purpose": "invoice 41"}]}),
                  encoding="utf-8")
    assert rc.check(md, _spends())[0].verdict == "MATCHED"
    v = rc.check(js, _spends())[0]
    assert (v.verdict, v.spend.txid[0]) == ("MATCHED", "b")


def test_fund_notes_are_not_spends():
    from core.models import LedgerTx

    def row(txid, memo, zat, d="out"):
        return LedgerTx(txid, None, d, zat, memo, None, "", 5, 1, "2026-12-19T00:00:00")
    rows = [row(T["a"], "AQ1|x|PROP|P1|" + "ab" * 32, 10000), row(T["b"], "AQ1|x|OUT|P1|invoice 1", 50000),
            row(T["c"], "", 70000), row(T["d"], "AQ1|x|05VA0QHP|hi", 90000, "in")]
    spends, notes = rc.spends_from_rows(rows, "testnet")
    assert [s.txid[0] for s in spends] == ["b", "c"] and notes == 1
    assert spends[0].link == f"https://testnet.cipherscan.app/tx/{T['b']}"


def test_bad_input(tmp_path, capsys):
    p = _report(tmp_path, ['2026-12-19,lots,ZEC,,,,'])
    assert tools_main(["report-check", str(p)]) == 2
    assert "not a number" in capsys.readouterr().err
    assert tools_main(["report-check", str(_report(tmp_path, HONEST)), "--fund", "no-such-run"]) == 2


def test_committed_honest_example_passes(capsys):
    assert tools_main(["report-check", str(EX / "treasurer-report-honest.csv")]) == 0
    out = capsys.readouterr().out
    assert "report lines 9: MATCHED 9" in out and out.rstrip().endswith("every payment is in the report")


def test_committed_padded_example_caught_exactly(capsys):
    assert tools_main(["report-check", str(EX / "treasurer-report-padded.csv"), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["totals"]["counts"] == {"MATCHED": 7, "AMOUNT DIFFERS": 1, "NOT ON CHAIN": 1, "UNREPORTED SPEND": 1}
    bad = {v["verdict"]: v for v in doc["verdicts"] if v["verdict"] != "MATCHED"}
    assert bad["AMOUNT DIFFERS"]["spend"]["txid"].startswith("9901037c")  # invoice 41, 0.0016 claimed as 0.0026
    assert bad["AMOUNT DIFFERS"]["delta_zat"] == 100000
    assert bad["NOT ON CHAIN"]["line"]["purpose"].endswith("invoice 63")
    assert bad["UNREPORTED SPEND"]["spend"]["txid"].startswith("149999e3")  # invoice 32, 0.0011 ZEC
    assert doc["totals"]["claimed_without_payment_zat"] == 450000 and doc["totals"]["unreported_zat"] == 110000


def test_committed_run_record_is_current():
    rec = (ROOT / "docs" / "runs" / "report-check-2026-12-20.txt").read_text(encoding="utf-8")
    assert "PASS: every line is a real payment" in rec and "FAIL: 3 of 10 items do not reconcile" in rec


@pytest.mark.parametrize("fund", ["live-run-6", "full-path"])
def test_other_committed_runs_load(fund):
    spends, notes, _ = rc.load_spends(fund)
    assert spends and notes and all(s.amount_zat > 0 for s in spends)
