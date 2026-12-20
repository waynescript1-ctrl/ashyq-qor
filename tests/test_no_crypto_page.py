"""#/no-crypto ("A fund does not need to understand crypto") in kk / ru / en, and tenge next to the ZEC amounts of
a fund page from the dated rate file (docs/runs/zec-kzt.rate.json), labelled approximate with its date."""

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from test_security_web import BAD, NODE, ROOT, WEB, _campaign

from api.backend import Settings
from api.main import create_app
from core.chain_mock import MockChain
from tools import paidreport as P

RATE = P.dated_kzt_rate()
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def _render(tmp_path, hash_, payload, lang="en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def test_the_rate_file_has_a_rate_a_date_and_a_source():
    assert RATE is not None and RATE["kzt_per_zec"] > 0
    assert RATE["date"] == "2026-12-20" and "CoinGecko" in RATE["source"]


def test_meta_serves_the_dated_rate(tmp_path):
    app = create_app(Settings(chain="mock", db_path=str(tmp_path / "m.sqlite")), run_sync_loop=False, chain=MockChain())
    with TestClient(app) as c:
        m = c.get("/api/meta").json()
    app.state.backend.store.close()
    assert m["kzt_rate"] == RATE and m["zec_kzt"] is None  # the operator's ZEC_KZT stays separate


@needs_node
@pytest.mark.parametrize("lang, title, no", [("en", "A fund does not need to understand crypto", "“No”"),
                                             ("ru", "Фонду не нужно разбираться в криптовалюте", "«Нет»"),
                                             ("kk", "Қорға криптовалютаны түсіну міндетті емес", "«Жоқ»")])
def test_page_in_three_languages(tmp_path, lang, title, no):
    page = _render(tmp_path, "#/no-crypto", {"/api/meta": {"network": "testnet", "kzt_rate": RATE}}, lang)
    assert title in page and no in page and "Zodl" in page
    assert "2026-12-20" in page and "313" in page and "CoinGecko" in page  # approximate, with its date and source
    assert 'href="#/start"' in page and 'href="#/mine"' in page


@needs_node
def test_page_without_a_rate_says_so_and_escapes_a_hostile_source(tmp_path):
    page = _render(tmp_path, "#/no-crypto", {"/api/meta": {"network": "testnet"}})
    assert "No dated ZEC-to-tenge rate" in page and "₸ (" not in page
    evil = {"kzt_per_zec": 300000, "date": "2026-12-20", "source": '<img src=x onerror="alert(1)">'}
    page = _render(tmp_path, "#/no-crypto", {"/api/meta": {"network": "testnet", "kzt_rate": evil}})
    for bad in BAD:
        assert bad not in page
    page = _render(tmp_path, "#/no-crypto", {"/api/meta": {"network": "testnet", "kzt_rate": dict(evil, date="soon")}})
    assert "No dated ZEC-to-tenge rate" in page  # a rate without a day is not used


@needs_node
def test_fund_page_shows_tenge_next_to_zec_with_the_date(tmp_path):
    data = _campaign()
    data["campaign"]["goal_zat"] = 200_000_000
    page = _render(tmp_path, "#/c/evil-camp", {"/api/meta": {"network": "testnet", "kzt_rate": RATE},
                                               "/api/campaigns/evil-camp": data})
    assert "≈ 626" in page  # the goal, 2 ZEC at 313 296 ₸, to the nearest 100
    assert "rate of 2026-12-20" in page and "testnet" in page and 'href="#/no-crypto"' in page
    for bad in BAD:
        assert bad not in page
    bare = _render(tmp_path, "#/c/evil-camp", {"/api/meta": {"network": "testnet"}, "/api/campaigns/evil-camp": data})
    assert "₸" not in bare  # no rate, no tenge
