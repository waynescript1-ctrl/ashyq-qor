"""The anonymous round that ran on testnet on 20 Dec 2026 (docs/ANON_VOTE.md): the committed export, the page data,
the separate recount, the API route and the page #/club/anon in kk / ru / en."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import anonvote as tav
from tools import retally

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
PAGE = json.loads(tav.PAGE.read_text(encoding="utf-8"))
RUN = ROOT / "docs" / "runs" / "anon-vote-2026-12-20.txt"
BAD = '<img src=x onerror="alert(1)">'


def test_page_json_is_generated_by_the_tool_and_up_to_date():
    assert tav.write_page(True, tav.page_json()) == 0
    assert PAGE["demo"] is False and PAGE["network"] == "testnet"


def test_live_round_numbers():
    assert len(PAGE["rounds"]) == 2
    closed = 0
    for r in PAGE["rounds"]:
        assert r["tokens_issued"] >= r["counted"] and r["flags"] == [] and r["issuance_problems"] == []
        [p] = r["proposals"]
        assert p["pinned"] is True and p["status"] in ("approved", "rejected", "open")
        if p["status"] != "open":
            closed += 1
            assert r["counted"] >= 8
    assert closed >= 1
    keys = {r["key_id"] for r in PAGE["rounds"]}
    assert len(keys) == 2  # one issuer key per round
    kinds = {k for k, v in PAGE["rejected"].items() if v}
    assert {"double_vote", "bad_signature", "too_early", "late", "malformed"} <= kinds
    assert sum(PAGE["rejected"].values()) >= 5
    for b in PAGE["ballots"]:
        assert re.fullmatch(r"[0-9a-f]{64}", b["txid"])


def test_ballots_name_no_member():
    codes = {m["code"] for m in PAGE["members"]}
    ex = json.loads(tav.EXPORT.read_text(encoding="utf-8"))
    memos = {r["txid"]: r["memo_raw"] for r in ex["rows"]}
    for b in PAGE["ballots"]:
        assert "|AVOTE|" in memos[b["txid"]]
        assert not any(c in memos[b["txid"]] for c in codes)


def test_separate_recount_passes(capsys):
    assert retally.main(["anon"]) == 0
    assert "RETALLY ANON PASS" in capsys.readouterr().out


def test_run_record_lists_every_ballot_txid():
    text = RUN.read_text(encoding="utf-8")
    for b in PAGE["ballots"]:
        assert b["txid"] in text
    assert "RETALLY ANON PASS" in text


def test_api_serves_the_round():
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False)) as c:
        r = c.get("/api/club/anon")
    assert r.status_code == 200 and r.json() == PAGE


def _render(tmp_path: Path, payload: dict, lang: str = "en", route: str = "#/club/anon") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(ROOT / "web"), str(f), route, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


@needs_node
@pytest.mark.parametrize("lang,title", [("en", "Club vote: anonymous mode"), ("ru", "Голосование клуба: анонимный режим"),
                                        ("kk", "Клуб дауысы: жасырын режим")])
def test_anon_page_renders(tmp_path, lang, title):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club/anon": PAGE}, lang)
    assert title in page
    assert 'href="#/club"' in page and 'aria-current="page"' in page
    for b in PAGE["ballots"]:
        assert b["txid"][:8] in page
    for m in PAGE["members"]:
        assert m["code"] not in page  # the anonymous page names no member


@needs_node
def test_pseudonymous_page_has_the_switch(tmp_path):
    from tools import club

    data = json.loads(club.PAGE.read_text(encoding="utf-8"))
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": data}, "en", "#/club")
    assert 'href="#/club/anon"' in page and "Anonymous" in page and "Pseudonymous" in page


@needs_node
def test_anon_page_escapes(tmp_path):
    evil = copy.deepcopy(PAGE)
    evil["rounds"][0]["proposals"][0]["title_en"] = BAD
    evil["ballots"][0]["status"] = BAD
    evil["rejected"][BAD] = 1
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club/anon": evil})
    assert BAD not in page and "&lt;img" in page


def test_snapshot_freezes_the_round(tmp_path):
    from tools import snapshot

    data = snapshot.build(tmp_path / "s", "replay")
    assert json.loads(data["/api/club/anon"]["body"]) == PAGE
