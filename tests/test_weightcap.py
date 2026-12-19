"""Large holders (core/governance.py): ``VoteRule(weight_cap_zat=N)`` caps the weight one donor code gives.
It caps a code, not a person: the same money split across codes gets around it (tested as a known limit)."""

import pytest

from core import votekey
from core.chain_mock import MockChain
from core.governance import Zip1016Rule, VoteRule, proposal_digest, tally_all
from core.memo import anchor_memo, vote_memo
from core.models import LedgerTx, Proposal

ZEC = 100_000_000
SLUG = "weightcap-test"
H0, DL = 1000, 1050
TIP = DL + 100
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF", "3123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 10_000))
P = Proposal(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC, recipient="r",
             deadline_height=DL, created_at="")


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def gift(i, amount):
    return tx("in", amount, f"AQ1|{SLUG}|{CODES[i]}|", H0)


def vote(i, choice, height=H0 + 5, level=0):
    return tx("in", 10_000, vote_memo(SLUG, 1, CODES[i], choice, level, votekey.key_at(SEEDS[i], level)), height)


def anchor():
    return tx("out", 10_000, anchor_memo(SLUG, 1, proposal_digest(P)), H0 + 1)


def test_one_large_holder_decides_without_a_cap_and_not_with_one():
    rows = [gift(0, 10 * ZEC), gift(1, ZEC), gift(2, ZEC), anchor(), vote(0, "yes"), vote(1, "no"), vote(2, "no")]
    plain = tally_all([P], rows, TIP)[1]
    assert (plain.status, plain.yes_zat, plain.no_zat) == ("approved", 10 * ZEC, 2 * ZEC)
    r = tally_all([P], rows, TIP, vote_rules={SLUG: VoteRule(weight_cap_zat=ZEC)})[1]
    assert (r.status, r.yes_zat, r.no_zat) == ("rejected", ZEC, 2 * ZEC)
    big = [v for v in r.votes if v.donor_code == CODES[0]][0]
    assert big.status == "counted" and big.weight_zat == ZEC and big.capped_from_zat == 10 * ZEC
    assert big.to_dict()["capped_from_zat"] == 10 * ZEC
    small = [v for v in r.votes if v.donor_code == CODES[1]][0]
    assert small.capped_from_zat == 0 and "capped_from_zat" not in small.to_dict()


def test_cap_applies_to_the_eligible_weight_and_quorum():
    rows = [gift(0, 10 * ZEC), gift(1, ZEC), anchor(), vote(1, "yes")]
    p = Proposal(**{**P.to_dict(), "quorum_bps": 5_000})
    plain = tally_all([p], rows, TIP)[1]
    assert plain.eligible_zat == 11 * ZEC and plain.status == "no_quorum"  # 1 of 11 ZEC took part
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(weight_cap_zat=ZEC)})[1]
    assert r.eligible_zat == 2 * ZEC and r.quorum_zat == ZEC and r.status == "approved"


def test_cap_works_with_the_zip1016_rule():
    rows = [gift(0, 10 * ZEC), gift(1, ZEC), anchor(), vote(0, "yes"), vote(1, "no")]
    r = tally_all([P], rows, TIP, rules={SLUG: Zip1016Rule(quorum_zat=2 * ZEC, review_until=0)},
                  vote_rules={SLUG: VoteRule(weight_cap_zat=ZEC)})[1]
    assert (r.yes_zat, r.no_zat, r.status) == (ZEC, ZEC, "rejected")  # a tie is rejected, quorum reached


def test_known_limit_splitting_donations_across_codes_bypasses_the_cap():
    """A cap limits one code, not one person: 10 ZEC in two codes weighs twice the cap."""
    rule = {SLUG: VoteRule(weight_cap_zat=ZEC)}
    split = [gift(0, 5 * ZEC), gift(3, 5 * ZEC), gift(1, ZEC), anchor(), vote(0, "yes"), vote(3, "yes"), vote(1, "no")]
    r = tally_all([P], split, TIP, vote_rules=rule)[1]
    assert (r.yes_zat, r.no_zat, r.status) == (2 * ZEC, ZEC, "approved")


def test_cap_must_be_a_non_negative_integer():
    for bad in (-1, 1.5, True, "1"):
        with pytest.raises(ValueError):
            VoteRule(weight_cap_zat=bad)
    assert VoteRule(weight_cap_zat=0).cap(10 * ZEC) == 10 * ZEC  # 0 means no cap


def test_demo_tally_with_a_cap_above_every_weight_is_unchanged():
    m = MockChain()
    plain = tally_all(m.proposals, m.list_transactions(), m.tip_height())
    high = tally_all(m.proposals, m.list_transactions(), m.tip_height(),
                     vote_rules={"baspana-almaty": VoteRule(weight_cap_zat=1_000 * ZEC)})
    for pid, r in plain.items():
        d = high[pid].to_dict()
        d.pop("vote_rule")
        assert d == r.to_dict()
