"""The page #/club: python -m tools club page (DEMO DATA) served at /api/club and rendered in kk / ru / en,
escaped, keyboard-usable; one member one vote next to the weighted count, and the budget split under both."""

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
    assert r.status_code == 200 and r.json() == PAGE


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
    assert json.loads(data["/api/club"]["body"]) == PAGE
