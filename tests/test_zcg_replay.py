"""tools/zcg_replay.py on a tiny fixture shaped like ZCG's public tracker: no network, no real files."""

from __future__ import annotations

import json

from tools import zcg_replay as z

GRANTS_CSV = '''"Project","Grantee","Category \n(as determined by ZCG)","Reporting Frequency \n(as determined by ZCG)","Milestone","Amount (USD)","Estimate","Paid Out","ZEC Disbursed","USD Disbursed","ZEC/USD","Grant Status"
"Old Grant","Org A","Education","","1","$1,000.00",""," 10 Mar 2021","10","","$100","Completed"
"Wallet Thing","Org B","Wallets","Milestone","1","$10,000.00",""," 10 Feb 2025","100","","$100","Completed"
"Wallet Thing","Org B","Wallets","","2","$5,000.00",""," 1 Mar 2025","50","","$100","Completed"
"Wallet Thing","Org B","Wallets","","3","$5,000.00",""," 1 Apr 2025","50","","$100","Completed"
"Node Work","Org C","Infrastructure","Milestone","1","$20,000.00",""," 1 Jul 2026","40","","$500","Open"
"Node Work","Org C","Infrastructure","","2","$20,000.00","  30 Sep 2026","","","","","Open"
"Node Work","Org C","Infrastructure","","3","$0.00","  31 Mar 2027","","","","","Open"
"Not Approved","Org D","Media","","1","$3,000.00","","","","","","Open"
'''

TRACKING_CSV = '''"Date Submitted","Proposal Title ","Applicant(s)","Grant Platform Link","Forum Link","Grant Status","Date Committee Approved/ Rejected","Decision Turnaround Days","Amount Funded in 2021 (in USD) ","Country","Organization or Individual"
"1/6/2021","Old Grant","Org A","","","Approved","2/1/21","26","","",""
"1/1/2025","Wallet Thing","Org B","https://github.com/x/issues/1","https://forum.zcashcommunity.com/t/wallet-thing/111","Approved","1/20/25","19","","",""
"5/1/2026","Node Work ","Org C","https://github.com/x/issues/2","https://forum.zcashcommunity.com/t/node-work/222","Approved","6/15/26","45","","",""
"5/1/2026","Not Approved","Org D","","","Rejected","5/9/26","8","","",""
'''


def _data(grants):
    return {"as_of": "2026-12-19", "sources": {"site": "s", "tracker": "t", "forum": "f", "zip_1016": "z"},
            "tracker_block_time": "16 Dec 2026", "zec_usd_cents": {"value": 50000, "source": "d"},
            "selection": "fixture", "grants": grants}


def test_parsers():
    assert z.parse_date(" 26 Jan 2021") == "2021-01-26"
    assert z.parse_date("7/13/21") == z.parse_date("7/13/2021") == "2021-07-13"
    assert z.parse_date("") is None and z.parse_date("soon") is None
    assert z.parse_usd_cents("$6,950.00") == 695000 and z.parse_usd_cents("") is None
    assert z.topic_id("https://forum.zcashcommunity.com/t/some-slug/57026/") == 57026
    assert z.milestone_numbers("Milestones 2–6 Completion Report") == {2, 3, 4, 5, 6}
    assert z.milestone_numbers("Milestone 1 for the integration is complete") == {1}
    assert z.milestone_numbers("milestone 3 will start soon") == set()  # no report word: not a report


def test_build_selects_the_period_and_keeps_row_links():
    gs = z.build_grants(GRANTS_CSV, TRACKING_CSV, limit=40)
    assert [g["project"] for g in gs] == ["Wallet Thing", "Node Work"]  # 2021 and rejected ones left out
    w = gs[0]
    assert w["approved"]["value"] == "2025-01-20" and w["decision_days"]["value"] == 19
    assert w["approved_usd_cents"]["value"] == 2_000_000
    assert w["milestones"][0]["source"].endswith("&range=A3")  # sheet row 3 (header is row 1)
    assert w["approved"]["source"].endswith(f"gid={z.GID_TRACKING}&range=A3")
    assert [m["report"] for m in w["milestones"]] == [None, None, None]  # unknown, never guessed
    assert z.build_grants(GRANTS_CSV, TRACKING_CSV, limit=1)[0]["project"] == "Node Work"  # open grants first


def test_reports_from_the_thread_author_only():
    posts = [
        {"topic_id": 111, "post_number": 1, "username": "orgb", "created_at": "2025-01-01T00:00:00Z",
         "text": "Application. Milestone 1 report due in February"},
        {"topic_id": 111, "post_number": 4, "username": "someone", "created_at": "2025-02-01T00:00:00Z",
         "text": "Milestone 2 is complete?"},
        {"topic_id": 111, "post_number": 5, "username": "orgb", "created_at": "2025-02-05T00:00:00Z",
         "text": "Milestone 1 is complete, report below"},
        {"topic_id": 111, "post_number": 9, "username": "orgb", "created_at": "2025-03-05T00:00:00Z",
         "text": "Milestone 2 completion report"},
    ]
    found = z.find_reports(posts, "orgb", "2025-01-20")
    assert found == {1: {"url": "https://forum.zcashcommunity.com/t/111/5", "date": "2025-02-05"},
                     2: {"url": "https://forum.zcashcommunity.com/t/111/9", "date": "2025-03-05"}}


def test_checks_paid_without_report_overdue_and_model_fit():
    wallet, node = z.build_grants(GRANTS_CSV, TRACKING_CSV)
    z.attach_reports(wallet, {1: {"url": "u1", "date": "2025-02-05"}, 2: {"url": "u2", "date": "2025-04-01"}})
    c = z.check_grant(wallet, "2026-12-19")
    # M2 paid 1 Mar after the M1 report (5 Feb): fine. M3 paid 1 Apr, the M2 report is the same day: flagged
    assert c["paid_without_report"] == ["M3"] and c["paid_report_not_found"] == []
    assert c["milestone_overdue"] == [] and c["model_fit"] == [] and c["reports_found"] == 2
    assert c["paid_milestones"] == 3 and c["paid_zec"] == 200
    assert c["early_decision"] is True  # 19 days < 30

    n = z.check_grant(node, "2026-12-19")
    assert [o["milestone"] for o in n["milestone_overdue"]] == ["M2"]  # estimate 30 Sep passed, M3 not yet due
    assert n["milestone_overdue"][0]["days_past"] == 80
    assert n["paid_report_not_found"] == []  # only M1 is paid
    assert n["zero_amount_milestones"] == 1 and "positive" in n["model_fit"][0]
    assert z.check_grant(node, "2026-09-30")["milestone_overdue"] == []  # on the day itself not yet late


def test_report_renders_totals_and_caveats(tmp_path):
    gs = z.build_grants(GRANTS_CSV, TRACKING_CSV)
    data = _data(gs)
    text = z.render(data, z.replay(data))
    assert "| Grants | 2 (Completed 1, Open 1) |" in text
    assert "Public data as of 2026-12-19" in text and "Our rules are a model, not ZCG's process" in text
    assert "milestone_overdue M2 (+80d)" in text
    assert "report not found before 2 payouts" in text  # Wallet Thing: no reports attached in this copy
    f = tmp_path / "grants.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "REPORT.md"
    assert z.main(["--data", str(f), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == text
    assert z.main(["--data", str(f), "--out", str(out), "--check"]) == 0
