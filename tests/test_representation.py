"""Forum thread 59310 ("Are Zcash users represented in today's polling?") asks whether small holders can move
a coin-weighted result, how many people voted, and how one-vote-per-wallet is gamed. These tests show our
answer on one set of ballots: the same tally gives the coin result and a head count side by side, a weight
cap lets ten small donors outvote one large one, a quorum turns low turnout into ``no_quorum``, and (known
limit) one person with two donor codes is two heads. Mapped in ``python -m tools resources``."""

from collections import Counter

from core.governance import VoteRule, tally_all
from core.models import Proposal
from tests.test_weightcap import CODES, P, SLUG, TIP, ZEC, anchor, gift, vote


def heads(r) -> Counter:
    """People-like count: one per counted donor code, by choice."""
    return Counter(v.choice for v in r.votes if v.status == "counted")


def test_head_count_sits_next_to_the_coin_weight():
    # one large donor (10 ZEC) votes yes; two small donors (1 ZEC each) vote no
    rows = [gift(0, 10 * ZEC), gift(1, ZEC), gift(2, ZEC), anchor(), vote(0, "yes"), vote(1, "no"), vote(2, "no")]
    r = tally_all([P], rows, TIP)[1]
    assert (r.status, r.yes_zat, r.no_zat) == ("approved", 10 * ZEC, 2 * ZEC)  # coins: yes
    assert heads(r) == Counter(yes=1, no=2)                                    # heads: no, from the same ballots
    # every counted vote is public with its code, choice and weight, so anyone can redo both counts
    d = r.to_dict()
    assert sorted((v["choice"], v["weight_zat"]) for v in d["votes"] if v["status"] == "counted") == \
        [("no", ZEC), ("no", ZEC), ("yes", 10 * ZEC)]
    # with a cap of 1 ZEC per code the small donors decide
    capped = tally_all([P], rows, TIP, vote_rules={SLUG: VoteRule(weight_cap_zat=ZEC)})[1]
    assert capped.status == "rejected" and heads(capped) == heads(r)


def test_quorum_turns_low_turnout_into_no_quorum():
    p = Proposal(**{**P.to_dict(), "quorum_bps": 3_000})  # 30 % of the eligible weight must take part
    few = [gift(0, 10 * ZEC), gift(1, ZEC), gift(2, ZEC), anchor(), vote(1, "yes")]
    r = tally_all([p], few, TIP)[1]
    assert r.status == "no_quorum" and r.yes_zat == ZEC  # 1 of 12 ZEC voted: no decision, nothing can be paid
    more = few + [vote(0, "no")]
    assert tally_all([p], more, TIP)[1].status == "rejected"


def test_known_limit_one_person_with_two_codes_is_two_heads():
    """No personhood layer: the chain cannot tell that codes 0 and 3 are one person (Agora's passport can)."""
    rows = [gift(0, ZEC), gift(3, ZEC), gift(1, ZEC), anchor(), vote(0, "yes"), vote(3, "yes"), vote(1, "no")]
    r = tally_all([P], rows, TIP)[1]
    assert heads(r) == Counter(yes=2, no=1) and r.status == "approved"
    assert {v.donor_code for v in r.votes if v.choice == "yes"} == {CODES[0], CODES[3]}
