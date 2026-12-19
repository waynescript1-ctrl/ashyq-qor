"""The installable page (docs/DEVICES.md): web/manifest.webmanifest, the icons, web/sw.js and web/pwa.js.
Static checks, the server's headers, the static snapshot, and in headless Chromium: the worker registers,
the front page reloads offline from its cache with the "offline copy" line, and #/mine sends and stores nothing."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
MANIFEST = json.loads((WEB / "manifest.webmanifest").read_text(encoding="utf-8"))
SW = (WEB / "sw.js").read_text(encoding="utf-8")
INDEX = (WEB / "index.html").read_text(encoding="utf-8")
CODE = "2SPNWA85"  # demo chain donor code (tests/test_mine_page.py)


def _png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def _css_var(name: str) -> str:
    return re.search(rf"{re.escape(name)}:\s*(#[0-9A-Fa-f]{{6}})", (WEB / "style.css").read_text(encoding="utf-8")).group(1)


def test_manifest_has_what_install_needs():
    m = MANIFEST
    for key in ("name", "short_name", "start_url", "scope", "display", "icons", "theme_color", "background_color", "id"):
        assert m.get(key), key
    assert m["display"] == "standalone"
    # relative: the same file works at the server's root and in a snapshot folder on any static host
    assert m["start_url"] == "./" and m["scope"] == "./"
    assert len(m["short_name"]) <= 12
    # the page's own colours: the dark room of web/style.css, the same as <meta name="theme-color">
    assert m["theme_color"].lower() == m["background_color"].lower() == _css_var("--night").lower()
    assert f'name="theme-color" content="{m["theme_color"]}"' in INDEX


def test_icons_exist_with_the_stated_sizes():
    seen = set()
    for icon in MANIFEST["icons"]:
        f = WEB / icon["src"]
        assert f.is_file(), icon["src"]
        if icon["type"] == "image/png":
            w, h = map(int, icon["sizes"].split("x"))
            assert _png_size(f) == (w, h), icon
            seen.add((w, icon["purpose"]))
    assert {(192, "any"), (512, "any"), (512, "maskable")} <= seen
    assert _png_size(WEB / "apple-touch-icon.png") == (180, 180)


def test_page_links_manifest_icons_and_ios_tags():
    for tag in ('<link rel="manifest" href="manifest.webmanifest">', '<link rel="apple-touch-icon" href="apple-touch-icon.png">',
                '<meta name="apple-mobile-web-app-capable" content="yes">', 'name="apple-mobile-web-app-title"',
                'name="apple-mobile-web-app-status-bar-style"', '<script defer src="pwa.js"></script>',
                'id="offline-banner" role="status"', 'id="install-bar"'):
        assert tag in INDEX, tag


def test_every_shell_file_of_the_worker_exists():
    core = re.search(r"const CORE = \[(.*?)\];", SW, re.S).group(1)
    files = re.findall(r'"([^"]+)"', core)
    assert "./" in files and "index.html" in files and "pwa.js" in files and "manifest.webmanifest" in files
    for f in files:
        if f != "./":
            assert (WEB / f).is_file(), f
    # every script and stylesheet the page loads is in the shell, so the page opens offline
    for src in re.findall(r'(?:src|href)="([\w./-]+\.(?:js|css))"', INDEX):
        assert src in files, src


def test_worker_keeps_only_public_reads():
    """The allow-list: public GET reads only. Lookups, receipts, QR pictures, paid-report quotes and the ask box
    are not in it, and writes are never handled."""
    assert 'if (req.method !== "GET") return;' in SW
    allowed = re.search(r"const PUBLIC_API = \[(.*?)\];", SW, re.S).group(1)
    for word in ("lookup", "receipt", "qr", "quote", "status", "simulate", "ask", "voting", "sandbox", "export"):
        assert word not in allowed, word
    assert re.search(r'PUBLIC_PARAMS = new Set\(\["lang", "campaign", "month"\]\)', SW)
    assert "clients.claim" not in SW.split("*/", 1)[1].replace("no clients.claim()", "")


def test_i18n_has_the_install_and_offline_lines():
    from tools.i18n_check import parse_web_i18n

    t = parse_web_i18n((WEB / "i18n.js").read_text(encoding="utf-8"))
    for lang in ("kk", "ru", "en"):
        for key in ("install_prompt", "install_go", "install_ios", "install_off", "offline_copy"):
            assert t[lang].get(key), (lang, key)
        assert "{time}" in t[lang]["offline_copy"]
    assert "Add to Home Screen" in t["en"]["install_ios"] and "Share" in t["en"]["install_ios"]


def test_server_serves_manifest_and_worker_with_the_right_headers():
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False)) as c:
        r = c.get("/manifest.webmanifest")
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
        assert r.json()["name"] == MANIFEST["name"]
        r = c.get("/sw.js")
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
        csp = r.headers["content-security-policy"]
        assert "worker-src 'self'" in csp and "manifest-src 'self'" in csp
        assert r.headers["cache-control"] == "no-cache"  # a new worker is picked up on the next visit
        for f in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png", "pwa.js"):
            assert c.get("/" + f).status_code == 200, f


def test_snapshot_carries_manifest_worker_and_icons(tmp_path):
    from tools import snapshot as S

    out = tmp_path / "s"
    S.build(out, "mock")
    for f in S.PWA_FILES:
        assert (out / f).is_file(), f
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '<link rel="manifest" href="manifest.webmanifest">' in html and 'src="pwa.js"' in html
    assert json.loads((out / "manifest.webmanifest").read_text(encoding="utf-8"))["start_url"] == "./"
    sw = (out / "sw.js").read_text(encoding="utf-8")
    assert '"snapshot-data.js"' in sw and '"snapshot-shim.js"' in sw  # the frozen data opens offline too


# ---------------------------------------------------------------- headless Chromium

@pytest.fixture(scope="module")
def site():
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright

    from tools.shots import DemoServer

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, DemoServer(Path(d) / "p.sqlite") as srv:
        try:
            with sync_playwright() as p:
                b = p.chromium.launch()
                yield srv, b
                b.close()
        except Exception as e:  # no browser binary
            if "Executable" in str(e) or "install" in str(e):
                pytest.skip("Chromium for Playwright is not installed")
            raise


def _ctx(b, lang="en"):
    ctx = b.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    ctx.add_init_script(f"localStorage.setItem('aq-lang', {lang!r})")
    return ctx


def _controlled(pg, url):
    """First visit installs the worker; the next load runs under it."""
    pg.goto(url)
    pg.wait_for_selector(".camps, .camp, main h1", timeout=20000)
    scope = pg.evaluate("navigator.serviceWorker.ready.then((r) => r.scope)")
    pg.reload()
    pg.wait_for_function("navigator.serviceWorker.controller !== null")
    pg.wait_for_load_state("networkidle")
    return scope


def test_worker_registers_and_the_front_page_reloads_offline(site):
    srv, b = site
    ctx = _ctx(b)
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    assert _controlled(pg, srv.url) == srv.url
    online = pg.inner_text("main")
    assert pg.is_hidden("#offline-banner")
    ctx.set_offline(True)
    pg.reload()
    pg.wait_for_selector("#offline-banner:not([hidden])", timeout=15000)
    banner = pg.inner_text("#offline-banner")
    assert banner.startswith("Offline copy, as of ") and "?" not in banner.split(":")[0], banner
    offline = pg.inner_text("main")
    assert offline.strip() and offline.split("\n")[0] == online.split("\n")[0]
    for lang, word in (("ru", "Офлайн-копия"), ("kk", "Желісіз көшірме")):
        pg.evaluate(f"document.querySelector('[data-lang={lang}]').click()")  # the phone layout folds the switch
        assert pg.inner_text("#offline-banner").startswith(word)
    ctx.set_offline(False)
    pg.reload()
    pg.wait_for_load_state("networkidle")
    assert pg.is_hidden("#offline-banner")  # a fresh answer clears the line
    assert not errs, errs
    ctx.close()


def test_mine_code_is_never_sent_or_stored_by_the_worker(site):
    srv, b = site
    ctx = _ctx(b)
    reqs: list[tuple[str, str]] = []
    ctx.on("request", lambda r: reqs.append((r.url, r.post_data or "")))  # page and worker requests
    pg = ctx.new_page()
    _controlled(pg, srv.url)
    pg.goto(srv.url + "#/mine")
    pg.wait_for_selector(".mn-seal")
    pg.wait_for_load_state("networkidle")
    keys_before = pg.evaluate("caches.keys().then((ks) => Promise.all(ks.map((k) => caches.open(k).then((c) => c.keys()).then((rs) => rs.map((r) => r.url))))).then((a) => a.flat().sort())")
    before = len(reqs)
    pg.fill("#mn-code", CODE)
    pg.press("#mn-code", "Enter")
    pg.wait_for_selector("#mn-res-h")
    pg.wait_for_timeout(500)
    assert len(reqs) == before, reqs[before:]
    assert not any(CODE in u or CODE in d for u, d in reqs)
    keys_after = pg.evaluate("caches.keys().then((ks) => Promise.all(ks.map((k) => caches.open(k).then((c) => c.keys()).then((rs) => rs.map((r) => r.url))))).then((a) => a.flat().sort())")
    assert keys_after == keys_before and not any(CODE in k for k in keys_after)
    # only the shell and public reads are in the cache: no lookup, receipt, QR or #/mine entry
    api = [k for k in keys_after if "/api/" in k]
    assert api and not any(re.search(r"lookup|receipt|qr|quote|ask|mine", k) for k in api), api
    ctx.close()


def test_install_hint_follows_the_platform(site):
    srv, b = site
    # iPhone Safari: no install prompt exists, so the page says how to add it from Share
    ctx = b.new_context(viewport={"width": 390, "height": 844}, user_agent=(
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.0 Mobile/15E148 Safari/604.1"))
    ctx.add_init_script("localStorage.setItem('aq-lang', 'en')")
    pg = ctx.new_page()
    pg.goto(srv.url)
    pg.wait_for_selector("#install-bar:not([hidden])")
    assert "Add to Home Screen" in pg.inner_text("#install-text") and pg.is_hidden("#install-go")
    pg.evaluate("document.querySelector('[data-lang=ru]').click()")
    assert "«Поделиться»" in pg.inner_text("#install-text")
    pg.click("#install-off")
    assert pg.is_hidden("#install-bar")
    pg.reload()
    pg.wait_for_selector("main *")
    assert pg.is_hidden("#install-bar")  # "Not now" lasts on this device
    ctx.close()
    # Chrome on Android / desktop: the browser's own prompt, behind one button
    ctx = _ctx(b)
    pg = ctx.new_page()
    pg.goto(srv.url)
    pg.wait_for_selector("main *")
    assert pg.is_hidden("#install-bar")  # nothing until the browser offers an install
    pg.evaluate("""() => { const e = new Event('beforeinstallprompt'); e.prompt = () => { window.__prompted = 1; return Promise.resolve(); };
        dispatchEvent(e); }""")
    assert pg.is_visible("#install-go") and pg.inner_text("#install-go") == "Install app"
    pg.click("#install-go")
    assert pg.evaluate("window.__prompted") == 1 and pg.is_hidden("#install-bar")
    ctx.close()
