"""README pictures from the repository's own records: python -m tools readme-art [--gif]

* ``docs/ashyq-poster.svg``: the poster. Warm paper, the site's Literata and Golos Text
  (subset and embedded), a woven cloth with one gold thread, the path of one donation
  through the five projects, and three numbers anyone can check.
* ``docs/path-of-money.svg``: the same thread as a strip, one station per project.
* ``docs/img/preview.gif`` (with ``--gif``): the front page's story "You gave a fund
  5,000 ₸. Where did it go?", captured headless from a replay snapshot (needs Playwright
  and ffmpeg).

Every number is read from a committed record, never typed here:
docs/runs/txids-*.json (txids found on chain), docs/runs/paid-report-books.public.json
(mainnet sales), docs/runs/frost-spend-testnet*.json and docs/runs/frost-escrow-testnet.json
(FROST spends, the drawn arbiter), docs/numbers.json (tests). ``--check`` exits 1 when the
committed SVGs differ from what the records give.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "docs" / "runs"
FONTS = ROOT / "web" / "fonts"
POSTER = ROOT / "docs" / "ashyq-poster.svg"
PATH_SVG = ROOT / "docs" / "path-of-money.svg"
GIF = ROOT / "docs" / "img" / "preview.gif"

# the site's light palette (web/style.css, [data-theme="light"])
PAPER, CARD, INK, INK2, INK3 = "#F6F1E7", "#FBF8F1", "#17140F", "#4A453B", "#655F51"
LINE, WARP, ALTYN, WASH, QYZYL = "#DCD3C0", "#D6CCB7", "#8A5200", "#EFE3C8", "#B02E1C"

STATIONS = (  # the path of one donation, in order (docs/PATH.md)
    ("zip321-kit", "payment link checked"),
    ("Unstoppable KZ", "paid in tenge terms"),
    ("Zingo × ZNS", "recipient name verified"),
    ("Ashyq Qor", "books, vote, 2-of-3 payout"),
    ("Mör", "documents sealed"),
)
ABAI_KK = "Адамшылықтың алды — махаббат, ғадаләт, сезім."
ABAI_EN = "The beginning of being human is love, justice, feeling. (Abai, Word 45)"


# ------------------------------------------------------------------ numbers from records
def facts() -> dict:
    tx = json.loads(sorted(RUNS.glob("txids-*.json"))[-1].read_text(encoding="utf-8"))
    books = json.loads((RUNS / "paid-report-books.public.json").read_text(encoding="utf-8"))
    frost = sorted(p for p in RUNS.glob("frost-spend-testnet*.json"))
    esc = json.loads((RUNS / "frost-escrow-testnet.json").read_text(encoding="utf-8"))
    nums = json.loads((ROOT / "docs" / "numbers.json").read_text(encoding="utf-8"))
    tests = nums["tests_passed"]["text"]
    return {
        "tx_found": tx["found"], "tx_claimed": tx["claimed"],
        "tx_testnet": tx["by_network"].get("testnet", 0), "tx_mainnet": tx["by_network"].get("mainnet", 0),
        "sales": books["by_network"]["main"]["orders"],
        "frost_spends": len(frost),
        "escrow_spends": sum(1 for p in frost if "escrow" in p.name),
        "arbiter": esc["dispute"]["arbiter"], "draw_height": esc["dispute"]["draw_height"],
        "tests": tests,
    }


def _n(v: int) -> str:
    return f"{v:,}"


# ------------------------------------------------------------------ fonts, subset and embedded
def _font_face(family: str, file: Path, text: str) -> str:
    from fontTools import subset
    from fontTools.ttLib import TTFont

    font = TTFont(str(file), recalcTimestamp=False)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga", "calt", "tnum", "lnum"]
    opts.name_IDs = ["*"]
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(set(text + " 0123456789"))))
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    data = base64.b64encode(buf.getvalue()).decode()
    return f"@font-face{{font-family:'{family}';src:url(data:font/woff2;base64,{data}) format('woff2');font-weight:100 900}}"


def _wrap(body: list[str], w: int, h: int, title: str, desc: str) -> str:
    text = re.sub(r"<[^>]+>", " ", "".join(body))
    from html import unescape
    text = unescape(text)
    style = (_font_face("Literata", FONTS / "literata.woff2", text) + _font_face("Golos Text", FONTS / "golos-text.woff2", text)
             + ".s{font-family:'Literata',Georgia,serif}.g{font-family:'Golos Text',system-ui,sans-serif}")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">\n'
            f"<title>{escape(title)}</title>\n<desc>{escape(desc)}</desc>\n<style>{style}</style>\n"
            + "\n".join(body) + "\n</svg>\n")


def _t(x, y, s, size, cls="g", fill=INK, weight=400, anchor="start", extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{extra}>{s}</text>')


def _shanyraq(cx, cy, r, color=ALTYN, lit=8, width=2.0):
    """The open crown of the yurt: a ring, an open hub, spokes."""
    out = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{width}"/>',
           f'<circle cx="{cx}" cy="{cy}" r="{r * .36:.1f}" fill="none" stroke="{color}" stroke-width="{width}"/>']
    for k in range(8):
        a = math.pi / 8 + k * math.pi / 4
        c = color if k < lit else WARP
        out.append(f'<line x1="{cx + r * .36 * math.cos(a):.1f}" y1="{cy + r * .36 * math.sin(a):.1f}" '
                   f'x2="{cx + r * math.cos(a):.1f}" y2="{cy + r * math.sin(a):.1f}" stroke="{c}" stroke-width="{width * .8:.1f}"/>')
    return "".join(out)


def _cloth(x0, x1, y0, y1, gold_y, step=11, seed=0, mask="m"):
    """Warp and weft on paper, and one gold thread woven through it: over one warp, under the next.
    The cloth fades into the paper at both ends, like the loose fringe of a woven strip."""
    out = [f'<defs><linearGradient id="{mask}g" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
           f'<stop offset=".09" stop-color="#fff"/><stop offset=".91" stop-color="#fff"/>'
           f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
           f'<mask id="{mask}"><rect x="{x0 - 50}" y="{y0 - 60}" width="{x1 - x0 + 100}" height="{y1 - y0 + 120}" fill="url(#{mask}g)"/></mask></defs>',
           f'<g mask="url(#{mask})">']
    warps = list(range(int(x0), int(x1) + 1, step))
    rows = list(range(int(y0), int(y1) + 1, step))
    for j, y in enumerate(rows):  # weft rows in the paper's deeper tones
        tone = (WARP, LINE, WASH)[(j * 7 + seed) % 3]
        out.append(f'<line x1="{x0}" y1="{y}" x2="{x1}" y2="{y}" stroke="{tone}" stroke-width="5" stroke-linecap="round"/>')
    for i, x in enumerate(warps):  # warp goes over every other weft crossing
        segs = "".join(f"M{x} {y - 4.5}V{y + 4.5}" for j, y in enumerate(rows) if (i + j) % 2 == 0)
        out.append(f'<path d="{segs}" stroke="{PAPER}" stroke-width="4.6" stroke-linecap="round" fill="none"/>')
        out.append(f'<path d="{segs}" stroke="{WARP}" stroke-width="3" stroke-linecap="round" fill="none"/>')
    pts = [(x, gold_y(x)) for x in range(int(x0) - 50, int(x1) + 51, 4)]
    d = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    out.append(f'<path d="{d}" stroke="{PAPER}" stroke-width="10" fill="none" stroke-linecap="round"/>')
    out.append(f'<path d="{d}" stroke="{ALTYN}" stroke-width="4.5" fill="none" stroke-linecap="round"/>')
    for i, x in enumerate(warps):  # under: the warp crosses over the gold every other step
        if i % 2:
            y = gold_y(x)
            out.append(f'<line x1="{x}" y1="{y - 5.5:.1f}" x2="{x}" y2="{y + 5.5:.1f}" stroke="{PAPER}" stroke-width="4.6" stroke-linecap="round"/>'
                       f'<line x1="{x}" y1="{y - 5.5:.1f}" x2="{x}" y2="{y + 5.5:.1f}" stroke="{WARP}" stroke-width="3" stroke-linecap="round"/>')
    out.append("</g>")
    return "".join(out)


def _gold(x0, x1, mid, amp, waves=2.5):
    return lambda x: mid + amp * math.sin((x - x0) / (x1 - x0) * waves * 2 * math.pi)


def _station(cx, cy, k, name, what, ty):
    out = [f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="21" fill="{CARD}" stroke="{ALTYN}" stroke-width="2.5"/>',
           _t(cx, cy + 7, str(k), 19, "s", ALTYN, 700, "middle")]
    out.append(_t(cx, ty, escape(name), 26, "g", INK, 650, "middle"))
    out.append(_t(cx, ty + 30, escape(what), 21, "g", INK2, 400, "middle"))
    return "".join(out)


# ------------------------------------------------------------------ the poster
def poster(f: dict) -> str:
    W, H = 1600, 900
    b = [f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="28" fill="{PAPER}" stroke="{LINE}" stroke-width="2"/>']
    b.append(f'<g>{_shanyraq(112, 106, 30)}</g>')
    b.append(_t(160, 102, "Ashyq Qor", 34, "s", INK, 650))
    b.append(_t(160, 134, "Ашық қор · the open fund, governed by its donors", 22, "g", INK3))
    b.append(_t(W - 80, 102, "a public fund on Zcash", 22, "g", INK3, 400, "end"))
    b.append(_t(W - 80, 134, "ashyq-qor.pages.dev", 22, "g", ALTYN, 600, "end"))
    b.append(_t(80, 228, "Every coin is visible. No name is.", 62, "s", INK, 500))
    b.append(_t(80, 274, "Follow one donation through five projects: the gold thread is yours.", 25, "g", INK2))
    # the cloth and the path
    x0, x1, mid, half = 100, W - 100, 458, 50
    gy = _gold(x0, x1, mid, 30)
    b.append(_cloth(x0, x1, mid - half, mid + half, gy))
    xs = [x0 + (x1 - x0) * (i + .5) / 5 for i in range(5)]
    for k, (x, (name, what)) in enumerate(zip(xs, STATIONS), 1):
        b.append(_station(x, gy(x), k, name, what, mid - half - 58 if k % 2 else mid + half + 50))
    # three numbers
    b.append(f'<line x1="80" y1="636" x2="{W - 80}" y2="636" stroke="{LINE}" stroke-width="1.5"/>')
    cols = [
        (f"{_n(f['tx_found'])}/{_n(f['tx_claimed'])}", "txids we cite, found on chain",
         f"{_n(f['tx_testnet'])} testnet, {_n(f['tx_mainnet'])} mainnet · python -m tools txids"),
        (str(f["sales"]), "mainnet sales of the paid AI report",
         "each delivered on its own · #/books"),
        (str(f["frost_spends"]), "on-chain 2-of-3 FROST spends, testnet",
         f"{f['escrow_spends']} from a grant escrow, arbiter drawn by block {_n(f['draw_height'])}"),
    ]
    for x, (big, label, small) in zip((80, 545, 1000), cols):
        b.append(_t(x, 714, big, 68, "s", ALTYN, 600))
        b.append(_t(x, 754, escape(label), 24, "g", INK, 600))
        b.append(_t(x, 784, escape(small), 19, "g", INK3))
    b.append(_t(80, 850, f"«{ABAI_KK}» {escape(ABAI_EN)}", 19, "s", INK3, 400, "start", ' font-style="italic"'))
    b.append(_t(W - 80, 850, f"{_n(int(f['tests'].replace(',', '')))} tests pass", 19, "g", INK3, 400, "end"))
    desc = (f"Ashyq Qor, the open fund: every coin is visible, no name is. One gold thread woven through five projects: "
            + "; ".join(f"{n}, {w}" for n, w in STATIONS)
            + f". {f['tx_found']} of {f['tx_claimed']} cited txids found on chain; {f['sales']} mainnet sales; "
            f"{f['frost_spends']} on-chain 2-of-3 FROST spends on testnet, {f['escrow_spends']} of them from a grant escrow "
            f"whose arbiter was drawn by a block hash.")
    return _wrap(b, W, H, "Ashyq Qor: one donation, five projects, three checkable numbers", desc)


# ------------------------------------------------------------------ the path strip
PATH_DETAIL = (
    ("zip321-kit", "the fund's ZIP 321 link", "is checked before paying"),
    ("Unstoppable KZ", "pays it from a wallet", "with the amount in tenge"),
    ("Zingo × ZNS", "verifies the recipient", "name before sending"),
    ("Ashyq Qor", "books, donor vote and", "a 2-of-3 FROST payout"),
    ("Mör", "seals the documents", "with an on-chain proof"),
)


def path_strip(f: dict) -> str:
    W, H = 1600, 450
    b = [f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="24" fill="{PAPER}" stroke="{LINE}" stroke-width="2"/>']
    b.append(_t(70, 70, "The path of one donation", 36, "s", INK, 600))
    b.append(_t(W - 70, 70, "python -m tools path --full", 22, "g", ALTYN, 600, "end",
                ' font-family="ui-monospace,Consolas,monospace"'))
    x0, x1, mid = 90, W - 90, 170
    gy = _gold(x0, x1, mid, 18, 2.5)
    b.append(_cloth(x0, x1, mid - 42, mid + 42, gy, seed=3, mask="p"))
    xs = [x0 + (x1 - x0) * (i + .5) / 5 for i in range(5)]
    for k, (x, (name, a, c)) in enumerate(zip(xs, PATH_DETAIL), 1):
        y = gy(x)
        b.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="21" fill="{CARD}" stroke="{ALTYN}" stroke-width="2.5"/>')
        b.append(_t(x, y + 7, str(k), 19, "s", ALTYN, 700, "middle"))
        b.append(_t(x, 280, escape(name), 27, "g", INK, 650, "middle"))
        b.append(_t(x, 314, escape(a), 21, "g", INK2, 400, "middle"))
        b.append(_t(x, 342, escape(c), 21, "g", INK2, 400, "middle"))
    b.append(_t(70, 408, f"Each step is a txid or a file you can check; {f['tx_found']} of {f['tx_claimed']} cited txids found on chain.",
                20, "g", INK3))
    desc = "Path of one donation: " + "; ".join(f"{n}: {a} {c}" for n, a, c in PATH_DETAIL) + "."
    return _wrap(b, W, H, "The path of one donation through five projects", desc)


# ------------------------------------------------------------------ the story GIF
def story_gif(out: Path, width: int = 1000, seconds: float = 18.6) -> None:
    """Serve a replay snapshot, play the front page's story headless in English and the light theme, keep a GIF."""
    import http.server
    import threading
    import time
    from functools import partial

    from playwright.sync_api import sync_playwright

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("readme-art --gif needs ffmpeg on PATH")
    with tempfile.TemporaryDirectory() as tmp:
        snap, frames = Path(tmp) / "snap", Path(tmp) / "frames"
        frames.mkdir()
        subprocess.run([sys.executable, "-m", "tools", "snapshot", "--chain", "replay", "--out", str(snap)],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):  # noqa: D102 - no request log on the console
                pass

        handler = partial(Quiet, directory=str(snap))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                br = p.chromium.launch()
                ctx = br.new_context(viewport={"width": 1280, "height": 900})
                ctx.add_init_script("localStorage.setItem('aq-theme','light');localStorage.setItem('aq-lang','en');"
                                    "document.addEventListener('DOMContentLoaded',()=>{const s=document.createElement('style');"
                                    "s.textContent='.story{min-height:560px}';document.head.append(s)})")
                pg = ctx.new_page()
                pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/index.html", wait_until="networkidle")
                r = pg.evaluate("(()=>{const r=document.querySelector('.story').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
                clip = {"x": r[0] - 1, "y": r[1] - 1, "width": r[2] + 2, "height": r[3] + 2}
                t0, ts = time.monotonic(), []
                while time.monotonic() - t0 < seconds:
                    t = time.monotonic() - t0
                    pg.screenshot(path=str(frames / f"{len(ts):04d}.png"), clip=clip)
                    ts.append(t)
                br.close()
        finally:
            srv.shutdown()
        lines = []
        for i, t in enumerate(ts):
            lines += [f"file '{i:04d}.png'", f"duration {(ts[i + 1] - t) if i + 1 < len(ts) else 2.5:.3f}"]
        lines.append(f"file '{len(ts) - 1:04d}.png'")
        (frames / "list.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        vf = (f"fps=12,scale={width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];"
              "[b][p]paletteuse=dither=none:diff_mode=rectangle")
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([ffmpeg, "-v", "error", "-y", "-f", "concat", "-i", "list.txt", "-vf", vf, "-loop", "0",
                        str(out.resolve())], cwd=frames, check=True)
    print(f"readme-art: {out.relative_to(ROOT).as_posix()} {out.stat().st_size // 1024} KB, {len(ts)} frames")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools readme-art", description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 when the committed SVGs differ from the records")
    ap.add_argument("--gif", action="store_true", help="also capture docs/img/preview.gif (Playwright, ffmpeg)")
    a = ap.parse_args(argv)
    f = facts()
    want = {POSTER: poster(f), PATH_SVG: path_strip(f)}
    if a.check:
        stale = [p for p, s in want.items() if not p.exists() or p.read_text(encoding="utf-8") != s]
        for p in stale:
            print(f"readme-art: {p.relative_to(ROOT).as_posix()} is stale; run python -m tools readme-art")
        if not stale:
            print("readme-art: the poster and the path match the records")
        return 1 if stale else 0
    for p, s in want.items():
        p.write_text(s, encoding="utf-8", newline="\n")
        print(f"readme-art: {p.relative_to(ROOT).as_posix()} {len(s.encode()) // 1024} KB")
    if a.gif:
        story_gif(GIF)
    return 0


if __name__ == "__main__":
    sys.exit(main())
