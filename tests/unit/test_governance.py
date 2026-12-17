"""Donors decide: vote keys, vote memos, tally rules, spends under proposals."""

from dataclasses import replace

import pytest

from core import votekey
from core.chain_mock import (
    BASE_HEIGHT,
    DEMO_CAMPAIGNS,
    DEMO_PROPOSALS,
    DEMO_TIP,
    DEMO_VOTERS,
    MockChain,
    demo_voter_code,
)
from core.governance import (
    VOTE_AMOUNT_ZAT,
    VoteError,
    build_vote,
    build_vote_from_seed,
    key_levels,
    next_level,
    proposal_digest,
    tally,
    tally_all,
)
from core.memo import MemoError, parse_memo, spend_memo, vote_memo
from core.models import LedgerTx
from core.sync import sync
from core.zip321 import parse_uri

ZEC = 100_000_000
SHELTER = DEMO_CAMPAIGNS[0]
P1, P2, P3 = DEMO_PROPOSALS


# --- vote keys ---------------------------------------------------------------


def test_votekey_known_answer():
    """Same vector is checked against the browser implementation (web/app.js)."""
    seed = "0123456789ABCDEF"
    assert votekey.key_at(seed, 0) == "7NS9NANXQWWV3HWA"
    assert votekey.key_at(seed, 1) == "N287TZHAERKN66K9"
    assert votekey.donor_code_for_seed(seed) == "05VA0QHP"
    assert votekey.key_at(seed, votekey.CHAIN_LEN) == seed


def test_votekey_chain_verifies_every_level_and_rejects_others():
    seed = votekey.generate_seed()
    code = votekey.donor_code_for_seed(seed)
    for lvl in (0, 1, 7, votekey.CHAIN_LEN):
        assert votekey.verify(votekey.key_at(seed, lvl), lvl, code)
    k3 = votekey.key_at(seed, 3)
    assert not votekey.verify(k3, 2, code)  # wrong level
    assert not votekey.verify(k3, 3, "ZZZZZZZZ")  # other code
    assert not votekey.verify("not a key", 3, code)
    assert not votekey.verify(k3, -1, code) and not votekey.verify(k3, 999, code)
    # a lower level is computable from a higher one, never the other way
    assert votekey.step(votekey.key_at(seed, 4)) == k3


def test_seed_format_and_normalisation():
    seed = "0123456789ABCDEF"
    f = votekey.format_seed(seed)
    assert f == "0123-4567-89AB-CDEF"
    assert votekey.donor_code_for_seed(f.lower().replace("0", "o")) == votekey.donor_code_for_seed(seed)
    with pytest.raises(MemoError):
        votekey.key_at("short", 0)


# --- memos -------------------------------------------------------------------


def test_vote_memo_roundtrip_and_spec_layout():
    seed = DEMO_VOTERS["aigerim"]
    code = demo_voter_code("aigerim")
    m = vote_memo("baspana-almaty", 2, code, "YES", 5, votekey.key_at(seed, 5))
    assert m.startswith(f"AQ1|baspana-almaty|VOTE|P2|{code}|yes|5.")
    pm = parse_memo(m)
    assert (pm.kind, pm.campaign_slug, pm.donor_code, pm.proposal_id, pm.choice, pm.vote_level) == (
        "vote", "baspana-almaty", code, 2, "yes", 5)
    assert pm.vote_key == votekey.key_at(seed, 5)
    assert len(m.encode()) <= 512


@pytest.mark.parametrize("memo", [
    "AQ1|baspana-almaty|VOTE|P2|36GTMJHQ|maybe|0.7NS9NANXQWWV3HWA",
    "AQ1|baspana-almaty|VOTE|P2|36GTMJHQ|yes",
    "AQ1|baspana-almaty|VOTE|PX|36GTMJHQ|yes|0.7NS9NANXQWWV3HWA",
    "AQ1|baspana-almaty|VOTE|P2|BADCODE|yes|0.7NS9NANXQWWV3HWA",
    "AQ1|baspana-almaty|VOTE|P2|36GTMJHQ|yes|0.SHORT",
])
def test_malformed_votes_are_foreign(memo):
    pm = parse_memo(memo)
    assert pm.kind == "foreign" and pm.campaign_slug == "baspana-almaty"


def test_spend_memo_with_proposal_reference():
    m = spend_memo("baspana-almaty", "Чек №4471", proposal_id=1)
    assert m == "AQ1|baspana-almaty|OUT|P1|Чек №4471"
    pm = parse_memo(m)
    assert (pm.kind, pm.proposal_id, pm.text) == ("spend", 1, "Чек №4471")
    # a plain receipt that happens to start with P is not a reference
    pm = parse_memo("AQ1|a|OUT|Paid the vet")
    assert pm.proposal_id is None and pm.text == "Paid the vet"
    with pytest.raises(MemoError):
        vote_memo("a", 0, "36GTMJHQ", "yes", 0, "7NS9NANXQWWV3HWA")


# --- tally on the demo fixture ----------------------------------------------


@pytest.fixture
def synced(seeded):
    store, chain = seeded
    sync(chain, store)
    return store, chain


def _tallies(store):
    return tally_all(store.list_proposals(), store.list_ledger(), store.get_tip())


def test_demo_tallies(synced):
    store, _ = synced
    t = _tallies(store)
    assert (t[1].status, t[1].yes_zat, t[1].no_zat, t[1].yes_voters, t[1].no_voters) == (
        "approved", int(1.95 * ZEC), int(0.15 * ZEC), 3, 1)
    assert (t[3].status, t[3].yes_zat, t[3].no_zat) == ("rejected", int(0.35 * ZEC), int(1.6 * ZEC))
    assert t[2].status == "open" and t[2].blocks_left == P2.deadline_height - DEMO_TIP
    assert (t[2].yes_zat, t[2].no_zat) == (int(0.75 * ZEC), 1 * ZEC)
    statuses = {(v.donor_code, v.status) for v in t[2].votes}
    assert (demo_voter_code("zhanna"), "no_weight") in statuses
    assert (demo_voter_code("bolat"), "pending") in statuses
    # last vote wins: dana's earlier "no" on P1 is replaced by her "yes"
    dana = [v for v in t[1].votes if v.donor_code == demo_voter_code("dana")]
    assert [(v.choice, v.status) for v in dana] == [("no", "replaced"), ("yes", "counted")]


def test_copied_key_is_ignored(synced):
    store, _ = synced
    t = _tallies(store)
    replay = [v for v in t[3].votes if v.status == "stale_key"]
    assert len(replay) == 1 and replay[0].donor_code == demo_voter_code("aigerim") and replay[0].choice == "yes"


def test_spend_under_approved_proposal(synced):
    store, _ = synced
    t = _tallies(store)
    assert t[1].spent_zat == P1.amount_zat and t[1].flags == []
    assert t[1].spends[0]["note"].startswith("Чек №4471")


def test_tally_is_reproducible_from_raw_chain_rows(synced):
    """No store needed: the raw adapter rows (what any viewing-key holder sees) give the same tally."""
    store, chain = synced
    a = {k: v.to_dict() for k, v in _tallies(store).items()}
    b = {k: v.to_dict() for k, v in tally_all(DEMO_PROPOSALS, chain.list_transactions(), chain.tip_height()).items()}
    assert a == b


def test_pending_vote_counts_once_mined(synced):
    store, chain = synced
    chain.mine()
    sync(chain, store)
    t = _tallies(store)[2]
    assert (t.yes_zat, t.no_zat, t.yes_voters) == (int(1.1 * ZEC), 1 * ZEC, 3)


def test_late_vote_and_weight_only_until_deadline(synced):
    store, chain = synced
    chain.mine(P2.deadline_height - chain.tip_height() + 1)  # past P2's deadline
    seed = DEMO_VOTERS["erlan"]
    code = demo_voter_code("erlan")
    lvl = next_level(store.list_ledger(), code)
    chain.add_tx("in", VOTE_AMOUNT_ZAT, vote_memo("baspana-almaty", 2, code, "no", lvl, votekey.key_at(seed, lvl)),
                 mined=True)
    chain.add_donation("baspana-almaty", code, 50 * ZEC, mined=True)  # after the deadline: no extra weight
    chain.mine()
    sync(chain, store)
    t = _tallies(store)[2]
    late = [v for v in t.votes if v.status == "late"]
    assert len(late) == 1
    assert t.status == "approved"  # bolat's pending yes got mined at the first new block
    assert (t.yes_zat, t.no_zat) == (int(1.1 * ZEC), 1 * ZEC)
    # the late key still raised erlan's level, so it cannot be replayed
    assert key_levels(store.list_ledger())[code] == lvl


def test_reorg_moves_vote_back_to_pending(synced):
    store, chain = synced
    chain.rewind(BASE_HEIGHT + 53)  # dana's change of mind (+54) and erlan's no (+55) leave the chain
    sync(chain, store)
    t = tally(P1, store.list_ledger(), store.get_tip())
    assert t.status == "open"
    dana = [v for v in t.votes if v.donor_code == demo_voter_code("dana")]
    assert [v.status for v in dana] == ["counted", "pending"]


def test_spend_flags(synced):
    store, chain = synced
    chain.add_spend("baspana-almaty", 3 * ZEC, "забор", proposal_id=3, mined=True)  # rejected proposal
    chain.add_spend("baspana-almaty", ZEC, "ещё корм", proposal_id=1, mined=True)  # goes over P1's amount
    chain.add_spend("baspana-almaty", ZEC // 2, "вакцины", proposal_id=2, mined=True)  # voting still open
    chain.mine()
    sync(chain, store)
    t = _tallies(store)
    assert "not_approved" in t[3].flags and t[3].spent_zat == 0
    assert "over_amount" in t[1].flags and t[1].spent_zat == P1.amount_zat + ZEC
    assert "before_deadline" in t[2].flags


def _spend_row(pid: int, height: int | None, tip: int, amount: int = ZEC // 10, tag: str = "") -> LedgerTx:
    return LedgerTx(txid=f"spend-{pid}-{height}-{tag}", campaign_slug=None, direction="out", amount_zat=amount,
                    memo_raw=spend_memo("baspana-almaty", "invoice " + tag, proposal_id=pid), donor_code=None,
                    note="", block_height=height, confirmations=0 if height is None else tip - height + 1,
                    seen_at="")


def test_spend_mined_before_finality_is_flagged_not_counted():
    """P1 is approved at its deadline, but final only FINALITY_DEPTH blocks later: a spend in between
    (or at the deadline block itself) is not backed by a final result."""
    from core.governance import FINALITY_DEPTH
    chain = MockChain()
    base = [t for t in chain.list_transactions() if parse_memo(t.memo_raw).kind != "spend"]
    d = P1.deadline_height
    tip = d + 40
    for h, want in ((d - 1, "before_deadline"), (d, "before_deadline"), (d + 3, "before_finality"),
                    (d + FINALITY_DEPTH, "before_finality"), (d + FINALITY_DEPTH + 1, None)):
        r = tally(P1, base + [_spend_row(1, h, tip)], tip)
        assert r.status == "approved" and r.finalized
        assert r.spends[0].get("flag") == want, (h, r.spends[0])
        assert r.spent_zat == (ZEC // 10 if want is None else 0)
        assert (want in r.flags) if want else r.flags == []


def test_pending_spend_flagged_until_result_is_final():
    from core.governance import FINALITY_DEPTH
    chain = MockChain()
    base = [t for t in chain.list_transactions() if parse_memo(t.memo_raw).kind != "spend"]
    d = P1.deadline_height
    # sent at tip d + 2: it can only be mined inside the finality window
    r = tally(P1, base + [_spend_row(1, None, d + 2)], d + 2)
    assert r.status == "approved" and not r.finalized
    assert r.spends[0]["flag"] == "before_finality" and "before_finality" in r.flags
    # sent once the result is final: lands after deadline + FINALITY_DEPTH
    r = tally(P1, base + [_spend_row(1, None, d + FINALITY_DEPTH)], d + FINALITY_DEPTH)
    assert "flag" not in r.spends[0] and r.flags == []


def test_audit_names_the_flag_of_an_early_spend():
    from core.audit import audit
    chain = MockChain()
    rows = [t for t in chain.list_transactions() if parse_memo(t.memo_raw).kind != "spend"]
    rows.append(_spend_row(1, P1.deadline_height + 3, DEMO_TIP))
    a = audit(rows, [c.slug for c in DEMO_CAMPAIGNS], DEMO_PROPOSALS, DEMO_TIP)
    [(name, ok, detail)] = [c for c in a.checks if c[0] == "P1 spends backed by the vote"]
    assert not ok and "before_finality" in detail


def test_vote_for_proposal_of_other_campaign_is_ignored(synced):
    store, chain = synced
    seed = DEMO_VOTERS["zhanna"]  # gave to auyl-mektep
    code = demo_voter_code("zhanna")
    lvl = next_level(store.list_ledger(), code)
    chain.add_tx("in", VOTE_AMOUNT_ZAT, vote_memo("auyl-mektep", 2, code, "no", lvl, votekey.key_at(seed, lvl)),
                 mined=True)
    chain.mine()
    sync(chain, store)
    t = _tallies(store)[2]
    assert any(v.status == "wrong_campaign" for v in t.votes)


def test_forged_key_is_rejected(synced):
    store, chain = synced
    code = demo_voter_code("dana")
    chain.add_tx("in", VOTE_AMOUNT_ZAT, vote_memo("baspana-almaty", 2, code, "yes", 9, "0123456789ABCDEF"),
                 mined=True)
    chain.mine()
    sync(chain, store)
    t = _tallies(store)[2]
    assert any(v.status == "bad_key" for v in t.votes)
    assert t.no_zat == 1 * ZEC  # dana's real "no" still stands


# --- building a vote ---------------------------------------------------------


def test_build_vote_from_seed_uses_next_level(synced):
    store, _ = synced
    ledger = store.list_ledger()
    v = build_vote_from_seed(P2, SHELTER, ledger, store.get_tip(), "yes", DEMO_VOTERS["dana"], lang="en")
    assert v.donor_code == demo_voter_code("dana")
    assert v.level == 4  # dana used levels 0..3
    assert v.weight_zat == 1 * ZEC and v.amount_zat == VOTE_AMOUNT_ZAT
    [p] = parse_uri(v.uri)
    assert p.address == SHELTER.address and p.amount_zat == VOTE_AMOUNT_ZAT and p.memo_text == v.memo
    assert parse_memo(v.memo).kind == "vote"


def test_build_vote_errors(synced):
    store, _ = synced
    ledger, tip = store.list_ledger(), store.get_tip()
    seed = DEMO_VOTERS["aigerim"]
    with pytest.raises(VoteError, match="voting_closed"):
        build_vote_from_seed(P1, SHELTER, ledger, tip, "yes", seed)
    with pytest.raises(VoteError, match="no_weight"):
        build_vote_from_seed(P2, SHELTER, ledger, tip, "yes", DEMO_VOTERS["zhanna"])
    with pytest.raises(VoteError, match="no_weight"):
        build_vote_from_seed(P2, SHELTER, ledger, tip, "yes", votekey.generate_seed())
    with pytest.raises(VoteError, match="stale_level"):
        build_vote(P2, SHELTER, ledger, tip, "yes", vote_key=votekey.key_at(seed, 1), level=1)
    with pytest.raises(VoteError, match="bad_choice"):
        build_vote_from_seed(P2, SHELTER, ledger, tip, "abstain", seed)
    with pytest.raises(VoteError, match="bad_key"):
        build_vote_from_seed(P2, SHELTER, ledger, tip, "yes", "nope")


def test_proposal_digest_changes_with_text():
    assert proposal_digest(P1) == proposal_digest(replace(P1, created_at="later"))
    assert proposal_digest(P1) != proposal_digest(replace(P1, amount_zat=P1.amount_zat + 1))


def test_weight_counts_repeated_code_and_ignores_unconfirmed():
    code = demo_voter_code("bolat")
    seed = DEMO_VOTERS["bolat"]
    rows = [
        LedgerTx("d1", None, "in", 2 * ZEC, f"AQ1|baspana-almaty|{code}|", None, "", 10, 5, "t"),
        LedgerTx("d2", None, "in", 3 * ZEC, f"AQ1|baspana-almaty|{code}|again", None, "", 11, 4, "t"),
        LedgerTx("d3", None, "in", 7 * ZEC, f"AQ1|baspana-almaty|{code}|", None, "", None, 0, "t"),
        LedgerTx("v1", None, "in", VOTE_AMOUNT_ZAT,
                 vote_memo("baspana-almaty", 2, code, "yes", 0, votekey.key_at(seed, 0)), None, "", 12, 3, "t"),
    ]
    t = tally(replace(P2, deadline_height=100), rows, 14)
    assert t.yes_zat == 5 * ZEC and t.yes_voters == 1


def test_scripted_demo_flagged_spends_are_flagged_and_not_counted(monkeypatch):
    """MOCK_FLAGGED_SPENDS=1 (the scripted demo) adds a spend before finality and one for a rejected proposal."""
    from core.chain_mock import MockChain

    chain = MockChain(flagged_spends=True)
    t = tally_all(DEMO_PROPOSALS, chain.list_transactions(), chain.tip_height())
    flags = {s["flag"] for r in t.values() for s in r.spends if "flag" in s}
    assert flags == {"before_finality", "not_approved"}
    assert "before_finality" in t[1].flags and "not_approved" in t[3].flags
    assert t[1].spent_zat == P1.amount_zat and t[3].spent_zat == 0  # left out of the counted spend
    plain = MockChain(flagged_spends=False)
    assert not any("flag" in s for r in tally_all(DEMO_PROPOSALS, plain.list_transactions(), plain.tip_height()).values()
                   for s in r.spends)
    monkeypatch.setenv("MOCK_FLAGGED_SPENDS", "1")
    assert len(MockChain().list_transactions()) == len(chain.list_transactions())
