"""ZIP 1016 in small (core/governance.py, core/memo.py): absolute quorum, review window, abstain, veto,
milestone reports. Everything here is optional: a tally without a rule, a veto or a report is unchanged."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from core import votekey
from core.audit import audit, load_export, load_fund
from core.governance import (FINALITY_DEPTH, Zip1016Rule, check_milestones, proposal_digest, tally, tally_all)
from core.memo import MemoError, anchor_memo, parse_memo, report_memo, spend_memo, veto_memo, vote_memo
from core.models import LedgerTx, Proposal

ZEC = 100_000_000
SLUG = "ccf-test"
H0 = 1000
DL = H0 + 50
TIP = DL + 100
ROOT = Path(__file__).resolve().parents[1]
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
H = hashlib.sha256(b"reason").hexdigest()
_n = iter(range(1, 10_000))


def tx(direction, amount, memo, height, tip=TIP):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else tip - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def ms(*items):
    return [{"title_kk": f"k{i}", "title_ru": f"r{i}", "title_en": f"e{i}", "amount_zat": a,
             **({"due_height": d} if d else {})} for i, (a, d) in enumerate(items, 1)]


def prop(**kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=DL, created_at="")
    base.update(kw)
    return Proposal(**base)


RULE = Zip1016Rule(quorum_zat=0, review_until=0)  # veto and reports, no extra quorum or window


def tz(p, rows, tip):
    return tally_all([p], rows, tip, rules={SLUG: RULE})[p.id]


def vote(i, choice, height, level=0, pid=1):
    return tx("in", 10_000, vote_memo(SLUG, pid, CODES[i], choice, level, votekey.key_at(SEEDS[i], level)), height)


def base_ledger(p, gifts=(3 * ZEC, 2 * ZEC, ZEC)):
    rows = [tx("in", g, f"AQ1|{SLUG}|{CODES[i]}|", H0) for i, g in enumerate(gifts)]
    rows.append(tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1))
    return rows


# --- memos --------------------------------------------------------------------


def test_veto_and_report_memos_round_trip_and_are_strict():
    v = veto_memo(SLUG, 3, H)
    assert v == f"AQ1|{SLUG}|VETO|P3|{H}"
    pm = parse_memo(v)
    assert (pm.kind, pm.proposal_id, pm.text) == ("veto", 3, H)
    r = report_memo(SLUG, 3, 2, H)
    assert r == f"AQ1|{SLUG}|RPT|P3|M2|{H}"
    pm = parse_memo(r)
    assert (pm.kind, pm.proposal_id, pm.milestone, pm.text) == ("report", 3, 2, H)
    for bad in (f"AQ1|{SLUG}|VETO|P3", f"AQ1|{SLUG}|VETO|P3|{H[:-1]}", f"AQ1|{SLUG}|VETO|P3|{H}|x",
                f"AQ1|{SLUG}|RPT|P3|{H}", f"AQ1|{SLUG}|RPT|P3|M0|{H}", f"AQ1|{SLUG}|RPT|P3|X2|{H}",
                f"AQ1|{SLUG}|VETO|P3|{H.upper()}"):
        assert parse_memo(bad).kind == "foreign", bad
    with pytest.raises(MemoError):
        veto_memo(SLUG, 1, "nothex")
    with pytest.raises(MemoError):
        report_memo(SLUG, 1, 0, H)
    # the paid-report order format of core/paid_report.py is a different memo: still foreign here
    assert parse_memo(f"AQ1 RPT {SLUG} ru AB001112CD").kind == "foreign"


def test_abstain_parses_as_a_vote():
    m = vote_memo(SLUG, 1, CODES[0], "abstain", 0, votekey.key_at(SEEDS[0], 0))
    pm = parse_memo(m)
    assert (pm.kind, pm.choice) == ("vote", "abstain")


# --- default behaviour unchanged ----------------------------------------------


def test_without_a_rule_abstain_is_ignored_and_output_keys_unchanged():
    p = prop()
    ledger = base_ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "abstain", H0 + 6)]
    t = tally(p, ledger, TIP)
    assert t.status == "approved" and (t.yes_zat, t.no_zat) == (3 * ZEC, 0)
    assert [v.status for v in t.votes] == ["counted"]  # an abstain is no vote without the rule (it was foreign)
    d = t.to_dict()
    assert not {"rule", "abstain_zat", "abstain_voters", "veto"} & set(d)


def test_without_a_rule_veto_reports_and_due_heights_change_nothing():
    p = prop(milestones=check_milestones(ms((ZEC // 2, DL + 30), (ZEC // 2, DL + 40)), ZEC))
    rows = base_ledger(p) + [vote(0, "yes", H0 + 30), tx("out", 10_000, veto_memo(SLUG, 1, H), DL + 1),
                             tx("out", 10_000, report_memo(SLUG, 1, 1, H), DL + 2)]
    rows += [tx("out", ZEC // 2, spend_memo(SLUG, f"m{k}", proposal_id=1, milestone=k), DL + FINALITY_DEPTH + k)
             for k in (1, 2)]
    t = tally(p, rows, TIP)
    assert (t.status, t.flags, t.spent_zat, t.veto) == ("approved", [], ZEC, None)
    assert not {"report", "overdue"} & set(t.milestones[0])
    assert tz(p, rows, TIP).status == "vetoed"  # the same rows under the rule


def test_run2_audit_is_unchanged():
    chain = load_export(ROOT / "docs/runs/live-run-2.audit.json")
    slugs, props = load_fund(ROOT / "docs/runs/live-run-2.fund.json")
    a = audit(chain.list_transactions(), slugs, props, chain.tip_height(), require_anchor=True)
    assert a.ok and len(a.checks) == 8
    (t,) = a.tallies.values()
    assert (t["status"], t["yes_zat"], t["no_zat"], t["flags"]) == ("approved", 3_000_000, 2_000_000, [])


# --- zip1016 rule -------------------------------------------------------------


def test_absolute_quorum_and_simple_majority():
    p = prop()
    ledger = base_ledger(p) + [vote(0, "yes", H0 + 30), vote(1, "no", H0 + 31)]
    rule = Zip1016Rule(quorum_zat=6 * ZEC, review_until=H0 + 20)
    t = tally_all([p], ledger, TIP, rules={SLUG: rule})[1]
    assert (t.status, t.quorum_zat) == ("no_quorum", 6 * ZEC)  # 5 ZEC took part, 6 needed
    t = tally_all([p], ledger + [vote(2, "abstain", H0 + 32)], TIP, rules={SLUG: rule})[1]
    assert t.status == "approved"  # the abstain completes the quorum; 3 yes > 2 no
    assert (t.abstain_zat, t.abstain_voters) == (ZEC, 1)
    assert t.to_dict()["rule"] == {"name": "zip1016", "quorum_zat": 6 * ZEC, "review_until": H0 + 20,
                                   "abstain": True}
    # abstain=False: an abstain does not count, so the quorum is missed again
    t = tally_all([p], ledger + [vote(2, "abstain", H0 + 32)], TIP,
                  rules={SLUG: Zip1016Rule(6 * ZEC, H0 + 20, abstain=False)})[1]
    assert t.status == "no_quorum" and t.votes[-1].status == "abstain_ignored"
    # the rule's absolute quorum replaces quorum_bps
    t = tally_all([replace(p, quorum_bps=10_000)], ledger, TIP, rules={SLUG: Zip1016Rule(5 * ZEC, H0 + 20)})[1]
    assert (t.status, t.quorum_zat) == ("approved", 5 * ZEC)
    # a tie is not a majority
    tie = base_ledger(p, (2 * ZEC, 2 * ZEC, ZEC)) + [vote(0, "yes", H0 + 30), vote(1, "no", H0 + 31)]
    assert tally_all([p], tie, TIP, rules={SLUG: Zip1016Rule(ZEC, H0 + 20)})[1].status == "rejected"


def test_votes_in_the_review_window_do_not_count():
    p = prop()
    rule = Zip1016Rule(quorum_zat=ZEC, review_until=H0 + 20)
    ledger = base_ledger(p) + [vote(0, "no", H0 + 20), vote(1, "yes", H0 + 21)]
    t = tally_all([p], ledger, TIP, rules={SLUG: rule})[1]
    assert [v.status for v in t.votes] == ["voted_before_review_end", "counted"]
    assert (t.status, t.yes_zat, t.no_zat) == ("approved", 2 * ZEC, 0)
    assert "voted_before_review_end" in t.flags
    # the early key still raised the level: a revote after the review needs a higher level
    t = tally_all([p], ledger + [vote(0, "no", H0 + 22, level=0)], TIP, rules={SLUG: rule})[1]
    assert t.votes[-1].status == "stale_key"
    t = tally_all([p], ledger + [vote(0, "no", H0 + 22, level=1)], TIP, rules={SLUG: rule})[1]
    assert (t.status, t.yes_zat, t.no_zat) == ("rejected", 2 * ZEC, 3 * ZEC)
    assert t.votes[-1].status == "counted"
    # another campaign's rule does not apply here
    t = tally_all([p], ledger, TIP, rules={"other": rule})[1]
    assert [v.status for v in t.votes] == ["counted", "counted"]


# --- veto ---------------------------------------------------------------------


def test_veto_from_the_fund_blocks_the_proposal_and_later_spends():
    p = prop()
    ledger = base_ledger(p) + [vote(0, "yes", H0 + 30)]
    paid_early = tx("out", ZEC // 2, spend_memo(SLUG, "first half", proposal_id=1), DL + FINALITY_DEPTH + 1)
    veto = tx("out", 10_000, veto_memo(SLUG, 1, H), DL + FINALITY_DEPTH + 3)
    paid_late = tx("out", ZEC // 2, spend_memo(SLUG, "second half", proposal_id=1), DL + FINALITY_DEPTH + 5)
    t = tz(p, ledger + [paid_early, veto, paid_late], TIP)
    assert t.status == "vetoed"
    assert t.veto == {"txid": veto.txid, "block_height": veto.block_height, "digest": H}
    assert [s.get("flag") for s in t.spends] == [None, "vetoed"]
    assert t.spent_zat == ZEC // 2 and "vetoed" in t.flags
    assert t.to_dict()["veto"]["digest"] == H


def test_veto_only_counts_when_the_fund_sends_it():
    p = prop()
    ledger = base_ledger(p) + [vote(0, "yes", H0 + 30),
                               tx("in", 10_000, veto_memo(SLUG, 1, H), H0 + 31),  # anyone can send "in"
                               tx("out", 10_000, veto_memo(SLUG, 1, H), None)]  # pending: not yet
    t = tz(p, ledger, TIP)
    assert t.status == "approved" and t.veto is None


def test_veto_while_open_and_a_pending_spend_after_it():
    p = prop()
    ledger = base_ledger(p) + [vote(0, "yes", H0 + 30), tx("out", 10_000, veto_memo(SLUG, 1, H), H0 + 31),
                               tx("out", ZEC, spend_memo(SLUG, "x", proposal_id=1), None, tip=H0 + 40)]
    t = tz(p, ledger, H0 + 40)
    assert t.status == "vetoed" and t.spends[0]["flag"] == "vetoed"


# --- milestone reports --------------------------------------------------------


def milestone_case(report_at, m2_at, tip=TIP, due=(DL + 30, DL + 80)):
    p = prop(milestones=check_milestones(ms((ZEC // 2, due[0]), (ZEC // 2, due[1])), ZEC))
    rows = base_ledger(p) + [vote(0, "yes", H0 + 30),
                             tx("out", ZEC // 2, spend_memo(SLUG, "m1", proposal_id=1, milestone=1),
                                DL + FINALITY_DEPTH + 1, tip)]
    if report_at:
        rows.append(tx("out", 10_000, report_memo(SLUG, 1, 1, H), report_at, tip))
    if m2_at:
        rows.append(tx("out", ZEC // 2, spend_memo(SLUG, "m2", proposal_id=1, milestone=2), m2_at, tip))
    return p, tz(p, rows, tip)


def test_due_height_is_validated_and_pinned():
    with pytest.raises(ValueError, match="due_height"):
        check_milestones(ms((ZEC, -1)), ZEC)
    with pytest.raises(ValueError, match="due_height"):
        check_milestones([dict(ms((ZEC, 0))[0], due_height=True)], ZEC)
    a = prop(milestones=check_milestones(ms((ZEC, DL + 30)), ZEC))
    b = prop(milestones=check_milestones(ms((ZEC, DL + 31)), ZEC))
    assert proposal_digest(a) != proposal_digest(b)  # a moved due date no longer matches the anchor
    assert "due_height" not in check_milestones(ms((ZEC, 0)), ZEC)[0]


def test_report_then_payment_is_clean():
    _, t = milestone_case(report_at=DL + 20, m2_at=DL + 40, due=(DL + 30, DL + 200))
    assert t.flags == [] and t.spent_zat == ZEC
    assert t.milestones[0]["report"]["digest"] == H and t.milestones[0]["overdue"] is False
    assert t.milestones[1]["overdue"] is False  # due at DL + 200, the tip is DL + 100
    # the last milestone's report is due too: once its height passes without one, the proposal is flagged
    _, t = milestone_case(report_at=DL + 20, m2_at=DL + 40)
    assert t.flags == ["milestone_overdue"] and t.milestones[1]["overdue"] is True


def test_payment_before_the_report_is_flagged():
    _, t = milestone_case(report_at=None, m2_at=DL + 40, tip=DL + 50)
    assert t.spends[-1]["flag"] == "paid_without_report" and t.spent_zat == ZEC // 2
    assert t.flags == ["paid_without_report", "milestone_overdue"]  # and M1's report, due at DL + 30, never came
    # the report in the same block as the payment is not "before" it (order inside a block is not visible)
    _, t = milestone_case(report_at=DL + 40, m2_at=DL + 40, tip=DL + 50)
    assert t.spends[-1]["flag"] == "paid_without_report"


def test_missing_report_after_the_due_height_is_overdue():
    _, t = milestone_case(report_at=None, m2_at=None, tip=DL + 29)
    assert t.flags == []  # not due yet
    _, t = milestone_case(report_at=None, m2_at=None, tip=DL + 31)
    assert t.flags == ["milestone_overdue"] and t.milestones[0]["overdue"] is True
    _, t = milestone_case(report_at=DL + 35, m2_at=None, tip=DL + 40)
    assert t.flags == ["milestone_overdue"]  # reported, but late
    assert json.dumps(t.to_dict())  # serialisable


def test_milestones_without_due_height_need_no_report():
    p = prop(milestones=check_milestones(ms((ZEC // 2, 0), (ZEC // 2, 0)), ZEC))
    rows = base_ledger(p) + [vote(0, "yes", H0 + 30)] + [
        tx("out", ZEC // 2, spend_memo(SLUG, f"m{k}", proposal_id=1, milestone=k), DL + FINALITY_DEPTH + k)
        for k in (1, 2)]
    t = tz(p, rows, TIP)
    assert t.flags == [] and t.spent_zat == ZEC and "overdue" not in t.milestones[0]
