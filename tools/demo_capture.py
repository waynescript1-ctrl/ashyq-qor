"""Screen clips of the web part of the walkthrough: python -m tools demo-capture [--themes dark,light] [--beats a,b] [--fast] [--check] [--reset]

Starts the app on the MOCK chain (fresh temporary database, free local port, no network, nothing published),
drives headless Chromium through Playwright (no window) at 1920x1080 and page zoom 125 % in English, and
records one clip per beat that can be shown from the web page: ``dist/capture/<theme>/<beat>.webm`` (+ ``.mp4``
when ffmpeg is on the PATH) and ``dist/capture/manifest.json``. Beats that need a wallet or the live testnet are
listed in the manifest as "manual". ``--check`` records nothing and fails on any console error.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import inspect
import re
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "capture"
SIZE = {"width": 1920, "height": 1080}
ZOOM = 1.25
FPS = 30
THEMES = ("dark", "light")
FUND = "baspana-almaty"
DEMO_VOTER = "dana"  # a public demo fixture key (python -m tools demo prints it); the vote flow accepts it on the mock chain
# beat -> (seconds in the storyboard slot, what the storyboard row shows)
BEATS = {
    "fund": (16, "B1 0:10-0:26 fund page: raised / spent / left, striped strip, Donors decide"),
    "donate": (21, "B2 0:26-0:47 donate flow: amount, payment link with QR, enter it by hand"),
    "privacy": (8, "B2 donor privacy: what the note and region show, the similar-gifts hint"),
    "vote": (15, "B4 1:05-1:20 vote flow: key, weight, Yes, QR"),
    "audit": (22, "B6 1:41-2:03 Check the fund yourself: viewing key, birthday, steps"),
    "ask": (11, "B8 2:17-2:28 Ask helper: an answer with sources, then an honest 'I do not know'"),
}
MANUAL = {
    "intro_card": "0:00-0:10 intro card (VIDEO_INTRO/v7)",
    "wallet_scan": "0:47-0:55 wallet scans the QR and sends (needs a testnet wallet)",
    "explorer_tx": "0:55-1:05 txid in the block explorer (live testnet)",
    "live_run_terminal": "1:20-1:41 live.py run --phase 2 and the spend row (live testnet)",
    "audit_terminal": "1:41-2:03 core.audit verify --ufvk in a terminal (live testnet)",
    "unstoppable_app": "2:03-2:17 Unstoppable fork, memo journal (phone or emulator)",
    "readme_limits": "2:28-2:43 README limits and test count (not a web page)",
    "final_card": "2:50-2:55 final card",
}
CURSOR_JS = """(() => {
  const d = document.createElement('div');
  d.style.cssText = 'position:fixed;z-index:2147483647;width:22px;height:22px;border-radius:50%;background:rgba(255,200,40,.55);border:2px solid #fff;box-shadow:0 0 6px rgba(0,0,0,.5);pointer-events:none;left:-40px;top:-40px;transform:translate(-50%,-50%)';
  addEventListener('DOMContentLoaded', () => document.documentElement.appendChild(d));
  addEventListener('mousemove', (e) => { d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px'; }, true);
})();"""
SEED_JS = """(() => {  // the donor key made in the browser is the same on every run
  let s = __SEED__;
  const next = () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0); };
  const real = crypto.getRandomValues.bind(crypto);
  crypto.getRandomValues = (a) => { if (a instanceof Uint8Array) { for (let i = 0; i < a.length; i++) a[i] = next() & 255; return a; } return real(a); };
})();"""
SCROLL_JS = """([y, ms]) => new Promise((res) => {
  const y0 = scrollY, t0 = performance.now(), ease = (t) => t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
  const step = (now) => { const k = Math.min(1, (now - t0) / ms); scrollTo(0, y0 + (y - y0) * ease(k)); k < 1 ? requestAnimationFrame(step) : res(); };
  requestAnimationFrame(step);
})"""


class Clip:
    """Drives one page; ``hold`` is the pause for the narrator and shrinks to almost nothing in --fast mode."""

    def __init__(self, page, fast: bool, budget: float = 0.0, planned: float = 0.0):
        self.page, self.fast = page, fast
        self.budget, self.planned, self.used = budget, planned, 0.0
        self.t0 = time.monotonic()
        self.errors: list[str] = []
        # a donation not seen yet answers 404 to the page's poll on purpose ("not seen yet"); that is not a fault
        page.on("console", lambda m: m.type == "error" and "/api/lookup" not in (m.location or {}).get("url", "")
                and self.errors.append(f"console: {m.text[:200]} {(m.location or {}).get('url', '')[:80]}"))
        page.on("pageerror", lambda e: self.errors.append(f"pageerror: {str(e)[:200]}"))

    def hold(self, s: float) -> None:
        """Pause for the narrator; when clicks and scrolls ran slower than planned, the pauses shrink so the clip still fits its slot."""
        if self.fast:
            k = 0.03
        else:
            left_plan = max(self.planned - self.used, s)
            k = min(1.0, max(0.2, (self.budget * 0.88 - (time.monotonic() - self.t0)) / left_plan)) if self.budget else 1.0
        self.used += s
        self.page.wait_for_timeout(int(max(s * k, 0.02) * 1000))

    def scroll_to(self, selector: str, s: float = 1.6, offset: int = 90) -> None:
        y = self.page.evaluate("([sel, off]) => { const e = document.querySelector(sel); return e ? Math.max(0, e.getBoundingClientRect().top + scrollY - off) : null }", [selector, offset])
        if y is not None:
            self.page.evaluate(SCROLL_JS, [y, 60 if self.fast else int(s * 1000)])

    def move(self, selector: str) -> None:
        box = self.page.locator(selector).first.bounding_box()
        if box:
            self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=4 if self.fast else 25)

    def click(self, selector: str, after: float = 0.6) -> None:
        self.scroll_into_view(selector)
        self.move(selector)
        self.hold(0.3)
        self.page.locator(selector).first.click()
        self.hold(after)

    def scroll_into_view(self, selector: str) -> None:
        self.scroll_to(selector, 1.0, offset=300)

    def type(self, selector: str, text: str) -> None:
        self.move(selector)
        self.page.locator(selector).first.click()
        self.page.locator(selector).first.press_sequentially(text, delay=5 if self.fast else 90)


def beat_fund(c: Clip, server: str) -> None:
    c.page.goto(f"{server}#/c/{FUND}")
    c.page.wait_for_selector("#gov .props", timeout=15000)
    c.hold(3.5)
    c.scroll_to("figure.loom", 1.5)
    c.hold(3)
    c.scroll_to("#gov", 2.2)
    c.hold(5)


def beat_donate(c: Clip, server: str) -> None:
    c.page.goto(f"{server}#/c/{FUND}/donate")
    c.page.wait_for_selector("#don-form", timeout=15000)
    c.hold(1.5)
    c.click(".chip:has(input[value='0.25'])", 1.0)
    c.click("#don-form .btn.big", 1.5)
    c.page.wait_for_selector(".code-big", timeout=15000)
    c.hold(3.5)  # step 1: code and key
    c.scroll_to(".qr", 1.4, offset=200)
    c.hold(3.5)  # step 2: QR
    c.click("details.manual summary", 0.8)
    c.scroll_to("details.manual", 1.2, offset=250)
    c.hold(4.5)  # address, amount, memo typed by hand
    c.scroll_to(".crowd", 1.2, offset=250)
    c.hold(2.5)


def beat_privacy(c: Clip, server: str) -> None:
    c.page.goto(f"{server}#/c/{FUND}/donate")
    c.page.wait_for_selector("#don-form", timeout=15000)
    c.scroll_to(".note-in", 1.4, offset=250)
    c.hold(2.5)  # "Don't write your name"
    c.scroll_to(".region-in", 1.2, offset=250)
    c.hold(2.0)
    c.click("#don-form .btn.big", 1.0)
    c.page.wait_for_selector(".code-big", timeout=15000)
    c.scroll_to(".crowd", 1.4, offset=300)
    c.hold(2.0)


def beat_vote(c: Clip, server: str) -> None:
    from core.chain_mock import DEMO_VOTERS
    from core.votekey import format_seed

    c.page.goto(f"{server}#/c/{FUND}/vote/2")
    c.page.wait_for_selector("#vote-seed", timeout=15000)
    c.scroll_to("#vote-key-form", 1.2, offset=250)
    c.hold(2.5)
    c.type("#vote-seed", format_seed(DEMO_VOTERS[DEMO_VOTER]))
    c.hold(1.0)
    c.click("#vote-key-form .btn:not(.ghost)", 0.5)
    c.page.wait_for_selector("[data-choice=yes]", timeout=15000)
    c.hold(3.0)  # "Your vote weighs ..."
    c.click("[data-choice=yes]", 0.5)
    c.page.wait_for_selector(".vote-flow.paid .qr img", timeout=15000)
    c.hold(1.0)
    c.scroll_to(".vote-flow.paid", 1.2, offset=250)
    c.hold(4.0)


def beat_audit(c: Clip, server: str) -> None:
    c.page.goto(f"{server}#/c/{FUND}")
    c.page.wait_for_selector("section.verify", timeout=15000)
    c.hold(0.5)
    c.scroll_to("section.verify", 2.4, offset=60)
    c.hold(5)
    c.scroll_to("#vk", 1.4, offset=300)
    c.hold(4)
    c.scroll_to(".bday-why", 1.2, offset=400)
    c.hold(4)


def beat_ask(c: Clip, server: str) -> None:
    c.page.goto(f"{server}#/ask")
    c.page.wait_for_selector("#ask-form", timeout=15000)
    c.hold(1.5)
    c.click(".ask-ex button", 0.5)  # the first stored example question
    c.page.wait_for_selector("#ask-out .ask-src, #ask-out p", timeout=15000)
    c.hold(4.5)
    c.page.locator("#ask-in").fill("")
    c.type("#ask-in", "What is the weather in Almaty?")
    c.page.keyboard.press("Enter")
    c.hold(3.5)


RUNNERS = {"fund": beat_fund, "donate": beat_donate, "privacy": beat_privacy, "vote": beat_vote, "audit": beat_audit, "ask": beat_ask}


def planned_holds(name: str) -> float:
    """Sum of the pauses written into a beat (read from its source), the base for fitting the slot."""
    return sum(float(x) for x in re.findall(r"c\.hold\(([\d.]+)\)", inspect.getsource(RUNNERS[name])))


def probe_seconds(path: Path) -> float | None:
    if not shutil.which("ffprobe"):
        return None
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                       capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 2)
    except ValueError:
        return None


def finish(raw: Path, lead: float, target: Path, fast: bool) -> list[Path]:
    """Cut the page-load lead-in, write webm (+ mp4), return the files. Without ffmpeg the raw webm is kept."""
    files: list[Path] = []
    ff = shutil.which("ffmpeg")
    if not ff:
        shutil.copy(raw, target.with_suffix(".webm"))
        return [target.with_suffix(".webm")]
    base = [ff, "-y", "-v", "error", "-ss", f"{lead:.2f}", "-i", str(raw), "-r", str(FPS), "-vf", f"scale={SIZE['width']}:{SIZE['height']}"]
    speed = ["-deadline", "realtime", "-cpu-used", "8"] if fast else ["-deadline", "good", "-cpu-used", "4"]
    webm = target.with_suffix(".webm")
    subprocess.run(base + ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "30", *speed, "-an", str(webm)], check=True)
    files.append(webm)
    mp4 = target.with_suffix(".mp4")
    subprocess.run(base + ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "fast" if fast else "medium",
                           "-movflags", "+faststart", "-an", str(mp4)], check=True)
    files.append(mp4)
    return files


def run(themes, beats, out: Path, fast: bool = False, record: bool = True) -> dict:
    from playwright.sync_api import sync_playwright

    from .shots import DemoServer

    manifest: dict = {"chain": "mock", "size": f"{SIZE['width']}x{SIZE['height']}", "fps": FPS, "zoom": ZOOM, "lang": "en",
                      "fast": fast, "themes": list(themes), "beats": [], "manual": [{"beat": k, "slot": v, "status": "manual"} for k, v in MANUAL.items()],
                      "console_errors": []}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, DemoServer(Path(d) / "capture.sqlite") as srv, sync_playwright() as p:
        browser = p.chromium.launch(args=["--hide-scrollbars", "--disable-notifications", "--mute-audio"])
        try:
            for theme in themes:
                for name in beats:
                    budget = BEATS[name][0]
                    vdir = Path(d) / f"v-{theme}-{name}"
                    kw = {"record_video_dir": str(vdir), "record_video_size": SIZE} if record else {}
                    ctx = browser.new_context(viewport=SIZE, device_scale_factor=1, color_scheme=theme, locale="en-US", **kw)
                    ctx.add_init_script(f"localStorage.setItem('aq-lang','en');localStorage.setItem('aq-theme','{theme}');")
                    ctx.add_init_script(SEED_JS.replace('__SEED__', str(zlib.crc32(f'{theme}/{name}'.encode()))))  # one fixed key per clip: a code can be requested once per run
                    ctx.add_init_script(CURSOR_JS)
                    ctx.add_init_script(f"addEventListener('DOMContentLoaded',()=>{{document.documentElement.style.zoom='{ZOOM}'}});")
                    page = ctx.new_page()
                    clip = Clip(page, fast, budget, planned_holds(name))
                    page.goto(srv.url)  # warm-up load; the clip itself starts right after, the lead-in is cut
                    page.wait_for_selector(".camp-list .camp", timeout=15000)
                    t0 = clip.t0 = time.monotonic()
                    RUNNERS[name](clip, srv.url)
                    lead_end = time.monotonic()
                    if not fast and lead_end - t0 < budget:
                        page.wait_for_timeout(int((budget - (lead_end - t0)) * 1000))
                    played = time.monotonic() - t0
                    entry = {"theme": theme, "beat": name, "slot": BEATS[name][1], "budget_s": budget, "status": "recorded" if record else "checked",
                             "errors": clip.errors}
                    manifest["console_errors"] += [f"{theme}/{name}: {e}" for e in clip.errors]
                    ctx.close()
                    if record:
                        raw = next(vdir.glob("*.webm"))
                        # Playwright's video starts at context creation; the warm-up load is cut with the measured lead-in
                        total = probe_seconds(raw)
                        lead = max(0.0, (total or played) - played)
                        (out / theme).mkdir(parents=True, exist_ok=True)
                        files = finish(raw, lead, out / theme / name, fast)
                        entry["files"] = [f.relative_to(out).as_posix() for f in files]
                        entry["duration_s"] = probe_seconds(files[0]) or round(played, 2)
                    manifest["beats"].append(entry)
        finally:
            browser.close()
    manifest["total_s"] = round(sum(b.get("duration_s", 0) for b in manifest["beats"]) / max(1, len(themes)), 2)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools demo-capture", description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--themes", default=",".join(THEMES))
    ap.add_argument("--beats", default=",".join(BEATS), help=f"comma-separated: {', '.join(BEATS)}")
    ap.add_argument("--fast", action="store_true", help="almost no pauses (tests, quick look); clips are far shorter than the storyboard")
    ap.add_argument("--check", action="store_true", help="dry run without video: fail on any console error")
    ap.add_argument("--reset", action="store_true", help="delete the output folder first (clean state)")
    a = ap.parse_args(argv)
    from .shots import playwright_available, EXIT_UNAVAILABLE

    themes = [x for x in a.themes.split(",") if x]
    beats = [x for x in a.beats.split(",") if x]
    bad = [x for x in beats if x not in BEATS] + [x for x in themes if x not in THEMES]
    if bad:
        print(f"unknown: {', '.join(bad)}", file=sys.stderr)
        return 2
    out = Path(a.out)
    if a.reset and out.exists():
        shutil.rmtree(out)
        print(f"removed {out}")
    why = playwright_available()
    if why:
        print(f"SKIP: {why}")
        return EXIT_UNAVAILABLE
    record = not a.check
    if record:
        out.mkdir(parents=True, exist_ok=True)
    manifest = run(themes, beats, out, a.fast, record)
    if record:
        mf = out / "manifest.json"
        if mf.exists() and set(beats) != set(BEATS) or mf.exists() and set(themes) != set(THEMES):
            old = json.loads(mf.read_text(encoding="utf-8"))  # re-recording one beat keeps the other clips listed
            keep = [b for b in old.get("beats", []) if (b["theme"], b["beat"]) not in {(x["theme"], x["beat"]) for x in manifest["beats"]}]
            manifest["beats"] = keep + manifest["beats"]
            manifest["total_s"] = round(sum(b.get("duration_s", 0) for b in manifest["beats"] if b["theme"] == themes[0]), 2)
        mf.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  {mf}")
    for b in manifest["beats"]:
        print(f"  {b['theme']:5} {b['beat']:8} {b.get('duration_s', '-')!s:>6} s (slot {b['budget_s']} s)  {b['status']}")
    print("manual (not recorded here): " + ", ".join(MANUAL))
    if manifest["console_errors"]:
        print("FAIL: console errors:\n  " + "\n  ".join(manifest["console_errors"]))
        return 1
    print(f"PASS: {len(manifest['beats'])} clips, no console errors" if record else f"PASS: {len(manifest['beats'])} beats visited, no console errors")
    return 0
