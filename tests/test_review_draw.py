"""Reviewer draw from a future block hash (rule ``review_draw``, core/draw.py, docs/REVIEW_DRAW.md).

The draw is a pure function of the hash of block H + delay (H: the proposal's first anchor); the audit recomputes it
from the block hashes stored in the export and fails a line when a committee member who was not drawn (or who is
declared conflicted) gives an opinion. Without the rule nothing changes: same lines, same export bytes."""

import json
import re
from pathlib import Path

import pytest

from core import audit as A
from core import draw as D
from core import votekey
from core.governance import RecipientProposal, ReviewDrawRule, proposal_digest
from core.memo import anchor_memo, parse_memo, vote_memo
from core.models import LedgerTx, Proposal
from tools import quarterly as Q

ROOT = Path(__file__).resolve().parents[1]
ZEC = 100_000_000
SLUG = "review-test"
H0, PIN, DELAY, DL = 1000, 1001, 6, 1100
DRAW_H = PIN + DELAY
TIP = 1200
SEEDS = [f"{i}123456789ABCDEF" for i in range(6)]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
HASH = "00000000019a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4"
_n = iter(range(1, 100_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else TIP - height + 1, seen_at="")


def prop(conflicted=(), recipient=(), pid=1):
    base = dict(id=pid, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC, recipient="r",
                deadline_height=DL, created_at="")
    if conflicted or recipient:
        return RecipientProposal(**base, recipient_codes=list(recipient), conflicted_codes=list(conflicted))
    return Proposal(**base)


def rule(k=2, **kw):
    return ReviewDrawRule(committee=tuple(CODES), k=k, delay=DELAY, **kw)


def base_rows(p):
    return [tx("in", ZEC, f"AQ1|{SLUG}|{CODES[0]}|", H0),
            tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), PIN)]


def opinion(i, op, height, level=1, pid=1):
    return tx("in", 10_000, D.review_memo(SLUG, pid, CODES[i], op, level, votekey.key_at(SEEDS[i], level)), height)


def run(p, rows, r=None, hashes=None):
    return A.audit(rows, [SLUG], [p], TIP, review_rules={SLUG: r or rule()},
                   block_hashes={DRAW_H: HASH} if hashes is None else hashes)


def lines(a):
    return {name: (ok, detail) for name, ok, detail in a.checks}


def idx(code):
    return CODES.index(code)


# --- the pure function ----------------------------------------------------------------------------------------


def test_draw_is_a_pure_function_of_the_block_hash():
    one = D.draw_reviewers(HASH, SLUG, 1, CODES, 3)
    assert one == D.draw_reviewers(HASH.upper(), SLUG, 1, list(reversed(CODES)), 3)  # order and case do not matter
    assert len(one) == 3 and len(set(one)) == 3 and set(one) <= set(CODES)
    scores = sorted((D.draw_score(HASH, SLUG, 1, c), c) for c in CODES)
    assert one == [c for _, c in scores[:3]]  # the k lowest sha256 scores, recomputable by hand
    other = "f" * 64
    assert D.draw_reviewers(other, SLUG, 1, CODES, 3) != one or D.draw_reviewers(other, SLUG, 2, CODES, 3) != one
    with pytest.raises(ValueError):
        D.draw_reviewers("xyz", SLUG, 1, CODES, 3)


def test_conflicted_and_recipient_codes_can_never_be_drawn():
    """Attack: a conflicted reviewer drawn. Impossible: excluded codes are removed before scoring, for any hash."""
    bad = {CODES[0], CODES[3]}
    for i in range(300):
        h = f"{i:064x}"
        got = D.draw_reviewers(h, SLUG, 1, CODES, 4, excluded=bad)
        assert not bad & set(got) and len(got) == 4
    # all but one excluded: only that one can be drawn, k is not filled with excluded codes
    assert D.draw_reviewers(HASH, SLUG, 1, CODES, 3, excluded=CODES[1:]) == [CODES[0]]


def test_the_audit_excludes_conflicted_and_recipient_codes_from_the_proposal():
    p = prop(conflicted=[CODES[0]], recipient=[CODES[1]])
    a = run(p, base_rows(p), rule(k=4))
    rv = a.reviews[1]
    assert rv["status"] == "drawn" and rv["excluded"] == sorted([CODES[0], CODES[1]])
    assert len(rv["drawn"]) == 4 and not {CODES[0], CODES[1]} & set(rv["drawn"])
    assert rv["drawn"] == D.draw_reviewers(HASH, SLUG, 1, CODES, 4, excluded=[CODES[0], CODES[1]])


def test_rule_validation():
    with pytest.raises(ValueError):
        ReviewDrawRule(committee=tuple(CODES), k=7)  # more than the committee
    with pytest.raises(ValueError):
        ReviewDrawRule(committee=tuple(CODES), k=0)
    with pytest.raises(ValueError):
        ReviewDrawRule(committee=tuple(CODES), k=2, delay=0)  # the pin block itself is known to the proposer
    with pytest.raises(ValueError):
        ReviewDrawRule(committee=("bad!",), k=1)
    with pytest.raises(ValueError):
        ReviewDrawRule(committee=tuple(CODES), k=2, commit_blocks=5)  # needs reveal_blocks too
    r = ReviewDrawRule.from_dict({"committee": CODES, "k": 2, "delay": 6})
    assert r == rule() and ReviewDrawRule.from_dict(r.to_dict()) == r
    with pytest.raises(ValueError):
        ReviewDrawRule.from_dict({"committee": CODES, "k": 2, "extra": 1})


# --- the audit ------------------------------------------------------------------------------------------------


def test_drawn_reviewers_pass():
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    rows = base_rows(p) + [opinion(idx(drawn[0]), "approve", DRAW_H + 1), opinion(idx(drawn[1]), "veto", DRAW_H + 2)]
    a = run(p, rows)
    assert a.ok, a.checks
    rv = a.reviews[1]
    assert (rv["approve"], rv["veto"], rv["flags"]) == (1, 1, [])
    ok, detail = lines(a)["P1 reviewers drawn from block hash"]
    assert ok and f"block {DRAW_H}" in detail and drawn[0] in detail
    assert lines(a)["P1 review opinions only from drawn reviewers"] == (True, "approve 1 veto 1")


def test_attack_reviewer_not_drawn_is_flagged():
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    outsider = next(c for c in CODES if c not in drawn)
    rows = base_rows(p) + [opinion(idx(drawn[0]), "approve", DRAW_H + 1), opinion(idx(outsider), "veto", DRAW_H + 1)]
    a = run(p, rows)
    assert not a.ok
    ok, detail = lines(a)["P1 review opinions only from drawn reviewers"]
    assert not ok and "(not_drawn)" in detail
    assert a.reviews[1]["veto"] == 0 and a.reviews[1]["approve"] == 1  # the veto does not count


def test_attack_conflicted_reviewer_acting_is_flagged():
    p = prop(conflicted=[CODES[2]])
    a = run(p, base_rows(p) + [opinion(2, "approve", DRAW_H + 3)], rule(k=5))
    assert CODES[2] not in a.reviews[1]["drawn"] and len(a.reviews[1]["drawn"]) == 5
    assert [o["status"] for o in a.reviews[1]["opinions"]] == ["conflicted"]
    assert not lines(a)["P1 review opinions only from drawn reviewers"][0]


def test_opinion_before_the_draw_block_is_flagged():
    """Nobody knew who was drawn before block H + delay: an opinion mined at or before it is ``before_draw``."""
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    a = run(p, base_rows(p) + [opinion(idx(drawn[0]), "veto", DRAW_H)])
    assert a.reviews[1]["opinions"][0]["status"] == "before_draw" and not a.ok


def test_memos_anyone_can_send_never_fail_the_audit():
    """Not a committee code, a forged key, a copied lower key, an unmined memo: listed as ignored, line passes."""
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    stranger_seed = "Z123456789ABCDEF"
    stranger = votekey.donor_code_for_seed(stranger_seed)
    i = idx(drawn[0])
    rows = base_rows(p) + [
        tx("in", 1, D.review_memo(SLUG, 1, stranger, "veto", 1, votekey.key_at(stranger_seed, 1)), DRAW_H + 1),
        tx("in", 1, D.review_memo(SLUG, 1, CODES[i], "veto", 1, votekey.key_at(SEEDS[(i + 1) % 6], 1)), DRAW_H + 1),
        opinion(i, "approve", DRAW_H + 2, level=5),
        opinion(i, "veto", DRAW_H + 3, level=4),  # anyone can hash level 5 down to 4: stale
        opinion(i, "veto", None, level=9),
    ]
    a = run(p, rows)
    assert a.ok, a.checks
    st = [o["status"] for o in a.reviews[1]["opinions"]]
    assert st == ["not_committee", "bad_key", "counted", "stale_key", "pending"]
    assert "4 memos ignored" in lines(a)["P1 review opinions only from drawn reviewers"][1]


def test_a_vote_key_level_counts_for_reviews_too():
    """One key chain per code: a reviewer's earlier vote at level 3 makes a later review at level 3 stale."""
    p = prop()
    i = idx(D.draw_reviewers(HASH, SLUG, 1, CODES, 2)[0])
    v = tx("in", 10_000, vote_memo(SLUG, 1, CODES[i], "yes", 3, votekey.key_at(SEEDS[i], 3)), DRAW_H + 1)
    a = run(p, base_rows(p) + [v, opinion(i, "approve", DRAW_H + 2, level=3)])
    assert [o["status"] for o in a.reviews[1]["opinions"]] == ["stale_key"]


def test_later_opinion_replaces_earlier():
    p = prop()
    i = idx(D.draw_reviewers(HASH, SLUG, 1, CODES, 2)[0])
    a = run(p, base_rows(p) + [opinion(i, "approve", DRAW_H + 1, 1), opinion(i, "veto", DRAW_H + 2, 2)])
    assert [o["status"] for o in a.reviews[1]["opinions"]] == ["replaced", "counted"]
    assert (a.reviews[1]["approve"], a.reviews[1]["veto"]) == (0, 1)


def test_opinion_after_the_deadline_is_late():
    p = prop()
    i = idx(D.draw_reviewers(HASH, SLUG, 1, CODES, 2)[0])
    a = run(p, base_rows(p) + [opinion(i, "approve", DL + 1)])
    assert a.reviews[1]["opinions"][0]["status"] == "late" and not a.ok


def test_missing_block_hash_fails_and_unmined_draw_block_is_pending():
    p = prop()
    a = run(p, base_rows(p), hashes={})
    ok, detail = lines(a)["P1 reviewers drawn from block hash"]
    assert not ok and str(DRAW_H) in detail
    early = A.audit(base_rows(p), [SLUG], [p], DRAW_H - 1, review_rules={SLUG: rule()}, block_hashes={DRAW_H: HASH})
    assert early.reviews[1]["status"] == "pending" and early.ok  # the hash given for a future block is not used


def test_unpinned_proposal_has_no_draw():
    p = prop()
    a = run(p, [base_rows(p)[0], opinion(0, "approve", DRAW_H + 1)])
    assert a.reviews[1]["status"] == "not_pinned" and a.reviews[1]["opinions"][0]["status"] == "not_pinned"
    assert not lines(a)["P1 review opinions only from drawn reviewers"][0]


def test_grinding_the_proposer_cannot_move_the_draw_block():
    """The first anchor fixes H. Anchoring the same proposal again later (hoping for a better hash) changes nothing;
    the hash of H + delay did not exist when the first anchor was sent."""
    p = prop()
    rows = base_rows(p) + [tx("out", 10_000, anchor_memo(SLUG, 1, proposal_digest(p)), PIN + 20)]
    a = A.audit(rows, [SLUG], [p], TIP, review_rules={SLUG: rule()}, block_hashes={DRAW_H: HASH, PIN + 20 + DELAY: "e" * 64})
    assert a.reviews[1]["draw_height"] == DRAW_H and a.reviews[1]["block_hash"] == HASH


def test_draw_is_bound_to_the_proposal():
    """One block hash, two proposals: each proposal id gives its own draw (no copying one draw to another)."""
    scores1 = [D.draw_score(HASH, SLUG, 1, c) for c in CODES]
    scores2 = [D.draw_score(HASH, SLUG, 2, c) for c in CODES]
    assert scores1 != scores2


# --- defaults off, export, CLI ---------------------------------------------------------------------------------


def test_without_the_rule_nothing_changes():
    p = prop()
    rows = base_rows(p) + [opinion(0, "veto", DRAW_H + 1)]
    plain = A.audit(rows, [SLUG], [p], TIP)
    assert plain.reviews == {} and not any("review" in n for n, _, _ in plain.checks)
    assert parse_memo(rows[-1].memo_raw).kind == "foreign"  # older readers: no vote, no weight
    doc = A.export_doc(rows, TIP, [SLUG], [p], "testnet")
    assert "review_rules" not in doc and "block_hashes" not in doc


def test_run_2_audit_unchanged():
    out = A.main(["verify", "--from-export", str(ROOT / "docs" / "runs" / "live-run-2.audit.json")])
    assert out == 0


def _export(tmp_path, rows, p, hashes):
    doc = A.export_doc(rows, TIP, [SLUG], [p], "regtest", review_rules={SLUG: rule()}, block_hashes=hashes)
    f = tmp_path / "e.json"
    f.write_bytes(A.canonical_json(doc))
    return f, doc


def test_export_carries_rules_and_block_hashes(tmp_path, capsys):
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    f, doc = _export(tmp_path, base_rows(p) + [opinion(idx(drawn[0]), "approve", DRAW_H + 1)], p, {DRAW_H: HASH})
    assert doc["block_hashes"] == {str(DRAW_H): HASH} and doc["review_rules"][SLUG]["k"] == 2
    chain = A.load_export(f)
    assert chain.block_hashes() == {DRAW_H: HASH} and chain.review_rules() == {SLUG: rule()}
    assert A.main(["verify", "--from-export", str(f)]) == 0
    assert "reviewers drawn from block hash" in capsys.readouterr().out


def test_export_without_the_hash_fails_offline(tmp_path):
    p = prop()
    f, _ = _export(tmp_path, base_rows(p), p, {})
    assert A.main(["verify", "--from-export", str(f)]) == 1


def test_tampered_block_hash_changes_the_draw_and_the_line_shows_it(tmp_path, capsys):
    """Block hashes are public: a changed hash in the file draws other reviewers, and the line prints the hash
    and height so anyone compares it with a node (getblockhash) or an explorer."""
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    other = next(f"{i:064x}" for i in range(1, 999) if set(D.draw_reviewers(f"{i:064x}", SLUG, 1, CODES, 2)) != set(drawn))
    a = run(p, base_rows(p) + [opinion(idx(drawn[0]), "approve", DRAW_H + 1)], hashes={DRAW_H: other})
    assert other[:16] in lines(a)["P1 reviewers drawn from block hash"][1]


def test_block_hashes_come_from_the_node():
    class Rpc:
        def call(self, method, h):
            assert method == "getblockhash"
            return HASH.upper() if h == DRAW_H else (_ for _ in ()).throw(RuntimeError("no such block"))

    class Chain:
        rpc = Rpc()

    p = prop()
    heights = D.draw_heights([p], base_rows(p), TIP, {SLUG: rule()})
    assert heights == [DRAW_H]
    assert D.fetch_block_hashes(Chain(), heights + [5]) == {DRAW_H: HASH}
    assert D.draw_heights([p], base_rows(p), DRAW_H - 1, {SLUG: rule()}) == []


def test_bad_block_hashes_in_an_export_are_refused(tmp_path):
    p = prop()
    f, doc = _export(tmp_path, base_rows(p), p, {DRAW_H: HASH})
    doc["block_hashes"] = {str(DRAW_H): "nothex"}
    f.write_bytes(A.canonical_json(doc))
    with pytest.raises(ValueError):
        A.load_export(f).block_hashes()


def test_fund_file_rule(tmp_path):
    fund = {"campaigns": [{"slug": SLUG, "review_draw": rule().to_dict()}, {"slug": "other"}], "proposals": []}
    f = tmp_path / "fund.json"
    f.write_text(json.dumps(fund), encoding="utf-8")
    assert A.load_review_rules(f) == {SLUG: rule()}


def test_quarterly_lists_the_draw(tmp_path):
    p = prop()
    drawn = D.draw_reviewers(HASH, SLUG, 1, CODES, 2)
    outsider = next(c for c in CODES if c not in drawn)
    f, _ = _export(tmp_path, base_rows(p) + [opinion(idx(drawn[0]), "approve", DRAW_H + 1),
                                             opinion(idx(outsider), "veto", DRAW_H + 2)], p, {DRAW_H: HASH})
    assert Q.main(["--from-export", str(f), "--out", str(tmp_path / "q")]) == 1
    md = next((tmp_path / "q").glob("*.md")).read_text(encoding="utf-8")
    assert "## Reviewer draw" in md and "Rule `review_draw`" in md and "not_drawn" in md
    csv = next((tmp_path / "q").glob("*.csv")).read_text(encoding="utf-8")
    assert re.search(r"^review,.*not_drawn,not_drawn,", csv, re.M)


def test_quarterly_without_the_rule_is_unchanged(tmp_path):
    q = Q.quarterly(base_rows(prop()), [SLUG], [prop()], TIP, 0, TIP)
    assert "reviews" not in q and "review_rules" not in q
    assert "Reviewer draw" not in Q.to_markdown(q)


# --- memo grammar: vectors in docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md ------------------------------------------------

DOC = (ROOT / "docs" / "ZIP_DRAFT_PUBLIC_FUND_MEMOS.md").read_text(encoding="utf-8")
BLOCK = re.compile(r"^```json (memo-review[a-z-]*)\n(.*?)^```", re.S | re.M)
VEC = {name: [json.loads(line) for line in body.splitlines() if line.strip()] for name, body in BLOCK.findall(DOC)}


def test_the_document_has_the_review_vectors():
    assert {"memo-review-encode", "memo-review", "memo-review-draw"} <= set(VEC)
    for name in VEC:
        assert f"`{name}`" in DOC


@pytest.mark.parametrize("v", VEC.get("memo-review-encode", []), ids=lambda v: v["memo"][:40])
def test_review_encode_vectors(v):
    fn = {"review_memo": D.review_memo, "commit_memo": D.commit_memo, "reveal_memo": D.reveal_memo}[v["fn"]]
    args = list(v["args"])
    if v["fn"] == "commit_memo" and "commit_of" in v:
        args[3] = D.commitment(*v["commit_of"])
        assert args[3] == v["commitment"]
    assert fn(*args) == v["memo"]
    assert D.parse_review_memo(v["memo"]) is not None


@pytest.mark.parametrize("v", VEC.get("memo-review", []), ids=lambda v: v["memo"][:40])
def test_review_parse_vectors(v):
    rm = D.parse_review_memo(v["memo"])
    assert parse_memo(v["memo"]).kind == "foreign"  # older readers
    if v["review_kind"] is None:
        assert rm is None
    else:
        assert rm is not None and rm.kind == v["review_kind"]
        for k in ("proposal_id", "code", "opinion", "digest", "salt", "level"):
            if k in v:
                assert getattr(rm, k) == v[k], k


@pytest.mark.parametrize("v", VEC.get("memo-review-draw", []), ids=lambda v: v["block_hash"][:12])
def test_draw_vectors(v):
    assert D.draw_reviewers(v["block_hash"], v["slug"], v["proposal_id"], v["committee"], v["k"],
                            v.get("excluded", [])) == v["drawn"]
    for c, s in v.get("scores", {}).items():
        assert D.draw_score(v["block_hash"], v["slug"], v["proposal_id"], c) == s
