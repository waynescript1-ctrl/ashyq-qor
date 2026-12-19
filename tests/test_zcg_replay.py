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
    assert z.is_report_post("Milestone 1 is complete. " + "Details of the work. " * 12)
    assert not z.is_report_post("Thank you for the update!")  # too short to be a report
    assert not z.is_report_post("Lots of words here. " * 20)  # long, but names no report or milestone


def test_build_selects_the_period_and_keeps_row_links():
    gs = z.build_grants(GRANTS_CSV, TRACKING_CSV, limit=40)
    assert [g["project"] for g in gs] == ["Wallet Thing", "Node Work"]  # 2021 and rejected ones left out
    w = gs[0]
    assert w["approved"]["value"] == "2025-01-20" and w["decision_days"]["value"] == 19
    assert w["approved_usd_cents"]["value"] == 2_000_000
    assert w["milestones"][0]["source"].endswith("&range=A3")  # sheet row 3 (header is row 1)
    assert w["approved"]["source"].endswith(f"gid={z.GID_TRACKING}&range=A3")
    assert w["report_posts"] is None  # the forum was not read: unknown, never guessed
    assert z.build_grants(GRANTS_CSV, TRACKING_CSV, limit=1)[0]["project"] == "Node Work"  # open grants first


LONG = " Here is what we shipped this month, with links to the code and the docs." * 4


def test_reports_from_the_thread_author_only():
    posts = [
        {"topic_id": 111, "post_number": 1, "username": "orgb", "created_at": "2025-01-01T00:00:00Z",
         "text": "Application. Milestone 1 report due in February." + LONG},
        {"topic_id": 111, "post_number": 4, "username": "someone", "created_at": "2025-02-01T00:00:00Z",
         "text": "Milestone 2 progress?" + LONG},
        {"topic_id": 111, "post_number": 5, "username": "orgb", "created_at": "2025-02-05T00:00:00Z",
         "text": "Milestone 1 report." + LONG},
        {"topic_id": 111, "post_number": 6, "username": "orgb", "created_at": "2025-02-06T00:00:00Z",
         "text": "Thanks!"},
    ]
    assert z.find_reports(posts, "orgb", "2025-01-20") == [{"url": "https://forum.zcashcommunity.com/t/111/5",
                                                            "date": "2025-02-05"}]


def test_checks_paid_without_report_overdue_and_model_fit():
    wallet, node = z.build_grants(GRANTS_CSV, TRACKING_CSV)
    assert z.check_grant(wallet, "2026-12-19")["paid_without_report"] == []  # forum not read: not judged
    # payouts 10 Feb, 1 Mar, 1 Apr; reports 5 Feb (before the first payout) and 1 Apr (the payout day itself)
    wallet["report_posts"] = [{"url": "u1", "date": "2025-02-05"}, {"url": "u2", "date": "2025-04-01"}]
    c = z.check_grant(wallet, "2026-12-19")
    assert c["paid_without_report"] == ["M2"]  # nothing between 10 Feb and 1 Mar; 1 Apr counts as before M3
    assert c["payouts_checked"] == 2 and c["reports_found"] == 2
    assert c["milestone_overdue"] == [] and c["model_fit"] == []
    assert c["paid_milestones"] == 3 and c["paid_zec"] == 200
    assert c["early_decision"] is True  # 19 days < 30

    node["report_posts"] = []
    n = z.check_grant(node, "2026-12-19")
    assert [o["milestone"] for o in n["milestone_overdue"]] == ["M2"]  # estimate 30 Sep passed, M3 not yet due
    assert n["milestone_overdue"][0]["days_past"] == 80
    assert n["paid_without_report"] == [] and n["payouts_checked"] == 0  # one payout: nothing before it to check
    assert n["zero_amount_milestones"] == 1 and "positive" in n["model_fit"][0]
    assert z.check_grant(node, "2026-09-30")["milestone_overdue"] == []  # on the day itself not yet late
    node["report_posts"] = [{"url": "u", "date": "2026-09-20"}]  # reported before the estimate: not overdue
    assert z.check_grant(node, "2026-12-19")["milestone_overdue"] == []


def test_same_day_payouts_share_one_window():
    _, node = z.build_grants(GRANTS_CSV, TRACKING_CSV)
    for m in node["milestones"]:
        m["paid"] = "2026-07-01"
    node["report_posts"] = []
    assert z.check_grant(node, "2026-12-19")["paid_without_report"] == []


def test_report_renders_totals_and_caveats(tmp_path):
    gs = z.build_grants(GRANTS_CSV, TRACKING_CSV)
    gs[0]["report_posts"], gs[1]["report_posts"] = [], []
    data = _data(gs)
    text = z.render(data, z.replay(data))
    assert "| Grants | 2 (Completed 1, Open 1) |" in text
    assert "Public data as of 2026-12-19" in text and "Our rules are a model, not ZCG's process" in text
    assert "milestone_overdue M2 (+80d)" in text
    assert "paid_without_report M2, M3" in text  # Wallet Thing: no report posts in its thread
    assert "of 2 payout days we could check" in text
    f = tmp_path / "grants.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "REPORT.md"
    assert z.main(["--data", str(f), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == text
    assert z.main(["--data", str(f), "--out", str(out), "--check"]) == 0
