"""The grant milestone escrow in a 2-of-3 FROST safe (docs/ESCROW.md), checked offline on the saved records."""

import copy
import json

import pytest

from core import escrow as es
from core.frost_spend import RUNS


def _doc():
    ps = es.records()
    assert ps, "no committed escrow record"
    return json.loads(ps[0].read_text(encoding="utf-8"))


def _fails(doc):
    return [line for ok, line in es.check_escrow(doc) if not ok]


def test_committed_escrow_passes():
    good, total, lines = es.check_all()
    assert total >= 8 and good == total, "\n".join(lines)


def test_one_release_and_one_dispute_payout():
    kinds = [p["kind"] for p in _doc()["payouts"]]
    assert kinds.count("release") >= 1 and kinds.count("dispute") >= 1


def test_release_receipt_is_signed_by_fund_and_grantee():
    doc = _doc()
    rel = next(p for p in doc["payouts"] if p["kind"] == "release")
    r = json.loads((RUNS / rel["receipt"]).read_text(encoding="utf-8"))
    assert set(r["signers"]) == {1, 2}


def test_dispute_receipt_is_signed_by_the_arbiter_seat():
    doc = _doc()
    dis = next(p for p in doc["payouts"] if p["kind"] == "dispute")
    r = json.loads((RUNS / dis["receipt"]).read_text(encoding="utf-8"))
    assert 3 in r["signers"] and len(set(r["signers"]) & {1, 2}) == 1


def test_draw_recomputes_from_the_block_hash():
    d = _doc()["dispute"]
    assert es.draw_arbiter(d["block_hash"], _doc()["escrow_id"], d["milestone_number"], _doc()["arbiter_pool"]) == d["arbiter"]


def test_another_block_hash_or_arbiter_fails():
    doc = _doc()
    other = copy.deepcopy(doc)
    others = [c for c in doc["arbiter_pool"] if c != doc["dispute"]["arbiter"]]
    other["dispute"]["arbiter"] = others[0]
    assert _fails(other)
    # a hash that draws someone else
    for i in range(64):
        h = f"{i:064x}"
        if es.draw_arbiter(h, doc["escrow_id"], doc["dispute"]["milestone_number"], doc["arbiter_pool"]) != doc["dispute"]["arbiter"]:
            bad = copy.deepcopy(doc)
            bad["dispute"]["block_hash"] = h
            assert _fails(bad)
            break
    else:
        pytest.fail("no hash drew another arbiter")


def test_draw_height_fixed_after_its_block_fails():
    bad = copy.deepcopy(_doc())
    bad["dispute"]["opened_height"] = bad["dispute"]["draw_height"]
    assert _fails(bad)


def test_release_by_the_wrong_seats_fails():
    bad = copy.deepcopy(_doc())
    for p in bad["payouts"]:
        p["kind"] = "release"  # the dispute payout was signed with seat 3: not a release
    assert _fails(bad)


def test_more_paid_than_funded_fails():
    bad = copy.deepcopy(_doc())
    bad["funding"]["amount_zat"] = 1
    assert _fails(bad)


def test_other_group_key_fails():
    bad = copy.deepcopy(_doc())
    bad["group_key_ak"] = "00" * 32
    assert _fails(bad)


def test_record_holds_no_secret():
    for p in es.records():
        text = p.read_text(encoding="utf-8")
        for word in ("key_package", "signing_share", "viewing_seed", "secret"):
            assert word not in text


def test_cli_check_passes():
    from tools.frost_cmd import main

    assert main(["escrow", "check"]) == 0


def test_cli_draw_prints_the_arbiter(capsys):
    from tools.frost_cmd import main

    d = _doc()["dispute"]
    assert main(["escrow", "draw", "--hash", d["block_hash"]]) == 0
    assert f"arbiter for grant-escrow-1 M2: {d['arbiter']}" in capsys.readouterr().out
