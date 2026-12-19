"""The ZIP 1016 quarterly round on demo data (python -m tools club ccf) and the quarterly transparency
report (python -m tools quarterly)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from tools import club, quarterly

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def round_en():
    lines: list[str] = []
    r = club.CcfRound("en", lines.append)
    res = r.run()
    return r, res, lines


def test_ccf_round_ends_with_audit_pass_and_the_expected_decisions(round_en):
    _, res, lines = round_en
    assert res["ok"] and res["passed"] == res["checks"] == 24
    st = {pid: t["status"] for pid, t in res["tallies"].items()}
    assert st == {1: "approved", 2: "vetoed", 3: "no_quorum", 4: "approved"}
    fl = {pid: t["flags"] for pid, t in res["tallies"].items()}
    assert fl == {1: ["voted_before_review_end"], 2: [], 3: [], 4: ["milestone_overdue"]}
    t3 = res["tallies"][3]
    assert (t3["yes_zat"], t3["abstain_zat"], t3["quorum_zat"]) == (1_000_000, 2_000_000, club.CCF_QUORUM_ZAT)
    p1 = res["tallies"][1]
    assert [v["status"] for v in p1["votes"]][0] == "voted_before_review_end"
    assert p1["milestones"][0]["report"]["block_height"] < next(
        s["block_height"] for s in p1["spends"] if s.get("milestone") == 2)
    assert res["tallies"][2]["veto"]["digest"] and res["tallies"][2]["spends"] == []
    text = "\n".join(lines)
    assert text.startswith("DEMO DATA") and "AUDIT PASS 24/24" in text and "milestone_overdue" in text
    assert "AQ1|community-fund|VETO|P2|" in text


@pytest.mark.parametrize("lang", ["kk", "ru"])
def test_ccf_round_in_other_languages_gives_the_same_result(lang, round_en):
    lines: list[str] = []
    res = club.run_ccf(lang, lines.append)
    assert res["ok"] and res["tallies"] == round_en[1]["tallies"]
    assert lines[0].startswith("ДЕМО") and "PASS 24/24" in "\n".join(lines)


def _q(r, from_h=None, to_h=None):
    return quarterly.quarterly(r.chain.list_transactions(), [club.CCF_SLUG], r.proposals, r.tip,
                               r.start if from_h is None else from_h, r.tip if to_h is None else to_h,
                               {club.CCF_SLUG: r.rule}, "demo")


def test_quarterly_report_has_incoming_decisions_payouts_flags(round_en):
    r, _, _ = round_en
    q = _q(r)
    assert q["ok"] and q["incoming"][club.CCF_SLUG]["donations"] == 6
    assert [(d["proposal"], d["status"]) for d in q["decisions"]] == [(1, "approved"), (2, "vetoed"),
                                                                      (3, "no_quorum"), (4, "approved")]
    grants = [(p["proposal"], p["milestone"], p["amount_zat"]) for p in q["payouts"] if not p.get("kind")]
    assert grants == [(1, 1, 3_000_000), (1, 2, 3_000_000), (4, 1, 2_000_000)]
    assert {p.get("kind") for p in q["payouts"]} == {None, "anchor", "veto", "report"}
    assert {(f["proposal"], f["flag"]) for f in q["flags"]} == {(1, "voted_before_review_end"),
                                                               (4, "milestone_overdue")}
    md = quarterly.to_markdown(q)
    for part in ("## Incoming", "## Decisions", "## Payouts", "## Milestone reports", "## Flags", "AUDIT PASS 24/24",
                 "ZIP 1014", "`milestone_overdue`"):
        assert part in md
    rows = list(csv.DictReader(io.StringIO(quarterly.to_csv(q))))
    assert {r_["section"] for r_ in rows} == {"incoming", "decision", "payout", "milestone", "flag"}
    assert rows[0].keys() == set(quarterly.CSV_COLUMNS)


def test_quarterly_window_and_files_are_deterministic(round_en, tmp_path):
    r, _, _ = round_en
    late = _q(r, from_h=r.proposals[0].deadline_height + 1)
    # after the deadline only the veto is a decision of this window, and no new money came in
    assert [d["proposal"] for d in late["decisions"]] == [2] and late["incoming"] == {}
    a = quarterly.write(_q(r), tmp_path / "a")
    b = quarterly.write(_q(r), tmp_path / "b")
    assert [p.read_bytes() for p in a] == [p.read_bytes() for p in b]
    assert a[0].name == f"quarterly-{r.start}-{r.tip}.md"


def test_quarterly_cli_on_the_run2_export(tmp_path, capsys):
    rc = quarterly.main(["--from-export", str(ROOT / "docs/runs/live-run-2.audit.json"),
                         "--fund", str(ROOT / "docs/runs/live-run-2.fund.json"), "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0 and "1 decisions" in out and "AUDIT PASS 8/8" in out
    md = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert "| approved | 0.03000000 | 0.02000000 |" in md and "- none" in md


def test_quarterly_cli_default_is_the_ccf_round(tmp_path, capsys):
    assert quarterly.main(["--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "AUDIT PASS 24/24" in out and "P4: milestone_overdue" in out
    assert len(list(tmp_path.glob("quarterly-*.csv"))) == 1


def test_zip1016_option_applies_the_rule_to_a_source(tmp_path, capsys):
    export = str(ROOT / "docs/runs/live-run-2.audit.json")
    fund = str(ROOT / "docs/runs/live-run-2.fund.json")
    # quorum 1 ZEC: run 2 had 0.05 ZEC of weight, so under this rule P1 does not pass and its spend is flagged
    assert quarterly.main(["--from-export", export, "--fund", fund, "--out", str(tmp_path),
                           "--zip1016", "100000000:0"]) == 1
    assert "AUDIT FAIL" in capsys.readouterr().out
    md = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert "| no_quorum |" in md and "Rule `zip1016`" in md and "`not_approved`" in md
    with pytest.raises(SystemExit):
        quarterly.main(["--from-export", export, "--out", str(tmp_path), "--zip1016", "lots"])
    capsys.readouterr()
