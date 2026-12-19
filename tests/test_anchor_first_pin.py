"""The first anchor of a proposal binds; a later anchor with the same id is a re-pin, reported and ignored.

Found on testnet: the run-2 fund wallet holds two `PROP|P1` anchors for baspana-almaty (4760906, the run-2 text,
and 4762011, a later attempt that reused the wallet). The vote was on the first text, so only it may count.
"""

import random

from core import votekey
from core.audit import audit
from core.governance import FINALITY_DEPTH, proposal_digest, tally, tally_all
from core.memo import anchor_memo, vote_memo
from core.models import LedgerTx, Proposal

ZEC = 100_000_000
SLUG = "baspana-almaty"
H0 = 1000
DL = H0 + 50
TIP = DL + 400
SEED_A, SEED_B = "0123456789ABCDEF", "ABCDEFGHJKMNPQRS"


def tx(n, direction, amount, memo, height):
    return LedgerTx(txid=f"{n:064x}", campaign_slug=None, direction=direction, amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=height, confirmations=TIP - height + 1,
                    seen_at="2026-12-19T00:00:00+00:00")


def prop(**kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC // 10,
                recipient="r", deadline_height=DL, created_at="")
    return Proposal(**(base | kw))


def pin(n, p, height):
    return tx(n, "out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), height)


def base_rows(spend_at):
    code_a, code_b = votekey.donor_code_for_seed(SEED_A), votekey.donor_code_for_seed(SEED_B)
    return [
        tx(1, "in", 3 * ZEC, f"AQ1|{SLUG}|{code_a}|", H0),
        tx(2, "in", 2 * ZEC, f"AQ1|{SLUG}|{code_b}|", H0),
        tx(3, "in", 10_000, vote_memo(SLUG, 1, code_a, "yes", 0, votekey.key_at(SEED_A, 0)), H0 + 10),
        tx(4, "in", 10_000, vote_memo(SLUG, 1, code_b, "no", 0, votekey.key_at(SEED_B, 0)), H0 + 11),
        tx(5, "out", ZEC // 10, f"AQ1|{SLUG}|OUT|P1|invoice 12", spend_at),
    ]


FIRST = prop()
LATER = prop(deadline_height=DL + 300)  # a later attempt: same id, later deadline, so another digest


def lines(rows, p, as_of=TIP):
    res = audit(rows, [SLUG], [p], as_of)
    return {name: (ok, detail) for name, ok, detail in res.checks}


def test_first_anchor_wins_and_a_different_repin_is_flagged_and_ignored():
    rows = base_rows(DL + FINALITY_DEPTH + 5) + [pin(10, FIRST, H0 + 1), pin(11, LATER, DL + 100)]
    r = tally(FIRST, rows, TIP)
    assert r.anchor["txid"] == f"{10:064x}" and r.anchor["matches"]
    assert "anchor_mismatch" not in r.flags and r.status == "approved"
    assert r.repins == [{"txid": f"{11:064x}", "block_height": DL + 100, "digest": proposal_digest(LATER),
                         "same_text": False}]
    assert r.to_dict()["repins"] == r.repins
    c = lines(rows, FIRST)
    assert c["P1 text pinned on chain"] == (True, f"anchor at {H0 + 1}")
    assert c["P1 spends backed by the vote"] == (True, "none flagged")
    short = f"{11:064x}"[:12]
    assert c["P1 pinned once"] == (False, f"P1 re-pinned with different text at block {DL + 100} "
                                          f"({short}): ignored, the first pin binds")
    # with anchors required the re-pin does not unseat the binding text either
    assert tally_all([FIRST], rows, TIP, require_anchor=True)[1].status == "approved"


def test_identical_repin_is_only_a_warning():
    rows = base_rows(DL + FINALITY_DEPTH + 5) + [pin(10, FIRST, H0 + 1), pin(11, FIRST, DL + 100)]
    assert tally(FIRST, rows, TIP).repins[0]["same_text"] is True
    ok, detail = lines(rows, FIRST)["P1 pinned once"]
    assert ok and detail.startswith(f"WARNING re-pinned with the same text at block {DL + 100}")
    assert all(ok for _, ok, _ in audit(rows, [SLUG], [FIRST], TIP).checks)


def test_no_repin_no_new_line():
    rows = base_rows(DL + FINALITY_DEPTH + 5) + [pin(10, FIRST, H0 + 1)]
    assert "P1 pinned once" not in lines(rows, FIRST)
    assert "repins" not in tally(FIRST, rows, TIP).to_dict()  # older outputs stay byte-identical


def test_deadline_comes_from_the_first_pin():
    # The spend is final under the first text (deadline DL) but before the re-pinned deadline (DL + 300).
    rows = base_rows(DL + FINALITY_DEPTH + 5) + [pin(10, FIRST, H0 + 1), pin(11, LATER, DL + 100)]
    assert lines(rows, FIRST)["P1 spends backed by the vote"] == (True, "none flagged")
    # Publishing the re-pinned text instead cannot move the deadline: the text check fails and says why.
    c = lines(rows, LATER)
    assert c["P1 text pinned on chain"] == (False, "anchor does not match the published text: the published text "
                                                   f"is the re-pin at block {DL + 100}, the first pin at {H0 + 1} binds")
    assert "anchor_mismatch" in tally(LATER, rows, TIP).flags
    assert tally_all([LATER], rows, TIP, require_anchor=True)[1].status == "not_anchored"


def test_late_is_judged_on_the_first_pin():
    # The first pin is the one mined first, whatever the text: a late first pin stays late even if re-pinned.
    rows = base_rows(DL + FINALITY_DEPTH + 5) + [pin(10, FIRST, DL + 20), pin(11, FIRST, DL + 30)]
    assert "anchored_late" in tally(FIRST, rows, TIP).flags


def test_row_order_does_not_change_the_result():
    rows = base_rows(DL + FINALITY_DEPTH + 5) + [pin(10, FIRST, H0 + 1), pin(11, LATER, DL + 100),
                                                  pin(12, FIRST, DL + 120)]
    want = audit(rows, [SLUG], [FIRST], TIP)
    rng = random.Random(7)
    for _ in range(10):
        shuffled = rows[:]
        rng.shuffle(shuffled)
        got = audit(shuffled, [SLUG], [FIRST], TIP)
        assert got.checks == want.checks and got.tallies == want.tallies
    # two anchors in one block: the smaller txid is first (the same order everywhere), not the row order
    same_block = base_rows(DL + FINALITY_DEPTH + 5) + [pin(21, LATER, H0 + 1), pin(20, FIRST, H0 + 1)]
    r = tally(FIRST, same_block, TIP)
    assert r.anchor["txid"] == f"{20:064x}" and [x["txid"] for x in r.repins] == [f"{21:064x}"]

