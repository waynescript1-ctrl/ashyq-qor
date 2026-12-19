"""Every privacy and security claim in docs/THREAT_MODEL.md ("Claims and proofs") has a test here
or names an existing one; the last test checks that every test the table names exists.

Attacks run against the core code itself (core/governance.py, core/memo.py, core/paid_report.py,
core/inference.py, core/requests.py, the API app), not against a description of it.
"""

import json
import logging
import re
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.backend import Backend as AppBackend
from api.backend import Settings
from api.main import create_app
from core import inference as inf
from core import paid_report as pr
from core import votekey
from core.chain_mock import MockChain, demo_address, seed_demo
from core.governance import (FINALITY_DEPTH, VoteError, build_vote, proposal_digest, tally, tally_all)
from core.memo import anchor_memo, parse_memo, spend_memo, vote_memo
from core.models import Campaign, LedgerTx, Proposal
from core.requests import create_payment_request
from core.store import Store
from core.sync import classify_tx
from tools import paidreport as tpr

ROOT = Path(__file__).resolve().parent.parent
ZEC = 100_000_000
SLUG = "baspana-almaty"
H0 = 1000
DL = H0 + 50  # deadline of the test proposal
TIP = DL + 100
SEED_A, SEED_B, SEED_C = "0123456789ABCDEF", "ABCDEFGHJKMNPQRS", "0000000000000001"


def tx(n, direction, amount, memo, height=H0, tip=TIP):
    return LedgerTx(txid=f"{n:064x}", campaign_slug=None, direction=direction, amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else tip - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def prop(**kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=DL, created_at="")
    return Proposal(**(base | kw))


def code(seed):
    return votekey.donor_code_for_seed(seed)


def donation(n, seed, amount=ZEC, height=H0):
    return tx(n, "in", amount, f"AQ1|{SLUG}|{code(seed)}|", height)


def vote(n, seed, choice, level, height=H0 + 10, pid=1):
    return tx(n, "in", 10_000, vote_memo(SLUG, pid, code(seed), choice, level, votekey.key_at(seed, level)), height)


def anchor(n, p, height=H0 + 1):
    return tx(n, "out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), height)


def status_of(r, txid_n):
    return [v.status for v in r.votes if v.txid == f"{txid_n:064x}"]


# --- votes ------------------------------------------------------------------------------------


def test_same_txid_read_twice_counts_once():
    """A source that lists a transaction twice (rescan, broken adapter) must not double a weight.
    Fixed in core/governance.py (unique_rows): before, a duplicated donation row doubled the weight."""
    p = prop()
    d, v = donation(1, SEED_A), vote(2, SEED_A, "yes", 0)
    r = tally(p, [d, d, v, v, anchor(3, p)], TIP)
    assert (r.yes_zat, r.yes_voters, r.eligible_zat, r.status) == (ZEC, 1, ZEC, "approved")
    assert [x.status for x in r.votes] == ["counted"]
    # the store keys rows by (txid, direction) as well, so the app never sees the copy
    s = Store(":memory:")
    assert [s.upsert_tx(d), s.upsert_tx(d)] == ["inserted", "unchanged"] and len(s.list_ledger()) == 1


def test_replayed_vote_memo_in_a_new_tx_is_stale():
    p = prop()
    good = vote(2, SEED_A, "yes", 0)
    copy = tx(3, "in", 10_000, good.memo_raw, H0 + 20)  # the same memo, sent again by anyone
    r = tally(p, [donation(1, SEED_A), good, copy], TIP)
    assert status_of(r, 2) == ["counted"] and status_of(r, 3) == ["stale_key"] and r.yes_zat == ZEC


def test_copied_key_with_flipped_choice_is_stale():
    p = prop()
    good = vote(2, SEED_A, "yes", 0)
    flipped = tx(3, "in", 10_000, good.memo_raw.replace("|yes|", "|no|"), H0 + 20)
    r = tally(p, [donation(1, SEED_A), good, flipped], TIP)
    assert status_of(r, 3) == ["stale_key"] and (r.yes_zat, r.no_zat) == (ZEC, 0)


def test_mempool_copy_in_the_same_block_counts_for_no_one_and_the_donor_recovers():
    """G3: the viewing key does not show the order inside a block, so a block is judged as a whole.
    A copy of the block's highest key with other content cancels it for both (whatever the txids);
    the donor's earlier vote stays, and the next level (which the copier cannot compute) wins."""
    p = prop(id=1)
    p2 = prop(id=2)
    earlier = vote(5, SEED_A, "yes", 0, H0 + 5)
    good = vote(9, SEED_A, "no", 1, H0 + 10)
    for thief_n in (2, 12):  # the copy's txid below and above the original
        for change in (("|no|", "|yes|"), ("|P1|", "|P2|")):
            thief = tx(thief_n, "in", 10_000, good.memo_raw.replace(*change), H0 + 10)
            r = tally_all([p, p2], [donation(1, SEED_A), earlier, good, thief], TIP)
            assert status_of(r[1], 9) == ["stale_key"] and status_of(r[1], 5) == ["counted"]
            assert (r[1].yes_zat, r[1].no_zat) == (ZEC, 0) and (r[2].yes_zat, r[2].no_zat) == (0, 0)
    again = vote(10, SEED_A, "no", 2, H0 + 11)  # level 2: the copier cannot compute it
    r = tally(p, [donation(1, SEED_A), earlier, good, thief, again], TIP)
    assert status_of(r, 10) == ["counted"] and status_of(r, 5) == ["replaced"] and (r.yes_zat, r.no_zat) == (0, ZEC)


def test_a_copier_cannot_change_any_tally_with_keys_from_one_block():
    """Every copy an attacker can build from a revealed key (same level, or any lower level, which the
    key hashes down to), mined in the same block as the original, for any proposal and choice, at any
    txid: no tally moves towards the attacker. The original either still counts or counts for no one."""
    p1, p2 = prop(id=1), prop(id=2)
    base = [donation(1, SEED_A), donation(2, SEED_B), anchor(3, p1), anchor(4, p2)]
    good = vote(50, SEED_A, "yes", 3, H0 + 10)
    honest = tally_all([p1, p2], base + [good], TIP)
    key3 = votekey.key_at(SEED_A, 3)
    for lvl in range(4):
        k = votekey.step_n(key3, 3 - lvl)  # what anyone can compute from the revealed key
        for pid in (1, 2):
            for choice in ("yes", "no"):
                for n in (10, 90):
                    memo = vote_memo(SLUG, pid, code(SEED_A), choice, lvl, k)
                    r = tally_all([p1, p2], base + [good, tx(n, "in", 10_000, memo, H0 + 10)], TIP)
                    assert r[2].yes_zat == r[2].no_zat == r[1].no_zat == 0
                    assert r[1].yes_zat in (honest[1].yes_zat, 0)
                    if lvl < 3:  # a lower level proves nothing: the original still counts
                        assert status_of(r[1], 50) == ["counted"] and status_of(r[pid], n) == ["stale_key"]


def test_two_votes_of_one_member_in_one_block_resolve_by_level_not_txid():
    """Documented rule: in one block only the member's highest level counts; the lower one is
    stale_key whatever the txids (it could have been derived by anyone from the higher key)."""
    p1, p2 = prop(id=1), prop(id=2)
    for n_low, n_high in ((2, 9), (9, 2)):
        led = [donation(1, SEED_A), vote(n_low, SEED_A, "yes", 0, H0 + 10, pid=1),
               vote(n_high, SEED_A, "no", 1, H0 + 10, pid=2)]
        r = tally_all([p1, p2], led, TIP)
        assert status_of(r[1], n_low) == ["stale_key"] and status_of(r[2], n_high) == ["counted"]
        assert (r[1].yes_zat, r[2].no_zat) == (0, ZEC)
    # identical copies of one vote in a block count once (the lowest txid)
    v = vote(7, SEED_A, "yes", 0, H0 + 10)
    r = tally(p1, [donation(1, SEED_A), v, tx(3, "in", 10_000, v.memo_raw, H0 + 10)], TIP)
    assert status_of(r, 3) == ["counted"] and status_of(r, 7) == ["stale_key"] and r.yes_zat == ZEC
    # in separate blocks both count
    led = [donation(1, SEED_A), vote(9, SEED_A, "yes", 0, H0 + 10, pid=1), vote(2, SEED_A, "no", 1, H0 + 11, pid=2)]
    r = tally_all([p1, p2], led, TIP)
    assert (r[1].yes_zat, r[2].no_zat) == (ZEC, ZEC)


def test_vote_from_a_code_that_never_donated_has_no_weight(monkeypatch):
    p = prop()
    calls = []
    real = votekey.verify
    monkeypatch.setattr(votekey, "verify", lambda *a: calls.append(a) or real(*a))
    r = tally(p, [donation(1, SEED_A), vote(2, SEED_B, "no", 0)], TIP)  # B has a valid key chain, no donation
    assert status_of(r, 2) == ["no_weight"] and r.no_zat == 0 and r.status == "no_votes"
    assert calls == []  # rejected before the slow PBKDF2 check


def test_second_vote_of_the_same_code_replaces_the_first():
    p = prop()
    led = [donation(1, SEED_A, 2 * ZEC), vote(2, SEED_A, "yes", 0), vote(3, SEED_A, "no", 1, H0 + 20)]
    r = tally(p, led, TIP)
    assert status_of(r, 2) == ["replaced"] and status_of(r, 3) == ["counted"]
    assert (r.yes_zat, r.no_zat, r.yes_voters, r.no_voters) == (0, 2 * ZEC, 0, 1)


def test_vote_after_the_deadline_is_late_and_late_donations_give_no_weight():
    p = prop()
    led = [donation(1, SEED_A), vote(2, SEED_A, "yes", 0, DL + 1),
           donation(3, SEED_B, ZEC, DL + 1), vote(4, SEED_B, "no", 0, DL)]
    r = tally(p, led, TIP)
    assert status_of(r, 2) == ["late"] and status_of(r, 4) == ["no_weight"] and r.status == "no_votes"
    assert status_of(tally(p, [donation(1, SEED_A), vote(2, SEED_A, "yes", 0, DL)], TIP), 2) == ["counted"]


def test_build_vote_refuses_closed_stale_and_weightless_votes():
    p, c = prop(), Campaign(SLUG, "t", "t", "t", demo_address(SLUG), ZEC, "")
    led = [donation(1, SEED_A), vote(2, SEED_A, "yes", 0)]
    for kw, tip, err in ((dict(vote_key=votekey.key_at(SEED_A, 1), level=1), DL, "voting_closed"),
                         (dict(vote_key=votekey.key_at(SEED_A, 0), level=0), H0 + 20, "stale_level"),
                         (dict(vote_key=votekey.key_at(SEED_B, 0), level=0), H0 + 20, "no_weight"),
                         (dict(vote_key="0" * 16, level=0), H0 + 20, "no_weight")):
        with pytest.raises(VoteError, match=err):
            build_vote(p, c, led, tip, "yes", **kw)
    assert build_vote(p, c, led, H0 + 20, "no", vote_key=votekey.key_at(SEED_A, 1), level=1).weight_zat == ZEC


# --- spends -----------------------------------------------------------------------------------


def _approved(p):
    return [donation(1, SEED_A), vote(2, SEED_A, "yes", 0), anchor(3, p)]


@pytest.mark.parametrize("height,flag", [(DL, "before_deadline"), (DL + FINALITY_DEPTH, "before_finality"),
                                         (DL + FINALITY_DEPTH + 1, None)])
def test_spend_before_deadline_plus_finality_is_flagged_and_not_counted(height, flag):
    p = prop()
    s = tx(5, "out", ZEC // 2, spend_memo(SLUG, "invoice 1", proposal_id=1), height)
    r = tally(p, _approved(p) + [s], TIP)
    assert r.spends[0].get("flag") == flag
    assert r.spent_zat == (0 if flag else ZEC // 2) and (flag in r.flags if flag else not r.flags)


def test_spend_without_an_anchored_proposal():
    """Default: the spend counts but the proposal carries `not_anchored`; REQUIRE_ANCHOR=1: it cannot pass."""
    p = prop()
    led = [donation(1, SEED_A), vote(2, SEED_A, "yes", 0),
           tx(5, "out", ZEC // 2, spend_memo(SLUG, "invoice", proposal_id=1), DL + FINALITY_DEPTH + 1)]
    r = tally(p, led, TIP)
    assert r.status == "approved" and "not_anchored" in r.flags and r.spent_zat == ZEC // 2
    r = tally_all([p], led, TIP, require_anchor=True)[1]
    assert r.status == "not_anchored" and r.spends[0]["flag"] == "not_approved" and r.spent_zat == 0


def test_spend_naming_an_unknown_proposal_stays_a_plain_visible_spend():
    s = tx(5, "out", ZEC, spend_memo(SLUG, "invoice", proposal_id=77), DL + 20)
    assert classify_tx(s, {SLUG}).kind == "spend"
    r = tally(prop(), _approved(prop()) + [s], TIP)
    assert r.spent_zat == 0 and not r.spends  # not credited to P1


# --- tampered proposal text -------------------------------------------------------------------

MS = [{"title_kk": "a", "title_ru": "a", "title_en": "a", "amount_zat": ZEC // 2},
      {"title_kk": "b", "title_ru": "b", "title_en": "b", "amount_zat": ZEC // 2}]


@pytest.mark.parametrize("change", [
    dict(title_en="t2"), dict(title_kk="t2"), dict(title_ru="t2"), dict(amount_zat=2 * ZEC), dict(recipient="r2"),
    dict(deadline_height=DL + 1), dict(quorum_bps=5000), dict(campaign_slug="auyl-mektep"),
    dict(disclosure_en="the recipient is the organiser's brother"), dict(disclosure_ru="брат"),
    dict(disclosure_kk="ағасы"),
    dict(milestones=[MS[0] | {"amount_zat": ZEC // 4}, MS[1] | {"amount_zat": 3 * ZEC // 4}]),
    dict(milestones=[MS[0] | {"title_en": "other"}, MS[1]]),
    dict(milestones=[MS[0] | {"amount_zat": ZEC}]),
])
def test_tampered_proposal_text_does_not_match_the_anchored_hash(change):
    p = prop(milestones=MS)
    edited = replace(p, **change)
    assert proposal_digest(edited) != proposal_digest(p)
    led = _approved(p)  # the anchor pins the original text
    if edited.campaign_slug != SLUG:
        assert tally(edited, led, TIP).anchor is None  # anchors are per (campaign, id)
        return
    r = tally(edited, led, TIP)
    assert "anchor_mismatch" in r.flags and not r.anchor["matches"]
    assert tally_all([edited], led, TIP, require_anchor=True)[1].status != "approved"


def test_created_at_is_the_only_field_outside_the_digest():
    p = prop(milestones=MS, disclosure_en="x", quorum_bps=10)
    assert proposal_digest(replace(p, created_at="2030-01-01")) == proposal_digest(p)
    assert set(json.loads(json.dumps(p.to_dict()))) - {"created_at"} == {
        "id", "campaign_slug", "title_kk", "title_ru", "title_en", "amount_zat", "recipient", "deadline_height",
        "quorum_bps", "disclosure_kk", "disclosure_ru", "disclosure_en", "milestones"}


def test_spend_naming_a_milestone_the_anchored_text_lacks_is_flagged():
    p = prop(milestones=MS)
    s = tx(5, "out", ZEC // 2, spend_memo(SLUG, "x", proposal_id=1, milestone=3), DL + 20)
    r = tally(p, _approved(p) + [s], TIP)
    assert r.spends[0]["flag"] == "unknown_milestone" and r.spent_zat == 0


# --- forged memos -----------------------------------------------------------------------------

CODE_A = code(SEED_A)
KEY0 = votekey.key_at(SEED_A, 0)


@pytest.mark.parametrize("memo", [
    f"AQ1|{SLUG}|{CODE_A}|" + "x" * 600,                          # over the 512-byte memo field
    f"AQ1|{SLUG}|{CODE_A}|" + "ж" * 250,                          # 500 chars, 527 bytes
    f"АQ1|{SLUG}|{CODE_A}|",                                       # Cyrillic А in the prefix
    f"AQ1|bаspana-almaty|{CODE_A}|",                               # Cyrillic а in the slug
    f"AQ1|{SLUG}|{CODE_A[:-1]}\u0417|",                            # Cyrillic Ze for a 3
    f"AQ1|{SLUG}|{CODE_A[:4]}\u200b{CODE_A[4:]}|",                 # zero-width space inside the code
    f"AQ1|{SLUG}|\u202e{CODE_A}|",                                 # right-to-left override before the code
    f"AQ1|{SLUG}|{CODE_A}\x00|",                                   # NUL in a structural field
    f"AQ1|{SLUG}|ＡＢＣＤ１２３４|",                                   # full-width code
    f"AQ1|{SLUG}|{CODE_A}X|",                                      # nine characters, bad check symbol
    f"AQ1|{SLUG}|VOTE|P1|{CODE_A}|yes|0.{KEY0}|extra",             # extra field
    f"AQ1|{SLUG}|VOTE|P1|{CODE_A}|yes|1000.{KEY0}",                # level out of range
    f"AQ1|{SLUG}|VOTE|P1|{CODE_A}|maybe|0.{KEY0}",                 # not yes or no
    f"AQ1|{SLUG}|VOTE|P1|{CODE_A}|yes|0.{KEY0[:-1]}",              # short key
    f"AQ1|{SLUG}|VOTE|P0|{CODE_A}|yes|0.{KEY0}",                   # proposal 0
    f"AQ1|{SLUG}|VOTE|P1|{CODE_A}|ｙes|0.{KEY0}",                  # full-width letter in the choice
    f"AQ1|{SLUG}|PROP|P1|{'A' * 64}",                              # digest not lower-case hex
    pr.report_memo(SLUG, "en", "AB001112CD"),                      # a paid-report memo
])
def test_forged_memos_credit_nobody(memo):
    pm = parse_memo(memo)
    assert pm.kind not in ("donation", "vote", "anchor") and pm.donor_code is None
    assert parse_memo(memo.encode("utf-8")).kind == pm.kind
    t = classify_tx(tx(1, "in", ZEC, memo), {SLUG, "auyl-mektep"})
    assert t.donor_code is None and t.kind in ("other", "spend") and (t.kind != "spend" or t.direction == "out")


def test_a_memo_that_fits_exactly_still_parses_and_the_web_note_is_sanitised():
    fits = f"AQ1|{SLUG}|{CODE_A}|" + "x" * (512 - len(f"AQ1|{SLUG}|{CODE_A}|"))
    assert len(fits.encode()) == 512 and parse_memo(fits).kind == "donation"
    t = classify_tx(tx(1, "in", ZEC, f"AQ1|{SLUG}|{CODE_A}|hi \u202egnp.exe\u200b <b>"), {SLUG})
    assert t.kind == "donation" and "\u202e" not in t.note and "\u200b" not in t.note and "\u202e" in t.memo_raw


# --- paid report ------------------------------------------------------------------------------

NONCE = "AB001112CD"
PAY = pr.report_memo(SLUG, "en", NONCE)


def _book_run(txs, book=None):
    calls = []
    book = book or pr.empty_book()

    def make(slug, lang):
        calls.append((slug, lang))
        return {"text": "report", "source": "template", "charge": {}}
    ev = pr.process(book, txs, campaigns={SLUG}, make_report=make, min_conf=1)
    return book, ev, calls


def test_paid_report_unpaid_waits_and_orders_nothing():
    book, ev, calls = _book_run([tx(1, "in", pr.PRICE_ZAT, PAY, None)])
    assert calls == [] and [e.kind for e in ev] == ["waiting"] and book["payments"] == {}
    assert pr.public_view(book, NONCE)["status"] == "waiting"


def test_paid_report_underpaid_waits_then_a_top_up_delivers_once():
    book, ev, calls = _book_run([tx(1, "in", pr.PRICE_ZAT - 1, PAY)])
    assert calls == [] and pr.public_view(book, NONCE)["missing_zat"] == 1
    book, ev, calls = _book_run([tx(1, "in", pr.PRICE_ZAT - 1, PAY), tx(2, "in", 1, PAY)], book)
    assert calls == [(SLUG, "en")] and pr.public_view(book, NONCE)["status"] == "delivered"


def test_paid_report_replays_never_order_a_second_report():
    paid = tx(1, "in", pr.PRICE_ZAT, PAY)
    book, _, calls = _book_run([paid, paid])  # the same txid twice in one pass
    assert calls == [(SLUG, "en")] and len(book["payments"]) == 1
    book, ev, calls = _book_run([paid], book)  # a rescan reads it again
    assert calls == [] and ev == []
    book, ev, calls = _book_run([tx(2, "in", pr.PRICE_ZAT, PAY)], book)  # same nonce, new payment
    assert calls == [] and [e.kind for e in ev] == ["duplicate"]
    other = pr.report_memo("auyl-mektep", "en", NONCE)  # the nonce reused for another report
    book, ev, calls = _book_run([tx(3, "in", pr.PRICE_ZAT, other)], book)
    assert calls == [] and [e.kind for e in ev] == ["conflict"]
    assert pr.books(book)["revenue_zat"] == 3 * pr.PRICE_ZAT and "txids" not in pr.public_view(book, NONCE)


def test_paid_report_ignores_outgoing_and_unknown_campaigns():
    book, ev, calls = _book_run([tx(1, "out", pr.PRICE_ZAT, PAY)])
    assert calls == [] and ev == []
    book, ev, calls = _book_run([tx(2, "in", pr.PRICE_ZAT, pr.report_memo("no-such", "en", NONCE))])
    assert calls == [] and [e.kind for e in ev] == ["unknown_campaign"]


# --- the fact guard on a model's answer -------------------------------------------------------

TEMPLATE = ("Food: 4.17 ZEC raised, donations: 8, counted up to block 3150120. Votes: P1 approved (yes 1.95 ZEC, "
            "voters: 3; no 0.15 ZEC, voters: 1), the result is final.")


@pytest.mark.parametrize("answer,why", [
    (TEMPLATE + " About 50 people helped.", "added numbers 50"),
    (TEMPLATE.replace("4.17", "4.71"), "added numbers 4.71"),
    (TEMPLATE.replace("4.17", "4,17"), "added numbers 4,17"),
    (TEMPLATE.replace("donations: 8, ", ""), "lost numbers 8"),
    (TEMPLATE.replace("approved", "rejected"), "added verdict words rejected"),
    (TEMPLATE + " See " + "ab" * 32 + ".", "added txids"),
    (TEMPLATE + " Donor K7M2Q9XA gave most.", "added donor codes K7M2Q9XA"),
    ("", "empty answer"),
])
def test_guard_rejects_an_answer_that_adds_or_changes_a_fact(answer, why):
    ok, reasons = inf.guard(TEMPLATE, answer, "en")
    assert not ok and any(r.startswith(why) for r in reasons), reasons


def test_guard_rejection_publishes_the_template(tmp_path):
    b = inf.Backend("overpay", lambda prompt: (TEMPLATE + " Also 999 ZEC.", None), "stub", remote=True)
    r = inf.rephrase_result(TEMPLATE, "en", b, env={"INFERENCE_DATA_DIR": str(tmp_path)})
    assert r["text"] == TEMPLATE and r["source"] == "template" and "rejected by the guard" in r["note"]


def test_guard_limits_are_the_documented_ones():
    """What the guard does NOT catch (docs/THREAT_MODEL.md, "What we do not protect against"; the full
    list is in docs/AI_HELPER.md): two numbers swapped between places that have no key word of their own
    (voter counts), a negation, vague quantity words. Swapped amounts next to yes / no, raised / spent /
    balance, and numbers in words are caught. The template and the audit are published with every report."""
    swapped_amounts = TEMPLATE.replace("yes 1.95", "yes @@").replace("no 0.15", "no 1.95").replace("@@", "0.15")
    assert not inf.guard(TEMPLATE, swapped_amounts, "en")[0]
    assert not inf.guard(TEMPLATE, TEMPLATE + " Fifty people helped.", "en")[0]
    swapped_voters = TEMPLATE.replace("voters: 3", "voters: @").replace("voters: 1", "voters: 3").replace("@", "1")
    assert inf.guard(TEMPLATE, swapped_voters, "en")[0]
    assert inf.guard(TEMPLATE, TEMPLATE + " A few donors gave more than once.", "en")[0]


# --- what leaves the machine for a model (Overpay) -----------------------------------------------


def test_the_prompt_holds_only_the_public_template(tmp_path):
    """The paid report's maker (tools/paidreport.py) sends one fixed instruction plus the template."""
    be = AppBackend(Settings(db_path=":memory:"))
    be.sync()
    sent = []
    stub = inf.Backend("overpay", lambda prompt: (sent.append(prompt) or "x", None), "stub", remote=True)
    rows = be.store.list_ledger()
    n = 0
    for slug in sorted(be.store.campaign_slugs()):
        for lang in ("kk", "ru", "en"):
            sent.clear()
            tpr.report_maker(be, stub, env={"INFERENCE_DATA_DIR": str(tmp_path)})(slug, lang)
            assert len(sent) == 2, (slug, lang)  # "x" is refused, then retried once with the guard's reasons
            n += 1
            template = " ".join(be.explain(slug, lang)["sentences"])
            assert sent[0] == inf.build_prompt(template, lang) and sent[0].endswith("\n\n" + template)
            prompt = sent[1]  # the retry: the same, plus the guard's reasons about "x"
            assert prompt.endswith("\n\n" + template) and NONCE not in prompt
            assert not inf.TXID.search(prompt) and not inf.VOTE_KEY.search(prompt)
            assert not inf.VIEWING_KEY.search(prompt) and not inf.DONOR_CODE.search(prompt)
            for r in rows:
                assert r.txid not in prompt
                if r.donor_code:
                    assert r.donor_code not in prompt
                if r.direction == "in" and r.note and len(r.note) > 3:
                    assert r.note not in prompt, r.note  # donors' free text never goes out
    assert n == 3 * len(be.store.campaign_slugs())


@pytest.mark.parametrize("secret", ["Donor K7M2Q9XA gave 1 ZEC.", "key 3.ABCDEFGHJKMNPQRS", "uviewtest1" + "q" * 40])
def test_text_with_a_donor_code_vote_key_or_viewing_key_is_never_sent(secret, tmp_path):
    sent = []
    b = inf.Backend("overpay", lambda prompt: (sent.append(prompt) or "x", None), "stub", remote=True)
    r = inf.rephrase_result(TEMPLATE + " " + secret, "en", b, env={"INFERENCE_DATA_DIR": str(tmp_path)})
    assert sent == [] and r["source"] == "template" and r["note"].startswith("not sent")


# --- secrets never logged ---------------------------------------------------------------------

KEY = "op-live-SECRET-k3y-0000-never-shown"


def test_api_keys_from_env_never_reach_logs_output_book_or_usage(tmp_path, caplog, capsys, monkeypatch):
    monkeypatch.setenv("OVERPAY_API_KEY", KEY)
    monkeypatch.setenv("INFERENCE_API_KEY", KEY)
    caplog.set_level(logging.DEBUG)
    env = {"INFERENCE_DATA_DIR": str(tmp_path), "OVERPAY_API_KEY": KEY, "INFERENCE_API_KEY": KEY}

    def failing(prompt):
        raise RuntimeError(f"401 for Bearer {KEY}")  # a provider error that echoes the header

    outcomes = [("fail", failing), ("ok", lambda p: (TEMPLATE, {"charged_cents": 0.4, "order_id": "o1"})),
                ("bad", lambda p: (TEMPLATE + f" {KEY} 7", None))]
    texts = []
    for _name, call in outcomes:
        r = inf.rephrase_result(TEMPLATE, "en", inf.Backend("overpay", call, "stub", remote=True), env=env)
        texts.append(json.dumps(r))
    # a paid report whose maker blows up with the key in the message
    book = pr.empty_book()

    def make(slug, lang):
        raise ValueError(KEY)
    ev = pr.process(book, [tx(1, "in", pr.PRICE_ZAT, PAY)], campaigns={SLUG}, make_report=make)
    texts += [e.line() for e in ev]
    path = tmp_path / pr.BOOK_FILE
    pr.save_book(path, book)
    # the real backends' own descriptions and failures
    for name in ("http", "overpay"):
        b = inf.get_backend(name, env | {"INFERENCE_BASE_URL": "https://127.0.0.1:9", "INFERENCE_MODEL": "m",
                                         "OVERPAY_BASE_URL": "https://127.0.0.1:9", "INFERENCE_TIMEOUT": "1"})
        texts.append(b.why)
        texts.append(json.dumps(inf.rephrase_result(TEMPLATE, "en", b, env=env)))
    out = capsys.readouterr()
    files = [p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file()]
    assert len(files) >= 2  # the usage counter and the book were written
    for blob in texts + files + [caplog.text, out.out, out.err]:
        assert KEY not in blob


def test_the_app_logs_neither_donor_codes_nor_client_addresses(caplog):
    caplog.set_level(logging.DEBUG)
    c = code(SEED_C)
    with TestClient(create_app(Settings(db_path=":memory:", rate_limit=True), run_sync_loop=False)) as client:
        r = client.post(f"/api/campaigns/{SLUG}/request", json={"amount_zat": ZEC, "donor_code": c, "note": "hi"})
        assert r.status_code == 200 and "vote_key" not in {k for k, v in r.json().items() if v}
        client.post("/api/lookup", json={"donor_code": c})
        client.post("/api/voting", json={"donor_code": c})
        client.post("/api/receipt", json={"donor_code": c})
        client.post("/api/proposals/2/vote", json={"choice": "yes", "vote_key": votekey.key_at(SEED_C, 0),
                                                    "level": 0})
    assert c not in caplog.text and "testclient" not in caplog.text and votekey.key_at(SEED_C, 0) not in caplog.text


def test_no_sender_address_name_or_ip_has_a_place_to_be_stored():
    """The ledger row and the payment request have no field for who paid: the chain does not tell the
    fund's key (shielded sender), and the app asks for nothing else."""
    s = Store(":memory:")
    cols = {t: [r[1] for r in s.conn.execute(f"PRAGMA table_info({t})")] for t in ("ledger", "requests")}
    assert cols["ledger"] == ["txid", "direction", "campaign_slug", "amount_zat", "memo_raw", "donor_code", "note",
                              "block_height", "confirmations", "seen_at", "kind", "pool"]
    # "address" here is the fund's campaign address the QR pays into, not the donor's
    assert cols["requests"] == ["donor_code", "campaign_slug", "address", "amount_zat", "memo", "uri",
                                "qr_png_path", "created_at"]
    assert set(LedgerTx.__dataclass_fields__) == set(cols["ledger"])


def test_a_server_made_vote_seed_is_returned_once_and_never_stored():
    s = Store(":memory:")
    seed_demo(s, MockChain())
    camp = s.get_campaign(SLUG)
    req = create_payment_request(camp, ZEC, store=s, network="testnet")
    assert req.vote_key and votekey.donor_code_for_seed(req.vote_key) == req.donor_code
    dump = "\n".join(s.conn.iterdump())
    assert req.donor_code in dump and req.vote_key not in dump
    assert s.get_request(req.donor_code).vote_key is None


# --- the table in docs/THREAT_MODEL.md points at real tests -----------------------------------------


def test_every_test_named_in_the_threat_model_exists():
    doc = (ROOT / "docs" / "THREAT_MODEL.md").read_text(encoding="utf-8")
    refs = re.findall(r"`(tests/[\w/]+\.py)::(\w+)`", doc)
    assert len(refs) >= 40
    for path, name in refs:
        src = (ROOT / path).read_text(encoding="utf-8")
        assert re.search(rf"^def {name}\(", src, re.M), f"{path}::{name}"
