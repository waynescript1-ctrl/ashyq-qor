"""Conflict of interest (core/governance.py): a proposal's declared ``conflicted_codes`` (committee members
or voters with a conflict, pinned in the anchored digest like ``recipient_codes``) mark their votes
``conflict``, summed apart in ``conflicts``; ``VoteRule(exclude_conflicted=True)`` keeps them out. Shown in the
quarterly report, in check my vote and on the tally card. Without declared codes nothing changes."""

import re
from pathlib import Path

import pytest

from core import votekey
from core.governance import (CONFLICT, SELF_VOTE, WHY_NOT, RecipientProposal, VoteRule, check_recipient_codes,
                             load_proposal, my_vote, proposal_digest, tally_all)
from core.memo import anchor_memo, vote_memo
from core.models import LedgerTx, Proposal
from tools import myvote as MV
from tools import quarterly as Q

ZEC = 100_000_000
SLUG = "conflict-test"
H0, DL = 1000, 1050
TIP = DL + 100
ROOT = Path(__file__).resolve().parents[1]
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 10_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def prop(conflicted=(), recipient=(), **kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=DL, created_at="")
    base.update(kw)
    if conflicted or recipient:
        return RecipientProposal(**base, recipient_codes=list(recipient), conflicted_codes=list(conflicted))
    return Proposal(**base)


def ledger(p, gifts=(3 * ZEC, 2 * ZEC, ZEC)):
    rows = [tx("in", g, f"AQ1|{SLUG}|{CODES[i]}|", H0) for i, g in enumerate(gifts)]
    rows.append(tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1))
    return rows


def vote(i, choice, height, level=0):
    return tx("in", 10_000, vote_memo(SLUG, 1, CODES[i], choice, level, votekey.key_at(SEEDS[i], level)), height)


# --- the declaration ----------------------------------------------------------------------------


def test_no_declaration_changes_nothing():
    p = prop()
    assert "conflicted_codes" not in p.to_dict()
    rows = ledger(p) + [vote(0, "yes", H0 + 5)]
    d = tally_all([p], rows, TIP)[1].to_dict()
    assert "conflicts" not in d and "conflict" not in d["votes"][0]
    # a proposal with only recipient codes keeps exactly its earlier JSON (no empty conflicted_codes key)
    only_recipient = prop(recipient=[CODES[1]])
    assert "conflicted_codes" not in only_recipient.to_dict()


def test_conflicted_codes_are_pinned_in_the_anchored_digest():
    p = prop(conflicted=[CODES[1]])
    assert proposal_digest(p) != proposal_digest(prop())
    rows = ledger(p)
    assert tally_all([p], rows, TIP)[1].anchor["matches"] is True
    dropped = prop()  # the fund removes the declaration after anchoring
    assert tally_all([dropped], rows, TIP)[1].anchor["matches"] is False
    added = prop(conflicted=[CODES[1], CODES[2]])
    assert tally_all([added], rows, TIP)[1].anchor["matches"] is False


def test_conflicted_codes_are_validated_and_loaded():
    assert check_recipient_codes([CODES[1].lower(), CODES[1]], "conflicted_codes") == [CODES[1]]
    with pytest.raises(ValueError, match="conflicted_codes"):
        check_recipient_codes(["short"], "conflicted_codes")
    p = prop(conflicted=[CODES[1]])
    again = load_proposal(p.to_dict())
    assert isinstance(again, RecipientProposal) and again.conflicted_codes == [CODES[1]]
    assert again.recipient_codes == [] and proposal_digest(again) == proposal_digest(p)
    with pytest.raises(ValueError):
        load_proposal(dict(p.to_dict(), conflicted_codes=["nope"]))


# --- flagged, shown apart, excluded under the rule -------------------------------------------------


def test_conflicted_votes_are_flagged_and_shown_apart_but_count_by_default():
    p = prop(conflicted=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "no", H0 + 5)]
    r = tally_all([p], rows, TIP)[1]
    v = [x for x in r.votes if x.donor_code == CODES[0]][0]
    assert v.conflict and v.status == "counted"
    assert (r.status, r.yes_zat, r.no_zat) == ("approved", 3 * ZEC, 2 * ZEC)
    assert r.conflicts == {"conflicted_codes": 1, "excluded": False, "yes_zat": 3 * ZEC, "no_zat": 0,
                           "abstain_zat": 0, "voters": 1}
    d = r.to_dict()
    assert [x.get("conflict", False) for x in d["votes"]] == [True, False]


def test_exclude_conflicted_keeps_the_conflicted_vote_out():
    p = prop(conflicted=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "no", H0 + 5)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(exclude_conflicted=True)})[1]
    v = [x for x in r.votes if x.donor_code == CODES[0]][0]
    assert v.status == CONFLICT and v.weight_zat == 3 * ZEC
    assert (r.status, r.yes_zat, r.no_zat, r.yes_voters) == ("rejected", 0, 2 * ZEC, 0)
    assert r.conflicts["excluded"] is True and r.conflicts["yes_zat"] == 3 * ZEC
    assert r.eligible_zat == 3 * ZEC  # 2 + 1: the conflicted code's weight is not eligible
    assert r.to_dict()["vote_rule"] == {"exclude_self_votes": False, "weight_cap_zat": 0, "exclude_conflicted": True}


def test_a_conflict_on_one_proposal_does_not_touch_another():
    p1 = prop(conflicted=[CODES[0]])
    p2 = prop(id=2)
    rows = ledger(p1) + [tx("in", 10_000, vote_memo(SLUG, 2, CODES[0], "yes", 0, votekey.key_at(SEEDS[0], 0)), H0 + 5)]
    r = tally_all([p1, p2], rows, TIP, vote_rules={SLUG: VoteRule(exclude_conflicted=True)})
    assert r[2].votes[0].status == "counted" and not r[2].votes[0].conflict


def test_recipient_and_conflicted_rules_together():
    p = prop(conflicted=[CODES[1]], recipient=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "yes", H0 + 5), vote(2, "no", H0 + 5)]
    rule = VoteRule(exclude_self_votes=True, exclude_conflicted=True)
    r = tally_all([p], rows, TIP, vote_rules={SLUG: rule})[1]
    assert [v.status for v in r.votes] == [SELF_VOTE, CONFLICT, "counted"]
    assert (r.status, r.yes_zat, r.no_zat, r.eligible_zat) == ("rejected", 0, ZEC, ZEC)


def test_the_conflict_rule_applies_to_the_quorum_weight():
    p = prop(conflicted=[CODES[0]], quorum_bps=5000)
    rows = ledger(p) + [vote(1, "yes", H0 + 5)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(exclude_conflicted=True)})[1]
    assert r.quorum_zat == ZEC + ZEC // 2  # half of (2 + 1) ZEC, the conflicted 3 ZEC left out
    assert r.status == "approved"


# --- where it is shown -----------------------------------------------------------------------------


def test_check_my_vote_explains_the_conflict():
    p = prop(conflicted=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5)]
    v = my_vote([p], rows, TIP, CODES[0], SLUG, vote_rules={SLUG: VoteRule(exclude_conflicted=True)})["votes"][0]
    assert (v["counted"], v["why"], v["conflict"], v["why_text"]) == (False, CONFLICT, True, WHY_NOT[CONFLICT])
    doc = my_vote([p], rows, TIP, CODES[0], SLUG)
    assert doc["votes"][0]["counted"] and "conflict of interest declared" in MV.render(doc)


def test_quarterly_report_lists_conflicted_votes():
    p = prop(conflicted=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "no", H0 + 5)]
    q = Q.quarterly(rows, [SLUG], [p], TIP, 0, TIP, vote_rules={SLUG: VoteRule(exclude_conflicted=True)})
    assert q["ok"], [c for c in q["checks"] if not c[1]]
    (c,) = q["conflicts"]
    assert (c["donor_code"], c["choice"], c["status"], c["weight_zat"]) == (CODES[0], "yes", CONFLICT, 3 * ZEC)
    md = Q.to_markdown(q)
    assert "## Conflicts of interest" in md and f"| {CODES[0]} | for | 3.00000000 | conflict |" in md
    assert "exclude_conflicted" in md
    assert f"conflict,{H0 + 5}," in Q.to_csv(q)
    plain = Q.quarterly(rows, [SLUG], [prop()], TIP, 0, TIP)
    assert "conflicts" not in plain and "## Conflicts of interest" not in Q.to_markdown(plain)


def test_page_shows_the_conflict_flag_in_kk_ru_en():
    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "r.conflicts" in app and 'v.conflict && v.status !== "conflict"' in app
    text = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    blocks = list(re.finditer(r"^\s{2}(kk|ru|en):\s*\{", text, re.M))
    assert len(blocks) == 3
    for i, m in enumerate(blocks):
        body = text[m.end(): blocks[i + 1].start() if i + 1 < len(blocks) else len(text)]
        for key in ("vs_conflict", "vs_conflict_flag", "p_conflicts", "p_conflicts_excluded", "mv_why_conflict"):
            assert re.search(rf"\b{key}:\s*\"[^\"]+\"", body), (m.group(1), key)
