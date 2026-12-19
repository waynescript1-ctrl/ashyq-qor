"""Sealed donor votes (campaign rule ``secret_ballot``, core/ballot.py, core/governance.py).

Donors commit to sha256 of their choice and a salt until the deadline (VCOMMIT, authenticated with the code's vote
key) and open it after the deadline (VREVEAL). Before the deadline nobody, the operator included, can read a choice
or a running tally from the fund's viewing key; only openings inside the reveal window count. Hostile cases: plain or
early votes, wrong or copied openings, late and repeated reveals, copied commit keys, payouts while reveals run."""

import json

import pytest

from core import audit as A
from core import ballot as B
from core import votekey
from core.governance import SecretBallotRule, VoteRule, my_vote, proposal_digest, tally_all
from core.memo import MemoError, anchor_memo, parse_memo, spend_memo, vote_memo
from core.models import LedgerTx, Proposal

ZEC = 100_000_000
SLUG, OTHER = "ballot-test", "open-test"
H0, PIN, DL, REVEAL = 1000, 1001, 1100, 20
UNTIL = DL + REVEAL
TIP = 1300
SEEDS = [f"{i}ABCDEF123456789" for i in range(4)]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
RULE = SecretBallotRule(reveal_blocks=REVEAL)
SALTS = [f"S{i}" + "aZ9" * 8 for i in range(4)]  # 26 characters each
_n = iter(range(1, 1_000_000))


def tx(direction, amount, memo, height, tip=TIP):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else tip - height + 1, seen_at="")


def prop(pid=1, slug=SLUG):
    return Proposal(id=pid, campaign_slug=slug, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC // 2,
                    recipient="r", deadline_height=DL, created_at="")


def base(p, weights=(3, 2, 1, 1)):
    rows = [tx("in", w * ZEC, f"AQ1|{p.campaign_slug}|{CODES[i]}|", H0) for i, w in enumerate(weights)]
    return rows + [tx("out", 10_000, anchor_memo(p.campaign_slug, p.id, proposal_digest(p)), PIN)]


def commit(i, choice, height, level=1, salt=None, pid=1, slug=SLUG, digest=None):
    d = digest or B.commitment(slug, pid, CODES[i], choice, salt or SALTS[i])
    return tx("in", 10_000, B.commit_memo(slug, pid, CODES[i], d, level, votekey.key_at(SEEDS[i], level)), height)


def reveal(i, choice, height, salt=None, pid=1, code=None):
    return tx("in", 10_000, B.reveal_memo(SLUG, pid, code or CODES[i], choice, salt or SALTS[i]), height)


def plain(i, choice, height, level=1, pid=1, slug=SLUG):
    return tx("in", 10_000, vote_memo(slug, pid, CODES[i], choice, level, votekey.key_at(SEEDS[i], level)), height)


def tally(rows, tip=TIP, p=None, **kw):
    p = p or prop()
    rules = kw.pop("ballot_rules", {SLUG: RULE})
    return tally_all([p], rows, tip, ballot_rules=rules, **kw)[p.id]


def audit(rows, tip=TIP, props=None):
    return A.audit(rows, [SLUG, OTHER], props or [prop()], tip, ballot_rules={SLUG: RULE})


def lines(a):
    return {name: (ok, detail) for name, ok, detail in a.checks}


HIDDEN = "P1 sealed ballots: no choice public before the deadline"
OPENS = "P1 counted ballots open their commitments"


# --- the memos ------------------------------------------------------------------------------------------------


def test_memos_round_trip_and_old_readers_see_foreign():
    d = B.commitment(SLUG, 1, CODES[0], "for", SALTS[0])
    assert d == B.commitment(SLUG, 1, CODES[0], "yes", SALTS[0])  # for = yes, as in plain votes
    cm = B.commit_memo(SLUG, 1, CODES[0], d, 7, votekey.key_at(SEEDS[0], 7))
    rm = B.reveal_memo(SLUG, 1, CODES[0], "yes", SALTS[0])
    pc, pr = B.parse_commit_memo(cm), B.parse_reveal_memo(rm)
    assert (pc.kind, pc.campaign_slug, pc.proposal_id, pc.donor_code, pc.text, pc.vote_level) == (
        "vcommit", SLUG, 1, CODES[0], d, 7)
    assert (pr.kind, pr.choice, pr.text) == ("vreveal", "yes", SALTS[0])
    assert "yes" not in cm and "no|" not in cm  # the commit memo carries no choice
    assert len(cm.encode()) <= 512 and len(rm.encode()) <= 512
    for m in (cm, rm):
        assert parse_memo(m).kind == "foreign"  # older readers: no donation, no vote, no weight
    assert B.parse_commit_memo(rm) is None and B.parse_reveal_memo(cm) is None
    assert B.parse_reveal_memo(rm.replace(SALTS[0], "short")) is None


def test_salt_too_short_to_brute_force_is_refused():
    """Three choices only: a short salt would let anyone try them against the hash. 22+ characters (128 bits)."""
    with pytest.raises(MemoError):
        B.commitment(SLUG, 1, CODES[0], "yes", "a" * 21)
    with pytest.raises(MemoError):
        B.commitment(SLUG, 1, CODES[0], "maybe", SALTS[0])
    s = B.new_salt()
    assert len(s) == 32 and s.isalnum() and s != B.new_salt()


def test_cli_builds_both_memos(capsys):
    assert B._main(["commit", "--slug", SLUG, "--proposal", "1", "--choice", "no", "--seed", SEEDS[1],
                    "--level", "3"]) == 0
    out = capsys.readouterr().out.splitlines()
    salt = out[0].rsplit(" ", 1)[1]
    pc = B.parse_commit_memo(out[1])
    assert pc.donor_code == CODES[1] and pc.text == B.commitment(SLUG, 1, CODES[1], "no", salt)
    assert votekey.verify(pc.vote_key, 3, CODES[1])
    B._main(["reveal", "--slug", SLUG, "--proposal", "1", "--choice", "no", "--code", CODES[1], "--salt", salt])
    assert B.parse_reveal_memo(capsys.readouterr().out.strip()).choice == "no"


# --- what is hidden, and when -----------------------------------------------------------------------------------


def test_before_the_deadline_nobody_reads_a_choice_or_a_running_tally():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010, salt=SALTS[0]), commit(1, "no", 1020), commit(2, "yes", 1030)]
    t = tally(rows, tip=1050)
    assert t.status == "open" and (t.yes_zat, t.no_zat, t.yes_voters, t.no_voters) == (0, 0, 0, 0)
    assert [v.choice for v in t.votes] == ["sealed"] * 3 and {v.status for v in t.votes} == {"sealed"}
    blob = json.dumps(t.to_dict())
    assert '"choice": "yes"' not in blob and '"choice": "no"' not in blob
    # the viewing key shows the memos themselves: no choice in any of them
    assert not any(w in r.memo_raw.split("|") for r in rows[-3:] for w in ("yes", "no", "abstain"))
    a = audit(rows, tip=1050)
    assert a.ok, a.checks
    assert lines(a)[HIDDEN] == (True, "3 sealed so far, reveals from block 1101")


def test_reveal_after_the_deadline_counts_with_the_weight_at_the_deadline():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), commit(1, "no", 1020), commit(2, "yes", 1030),
                      reveal(0, "yes", 1101), reveal(1, "no", 1105), reveal(2, "yes", UNTIL)]
    during = tally(rows, tip=1110)  # reveal window still open: no result yet
    assert during.status == "open" and during.blocks_left == UNTIL - 1110
    t = tally(rows)
    assert t.status == "approved" and (t.yes_zat, t.no_zat) == (4 * ZEC, 2 * ZEC)
    assert sorted(v.status for v in t.votes) == ["counted"] * 3 and t.finalized
    assert t.ballot["not_revealed"] == [] and t.ballot["flags"] == []
    a = audit(rows)
    assert a.ok, a.checks
    assert lines(a)[HIDDEN] == (True, f"3 sealed, 3 revealed in blocks 1101..{UNTIL}, 0 not revealed")
    assert lines(a)[OPENS] == (True, "3 counted, each re-hashed to its commitment")


def test_a_voter_who_never_reveals_keeps_the_choice_hidden_and_is_not_counted():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), commit(1, "no", 1020), reveal(1, "no", 1101)]
    t = tally(rows)
    assert t.status == "rejected" and (t.yes_zat, t.no_zat) == (0, 2 * ZEC)
    row = next(v for v in t.votes if v.donor_code == CODES[0])
    assert (row.status, row.choice) == ("not_revealed", "sealed")
    assert t.ballot["not_revealed"] == [CODES[0]]
    assert audit(rows).ok


def test_without_the_rule_sealed_memos_are_no_vote_and_outputs_keep_their_shape():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), reveal(0, "yes", 1101), plain(1, "no", 1020, level=1)]
    t = tally_all([p], rows, TIP)[1]
    assert (t.yes_zat, t.no_zat) == (0, 2 * ZEC) and "ballot" not in t.to_dict()
    assert all("ballot" not in v for v in t.to_dict()["votes"])
    assert t.blocks_left == 0 and t.finalized
    a = A.audit(rows, [SLUG], [p], TIP)
    assert not any("sealed" in n for n, _, _ in a.checks)


# --- hostile cases ----------------------------------------------------------------------------------------------


def test_attack_plain_vote_under_the_rule_is_unsealed_and_not_counted():
    p = prop()
    rows = base(p) + [plain(0, "yes", 1010), commit(1, "no", 1020), reveal(1, "no", 1101)]
    t = tally(rows)
    assert (t.yes_zat, t.no_zat) == (0, 2 * ZEC)
    assert next(v for v in t.votes if v.donor_code == CODES[0]).status == "unsealed"
    a = audit(rows)
    assert a.ok  # the voter's own leak, not the fund's: a warning, not a failure
    assert "WARNING 1 voters made their choice public early (unsealed)" in lines(a)[HIDDEN][1]


def test_attack_reveal_before_the_deadline_does_not_count_then_a_proper_reveal_does():
    p = prop()
    early = reveal(0, "yes", 1050)
    rows = base(p) + [commit(0, "yes", 1010), early]
    t = tally(rows)
    assert t.ballot["reveals"][0]["status"] == "reveal_early" and t.yes_zat == 0
    assert "reveal_early" in t.ballot["flags"]
    t2 = tally(rows + [reveal(0, "yes", 1102)])
    assert t2.yes_zat == 3 * ZEC
    assert "reveal_early" in lines(audit(rows))[HIDDEN][1]


def test_attack_wrong_salt_or_flipped_choice_is_a_mismatch():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), reveal(0, "no", 1101), reveal(0, "yes", 1102, salt="x" * 30),
                      reveal(0, "yes", 1103)]
    t = tally(rows)
    assert [e["status"] for e in t.ballot["reveals"]] == ["reveal_mismatch", "reveal_mismatch", "revealed"]
    assert (t.yes_zat, t.no_zat) == (3 * ZEC, 0)
    ok, detail = lines(audit(rows))[OPENS]
    assert ok and detail.endswith("; ignored reveals: reveal_mismatch 2")  # no key on a reveal: noise, not a breach


def test_attack_copying_another_codes_commitment_opens_nothing():
    """B copies A's commitment into its own VCOMMIT, then reuses A's revealed salt and choice: the code is inside the
    hash, so B's commitment opens for nobody."""
    p = prop()
    a_digest = B.commitment(SLUG, 1, CODES[0], "yes", SALTS[0])
    rows = base(p) + [commit(0, "yes", 1010), commit(1, "yes", 1011, digest=a_digest),
                      reveal(0, "yes", 1101), reveal(1, "yes", 1102, salt=SALTS[0])]
    t = tally(rows)
    assert [e["status"] for e in t.ballot["reveals"]] == ["revealed", "reveal_mismatch"]
    assert t.yes_zat == 3 * ZEC and t.ballot["not_revealed"] == [CODES[1]]


def test_attack_late_reveal_and_duplicate_reveal():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), commit(1, "no", 1011), reveal(0, "yes", 1101),
                      reveal(0, "yes", 1102), reveal(1, "no", UNTIL + 1)]
    t = tally(rows)
    assert [e["status"] for e in t.ballot["reveals"]] == ["revealed", "duplicate", "reveal_late"]
    assert (t.yes_zat, t.no_zat) == (3 * ZEC, 0) and t.ballot["flags"] == ["duplicate", "reveal_late"]
    assert lines(audit(rows))[OPENS][1].endswith("ignored reveals: duplicate 1, reveal_late 1")


def test_reveal_without_commit_and_commit_after_the_deadline():
    p = prop()
    rows = base(p) + [reveal(2, "yes", 1101), commit(3, "yes", DL + 1), reveal(3, "yes", DL + 2)]
    t = tally(rows)
    assert [e["status"] for e in t.ballot["reveals"]] == ["reveal_without_commit", "reveal_without_commit"]
    assert next(v for v in t.votes if v.donor_code == CODES[3]).status == "late" and t.status == "no_votes"


def test_last_commit_binds_and_an_earlier_opening_is_a_mismatch():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010, level=1, salt="A" * 24), commit(0, "no", 1020, level=2, salt="B" * 24),
                      reveal(0, "yes", 1101, salt="A" * 24), reveal(0, "no", 1102, salt="B" * 24)]
    t = tally(rows)
    assert [v.status for v in t.votes] == ["replaced", "counted"]
    assert [e["status"] for e in t.ballot["reveals"]] == ["reveal_mismatch", "revealed"]
    assert (t.yes_zat, t.no_zat) == (0, 3 * ZEC)


def test_attack_commit_key_copied_into_a_vote_elsewhere_is_stale():
    """A VCOMMIT reveals a key of the code's chain. Someone copies it into a plain vote on a proposal of a campaign
    without the rule, in a later block: one key chain per code, so the copy is stale_key."""
    p, q = prop(), prop(pid=2, slug=OTHER)
    rows = base(p) + base(q) + [commit(0, "yes", 1010, level=5), plain(0, "no", 1011, level=5, pid=2, slug=OTHER)]
    res = tally_all([p, q], rows, TIP, ballot_rules={SLUG: RULE})
    assert res[2].votes[0].status == "stale_key" and res[2].no_zat == 0
    # and the vote builder will not offer that level again
    assert my_vote([p, q], rows, 1050, CODES[0])["next_level"] == 6


def test_attack_same_block_copy_of_a_commit_cancels_both_but_the_donor_recommits():
    p = prop()
    key = votekey.key_at(SEEDS[0], 1)
    fake = tx("in", 10_000, B.commit_memo(SLUG, 1, CODES[0], "f" * 64, 1, key), 1010)
    rows = base(p) + [commit(0, "yes", 1010), fake]
    t = tally(rows)
    assert {v.status for v in t.votes} == {"stale_key"}
    t2 = tally(rows + [commit(0, "yes", 1012, level=2), reveal(0, "yes", 1101)])
    assert t2.yes_zat == 3 * ZEC


def test_commit_from_a_code_without_donation_gives_nothing():
    p = prop()
    rows = base(p, weights=(3, 2, 1)) + [commit(3, "yes", 1010), reveal(3, "yes", 1101)]
    t = tally(rows)
    assert t.votes[0].status == "no_weight" and t.ballot["reveals"][0]["status"] == "reveal_without_commit"


def test_rules_still_apply_after_the_opening_cap_and_abstain():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), commit(1, "abstain", 1011), reveal(0, "yes", 1101),
                      reveal(1, "abstain", 1101)]
    t = tally(rows, vote_rules={SLUG: VoteRule(weight_cap_zat=ZEC, abstain=True)})
    assert (t.yes_zat, t.abstain_zat, t.abstain_voters) == (ZEC, ZEC, 1)  # both capped at 1 ZEC
    assert [v.capped_from_zat for v in t.votes] == [3 * ZEC, 2 * ZEC]
    t0 = tally(rows)  # without a rule that counts abstain: opened, but no vote
    assert [v.status for v in t0.votes] == ["counted", "abstain_ignored"] and t0.abstain_voters == 0


def test_attack_payout_while_reveals_still_run_is_flagged_and_fails_the_audit():
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), reveal(0, "yes", 1101),
                      tx("out", ZEC // 2, spend_memo(SLUG, "paid", proposal_id=1), 1105)]
    t = tally(rows)
    assert t.status == "approved" and t.spends[0]["flag"] == "before_deadline" and t.spent_zat == 0
    assert not lines(audit(rows))["P1 spends backed by the vote"][0]
    ok_rows = rows[:-1] + [tx("out", ZEC // 2, spend_memo(SLUG, "paid", proposal_id=1), UNTIL + 11)]
    assert tally(ok_rows).spent_zat == ZEC // 2 and audit(ok_rows).ok


def test_audit_line_fails_on_a_tampered_tally():
    """The second line re-hashes every counted vote from the tally's own lists: a counted vote whose choice was
    swapped after counting (a broken or dishonest tally) fails."""
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), reveal(0, "yes", 1101)]
    t = tally(rows).to_dict()
    assert B.check_lines(1, t)[1][1]
    t["votes"][0]["choice"] = "no"
    assert not B.check_lines(1, t)[1][1]
    t["votes"][0]["choice"] = "yes"
    t["ballot"]["reveals"][0]["block_height"] = DL  # an opening inside the voting period
    assert not B.check_lines(1, t)[1][1]


def test_audit_lines_in_three_languages():
    p = prop()
    t = tally(base(p) + [commit(0, "yes", 1010), reveal(0, "yes", 1101)]).to_dict()
    by = {lang: B.check_lines(1, t, lang) for lang in ("en", "ru", "kk")}
    assert by["en"][0][0] == HIDDEN
    assert by["ru"][0][0].startswith("P1 тайные бюллетени") and by["kk"][0][0].startswith("P1 жабық бюллетеньдер")
    assert [ok for _, ok, _ in by["ru"]] == [ok for _, ok, _ in by["kk"]] == [True, True]
    for key, texts in B.TEXT.items():
        assert set(texts) == {"en", "ru", "kk"}, key


def test_rule_from_fund_file_and_export_round_trip(tmp_path):
    assert SecretBallotRule.from_dict({"reveal_blocks": 5}) == SecretBallotRule(5)
    for bad in ({}, {"reveal_blocks": 0}, {"reveal_blocks": True}, {"reveal_blocks": 5, "x": 1}):
        with pytest.raises(ValueError):
            SecretBallotRule.from_dict(bad)
    assert A.ballot_rules_of([{"slug": SLUG, "secret_ballot": {"reveal_blocks": REVEAL}}, {"slug": OTHER}]) == {
        SLUG: RULE}
    p = prop()
    rows = base(p) + [commit(0, "yes", 1010), reveal(0, "yes", 1101)]
    doc = A.export_doc(rows, TIP, [SLUG], [p], "testnet", ballot_rules={SLUG: RULE})
    assert doc["ballot_rules"] == {SLUG: {"reveal_blocks": REVEAL}}
    assert "ballot_rules" not in A.export_doc(rows, TIP, [SLUG], [p], "testnet")
    f = tmp_path / "x.json"
    f.write_bytes(A.canonical_json(doc))
    assert A.main(["verify", "--from-export", str(f)]) == 0
