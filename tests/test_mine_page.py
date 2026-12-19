"""#/mine, "My donation": a donor checks their own donations, votes and the proportional share of each later spend
in this browser, from the public ledgers the page loaded before anything was typed (web/mine.js, web/app.js
renderMine). The code and the txid never reach a request, the URL, the history or storage; hostile strings stay
text; kk / ru / en; the static snapshot works the same."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
CODE = "2SPNWA85"  # demo chain: one donation before the P1 spend, votes on P1, P2 (unmined) and P3
EVIL = "<img src=x onerror=window.__x=1><svg onload=window.__x=1> onmouseover='window.__x=1'"


@lru_cache(maxsize=1)
def _mock_json() -> str:
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False)) as c:
        return json.dumps([c.get(f"/api/campaigns/{x['campaign']['slug']}").json() for x in c.get("/api/campaigns").json()])


def mock() -> list[dict]:
    return json.loads(_mock_json())


def compute(tmp_path: Path, calls: list[list], camps=None) -> list[dict]:
    """Run AQMine.compute(code, txid, camps) in node for each [code, txid]."""
    f = tmp_path / "in.json"
    f.write_text(json.dumps({"camps": camps if camps is not None else mock(), "calls": calls}), encoding="utf-8")
    js = ("global.window = global; require(process.argv[1]); const d = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));"
          "process.stdout.write(JSON.stringify(d.calls.map(([c, t]) => window.AQMine.compute(c, t, d.camps))));")
    out = subprocess.run([NODE, "-e", js, str(WEB / "mine.js"), str(f)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _pool_share(camp: dict, code: str) -> float:
    """Independent re-computation of the estimate for a campaign with spends after the code's coins."""
    rows = [(r["block_height"], 0, r) for r in camp["in"] if r["confirmations"] > 0]
    rows += [(r["block_height"], 1, r) for r in camp["out"] if r["confirmations"] > 0]
    pool = mine = 0.0
    shares = []
    for _, d, r in sorted(rows, key=lambda x: (x[0], x[1])):
        if d == 0:
            pool += r["amount_zat"]
            mine += r["amount_zat"] if r["donor_code"] == code else 0
        else:
            take = mine * min(1, r["amount_zat"] / pool) if pool else 0.0
            pool = max(0.0, pool - r["amount_zat"])
            mine -= take
            if r["kind"] == "spend":
                shares.append(round(take))
    return shares, round(mine)


# ---------------------------------------------------------------- the computation (web/mine.js)

@needs_node
def test_donor_sees_donations_votes_and_a_proportional_share(tmp_path):
    (r,) = compute(tmp_path, [[CODE, ""]])
    assert r["error"] == "" and [c["campaign"]["slug"] for c in r["camps"]] == ["baspana-almaty"]
    c = r["camps"][0]
    assert [(g["amount_zat"], g["block"]) for g in c["gifts"]] == [(35_000_000, 3150018)]
    assert sorted((v["proposal"]["id"], v["status"]) for v in c["votes"]) == [(1, "counted"), (2, "pending"), (3, "counted")]
    assert (r["totals"]["votes"], r["totals"]["counted"]) == (3, 2)
    shares, left = _pool_share(next(x for x in mock() if x["campaign"]["slug"] == "baspana-almaty"), CODE)
    spend = c["money"]["spends"]
    assert [s["share_zat"] for s in spend] == shares and len(spend) == 1
    assert spend[0]["txid"].startswith("531f7291") and spend[0]["proposal"] == 1 and spend[0]["amount_zat"] == 90_000_000
    assert 8 < spend[0]["pct"] < 9  # 35.01 of ~397.4 ZEC in the fund at that block
    assert c["money"]["left_zat"] == left


@needs_node
def test_estimate_never_gives_away_more_than_was_put_in(tmp_path):
    codes = sorted({r["donor_code"] for c in mock() for r in c["in"] if r["donor_code"]})
    for r in compute(tmp_path, [[code, ""] for code in codes]):
        for c in r["camps"]:
            m = c["money"]
            assert abs(m["spent_zat"] + m["fees_zat"] + m["left_zat"] - m["put_zat"]) <= 2 + len(m["spends"]), (r["code"], m)
            assert all(0 <= s["share_zat"] <= s["amount_zat"] for s in m["spends"])


@needs_node
def test_spends_before_the_first_donation_are_not_attributed(tmp_path):
    # A7F5EHNG gave to auyl-mektep at 3150025 (spend at 3150080: attributed) and only voted on baspana-almaty
    (r,) = compute(tmp_path, [["A7F5EHNG", ""]])
    by = {c["campaign"]["slug"]: c for c in r["camps"]}
    assert set(by) == {"auyl-mektep", "baspana-almaty"}
    assert len(by["auyl-mektep"]["money"]["spends"]) == 1 and not by["baspana-almaty"]["gifts"]
    assert by["baspana-almaty"]["votes"][0]["status"] != "counted"
    # T6J0V2QP gave at 3150066; the hospital spend at 3150110 comes after, so it has a share
    (r,) = compute(tmp_path, [["T6J0V2QP", ""]])
    assert r["camps"][0]["money"]["spends"][0]["share_zat"] > 0


@needs_node
def test_txid_alone_finds_the_code_and_a_foreign_txid_is_refused(tmp_path):
    camp = next(x for x in mock() if x["campaign"]["slug"] == "baspana-almaty")
    mine = next(r["txid"] for r in camp["in"] if r["donor_code"] == CODE and r["kind"] == "donation")
    other = next(r["txid"] for r in camp["in"] if r["donor_code"] == "7KQ2M9XD")
    nocode = next(r["txid"] for r in camp["in"] if r["donor_code"] is None)
    a, b, c, d, e, f, g = compute(tmp_path, [["", mine], [CODE, mine.upper()], [CODE, other], ["", "ab" * 32], ["", "xyz"],
                                             ["", nocode], ["ZZZZZZZZ", ""]])
    assert a["code"] == CODE and a["camps"] and b["error"] == ""
    assert c["error"] == "txid_not_yours" and d["error"] == "txid_unknown" and e["error"] == "bad_txid"
    assert f["error"] == "txid_no_code" and g["error"] == "not_found"


@needs_node
def test_memos_that_name_the_code_are_listed_with_reveals(tmp_path):
    camps = mock()
    camp = camps[0]
    camp["in"].append({"txid": "cd" * 32, "direction": "in", "amount_zat": 10000, "kind": "other", "donor_code": None,
                       "memo_raw": f"AQ1|{camp['campaign']['slug']}|BREVEAL|P2|{CODE}|yes|s4lt|3.KEYKEYKEYKEYKEYK",
                       "note": "", "block_height": 3150100, "confirmations": 5})
    (r,) = compute(tmp_path, [[CODE, ""]], camps)
    other = r["camps"][0]["other"]
    assert [(o["tag"], o["txid"]) for o in other] == [("BREVEAL", "cd" * 32)]


# ---------------------------------------------------------------- the page (node render)

def test_seal_on_the_page_is_the_sealed_manifest():
    man = json.loads((ROOT / "docs" / "seals" / "2026-Q4" / "manifest.json").read_text(encoding="utf-8"))
    js = (WEB / "app.js").read_text(encoding="utf-8")
    block = js[js.index("const MINE_SEAL"):js.index("async function loadMine")]
    for v in (man["period"], man["root"], man["txid"], str(man["block"]), f"leaves: {man['leaves']}"):
        assert v in block, v


def test_mine_code_makes_no_request_of_its_own():
    src = (WEB / "mine.js").read_text(encoding="utf-8")
    for bad in ("fetch", "XMLHttpRequest", "sendBeacon", "WebSocket", "localStorage", "sessionStorage", "location", "cookie"):
        assert bad not in src, bad
    js = (WEB / "app.js").read_text(encoding="utf-8")
    body = js[js.index("async function loadMine()"):js.index("// ------------------------------------------------------------ #/path")]
    assert body.count("api(") == 2 and "postJson" not in body and "fetch(" not in body and "location.hash =" not in body


def test_nav_puts_mine_after_found_and_loads_the_script():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert html.index('href="#/findings"') < html.index('href="#/mine"') < html.index('href="#/path"')
    assert '<script defer src="mine.js"></script>' in html and html.index("mine.js") < html.index("app.js")


def _render(tmp_path: Path, payload: dict, hash_: str, lang: str = "en") -> str:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_, lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return "\n".join(json.loads(out.stdout)["html"])


def _payload() -> dict:
    camps = mock()
    p = {"/api/meta": {"network": "testnet", "explorer_tx": "https://testnet.cipherscan.app/tx/{txid}"}, "/api/campaigns": [{"campaign": c["campaign"]} for c in camps]}
    for c in camps:
        p[f"/api/campaigns/{c['campaign']['slug']}"] = c
    return p


@needs_node
@pytest.mark.parametrize("lang,h1,priv", [("en", "My donation", "Stays on this device"),
                                          ("ru", "Мой донат", "Остаётся на этом устройстве"),
                                          ("kk", "Менің садақам", "Осы құрылғыда қалады")])
def test_page_in_three_languages(tmp_path, lang, h1, priv):
    page = _render(tmp_path, _payload(), "#/mine", lang)
    assert f'<h1 class="camp-title">{h1}</h1>' in page and priv in page
    assert '<label for="mn-code">' in page and '<label for="mn-txid">' in page and 'aria-live="polite"' in page
    assert 'title="85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d"' in page
    assert 'href="https://testnet.cipherscan.app/tx/85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d"' in page
    if lang != "en":
        for english in ("My donation", "Stays on this device", "Check here", "last sealed period"):
            assert english not in page, english


@needs_node
def test_campaign_page_links_to_mine(tmp_path):
    page = _render(tmp_path, _payload(), "#/c/baspana-almaty")
    assert '<a href="#/mine">My donation</a>' in page


# ---------------------------------------------------------------- the real page in Chromium

RECORDER = """(() => {
  const log = (window.__sent = []);
  const f = window.fetch;
  window.fetch = function (input, opts) { log.push(["fetch", String(input && input.url || input), String(opts && opts.body || "")]); return f.apply(this, arguments); };
  const o = XMLHttpRequest.prototype.open, s = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, u) { this.__u = String(u); return o.apply(this, arguments); };
  XMLHttpRequest.prototype.send = function (b) { log.push(["xhr", this.__u, String(b || "")]); return s.apply(this, arguments); };
  if (navigator.sendBeacon) { const sb = navigator.sendBeacon.bind(navigator); navigator.sendBeacon = (u, b) => { log.push(["beacon", String(u), String(b || "")]); return sb(u, b); }; }
  const W = window.WebSocket; window.WebSocket = function (u) { log.push(["ws", String(u), ""]); return new W(u); };
})();"""


@pytest.fixture(scope="module")
def site():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from tools.shots import DemoServer

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, DemoServer(Path(d) / "m.sqlite") as srv:
        try:
            with sync_playwright() as p:
                b = p.chromium.launch()
                yield srv, b
                b.close()
        except Exception as e:  # no browser binary
            if "Executable" in str(e) or "install" in str(e):
                pytest.skip("Chromium for Playwright is not installed")
            raise


def _page(b, width=390, lang="en"):
    ctx = b.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    ctx.add_init_script(f"localStorage.setItem('aq-lang', {lang!r});" + RECORDER)
    pg = ctx.new_page()
    reqs: list[tuple[str, str]] = []
    pg.on("request", lambda r: reqs.append((r.url, r.post_data or "")))
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    return ctx, pg, reqs, errs


def test_code_and_txid_never_leave_the_browser(site):
    srv, b = site
    camp = next(x for x in mock() if x["campaign"]["slug"] == "baspana-almaty")
    txid = next(r["txid"] for r in camp["in"] if r["donor_code"] == CODE and r["kind"] == "donation")
    ctx, pg, reqs, errs = _page(b)
    pg.goto(srv.url + "#/mine")
    pg.wait_for_selector(".mn-seal")
    pg.wait_for_load_state("networkidle")
    before = len(reqs)
    pg.fill("#mn-code", CODE.lower())
    pg.fill("#mn-txid", txid)
    pg.click("#mine-form button:not(.ghost)")
    pg.wait_for_selector("#mn-res-h")
    pg.wait_for_timeout(500)
    assert "0.35" in pg.inner_text("#mn-out") and pg.evaluate("document.activeElement.id") == "mn-res-h"
    assert len(reqs) == before, reqs[before:]  # the check itself asked for nothing
    sent = pg.evaluate("window.__sent")
    assert sent and all(kind == "fetch" for kind, _, _ in sent)
    for url, body in reqs + [(u, bd) for _, u, bd in sent]:
        for secret in (CODE, CODE.lower(), txid, txid[:16]):
            assert secret not in url and secret not in body, (url, secret)
    where = pg.evaluate("[location.href, document.cookie, JSON.stringify(localStorage), JSON.stringify(sessionStorage), String(history.length)]")
    assert not any(CODE in w or txid in w for w in where), where
    pg.click("[data-mine-clear]")
    assert pg.input_value("#mn-code") == "" and pg.input_value("#mn-txid") == "" and CODE not in pg.inner_text("main")
    assert not errs
    ctx.close()


def test_check_works_offline_after_load(site):
    srv, b = site
    ctx, pg, reqs, errs = _page(b, width=1280)
    pg.goto(srv.url + "#/mine")
    pg.wait_for_selector(".mn-seal")
    pg.wait_for_load_state("networkidle")
    ctx.set_offline(True)
    pg.fill("#mn-code", "T6J0-V2QP")
    pg.press("#mn-code", "Enter")
    pg.wait_for_selector("#mn-res-h")
    text = pg.inner_text("#mn-out")
    assert "T6J0V2QP" in text and "My share (estimate)" in text and "Estimate." in text
    pg.fill("#mn-code", "ZZZZZZZZ")
    pg.press("#mn-code", "Enter")
    assert "No donation or vote with this code" in pg.inner_text("#mn-out")
    pg.fill("#mn-code", "ABCD-EFGH-JKMN-PQRS")  # a vote-key seed is refused and wiped
    pg.press("#mn-code", "Enter")
    assert pg.input_value("#mn-code") == ""
    assert not errs
    ctx.close()


def test_phone_layout_has_no_sideways_scroll_and_labels(site):
    srv, b = site
    for lang in ("kk", "ru", "en"):
        ctx, pg, _, errs = _page(b, lang=lang)
        pg.goto(srv.url + "#/mine")
        pg.wait_for_selector(".mn-seal")
        pg.fill("#mn-code", CODE)
        pg.press("#mn-code", "Enter")
        pg.wait_for_selector("#mn-res-h")
        assert pg.evaluate("document.documentElement.scrollWidth") <= 390, lang
        assert pg.evaluate("[...document.querySelectorAll('#mine-form input')].every((i) => i.labels.length === 1)")
        assert pg.evaluate("document.documentElement.lang") == lang and not errs
        ctx.close()


def _evil_ledger() -> dict:
    slug = "evil-camp"
    row = {"txid": "ab" * 32, "campaign_slug": slug, "direction": "in", "amount_zat": 100_000_000, "kind": "donation",
           "memo_raw": f"AQ1|{slug}|AAAABBBB|{EVIL}", "donor_code": "AAAABBBB", "note": EVIL, "block_height": 10,
           "confirmations": 3, "seen_at": EVIL}
    other = dict(row, txid=EVIL, kind=EVIL, donor_code=None, memo_raw=f"AQ1|{slug}|{EVIL}|AAAABBBB", block_height=EVIL)
    reveal = dict(row, txid="ef" * 32, kind="other", donor_code=None, memo_raw=f"AQ1|{slug}|BREVEAL|P1|AAAABBBB|x")
    out = {"txid": "cd" * 32, "campaign_slug": slug, "direction": "out", "amount_zat": 50_000_000, "kind": "spend",
           "memo_raw": f"AQ1|{slug}|OUT|P1|{EVIL}", "donor_code": None, "note": EVIL, "block_height": 11, "confirmations": 2}
    prop = {"proposal": {"id": 1, "title_en": EVIL, "title_kk": EVIL, "title_ru": EVIL},
            "votes": [{"txid": EVIL, "donor_code": "AAAABBBB", "choice": EVIL, "level": EVIL, "status": EVIL,
                       "weight_zat": EVIL, "block_height": EVIL}]}
    camp = {"slug": slug, "title_en": EVIL, "title_kk": EVIL, "title_ru": EVIL, "goal_zat": 1}
    return {"campaign": camp, "in": [row, other, reveal], "out": [out], "proposals": [prop]}


def test_hostile_ledger_strings_stay_text(site):
    srv, b = site
    ctx, pg, _, errs = _page(b, width=1280)
    camp = _evil_ledger()
    pg.route("**/api/campaigns", lambda r: r.fulfill(json=[{"campaign": camp["campaign"]}]))
    pg.route("**/api/campaigns/evil-camp", lambda r: r.fulfill(json=camp))
    pg.goto(srv.url + "#/mine")
    pg.wait_for_selector(".mn-seal")
    pg.fill("#mn-code", "AAAABBBB")
    pg.press("#mn-code", "Enter")
    pg.wait_for_selector("#mn-res-h")
    pg.wait_for_timeout(300)
    out = pg.inner_text("#mn-out")
    assert "<img src=x" in out and "BREVEAL" in out and "a reveal" in out
    assert pg.evaluate("window.__x") is None
    assert pg.evaluate("document.querySelectorAll('#mn-out img, #mn-out svg, #mn-out [onerror], #mn-out [onload], #mn-out [onmouseover]').length") == 0
    assert not errs
    ctx.close()


def test_static_snapshot_runs_the_same_check(site, tmp_path):
    from tools import snapshot as S

    _, b = site
    S.build(tmp_path / "s", "mock")
    assert (tmp_path / "s" / "mine.js").is_file()
    ctx, pg, reqs, errs = _page(b, width=1280)
    pg.goto((tmp_path / "s" / "index.html").as_uri() + "#/mine")
    pg.wait_for_selector(".mn-seal")
    pg.fill("#mn-code", CODE)
    pg.press("#mn-code", "Enter")
    pg.wait_for_selector("#mn-res-h")
    assert "0.35" in pg.inner_text("#mn-out")
    assert not any(CODE in u or CODE in d for u, d in reqs) and not errs
    ctx.close()
