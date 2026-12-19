"""The Compare page's two static sections: other projects of the same track and who a fund like this fits.
Every row has kk / ru / en text, every project and organisation has a source in the docs, and the page
renders them escaped in all three languages."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_compare_page import _api, _render

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
PROJECT_REPOS = {"waynescript1-ctrl/ashyq-qor", "EpocliptiX1/Zcash-Vote", "zhanpi1991-hub/VELICARE",
                 "adilbayevmiras/zecwaiter", "duesenbek/zecdesk", "mansurkenma54/sealscore", "mshaim001-hue/zcash"}


def _data() -> dict:
    js = "const c=require(process.argv[1]);process.stdout.write(JSON.stringify({p:c.PROJECTS,k:c.PROPS,f:c.FITS}))"
    out = subprocess.run([NODE, "-e", js, str(ROOT / "web" / "compare.js")], capture_output=True, text=True,
                         encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_every_project_has_every_property_in_three_languages():
    d = _data()
    assert {p["repo"] for p in d["p"]} == PROJECT_REPOS
    assert d["k"] == ["confirm", "flow", "payouts", "ballot", "txid", "mainnet", "tests", "ai", "stronger"]
    for p in d["p"]:
        for k in d["k"]:
            cell = p["c"][k]
            assert all(cell.get(lang, "").strip() for lang in ("kk", "ru", "en")), (p["name"], k)


@needs_node
def test_comparison_states_where_others_are_stronger():
    by = {p["name"]: p["c"] for p in _data()["p"]}
    assert "zero-knowledge" in by["VoteZ"]["ballot"]["en"].lower()
    assert "not secret" in by["Ashyq Qor"]["ballot"]["en"]
    assert "weaker" in by["Ashyq Qor"]["stronger"]["en"]
    assert "Operator-attested" in by["VEILCARE"]["confirm"]["en"]
    assert "by itself" in by["ZecDesk"]["ai"]["en"] and "by hand" in by["Ashyq Qor"]["ai"]["en"]
    assert all(by[n]["mainnet"]["en"].startswith(("No", "Not stated")) for n in by if n != "Ashyq Qor")


@needs_node
def test_every_project_and_organisation_is_sourced_in_the_docs():
    d = _data()
    prior = (ROOT / "docs" / "PRIOR_ART.md").read_text(encoding="utf-8")
    for repo in PROJECT_REPOS - {"waynescript1-ctrl/ashyq-qor"}:
        assert f"https://github.com/{repo}" in prior, repo
    who = (ROOT / "docs" / "WHO_IT_IS_FOR.md").read_text(encoding="utf-8")
    assert "examples, not partners" in who.lower()
    assert 5 <= len(d["f"]) <= 8
    for f in d["f"]:
        assert f["url"].startswith("https://") and f["url"] in who, f["url"]
        assert f["preset"] in ("simple", "club", "grants")
        assert all(f["name"][lang].strip() and f["why"][lang].strip() for lang in ("kk", "ru", "en"))


def test_the_start_command_in_the_doc_uses_real_newfund_arguments():
    from tools import newfund

    who = (ROOT / "docs" / "WHO_IT_IS_FOR.md").read_text(encoding="utf-8")
    cmds = [line.strip() for line in who.splitlines() if line.strip().startswith("python -m tools newfund")]
    assert cmds
    src = Path(newfund.__file__).read_text(encoding="utf-8")
    for c in cmds:
        for flag in [w for w in c.split() if w.startswith("--")]:
            assert f'"{flag}"' in src, flag


@needs_node
@pytest.mark.parametrize("lang,head,fit", [("en", "Compared with other projects", "Who a fund like this fits"),
                                           ("ru", "Сравнение с другими проектами", "Кому подходит такой фонд"),
                                           ("kk", "Басқа жобалармен салыстыру", "Мұндай қор кімге сай келеді")])
def test_page_shows_both_sections_in_each_language(tmp_path, lang, head, fit):
    page = _render(tmp_path, "#/c/baspana-almaty/compare", _api("mock", "baspana-almaty"), lang)
    assert head in page and fit in page
    assert 'href="https://github.com/EpocliptiX1/Zcash-Vote" target="_blank" rel="noopener noreferrer"' in page
    assert 'href="https://redcrescent.kz/ru/otchety"' in page
    assert "python -m tools newfund --name &quot;" in page and "--preset club --network test" in page
    assert page.count('<table class="cmp cmp-op">') == 1
    if lang != "en":
        assert "Where it is stronger" not in page and "Ballot privacy" not in page
