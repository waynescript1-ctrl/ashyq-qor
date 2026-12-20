"""Static fallback: python -m tools snapshot [--chain mock|replay] [--out dist/snapshot]

Freezes the offline demo (MockChain, public-demo mode), or with --chain replay the recorded second live
testnet run of 19 Dec 2026 (api/replay.py; default folder dist/snapshot-live2), into a folder that needs no server: open
index.html from a file or put the folder on any static host. The page is the real page; a small
script (snapshot-shim.js) answers its /api/ reads from snapshot-data.js (the same data as
snapshot-data.json: campaigns with their ledgers, proposals, the audit report files).
Routes are hash routes (#/c/<slug>), so no server rewrite is needed. Writes are refused, as in the live demo.
On the replay the #/verify page checks an auditor pack exported from the replay itself.
Docs: docs/PUBLIC_DEMO.md
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("kk", "ru", "en")
REPORT_FILES = ("report.csv", "report.json", "SHA256SUMS")

SHIM = """/* Answers the page's /api/ reads from the frozen snapshot; refuses everything that would write. */
(function () {
  var D = window.__SNAPSHOT__ || {}, real = window.fetch;
  function reply(status, body, type) {
    return Promise.resolve(new Response(body, { status: status, headers: { "content-type": type || "application/json" } }));
  }
  window.fetch = function (input, opts) {
    var url = typeof input === "string" ? input : String(input && input.url || input);
    if (url.indexOf("/api/") !== 0) return real.apply(this, arguments);
    var method = ((opts && opts.method) || "GET").toUpperCase();
    if (method === "GET") {
      var hit = D[url] || D[url.split("?")[0]];
      if (hit) return reply(hit.status, hit.body, hit.type);
      return reply(404, '{"detail":"not_found"}');
    }
    if (/^\\/api\\/(lookup|receipt)$/.test(url)) return reply(404, '{"detail":"not_found"}');
    return reply(403, '{"detail":"demo_read_only"}');
  };
})();
"""


REPLAY_PACK = "baspana-almaty"  # the campaign of the run: its pack is the #/verify sample of the replay snapshot
REPLAY_TAMPER = (",3000000,", ",3000001,")  # the first donation of the run, one zat more


def default_out(chain: str) -> Path:
    return ROOT / "dist" / ("snapshot-live2" if chain == "replay" else "snapshot")


def freeze(chain: str = "mock") -> dict[str, dict]:
    """GET every read the page makes, from the offline app (own limiter off: this is one local run)."""
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    data: dict[str, dict] = {}
    with TestClient(create_app(Settings(db_path=":memory:", chain=chain, rate_limit=False), run_sync_loop=False,
                               paid_env={})) as c:
        def get(path: str, key: str | None = None, patch=None) -> dict | None:
            r = c.get(path)
            if r.status_code != 200:
                return None
            text = r.text
            if patch:
                text = json.dumps(patch(r.json()), ensure_ascii=False)
            data[key or path] = {"status": 200, "body": text, "type": r.headers["content-type"].split(";")[0]}
            return r.json() if r.headers["content-type"].startswith("application/json") else None

        get("/api/meta", patch=lambda m: {**m, "snapshot": True, "public_demo": True, "sandbox": False})
        get("/api/health")
        campaigns = get("/api/campaigns") or []
        for item in campaigns:
            slug = item["campaign"]["slug"]
            get(f"/api/campaigns/{slug}")
            get(f"/api/proposals?campaign={slug}", f"/api/proposals?campaign={slug}")
            for lang in LANGS:
                get(f"/api/campaigns/{slug}/explain?lang={lang}")
        for lang in LANGS:
            get(f"/api/regions?lang={lang}")
        if chain == "replay":
            get(f"/api/campaigns/{REPLAY_PACK}/export?format=json")
        for p in get("/api/proposals") or []:
            get(f"/api/proposals/{p['proposal']['id']}")
        get("/api/club")  # the club vote and budget (#/club): the live round of live run 6 (python -m tools club live)
        get("/api/club/demo")  # ... and the DEMO DATA round it falls back to (python -m tools club page)
        get("/api/club/anon")  # #/club/anon: the anonymous round, blind-signed tokens (python -m tools anonvote page)
        get("/api/overpay-status")  # #/ai: the last real Overpay probe (python -m tools overpay-status)
        get("/api/zcg")  # the ZCG grants replay (#/zcg): tools/zcg_replay.py on docs/zcg_replay/grants.json
        # HTTP 402: a server that sells nothing answers a labelled sample (no nonce, no address, no link)
        r = c.get(f"/api/reports/new?campaign={campaigns[0]['campaign']['slug']}&lang=en") if campaigns else None
        if r is not None and r.status_code == 402 and r.json().get("sample") is True:
            data["/api/reports/new"] = {"status": 402, "body": r.text, "type": "application/json"}
        get("/api/report")
        for name in REPORT_FILES:
            get(f"/api/report/{name}")
    def put(key: str, value) -> None:
        data[key] = {"status": 200, "body": json.dumps(value, ensure_ascii=False), "type": "application/json"}

    books = public_books()
    put(PATH_KEY, path_page(books))  # #/path: python -m tools path --json, frozen with its links
    frost = frost_spend()
    if frost is not None:
        put(FROST_KEY, frost)  # the front page's story: the on-chain spend signed 2 of 3 with FROST
    if books is not None:
        put(BOOKS_KEY, books)
        put(PAYBACK_KEY, books["payback"] | {"books": "record"})  # the front page's payback line
        # #/ai, read-only: no quote form, the recorded testnet payments and their reports, the totals
        put("/api/paid-reports/offer", {"enabled": False, "why_off": "snapshot", "recorded": True,
                                        "price_zat": books["price_zat"]})
        put(RECORDED_KEY, recorded_reports(books))
        # the #/ai totals panel shows one amount in ZEC: mainnet only (testnet TAZ is not ZEC; it is in #/books)
        t = books.get("by_network", {}).get("main") or {"orders": 0, "delivered": 0, "received_zat": 0,
                                                           "ai_cost_cents": 0.0}
        put("/api/paid-reports/books", {"reports": t["orders"], "delivered": t["delivered"],
                                        "revenue_zat": t["received_zat"], "ai_cost_cents": t["ai_cost_cents"],
                                        "self_funding": "unknown", "network": "main", "revenue_cents": None})
    return data


PAYBACK_KEY = "/api/paid-reports/payback"
FROST_KEY = "/api/frost-spend"  # what the front page's story reads; only the static snapshot answers it
FROST_RECORD = ROOT / "docs" / "runs" / "frost-spend-testnet.json"


def frost_spend(path: Path = FROST_RECORD) -> dict | None:
    """The first on-chain testnet spend signed 2 of 3 by the treasurers with FROST (docs/FROST.md), from its
    committed record: txid, network, the two signers, block, amount and fee. No signature shares, no keys."""
    try:
        r = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not (isinstance(r.get("txid"), str) and re.fullmatch(r"[0-9a-f]{64}", r["txid"])):
        return None
    signers = [int(x) for x in r.get("signers") or [] if isinstance(x, int)]
    return {"txid": r["txid"], "network": r.get("network", "testnet"), "signers": signers, "threshold": 2,
            "treasurers": 3, "mined_height": r.get("mined_height"), "amount_zat": r.get("amount_zat"),
            "fee_zat": r.get("fee_zat"), "date": r.get("date"), "record": "docs/runs/frost-spend-testnet.json"}
BOOKS_KEY = "/api/paid-reports/ledger"  # what #/books reads; only the static snapshot answers it
RECORDED_KEY = "/api/paid-reports/recorded"  # #/ai in the snapshot: the recorded live testnet reports
RUNS = ROOT / "docs" / "runs"
REPORT_FIELDS = ("campaign", "lang", "source", "backend", "as_of_height", "delivered_at", "charged_cents")


def _report_texts(path: Path = RUNS / "paid-report-live.reports.txt") -> dict[str, dict]:
    """nonce -> fields and text of the reports recorded in full (docs/runs/paid-report-live.reports.txt)."""
    out: dict[str, dict] = {}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for block in raw.split("\n----"):
        head, _, text = block.strip().partition("\n\n")
        f = dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)
        if f.get("nonce"):
            f["text"] = text.strip()
            out[f["nonce"]] = f
    return out


def recorded_reports(books: dict) -> dict:
    """Every paid order of the public books (txid, network, payment time, AI cost, text source), with the
    campaign and language from its memo where the committed testnet export has it
    (docs/runs/live-round.audit.json) and the delivered text where the record has it in full
    (docs/runs/paid-report-live.reports.txt). The nonce (the buyer's code) is never copied."""
    from core import paid_report as pr

    try:
        rows = json.loads((RUNS / "live-round.audit.json").read_text(encoding="utf-8")).get("rows") or []
    except (OSError, ValueError):
        rows = []
    memos = {}
    for r in rows:
        m = pr.parse_paid_memo(r.get("memo_raw")) if r.get("direction") == "in" else None
        if m and isinstance(r.get("txid"), str):
            memos.setdefault(r["txid"], m)
    texts, out = _report_texts(), []
    for o in books.get("orders", []):
        if not o["txids"]:
            continue
        tx = o["txids"][0]
        m = memos.get(tx) or {}
        full = texts.get(m.get("nonce") or "", {})
        item = {"product": o["product"], "campaign": m.get("campaign"), "proposal": m.get("proposal"),
                "lang": m.get("lang"), "network": o["network"], "txid": tx, "paid_at": o["paid_at"],
                "received_zat": o["received_zat"], "charged_cents": o["ai_cost_cents"], "source": o["source"],
                "status": o["status"], "text": full.get("text") or None}
        for k in ("backend", "as_of_height", "delivered_at"):
            if full.get(k):
                item[k] = int(full[k]) if k == "as_of_height" and full[k].isdigit() else full[k]
        out.append(item)
    return {"explorer_tx": books.get("explorer_tx"), "reports": out}


PATH_KEY = "/api/path"  # what #/path reads; only the static snapshot answers it
REPO_URL = "https://github.com/waynescript1-ctrl/ashyq-qor"
# The mainnet sales of the paid AI service, oldest first (docs/MAINNET.md, docs/OVERPAY.md). A sale is shown only if
# the public books have its txid; amount, time, AI cost and text source come from the books. The block is the one
# CipherScan reports (docs/runs/txids-2026-12-20.json); the delivery time only where the service logged it.
MAINNET_SALES = (
    {"txid": "5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a", "block": 3693463, "delivered_s": 15},
    # 20 Dec 2026: Overpay answered upstream_unavailable all day; the checked template report went out, 0 cents of AI
    {"txid": "1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620", "block": 3696446, "delivered_s": None},
    # 20 Dec 2026, Overpay up again: model text; delivered 53 s and 44 s after the block time
    {"txid": "c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4", "block": 3697228, "delivered_s": 53},
    {"txid": "7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682", "block": 3697231, "delivered_s": 44},
)
FIRST_SALE = MAINNET_SALES[0]
_TX_PREFIX = re.compile(r"\b([0-9a-f]{12,64})(?:\.\.\.|\b)")
_BLOCK = re.compile(r"\bblock (\d{1,9})\b")
_FILE = re.compile(r"\b(docs/[A-Za-z0-9_./-]*[A-Za-z0-9_/-])")


def _evidence_line(line: str, txids: list[str]) -> dict:
    """One evidence line of tools path, split for the page: its verdict word, the text, and the full txids,
    blocks and repository files it names. A txid prefix counts only if exactly one known txid has it."""
    word, _, rest = line.strip().partition(" ")
    status = word if word in ("PASS", "FAIL", "SKIP") else ""
    text = rest if status else line.strip()
    tx: list[str] = []
    for m in _TX_PREFIX.finditer(text):
        hits = [t for t in txids if t.startswith(m.group(1))]
        if len(hits) == 1 and hits[0] not in tx:
            tx.append(hits[0])
    files = list(dict.fromkeys(m.group(1).rstrip("/.") for m in _FILE.finditer(text)))
    return {"status": status, "text": text, "txids": tx,
            "blocks": list(dict.fromkeys(int(b) for b in _BLOCK.findall(text))), "files": files}


def path_page(books: dict | None = None) -> dict:
    """python -m tools path --json for the page #/path, run here once (offline, committed records only), with
    each evidence line split into links: txids resolved against the committed export, files as repository paths.
    The mainnet sales come from the public books; they are a separate box, not a step of the path."""
    from core.explorer import DEFAULT_TX
    from tools import path as P

    steps = P.run("en")
    try:
        rows = json.loads(P.LIVE_ROUND_EXPORT.read_text(encoding="utf-8")).get("rows") or []
    except (OSError, ValueError):
        rows = []
    known = list(dict.fromkeys([P.DONATION_TXID, P.REPORT_TXID, P.SEAL_TXID]
                               + [r["txid"] for r in rows if isinstance(r.get("txid"), str)]))
    out_steps = []
    for s in steps:
        # the donor's code and the report buyer's code are private keys to a lookup: the page shows 4 characters
        ev = [e.replace(P.DONOR_CODE, P.DONOR_CODE[:4] + "····").replace(P.REPORT_NONCE, P.REPORT_NONCE[:4] + "····")
              for e in s.evidence]
        item = {"n": s.n, "key": s.key, "status": s.status, "title": s.title,
                "lines": [_evidence_line(e, known) for e in ev]}
        if s.n in P.SEPARATE:
            item["repo"] = P.SEPARATE[s.n][0]
            item["lines"] = []  # the page says it in kk / ru / en; the command's own words are English only
        out_steps.append(item)
    sales = mainnet_sales(books)
    return {"command": "python -m tools path --json", **P.summary(steps), "ok": not P.summary(steps)["failed"],
            "donation": {"txid": P.DONATION_TXID, "amount_zat": P.DONATION_ZAT, "campaign": P.SLUG},
            "repo_url": REPO_URL, "explorer_tx": {"test": DEFAULT_TX["testnet"], "main": DEFAULT_TX["mainnet"]},
            "steps": out_steps, "mainnet_sales": sales, "first_sale": sales[0] if sales else None}


def mainnet_sales(books: dict | None) -> list[dict]:
    """The mainnet sales of MAINNET_SALES that the public books record, oldest first: txid, block and delivery
    time from here, ZEC received, payment time, AI cost and text source from the books. Never an order code."""
    main = [o for o in (books or {}).get("orders", []) if isinstance(o, dict) and o.get("network") == "main"]
    out = []
    for known in MAINNET_SALES:
        hit = next((o for o in main if known["txid"] in (o.get("txids") or [])), None)
        if hit:
            out.append({**known, "network": "main", "received_zat": hit.get("received_zat"),
                        "ai_cost_cents": hit.get("ai_cost_cents"), "paid_at": hit.get("paid_at"),
                        "source": hit.get("source"), "status": hit.get("status")})
    return out


def public_books() -> dict | None:
    """The paid AI service's public accounts (#/books) from the committed testnet record
    (docs/runs/paid-report-books.public.json, written by python -m tools paidreport books --json --public),
    cleaned again on the way in: no nonce, no campaign, no text, no key."""
    from tools.paidreport import PUBLIC_RECORD, load_public

    return load_public(PUBLIC_RECORD)


def build(out: Path, chain: str = "mock") -> dict:
    data = freeze(chain)
    if out.exists():
        shutil.rmtree(out)
    (out / "fonts").mkdir(parents=True)
    web = ROOT / "web"
    for f in web.iterdir():
        if f.is_file():
            shutil.copy2(f, out / f.name)
    for f in (web / "fonts").iterdir():
        shutil.copy2(f, out / "fonts" / f.name)

    # links the page writes as /api/...: point them at files inside the folder
    app = (out / "app.js").read_text(encoding="utf-8")
    app = app.replace('href="/api/proposals?campaign=${encodeURIComponent(state.camp.campaign.slug)}"',
                      'href="api/proposals-${encodeURIComponent(state.camp.campaign.slug)}.json"')
    app = app.replace('href="/api/proposals/${id}"', 'href="api/proposal-${id}.json"')
    app = app.replace('href="/api/', 'href="api/')
    (out / "app.js").write_text(app, encoding="utf-8")

    api = out / "api"
    (api / "report").mkdir(parents=True)
    for key, v in data.items():
        if key.startswith("/api/report/"):
            (api / "report" / key.rsplit("/", 1)[1]).write_text(v["body"], encoding="utf-8", newline="")
        elif key.startswith("/api/proposals?campaign="):
            (api / f"proposals-{key.split('=', 1)[1]}.json").write_text(v["body"], encoding="utf-8")
        elif key.startswith("/api/proposals/"):
            (api / f"proposal-{key.rsplit('/', 1)[1]}.json").write_text(v["body"], encoding="utf-8")

    sample, tamper = (web / "sample-pack.json").read_text(encoding="utf-8").strip(), ""
    pack = data.get(f"/api/campaigns/{REPLAY_PACK}/export?format=json")
    if chain == "replay" and pack:  # the verify page checks the pack of the recorded run, not the demo sample
        sample = pack["body"]
        if REPLAY_TAMPER[0] not in json.loads(sample)["files"]["ledger.csv"]:
            raise SystemExit("replay pack: the first donation moved; update REPLAY_TAMPER in tools/snapshot.py")
        tamper = "window.__SAMPLE_TAMPER__ = " + json.dumps(list(REPLAY_TAMPER)) + ";\n"
        (out / "sample-pack.json").write_text(sample, encoding="utf-8")
    (out / "snapshot-data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "snapshot-data.js").write_text("window.__SNAPSHOT__ = " + json.dumps(data, ensure_ascii=False) + ";\n"
                                        # file:// forbids fetch of a sibling file: the verify page's sample travels in this script
                                        + "window.__SAMPLE_PACK__ = " + sample + ";\n" + tamper, encoding="utf-8")
    (out / "snapshot-shim.js").write_text(SHIM, encoding="utf-8")
    html = (out / "index.html").read_text(encoding="utf-8")
    tag = '<script defer src="i18n.js"></script>'
    if tag not in html:
        raise SystemExit("index.html: the i18n.js script tag moved; update tools/snapshot.py")
    html = html.replace(tag, '<script defer src="snapshot-data.js"></script>\n  <script defer src="snapshot-shim.js"></script>\n  ' + tag, 1)
    # a font preload with crossorigin is refused on file://; the stylesheet loads the same font anyway
    html = re.sub(r'\s*<link rel="preload"[^>]*>', "", html)
    (out / "index.html").write_text(html, encoding="utf-8")
    # the installable page (docs/DEVICES.md): the worker sits next to index.html so its scope is the folder
    missing = [f for f in PWA_FILES if not (out / f).is_file()]
    if missing or 'rel="manifest" href="manifest.webmanifest"' not in html:
        raise SystemExit(f"snapshot: the installable page is incomplete ({', '.join(missing) or 'manifest link'})")
    return data


PWA_FILES = ("manifest.webmanifest", "sw.js", "pwa.js", "icon-192.png", "icon-512.png", "icon-maskable-512.png",
             "apple-touch-icon.png")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools snapshot", description=__doc__.split("\n\n")[0])
    ap.add_argument("--chain", choices=("mock", "replay"), default="mock",
                    help="mock: offline demo data; replay: the recorded live testnet run of 19 Dec 2026 (not live)")
    ap.add_argument("--out", help="output folder (default dist/snapshot, or dist/snapshot-live2 with --chain replay)")
    a = ap.parse_args(argv)
    out = Path(a.out) if a.out else default_out(a.chain)
    data = build(out, a.chain)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"snapshot: {len(data)} frozen answers, {size // 1024} KB in {out}")
    print(f"open {out / 'index.html'} in a browser, or upload the folder to any static host")
    return 0


if __name__ == "__main__":
    sys.exit(main())
