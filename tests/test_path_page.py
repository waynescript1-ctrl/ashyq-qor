"""#/path: one donation through the five tools. The static snapshot freezes python -m tools path --json
(tools/snapshot.py path_page); the page (web/app.js renderPath) shows it as a timeline in kk / ru / en, escapes
hostile strings, links only well-formed txids, repository files and repositories, and keeps private codes short."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest

from tests.test_security_web import BAD
from tools import path as P
from tools import snapshot as S
from tools.paidreport import load_public

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
EVIL = "<img src=x onerror=alert(1)><svg onload=alert(1)> onmouseover='alert(1)' onmouseover=\"alert(1)\""
SALE = "5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a"
SALE2 = "1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620"
SALE3 = "c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4"
SALE4 = "7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682"


@lru_cache(maxsize=1)
def _frozen() -> str:
    return json.dumps(S.path_page(load_public()), ensure_ascii=False)


def page_data() -> dict:
    return json.loads(_frozen())


def _render(tmp_path: Path, payload: dict, lang: str = "en", hash_: str = "#/path") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def test_frozen_path_is_the_command_output():
    d = page_data()
    steps = P.run("en")
    assert [s["status"] for s in d["steps"]] == [s.status for s in steps]
    assert [s["key"] for s in d["steps"]] == ["link", "wallet", "name", "fund", "seal"]
    assert d["steps"][1]["status"] == d["steps"][2]["status"] == "SEPARATE"
    assert d["steps"][1]["repo"] == "waynescript1-ctrl/unstoppable-kazakhstan"
    assert d["steps"][2]["repo"] == "waynescript1-ctrl/zingo-zns-profile"
    assert (d["passed"], d["failed"], d["sep"]) == (P.summary(steps)["passed"], 0, 2) and d["ok"]


def test_evidence_resolves_full_txids_blocks_and_files():
    fund = page_data()["steps"][3]
    txids = [t for line in fund["lines"] for t in line["txids"]]
    assert P.DONATION_TXID in txids and P.REPORT_TXID in txids
    assert all(len(t) == 64 for t in txids)
    assert 4762190 in [b for line in fund["lines"] for b in line["blocks"]]
    seal = page_data()["steps"][4]
    assert P.SEAL_TXID in seal["lines"][0]["txids"] and 4762217 in seal["lines"][0]["blocks"]
    files = {f for s in page_data()["steps"] for line in s["lines"] for f in line["files"]}
    assert "docs/runs/live-round.audit.json" in files
    assert all((ROOT / f).exists() for f in files), files


def test_private_codes_are_cut():
    s = _frozen()
    assert P.DONOR_CODE not in s and P.REPORT_NONCE not in s
    assert P.DONOR_CODE[:4] + "····" in s


def test_first_sale_comes_from_the_books():
    sale = page_data()["first_sale"]
    assert sale["txid"] == SALE and sale["block"] == 3693463 and sale["delivered_s"] == 15
    assert sale["ai_cost_cents"] == 0.4466 and sale["network"] == "main"
    assert S.path_page({"orders": []})["first_sale"] is None


def test_all_mainnet_sales_come_from_the_books():
    sales = page_data()["mainnet_sales"]
    assert [x["txid"] for x in sales] == [SALE, SALE2, SALE3, SALE4]
    second = sales[1]
    assert second["block"] == 3696446 and second["network"] == "main" and second["received_zat"] == 100_000
    assert second["ai_cost_cents"] == 0 and second["source"] == "template" and second["status"] == "delivered"
    assert second["paid_at"].startswith("2026-12-20") and second["delivered_s"] is None
    third, fourth = sales[2], sales[3]
    assert (third["block"], third["delivered_s"], third["ai_cost_cents"], third["source"]) == (3697228, 53, 0.4852, "model")
    assert (fourth["block"], fourth["delivered_s"], fourth["ai_cost_cents"], fourth["source"]) == (3697231, 44, 0.2887, "model")
    # a sale the books do not record is not shown; nothing else of the book (codes, campaigns) is copied
    only_first = {"orders": [o for o in load_public()["orders"] if o["network"] != "main" or SALE in o["txids"]]}
    assert [x["txid"] for x in S.mainnet_sales(only_first)] == [SALE]
    assert S.mainnet_sales({"orders": [{"network": "test", "txids": [SALE2]}, "junk"]}) == []
    keys = {k for x in sales for k in x}
    assert keys == {"txid", "block", "delivered_s", "network", "received_zat", "ai_cost_cents", "paid_at", "source",
                    "status"}


def test_evidence_line_parsing():
    tx = "ab" * 32
    line = S._evidence_line(f"PASS vote {tx[:16]}... block 12 in docs/runs/x.json: ok", [tx, "cd" * 32])
    assert line == {"status": "PASS", "text": f"vote {tx[:16]}... block 12 in docs/runs/x.json: ok", "txids": [tx],
                    "blocks": [12], "files": ["docs/runs/x.json"]}
    amb = S._evidence_line(f"tx {'ab' * 8}...", ["ab" * 32, "ab" * 8 + "cd" * 24])
    assert amb["txids"] == [] and amb["status"] == ""


@needs_node
def test_path_page_in_english(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/path": page_data()})
    assert "The path of one donation" in page and "One donation to a village school" in page
    assert "Accountable privacy" in page and "Mainnet sales" in page and "has sold 4 reports for real ZEC" in page
    assert f'href="https://cipherscan.app/tx/{SALE}"' in page and "block 3693463" in page
    assert f'href="https://cipherscan.app/tx/{SALE2}"' in page and "block 3696446" in page
    assert "the second sale: Overpay was down all day" in page and "AI cost 0 US cents" in page
    assert "delivered 15 s after payment" in page and "0.4466" in page and 'href="#/books"' in page
    assert f'href="https://testnet.cipherscan.app/tx/{P.DONATION_TXID}"' in page
    assert f'href="https://testnet.cipherscan.app/tx/{P.SEAL_TXID}"' in page
    assert 'href="https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/runs/live-round.audit.json"' in page
    assert 'href="https://github.com/waynescript1-ctrl/unstoppable-kazakhstan"' in page
    assert 'href="https://github.com/waynescript1-ctrl/zingo-zns-profile"' in page
    assert page.count("SEPARATE SUBMISSION") == 2 and page.count("not run here") == 2
    assert '<ol class="pt-line">' in page and page.count('class="pt-step') == 5
    assert page.count("<h3 id=\"pt-s") == 5 and "python -m tools path" in page
    assert P.DONOR_CODE not in page and P.REPORT_NONCE not in page


@needs_node
@pytest.mark.parametrize("lang,title,sep", [("kk", "Бір қайырмалдықтың жолы", "БӨЛЕК ӨТІНІМ"),
                                            ("ru", "Путь одного пожертвования", "ОТДЕЛЬНАЯ ЗАЯВКА")])
def test_path_page_speaks_kazakh_and_russian(tmp_path, lang, title, sep):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/path": page_data()}, lang)
    assert title in page and page.count(sep) == 2
    for english in ("The path of one donation", "Mainnet sales", "the second sale", "What it proves", "Check it yourself",
                    "SEPARATE SUBMISSION", "Five steps"):
        assert english not in page, english


@needs_node
def test_path_page_escapes_hostile_strings(tmp_path):
    d = copy.deepcopy(page_data())
    d["steps"][0]["lines"] = [{"status": EVIL, "text": EVIL, "txids": [EVIL, 'x" onmouseover="alert(1)'],
                               "blocks": [EVIL], "files": [EVIL, "docs/../../etc/passwd", "javascript:alert(1)"]}]
    d["steps"][0]["key"] = EVIL
    d["steps"][0]["title"] = EVIL
    d["steps"][0]["status"] = EVIL
    d["steps"][1]["repo"] = 'evil"/><script>alert(1)</script>'
    d["passed"] = EVIL
    d["first_sale"] = {"txid": EVIL, "block": EVIL, "delivered_s": EVIL, "ai_cost_cents": EVIL}
    d["explorer_tx"] = {"test": "javascript:alert(1)//{txid}", "main": 'https://a.example/"><svg onload=alert(1)>{txid}'}
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/path": d})
    assert "&lt;img src=x" in page and '<ol class="pt-line">' in page
    for bad in BAD + ("<svg onload", "<img", 'onmouseover="alert', "<script>", 'href="javascript:'):
        assert bad not in page, bad
    assert "<code>javascript:alert(1)</code>" in page  # shown as text, never as a link
    assert "etc/passwd\"" not in page and 'href="https://github.com/evil' not in page
    d = copy.deepcopy(page_data())
    d["repo_url"] = "javascript:alert(1)"
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/path": d})
    assert "javascript:" not in page and "/blob/main/" not in page and "<code>docs/runs/live-round.audit.json</code>" in page


@needs_node
def test_path_page_without_data_says_so(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}})
    assert "python -m tools path" in page and "pt-line" not in page and "static copy" in page


@needs_node
def test_home_page_links_to_the_path(tmp_path):
    page = _render(tmp_path, {"/api/meta": {"network": "testnet"}, "/api/campaigns": []}, hash_="#/")
    assert '<a class="pt-home" href="#/path">' in page and "The path of one donation" in page


def test_page_makes_no_network_call_of_its_own():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    body = js[js.index("async function renderPath()"):js.index("function route()")]
    assert body.count("api(") == 1 and 'api("/api/path")' in body and "fetch(" not in body


def test_snapshot_carries_the_path(tmp_path):
    data = S.build(tmp_path / "s", "mock")
    frozen = data[S.PATH_KEY]
    assert frozen["status"] == 200 and json.loads(frozen["body"])["steps"][4]["key"] == "seal"
    assert '"/api/path"' in (tmp_path / "s" / "snapshot-data.js").read_text(encoding="utf-8")
