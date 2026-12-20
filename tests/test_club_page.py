"""The page #/club: python -m tools club page (DEMO DATA, /api/club/demo) and the live testnet round of live run 6
(python -m tools club live, /api/club when present), rendered in kk / ru / en, escaped, keyboard-usable; one member
one vote next to the weighted count, and the budget split under both."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import club

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
PAGE = json.loads(club.PAGE.read_text(encoding="utf-8"))
LIVE = json.loads(club.LIVE_PAGE.read_text(encoding="utf-8")) if club.LIVE_PAGE.is_file() else None
BAD = '<img src=x onerror="alert(1)">'


def _render(tmp_path: Path, payload: dict, lang: str = "en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), "#/club", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def test_page_json_is_generated_by_the_tool_and_up_to_date():
    assert club.write_page(check=True) == 0
    assert PAGE["demo"] is True and PAGE["source"] == "python -m tools club page"
    assert PAGE["audit"]["passed"] == PAGE["audit"]["checks"] > 0


def test_numbers_come_from_the_tally_and_the_allocation_rule():
    props = {p["id"]: p for p in PAGE["proposals"]}
    counted = [b for b in PAGE["ballots"] if b["status"] == "counted"]
    for pid, p in props.items():
        mine = [b for b in counted if b["proposal"] == pid]
        assert p["yes_zat"] == sum(b["weight_zat"] for b in mine if b["choice"] == "yes")
        assert p["yes_heads"] == sum(1 for b in mine if b["choice"] == "yes")
        assert p["no_heads"] == sum(1 for b in mine if b["choice"] == "no")
    # one member who paid two months tips P3 by weight; by heads it is a tie, and a tie is rejected
    assert props[3]["status"] == "approved" and props[3]["heads_status"] == "rejected"
    assert PAGE["allocation"]["funded"] == [1, 3] and PAGE["allocation_heads"]["funded"] == [1]
    assert sum(r["amount_zat"] for r in PAGE["allocation"]["rows"] if r["result"] == "funded") <= PAGE["budget_zat"]


def test_api_serves_the_page_data():
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False)) as c:
        r = c.get("/api/club")
        demo = c.get("/api/club/demo")
    # the live testnet round (live run 6) comes first when its file is there; the demo stays at /api/club/demo
    assert r.status_code == 200 and r.json() == (LIVE if LIVE is not None else PAGE)
    assert demo.status_code == 200 and demo.json() == PAGE


@needs_node
def test_club_page_renders_from_the_json(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": PAGE})
    assert "Club vote and a shared budget" in page and "DEMO DATA." in page
    assert "One member, one vote" in page and "the counts differ" in page
    for m in PAGE["members"]:
        assert m["code"] in page
    assert 'aria-pressed="true"' in page and 'data-cl-view="heads"' in page
    assert page.count('role="region"') == 4 and page.count('tabindex="0"') >= 4
    assert "PASS 32/32" in page or f"PASS {PAGE['audit']['passed']}/{PAGE['audit']['checks']}" in page
    assert "Funded: P1, P3." in page


@needs_node
@pytest.mark.parametrize("lang,title,english", [("kk", "Клуб дауысы және ортақ бюджет", "Club vote and a shared budget"),
                                                ("ru", "Голосование клуба и общий бюджет", "Club vote and a shared budget")])
def test_club_page_speaks_kazakh_and_russian(tmp_path, lang, title, english):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": PAGE}, lang)
    assert title in page and english not in page and "DEMO DATA" not in page


@needs_node
def test_club_page_escapes_hostile_strings(tmp_path):
    evil = copy.deepcopy(PAGE)
    evil["club"]["title_en"] = BAD
    evil["members"][0]["name"] = BAD
    evil["members"][0]["code"] = BAD
    evil["proposals"][0]["title_en"] = BAD
    evil["ballots"][0]["status"] = BAD
    evil["allocation"]["rows"][0]["result"] = BAD
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": evil})
    assert BAD not in page and "&lt;img" in page


def test_club_is_in_the_nav_and_the_snapshot(tmp_path):
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.count('href="#/club"') == 2
    assert re.search(r'location\.hash === "#/club"', (WEB / "app.js").read_text(encoding="utf-8"))
    from tools import snapshot

    data = snapshot.build(tmp_path / "s", "replay")
    assert json.loads(data["/api/club"]["body"]) == (LIVE if LIVE is not None else PAGE)
    assert json.loads(data["/api/club/demo"]["body"]) == PAGE


@needs_node
@pytest.mark.skipif(LIVE is None, reason="docs/club/live.json not written yet")
def test_club_page_shows_the_live_round_labelled_with_its_txids(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": LIVE})
    assert "LIVE DATA, Zcash testnet." in page and "DEMO DATA." not in page
    assert 'data-cl-src="demo"' in page and "Show the demo data" in page
    for m in LIVE["members"]:
        assert m["code"] in page
    po = LIVE["payouts"][0]
    assert f"https://testnet.cipherscan.app/tx/{po['txid']}" in page and f"FROST:{po['frost']['auth_id']}" in page
    assert "signed by 2 of 3 treasurers (1, 2)" in page and "Payouts and their FROST authorization" in page
    assert all(f"/tx/{b['txid']}" in page for b in LIVE["ballots"])
    assert page.count('role="region"') == 5
    assert f"PASS {LIVE['audit']['passed']}/{LIVE['audit']['checks']}" in page and "Funded: P7." in page
    kk = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": LIVE}, "kk")
    assert "ТІРІ ДЕРЕКТЕР" in kk and "LIVE DATA" not in kk


@needs_node
@pytest.mark.skipif(LIVE is None, reason="docs/club/live.json not written yet")
def test_live_round_strings_are_escaped_and_bad_links_dropped(tmp_path):
    evil = copy.deepcopy(LIVE)
    evil["run"] = BAD
    evil["explorer"] = 'javascript:alert(1)//{txid}'
    evil["payouts"][0]["frost"]["auth_id"] = BAD
    evil["ballots"][0]["txid"] = BAD
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/club": evil})
    assert BAD not in page and "javascript:" not in page and "&lt;img" in page
