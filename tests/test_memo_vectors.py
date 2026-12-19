"""Every memo vector in docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md parses as the document says, so the spec
cannot drift from the code.

The ``aq1-*`` blocks are checked field by field in tests/test_zip_draft_vectors.py; here every memo of
every block (``aq1-*`` and ``memo-*``) goes through the readers once more, and the ``memo-*`` blocks
(milestones, service memos) are checked in full.
"""

import json
import re
from pathlib import Path

import pytest

from core import governance as G
from core import memo as M
from core import paid_report as R

DOC = Path(__file__).resolve().parent.parent / "docs" / "ZIP_DRAFT_PUBLIC_FUND_MEMOS.md"
TEXT = DOC.read_text(encoding="utf-8")
BLOCK = re.compile(r"^```json ((?:aq1|memo)-[a-z-]+)\n(.*?)^```", re.S | re.M)
VEC = {name: [json.loads(line) for line in body.splitlines() if line.strip()] for name, body in BLOCK.findall(TEXT)}


def test_the_document_has_the_memo_blocks():
    assert {"aq1-encode", "aq1-parse", "memo-milestone", "memo-service-encode", "memo-service",
            "memo-vote-choice-encode", "memo-vote-choice", "memo-deleg-encode", "memo-deleg"} <= set(VEC)
    assert len(BLOCK.findall(TEXT)) == len(VEC), "duplicate block name"
    for name in ("memo-milestone", "memo-service-encode", "memo-service", "memo-vote-choice-encode",
                 "memo-vote-choice", "memo-deleg-encode", "memo-deleg"):
        assert f"`{name}`" in TEXT, f"{name} is not described in the Test vectors section"


def _every_memo():
    for name, rows in VEC.items():
        for i, v in enumerate(rows):
            for key in ("memo", "anchor_memo"):
                if isinstance(v.get(key), str):
                    yield pytest.param(name, v, v[key] + "x" * v.get("repeat_x", 0), id=f"{name}-{i}")


@pytest.mark.parametrize("block, v, memo", list(_every_memo()))
def test_every_memo_in_the_document_is_read_without_error(block, v, memo):
    p = M.parse_memo(memo)  # never raises
    assert p.kind in ("donation", "spend", "vote", "anchor", "deleg", "foreign", "empty")
    if "kind" in v:
        assert p.kind == v["kind"]
    if "aq1_kind" in v:
        assert p.kind == v["aq1_kind"]
    if block == "aq1-encode":
        assert p.kind == {"donation_memo": "donation", "spend_memo": "spend", "vote_memo": "vote",
                          "anchor_memo": "anchor"}[v["fn"]]
    paid = R.parse_paid_memo(memo)
    # a fund memo is never a service memo and the other way round
    assert paid is None or p.kind == "foreign"


@pytest.mark.parametrize("v", VEC["memo-milestone"], ids=lambda v: v["memo"])
def test_milestone_vectors(v):
    p = M.parse_memo(v["memo"])
    assert (p.kind, p.campaign_slug, p.proposal_id, p.text) == (v["kind"], v["slug"], v.get("proposal"), v["text"])
    ms = G._MILESTONE_RE.match(p.text) if p.proposal_id is not None else None
    if "milestone" in v:
        assert ms and int(ms.group(1)) == v["milestone"] and ms.group(2).strip() == v["note"]
    else:
        assert ms is None


def test_milestone_sender_round_trip():
    memo = M.spend_memo("grants-q1", "invoice 7, first tranche", proposal_id=3, milestone=1)
    assert memo == VEC["memo-milestone"][0]["memo"]
    with pytest.raises(M.MemoError):
        M.spend_memo("grants-q1", "x", milestone=1)  # a milestone needs a proposal


@pytest.mark.parametrize("v", VEC["memo-service-encode"], ids=lambda v: v["memo"])
def test_service_sender_vectors(v):
    assert getattr(R, v["fn"])(*v["args"]) == v["memo"]
    assert R.parse_paid_memo(v["memo"]) is not None


@pytest.mark.parametrize("v", VEC["memo-service"], ids=lambda v: v["memo"])
def test_service_reader_vectors(v):
    assert R.parse_paid_memo(v["memo"]) == v["result"]
    assert M.parse_memo(v["memo"]).kind == v["aq1_kind"]


def test_service_reader_rules_as_the_document_states_them():
    assert R.NONCE_LEN == 10 and R.LANGS == ("kk", "ru", "en") and R.PRICE_ZAT == 100_000
    assert "nonce        = 10crockford" in TEXT and "100 000 zatoshi" in TEXT and "at most 120 characters" in TEXT
    assert R.parse_paid_memo("AQ1 RPT " + "a" * 100 + " ru 7KQ2M9XDAB") is None  # longer than 120
    assert R.parse_paid_memo("AQ1 RPT auyl-mektep ru 7KQ2M9XDAB".encode().ljust(512, b"\0"))["nonce"] == "7KQ2M9XDAB"


@pytest.mark.parametrize("v", VEC["memo-vote-choice-encode"], ids=lambda v: v["args"][3])
def test_vote_choice_sender_vectors(v):
    assert getattr(M, v["fn"])(*v["args"]) == v["memo"]
    assert M.parse_memo(v["memo"]).choice in M.CHOICES


@pytest.mark.parametrize("v", VEC["memo-vote-choice"], ids=lambda v: v["memo"].split("|")[5])
def test_vote_choice_reader_vectors(v):
    p = M.parse_memo(v["memo"])
    assert (p.kind, p.campaign_slug) == (v["kind"], v["slug"])
    assert (p.donor_code, p.proposal_id, p.choice, p.vote_level, p.vote_key) == (
        v.get("code"), v.get("proposal"), v.get("choice"), v.get("level"), v.get("key"))


def test_vote_choices_as_the_document_states_them():
    assert M.CHOICES == ("yes", "no", "abstain") and M.CHOICE_ALIASES == {"for": "yes", "against": "no"}
    assert 'choice       = %s"yes" / %s"no" / %s"abstain"' in TEXT
    assert {v["args"][3] for v in VEC["memo-vote-choice-encode"]} == {"for", "against", "abstain"}


@pytest.mark.parametrize("v", VEC["memo-deleg-encode"], ids=lambda v: v["memo"])
def test_deleg_sender_vectors(v):
    assert getattr(M, v["fn"])(*v["args"]) == v["memo"]
    p = M.parse_memo(v["memo"])
    assert (p.kind, p.donor_code, p.delegate_code) == ("deleg", v["args"][1], v["args"][2])


@pytest.mark.parametrize("v", VEC["memo-deleg"], ids=lambda v: v["memo"])
def test_deleg_reader_vectors(v):
    p = M.parse_memo(v["memo"])
    assert (p.kind, p.campaign_slug) == (v["kind"], v["slug"])
    assert (p.donor_code, p.delegate_code, p.vote_level, p.vote_key) == (
        v.get("code"), v.get("delegate"), v.get("level"), v.get("key"))


def test_deleg_grammar_and_size_as_the_document_states_them():
    assert 'deleg        = prefix SEP slug SEP %s"DELEG" SEP donor-code SEP ( donor-code / %s"none" )' in TEXT
    longest = M.deleg_memo("a" * 48, "05VA0QHP", "7KQ2M9XD", 999, "7NS9NANXQWWV3HWA")
    assert len(longest.encode()) == 97 and "a delegation 97 bytes" in TEXT
    assert {v["kind"] for v in VEC["memo-deleg"]} == {"deleg", "foreign"}


def test_milestone_limits_as_the_document_states_them():
    assert G.MAX_MILESTONES == 12 and G.DISCLOSURE_MAX_CHARS == 600
    assert "at most 12 objects" in TEXT and "at most 600 characters" in TEXT
    assert 'milestone-ref = %s"M" %x31-39 [ DIGIT ]' in TEXT
