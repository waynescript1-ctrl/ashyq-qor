"""The stable surface (core/api_public.py), used the way an integrator would: only names from that module.

A wallet parses and builds memos and ZIP 321 links; a grant program recounts a round from the rows its
viewing key shows; anyone verifies the books; a new fund gets its files. Nothing here imports another
module of this repository, so a test that breaks here is a break of the published surface.
"""

import hashlib

import pytest

import core.api_public as P

SLUG = "grants-q1"
# a testnet unified address of the recorded live run (docs/runs): checksum and network are checked offline
ADDR = "utest1ckcpt69fcy8y6mx8v5pc8mee0zlczumd43g3n6ezpgn27g7em5zey4ygckapyma8uvwm2zts965vamu8wagq6qw8979lz9pngsvvu8m8"
SEED_A, SEED_B = "0123456789ABCDEF", "FEDCBA9876543210"


def _proposal(**kw):
    d = {"id": 1, "campaign_slug": SLUG, "title_kk": "Grant", "title_ru": "Grant", "title_en": "Grant",
         "amount_zat": 30_000_000, "recipient": "school library", "deadline_height": 110, "created_at": "",
         "milestones": [{"title_kk": "M1", "title_ru": "M1", "title_en": "Books", "amount_zat": 20_000_000},
                        {"title_kk": "M2", "title_ru": "M2", "title_en": "Shelves", "amount_zat": 10_000_000}]}
    d.update(kw)
    return P.load_proposal(d)


def _vote(seed, choice, level, height, txid):
    code = P.donor_code_for_seed(seed)
    memo = P.vote_memo(SLUG, 1, code, choice, level, P.vote_key_at(seed, level))
    return P.row(txid, "in", P.VOTE_AMOUNT_ZAT, memo, height)


def _round(spend_height=125):
    """A whole round on plain rows: donations, the anchor, two votes, a milestone report and a tranche."""
    prop = _proposal()
    a, b = P.donor_code_for_seed(SEED_A), P.donor_code_for_seed(SEED_B)
    report = hashlib.sha256(b"milestone 1 report").hexdigest()
    rows = [
        P.row("d1", "in", 100_000_000, P.donation_memo(SLUG, a, "for books"), 100),
        P.row("d2", "in", 50_000_000, P.donation_memo(SLUG, b), 100),
        P.row("an", "out", 10_000, P.anchor_memo(SLUG, 1, P.proposal_digest(prop)), 101),
        _vote(SEED_A, "yes", 1, 105, "v1"),
        _vote(SEED_B, "no", 1, 106, "v2"),
        P.row("rp", "out", 10_000, P.report_memo(SLUG, 1, 1, report), 122),
        P.row("s1", "out", 20_000_000, P.spend_memo(SLUG, "invoice 7", proposal_id=1, milestone=1), spend_height),
    ]
    return prop, rows


def test_the_surface_is_listed_and_versioned():
    assert P.API_VERSION.split(".")[0] == "1"
    assert P.MEMO_FORMAT == P.MEMO_PREFIX == "AQ1"
    missing = [n for n in P.__all__ if not hasattr(P, n)]
    assert not missing, missing
    for name in ("parse_memo", "evaluate", "verify", "newfund", "newfund_files", "payment_uri", "proposal_digest"):
        assert callable(getattr(P, name)), name


def test_parse_memo_reads_every_kind_and_never_raises():
    code = P.donor_code_for_seed(SEED_A)
    cases = {
        P.donation_memo(SLUG, code, "hi"): ("donation", None),
        P.spend_memo(SLUG, "invoice 7", proposal_id=1, milestone=2): ("spend", 1),
        P.vote_memo(SLUG, 1, code, "yes", 1, P.vote_key_at(SEED_A, 1)): ("vote", 1),
        P.anchor_memo(SLUG, 1, "0" * 64): ("anchor", 1),
        P.veto_memo(SLUG, 1, "1" * 64): ("veto", 1),
        P.report_memo(SLUG, 1, 1, "2" * 64): ("report", 1),
    }
    for memo, (kind, pid) in cases.items():
        pm = P.parse_memo(memo)
        assert (pm.kind, pm.campaign_slug, pm.proposal_id) == (kind, SLUG, pid), memo
        assert len(memo.encode("utf-8")) <= P.MEMO_MAX_BYTES
    for junk in (None, b"", b"\xf6" + b"\x00" * 511, "hello", "AQ2|x|y", "AQ1|" + "x" * 600, b"\xff\xfe", "AQ1||"):
        assert P.parse_memo(junk).kind in ("empty", "foreign")
    # the raw 512-byte field a wallet hands over: trailing zero bytes are padding
    field = P.donation_memo(SLUG, code).encode() + b"\x00" * 400
    assert P.parse_memo(field).donor_code == code
    with pytest.raises(P.MemoError):
        P.donation_memo("Bad Slug", code)


def test_links_carry_the_memo_both_ways():
    memo = P.donation_memo(SLUG, P.donor_code_for_seed(SEED_A))
    uri = P.payment_uri(ADDR, 12_345_678, memo)
    assert uri.startswith("zcash:") and "amount=0.12345678" in uri
    (pay,) = P.parse_uri(uri)
    assert pay.amount_zat == 12_345_678 and pay.memo.decode() == memo
    assert pay.address == ADDR and P.classify_address(ADDR).network == "test"
    with pytest.raises(P.Zip321Error):
        P.payment_uri("utest1" + "q" * 100, 1, memo)  # bad checksum: no link


def test_vote_keys_verify_against_the_donor_code():
    code = P.donor_code_for_seed(SEED_A)
    assert code == "05VA0QHP"  # the known answer in CONTRACT.md
    assert P.verify_vote_key(P.vote_key_at(SEED_A, 3), 3, code)
    assert not P.verify_vote_key(P.vote_key_at(SEED_B, 3), 3, code)


def test_evaluate_recounts_a_round_from_plain_rows():
    prop, rows = _round()
    (t,) = P.evaluate([prop], rows, tip_height=130).values()
    assert t["status"] == "approved" and t["finalized"]
    assert (t["yes_zat"], t["no_zat"]) == (100_000_000, 50_000_000)
    assert t["anchor"]["matches"] and not t["flags"]
    assert [m["spent_zat"] for m in t["milestones"]] == [20_000_000, 0]
    # the same proposal given as a fund-file dict gives the same result
    assert P.evaluate([prop.to_dict()], rows, 130) == P.evaluate([prop], rows, 130)
    # before the deadline the round is open and nothing is final
    assert P.evaluate([prop], rows, 108)[1]["status"] == "open"


def test_evaluate_flags_a_spend_before_the_result_is_final():
    prop, rows = _round(spend_height=115)  # deadline 110 + FINALITY_DEPTH 10 = 120
    (t,) = P.evaluate([prop], rows, 130).values()
    assert [s["flag"] for s in t["spends"]] == ["before_finality"]


def test_evaluate_applies_the_zip1016_rule_and_a_veto():
    prop, rows = _round()
    rule = {SLUG: P.Zip1016Rule(quorum_zat=200_000_000, review_until=99)}
    assert P.evaluate([prop], rows, 130, zip1016=rule)[1]["status"] == "no_quorum"
    rows.append(P.row("vt", "out", 10_000, P.veto_memo(SLUG, 1, "3" * 64), 108))
    rule = {SLUG: P.Zip1016Rule(quorum_zat=100_000_000, review_until=99)}
    assert P.evaluate([prop], rows, 130, zip1016=rule)[1]["status"] == "vetoed"


def test_verify_passes_on_honest_books_and_fails_on_a_wrong_published_number():
    prop, rows = _round()
    v = P.verify(rows, [SLUG], [prop], 130)
    assert v["ok"], [c for c in v["checks"] if not c["ok"]]
    c = v["campaigns"][SLUG]
    assert c["raised_zat"] == 150_000_000 + 2 * P.VOTE_AMOUNT_ZAT
    assert c["balance_zat"] == c["raised_zat"] - c["spent_zat"]
    summary = {SLUG: {"raised_zat": c["raised_zat"] + 1, "spent_zat": c["spent_zat"], "balance_zat": c["balance_zat"]}}
    bad = P.verify(rows, [SLUG], [prop], 130, published=(summary, list(v["tallies"].values())))
    assert not bad["ok"]


def test_newfund_files_are_made_in_memory_and_refuse_a_secret(tmp_path):
    files = P.newfund_files(name="Community grants Q1", slug=SLUG, preset="grants")
    assert {"fund.json", "README.md", "VIEWING_KEY.md"} <= set(files)
    assert '"quorum_bps": 2000' in files["fund.json"]
    written = P.newfund(str(tmp_path / "fund"), name="Paws", preset="simple")
    assert any(p.endswith("fund.json") for p in written)
    with pytest.raises(P.FundError):
        P.newfund_files(name="x", preset="nope")
    with pytest.raises(P.FundError):
        P.newfund_files(name="x", ufvk="secret-extended-key-test1qqqq")
