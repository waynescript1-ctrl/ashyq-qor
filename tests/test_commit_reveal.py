"""Sealed reviewer opinions (``review_commit_reveal`` inside the rule ``review_draw``, core/draw.py).

Drawn reviewers first send RCOMMIT with sha256 of their opinion and a salt, then RREVEAL after the commit phase
(all drawn reviewers committed, or the commit window closed). The audit checks each reveal opens its own code's
commitment and that no reveal was mined before the commit phase ended; late, early and mismatched reveals fail."""

import pytest

from core import draw as D
from core import votekey
from core.governance import ReviewDrawRule
from core.memo import MemoError

from tests.test_review_draw import CODES, DRAW_H, HASH, SEEDS, SLUG, base_rows, lines, prop, run, tx

COMMIT, REVEAL = 10, 10
UNTIL = DRAW_H + COMMIT
RULE = ReviewDrawRule(committee=tuple(CODES), k=2, delay=6, commit_blocks=COMMIT, reveal_blocks=REVEAL)
DRAWN = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
A_, B_ = CODES.index(DRAWN[0]), CODES.index(DRAWN[1])
SALT = "s4ltS4ltS4ltS4lt"


def commit(i, op, height, level=1, salt=SALT, digest=None):
    d = digest or D.commitment(SLUG, 1, CODES[i], op, salt)
    return tx("in", 10_000, D.commit_memo(SLUG, 1, CODES[i], d, level, votekey.key_at(SEEDS[i], level)), height)


def reveal(i, op, height, level=2, salt=SALT):
    return tx("in", 10_000, D.reveal_memo(SLUG, 1, CODES[i], op, salt, level, votekey.key_at(SEEDS[i], level)), height)


def go(extra):
    p = prop()
    return run(p, base_rows(p) + extra, RULE)


def statuses(a):
    return [o["status"] for o in a.reviews[1]["opinions"]]


SEALED = "P1 sealed opinions revealed after the commit phase"


def test_commit_then_reveal_passes():
    a = go([commit(A_, "approve", DRAW_H + 1), commit(B_, "veto", DRAW_H + 3),
            reveal(A_, "approve", DRAW_H + 4), reveal(B_, "veto", DRAW_H + 4)])
    assert a.ok, a.checks
    rv = a.reviews[1]
    assert statuses(a) == ["committed", "committed", "revealed", "revealed"]
    assert (rv["approve"], rv["veto"]) == (1, 1)
    assert rv["commit_end"] == DRAW_H + 3  # everyone drawn committed: the phase ends at the last commitment
    assert lines(a)[SEALED] == (True, f"2 committed, 2 revealed, commit phase ended at {DRAW_H + 3}")
    assert rv["not_revealed"] == []


def test_attack_reveal_before_the_commit_phase_ended():
    """A reveals while B has not committed yet: B could now copy or answer A. Flagged, A's opinion does not count."""
    a = go([commit(A_, "approve", DRAW_H + 1), reveal(A_, "approve", DRAW_H + 2), commit(B_, "veto", DRAW_H + 5)])
    assert statuses(a) == ["committed", "reveal_early", "committed"]
    ok, detail = lines(a)[SEALED]
    assert not ok and "(reveal_early)" in detail and a.reviews[1]["approve"] == 0


def test_reveal_in_the_block_that_ends_the_commit_phase_is_early():
    """Order inside one block is not visible with a viewing key: same block as the last commitment is early."""
    a = go([commit(A_, "approve", DRAW_H + 1), commit(B_, "veto", DRAW_H + 3), reveal(A_, "approve", DRAW_H + 3)])
    assert "reveal_early" in statuses(a) and not a.ok


def test_commit_phase_runs_to_the_window_end_when_someone_never_commits():
    a = go([commit(A_, "approve", DRAW_H + 1), reveal(A_, "approve", UNTIL)])
    assert a.reviews[1]["commit_end"] == UNTIL and statuses(a) == ["committed", "reveal_early"]
    a = go([commit(A_, "approve", DRAW_H + 1), reveal(A_, "approve", UNTIL + 1)])
    assert statuses(a) == ["committed", "revealed"] and a.ok


def test_attack_reveal_mismatch():
    """A commits to veto and reveals approve once the others are known: the reveal does not open the commitment."""
    a = go([commit(A_, "veto", DRAW_H + 1), commit(B_, "veto", DRAW_H + 1), reveal(A_, "approve", DRAW_H + 2),
            reveal(B_, "veto", DRAW_H + 2, salt="otherSaltOtherSalt")])
    assert statuses(a) == ["committed", "committed", "reveal_mismatch", "reveal_mismatch"]
    assert not lines(a)[SEALED][0]
    assert (a.reviews[1]["approve"], a.reviews[1]["veto"]) == (0, 0)


def test_attack_copying_another_reviewers_commitment():
    """B commits A's digest and opens it with A's opinion and salt: the commitment binds A's code, so it fails."""
    d = D.commitment(SLUG, 1, CODES[A_], "veto", SALT)
    a = go([commit(A_, "veto", DRAW_H + 1), commit(B_, "veto", DRAW_H + 1, digest=d),
            reveal(A_, "veto", DRAW_H + 2), reveal(B_, "veto", DRAW_H + 3)])
    assert statuses(a) == ["committed", "committed", "revealed", "reveal_mismatch"]


def test_reveal_after_the_window_is_late():
    a = go([commit(A_, "approve", DRAW_H + 1), commit(B_, "veto", DRAW_H + 2),
            reveal(A_, "approve", DRAW_H + 2 + REVEAL), reveal(B_, "veto", DRAW_H + 3 + REVEAL)])
    assert statuses(a) == ["committed", "committed", "revealed", "reveal_late"] and not a.ok


def test_commit_after_the_window_and_reveal_without_commit():
    a = go([commit(A_, "approve", UNTIL + 1), reveal(B_, "veto", UNTIL + 2)])
    assert statuses(a) == ["commit_late", "reveal_without_commit"]
    assert set(a.reviews[1]["flags"]) == {"commit_late", "reveal_without_commit"}


def test_open_opinion_does_not_count_under_commit_reveal():
    i = A_
    m = tx("in", 1, D.review_memo(SLUG, 1, CODES[i], "veto", 1, votekey.key_at(SEEDS[i], 1)), DRAW_H + 1)
    a = go([m])
    assert statuses(a) == ["unsealed"] and not lines(a)[SEALED][0]


def test_commit_by_a_reviewer_not_drawn_is_flagged_by_the_draw_line():
    other = next(i for i, c in enumerate(CODES) if c not in DRAWN)
    a = go([commit(other, "veto", DRAW_H + 1)])
    assert statuses(a) == ["not_drawn"] and lines(a)[SEALED][0]
    assert not lines(a)["P1 review opinions only from drawn reviewers"][0]


def test_forged_reveal_from_outside_is_ignored():
    """A reveal carries the reviewer's key: a stranger's reveal for A's code fails the key check and is ignored."""
    forged = tx("in", 1, D.reveal_memo(SLUG, 1, CODES[A_], "approve", SALT, 2, votekey.key_at(SEEDS[B_], 2)), DRAW_H + 5)
    a = go([commit(A_, "veto", DRAW_H + 1), commit(B_, "veto", DRAW_H + 1), forged, reveal(A_, "veto", DRAW_H + 6)])
    assert statuses(a) == ["committed", "committed", "bad_key", "revealed"] and a.ok


def test_reveal_must_use_a_higher_key_level_than_the_commit():
    a = go([commit(A_, "veto", DRAW_H + 1, level=4), commit(B_, "veto", DRAW_H + 1),
            reveal(A_, "veto", DRAW_H + 3, level=4)])
    assert statuses(a)[2] == "stale_key"


def test_second_commitment_does_not_replace_the_first():
    a = go([commit(A_, "veto", DRAW_H + 1, level=1), commit(A_, "approve", DRAW_H + 2, level=2, salt="x" * 16),
            commit(B_, "veto", DRAW_H + 2), reveal(A_, "approve", DRAW_H + 3, level=3, salt="x" * 16)])
    assert statuses(a) == ["committed", "duplicate", "committed", "reveal_mismatch"]


def test_commitment_never_opened_is_listed_not_failed():
    a = go([commit(A_, "veto", DRAW_H + 1), commit(B_, "approve", DRAW_H + 1), reveal(A_, "veto", DRAW_H + 2)])
    assert a.ok and a.reviews[1]["not_revealed"] == [CODES[B_]]


def test_commitment_and_memo_validation():
    with pytest.raises(MemoError):
        D.commitment(SLUG, 1, CODES[0], "maybe", SALT)
    with pytest.raises(MemoError):
        D.commitment(SLUG, 1, CODES[0], "veto", "short")
    with pytest.raises(MemoError):
        D.commit_memo(SLUG, 1, CODES[0], "abc", 1, votekey.key_at(SEEDS[0], 1))
    assert D.parse_review_memo("AQ1|x|RREVEAL|P1|" + CODES[0] + "|veto|bad salt!|1.0123456789ABCDEF") is None


def test_rule_dict_round_trip_with_commit_reveal():
    d = RULE.to_dict()
    assert d["review_commit_reveal"] == {"commit_blocks": COMMIT, "reveal_blocks": REVEAL}
    assert ReviewDrawRule.from_dict(d) == RULE
