"""Page states a real person hits: copy fails, a broken link, the server stops answering (headless Chromium)."""
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

from tools.shots import DemoServer  # noqa: E402


@pytest.fixture(scope="module")
def site():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, DemoServer(Path(d) / "s.sqlite") as srv:
        try:
            with sync_playwright() as p:
                b = p.chromium.launch()
                yield srv, b
                b.close()
        except Exception as e:  # no browser binary
            if "Executable" in str(e) or "install" in str(e):
                pytest.skip("Chromium for Playwright is not installed")
            raise


def page_of(site, **kw):
    srv, b = site
    ctx = b.new_context(viewport={"width": 390, "height": 800}, **kw)
    ctx.add_init_script("localStorage.setItem('aq-lang','en')")
    return srv, ctx, ctx.new_page()


def test_unknown_route_and_unknown_proposal_say_so(site):
    srv, ctx, pg = page_of(site)
    pg.goto(srv.url + "#/nonsense")
    pg.wait_for_selector(".void")
    assert "no such page" in pg.inner_text("main").lower()
    pg.goto(srv.url + "#/c/baspana-almaty/vote/999")
    pg.wait_for_selector("#gov .props")
    assert "no such proposal" in pg.inner_text("main").lower()
    ctx.close()


def test_copy_failure_is_not_reported_as_copied(site):
    srv, ctx, pg = page_of(site)
    pg.goto(srv.url + "#/c/baspana-almaty")
    pg.wait_for_selector("#gov .props")
    pg.evaluate("""() => { Object.defineProperty(navigator, 'clipboard', {value: {writeText: () => Promise.reject(new Error('no'))}});
        document.execCommand = () => false;
        const b = document.createElement('button'); b.id = 't'; b.dataset.copyText = 'ABCD1234'; b.textContent = 'Copy';
        const c = document.createElement('p'); c.innerHTML = '<code>ABCD1234</code>'; c.append(b); document.querySelector('main').append(c); }""")
    pg.click("#t")
    pg.wait_for_timeout(200)
    txt = pg.inner_text("#t")
    assert "Copied" not in txt and "Ctrl+C" in txt
    assert pg.evaluate("getSelection().toString()") == "ABCD1234"
    ctx.close()


def test_copy_success_says_copied(site):
    srv, ctx, pg = page_of(site)
    pg.goto(srv.url + "#/c/baspana-almaty")
    pg.wait_for_selector("#gov .props")
    pg.evaluate("""() => { Object.defineProperty(navigator, 'clipboard', {value: {writeText: () => Promise.resolve()}});
        const b = document.createElement('button'); b.id = 't'; b.dataset.copyText = 'x'; b.textContent = 'Copy'; document.querySelector('main').append(b); }""")
    pg.click("#t")
    pg.wait_for_timeout(200)
    assert pg.inner_text("#t") == "Copied"
    ctx.close()


def test_offline_and_server_down_read_differently(site):
    srv, ctx, pg = page_of(site)
    pg.route("**/api/campaigns", lambda r: r.abort())
    pg.goto(srv.url + "#/")
    pg.wait_for_selector(".void")
    assert "server is down" in pg.inner_text("main")
    pg.evaluate("Object.defineProperty(navigator, 'onLine', {value: false, configurable: true})")
    pg.click("[data-retry]")
    pg.wait_for_selector(".void")
    assert "offline" in pg.inner_text("main").lower()
    ctx.close()
