"""The page #/zcg (web/app.js renderZcg): the ZCG grants replay from /api/zcg, in kk / ru / en, with hostile
strings, and in the static snapshot."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_security_web import BAD
from tools import zcg_replay as z

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
EVIL = "<img src=x onerror=alert(1)><svg onload=alert(1)> onmouseover='alert(1)' onmouseover=\"alert(1)\""


def _page_data() -> dict:
    return z.page_json(json.loads(z.DATA.read_text(encoding="utf-8")))


def _render(tmp_path: Path, payload: dict, lang: str = "en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), "#/zcg", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def _hostile() -> dict:
    d = _page_data()
    g = d["grants"][0]
    d["grants"] = [
        dict(g, project=EVIL, forum_url="javascript:alert(1)", status=EVIL, approved=EVIL,
             flags=["milestone_overdue", "paid_without_report", EVIL], overdue=[{"milestone": EVIL, "days_past": EVIL}],
             paid_without_report=[EVIL], decision_days=EVIL, paid_zec=EVIL),
        dict(g, project="Quote break", forum_url='https://x.example/" onmouseover="alert(1)', status="Open"),
    ]
    d["as_of"] = d["tracker_block_time"] = EVIL
    d["sources"] = {"site": "javascript:alert(1)", "tracker": EVIL, "forum": 'https://a"><svg onload=alert(1)>',
                    "zip_1016": None}
    d["totals"]["status"] = {EVIL: 1}
    return d


def test_page_data_matches_the_report():
    d = _page_data()
    report = z.REPORT.read_text(encoding="utf-8")
    t = d["totals"]
    assert t["grants"] == len(d["grants"]) == 40
    assert f"| Grants | {t['grants']} (Cancelled {t['status']['Cancelled']}, Completed {t['status']['Completed']}, " \
           f"Open {t['status']['Open']}) |" in report
    assert f"{t['overdue_milestones']} unpaid milestones in {t['overdue_grants']} open grants" in report
    assert f"of {t['payouts_checked']} payout days we could check" in report
    assert f"{t['pwr_days']} in {t['pwr_grants']} grants had no report post" in report
    assert f"{t['early']} of {t['grants']} decisions came less than 30 days" in report
    assert f"largest {t['size_max_zec']:,.1f} ZEC" in report
    assert sum(1 for g in d["grants"] if "milestone_overdue" in g["flags"]) == t["overdue_grants"]
    assert all(g["forum_url"].startswith("https://forum.zcashcommunity.com/") for g in d["grants"])


def test_api_serves_the_replay():
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False)) as c:
        r = c.get("/api/zcg")
    assert r.status_code == 200 and r.json() == json.loads(json.dumps(_page_data()))


@needs_node
def test_zcg_page_escapes_hostile_strings(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/zcg": _hostile()})
    assert 'class="zcg-table"' in page and "&lt;img src=x" in page
    for bad in BAD + ("javascript:", 'onmouseover="alert', "<svg onload", "<img"):
        assert bad not in page, bad
    assert 'href="https://x.example/' not in page  # a URL with a quote in it is not made a link


@needs_node
def test_zcg_page_in_english(tmp_path):
    d = _page_data()
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/zcg": d})
    assert "<h1 class=\"camp-title\">Zcash Community Grants, read by the fund's rules</h1>" in page
    assert "Public data as of 2026-12-19" in page and 'href="https://zips.z.cash/zip-1016"' in page
    for text in ("Our rules are a model, not ZCG's process.",
                 "These are questions a reader can check, not findings about any grantee.",
                 "A missing forum post is not a missing report", "Tracker dates are estimates",
                 "18 unpaid milestones in 10 open grants ($448,375)", "$8,386,934", "85,521.98"):
        assert text in page, text
    assert page.count('<th scope="row" class="zcg-name">') == 40
    for g in d["grants"]:
        assert f'href="{g["forum_url"]}"' in page
    assert re.search(r'<th scope="col" data-zcg-col="approved"><button type="button" class="zcg-sort"', page)
    assert '<label for="zcg-status">' in page and '<label for="zcg-flag">' in page
    assert 'id="zcg-count" class="hint" role="status"' in page


@needs_node
@pytest.mark.parametrize("lang,title", [("kk", "Zcash Community Grants қор ережелерімен"),
                                        ("ru", "Zcash Community Grants по правилам фонда")])
def test_zcg_page_speaks_kazakh_and_russian(tmp_path, lang, title):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/zcg": _page_data()}, lang)
    assert title in page
    for english in ("read by the fund's rules", "How to read this", "Every grant", "past estimate", "Totals"):
        assert english not in page, english


@needs_node
def test_zcg_page_without_data_says_so(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}})
    assert "python -m tools zcg-replay" in page and "zcg-table" not in page


def test_zcg_in_the_nav():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.count('href="#/zcg"') == 2  # header (hidden on narrow phones) and footer


def test_replay_snapshot_carries_the_zcg_page(tmp_path):
    from tools import snapshot

    data = snapshot.build(tmp_path / "s", "replay")
    frozen = data["/api/zcg"]
    assert frozen["status"] == 200 and json.loads(frozen["body"]) == json.loads(json.dumps(_page_data()))
    js = (tmp_path / "s" / "snapshot-data.js").read_text(encoding="utf-8")
    assert '"/api/zcg"' in js
    assert 'href="#/zcg"' in (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
