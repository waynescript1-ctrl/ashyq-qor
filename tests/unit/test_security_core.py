"""Security review: memo parsing, governance (anchors, quorum, finality), addresses, ZIP-321.

Each test pins a finding from docs/SECURITY_REVIEW.md (IDs in the test names' docstrings).
"""

from dataclasses import replace

import pytest

from core import bech32, votekey
from core.chain_mock import DEMO_CAMPAIGNS, demo_address
from core.chain_zecd import entries_to_ledger
from core.governance import FINALITY_DEPTH, proposal_digest, tally, tally_all
from core.memo import anchor_memo, parse_memo
from core.models import Campaign, LedgerTx, Proposal
from core.requests import RequestError, create_payment_request
from core.sync import classify_tx
from core.zip321 import parse_uri, payment_uri

ZEC = 100_000_000
SLUG = "baspana-almaty"
H0 = 1000


def tx(n, direction, amount, memo, height=H0, tip=H0 + 100):
    return LedgerTx(txid=f"{n:064x}", campaign_slug=None, direction=direction, amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else tip - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def prop(**kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=H0 + 50, created_at="")
    base.update(kw)
    return Proposal(**base)


def donation(n, seed, amount, height=H0):
    code = votekey.donor_code_for_seed(seed)
    return tx(n, "in", amount, f"AQ1|{SLUG}|{code}|", height)


def vote(n, seed, pid, choice, level, height=H0 + 10):
    from core.memo import vote_memo

    code = votekey.donor_code_for_seed(seed)
    return tx(n, "in", 10_000, vote_memo(SLUG, pid, code, choice, level, votekey.key_at(seed, level)), height)


SEED_A, SEED_B, SEED_C = "0123456789ABCDEF", "ABCDEFGHJKMNPQRS", "0000000000000001"


# --- memo parsing (F-08) ------------------------------------------------------


@pytest.mark.parametrize("memo", [
    "AQ1|Kelp-fund|7KQ2M9XD|",  # Kelvin sign lower-cases to ASCII 'k'
    "AQ1|baspana-almaty|7KQ2M9Xı|",  # dotless i upper-cases to 'I' -> '1'
    "AQ1|baspana-almaty|７KQ2M9XD|",  # full-width digit
    "AQ1|baspana-almaty|7KQ2M9XD\x00|hi",  # NUL inside a structural field
    "AQ1|baspana-almaty|VOTE|P1|05VA0QHP|yеs|0.7NS9NANXQWWV3HWA",  # Cyrillic 'е' in the choice
    "AQ1 |baspana-almaty|7KQ2M9XD|",  # non-ASCII space around the prefix
])
def test_structural_memo_fields_must_be_plain_ascii(memo):
    """F-08: an auditor implementing CONTRACT.md byte-for-byte must get the same ledger as we do."""
    assert parse_memo(memo).kind == "foreign"


def test_ascii_memos_still_parse():
    assert parse_memo("aq1|baspana-almaty|7kq2-m9xd|hello | world").kind == "donation"
    assert parse_memo("AQ1|baspana-almaty|7KQ2M9XD|Сәлем‮!").text == "Сәлем‮!"


def test_display_note_is_sanitised_but_memo_raw_is_kept():
    """F-09: memo text is attacker-controlled; the derived note drops control/bidi characters."""
    raw = "AQ1|baspana-almaty|7KQ2M9XD|hi‮evil\x07 <img src=x onerror=alert(1)>\nnext​line"
    t = classify_tx(tx(1, "in", ZEC, raw), {SLUG})
    assert t.memo_raw == raw
    assert t.kind == "donation"
    for bad in ("‮", "\x07", "\n", "​"):
        assert bad not in t.note
    assert "<img src=x onerror=alert(1)>" in t.note  # escaping is the renderer's job, the text is kept
    foreign = classify_tx(tx(2, "in", ZEC, "x" * 300 + "⁦⁩\x1b[31m"), {SLUG})
    assert "\x1b" not in foreign.note and "⁦" not in foreign.note


# --- proposal anchors (F-10) ---------------------------------------------------


def test_anchor_memo_roundtrip():
    p = prop()
    m = anchor_memo(SLUG, 1, proposal_digest(p))
    assert m == f"AQ1|{SLUG}|PROP|P1|{proposal_digest(p)}"
    pm = parse_memo(m)
    assert (pm.kind, pm.campaign_slug, pm.proposal_id, pm.text) == ("anchor", SLUG, 1, proposal_digest(p))
    assert parse_memo(f"AQ1|{SLUG}|PROP|P1|abc").kind == "foreign"
    assert parse_memo(f"AQ1|{SLUG}|PROP|P1|{'G' * 64}").kind == "foreign"


def test_anchor_is_its_own_kind_only_when_the_fund_sends_it():
    m = anchor_memo(SLUG, 1, proposal_digest(prop()))
    assert classify_tx(tx(1, "out", 10_000, m), {SLUG}).kind == "anchor"
    assert classify_tx(tx(2, "in", 10_000, m), {SLUG}).kind == "other"  # anyone can send memos to the fund


def test_tally_reports_anchor_state():
    p = prop()
    good = anchor_memo(SLUG, 1, proposal_digest(p))
    edited = anchor_memo(SLUG, 1, proposal_digest(replace(p, amount_zat=2 * ZEC)))
    base = [donation(1, SEED_A, ZEC), vote(2, SEED_A, 1, "yes", 0)]
    tip = H0 + 100

    r = tally(p, base, tip)
    assert "not_anchored" in r.flags and r.anchor is None

    r = tally(p, base + [tx(3, "out", 10_000, good, H0 + 1)], tip)
    assert r.anchor["matches"] and r.anchor["block_height"] == H0 + 1 and not r.flags
    assert r.to_dict()["anchor"]["txid"] == f"{3:064x}"

    r = tally(p, base + [tx(3, "out", 10_000, edited, H0 + 1)], tip)
    assert "anchor_mismatch" in r.flags and not r.anchor["matches"]

    # first anchor matches, a later one carries another text: the first binds, the later is a flagged re-pin
    r = tally(p, base + [tx(3, "out", 10_000, good, H0 + 1), tx(4, "out", 10_000, edited, H0 + 2)], tip)
    assert r.anchor["matches"] and "anchor_mismatch" not in r.flags
    assert [x["same_text"] for x in r.repins] == [False]

    # an "anchor" sent *to* the fund by anyone is ignored
    r = tally(p, base + [tx(3, "in", 10_000, good, H0 + 1)], tip)
    assert "not_anchored" in r.flags

    r = tally(p, base + [tx(3, "out", 10_000, good, H0 + 60)], tip)
    assert "anchored_late" in r.flags

    # optional strict mode: an unanchored proposal cannot pass
    assert tally_all([p], base, tip, require_anchor=True)[1].status == "not_anchored"
    assert tally_all([p], base + [tx(3, "out", 10_000, good, H0 + 1)], tip, require_anchor=True)[1].status == "approved"


def test_zecd_self_transfer_is_reported_as_fee_out_row():
    """F-11: a self-transfer (proposal anchor) was dropped, so the anchor and its fee were invisible."""
    fund = demo_address("x")
    digest = proposal_digest(prop())
    memo = anchor_memo(SLUG, 1, digest)
    es = [
        {"txid": "cc" * 32, "category": "send", "amountZat": -100, "address": fund, "outindex": 1, "pool": "orchard",
         "feeZat": -10_000, "memoStr": memo, "blockheight": 5, "confirmations": 2, "status": "mined"},
        {"txid": "cc" * 32, "category": "receive", "amountZat": 100, "address": fund, "outindex": 1,
         "pool": "orchard", "memoStr": memo, "blockheight": 5, "confirmations": 2, "status": "mined"},
    ]
    [row] = entries_to_ledger(es)
    assert (row.direction, row.amount_zat, row.memo_raw) == ("out", 10_000, memo)
    assert classify_tx(row, {SLUG}).kind == "anchor"


# --- quorum and finality (F-12, F-13) -----------------------------------------


def test_quorum_blocks_a_decision_by_a_tiny_minority():
    p = prop(quorum_bps=5000)  # half of all eligible weight must vote
    ledger = [donation(1, SEED_A, ZEC), donation(2, SEED_B, 9 * ZEC), vote(3, SEED_A, 1, "yes", 0)]
    r = tally(p, ledger, H0 + 100)
    assert r.status == "no_quorum" and r.quorum_zat == 5 * ZEC
    r = tally(p, ledger + [vote(4, SEED_B, 1, "no", 0)], H0 + 100)
    assert r.status == "rejected"
    r = tally(prop(quorum_bps=0), ledger, H0 + 100)
    assert r.status == "approved" and r.quorum_zat == 0


def test_quorum_is_part_of_the_digest_only_when_set():
    p = prop()
    assert proposal_digest(p) == proposal_digest(replace(p, quorum_bps=0))
    assert proposal_digest(p) != proposal_digest(replace(p, quorum_bps=1000))


def test_finalized_only_after_reorg_margin():
    p = prop()
    ledger = [donation(1, SEED_A, ZEC), vote(2, SEED_A, 1, "yes", 0)]
    assert not tally(p, ledger, p.deadline_height).finalized
    assert not tally(p, ledger, p.deadline_height + FINALITY_DEPTH - 1).finalized
    assert tally(p, ledger, p.deadline_height + FINALITY_DEPTH).finalized


# --- CPU cost of chain spam (F-07) --------------------------------------------


def test_votes_of_codes_without_donations_skip_the_slow_key_check(monkeypatch):
    """F-07: every vote memo forced a PBKDF2 run; junk votes from codes nobody donated with are free to reject."""
    calls = []
    real = votekey.verify
    monkeypatch.setattr(votekey, "verify", lambda *a: calls.append(a) or real(*a))
    from core.memo import generate_donor_code

    junk = [tx(100 + i, "in", 1, f"AQ1|{SLUG}|VOTE|P1|{generate_donor_code()}|yes|0.{'A' * 16}")
            for i in range(30)]
    r = tally(prop(), [donation(1, SEED_A, ZEC), vote(2, SEED_A, 1, "yes", 0)] + junk, H0 + 100)
    assert r.yes_zat == ZEC
    assert len(calls) == 1  # only the real donor's vote was verified
    junk_ids = {t.txid for t in junk}
    assert {v.status for v in r.votes if v.txid in junk_ids} == {"no_weight"}


# --- addresses and ZIP-321 (F-14, F-15) ---------------------------------------


def _main_ua() -> str:
    return bech32.encode("u", bytes(range(80)), bech32.Encoding.BECH32M)


def test_payment_request_refuses_address_of_another_network():
    c = replace(DEMO_CAMPAIGNS[0], address=_main_ua())
    with pytest.raises(RequestError, match="network|mainnet|main"):
        create_payment_request(c, ZEC, network="test")
    ok = create_payment_request(DEMO_CAMPAIGNS[0], ZEC, network="test")
    assert ok.uri.startswith("zcash:utest1")


def test_label_and_message_cannot_inject_uri_parameters():
    addr = DEMO_CAMPAIGNS[0].address
    uri = payment_uri(addr, 12_345, "AQ1|a|7KQ2M9XD|", label="x&amount=999&memo=QQ#frag?y=1",
                      message="a=b&address.1=zs1")
    [p] = parse_uri(uri)
    assert p.amount_zat == 12_345 and p.memo == b"AQ1|a|7KQ2M9XD|"
    assert p.label == "x&amount=999&memo=QQ#frag?y=1" and p.message == "a=b&address.1=zs1" and not p.other


@pytest.mark.parametrize("bad", [1.5, True, -1, 21_000_001 * ZEC])
def test_payment_uri_amount_rejects_non_integer_and_out_of_range(bad):
    from core.zip321 import Zip321Error

    with pytest.raises(Zip321Error):
        payment_uri(DEMO_CAMPAIGNS[0].address, bad)


def test_fund_file_rejects_bad_slug_and_wrong_network(tmp_path):
    import json

    from api.backend import Backend, Settings
    from core.chain_mock import MockChain

    for camp in ({"slug": "../evil", "address": demo_address("e")}, {"slug": "ok-slug", "address": _main_ua()}):
        doc = {"campaigns": [dict(camp, title_kk="a", title_ru="a", title_en="a", goal_zat=1)]}
        f = tmp_path / "fund.json"
        f.write_text(json.dumps(doc), encoding="utf-8")
        with pytest.raises(ValueError):
            Backend(Settings(db_path=":memory:", fund_file=str(f)), chain=MockChain(fixtures=False))


def test_campaign_model_unchanged():
    assert isinstance(DEMO_CAMPAIGNS[0], Campaign)
