"""Student club voting on demo data (tools/club.py): the four starter steps end to end, and the budget rule."""

from __future__ import annotations

import pytest

from tools import club


def _t(pid: int, amount: int, yes: int, no: int, status: str = "approved") -> dict:
    return {"proposal": {"id": pid, "amount_zat": amount}, "yes_zat": yes, "no_zat": no, "status": status}


def test_allocate_funds_from_the_top_and_skips_what_does_not_fit():
    plan = club.allocate([_t(1, 60, 50, 10), _t(2, 50, 40, 20), _t(3, 30, 30, 20)], 100)
    assert plan["funded"] == [1, 3]
    assert {r["id"]: r["result"] for r in plan["rows"]} == {1: "funded", 2: "does_not_fit", 3: "funded"}
    assert plan["left_zat"] == 10


def test_allocate_only_funds_approved_and_closed_proposals():
    plan = club.allocate([_t(1, 10, 90, 100, "rejected"), _t(2, 10, 5, 0, "open"), _t(3, 10, 1, 0),
                          _t(4, 10, 50, 1, "no_quorum")], 1000)
    res = {r["id"]: r["result"] for r in plan["rows"]}
    assert plan["funded"] == [3]
    assert res == {1: "not_approved", 2: "open", 3: "funded", 4: "not_approved"}


def test_allocate_tie_rule_is_deterministic():
    # same yes weight: larger yes - no first, then the smaller amount, then the lower id
    rows = [_t(4, 40, 30, 10), _t(3, 40, 30, 10), _t(2, 20, 30, 10), _t(1, 40, 30, 0)]
    for order in (rows, rows[::-1], rows[1:] + rows[:1]):
        assert [r["id"] for r in club.allocate(order, 1000)["rows"]] == [1, 2, 3, 4]
    assert club.allocate(rows, 60)["funded"] == [1, 2]


def test_allocate_budget_edges():
    assert club.allocate([_t(1, 10, 5, 0)], 10)["funded"] == [1]  # exactly fits
    assert club.allocate([_t(1, 10, 5, 0)], 0)["funded"] == []
    assert club.allocate([], 5) == {"budget_zat": 5, "rows": [], "funded": [], "left_zat": 5}
    with pytest.raises(ValueError):
        club.allocate([], -1)


def test_every_text_is_in_kk_ru_en():
    for key, per in club.T.items():
        assert set(per) == {"kk", "ru", "en"} and all(v.strip() for v in per.values()), key


def test_demo_runs_the_four_steps_and_the_audit_passes():
    lines: list[str] = []
    r = club.run_demo(6, "en", out=lines.append)
    text = "\n".join(lines)
    assert r["ok"] and r["passed"] == r["checks"] >= 16
    assert text.startswith("DEMO DATA")
    t = r["tally"]
    assert t["status"] == "approved" and t["finalized"] and not t["flags"]
    assert t["yes_zat"] == 5 * club.DUES_ZAT and t["no_zat"] == club.DUES_ZAT
    assert [v["status"] for v in t["votes"]].count("replaced") == 1  # the member who changed their mind
    assert all(m["spent_zat"] == m["amount_zat"] for m in t["milestones"]) and len(t["milestones"]) == 2
    assert t["proposal"]["disclosure_en"] and t["anchor"]["matches"]
    assert "cannot vote" in text and "no_weight" in text  # the member without dues is refused by the API
    assert "before_finality, so we wait" in text
    # every spend is mined after deadline + FINALITY_DEPTH
    assert all(s["block_height"] > t["proposal"]["deadline_height"] + 10 for s in t["spends"])


@pytest.mark.parametrize("lang,banner", [("kk", "ДЕМО ДЕРЕКТЕР"), ("ru", "ДЕМО-ДАННЫЕ")])
def test_demo_speaks_kazakh_and_russian(lang, banner):
    lines: list[str] = []
    r = club.run_demo(3, lang, out=lines.append)
    assert r["ok"] and lines[0].startswith(banner)
    assert sum(1 for x in lines if "ZEC" in x) > 5


def test_budget_round_funds_the_top_until_the_budget_runs_out():
    lines: list[str] = []
    r = club.run_budget(6, "en", out=lines.append)
    assert r["ok"]
    assert r["plan"]["funded"] == [1, 3]
    assert {x["id"]: x["result"] for x in r["plan"]["rows"]}[2] == "does_not_fit"
    spent = {t["proposal"]["id"]: t["spent_zat"] for t in r["tallies"]}
    assert spent[2] == 0 and spent[1] == r["tallies"][0]["proposal"]["amount_zat"]
    assert sum(spent.values()) <= r["plan"]["budget_zat"]
    # one key chain per member across proposals: every vote counted (none stale)
    assert all(v["status"] == "counted" for t in r["tallies"] for v in t["votes"])


def test_cli(capsys):
    from tools.__main__ import main

    assert main(["club", "demo", "--members", "3", "--lang", "ru"]) == 0
    assert "AUDIT PASS" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["club", "demo", "--members", "2"])
