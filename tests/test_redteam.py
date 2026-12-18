"""Red-team trap suite (tools/redteam.py): every adversarial chain row is rejected."""

import pytest

from core import votekey
from core.memo import parse_memo
from tools import redteam
from tools.__main__ import main as tools_main

ATTACKS = {a.key: a for a in redteam.ATTACKS}


@pytest.mark.parametrize("key", sorted(ATTACKS))
def test_attack_is_rejected(key):
    r = redteam.run_one(ATTACKS[key])
    assert not r["accepted"], f"{key}: {r['why']}"


def test_suite_covers_every_group_and_has_unique_keys():
    assert len(ATTACKS) == len(redteam.ATTACKS) >= 30
    assert {a.group for a in redteam.ATTACKS} == {"votes", "payments", "memos", "proposals", "chain", "sandbox"}


def test_harness_notices_a_broken_key_check(monkeypatch):
    """The checks are not vacuous: with the key check switched off a forged vote gets through."""
    monkeypatch.setattr(votekey, "verify", lambda *a, **k: True)
    r = redteam.run_one(ATTACKS["forged_vote_copied_code"])
    assert r["accepted"] and "tally changed" in r["why"]


def test_harness_notices_app_and_audit_disagreeing(monkeypatch):
    w = redteam.World()
    try:
        s = w.snapshot()
        assert redteam.agree(w, s) is None
        s.totals["baspana-almaty"]["raised_zat"] += 1
        assert "disagree" in redteam.agree(w, s)
    finally:
        w.close()


def test_oversized_memo_credits_nobody():
    m = "AQ1|baspana-almaty|7KQ2M9XD|" + "x" * 600
    assert parse_memo(m).kind == "foreign" and parse_memo(m).donor_code is None
    assert parse_memo(m.encode()).kind == "foreign"
    fits = "AQ1|baspana-almaty|7KQ2M9XD|" + "x" * (512 - 28)
    assert len(fits.encode()) == 512 and parse_memo(fits).kind == "donation"
    assert parse_memo(fits.encode().ljust(512, b"\0")).kind == "donation"


def test_cli_prints_the_headline(capsys):
    assert tools_main(["redteam"]) == 0
    out = capsys.readouterr().out
    assert f"0 of {len(redteam.ATTACKS)} attacks accepted" in out and "ACCEPTED" not in out
