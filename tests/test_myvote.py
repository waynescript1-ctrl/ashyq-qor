"""Check my vote (core.governance.my_vote, python -m tools myvote, the page's "Check my vote" form):
a donor's code alone shows their donations and, per vote, the key level, whether it counted and why not.
The vote-key seed is never asked for and is refused."""

import json
import re
from pathlib import Path

import pytest

from core import votekey
from core.chain_mock import MockChain
from core.governance import (SELF_VOTE, VOTED_EARLY, WHY_NOT, RecipientProposal, VoteError, VoteRule, Zip1016Rule,
                             my_vote, proposal_digest)
from core.memo import anchor_memo, vote_memo
from core.models import LedgerTx
from tools import myvote as tool

ZEC = 100_000_000
SLUG = "myvote-test"
H0, DL = 1000, 1050
TIP = DL + 100
ROOT = Path(__file__).resolve().parents[1]
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 10_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else TIP - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def vote(i, choice, height, level, pid=1, key_seed=None):
    return tx("in", 10_000, vote_memo(SLUG, pid, CODES[i], choice, level, votekey.key_at(key_seed or SEEDS[i], level)),
              height)


P = RecipientProposal(id=1, campaign_slug=SLUG, title_kk="k", title_ru="r", title_en="Fence", amount_zat=ZEC,
                      recipient="r", deadline_height=DL, created_at="", recipient_codes=[CODES[1]])


def base():
    return [tx("in", 3 * ZEC, f"AQ1|{SLUG}|{CODES[0]}|", H0), tx("in", ZEC, f"AQ1|{SLUG}|{CODES[1]}|", H0),
            tx("in", ZEC, f"AQ1|{SLUG}|{CODES[0]}|", None),  # not mined yet
            tx("out", 10_000, anchor_memo(SLUG, 1, proposal_digest(P)), H0 + 1)]


def test_donations_votes_levels_and_reasons():
    rows = base() + [vote(0, "yes", H0 + 5, 0), vote(0, "no", H0 + 6, 0),  # the same level again: stale
                     vote(0, "no", H0 + 7, 1), vote(0, "yes", DL + 1, 2)]  # after the deadline
    doc = my_vote([P], rows, TIP, CODES[0].lower(), SLUG)
    assert doc["donor_code"] == CODES[0]
    assert [d["confirmed"] for d in doc["donations"]] == [True, False] and doc["confirmed_zat"] == 3 * ZEC
    got = [(v["level"], v["status"], v["counted"], v["why"]) for v in doc["votes"]]
    assert got == [(0, "replaced", False, "replaced"), (0, "stale_key", False, "stale_key"),
                   (1, "counted", True, None), (2, "late", False, "late")]
    assert doc["votes"][2]["weight_zat"] == 3 * ZEC and doc["votes"][2]["title"]["en"] == "Fence"
    assert doc["next_level"] == 3
    assert all(v["why_text"] == WHY_NOT[v["why"]] for v in doc["votes"] if v["why"])


def test_self_vote_excluded_and_capped_are_explained():
    rows = base() + [vote(0, "yes", H0 + 5, 0), vote(1, "yes", H0 + 5, 0)]
    rules = {SLUG: VoteRule(exclude_self_votes=True, weight_cap_zat=2 * ZEC)}
    mine = my_vote([P], rows, TIP, CODES[0], SLUG, vote_rules=rules)["votes"][0]
    assert (mine["counted"], mine["why"], mine["weight_zat"], mine["capped_from_zat"]) == (True, "capped", 2 * ZEC, 3 * ZEC)
    own = my_vote([P], rows, TIP, CODES[1], SLUG, vote_rules=rules)["votes"][0]
    assert (own["counted"], own["why"], own["self_vote"]) == (False, SELF_VOTE, True)
    default = my_vote([P], rows, TIP, CODES[1], SLUG)["votes"][0]
    assert default["counted"] and default["self_vote"] and default["why"] is None  # flagged, counted by default


def test_vote_before_the_review_window_ends_is_explained():
    rows = base() + [vote(0, "yes", H0 + 5, 0)]
    v = my_vote([P], rows, TIP, CODES[0], SLUG, rules={SLUG: Zip1016Rule(quorum_zat=0, review_until=H0 + 10)})["votes"][0]
    assert (v["counted"], v["why"]) == (False, VOTED_EARLY)


def test_bad_key_and_no_weight_are_explained():
    stranger = votekey.donor_code_for_seed("5123456789ABCDEF")
    rows = base() + [vote(0, "yes", H0 + 5, 0, key_seed="7123456789ABCDEF")]
    assert my_vote([P], rows, TIP, CODES[0], SLUG)["votes"][0]["why"] == "bad_key"
    rows.append(tx("in", 10_000, vote_memo(SLUG, 1, stranger, "yes", 0, votekey.key_at("5123456789ABCDEF", 0)), H0 + 5))
    doc = my_vote([P], rows, TIP, stranger, SLUG)
    assert doc["donations"] == [] and doc["votes"][0]["why"] == "no_weight"


def test_only_the_public_donor_code_is_accepted_never_a_seed():
    with pytest.raises(VoteError):
        my_vote([P], base(), TIP, SEEDS[0], SLUG)
    with pytest.raises(VoteError):
        my_vote([P], base(), TIP, "xyz", SLUG)


def test_every_reason_has_a_page_label_in_kk_ru_en():
    text = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    blocks = list(re.finditer(r"^\s{2}(kk|ru|en):\s*\{", text, re.M))
    for i, m in enumerate(blocks):
        body = text[m.end(): blocks[i + 1].start() if i + 1 < len(blocks) else len(text)]
        for why in WHY_NOT:
            assert re.search(rf"\bmv_why_{why}:\s*\"[^\"]+\"", body), (m.group(1), why)
        assert re.search(r"\bvs_self_vote:\s*\"[^\"]+\"", body), m.group(1)


def test_page_checks_my_vote_in_the_browser_and_never_asks_for_the_seed():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    start = js.index("function submitMyVote")
    body = js[start: js.index("\n  }\n", start)]
    assert "postJson" not in body and "fetch(" not in body and "api(" not in body  # nothing leaves the page
    assert "looksLikeKey" in body  # a pasted seed is refused with a warning
    assert 'id="mv-form"' in js and 'for="mv-code"' in js and 'id="mv-out"' in js


# --- the command ------------------------------------------------------------------------


def test_cli_on_the_demo_chain(capsys):
    m = MockChain()
    code = "36GTMJHQ"  # a demo donor with a stale key on P3
    assert tool.main([code, "--campaign", "baspana-almaty"]) == 0
    out = capsys.readouterr().out
    assert "Donations: 1" in out and "stale_key" in out and "key level" in out
    assert tool.main([code, "--campaign", "baspana-almaty", "--weight-cap-zat", str(ZEC // 2), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert {v["why"] for v in doc["votes"] if v["counted"]} == {"capped"}
    assert m.tip_height() == doc["tip_height"]


def test_cli_refuses_a_vote_key_and_bad_input(capsys):
    assert tool.main(["0123-4567-89AB-CDEF"]) == 2
    err = capsys.readouterr().err
    assert "vote key" in err and "0123" not in err  # the secret is not echoed
    assert tool.main(["nope"]) == 2
    assert tool.main(["36GTMJHQ", "--campaign", "no-such-campaign"]) == 2


def test_cli_on_the_run2_export(capsys):
    assert tool.main(["36GTMJHQ", "--from-export", str(ROOT / "docs/runs/live-run-2.audit.json")]) == 0
    assert "Donations: 0" in capsys.readouterr().out


def test_registered_in_tools_main():
    src = (ROOT / "tools" / "__main__.py").read_text(encoding="utf-8")
    assert 'cmd == "myvote"' in src and "myvote" in src.split('"""')[1]
