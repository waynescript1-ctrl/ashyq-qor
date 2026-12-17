"""Printable A4 campaign poster: python -m tools poster <slug> [--url PUBLIC_URL] [source] [--out FILE]

One self-contained SVG sheet (210 x 297 mm, the page font embedded, no external links or
requests) for a shelter door, a school notice board or a shop counter:

* the campaign title in Kazakh and Russian, and the network (testnet means test coins);
* a QR code to the campaign's page, where the donor gets the payment QR, their donor code
  and their secret vote key (made in the browser), so the poster itself carries no address
  and no memo that several people would share;
* three steps, and how to check the books without trusting the fund: the SHA-256
  fingerprint of the published viewing key, its birthday height and the audit command.

Sources: ``--api URL`` (a running app), ``--fund infra/fund.json`` (the fund file with the
published key in infra/), or the built-in demo chain (the default; the sheet then says
DEMO in large letters so it is never mistaken for a real collection).

Layout idea from the owner's earlier street-poster generator (A4, two languages, QR and the
address as text, honest small print, nothing external).
"""

from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import sys
import textwrap
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from core.audit import ufvk_fingerprint
from core.memo import SLUG_RE
from core.qr import _matrix

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "web" / "fonts" / "golos-text.woff2"
INK, MUTED, ACCENT, WASH = "#1B2333", "#4A5468", "#0F5E6E", "#E6F0F1"

TEXT = {
    "kk": {
        "lead": "Әр тиын көрінеді. Ешбір есім көрінбейді.",
        "scan": "Телефон камерасын кодқа бағыттаңыз",
        "steps": ("Жинақ беті ашылады: онда төлем QR-ы, сіздің кодыңыз және құпия дауыс кілтіңіз.",
                  "Кез келген Zcash әмиянынан жабық (shielded) төлеңіз. Атыңыз ешқайда жазылмайды.",
                  "Төлеміңізді кодпен табыңыз және ақшаны неге жұмсауға дауыс беріңіз."),
        "verify": "Бізге сенбей-ақ тексеріңіз: қордың қарау кілті жарияланған. Оның SHA-256 ізі:",
        "birthday": "Кілттің туған күні (birthday): {h} блок.",
        "testnet": "Testnet: бұл сынақ монеталары, нақты ақша емес.",
        "demo": "ДЕМО: бұл нақты жинақ емес",
    },
    "ru": {
        "lead": "Каждая монета видна. Ни одно имя не видно.",
        "scan": "Наведите камеру телефона на код",
        "steps": ("Откроется страница сбора: там QR для оплаты, ваш код и секретный ключ для голосования.",
                  "Оплатите закрыто (shielded) из любого кошелька Zcash. Ваше имя нигде не записывается.",
                  "Найдите свой платёж по коду и голосуйте, на что тратить деньги."),
        "verify": "Проверьте без доверия к нам: ключ просмотра фонда опубликован. Его отпечаток SHA-256:",
        "birthday": "Birthday ключа: блок {h}.",
        "testnet": "Testnet: это тестовые монеты, не настоящие деньги.",
        "demo": "ДЕМО: это не настоящий сбор",
    },
}


# --- sources ----------------------------------------------------------------------------


def from_api(base: str, slug: str) -> dict:
    import urllib.request

    def get(path: str):
        with urllib.request.urlopen(base.rstrip("/") + path, timeout=30) as r:  # noqa: S310 (URL the operator typed)
            return json.loads(r.read())

    s, meta = get(f"/api/campaigns/{slug}"), get("/api/meta")
    c = s["campaign"]
    return {"slug": slug, "title_kk": c["title_kk"], "title_ru": c["title_ru"], "network": meta.get("network", ""),
            "demo": meta.get("chain") == "mock", "fingerprint": s.get("viewing_key_sha256"),
            "birthday": s.get("viewing_key_birthday")}


def from_fund(path: str, slug: str, network: str) -> dict:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    c = next((x for x in doc.get("campaigns", []) if x.get("slug") == slug), None)
    if c is None:
        raise SystemExit(f"campaign {slug!r} is not in {path}")
    infra = Path(path).resolve().parent
    key = (infra / "fund.ufvk.txt").read_text(encoding="ascii").strip() if (infra / "fund.ufvk.txt").exists() else ""
    bday = (infra / "fund.birthday.txt").read_text(encoding="ascii").strip() if (infra / "fund.birthday.txt").exists() else ""
    return {"slug": slug, "title_kk": c["title_kk"], "title_ru": c["title_ru"], "network": network, "demo": False,
            "fingerprint": ufvk_fingerprint(key) if key else None, "birthday": int(bday) if bday else None}


def from_demo(slug: str) -> dict:
    from core.chain_mock import DEMO_BIRTHDAY, DEMO_CAMPAIGNS, DEMO_VIEWING_KEY

    c = next((x for x in DEMO_CAMPAIGNS if x.slug == slug), None)
    if c is None:
        raise SystemExit(f"no demo campaign {slug!r}; demo campaigns: {', '.join(x.slug for x in DEMO_CAMPAIGNS)}")
    return {"slug": slug, "title_kk": c.title_kk, "title_ru": c.title_ru, "network": "testnet", "demo": True,
            "fingerprint": ufvk_fingerprint(DEMO_VIEWING_KEY), "birthday": DEMO_BIRTHDAY}


# --- drawing ----------------------------------------------------------------------------


def is_local(url: str) -> bool:
    """A loopback or private address: a donor's phone cannot open it."""
    host = (urlsplit(url).hostname or "").lower()
    if host in ("localhost", "0.0.0.0") or host.endswith((".local", ".localhost")):
        return True
    try:
        a = ipaddress.ip_address(host)
    except ValueError:
        return False
    return a.is_loopback or a.is_private or a.is_link_local or a.is_unspecified


def campaign_url(base: str, slug: str) -> str:
    return f"{base.rstrip('/')}/#/c/{slug}"


def _text(x: float, y: float, s: str, size: float, *, weight: int = 400, fill: str = INK, anchor: str = "start",
          lang: str | None = None, family: str = "Golos Text, Arial, sans-serif") -> str:
    lang_attr = f' xml:lang="{lang}"' if lang else ""
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}" font-family="{family}"{lang_attr}>{escape(s)}</text>')


def _lines(s: str, width_mm: float, size: float, weight: int = 400) -> list[str]:
    """Greedy wrap by an average glyph width (0.55 em, 0.66 em bold), safe for Golos Text."""
    per_line = max(8, int(width_mm / (size * (0.66 if weight >= 700 else 0.55))))
    return textwrap.wrap(s, per_line) or [""]


def _block(x: float, y: float, s: str, width: float, size: float, lead: float = 1.32, **kw) -> tuple[str, float]:
    out = []
    for ln in _lines(s, width, size, kw.get("weight", 400)):
        out.append(_text(x, y, ln, size, **kw))
        y += size * lead
    return "".join(out), y


def _qr(url: str, x: float, y: float, size: float) -> str:
    m = _matrix(url, 4)
    n = len(m)
    d = []
    for row_i, row in enumerate(m):
        col = 0
        while col < n:
            if row[col]:
                start = col
                while col < n and row[col]:
                    col += 1
                d.append(f"M{start} {row_i}h{col - start}v1h-{col - start}z")
            else:
                col += 1
    return (f'<svg x="{x}" y="{y}" width="{size}" height="{size}" viewBox="0 0 {n} {n}" shape-rendering="crispEdges" '
            f'role="img" aria-label="QR: {escape(url)}"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path fill="{INK}" d="{"".join(d)}"/></svg>')


def poster_svg(info: dict, url: str, *, embed_font: bool = True) -> str:
    W, H, M = 210, 297, 14
    col = (W - 2 * M - 8) / 2
    parts: list[str] = []
    font = ""
    if embed_font and FONT.exists():
        b64 = base64.b64encode(FONT.read_bytes()).decode("ascii")
        font = (f'<style>@font-face{{font-family:"Golos Text";src:url(data:font/woff2;base64,{b64}) format("woff2");'
                f'font-weight:400 900}}</style>')
    parts.append(f'<rect width="{W}" height="{H}" fill="#fff"/>')
    parts.append(f'<rect x="0" y="0" width="{W}" height="22" fill="{INK}"/>')
    parts.append(_text(M, 14.2, "Ашық қор · Ashyq Qor", 7.2, weight=700, fill="#fff"))
    net = (info.get("network") or "").lower()
    if net:
        parts.append(_text(W - M, 14.2, f"Zcash {net}", 5.2, weight=600, fill="#C9D3E0", anchor="end"))

    y = 38.0
    if info.get("demo"):
        parts.append(f'<rect x="{M}" y="27" width="{W - 2 * M}" height="11" fill="#FBEFD5" stroke="#B7791F" '
                     f'stroke-width="0.5" stroke-dasharray="2 1"/>')
        parts.append(_text(W / 2, 34.6, f'{TEXT["kk"]["demo"]} · {TEXT["ru"]["demo"]}', 5, weight=700,
                           fill="#6B4700", anchor="middle"))
        y = 52.0
    block, y = _block(M, y, info["title_kk"], W - 2 * M, 10.5, 1.18, weight=800, lang="kk")
    parts.append(block)
    block, y = _block(M, y + 1.5, info["title_ru"], W - 2 * M, 7, 1.2, weight=600, fill=MUTED, lang="ru")
    parts.append(block)
    y += 2
    parts.append(_text(M, y, TEXT["kk"]["lead"], 4.6, weight=600, fill=ACCENT, lang="kk"))
    parts.append(_text(M, y + 6, TEXT["ru"]["lead"], 4.6, weight=600, fill=ACCENT, lang="ru"))
    y += 13

    qr = 74.0
    parts.append(_text(W / 2, y, f'{TEXT["kk"]["scan"]} · {TEXT["ru"]["scan"]}', 3.9, fill=MUTED, anchor="middle"))
    parts.append(_qr(url, (W - qr) / 2, y + 2.5, qr))
    y += qr + 7.5
    parts.append(_text(W / 2, y, url, 4.1, weight=600, anchor="middle",
                       family="Cascadia Mono, Consolas, DejaVu Sans Mono, monospace"))
    y += 9

    top = y
    for i, lang in enumerate(("kk", "ru")):
        x, yy = M + i * (col + 8), top
        for n, step in enumerate(TEXT[lang]["steps"], 1):
            parts.append(f'<circle cx="{x + 3.6}" cy="{yy - 1.3}" r="3.6" fill="{ACCENT}"/>')
            parts.append(_text(x + 3.6, yy + 0.2, str(n), 4.2, weight=800, fill="#fff", anchor="middle"))
            block, yy = _block(x + 10, yy, step, col - 10, 3.7, 1.3, lang=lang)
            parts.append(block)
            yy += 2.2
        y = max(y, yy)
    parts.append(f'<line x1="{M + col + 4}" y1="{top - 5}" x2="{M + col + 4}" y2="{y - 2}" stroke="#D5DBE3" stroke-width="0.4"/>')

    box_top = y + 1
    fp = info.get("fingerprint") or ""
    groups = [fp[i:i + 4] for i in range(0, len(fp), 4)]
    inner: list[str] = []
    yy = box_top + 7
    for lang in ("kk", "ru"):
        block, yy = _block(M + 5, yy, TEXT[lang]["verify"], W - 2 * M - 10, 3.5, 1.3, weight=600, lang=lang)
        inner.append(block)
    if groups:
        mono = "Cascadia Mono, Consolas, DejaVu Sans Mono, monospace"
        inner.append(_text(W / 2, yy + 1.5, " ".join(groups[:8]), 4.4, weight=700, anchor="middle", family=mono))
        inner.append(_text(W / 2, yy + 7.5, " ".join(groups[8:]), 4.4, weight=700, anchor="middle", family=mono))
        yy += 13
    if info.get("birthday"):
        h = f'{int(info["birthday"]):,}'.replace(",", " ")
        inner.append(_text(M + 5, yy, TEXT["kk"]["birthday"].format(h=h) + "  " + TEXT["ru"]["birthday"].format(h=h),
                           3.4, fill=MUTED))
        yy += 5.5
    inner.append(_text(M + 5, yy, f"python -m core.audit verify --ufvk <UFVK> --birthday {info.get('birthday') or '<H>'}",
                       3.3, fill=MUTED, family="Cascadia Mono, Consolas, DejaVu Sans Mono, monospace"))
    yy += 4
    parts.append(f'<rect x="{M}" y="{box_top}" width="{W - 2 * M}" height="{yy - box_top}" rx="2" fill="{WASH}"/>')
    parts.extend(inner)

    small = []
    if net == "testnet":
        small.append(f'{TEXT["kk"]["testnet"]} {TEXT["ru"]["testnet"]}')
    small.append("Сумма мен memo қарау кілті бар әркімге көрінеді; аты, телефоны, әмиян мекенжайы сақталмайды. "
                 "Суммы и memo видны всем, у кого есть ключ просмотра; имена, телефоны и адреса кошельков не хранятся.")
    yy = max(yy + 6, H - 17)
    for s in small:
        block, yy = _block(M, yy, s, W - 2 * M, 2.8, 1.3, fill=MUTED)
        parts.append(block)
    title = f'{info["title_kk"]} / {info["title_ru"]}'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="297mm" viewBox="0 0 {W} {H}" '
            f'xml:lang="kk"><title>{escape(title)} · Ашық қор</title>{font}{"".join(parts)}</svg>\n')


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools poster", description=__doc__.split("\n\n")[0])
    ap.add_argument("slug", help="campaign slug, e.g. baspana-almaty")
    ap.add_argument("--url", default="http://127.0.0.1:8000", help="public address of the fund's page (in the QR)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--api", help="read the campaign from a running app at this URL")
    src.add_argument("--fund", help="read the campaign from a fund file (key and birthday from the same folder)")
    ap.add_argument("--network", default="testnet", help="with --fund: the network the fund runs on")
    ap.add_argument("--out", help="output file (default: poster-<slug>.svg)")
    a = ap.parse_args(argv)
    if not SLUG_RE.match(a.slug):
        ap.error("bad campaign slug")
    info = from_api(a.api, a.slug) if a.api else from_fund(a.fund, a.slug, a.network) if a.fund else from_demo(a.slug)
    url = campaign_url(a.url, a.slug)
    out = Path(a.out or f"poster-{a.slug}.svg")
    out.write_text(poster_svg(info, url), encoding="utf-8")
    print(f"{out}: A4 poster for {a.slug}, QR -> {url}" + (" (DEMO)" if info.get("demo") else ""))
    if is_local(url):
        print(f"note: {urlsplit(url).hostname} is a local address; a donor's phone cannot open it. "
              "Pass --url with the fund's public address before printing.", file=sys.stderr)
    return 0
