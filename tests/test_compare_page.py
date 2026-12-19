"""The Compare page (web/compare.js, #/c/<slug>/compare) on demo data, on the run-2 replay, in kk / ru / en,
with hostile strings; and the voting screens' labels in all three languages."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_security_web import BAD, _campaign

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _api(chain: str, slug: str, flagged: bool = False, monkeypatch=None) -> dict:
    """The real API's answers for one campaign (the same reads the page makes)."""
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app
    from core.chain_mock import MockChain

    kw = {"chain": MockChain(flagged_spends=flagged)} if chain == "mock" else {}
    with TestClient(create_app(Settings(db_path=":memory:", chain=chain, rate_limit=False), run_sync_loop=False,
                               **kw)) as c:
        return {"/api/meta": c.get("/api/meta").json(), "/api/campaigns": c.get("/api/campaigns").json(),
                f"/api/campaigns/{slug}": c.get(f"/api/campaigns/{slug}").json(),
                "/api/regions": c.get("/api/regions?lang=en").json()}


def _render(tmp_path: Path, hash_: str, payload: dict, lang: str = "en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    html = json.loads(out.stdout)["html"]
    return "\n".join(html)


@needs_node
def test_compare_escapes_hostile_api_strings(tmp_path):
    page = _render(tmp_path, "#/c/evil-camp/compare", {"/api/meta": {"network": "testnet"},
                                                       "/api/campaigns/evil-camp": _campaign()})
    assert 'class="cmp"' in page
    for bad in BAD:
        assert bad not in page, bad


@needs_node
def test_compare_on_demo_data_shows_every_proposal_and_the_flagged_spends(tmp_path):
    page = _render(tmp_path, "#/c/baspana-almaty/compare", _api("mock", "baspana-almaty", flagged=True))
    for pid in (1, 2, 3):
        assert f'href="#/c/baspana-almaty/vote/{pid}"' in page
    assert "Compare proposals" in page and "Proposals side by side" in page and "Spending over time" in page
    assert "Paid before the result was final" in page  # P1's early mock spend
    assert "Flagged payments (not counted)" in page and "Conflict of interest" in page
    assert '<svg viewBox="0 0 640 180" role="img" aria-label="Blocks' in page
    assert "Pinning the text of P1 on chain (fee only)" in page
    # one row per confirmed spend, in block order
    camp = _api("mock", "baspana-almaty", flagged=True)["/api/campaigns/baspana-almaty"]
    outs = [t for t in camp["out"] if t["block_height"] is not None and t["confirmations"] > 0]
    assert page.count('<tr><td class="num">') == len(outs) >= 5
    heights = [int(h.replace(",", "")) for h in re.findall(r'<tr><td class="num">([\d,]+)</td>', page)]
    assert heights == sorted(heights)


@needs_node
def test_compare_on_the_run2_replay(tmp_path):
    payload = _api("replay", "baspana-almaty")
    page = _render(tmp_path, "#/c/baspana-almaty/compare", payload)
    p1 = payload["/api/campaigns/baspana-almaty"]["proposals"][0]
    assert p1["status"] == "approved" and p1["spent_zat"] > 0
    assert 'href="#/c/baspana-almaty/vote/1"' in page and "result final" in page
    assert "run 2: 30 kg dry food" in page
    assert "Flagged payments (not counted)" in page and "none" in page


@needs_node
@pytest.mark.parametrize("lang,title,english", [("kk", "Ұсыныстарды салыстыру", "Proposals side by side"),
                                                ("ru", "Сравнение предложений", "Proposals side by side")])
def test_compare_speaks_kazakh_and_russian(tmp_path, lang, title, english):
    page = _render(tmp_path, "#/c/baspana-almaty/compare", _api("mock", "baspana-almaty", flagged=True), lang)
    assert title in page and english not in page
    assert "Spending over time" not in page and "What for" not in page


@needs_node
def test_campaign_page_links_to_compare(tmp_path):
    payload = _api("mock", "baspana-almaty")
    html = _render(tmp_path, "#/c/baspana-almaty", payload)
    assert 'href="#/c/baspana-almaty/compare"' in html


def test_compare_is_loaded_and_in_the_nav():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert '<script defer src="compare.js"></script>' in html
    assert html.index("compare.js") < html.index('src="app.js"')
    assert html.count('href="#/compare"') == 2  # header (hidden on narrow phones) and footer


def test_replay_snapshot_carries_the_compare_page(tmp_path):
    from tools import snapshot

    data = snapshot.build(tmp_path / "s", "replay")
    assert (tmp_path / "s" / "compare.js").read_bytes() == (WEB / "compare.js").read_bytes()
    assert '<script defer src="compare.js"></script>' in (tmp_path / "s" / "index.html").read_text(encoding="utf-8")
    camp = json.loads(data["/api/campaigns/baspana-almaty"]["body"])  # the only read the Compare page needs
    assert camp["proposals"] and camp["out"]
    assert "/api/campaigns" in data


# --- the voting screens in kk and ru ----------------------------------------------------

def _all_keys() -> dict[str, dict[str, str]]:
    """Every key of web/i18n.js, also where several sit on one line (the i18n tool reads one per line)."""
    text = (WEB / "i18n.js").read_text(encoding="utf-8")
    blocks = list(re.finditer(r"^\s{2}(kk|ru|en):\s*\{", text, re.M))
    out = {}
    for i, m in enumerate(blocks):
        body = text[m.end(): blocks[i + 1].start() if i + 1 < len(blocks) else len(text)]
        out[m.group(1)] = dict(re.findall(r'(?:^|[,{]\s*)([A-Za-z_][A-Za-z_0-9]*):\s*"((?:[^"\\]|\\.)*)"', body, re.M))
    return out


def _gov_values(attr_comment: str) -> list[str]:
    src = (ROOT / "core" / "governance.py").read_text(encoding="utf-8")
    m = re.search(attr_comment, src)
    assert m, attr_comment
    return [x.strip() for x in m.group(1).split("|")]


def test_every_vote_status_flag_and_error_has_a_label_in_kk_ru_en():
    keys = _all_keys()
    statuses = _gov_values(r"status: str  # (open[^\n]*)")
    vote_statuses = _gov_values(r"status: str  # (counted[^\n]*)")
    src = (ROOT / "core" / "governance.py").read_text(encoding="utf-8")
    flags = set(re.findall(r'(?:flag"\] = |flags\.append\()"([a-z_]+)"', src))
    errors = set(re.findall(r'VoteError\("([a-z_]+)"\)', src)) - {"bad_choice", "bad_level", "bad_code"}
    need = [f"ps_{s}" for s in statuses] + [f"vs_{s}" for s in vote_statuses] + [f"flag_{f}" for f in flags]
    need += [f"ve_{e}" for e in errors] + [f"cmp_{k}" for k in ("title", "yes", "no", "paid", "flagged")]
    assert len(flags) >= 9 and len(statuses) == 6 and len(vote_statuses) == 9
    for lang in ("kk", "ru", "en"):
        missing = [k for k in need if not keys[lang].get(k, "").strip()]
        assert not missing, (lang, missing)
    copied = [k for k in need if keys["kk"][k] == keys["ru"][k]]
    assert not copied, copied


def test_every_label_the_page_asks_for_exists_in_kk_and_ru():
    keys = _all_keys()
    used = set()
    for f in ("app.js", "compare.js"):
        used |= set(re.findall(r'\bt\("([a-z][a-z_0-9]*[a-z0-9])"', (WEB / f).read_text(encoding="utf-8")))
    used -= {"ask_ex"}  # built as ask_ex1..3
    for lang in ("kk", "ru"):
        missing = sorted(k for k in used if k not in keys[lang])
        assert not missing, (lang, missing)
