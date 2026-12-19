"""Three-way votes (core/governance.py, core/memo.py): for / against / abstain, as ZCG votes.

``yes`` = for and ``no`` = against (readers also take the words ``for`` / ``against``; senders keep writing
yes / no so older readers understand every vote). ``VoteRule(abstain=True)`` makes abstain a vote that is
shown and never decides; ``abstain_in_quorum`` adds its weight to the quorum. Without the rule nothing changes.
"""

import pytest

from core import votekey
from core.chain_mock import DEMO_CAMPAIGNS
from core.governance import VoteError, VoteRule, build_vote, proposal_digest, tally_all
from core.memo import CHOICES, MemoError, anchor_memo, parse_memo, vote_memo
from core.models import Campaign, LedgerTx, Proposal

ZEC = 100_000_000
SLUG = "choice-test"
H0, DL = 1000, 1050
TIP = DL + 100
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 10_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def prop(**kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=DL, created_at="")
    base.update(kw)
    return Proposal(**base)


def ledger(p, gifts=(3 * ZEC, 2 * ZEC, 4 * ZEC)):
    rows = [tx("in", g, f"AQ1|{SLUG}|{CODES[i]}|", H0) for i, g in enumerate(gifts)]
    rows.append(tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1))
    return rows


def raw_vote(i, word, height, level=0):
    key = votekey.key_at(SEEDS[i], level)
    return tx("in", 10_000, f"AQ1|{SLUG}|VOTE|P1|{CODES[i]}|{word}|{level}.{key}", height)


# --- the memo ------------------------------------------------------------------------------


@pytest.mark.parametrize("word, choice", [("for", "yes"), ("FOR", "yes"), ("against", "no"), ("Against", "no"),
                                          ("abstain", "abstain"), ("yes", "yes"), ("no", "no")])
def test_reader_takes_for_against_abstain(word, choice):
    p = parse_memo(f"AQ1|{SLUG}|VOTE|P1|{CODES[0]}|{word}|0.{votekey.key_at(SEEDS[0], 0)}")
    assert (p.kind, p.choice) == ("vote", choice)


def test_sender_writes_the_old_words_so_older_readers_understand():
    key = votekey.key_at(SEEDS[0], 0)
    assert vote_memo(SLUG, 1, CODES[0], "for", 0, key) == vote_memo(SLUG, 1, CODES[0], "yes", 0, key)
    assert vote_memo(SLUG, 1, CODES[0], "against", 0, key).endswith(f"|no|0.{key}")
    assert vote_memo(SLUG, 1, CODES[0], "abstain", 0, key).endswith(f"|abstain|0.{key}")
    assert CHOICES == ("yes", "no", "abstain")
    for bad in ("maybe", "fo", "forr", "y"):
        with pytest.raises(MemoError):
            vote_memo(SLUG, 1, CODES[0], bad, 0, key)
        assert parse_memo(f"AQ1|{SLUG}|VOTE|P1|{CODES[0]}|{bad}|0.{key}").kind == "foreign"


def test_old_yes_memos_are_for_votes_and_tally_the_same():
    p = prop()
    old = ledger(p) + [raw_vote(0, "yes", H0 + 5), raw_vote(1, "no", H0 + 5)]
    new = ledger(p) + [raw_vote(0, "for", H0 + 5), raw_vote(1, "against", H0 + 5)]
    a, b = tally_all([p], old, TIP)[1], tally_all([p], new, TIP)[1]
    assert (a.status, a.yes_zat, a.no_zat) == (b.status, b.yes_zat, b.no_zat) == ("approved", 3 * ZEC, 2 * ZEC)


# --- the tally -------------------------------------------------------------------------------


def test_without_the_rule_abstain_is_no_vote_as_before():
    p = prop()
    rows = ledger(p) + [raw_vote(0, "for", H0 + 5), raw_vote(2, "abstain", H0 + 5)]
    r = tally_all([p], rows, TIP)[1]
    assert [v.donor_code for v in r.votes] == [CODES[0]]
    assert "abstain_zat" not in r.to_dict()
    off = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule()})[1].to_dict()
    assert "abstain_zat" not in off and off["vote_rule"] == {"exclude_self_votes": False, "weight_cap_zat": 0}


def test_abstain_is_shown_and_never_decides():
    p = prop()
    rows = ledger(p) + [raw_vote(0, "for", H0 + 5), raw_vote(1, "against", H0 + 5), raw_vote(2, "abstain", H0 + 5)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True)})[1]
    assert (r.yes_zat, r.no_zat, r.abstain_zat) == (3 * ZEC, 2 * ZEC, 4 * ZEC)
    assert (r.yes_voters, r.no_voters, r.abstain_voters) == (1, 1, 1)
    assert r.status == "approved"  # 4 ZEC abstaining did not turn it
    d = r.to_dict()
    assert (d["abstain_zat"], d["abstain_voters"]) == (4 * ZEC, 1)
    assert d["vote_rule"] == {"exclude_self_votes": False, "weight_cap_zat": 0, "abstain": True}
    assert [v["status"] for v in d["votes"]] == ["counted"] * 3


def test_a_tie_of_for_and_against_is_rejected_whatever_abstains():
    p = prop()
    rows = ledger(p, gifts=(2 * ZEC, 2 * ZEC, 9 * ZEC)) + [
        raw_vote(0, "for", H0 + 5), raw_vote(1, "against", H0 + 5), raw_vote(2, "abstain", H0 + 5)]
    assert tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True)})[1].status == "rejected"


def test_only_abstentions_is_rejected_not_approved():
    p = prop()
    rows = ledger(p) + [raw_vote(2, "abstain", H0 + 5)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True)})[1]
    assert (r.status, r.abstain_voters) == ("rejected", 1)


def test_quorum_is_for_plus_against_unless_the_rule_adds_abstain():
    p = prop(quorum_bps=5000)  # half of 9 ZEC eligible = 4.5 ZEC must take part
    rows = ledger(p) + [raw_vote(0, "for", H0 + 5), raw_vote(2, "abstain", H0 + 5)]
    plain = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True)})[1]
    assert (plain.quorum_zat, plain.yes_zat, plain.abstain_zat) == (450_000_000, 3 * ZEC, 4 * ZEC)
    assert plain.status == "no_quorum"  # 3 ZEC for + against < 4.5
    inq = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True, abstain_in_quorum=True)})[1]
    assert inq.status == "approved"  # 3 + 4 >= 4.5, and for 3 > against 0
    assert inq.to_dict()["vote_rule"]["abstain_in_quorum"] is True


def test_abstain_in_quorum_needs_abstain():
    with pytest.raises(ValueError):
        VoteRule(abstain_in_quorum=True)


def test_a_later_abstain_replaces_an_earlier_for():
    p = prop()
    rows = ledger(p) + [raw_vote(0, "for", H0 + 5, 0), raw_vote(0, "abstain", H0 + 6, 1), raw_vote(1, "against", H0 + 6)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True)})[1]
    assert [v.status for v in r.votes] == ["replaced", "counted", "counted"]
    assert (r.yes_zat, r.no_zat, r.abstain_zat, r.status) == (0, 2 * ZEC, 3 * ZEC, "rejected")


def test_the_abstain_rule_counts_each_counted_vote_once_by_choice():
    p = prop()
    rows = ledger(p) + [raw_vote(i, w, H0 + 5) for i, w in enumerate(("for", "against", "abstain"))]
    d = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(abstain=True)})[1].to_dict()
    sums = {c: sum(v["weight_zat"] for v in d["votes"] if v["status"] == "counted" and v["choice"] == c)
            for c in ("yes", "no", "abstain")}
    assert sums == {"yes": d["yes_zat"], "no": d["no_zat"], "abstain": d["abstain_zat"]}


def test_build_vote_takes_for_and_against_and_writes_yes_no():
    c = DEMO_CAMPAIGNS[0]
    camp = Campaign(SLUG, "t", "t", "t", c.address, ZEC, "")
    p = prop()
    rows = ledger(p)
    open_tip = DL - 10
    for word, want in (("for", "yes"), ("against", "no")):
        v = build_vote(p, camp, rows, open_tip, word, vote_key=votekey.key_at(SEEDS[0], 0), level=0)
        assert v.choice == want and v.memo.split("|")[5] == want
    with pytest.raises(VoteError, match="bad_choice"):
        build_vote(p, camp, rows, open_tip, "maybe", vote_key=votekey.key_at(SEEDS[0], 0), level=0)


# --- the quarterly report, check my vote and the page -------------------------------------------


def test_quarterly_report_shows_for_against_abstain_and_checks_the_quorum():
    from tools import quarterly as Q

    p = prop(quorum_bps=5000)
    rows = ledger(p) + [raw_vote(0, "for", H0 + 5), raw_vote(1, "against", H0 + 5), raw_vote(2, "abstain", H0 + 5)]
    for rule, status in ((VoteRule(abstain=True), "approved"), (VoteRule(abstain=True, abstain_in_quorum=True), "approved")):
        q = Q.quarterly(rows, [SLUG], [p], TIP, 0, TIP, vote_rules={SLUG: rule})
        assert q["ok"], [c for c in q["checks"] if not c[1]]
        (d,) = q["decisions"]
        assert (d["status"], d["yes_zat"], d["no_zat"], d["abstain_zat"]) == (status, 3 * ZEC, 2 * ZEC, 4 * ZEC)
        md = Q.to_markdown(q)
        assert f"Vote rule on `{SLUG}`: abstain" in md and "P1 quorum applied" in md


def test_quarterly_cli_on_the_run2_export_with_abstain_still_passes(tmp_path, capsys):
    from pathlib import Path

    from tools import quarterly as Q

    export = Path(__file__).resolve().parents[1] / "docs/runs/live-run-2.audit.json"
    assert Q.main(["--from-export", str(export), "--out", str(tmp_path), "--abstain"]) == 0
    assert "AUDIT PASS 8/8" in capsys.readouterr().out


def test_myvote_says_for_against_abstain():
    from core.governance import my_vote
    from tools.myvote import render

    p = prop()
    rows = ledger(p) + [raw_vote(0, "for", H0 + 5), raw_vote(2, "abstain", H0 + 5)]
    assert ": for, key level 0, COUNTED" in render(my_vote([p], rows, TIP, CODES[0], SLUG))
    doc = my_vote([p], rows, TIP, CODES[2], SLUG, vote_rules={SLUG: VoteRule(abstain=True)})
    assert doc["votes"][0]["counted"] and ": abstain, key level 0, COUNTED" in render(doc)
    assert my_vote([p], rows, TIP, CODES[2], SLUG)["votes"] == []  # by default abstain is no vote


def test_page_shows_abstain_where_the_tally_is_shown():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app = (root / "web" / "app.js").read_text(encoding="utf-8")
    i18n = (root / "web" / "i18n.js").read_text(encoding="utf-8")
    assert '"abstain_zat" in r' in app and 't("p_abstain"' in app
    assert i18n.count("    abstain: ") == 3 and i18n.count("    p_abstain: ") == 3
