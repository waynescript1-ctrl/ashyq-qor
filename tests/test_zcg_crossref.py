"""python -m tools zcg-replay crossref: our 40 ZCG grants next to the Grant Health Tracker and ZCG's GitHub issues."""

from __future__ import annotations

import json
from pathlib import Path

from tools import zcg_crossref as x
from tools.zcg_replay import DATA

ROOT = Path(__file__).resolve().parent.parent


def _rows():
    src = json.loads(x.SOURCES.read_text(encoding="utf-8"))
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return x.crossref(data, src), src


def test_crossref_is_up_to_date():
    rows, src = _rows()
    assert x.OUT.read_text(encoding="utf-8") == x.render(rows, src)
    assert x.main(["--check"]) == 0


def test_every_grant_is_found_in_the_tracker_at_a_pinned_commit():
    rows, src = _rows()
    assert len(src["tracker_commit"]) == 40 and len(rows) == 40
    assert all(r["tracker"] for r in rows)
    assert src["tracker_commit"][:7] in x.OUT.read_text(encoding="utf-8")


def test_differences_are_stated_not_hidden():
    rows, _ = _rows()
    by = {r["project"]: r for r in rows}
    bol = next(v for k, v in by.items() if k.startswith("Zcash Privacy & Adoption in Two Bolivian"))
    assert "paid 2 here, 1 in the tracker" in bol["diffs"]
    assert by["Bitcoin Takeover Podcast"]["diffs"] == ["tracker: stalled; we: not overdue"]


def test_github_issue_links_and_duplicates():
    rows, _ = _rows()
    by = {r["project"]: r for r in rows}
    assert by["Zaino Completion"]["issues"] == [30]
    assert by["Zcash Arabia (August to December 2026"]["issues"] == [380, 400]
    assert sum(1 for r in rows if r["issues"]) >= 30
    text = x.OUT.read_text(encoding="utf-8")
    assert "https://github.com/ZcashCommunityGrants/zcashcommunitygrants/issues/30)" in text


def test_matching_rules():
    cands = [{"t": "Grant Application - Zaino Completion"}, {"t": "Something else entirely"}]
    assert x.match("Zaino Completion", cands, "t") == cands[0]
    assert x.match("Unrelated project name", cands, "t") is None


def test_fetch_with_a_fake_network():
    calls = []

    def get(url):
        calls.append(url)
        if url.endswith("/commits/HEAD"):
            return json.dumps({"sha": "a" * 40}).encode()
        if url.endswith("financials.json"):
            return json.dumps({"grants": {"data": [{"grant": "Zaino Completion", "milestones": 3, "milestonesPaid": 2}]}}).encode()
        if url.endswith("grant_health.json"):
            return json.dumps({"generated_at": "2026-12-15", "stalled_grants": {"threshold_days": 60, "grants": []}}).encode()
        return json.dumps([{"number": 30, "title": "Zaino Completion"}, {"number": 31, "title": "x", "pull_request": {}}]).encode()

    src = x.fetch([{"project": "Zaino Completion"}], get=get)
    assert src["tracker_commit"] == "a" * 40 and src["zcg_issues"] == [{"n": 30, "t": "Zaino Completion"}]
    assert len(src["tracker_grants"]) == 1
    assert all("a" * 40 in u for u in calls if "raw.githubusercontent" in u)


def test_report_links_the_crossref():
    assert "[CROSSREF.md](CROSSREF.md)" in (ROOT / "docs" / "zcg_replay" / "REPORT.md").read_text(encoding="utf-8")
