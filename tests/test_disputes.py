"""Disputes after a payout and the committee's sealed resolution (rule ``dispute_window``, core/disputes.py,
docs/DISPUTES.md).

Donors of the campaign dispute a payout with their vote key; enough weight marks it ``disputed`` and holds the
proposal's next payout until a committee member resolves it, naming a Mör seal of the reasoning (checked with the
real Mör batch in tests/fixtures). The approval and the votes never change. Without the rule nothing changes."""

import json
import re
from pathlib import Path

import pytest

from core import audit as A
from core import memo as M
from core import votekey
from core.audit_seal import load_mor
from core.governance import (DISPUTED, PAID_AFTER_REVERSE, PAID_DURING_DISPUTE, DisputeRule, RecipientProposal,
                             VoteRule, check_milestones, key_levels, proposal_digest, tally_all)
from core.memo import anchor_memo, dispute_memo, resolve_memo, spend_memo, vote_memo
from core.models import LedgerTx, Proposal
from tools import quarterly as Q

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "mor-ashyq-qor-q4"
PROOFS, SEALS = FIX / "proofs", FIX / "seals.testnet.json"
SEAL_TX = "975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080"  # mined at 4762217
REASONING = "0f8054421a9ce34a6b448a713244a10d17939680ea3ba6ebf698e42d4ac6c464"  # a sealed document of that batch

ZEC = 100_000_000
SLUG = "dispute-test"
H0 = 4_762_000
DL = H0 + 50
PAY1 = 4_762_300  # M1, above the seal's block
WINDOW = 20
PAY2 = PAY1 + 40  # M2
TIP = PAY2 + 100
SEEDS = [f"{i}123456789ABCDEF" for i in range(6)]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
DONOR_W = [3 * ZEC, ZEC, ZEC]  # codes 0..2 donate; 3 donates to another campaign; 4 is the committee; 5 nothing
COMMITTEE = (CODES[4],)
_n = iter(range(1, 100_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else TIP - height + 1, seen_at="")


def proposal(pid=1, conflicted=()):
    m = [{"title_kk": f"k{i}", "title_ru": f"r{i}", "title_en": f"e{i}", "amount_zat": ZEC // 2} for i in (1, 2)]
    base = dict(id=pid, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC, recipient="r",
                deadline_height=DL, created_at="", milestones=check_milestones(m, ZEC))
    if conflicted:
        return RecipientProposal(**base, conflicted_codes=list(conflicted))
    return Proposal(**base)


def rule(**kw):
    kw = {"blocks": WINDOW, "committee": COMMITTEE, "threshold_bps": 3000, **kw}  # 30 % of 5 ZEC = 1.5 ZEC
    return DisputeRule(**kw)


def base(p, m2_height=None):
    rows = [tx("in", w, f"AQ1|{SLUG}|{CODES[i]}|", H0) for i, w in enumerate(DONOR_W)]
    rows += [tx("in", ZEC, f"AQ1|other-fund|{CODES[3]}|", H0),
             tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1),
             tx("in", 10_000, vote_memo(SLUG, p.id, CODES[0], "yes", 0, votekey.key_at(SEEDS[0], 0)), H0 + 10),
             tx("out", ZEC // 2, spend_memo(SLUG, "first tranche", proposal_id=p.id, milestone=1), PAY1)]
    if m2_height is not None:
        rows.append(tx("out", ZEC // 2, spend_memo(SLUG, "second tranche", proposal_id=p.id, milestone=2), m2_height))
    return rows


def dispute(i, h, level=1, reason="not_delivered", pid=1, slug=SLUG):
    return tx("in", 10_000, dispute_memo(slug, pid, CODES[i], reason, level, votekey.key_at(SEEDS[i], level)), h)


def resolve(i, h, decision="uphold", seal=(SEAL_TX, REASONING), level=1, pid=1):
    return tx("in", 10_000, resolve_memo(SLUG, pid, CODES[i], decision, seal, level, votekey.key_at(SEEDS[i], level)), h)


@pytest.fixture(scope="module")
def mor():
    return load_mor([PROOFS], SEALS)


def run(rows, p=None, r=None, seal=None, vote_rules=None):
    p = p or proposal()
    return tally_all([p], rows, TIP, dispute_rules={SLUG: r or rule()}, dispute_seal=seal,
                     vote_rules=vote_rules)[p.id]


def lines(rows, p=None, r=None, seal=None):
    a = A.audit(rows, [SLUG], [p or proposal()], TIP, dispute_rules={SLUG: r or rule()}, dispute_seal=seal)
    return a, {name: (ok, detail) for name, ok, detail in a.checks}


def memo_status(t):
    return [(m["kind"], m["code"], m["status"]) for m in t.disputes["memos"]]


# --- off by default -----------------------------------------------------------------------------------------


def test_without_the_rule_dispute_memos_change_nothing():
    p = proposal()
    plain = base(p, PAY2)
    extra = plain + [dispute(0, PAY1 + 1), dispute(1, PAY1 + 2), resolve(4, PAY1 + 3)]
    a = tally_all([p], plain, TIP)[1].to_dict()
    b = tally_all([p], extra, TIP)[1].to_dict()
    assert a == b and "disputes" not in b
    assert M.parse_memo(extra[-1].memo_raw).kind == "foreign"  # older readers: no weight, no vote


def test_rule_with_no_dispute_only_adds_its_own_lines():
    p = proposal()
    t = run(base(p, PAY2), p)
    assert t.spent_zat == ZEC and t.flags == [] and t.disputes["payouts"][1]["status"] == "below_threshold"
    a, ls = lines(base(p, PAY2), p)
    assert a.ok and ls["P1 payouts held while disputed"][0] and ls["P1 dispute resolutions sealed"] == (True, "no resolutions")


# --- disputes ---------------------------------------------------------------------------------------------


def test_disputes_reaching_the_threshold_mark_the_payout_and_keep_the_original_decision():
    p = proposal()
    rows = base(p) + [dispute(1, PAY1 + 1), dispute(2, PAY1 + 2)]  # 1 + 1 ZEC >= 1.5 ZEC
    t = run(rows, p)
    pay = t.disputes["payouts"][0]
    assert (pay["status"], pay["disputed_height"], pay["disputed_zat"], pay["disputers"]) == (DISPUTED, PAY1 + 2, 2 * ZEC, 2)
    assert pay["threshold_zat"] == 15 * ZEC // 10 and pay["eligible_zat"] == 5 * ZEC
    assert DISPUTED in t.flags and t.spends[0]["dispute"] == DISPUTED and "flag" not in t.spends[0]
    plain = tally_all([p], rows, TIP)[1]  # the approval, the votes and the payout stay as they were
    assert [v.to_dict() for v in t.votes] == [v.to_dict() for v in plain.votes]
    assert (t.status, t.yes_zat, t.spent_zat) == (plain.status, plain.yes_zat, plain.spent_zat) == ("approved", 3 * ZEC,
                                                                                                    ZEC // 2)


def test_non_donor_dispute_is_ignored():
    """Attack: codes that gave nothing to this campaign (never donated, or donated elsewhere) try to dispute."""
    p = proposal()
    t = run(base(p) + [dispute(5, PAY1 + 1), dispute(3, PAY1 + 1), dispute(1, PAY1 + 2)], p)
    assert sorted(memo_status(t)) == sorted([("dispute", CODES[5], "not_donor"), ("dispute", CODES[3], "not_donor"),
                                             ("dispute", CODES[1], "counted")])
    assert t.disputes["payouts"][0]["disputed_zat"] == ZEC and DISPUTED not in t.flags


def test_double_dispute_counts_once():
    """Attack: one donor disputes the same payout again (a new key level) to add its weight twice."""
    p = proposal()
    t = run(base(p) + [dispute(1, PAY1 + 1, 1), dispute(1, PAY1 + 3, 2, "false_report")], p)
    assert memo_status(t) == [("dispute", CODES[1], "counted"), ("dispute", CODES[1], "duplicate")]
    assert t.disputes["payouts"][0]["disputed_zat"] == ZEC and t.disputes["payouts"][0]["status"] == "below_threshold"


def test_copied_dispute_key_is_stale_and_cannot_become_a_vote():
    """Attack: someone copies a donor's revealed dispute key into another dispute or into a vote."""
    p, p2 = proposal(), proposal(2)
    p2.deadline_height = TIP + 50
    copy_vote = tx("in", 10_000, vote_memo(SLUG, 2, CODES[1], "no", 1, votekey.key_at(SEEDS[1], 1)), PAY1 + 5)
    rows = base(p) + [tx("out", 10_000, anchor_memo(SLUG, 2, proposal_digest(p2)), H0 + 2), dispute(1, PAY1 + 1),
                      dispute(1, PAY1 + 4, reason="other"), copy_vote]
    res = tally_all([p, p2], rows, TIP, dispute_rules={SLUG: rule()})
    assert memo_status(res[1]) == [("dispute", CODES[1], "counted"), ("dispute", CODES[1], "stale_key")]
    assert [v.status for v in res[2].votes] == ["stale_key"]
    assert key_levels(rows)[CODES[1]] == 1  # the page asks for level 2 next


def test_late_dispute_is_ignored():
    p = proposal()
    t = run(base(p) + [dispute(1, PAY1 + WINDOW), dispute(0, PAY1 + WINDOW + 1), dispute(2, PAY1)], p)
    assert memo_status(t) == [("dispute", CODES[2], "no_payout"), ("dispute", CODES[1], "counted"),
                              ("dispute", CODES[0], "late")]
    assert DISPUTED not in t.flags


def test_dispute_naming_another_campaign_is_ignored():
    """Attack: a donor of another fund sends a DISPUTE whose memo names that fund but this proposal's number."""
    p = proposal()
    t = run(base(p) + [dispute(3, PAY1 + 1, slug="other-fund"), dispute(1, PAY1 + 2)], p)
    assert memo_status(t) == [("dispute", CODES[3], "wrong_campaign"), ("dispute", CODES[1], "counted")]
    assert t.disputes["payouts"][0]["disputed_zat"] == ZEC and DISPUTED not in t.flags


def test_dispute_of_a_proposal_that_does_not_exist_holds_nothing():
    """Attack: a dispute names a proposal id the fund never published; it holds no payout and says why."""
    from core.disputes import own_disputes

    p = proposal()
    rows = base(p, PAY2) + [dispute(1, PAY1 + 1, pid=9)]
    t = run(rows, p)
    assert t.spent_zat == ZEC and t.disputes["memos"] == [] and DISPUTED not in t.flags
    mine = own_disputes([p], rows, TIP, CODES[1], None, {SLUG: rule()})
    assert [(m["proposal_id"], m["status"]) for m in mine] == [(9, "unknown_proposal")]


def test_many_small_donors_stay_below_a_weight_threshold():
    """Attack: dispute spam from many tiny donations. The threshold is weight, not a count of codes."""
    p = proposal()
    rows = base(p)
    for i in (3, 5):  # two extra codes give 0.001 ZEC each to this campaign, then dispute
        rows.append(tx("in", 100_000, f"AQ1|{SLUG}|{CODES[i]}|", H0 + 3))
    rows += [dispute(3, PAY1 + 1), dispute(5, PAY1 + 1), dispute(2, PAY1 + 2)]
    t = run(rows, p)
    pay = t.disputes["payouts"][0]
    assert pay["disputers"] == 3 and pay["disputed_zat"] == ZEC + 200_000 < pay["threshold_zat"]
    assert pay["status"] == "below_threshold" and DISPUTED not in t.flags


def test_weight_cap_applies_to_disputes():
    p = proposal()
    t = run(base(p) + [dispute(0, PAY1 + 1)], p, vote_rules={SLUG: VoteRule(weight_cap_zat=ZEC)})
    assert t.disputes["memos"][0]["weight_zat"] == ZEC and t.disputes["payouts"][0]["eligible_zat"] == 3 * ZEC


# --- the hold -----------------------------------------------------------------------------------------------


def test_next_milestone_paid_during_an_open_dispute_is_flagged():
    p = proposal()
    rows = base(p, PAY2) + [dispute(0, PAY1 + 1)]
    t = run(rows, p)
    assert t.spends[1]["flag"] == PAID_DURING_DISPUTE and t.spent_zat == ZEC // 2
    assert t.milestones[1]["spent_zat"] == 0 and PAID_DURING_DISPUTE in t.flags
    a, ls = lines(rows, p)
    assert not a.ok and not ls["P1 payouts held while disputed"][0]
    assert "WARNING open" in ls["P1 payouts held while disputed"][1]
    assert not ls["P1 spends backed by the vote"][0]


def test_payout_in_the_block_the_dispute_opens_is_not_held():
    """Order inside a block is not visible: an event counts only for payouts in later blocks."""
    p = proposal()
    t = run(base(p, PAY1 + 3) + [dispute(0, PAY1 + 3)], p)
    assert "flag" not in t.spends[1] and t.spent_zat == ZEC


# --- resolution ---------------------------------------------------------------------------------------------


def test_sealed_uphold_lifts_the_hold(mor):
    p = proposal()
    rows = base(p, PAY2) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10)]
    t = run(rows, p, seal=mor)
    pay = t.disputes["payouts"][0]
    assert pay["status"] == "upheld" and pay["resolution"]["seal_txid"] == SEAL_TX
    assert pay["resolution"]["commitment"] == REASONING and t.disputes["open"] == 0
    assert "flag" not in t.spends[1] and t.spent_zat == ZEC and DISPUTED in t.flags
    a, ls = lines(rows, p, seal=mor)
    assert a.ok, [c for c in a.checks if not c[1]]
    assert ls["P1 dispute resolutions sealed"] == (True, "1 resolution(s), each with a verified seal")
    assert "upheld at block" in ls["P1 payouts held while disputed"][1]


def test_spend_in_the_resolution_block_is_still_held(mor):
    p = proposal()
    t = run(base(p, PAY1 + 10) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10)], p, seal=mor)
    assert t.spends[1]["flag"] == PAID_DURING_DISPUTE


def test_sealed_reverse_keeps_later_payouts_held(mor):
    p = proposal()
    t = run(base(p, PAY2) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10, "reverse")], p, seal=mor)
    assert t.disputes["payouts"][0]["status"] == "reversed" and t.spends[1]["flag"] == PAID_AFTER_REVERSE
    assert t.status == "approved"  # the original decision stays in the record


@pytest.mark.parametrize("seal_ref, why", [(None, "no_reference"), ((SEAL_TX, "ab" * 32), "no_proof")])
def test_resolution_without_a_seal_is_flagged(mor, seal_ref, why):
    """Attack: the committee closes a dispute with no (or a made-up) sealed reasoning."""
    p = proposal()
    rows = base(p, PAY2) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10, seal=seal_ref)]
    t = run(rows, p, seal=mor)
    assert memo_status(t)[-1] == ("resolve", CODES[4], "unsealed") and t.disputes["memos"][-1]["seal"]["why"] == why
    assert t.disputes["payouts"][0]["status"] == DISPUTED and t.spends[1]["flag"] == PAID_DURING_DISPUTE
    a, ls = lines(rows, p, seal=mor)
    assert not ls["P1 dispute resolutions sealed"][0] and "unsealed" in ls["P1 dispute resolutions sealed"][1]


def test_resolution_without_evidence_files_is_unsealed():
    p = proposal()
    t = run(base(p) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10)], p, seal=None)
    assert t.disputes["memos"][-1]["seal"]["why"] == "no_evidence"


def test_resolution_by_a_non_committee_code_is_ignored(mor):
    """Attack: a donor (not on the committee) sends a sealed RESOLVE to release the hold."""
    p = proposal()
    rows = base(p, PAY2) + [dispute(0, PAY1 + 1), resolve(1, PAY1 + 10, level=2)]
    t = run(rows, p, seal=mor)
    assert memo_status(t)[-1] == ("resolve", CODES[1], "not_committee")
    assert t.spends[1]["flag"] == PAID_DURING_DISPUTE
    _, ls = lines(rows, p, seal=mor)
    assert ls["P1 dispute resolutions sealed"] == (True, "no resolutions; 1 memo(s) ignored")


def test_forged_committee_key_is_ignored(mor):
    p = proposal()
    forged = tx("in", 10_000, resolve_memo(SLUG, 1, CODES[4], "uphold", (SEAL_TX, REASONING), 1,
                                           votekey.key_at(SEEDS[1], 1)), PAY1 + 10)
    t = run(base(p) + [dispute(0, PAY1 + 1), forged], p, seal=mor)
    assert memo_status(t)[-1] == ("resolve", CODES[4], "bad_key") and t.disputes["open"] == 1


def test_committee_key_is_one_chain_for_reviews_and_resolutions(mor):
    """Attack: a key the committee member revealed in a REVIEW memo is copied into a RESOLVE, or the other way."""
    from core import draw as D

    p = proposal()
    review = tx("in", 10_000, D.review_memo(SLUG, 1, CODES[4], "approve", 1, votekey.key_at(SEEDS[4], 1)), H0 + 20)
    t = run(base(p) + [review, dispute(0, PAY1 + 1), resolve(4, PAY1 + 10, level=1)], p, seal=mor)
    assert memo_status(t)[-1] == ("resolve", CODES[4], "stale_key") and t.disputes["open"] == 1
    rows = base(p) + [resolve(4, H0 + 20, level=1),
                      tx("in", 10_000, D.review_memo(SLUG, 1, CODES[4], "veto", 1, votekey.key_at(SEEDS[4], 1)), H0 + 21)]
    keys = D._key_rules(rows, frozenset({CODES[4]}))
    assert list(keys.values()) == ["stale_key"]


def test_resolution_by_a_conflicted_committee_member_is_flagged(mor):
    p = proposal(conflicted=[CODES[4]])
    rows = base(p) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10)]
    t = run(rows, p, seal=mor)
    assert memo_status(t)[-1] == ("resolve", CODES[4], "conflicted") and t.disputes["open"] == 1


def test_resolution_before_any_dispute_closes_nothing(mor):
    p = proposal()
    t = run(base(p, PAY2) + [resolve(4, PAY1 + 1), dispute(0, PAY1 + 2)], p, seal=mor)
    assert memo_status(t)[0] == ("resolve", CODES[4], "no_open_dispute")
    assert t.spends[1]["flag"] == PAID_DURING_DISPUTE


# --- rule, memos, files -------------------------------------------------------------------------------------


def test_rule_validation_and_round_trip():
    r = rule(threshold_zat=ZEC)
    assert DisputeRule.from_dict(r.to_dict()) == r
    assert r.threshold(0) == ZEC and r.threshold(10 * ZEC) == 3 * ZEC
    for bad in ({"blocks": 0, "committee": [CODES[4]], "threshold_bps": 1},
                {"blocks": 5, "committee": [], "threshold_bps": 1},
                {"blocks": 5, "committee": [CODES[4]]},
                {"blocks": 5, "committee": [CODES[4]], "threshold_bps": 10_001},
                {"blocks": 5, "committee": [CODES[4]], "threshold_bps": 1, "x": 1}):
        with pytest.raises(ValueError):
            DisputeRule.from_dict(bad)


def test_memo_builders_refuse_bad_fields():
    key = votekey.key_at(SEEDS[0], 1)
    with pytest.raises(M.MemoError):
        dispute_memo(SLUG, 1, CODES[0], "dislike", 1, key)
    with pytest.raises(M.MemoError):
        resolve_memo(SLUG, 1, CODES[0], "maybe", None, 1, key)
    with pytest.raises(M.MemoError):
        resolve_memo(SLUG, 1, CODES[0], "uphold", ("ab", "cd"), 1, key)
    longest = resolve_memo("a" * 48, 999_999_999, CODES[0], "reverse", ("f" * 64, "e" * 64), 999, key)
    assert len(longest.encode()) == 244 <= M.MEMO_MAX_BYTES


DOC = (ROOT / "docs" / "ZIP_DRAFT_PUBLIC_FUND_MEMOS.md").read_text(encoding="utf-8")
BLOCK = re.compile(r"^```json (memo-dispute[a-z-]*)\n(.*?)^```", re.S | re.M)
VEC = {name: [json.loads(x) for x in body.splitlines() if x.strip()] for name, body in BLOCK.findall(DOC)}


def test_the_document_has_the_dispute_vectors():
    assert set(VEC) == {"memo-dispute-encode", "memo-dispute"}
    for name in VEC:
        assert f"`{name}`" in DOC


@pytest.mark.parametrize("v", VEC.get("memo-dispute-encode", []), ids=lambda v: v["memo"][:40])
def test_dispute_encode_vectors(v):
    fn = {"dispute_memo": dispute_memo, "resolve_memo": resolve_memo}[v["fn"]]
    args = [tuple(a) if isinstance(a, list) else a for a in v["args"]]
    assert fn(*args) == v["memo"]


@pytest.mark.parametrize("v", VEC.get("memo-dispute", []), ids=lambda v: v["memo"][:50])
def test_dispute_parse_vectors(v):
    pm = M.parse_dispute_memo(v["memo"])
    assert M.parse_memo(v["memo"]).kind == "foreign"
    if v["dispute_kind"] is None:
        assert pm is None
        return
    assert (pm.kind, pm.campaign_slug, pm.proposal_id, pm.donor_code, pm.choice, pm.vote_level, pm.vote_key, pm.text) == (
        v["dispute_kind"], v["slug"], v["proposal"], v["code"], v["word"], v["level"], v["key"], v.get("seal", ""))


def test_export_cli_and_quarterly(tmp_path, mor, capsys):
    p = proposal()
    rows = base(p, PAY2) + [dispute(0, PAY1 + 1), resolve(4, PAY1 + 10, "reverse")]
    doc = A.export_doc(rows, TIP, [SLUG], [p], "testnet", dispute_rules={SLUG: rule()})
    assert doc["dispute_rules"][SLUG]["blocks"] == WINDOW
    assert "dispute_rules" not in A.export_doc(rows, TIP, [SLUG], [p], "testnet")
    f = tmp_path / "x.json"
    f.write_bytes(A.canonical_json(doc))
    code = A.main(["verify", "--from-export", str(f), "--mor-proof", str(PROOFS), "--mor-seals", str(SEALS)])
    out = capsys.readouterr().out
    assert code == 1 and "FAIL  P1 payouts held while disputed: paid while held" in out
    assert "PASS  P1 dispute resolutions sealed: 1 resolution(s)" in out
    q = Q.quarterly(rows, [SLUG], [p], TIP, 0, TIP, dispute_rules={SLUG: rule()}, dispute_seal=mor)
    md, csv = Q.to_markdown(q), Q.to_csv(q)
    assert "## Disputes" in md and "| reversed |" in md and "Rule `dispute_window`" in md
    assert f"dispute,{PAY1 + 1}," in csv and SEAL_TX in csv
    assert ("P1 payouts held while disputed", False) in [(n, ok) for n, ok, _ in q["checks"]]


def test_myvote_shows_own_disputes(tmp_path, capsys):
    from tools import myvote

    p = proposal()
    rows = base(p) + [dispute(1, PAY1 + 1), dispute(1, PAY1 + 2, 2, "other")]
    f = tmp_path / "x.json"
    f.write_bytes(A.canonical_json(A.export_doc(rows, TIP, [SLUG], [p], "testnet", dispute_rules={SLUG: rule()})))
    assert myvote.main([CODES[1], "--from-export", str(f)]) == 0
    out = capsys.readouterr().out
    assert f"Dispute of P1 in {SLUG} (not_delivered), block {PAY1 + 1}: counted, weight 1.00000000 ZEC" in out
    assert "(other), block" in out and "duplicate: the code already disputed this payout" in out
    assert "Your next vote must use key level 3 or higher." in out
    g = tmp_path / "y.json"
    g.write_bytes(A.canonical_json(A.export_doc(rows, TIP, [SLUG], [p], "testnet")))
    assert myvote.main([CODES[1], "--from-export", str(g), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [m["status"] for m in doc["disputes"]] == ["no_rule", "no_rule"]
    assert myvote.main([CODES[2], "--from-export", str(g), "--json"]) == 0
    assert "disputes" not in json.loads(capsys.readouterr().out)


def test_run2_audit_is_unchanged():
    a = A.main(["verify", "--from-export", str(ROOT / "docs/runs/live-run-2.audit.json")])
    assert a == 0
