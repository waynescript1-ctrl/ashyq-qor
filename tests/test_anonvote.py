"""The anonymous club vote (core/anonvote.py): issuance rules, unlinkability, every rejection status, timing."""

from __future__ import annotations

import hashlib
import random

import pytest

from core import anonvote as av
from core import blindsig as bs
from core import votekey
from core.memo import donation_memo

SLUG = "klub-anon"


@pytest.fixture(scope="module")
def sk():
    return bs.generate(2048)


def _members(n):
    out = []
    for i in range(n):
        seed = votekey.generate_seed()
        out.append({"seed": seed, "code": votekey.donor_code_for_seed(seed)})
    return out


def _row(txid, h, memo, amount=10_000, direction="in"):
    return {"txid": txid, "direction": direction, "block_height": h, "amount_zat": amount, "memo_raw": memo}


@pytest.fixture(scope="module")
def world(sk):
    """10 members with dues, a round with votes from height 120, one token each."""
    ms = _members(10)
    rows = [_row(f"d{i:02d}" + "0" * 60, 100 + i, donation_memo(SLUG, m["code"], "dues"), 100_000)
            for i, m in enumerate(ms)]
    rnd = av.Round(1, SLUG, [10], sk.public, votes_from=120)
    for m in ms:
        p = av.request_token(rnd)
        bsig, entry = av.issue(rnd, sk, code=m["code"], level=1, key=votekey.key_at(m["seed"], 1),
                               blinded=p.blinded, rows=rows, tip=115)
        rnd.issued.append(entry)
        m["token"] = av.finish_token(rnd, p, bsig)
        m["pending"] = p
    props = {10: {"id": 10, "campaign_slug": SLUG, "deadline_height": 200, "disclosure_en": rnd.pin_text()}}
    return ms, rows, rnd, props


def _tx(i):
    return hashlib.sha256(str(i).encode()).hexdigest()


def test_memo_fits_and_parses(world):
    ms, _, rnd, _ = world
    memo = av.ballot_memo(rnd, 10, "abstain", ms[0]["token"])
    assert len(memo.encode()) <= 512
    b = av.parse_ballot(memo)
    assert (b["round"], b["pid"], b["choice"]) == (1, 10, "abstain")


def test_issuer_cannot_link_token_to_member(world):
    """What the issuer saw (blinded message) is unrelated to what the ballot shows (prepared message, sig)."""
    ms, _, rnd, _ = world
    for m in ms:
        tp = av.b64d(m["token"]["t"])
        assert m["pending"].blinded != tp and tp not in m["pending"].blinded
        assert hashlib.sha256(m["pending"].blinded).hexdigest() in {e["blinded_sha256"] for e in rnd.issued}
    # the same token can be blinded to any value: for a blinded value z and any valid (msg, sig) pair, an r
    # with z = m * r^e exists, so the log gives no information about which token it was
    p1, p2 = av.request_token(rnd, b"\x01" * 32), av.request_token(rnd, b"\x01" * 32)
    assert p1.blinded != p2.blinded


def test_issue_refusals(world, sk):
    ms, rows, rnd, _ = world
    m = ms[0]
    p = av.request_token(rnd)
    kw = dict(code=m["code"], level=2, key=votekey.key_at(m["seed"], 2), blinded=p.blinded, rows=rows)
    with pytest.raises(av.AnonError, match="already_issued"):
        av.issue(rnd, sk, tip=115, **kw)
    with pytest.raises(av.AnonError, match="issuance_closed"):
        av.issue(rnd, sk, tip=120, **kw)
    other = _members(1)[0]
    with pytest.raises(av.AnonError, match="no_dues"):
        av.issue(rnd, sk, code=other["code"], level=1, key=votekey.key_at(other["seed"], 1), blinded=p.blinded,
                 rows=rows, tip=115)
    with pytest.raises(av.AnonError, match="bad_key"):
        av.issue(rnd, sk, code=ms[1]["code"], level=1, key=votekey.key_at(m["seed"], 1), blinded=p.blinded,
                 rows=rows, tip=115)
    with pytest.raises(av.AnonError, match="not the round"):
        av.issue(rnd, bs.generate(1024), tip=115, **kw)


def test_tokens_for_weight_classes():
    assert av.tokens_for(100_000, 100_000) == 1
    assert av.tokens_for(99_999, 100_000) == 0
    assert av.tokens_for(350_000, 100_000, max_tokens=5) == 3
    assert av.tokens_for(900_000, 100_000, max_tokens=5) == 5


def test_issuance_log_checks(world):
    ms, rows, rnd, _ = world
    assert av.check_issued(rnd, rows) == []
    bad = av.Round(rnd.id, SLUG, [10], rnd.key, rnd.votes_from,
                   issued=rnd.issued + [dict(rnd.issued[0], blinded_sha256="0" * 64)])
    assert any("tokens for" in x for x in av.check_issued(bad, rows))
    ghost = av.Round(rnd.id, SLUG, [10], rnd.key, rnd.votes_from,
                     issued=[dict(rnd.issued[0], code=rnd.issued[1]["code"])])
    assert any("does not open" in x for x in av.check_issued(ghost, rows))


def test_full_round_every_status(world, sk):
    ms, rows, rnd, props = world
    memos = []
    for i, m in enumerate(ms[:9]):
        memos.append((130 + i, av.ballot_memo(rnd, 10, "yes" if i < 6 else "no", m["token"])))
    memos.append((119, av.ballot_memo(rnd, 10, "yes", ms[9]["token"])))  # too_early (issuance window)
    memos.append((150, av.ballot_memo(rnd, 10, "no", ms[0]["token"])))  # double_vote
    forged = {"t": av.b64e(b"\x07" * 64), "s": av.b64e(b"\x09" * 256)}
    memos.append((151, av.ballot_memo(rnd, 10, "no", forged)))  # bad_signature
    own = bs.generate(2048)
    fake = av.Round(1, SLUG, [10], own.public, 120)
    p = av.request_token(fake)
    memos.append((152, av.ballot_memo(fake, 10, "no", av.finish_token(fake, p, bs.blind_sign(own, p.blinded)))))
    good = av.ballot_memo(rnd, 10, "no", ms[9]["token"])
    memos.append((153, good[: good.rindex("|") + 40]))  # malformed
    memos.append((201, good))  # late
    memos.append((154, av.ballot_memo(rnd, 11, "no", ms[9]["token"])))  # wrong_proposal
    memos.append((155, "AQ1|klub-anon|AVOTE|R9|P10|no|" + ms[9]["token"]["t"] + "|" + ms[9]["token"]["s"]))
    ballot_rows = [_row(_tx(i), h, memo) for i, (h, memo) in enumerate(memos)]
    r = av.tally([rnd], props, rows + ballot_rows, tip=210)
    st = [b["status"] for b in sorted(r["ballots"], key=lambda b: b["height"])]
    assert st.count("counted") == 9
    assert r["rejected"] == {"double_vote": 1, "conflict": 0, "token_reused": 0, "bad_signature": 2, "too_early": 1, "late": 1,
                             "unknown_round": 1, "wrong_proposal": 1, "malformed": 1}
    [res] = r["rounds"]
    assert res["proposals"][0] | {} == {"id": 10, "yes": 6, "no": 3, "abstain": 0, "status": "approved",
                                         "deadline_height": 200, "pinned": None}
    assert res["tokens_issued"] == 10 and res["flags"] == []
    # the rejected early ballot did not use its nullifier up: the member can still vote in the window
    r2 = av.tally([rnd], props, rows + ballot_rows + [_row(_tx(99), 160, av.ballot_memo(rnd, 10, "no", ms[9]["token"]))], 210)
    assert r2["rounds"][0]["proposals"][0]["no"] == 4


def test_same_block_copies(world):
    ms, rows, rnd, props = world
    a = av.ballot_memo(rnd, 10, "yes", ms[0]["token"])
    b = av.ballot_memo(rnd, 10, "no", ms[0]["token"])
    r = av.tally([rnd], props, rows + [_row(_tx(1), 140, a), _row(_tx(2), 140, b)], 210)
    assert {x["status"] for x in r["ballots"]} == {"conflict"}
    r = av.tally([rnd], props, rows + [_row(_tx(1), 140, a), _row(_tx(2), 140, a)], 210)
    assert sorted(x["status"] for x in r["ballots"]) == ["counted", "double_vote"]


def test_open_round_and_more_ballots_than_tokens(world, sk):
    ms, rows, rnd, props = world
    r = av.tally([rnd], props, rows + [_row(_tx(1), 140, av.ballot_memo(rnd, 10, "yes", ms[0]["token"]))], 150)
    assert r["rounds"][0]["proposals"][0]["status"] == "open"
    # an issuer that signs tokens it did not log: more counted ballots than logged tokens is flagged
    few = av.Round(1, SLUG, [10], rnd.key, 120, issued=rnd.issued[:2])
    extra = [_row(_tx(i), 140 + i, av.ballot_memo(rnd, 10, "yes", ms[i]["token"])) for i in range(3)]
    r = av.tally([few], props, rows + extra, 210)
    assert r["rounds"][0]["flags"] == ["more_ballots_than_tokens"]
    assert r["rounds"][0]["proposals"][0]["status"] == "flagged"


def test_pin_must_name_key_and_window(world):
    ms, rows, rnd, props = world
    memo = av.ballot_memo(rnd, 10, "yes", ms[0]["token"])
    ok = av.tally([rnd], props, rows + [_row(_tx(1), 140, memo)], 210, anchors={(SLUG, 10): "d"}, digests={10: "d"})
    assert ok["rounds"][0]["proposals"][0]["status"] == "approved"
    p2 = {10: dict(props[10], disclosure_en="anonymous vote")}
    bad = av.tally([rnd], p2, rows + [_row(_tx(1), 140, memo)], 210, anchors={(SLUG, 10): "d"}, digests={10: "d"})
    assert bad["rounds"][0]["proposals"][0]["status"] == "not_anchored"


def test_timing_send_heights_spread_and_after_issuance():
    rng = random.Random(7)
    hs = [av.send_height(120, 200, rng) for _ in range(2000)]
    assert min(hs) == 121 and max(hs) == 197  # never before issuance closed, never in the last 3 blocks
    # roughly uniform: each quarter of the window gets 20-30 % of the ballots
    q = [sum(1 for h in hs if 121 + k * 19 <= h < 121 + (k + 1) * 19) for k in range(4)]
    assert all(0.2 < x / len(hs) < 0.3 for x in q)


def test_timing_issue_order_does_not_predict_ballot_order(world):
    """All tokens are issued before votes_from and ballots before it do not count, so when a ballot arrives says
    nothing about which issuance it came from; with random send heights the two orders are unrelated."""
    rng = random.Random(3)
    n, agree = 10, 0
    for _ in range(300):
        hs = [av.send_height(120, 200, rng) for _ in range(n)]
        order = sorted(range(n), key=lambda i: (hs[i], rng.random()))
        agree += sum(1 for pos, i in enumerate(order) if pos == i)
    assert agree / (300 * n) < 0.2  # about 1/n by chance; issuing order would give 1.0


def test_round_serialisation(world):
    _, _, rnd, _ = world
    d = rnd.to_dict()
    assert av.Round.from_dict(d).to_dict() == d
    with pytest.raises(av.AnonError):
        av.Round.from_dict(dict(d, key_id="0" * 64))
    assert rnd.key.key_id() in rnd.pin_text() and f"from height {rnd.votes_from + 1}" in rnd.pin_text()


def test_a_key_shown_in_one_log_cannot_get_a_token_in_the_next_round(world, sk):
    """The issuance log publishes the vote key it was shown: the next round must ask for a higher level."""
    ms, rows, rnd, _ = world
    r2 = av.Round(2, SLUG, [11], sk.public, votes_from=120)
    revealed = av.revealed_levels([rnd])
    m = ms[0]
    p = av.request_token(r2)
    with pytest.raises(av.AnonError, match="stale_key"):  # anyone could copy level 1 from R1's public log
        av.issue(r2, sk, code=m["code"], level=1, key=votekey.key_at(m["seed"], 1), blinded=p.blinded, rows=rows,
                 tip=115, revealed=revealed)
    _, e = av.issue(r2, sk, code=m["code"], level=2, key=votekey.key_at(m["seed"], 2), blinded=p.blinded, rows=rows,
                    tip=115, revealed=revealed)
    r2.issued.append(e)
    assert av.check_levels([rnd, r2]) == []
    r2.issued.append(dict(rnd.issued[1]))
    assert av.check_levels([rnd, r2]) == [f"{rnd.issued[1]['code']}: key level 1 used in R1 and R2"]


def test_a_token_of_another_round_does_not_verify(world, sk):
    ms, rows, rnd, props = world
    r2 = av.Round(2, SLUG, [10], sk.public, votes_from=120)  # even under the same key
    memo = av.ballot_memo(r2, 10, "yes", ms[0]["token"])
    r = av.tally([r2], props, rows + [_row(_tx(1), 140, memo)], 210)
    assert r["ballots"][0]["status"] == "bad_signature"
