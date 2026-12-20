"""Vote attack lab (tools/vote_attacks.py): every named attack is caught by the check it names, honest cases count,
and the two gaps the lab found (a token copied to another proposal of its round, a vote memo on a transparent
receive) stay closed."""

from __future__ import annotations

import pytest

from core import anonvote as av
from core.governance import tally_all, weights
from core.memo import donation_memo, vote_memo
from core.models import LedgerTx, pool_is_transparent
from core import votekey
from tools import retally
from tools import vote_attacks as va
from tools.__main__ import main as tools_main

CASES = {c.key: c for c in va.CASES}
ATTACKS = sorted(k for k, c in CASES.items() if c.kind == "attack")
HONEST = sorted(k for k, c in CASES.items() if c.kind == "honest")

REQUIRED = {"ballot_stuffing", "double_vote", "vote_over_weight", "replay_other_proposal", "replay_other_round",
            "forged_blind_signature", "ballot_after_deadline", "tampered_tally_club", "tampered_tally_anon",
            "vote_on_transparent_tx", "spend_against_vote", "reused_token_same_block", "changed_proposal_text"}


def test_lab_has_the_named_attacks_and_honest_cases():
    assert REQUIRED <= set(ATTACKS)
    assert len(ATTACKS) >= 10 and len(HONEST) >= 5
    assert len(CASES) == len(va.CASES)
    assert all(c.check for c in va.CASES)


@pytest.mark.parametrize("key", ATTACKS)
def test_attack_is_caught(key):
    r = va.run_one(CASES[key])
    assert r["ok"], f"{key} MISSED: {r['observed']}"


@pytest.mark.parametrize("key", HONEST)
def test_honest_case_passes(key):
    r = va.run_one(CASES[key])
    assert r["ok"], f"{key} FAIL: {r['observed']}"


def test_lab_notices_a_broken_check(monkeypatch):
    """Not vacuous: with signature checks switched off the forged ballot is MISSED and the CLI exits 1."""
    monkeypatch.setattr(av.bs, "verify", lambda *a, **k: True)
    assert not va.run_one(CASES["forged_blind_signature"])["ok"]
    assert not va.run_one(CASES["replay_other_round"])["ok"]


def test_cli_prints_caught_and_exit_code(capsys, monkeypatch):
    sub = [CASES["ballot_stuffing"], CASES["anon_double_vote"], CASES["honest_anon_round"]]
    monkeypatch.setattr(va, "CASES", sub)
    assert tools_main(["vote-attacks"]) == 0
    out = capsys.readouterr().out
    assert "CAUGHT  ballot_stuffing" in out and "check:" in out and "2 of 2 attacks caught, 1 of 1 honest" in out
    monkeypatch.setattr(va, "CASES", [va.Case("fake", "attack", "x", "x", "x", lambda: (False, "got through"))])
    assert tools_main(["vote-attacks"]) == 1
    assert "MISSED  fake" in capsys.readouterr().out


# --- the fix: a token copied from the chain to another proposal of its round ------------------------------------


def test_token_copied_to_other_proposal_is_token_reused_in_core_and_retally():
    c = va.club()
    own = c.ballot(0, 10, "yes", 130)
    stolen = c.ballot(0, 11, "no", 140, tag="thief")
    same_block = [c.ballot(1, 10, "yes", 150), c.ballot(1, 11, "yes", 150)]
    r = c.count()
    assert c.status(r, own) == "counted" and c.status(r, stolen) == "token_reused"
    assert [c.status(r, t) for t in same_block] == ["counted", "counted"]
    assert c.votes(r, 11) == (1, 0, 0) and r["rejected"]["token_reused"] == 1
    # the separate recount (no project import) gives the same statuses
    export = {"tip_height": 210, "proposals": list(c.props.values()), "rows": c.rows + c.extra}
    fund = {"anon_rounds": [c.rnd.to_dict(), c.rnd2.to_dict()]}
    mine = retally.anon_recount(export, fund)
    assert mine["statuses"][stolen] == "token_reused" and mine["statuses"][own] == "counted"
    assert all(mine["statuses"][t] == "counted" for t in same_block)


def test_conflicted_token_still_votes_later_on_its_proposal():
    """token_reused looks only at counted ballots: a same-block conflict uses nothing up (unchanged rule)."""
    c = va.club()
    c.ballot(2, 10, "yes", 150)
    c.ballot(2, 10, "no", 150, tag="copy")
    later = c.ballot(2, 10, "yes", 160, tag="again")
    assert c.status(c.count(), later) == "counted"


# --- the fix: no vote, ballot or weight from a transparent-only row -----------------------------------------------


def _tx(txid, memo, amount, h, pool):
    return LedgerTx(txid=txid, campaign_slug=None, direction="in", amount_zat=amount, memo_raw=memo,
                    block_height=h, confirmations=10, pool=pool, donor_code=None, note="", seen_at=0)


def test_pool_is_transparent():
    assert pool_is_transparent("transparent") and pool_is_transparent("Transparent")
    assert not pool_is_transparent("") and not pool_is_transparent("orchard")
    assert not pool_is_transparent("orchard+transparent")  # the memo came from the shielded output


def test_transparent_rows_give_no_weight_and_no_vote():
    from core.models import Proposal

    seed = votekey.crockford_encode(b"\x07" * 10)
    code = votekey.donor_code_for_seed(seed)
    slug = "baspana-almaty"
    ledger = [_tx("a" * 64, donation_memo(slug, code), 300_000_000, 10, "transparent"),
              _tx("b" * 64, donation_memo(slug, code), 100_000_000, 11, "orchard"),
              _tx("c" * 64, vote_memo(slug, 1, code, "yes", 0, votekey.key_at(seed, 0)), 10_000, 12, "transparent")]
    assert weights(ledger, slug) == {code: 100_000_000}
    p = Proposal(id=1, campaign_slug=slug, title_kk="t", title_ru="t", title_en="t", amount_zat=1,
                 recipient="r", deadline_height=100, created_at="")
    t = tally_all([p], ledger, 200)[1]
    assert t.yes_zat == 0 and not t.votes
    ledger[2] = _tx("c" * 64, ledger[2].memo_raw, 10_000, 12, "orchard")
    t = tally_all([p], ledger, 200)[1]
    assert t.yes_zat == 100_000_000 and [v.status for v in t.votes] == ["counted"]


def test_transparent_ballot_is_not_a_ballot_anywhere():
    c = va.club()
    tx = c.ballot(3, 10, "yes", 150, pool="transparent")
    assert c.status(c.count(), tx) == "not a ballot"
    export = {"tip_height": 210, "proposals": list(c.props.values()), "rows": c.rows + c.extra}
    mine = retally.anon_recount(export, {"anon_rounds": [c.rnd.to_dict(), c.rnd2.to_dict()]})
    assert tx not in mine["statuses"]
