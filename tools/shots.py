"""Screenshots of the key pages: python -m tools shots [--out DIR] [--pages list,campaign,...]

Starts the app on the demo chain (fresh temporary database, a free local port, no network),
opens each page in headless Chromium through Playwright at 1440 px (desktop) and 390 px
(phone) and writes full-page PNGs ``<width>-<page>.png``. Needs ``pip install playwright`` and
``python -m playwright install chromium``; without them it says so and exits 3 (the pipeline
reports that as SKIP).
"""

from __future__ import annotations

import argparse
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIDTHS = {"desktop": (1440, 900), "mobile": (390, 844)}
# page key -> (hash route, a selector that is on screen once the page has rendered)
PAGES = {
    "list": ("#/", ".camp-list .camp"),
    "campaign": ("#/c/baspana-almaty", "#gov .props"),
    "timeline": ("#/c/baspana-almaty/timeline", ".timeline .tl"),
    "audit": ("#/audit", ".audit-cols"),
    "vote-link": ("#/c/baspana-almaty/vote/2", "#vote-seed"),  # the bot's deep link: key form open on P2
    "donate": ("#/c/baspana-almaty/donate", "#don-form"),
    "ask": ("#/ask", "#ask-form"),
    "missing": ("#/c/no-such-fund", ".void"),
}
EXIT_UNAVAILABLE = 3


def playwright_available() -> str | None:
    """None when screenshots can be taken, else the reason they cannot."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "Playwright is not installed (pip install playwright && python -m playwright install chromium)"
    try:
        with sync_playwright() as p:
            p.chromium.launch().close()
    except Exception as e:  # browser binary missing
        return f"Chromium for Playwright is not installed ({str(e).splitlines()[0][:100]})"
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class DemoServer:
    """The app on the demo chain in a background thread (same code as python -m tools demo)."""

    def __init__(self, db: Path):
        import uvicorn

        from api.backend import Settings
        from api.main import create_app

        self.port = free_port()
        self.app = app = create_app(Settings(chain="mock", db_path=str(db), rate_limit=False), run_sync_loop=False)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, access_log=False,
                                                    log_level="warning", server_header=False))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def __enter__(self) -> "DemoServer":
        self.thread.start()
        deadline = time.monotonic() + 30
        while not self.server.started:
            if time.monotonic() > deadline or not self.thread.is_alive():
                raise RuntimeError("demo server did not start")
            time.sleep(0.05)
        return self

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(10)
        self.app.state.backend.store.close()


def take(out: Path, pages: list[str], lang: str = "en", theme: str | None = None) -> list[Path]:
    from playwright.sync_api import sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, DemoServer(Path(d) / "shots.sqlite") as srv, sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for kind, (w, h) in WIDTHS.items():
                ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1,
                                          reduced_motion="reduce")
                ctx.add_init_script(f"localStorage.setItem('aq-lang', {lang!r});"
                                    + (f"localStorage.setItem('aq-theme', {theme!r});" if theme else ""))
                page = ctx.new_page()
                for key in pages:
                    route, ready = PAGES[key]
                    page.goto(srv.url + route)
                    page.wait_for_selector(ready, timeout=15000)
                    page.wait_for_timeout(300)
                    f = out / f"{theme + '-' if theme else ''}{kind}-{key}.png"
                    page.screenshot(path=str(f), full_page=True)
                    written.append(f)
                ctx.close()
        finally:
            browser.close()
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools shots", description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "pipeline" / "shots"))
    ap.add_argument("--pages", default=",".join(PAGES), help=f"comma-separated: {', '.join(PAGES)}")
    ap.add_argument("--theme", choices=["dark", "light"], help="force a theme (default: the system's)")
    ap.add_argument("--lang", default="en", choices=["kk", "ru", "en"])
    a = ap.parse_args(argv)
    why = playwright_available()
    if why:
        print(f"SKIP: {why}")
        return EXIT_UNAVAILABLE
    pages = [x for x in a.pages.split(",") if x]
    unknown = [x for x in pages if x not in PAGES]
    if unknown:
        print(f"unknown page(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    files = take(Path(a.out), pages, a.lang, a.theme)
    for f in files:
        print(f"  {f.relative_to(ROOT).as_posix() if f.is_relative_to(ROOT) else f}")
    print(f"PASS: {len(files)} screenshots ({len(pages)} pages x {len(WIDTHS)} widths)")
    return 0
