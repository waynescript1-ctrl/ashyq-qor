"""Delegation, one level, revocable (core/governance.py ``VoteRule(delegation=True)``, core/memo.py DELEG).

``AQ1|slug|DELEG|<code>|<delegate or none>|<level>.<key>`` reveals a key of the code's chain like a vote, so
only the code's owner can delegate, and a revealed key can never be reused. The state at each proposal's
deadline decides; a delegator's own vote overrides; weight never travels past the first delegate."""

from pathlib import Path

import pytest

from core import votekey
from core.governance import (CONFLICT, DELEGATION_STATUS, RecipientProposal, VoteRule, key_levels, my_vote,
                             proposal_digest, tally_all)
from core.memo import MemoError, anchor_memo, deleg_memo, parse_memo, vote_memo
from core.models import LedgerTx, Proposal
from tools import myvote as MV
from tools import quarterly as Q

ZEC = 100_000_000
SLUG = "deleg-test"
H0, DL = 1000, 1050
TIP = DL + 100
ROOT = Path(__file__).resolve().parents[1]
# 0 = A (3 ZEC), 1 = B (2 ZEC), 2 = C (1 ZEC), 3 = D (delegate, never donated), 4 = E (another delegate)
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF", "3123456789ABCDEF", "4123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
A, B, C, D, E = range(5)
ON = {SLUG: VoteRule(delegation=True)}
_n = iter(range(1, 10_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def prop(pid=1, slug=SLUG, **kw):
    base = dict(id=pid, campaign_slug=slug, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=DL, created_at="")
    base.update(kw)
    return Proposal(**base)


P = prop()


def ledger(p=P, gifts=(3 * ZEC, 2 * ZEC, ZEC)):
    rows = [tx("in", g, f"AQ1|{p.campaign_slug}|{CODES[i]}|", H0) for i, g in enumerate(gifts)]
    rows.append(tx("out", 10_000, anchor_memo(p.campaign_slug, p.id, proposal_digest(p)), H0 + 1))
    return rows


def vote(i, choice, height, level=0, pid=1, slug=SLUG):
    return tx("in", 10_000, vote_memo(slug, pid, CODES[i], choice, level, votekey.key_at(SEEDS[i], level)), height)


def deleg(i, to, height, level=0, slug=SLUG):
    return tx("in", 10_000, deleg_memo(slug, CODES[i], None if to is None else CODES[to], level,
                                       votekey.key_at(SEEDS[i], level)), height)


def entries(r):
    return [(CODES.index(e["from"]), CODES.index(e["to"]), e["weight_zat"], e["status"]) for e in r.delegation["entries"]]


# --- the memo ----------------------------------------------------------------------------------


def test_deleg_memo_round_trip_and_revocation():
    key = votekey.key_at(SEEDS[A], 0)
    m = deleg_memo(SLUG, CODES[A], CODES[D], 0, key)
    assert m == f"AQ1|{SLUG}|DELEG|{CODES[A]}|{CODES[D]}|0.{key}"
    p = parse_memo(m)
    assert (p.kind, p.campaign_slug, p.donor_code, p.delegate_code, p.vote_level, p.vote_key) == (
        "deleg", SLUG, CODES[A], CODES[D], 0, key)
    r = parse_memo(deleg_memo(SLUG, CODES[A], None, 1, votekey.key_at(SEEDS[A], 1)))
    assert (r.kind, r.delegate_code) == ("deleg", None)
    assert parse_memo(f"aq1|{SLUG}|deleg|{CODES[A].lower()}|NONE|1.{votekey.key_at(SEEDS[A], 1).lower()}").kind == "deleg"


@pytest.mark.parametrize("rest", [
    "{a}|{a}|0.{k}",  # a code cannot delegate to itself
    "{a}|{d}",  # no key
    "{a}|{d}|0.{k}|x",  # extra field
    "{a}|short|0.{k}",  # not a code
    "{a}|{d}|1000.{k}",  # level out of range
    "{a}|{d}|0.{k}\u200b",  # not ASCII
])
def test_malformed_deleg_memos_are_foreign(rest):
    memo = f"AQ1|{SLUG}|DELEG|" + rest.format(a=CODES[A], d=CODES[D], k=votekey.key_at(SEEDS[A], 0))
    assert parse_memo(memo).kind == "foreign"


def test_sender_refuses_self_delegation_and_bad_levels():
    key = votekey.key_at(SEEDS[A], 0)
    with pytest.raises(MemoError):
        deleg_memo(SLUG, CODES[A], CODES[A], 0, key)
    with pytest.raises(MemoError):
        deleg_memo(SLUG, CODES[A], CODES[D], -1, key)


# --- without the rule ----------------------------------------------------------------------------


def test_without_the_rule_a_delegation_hands_nothing_over_but_uses_up_its_key():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5), vote(B, "no", H0 + 5)]
    r = tally_all([P], rows, TIP)[1]
    assert (r.status, r.yes_zat, r.no_zat) == ("rejected", 0, 2 * ZEC)
    assert "delegation" not in r.to_dict() and r.votes[0].status == "no_weight"
    assert key_levels(rows)[CODES[A]] == 0  # the DELEG key counts as used
    copy = tx("in", 10_000, vote_memo(SLUG, 1, CODES[A], "yes", 0, votekey.key_at(SEEDS[A], 0)), H0 + 6)
    assert [v.status for v in tally_all([P], rows + [copy], TIP)[1].votes if v.donor_code == CODES[A]] == ["stale_key"]


# --- the rule ---------------------------------------------------------------------------------------


def test_delegate_votes_with_the_delegators_weight():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5), vote(B, "no", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert (r.status, r.yes_zat, r.no_zat, r.yes_voters) == ("approved", 3 * ZEC, 2 * ZEC, 1)
    dv = [v for v in r.votes if v.donor_code == CODES[D]][0]
    assert (dv.status, dv.weight_zat, dv.delegated_zat, dv.delegators) == ("counted", 3 * ZEC, 3 * ZEC, 1)
    assert entries(r) == [(A, D, 3 * ZEC, "used")]
    d = r.to_dict()
    assert d["delegation"]["delegated_zat"] == 3 * ZEC and d["vote_rule"]["delegation"] is True
    assert r.eligible_zat == 6 * ZEC  # delegation moves weight, it does not create any


def test_a_direct_vote_of_the_delegator_overrides_the_delegation():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5), vote(A, "no", H0 + 6, level=1)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert (r.status, r.yes_zat, r.no_zat) == ("rejected", 0, 3 * ZEC)
    assert entries(r) == [(A, D, 3 * ZEC, "voted_directly")]
    assert [v.status for v in r.votes if v.donor_code == CODES[D]] == ["no_weight"]


def test_attack_delegate_votes_twice_counts_once():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5, 0), vote(D, "no", H0 + 6, 1)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert [v.status for v in r.votes] == ["replaced", "counted"]
    assert (r.yes_zat, r.no_zat, r.no_voters, r.delegation["delegated_zat"]) == (0, 3 * ZEC, 1, 3 * ZEC)


def test_attack_delegate_votes_twice_in_one_block_counts_only_the_higher_level():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5, 0), vote(D, "no", H0 + 5, 1)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert sorted(v.status for v in r.votes) == ["counted", "stale_key"]
    assert (r.yes_zat, r.no_zat) == (0, 3 * ZEC)


def test_attack_delegation_after_the_deadline_changes_nothing():
    rows = ledger() + [vote(D, "yes", H0 + 5), vote(B, "no", H0 + 5), deleg(A, D, DL + 1)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert (r.status, r.yes_zat, r.no_zat) == ("rejected", 0, 2 * ZEC)
    assert r.delegation["entries"] == []
    # and a revocation after the deadline does not undo a delegation that held at the deadline
    rows2 = ledger() + [deleg(A, D, H0 + 2, 0), vote(D, "yes", H0 + 5), deleg(A, None, DL + 1, 1)]
    assert tally_all([P], rows2, TIP, vote_rules=ON)[1].yes_zat == 3 * ZEC


def test_a_revocation_before_the_deadline_takes_the_weight_back():
    rows = ledger() + [deleg(A, D, H0 + 2, 0), deleg(A, None, H0 + 3, 1), vote(D, "yes", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert (r.yes_zat, r.status, r.delegation["entries"]) == (0, "no_votes", [])


def test_a_new_delegation_replaces_the_old_one():
    rows = ledger() + [deleg(A, D, H0 + 2, 0), deleg(A, E, H0 + 3, 1), vote(D, "yes", H0 + 5), vote(E, "no", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert (r.yes_zat, r.no_zat) == (0, 3 * ZEC)
    assert entries(r) == [(A, E, 3 * ZEC, "used")]


def test_attack_two_delegations_with_one_key_in_one_block_count_for_no_one():
    """A copier who sees the DELEG in the mempool and sends the same key naming itself."""
    key = votekey.key_at(SEEDS[A], 0)
    rows = ledger() + [deleg(A, D, H0 + 2),
                       tx("in", 10_000, f"AQ1|{SLUG}|DELEG|{CODES[A]}|{CODES[E]}|0.{key}", H0 + 2),
                       vote(D, "yes", H0 + 5), vote(E, "yes", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert r.yes_zat == 0 and r.delegation["entries"] == []


def test_attack_a_copied_delegation_key_cannot_vote():
    key = votekey.key_at(SEEDS[A], 0)
    same_block = tx("in", 10_000, vote_memo(SLUG, 1, CODES[A], "no", 0, key), H0 + 2)
    rows = ledger() + [deleg(A, D, H0 + 2), same_block, vote(D, "yes", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert [v.status for v in r.votes if v.donor_code == CODES[A]] == ["stale_key"]
    assert (r.yes_zat, r.no_zat) == (0, 0)  # the copy cancelled the delegation too; A recovers at level 1


def test_attack_forged_delegation_without_the_key_is_ignored():
    forged = tx("in", 10_000, deleg_memo(SLUG, CODES[A], CODES[D], 0, votekey.key_at(SEEDS[D], 0)), H0 + 2)
    rows = ledger() + [forged, vote(D, "yes", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert (r.yes_zat, r.delegation["entries"]) == (0, [])
    assert my_vote([P], rows, TIP, CODES[A], SLUG, vote_rules=ON)["deleg_memos"][0]["status"] == "bad_key"


def test_no_chains_weight_stops_at_the_first_delegate():
    # A -> B, B -> E; B does not vote, E votes: E gets B's own 2 ZEC, never A's 3
    rows = ledger() + [deleg(A, B, H0 + 2), deleg(B, E, H0 + 2), vote(E, "yes", H0 + 5)]
    r = tally_all([P], rows, TIP, vote_rules=ON)[1]
    assert r.yes_zat == 2 * ZEC
    assert entries(r) == sorted([(A, B, 3 * ZEC, "delegate_did_not_vote"), (B, E, 2 * ZEC, "used")],
                                key=lambda e: CODES[e[0]])
    # B votes itself: A's weight joins B's own vote, B's delegation to E is overridden
    r2 = tally_all([P], rows + [vote(B, "no", H0 + 6, level=1)], TIP, vote_rules=ON)[1]
    assert (r2.yes_zat, r2.no_zat) == (0, 5 * ZEC)
    assert {CODES.index(e["from"]): e["status"] for e in r2.delegation["entries"]} == {A: "used", B: "voted_directly"}


def test_a_delegation_counts_only_in_its_campaign():
    other = prop(pid=2, slug="other-camp")
    rows = ledger() + ledger(other) + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5, 0, pid=2, slug="other-camp")]
    r = tally_all([P, other], rows, TIP, vote_rules={SLUG: VoteRule(delegation=True),
                                                     "other-camp": VoteRule(delegation=True)})
    assert r[2].yes_zat == 0 and r[2].delegation["entries"] == []


def test_exclusions_and_the_cap_apply_to_delegated_weight():
    p = RecipientProposal(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                          recipient="r", deadline_height=DL, created_at="", recipient_codes=[CODES[A]],
                          conflicted_codes=[CODES[E]])
    rows = ledger(p) + [deleg(A, D, H0 + 2), deleg(B, E, H0 + 2), deleg(C, D, H0 + 2),
                        vote(D, "yes", H0 + 5), vote(E, "yes", H0 + 5)]
    rule = VoteRule(delegation=True, exclude_self_votes=True, exclude_conflicted=True, weight_cap_zat=ZEC // 2)
    r = tally_all([p], rows, TIP, vote_rules={SLUG: rule})[1]
    got = {CODES.index(e["from"]): (e["weight_zat"], e["status"]) for e in r.delegation["entries"]}
    assert got == {A: (ZEC // 2, "excluded"), B: (ZEC // 2, "delegate_excluded"), C: (ZEC // 2, "used")}
    assert r.yes_zat == ZEC // 2  # only C's capped weight, through D
    assert [v.status for v in r.votes if v.donor_code == CODES[E]] == ["no_weight"]  # conflicted, no own weight
    assert all(s in DELEGATION_STATUS for _, s in got.values())


# --- where it is shown --------------------------------------------------------------------------------


def test_check_my_vote_shows_delegations_both_ways():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5)]
    mine = my_vote([P], rows, TIP, CODES[A], SLUG, vote_rules=ON)
    assert mine["deleg_memos"][0]["delegate_code"] == CODES[D] and mine["deleg_memos"][0]["status"] == "ok"
    assert mine["delegations"] == [{"from": CODES[A], "to": CODES[D], "weight_zat": 3 * ZEC, "status": "used",
                                    "proposal_id": 1}]
    assert mine["next_level"] == 1
    text = MV.render(mine)
    assert f"delegated to {CODES[D]}: used" in text
    theirs = my_vote([P], rows, TIP, CODES[D], SLUG, vote_rules=ON)
    assert theirs["votes"][0]["delegated_zat"] == 3 * ZEC and "delegated by 1" in MV.render(theirs)
    plain = my_vote([P], ledger() + [vote(A, "yes", H0 + 5)], TIP, CODES[A], SLUG)
    assert "deleg_memos" not in plain and "delegations" not in plain


def test_quarterly_report_lists_delegations_and_still_audits():
    rows = ledger() + [deleg(A, D, H0 + 2), vote(D, "yes", H0 + 5), vote(B, "no", H0 + 5)]
    q = Q.quarterly(rows, [SLUG], [P], TIP, 0, TIP, vote_rules=ON)
    assert q["ok"], [c for c in q["checks"] if not c[1]]
    assert q["decisions"][0]["status"] == "approved"
    md = Q.to_markdown(q)
    assert "## Delegations" in md and f"| P1 | {CODES[A]} | {CODES[D]} | 3.00000000 | used |" in md
    assert "delegation,,," in Q.to_csv(q)


def test_quarterly_cli_on_the_run2_export_with_every_rule_still_passes(tmp_path, capsys):
    export = ROOT / "docs/runs/live-run-2.audit.json"
    assert Q.main(["--from-export", str(export), "--out", str(tmp_path), "--delegation", "--abstain",
                   "--exclude-conflicted"]) == 0
    assert "AUDIT PASS 8/8" in capsys.readouterr().out
