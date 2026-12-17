"""The draft ZIP (docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) matches the code, byte for byte.

Every test vector block in the document is parsed here and checked against core.memo,
core.votekey, core.governance and core.zip321. The canonical ABNF is also mirrored as
regular expressions, and every memo a sender function produces must match exactly one rule.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest

from core import memo as M
from core import votekey as V
from core import zip321 as Z
from core.governance import load_proposal, proposal_digest

DOC = Path(__file__).resolve().parent.parent / "docs" / "ZIP_DRAFT_PUBLIC_FUND_MEMOS.md"
TEXT = DOC.read_text(encoding="utf-8")
BLOCK = re.compile(r"^```json (aq1-[a-z-]+)\n(.*?)^```", re.S | re.M)


def _blocks() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for name, body in BLOCK.findall(TEXT):
        assert name not in out, f"duplicate block {name}"
        out[name] = [json.loads(line) for line in body.splitlines() if line.strip()]
    return out


VEC = _blocks()

# The canonical grammar of the document, as regular expressions (ABNF section).
CROCK = "[0-9A-HJKMNP-TV-Z]"
SLUG = "[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?"
PID = "P[1-9][0-9]{0,8}"
WORD = r"[^\s\x00]+"
TEXT_RULE = rf"{WORD}(?: {WORD})*"
CANONICAL = {
    "donation": re.compile(rf"AQ1\|{SLUG}\|{CROCK}{{8}}\|(?:{TEXT_RULE})?"),
    "spend": re.compile(rf"AQ1\|{SLUG}\|OUT\|(?:{PID}\|)?{TEXT_RULE}"),
    "vote": re.compile(rf"AQ1\|{SLUG}\|VOTE\|{PID}\|{CROCK}{{8}}\|(?:yes|no)\|(?:0|[1-9][0-9]{{0,2}})\.{CROCK}{{16}}"),
    "anchor": re.compile(rf"AQ1\|{SLUG}\|PROP\|{PID}\|[0-9a-f]{{64}}"),
}


def test_document_has_every_vector_block():
    assert set(VEC) == {"aq1-encode", "aq1-parse", "aq1-votekey", "aq1-verify", "aq1-digest", "aq1-check-symbol"}
    assert all(VEC.values())
    assert sum(len(v) for v in VEC.values()) >= 40


def test_crockford_rule_in_the_grammar_is_the_code_alphabet():
    assert "".join(ch for ch in map(chr, range(128)) if re.fullmatch(CROCK, ch)) == M.CROCKFORD
    assert "0123456789ABCDEFGHJKMNPQRSTVWXYZ" in TEXT


@pytest.mark.parametrize("v", VEC["aq1-encode"], ids=lambda v: v["memo"][:40])
def test_sender_functions_produce_the_documented_memo(v):
    memo = getattr(M, v["fn"])(*v["args"], **v["kwargs"])
    assert memo == v["memo"]
    assert len(memo.encode("utf-8")) == v["bytes"] <= M.MEMO_MAX_BYTES
    assert Z.encode_memo(memo) == v["zip321_memo"]
    assert Z.decode_memo(v["zip321_memo"]).decode("utf-8") == memo
    kind = {"donation_memo": "donation", "spend_memo": "spend", "vote_memo": "vote", "anchor_memo": "anchor"}[v["fn"]]
    assert [k for k, rx in CANONICAL.items() if rx.fullmatch(memo)] == [kind]
    # a canonical memo read back from a zero-padded memo field is the same memo
    assert M.parse_memo(memo.encode("utf-8").ljust(512, b"\x00")).kind == kind


def _input(v: dict):
    if "memo_hex" in v:
        return bytes.fromhex(v["memo_hex"]).ljust(v.get("pad_to", 0), b"\x00")
    return v["memo"] + "x" * v.get("repeat_x", 0)


def _expected_text(v: dict) -> str:
    t = v.get("text", "")
    m = re.fullmatch(r"x\*(\d+)", t)
    return "x" * int(m.group(1)) if m and v.get("repeat_x") else t


@pytest.mark.parametrize("v", VEC["aq1-parse"], ids=lambda v: (v.get("memo") or v.get("memo_hex"))[:40])
def test_reader_gives_the_documented_result(v):
    p = M.parse_memo(_input(v))
    assert p.kind == v["kind"]
    assert p.campaign_slug == v.get("slug")
    assert p.donor_code == v.get("code")
    assert p.proposal_id == v.get("proposal")
    assert p.choice == v.get("choice")
    assert p.vote_level == v.get("level")
    assert p.vote_key == v.get("key")
    if p.kind in ("donation", "spend", "anchor"):
        assert p.text == _expected_text(v)


def test_parse_vectors_cover_every_kind_and_the_tolerances():
    kinds = {v["kind"] for v in VEC["aq1-parse"]}
    assert kinds == {"donation", "spend", "vote", "anchor", "foreign", "empty"}
    memos = [v.get("memo", "") for v in VEC["aq1-parse"]]
    assert any("Ａ" in m for m in memos) and any("K" in m for m in memos)  # confusables
    assert {v.get("repeat_x") for v in VEC["aq1-parse"]} >= {497, 498}  # 512-byte limit, both sides
    assert len("AQ1|a|7KQ2M9XD|".encode()) + 497 == M.MEMO_MAX_BYTES


def test_votekey_chain_vector():
    (c,) = VEC["aq1-votekey"]
    assert (c["chain_len"], c["pbkdf2_iterations"]) == (V.CHAIN_LEN, V.PBKDF2_ITERATIONS)
    seed = c["seed"]
    assert V.key_at(seed, 64) == c["key_64"] == seed
    for j in (0, 1, 2):
        assert V.key_at(seed, j) == c[f"key_{j}"]
    assert V.step(c["key_1"]) == c["step_key_1"] == c["key_0"]
    assert V.step(c["key_2"]) == c["key_1"]
    assert V.donor_code_for_seed(seed) == c["donor_code"]
    assert V.code_of_base(c["key_0"]) == c["donor_code"]
    assert V.format_seed(seed) == c["seed_formatted"]
    # the same known-answer vector as CONTRACT.md and the browser code
    assert (c["key_0"], c["key_1"], c["donor_code"]) == ("7NS9NANXQWWV3HWA", "N287TZHAERKN66K9", "05VA0QHP")


@pytest.mark.parametrize("v", VEC["aq1-verify"], ids=lambda v: f'{v["key"]}@{v["level"]}')
def test_verify_vectors(v):
    assert V.verify(v["key"], v["level"], v["code"]) is v["ok"]


def test_proposal_digest_and_anchor_vector():
    (d,) = VEC["aq1-digest"]
    p = load_proposal(d["proposal"])
    assert proposal_digest(p) == d["digest"]
    # the rule as the document states it, independent of proposal_digest
    doc = {k: v for k, v in d["proposal"].items() if k != "created_at"}
    if not doc.get("quorum_bps"):
        doc.pop("quorum_bps", None)
    assert hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest() == d["digest"]
    assert M.anchor_memo(p.campaign_slug, p.id, d["digest"]) == d["anchor_memo"]
    parsed = M.parse_memo(d["anchor_memo"])
    assert (parsed.kind, parsed.proposal_id, parsed.text) == ("anchor", p.id, d["digest"])


@pytest.mark.parametrize("v", VEC["aq1-check-symbol"], ids=lambda v: v["code"])
def test_check_symbol_vectors(v):
    assert M.check_symbol(v["code"]) == v["check"]
    assert M.normalize_donor_code(v["code"] + v["check"]) == v["code"]
    # the rule as the document states it
    value = 0
    for ch in v["code"]:
        value = value * 32 + M.CROCKFORD.index(ch)
    assert (M.CROCKFORD + "*~$=U")[value % 37] == v["check"]


def test_documented_constants_match_the_code():
    assert f"c = {V.PBKDF2_ITERATIONS}," in TEXT
    assert f'"{V.STEP_TAG.decode()}"' in TEXT and f'"{V.CODE_SALT.decode()}"' in TEXT
    assert f"CHAIN_LEN = {V.CHAIN_LEN}" in TEXT
    from core.governance import FINALITY_DEPTH, VOTE_AMOUNT_ZAT

    assert f"deadline_height + {FINALITY_DEPTH}" in TEXT
    assert f"{VOTE_AMOUNT_ZAT:,}".replace(",", " ") + " zatoshi" in TEXT
