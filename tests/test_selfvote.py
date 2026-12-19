"""Self-dealing (core/governance.py): a proposal's declared ``recipient_codes`` mark its recipient's own
votes as ``self_vote``, shown apart in the tally; ``VoteRule(exclude_self_votes=True)`` keeps them out.
Without recipient codes and without a rule the tally is byte-identical to before (run-2 and demo hashes)."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from core import votekey
from core.audit import audit, load_export
from core.chain_mock import MockChain
from core.governance import (SELF_VOTE, RecipientProposal, VoteRule, check_recipient_codes, load_proposal,
                             proposal_digest, tally_all)
from core.memo import anchor_memo, vote_memo
from core.models import LedgerTx, Proposal

ZEC = 100_000_000
SLUG = "selfvote-test"
H0, DL = 1000, 1050
TIP = DL + 100
ROOT = Path(__file__).resolve().parents[1]
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 10_000))

# sha256 of every tally's JSON before this feature existed (computed with the previous core/governance.py)
RUN2_TALLY_SHA = "39044b2f62adf74a0a5e2b9487c76d6c32362f5a28952a78edd58fead3f49040"
# changed once on purpose: the demo proposals gained arguments for / against (core/chain_mock.py _ARGS), part of each
# proposal's text and anchored digest (was d8f9a160...); the run-2 tally above, whose proposals have none, did not change
DEMO_TALLY_SHA = "c288ee8c348264ebaaf8010810a8b0fa3a6311df2280639285e7db4892f1ad85"


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def prop(codes=(), **kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=DL, created_at="")
    base.update(kw)
    return RecipientProposal(**base, recipient_codes=list(codes)) if codes else Proposal(**base)


def ledger(p, gifts=(3 * ZEC, 2 * ZEC, ZEC)):
    rows = [tx("in", g, f"AQ1|{SLUG}|{CODES[i]}|", H0) for i, g in enumerate(gifts)]
    rows.append(tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1))
    return rows


def vote(i, choice, height, level=0):
    return tx("in", 10_000, vote_memo(SLUG, 1, CODES[i], choice, level, votekey.key_at(SEEDS[i], level)), height)


def _sha(res):
    return hashlib.sha256(json.dumps({k: v.to_dict() for k, v in sorted(res.items())}, sort_keys=True).encode()).hexdigest()


# --- the default stays unchanged ------------------------------------------------------


def test_run2_tally_is_byte_identical_without_recipient_codes_or_rule():
    ch = load_export(ROOT / "docs/runs/live-run-2.audit.json")
    props = [load_proposal(p) for p in ch.doc["proposals"]]
    a = audit(ch.list_transactions(), ch.doc["slugs"], props, ch.tip_height(), require_anchor=True)
    assert all(ok for _, ok, _ in a.checks) and len(a.checks) == 8
    assert _sha(tally_all(props, a.rows, a.as_of, require_anchor=True)) == RUN2_TALLY_SHA


def test_demo_tally_is_byte_identical_without_recipient_codes_or_rule():
    m = MockChain()
    assert _sha(tally_all(m.proposals, m.list_transactions(), m.tip_height())) == DEMO_TALLY_SHA


def test_a_rule_with_everything_off_changes_no_number():
    m = MockChain()
    plain = tally_all(m.proposals, m.list_transactions(), m.tip_height())
    off = tally_all(m.proposals, m.list_transactions(), m.tip_height(), vote_rules={"baspana-almaty": VoteRule()})
    for pid, r in plain.items():
        d = off[pid].to_dict()
        assert d.pop("vote_rule") == {"exclude_self_votes": False, "weight_cap_zat": 0}
        assert d == r.to_dict()


def test_digest_of_a_proposal_without_recipient_codes_does_not_change():
    p = prop()
    assert proposal_digest(p) == proposal_digest(prop(codes=[]))
    assert "recipient_codes" not in p.to_dict()


# --- declared codes ---------------------------------------------------------------------


def test_recipient_codes_are_pinned_in_the_anchored_digest():
    p = prop(codes=[CODES[0]])
    assert proposal_digest(p) != proposal_digest(prop())
    rows = ledger(p)
    silently_dropped = prop()  # the fund removes the declaration after anchoring
    r = tally_all([silently_dropped], rows, TIP)[1]
    assert r.anchor is not None and r.anchor["matches"] is False
    added_later = prop(codes=[CODES[0], CODES[1]])
    assert tally_all([added_later], rows, TIP)[1].anchor["matches"] is False
    assert tally_all([p], rows, TIP)[1].anchor["matches"] is True


def test_recipient_codes_are_validated_and_normalized():
    assert check_recipient_codes(None) == [] and check_recipient_codes([]) == []
    assert check_recipient_codes([CODES[1].lower(), CODES[0], CODES[1]]) == sorted({CODES[0], CODES[1]})
    for bad in ("ABCD1234", [123], ["short"], [SEEDS[0]], ["A" * 8] * 51):
        with pytest.raises(ValueError):
            check_recipient_codes(bad)


def test_load_proposal_keeps_recipient_codes_and_the_digest():
    p = prop(codes=[CODES[0]])
    again = load_proposal(p.to_dict())
    assert isinstance(again, RecipientProposal) and again.recipient_codes == [CODES[0]]
    assert proposal_digest(again) == proposal_digest(p)
    assert type(load_proposal(prop().to_dict())) is Proposal


# --- flagged, shown apart, excluded under the rule ---------------------------------------


def test_self_votes_are_flagged_and_shown_apart_but_count_by_default():
    p = prop(codes=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "no", H0 + 5), vote(2, "no", H0 + 5)]
    r = tally_all([p], rows, TIP)[1]
    own = [v for v in r.votes if v.donor_code == CODES[0]][0]
    assert own.self_vote and own.status == "counted"
    assert (r.yes_zat, r.no_zat, r.status) == (3 * ZEC, 3 * ZEC, "rejected")
    assert r.self_votes == {"recipient_codes": 1, "excluded": False, "yes_zat": 3 * ZEC, "no_zat": 0,
                            "abstain_zat": 0, "voters": 1}
    d = r.to_dict()
    assert d["self_votes"]["yes_zat"] == 3 * ZEC
    assert [v.get("self_vote", False) for v in d["votes"]] == [v.donor_code == CODES[0] for v in r.votes]


def test_exclude_self_votes_keeps_the_recipient_out_of_the_result():
    p = prop(codes=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5), vote(1, "no", H0 + 5)]
    plain = tally_all([p], rows, TIP)[1]
    assert (plain.status, plain.yes_zat, plain.no_zat) == ("approved", 3 * ZEC, 2 * ZEC)  # the recipient decided
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(exclude_self_votes=True)})[1]
    own = [v for v in r.votes if v.donor_code == CODES[0]][0]
    assert own.status == SELF_VOTE and own.self_vote and own.weight_zat == 3 * ZEC
    assert (r.status, r.yes_zat, r.no_zat, r.yes_voters) == ("rejected", 0, 2 * ZEC, 0)
    assert r.self_votes["excluded"] is True and r.self_votes["yes_zat"] == 3 * ZEC
    assert r.eligible_zat == 3 * ZEC  # the recipient's own weight is not eligible either
    assert r.to_dict()["vote_rule"] == {"exclude_self_votes": True, "weight_cap_zat": 0}


def test_only_self_votes_under_the_rule_is_no_votes():
    p = prop(codes=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(exclude_self_votes=True)})[1]
    assert r.status == "no_votes"


def test_a_later_self_vote_replaces_the_earlier_one():
    p = prop(codes=[CODES[0]])
    rows = ledger(p) + [vote(0, "yes", H0 + 5, 0), vote(0, "no", H0 + 6, 1)]
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(exclude_self_votes=True)})[1]
    assert [v.status for v in r.votes] == ["replaced", SELF_VOTE]
    assert r.self_votes["voters"] == 1 and r.self_votes["no_zat"] == 3 * ZEC


def test_the_rule_applies_only_to_its_campaign_and_codes_of_other_proposals():
    p1 = prop(codes=[CODES[0]])
    p2 = replace(prop(), id=2)
    rows = ledger(p1) + [tx("in", 10_000, vote_memo(SLUG, 2, CODES[0], "yes", 0, votekey.key_at(SEEDS[0], 0)), H0 + 5)]
    r = tally_all([p1, p2], rows, TIP, vote_rules={SLUG: VoteRule(exclude_self_votes=True)})
    v = r[2].votes[0]
    assert v.status == "counted" and not v.self_vote  # CODES[0] is P1's recipient, not P2's
    other = tally_all([p1, p2], rows, TIP, vote_rules={"other-campaign": VoteRule(exclude_self_votes=True)})
    assert other[2].vote_rule is None


def test_an_undeclared_code_of_the_recipient_cannot_be_detected():
    """The honest limit: codes are pseudonymous, so only declared codes are known."""
    p = prop(codes=[CODES[0]])
    rows = ledger(p) + [vote(1, "yes", H0 + 5)]  # say CODES[1] is the recipient too, undeclared
    r = tally_all([p], rows, TIP, vote_rules={SLUG: VoteRule(exclude_self_votes=True)})[1]
    assert r.votes[0].status == "counted" and not r.votes[0].self_vote
