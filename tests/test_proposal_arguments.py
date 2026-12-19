"""Proposal comprehension: optional arguments for / against and the consequence of either result, kk / ru / en,
from the fund file to the store, the digest, the API and the Compare page."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from core.chain_mock import DEMO_PROPOSALS
from core.governance import ARGUMENT_KINDS, check_arguments, load_proposal, proposal_digest
from core.store import Store

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
BAD = '<img src=x onerror="alert(1)">'
ARGS = {"for": {"kk": "иә", "ru": "за", "en": "for it"}, "if_rejected": {"en": "nothing changes"}}


def test_check_arguments_keeps_known_kinds_and_drops_empty_texts():
    assert check_arguments(None) == {} and check_arguments({}) == {}
    assert check_arguments({"for": {"en": "  x  ", "ru": "   "}, "against": {"kk": ""}}) == {"for": {"en": "x"}}
    for bad in ([], {"maybe": {"en": "x"}}, {"for": "x"}, {"for": {"de": "x"}}, {"for": {"en": 5}},
                {"for": {"en": "x" * 601}}):
        with pytest.raises(ValueError):
            check_arguments(bad)


def test_digest_is_unchanged_without_arguments_and_pins_them_when_set():
    p = replace(DEMO_PROPOSALS[0], arguments={})
    old = proposal_digest(p)
    d = p.to_dict()
    d.pop("arguments", None)
    assert proposal_digest(load_proposal(d)) == old  # proposals published before arguments existed
    assert proposal_digest(replace(p, arguments=ARGS)) != old
    assert proposal_digest(replace(p, arguments={"for": {"en": "other"}})) != proposal_digest(replace(p, arguments=ARGS))


def test_store_round_trip_and_old_database(tmp_path):
    s = Store(tmp_path / "a.sqlite")
    s.upsert_proposal(replace(DEMO_PROPOSALS[0], arguments=ARGS))
    assert s.get_proposal(1).arguments == ARGS
    s.close()
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE proposals (id INTEGER PRIMARY KEY, campaign_slug TEXT NOT NULL, title_kk TEXT NOT NULL, "
                "title_ru TEXT NOT NULL, title_en TEXT NOT NULL, amount_zat INTEGER NOT NULL, recipient TEXT NOT NULL, "
                "deadline_height INTEGER NOT NULL, created_at TEXT NOT NULL)")
    con.execute("INSERT INTO proposals VALUES (1, 's', 'a', 'b', 'c', 5, 'r', 9, '')")
    con.commit()
    con.close()
    s = Store(db)
    assert s.get_proposal(1).arguments == {}
    s.close()


def test_demo_proposals_state_every_kind_in_three_languages():
    for p in DEMO_PROPOSALS:
        assert set(p.arguments) == set(ARGUMENT_KINDS)
        for kind in ARGUMENT_KINDS:
            assert set(p.arguments[kind]) == {"kk", "ru", "en"}
            assert check_arguments(p.arguments) == p.arguments
        assert p.argument("if_approved", "ru") and p.argument("for", "de") == p.arguments["for"]["en"]


def test_fund_file_arguments_reach_the_api(tmp_path):
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False)) as c:
        be = c.app.state.backend
        p = c.get("/api/proposals/1").json()["proposal"]
        assert p["arguments"]["against"]["en"].startswith("Most of what was raised")
        camp = be.store.get_campaign(p["campaign_slug"]).to_dict()
        fund = {"campaigns": [camp], "proposals": [{**{k: v for k, v in p.items() if k != "digest"}, "arguments": ARGS}]}
        f = tmp_path / "fund.json"
        f.write_text(json.dumps(fund), encoding="utf-8")
        be.load_fund_file(f)
        assert c.get("/api/proposals/1").json()["proposal"]["arguments"] == ARGS
        fund["proposals"][0]["arguments"] = {"for": {"en": 1}}
        f.write_text(json.dumps(fund), encoding="utf-8")
        with pytest.raises(ValueError):
            be.load_fund_file(f)


def _render(tmp_path: Path, payload: dict, lang: str) -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f),
                          "#/c/baspana-almaty/compare", lang], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def _payload():
    from tests.test_compare_page import _api

    return _api("mock", "baspana-almaty")


@needs_node
@pytest.mark.parametrize("lang,label", [("en", "Arguments against"), ("ru", "Аргументы против"),
                                        ("kk", "Қарсы дәлел")])
def test_compare_page_shows_arguments_and_consequences(tmp_path, lang, label):
    page = _render(tmp_path, _payload(), lang)
    assert label in page
    for p in DEMO_PROPOSALS:
        for kind in ARGUMENT_KINDS:
            s = p.arguments[kind][lang]
            assert s.replace("&", "&amp;").replace("'", "&#39;").replace('"', "&quot;") in page


@needs_node
def test_compare_page_escapes_arguments_and_hides_rows_when_none(tmp_path):
    payload = _payload()
    camp = payload["/api/campaigns/baspana-almaty"]
    camp["proposals"][0]["proposal"]["arguments"] = {"for": {"en": BAD}}
    page = _render(tmp_path, payload, "en")
    assert BAD not in page and "&lt;img" in page
    for r in camp["proposals"]:
        r["proposal"].pop("arguments", None)
    page = _render(tmp_path, payload, "en")
    assert "Arguments for" not in page and "If rejected" not in page
