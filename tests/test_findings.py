"""#/findings and docs/FINDINGS.md: what our five tools found in Zcash, from one source (docs/findings.json).

The page data block in web/app.js and docs/FINDINGS.md are written by `python -m tools findings`; the README numbers
come from the same counts through tools/project_numbers.py. Rows without evidence are only "observed"."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_security_web import BAD
from tools import findings as F
from tools import project_numbers as N
from tools import snapshot as S

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
EVIL = "<img src=x onerror=alert(1)><svg onload=alert(1)> onmouseover='alert(1)' onmouseover=\"alert(1)\""


def _render(tmp_path: Path, lang: str = "en", web: Path = WEB) -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps({"/api/meta": {"network": "testnet"}}), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(web), str(f), "#/findings", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def test_data_is_valid_and_every_copy_is_current():
    d = F.load()
    assert F.validate(d) == []
    assert (ROOT / F.DOC).read_text(encoding="utf-8") == F.render_md(d)
    assert F.app_block(d) in (WEB / "app.js").read_text(encoding="utf-8")
    assert F.main(["--check"]) == 0


def test_page_data_block_is_the_json():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    block = js[js.index(F.BEGIN) + len(F.BEGIN):js.index(F.END)]
    assert json.loads(block.replace("<\\/", "</")) == F.page_data(F.load())


def test_only_rows_with_evidence_are_more_than_observed():
    d = F.load()
    rows = {f["id"]: f for f in d["findings"]}
    observed = sorted(i for i, f in rows.items() if f["status"] == "observed")
    assert observed == ["U12", "Z10"]  # the two bugs seen in the live payments of 19 Dec
    assert all(not rows[i]["evidence"] for i in observed)
    assert all(f["evidence"] for f in rows.values() if f["status"] != "observed")
    assert "U13" not in rows and {x["id"] for x in d["left_out"]} == {"U13", "N2"}
    for f in rows.values():
        if f["status"] == "pr_open":
            assert any(e["url"] in ("https://github.com/zcash/zips/pull/1604",
                                    "https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080")
                       for e in f["evidence"]), f["id"]


def test_counts():
    c = F.counts()
    assert c["total"] == len(F.load()["findings"]) == sum(c["by_severity"].values()) == sum(c["by_project"].values())
    assert c["fixed"] == c["by_status"]["pr_open"] + c["by_status"]["fixed_fork"]
    assert c["upstream_prs"] == 2 and c["merged"] == 0


def test_readme_numbers_come_from_the_json():
    c, nums = F.counts(), N.load()
    want = {"findings_total": c["total"], "findings_projects": c["projects"], "findings_fixed": c["fixed"],
            "findings_prs": c["upstream_prs"], "findings_funds": c["by_severity"]["funds"],
            "findings_observed": c["by_status"]["observed"]}
    for k, v in want.items():
        assert nums[k]["text"] == str(v), k
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for k in ("findings_total", "findings_projects", "findings_fixed", "findings_prs", "findings_observed"):
        assert f"<!--n:{k}-->{want[k]}<!--/n-->" in readme, k
    # the block sits right under the title, with the strongest rows in the order the JSON ranks them
    block = readme[readme.index("## Found in Zcash, and fixed"):readme.index("## Quickstart")]
    assert readme.index("## Found in Zcash, and fixed") < readme.index("## Quickstart")
    top = [f["id"] for f in sorted((f for f in F.load()["findings"] if "top" in f), key=lambda f: f["top"])]
    assert re.findall(r"^\| ([A-Z]\d+) \|", block, re.M) == top
    assert "docs/FINDINGS.md" in block and "#/findings" in block


def test_conformance_matches_zip321_kit_when_it_is_next_to_us():
    rows = {r["parser"]: r for r in F.load()["conformance"]}
    assert rows["Unstoppable Wallet AddressUriParser (fork at 13327a9, before the fix)"]["must"] == 17
    for base in (ROOT.parent, *ROOT.parents):
        doc = base / "zip321-kit" / "docs" / "CONFORMANCE.md"
        if doc.is_file():
            text = doc.read_text(encoding="utf-8")
            assert "| Unstoppable Wallet AddressUriParser (fork at `13327a9`, before the fix) | 100/147 | 17 |" in text
            assert "| @z-labs/zip321 0.1.1 (npm) | 83/147 | 39 |" in text
            assert "| zip321 crate 0.11.0 (Rust) | 132/147 | 3 |" in text
            break


@needs_node
def test_findings_page_in_english(tmp_path):
    page, d = _render(tmp_path), F.load()
    c = F.counts(d)
    assert "Found in Zcash, and fixed" in page
    assert f"<strong>{c['total']}</strong> findings in <strong>{c['projects']}</strong> Zcash projects" in page
    assert f"<strong>{c['fixed']}</strong> are fixed" in page and "Nothing is merged upstream yet" in page
    assert page.count('<li class="fd-row"') == c["total"]
    assert page.count('<li class="fd-card">') == sum(1 for f in d["findings"] if "top" in f)
    assert f"Showing {c['total']} of {c['total']}" in page
    for s, n in c["by_severity"].items():
        assert re.search(rf'fd-s-{s}">[^<]+</span> <span class="fd-n">{n}</span>', page), s
    assert 'href="https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080"' in page
    assert 'href="https://github.com/zcash/zips/pull/1604"' in page
    assert page.count("observed 19 Dec, evidence pending") >= 2 and "evidence pending</em>" in page
    assert 'for="fd-sev"' in page and 'for="fd-proj"' in page and 'role="status"' in page
    assert 'rel="noopener noreferrer"' in page and 'href="#/ecosystem"' in page


@needs_node
@pytest.mark.parametrize("lang,title", [("kk", "Zcash-тен табылғаны және түзетілгені"), ("ru", "Найдено в Zcash и исправлено")])
def test_findings_page_speaks_kazakh_and_russian(tmp_path, lang, title):
    page = _render(tmp_path, lang)
    assert title in page  # the rows themselves stay in English, as they are filed; the page around them is translated
    for english in ("Found in Zcash, and fixed", "The strongest, before and after", "Every finding", "Severity",
                    "evidence pending</em>", ">fixed in our fork<", "Check a row yourself", "MUST violations per parser"):
        assert english not in page, english


@needs_node
def test_findings_page_escapes_hostile_strings(tmp_path):
    web = tmp_path / "web"
    shutil.copytree(WEB, web, ignore=shutil.ignore_patterns("fonts", "shots", "*.webp", "*.png"))
    js = (web / "app.js").read_text(encoding="utf-8")
    evil = {"as_of": EVIL, "vectors": EVIL, "projects": ["unstoppable", EVIL],
            "findings": [
                {"id": EVIL, "project": EVIL, "severity": EVIL, "status": EVIL, "top": 1, "where": EVIL, "what": EVIL,
                 "before": EVIL, "after": EVIL, "evidence": [{"label": EVIL, "url": "javascript:alert(1)"},
                                                             {"label": "x", "url": "https://evil.example/"},
                                                             {"label": "y", "url": "https://github.com/a/b/\" onclick=\"alert(1)"},
                                                             {"label": "z", "url": "https://github.com/../../etc"}]},
                {"id": "U1", "project": "unstoppable", "severity": "funds", "status": "pr_open", "where": "w",
                 "what": "w", "before": "b", "after": "a", "evidence": EVIL}],
            "conformance": [{"parser": EVIL, "agree": EVIL, "must": EVIL, "ours": EVIL}],
            "own": [{"what": EVIL, "where": EVIL, "status": EVIL, "url": "javascript:alert(1)"}]}
    a, b = js.index(F.BEGIN), js.index(F.END) + len(F.END)
    (web / "app.js").write_text(js[:a] + F.BEGIN + json.dumps(evil) + F.END + js[b:], encoding="utf-8")
    page = _render(tmp_path, web=web)
    assert "&lt;img src=x" in page and '<ol class="fd-list">' in page
    for bad in BAD + ("<svg onload", "<img", 'href="javascript:', "onclick=", "evil.example", "github.com/.."):
        assert bad not in page, bad


def test_nav_footer_and_ecosystem_link_the_page():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    nav = re.findall(r'<a class="nav-audit[^"]*" href="(#/[a-z]+)"', html)
    assert nav[0] == "#/findings" and nav[1] == "#/mine" and nav[2] == "#/path" and nav[3] == "#/ecosystem"
    assert 'href="#/findings" data-i18n="fd_title"' in html  # footer
    js = (WEB / "app.js").read_text(encoding="utf-8")
    eco = js[js.index("function renderEcosystem()"):js.index("// ---", js.index("function renderEcosystem()"))]
    assert 'href="#/findings"' in eco
    assert 'location.hash === "#/findings"' in js
    body = js[js.index("const FD_SEV"):js.index("function route()")]
    assert "api(" not in body and "fetch(" not in body


def test_snapshot_carries_the_page(tmp_path):
    S.build(tmp_path / "s", "mock")
    out = tmp_path / "s"
    assert "function renderFindings()" in (out / "app.js").read_text(encoding="utf-8")
    assert F.app_block(F.load()) in (out / "app.js").read_text(encoding="utf-8")
    assert 'href="#/findings"' in (out / "index.html").read_text(encoding="utf-8")
    assert "fd_title" in (out / "i18n.js").read_text(encoding="utf-8")
