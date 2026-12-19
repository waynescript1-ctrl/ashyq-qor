"""#/ecosystem: the five tools of the path and the formats they share (web/app.js renderEcosystem, docs/ECOSYSTEM.md).
Static page: no API call. Five cards in path order with honest status badges, a formats table with links to each
spec, kk / ru / en, hostile strings escaped, the nav entry next to "Path", and the page inside the static snapshot."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_security_web import BAD
from tools import snapshot as S

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DOC = ROOT / "docs" / "ECOSYSTEM.md"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
EVIL = "<img src=x onerror=alert(1)><svg onload=alert(1)> onmouseover='alert(1)' onmouseover=\"alert(1)\""
SISTERS = {"mor": "waynescript1-ctrl/mor", "zip321-kit": "waynescript1-ctrl/zip321-kit"}
SEPARATE = ("waynescript1-ctrl/unstoppable-kazakhstan", "waynescript1-ctrl/zingo-zns-profile")


def _render(tmp_path: Path, lang: str = "en", web: Path = WEB, hash_: str = "#/ecosystem") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps({"/api/meta": {"network": "testnet"}}), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(web), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def _data() -> tuple[list[dict], list[dict]]:
    """ECO_TOOLS and ECO_FORMATS as written in app.js (plain object literals)."""
    js = (WEB / "app.js").read_text(encoding="utf-8")
    block = js[js.index("/* eco-data */"):js.index("/* /eco-data */")]

    def objs(name: str) -> list[dict]:
        body = block[block.index(f"const {name} = ["):]
        body = body[:body.index("];")]
        return [_obj(o) for o in re.findall(r"^\s*\{ (.*) \},\s*$", body, re.M)]  # one object per line
    return objs("ECO_TOOLS"), objs("ECO_FORMATS")


def _obj(src: str) -> dict:
    out: dict = {}
    for k, v in re.findall(r'(\w+): ("(?:[^"\\]|\\.)*"|\[[^\]]*\])', src):
        out[k] = json.loads(v)
    return out


def test_five_tools_in_path_order():
    tools, formats = _data()
    assert [t["key"] for t in tools] == ["zip321", "wallet", "name", "fund", "mor"]
    assert [t["status"] for t in tools] == ["sister", "separate", "separate", "site", "sister"]
    assert [t["repo"] for t in tools if t["status"] == "separate"] == list(SEPARATE)
    assert len(formats) == 10 and len({f["key"] for f in formats}) == 10


def test_every_format_row_points_to_a_real_spec():
    """Own specs exist here; a sister repository's spec exists there when the sister checkout is next to us."""
    _, formats = _data()
    for f in formats:
        if f["repo"] == "waynescript1-ctrl/ashyq-qor":
            assert (ROOT / f["spec"]).is_file(), f
        else:
            name = f["repo"].split("/")[1]
            for base in (ROOT.parent, *ROOT.parents):
                if (base / name).is_dir():
                    assert (base / name / f["spec"]).is_file(), f
                    break


def test_doc_names_every_format_and_repository():
    doc = DOC.read_text(encoding="utf-8")
    for tag in ("ashyq-qor-export/1", "ashyq-qor-books-public/1", "mor-proof/1", "mor-batch/1", "mor-seals/1",
                "AQ1 RPT", "AQ1 BRF", "AQ1 ZCG", "MOR1\\|<root>\\|B<n>", "rows_sha256", "memo_hex"):
        assert tag in doc, tag
    for repo in (*SISTERS.values(), *SEPARATE):
        assert f"https://github.com/{repo}" in doc, repo
    for word in ("Works today", "Separate submission", "Not yet", "How a new tool plugs in"):
        assert word in doc, word


@needs_node
def test_ecosystem_page_in_english(tmp_path):
    page = _render(tmp_path)
    assert "Five tools, one path" in page and '<ol class="eco-grid">' in page
    assert page.count('class="eco-card') == 5
    names = [m for m in re.findall(r'<h3 id="eco-t\d"><span class="eco-name">([^<]+)</span>', page)]
    assert names == ["zip321-kit", "Unstoppable KZ", "Zingo × ZNS", "Ashyq Qor", "Mör"]
    assert page.count(">this site<") == 1 and page.count(">separate submission<") == 2 and page.count(">sister repo<") == 2
    for repo in (*SISTERS.values(), *SEPARATE):
        assert f'href="https://github.com/{repo}"' in page, repo
    assert 'href="#/path"' in page and 'href="#/books"' in page
    assert 'href="https://github.com/waynescript1-ctrl/mor/blob/main/mor/memo.py"' in page
    assert 'href="https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/ECOSYSTEM.md"' in page
    assert page.count("<tr><th scope=\"row\">") == 10 and "AQ1|&lt;slug&gt;|&lt;CODE&gt;|&lt;note&gt;" in page
    assert 'rel="noopener noreferrer"' in page and "not run on a device" in page


@needs_node
@pytest.mark.parametrize("lang,title,sep", [("kk", "Бес құрал, бір жол", "бөлек өтінім"),
                                            ("ru", "Пять инструментов, один путь", "отдельная заявка")])
def test_ecosystem_page_speaks_kazakh_and_russian(tmp_path, lang, title, sep):
    page = _render(tmp_path, lang)
    assert title in page and page.count(f">{sep}<") == 2
    for english in ("Five tools, one path", "Shared formats", "What it proves", "separate submission", "sister repo",
                    "How a new tool plugs in", "Donation memo"):
        assert english not in page, english


@needs_node
def test_ecosystem_page_escapes_hostile_strings(tmp_path):
    web = tmp_path / "web"
    shutil.copytree(WEB, web, ignore=shutil.ignore_patterns("fonts", "shots", "*.webp", "*.png"))
    js = (web / "app.js").read_text(encoding="utf-8")
    a, b = js.index("/* eco-data */"), js.index("/* /eco-data */")
    evil = json.dumps(EVIL)
    hostile = f"""/* eco-data */
  const ECO_TOOLS = [
    {{ key: {evil}, name: {evil}, status: {evil}, repo: {evil}, href: "javascript:alert(1)" }},
    {{ key: "zip321", name: "x", status: "sister", repo: "evil\\"/><script>alert(1)</script>", href: "#/x\\" onclick=\\"alert(1)" }},
    {{ key: "mor", name: "y", status: "site", repo: "../../etc", href: "https://evil.example/" }},
  ];
  const ECO_FORMATS = [
    {{ key: {evil}, shape: {evil}, used: [{evil}, "fund"], repo: {evil}, spec: {evil} }},
    {{ key: "don", shape: "x", used: [], repo: "waynescript1-ctrl/ashyq-qor", spec: "../../etc/passwd" }},
    {{ key: "link", shape: "x", used: [], repo: "javascript:alert(1)", spec: "a.js" }},
  ];
  """
    (web / "app.js").write_text(js[:a] + hostile + js[b:], encoding="utf-8")
    page = _render(tmp_path, web=web)
    assert "&lt;img src=x" in page and '<ol class="eco-grid">' in page
    for bad in BAD + ("<svg onload", "<img", "<script>", 'href="javascript:', "onclick=", "evil.example", "etc/passwd\""):
        assert bad not in page, bad
    assert 'href="https://github.com/..' not in page and "<code>../../etc/passwd</code>" in page


def test_page_makes_no_network_call_of_its_own():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    body = js[js.index("const ECO_GH"):js.index("function route()")]
    assert "api(" not in body and "fetch(" not in body
    assert 'location.hash === "#/ecosystem"' in js


def test_nav_entry_next_to_path():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    nav = re.findall(r'<a class="nav-audit[^"]*" href="(#/[a-z]+)"', html)
    assert nav[nav.index("#/path") + 1] == "#/ecosystem"
    assert 'href="#/ecosystem" data-i18n="eco_title"' in html  # and in the footer


def test_snapshot_carries_the_page(tmp_path):
    S.build(tmp_path / "s", "mock")
    out = tmp_path / "s"
    assert "function renderEcosystem()" in (out / "app.js").read_text(encoding="utf-8")
    assert 'href="#/ecosystem"' in (out / "index.html").read_text(encoding="utf-8")
    assert "eco_title" in (out / "i18n.js").read_text(encoding="utf-8")
