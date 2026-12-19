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
    with TestClient(create_app(Settings(db_path=":memory:", chain=chain, rate_limit=False), run_sync_loop=False)) as c:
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
        get("/api/zcg")  # the ZCG grants replay (#/zcg): tools/zcg_replay.py on docs/zcg_replay/grants.json
        get("/api/report")
        for name in REPORT_FILES:
            get(f"/api/report/{name}")
    books = public_books()
    if books is not None:
        data[BOOKS_KEY] = {"status": 200, "body": json.dumps(books, ensure_ascii=False), "type": "application/json"}
    return data


BOOKS_KEY = "/api/paid-reports/ledger"  # what #/books reads; only the static snapshot answers it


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
    return data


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
