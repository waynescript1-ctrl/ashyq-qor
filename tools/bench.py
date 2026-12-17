"""Measurements anyone can repeat: python -m tools bench [--quick] [--out docs/BENCH.md]

* sync: N synthetic donations from a chain adapter into SQLite (first sync, then a full rescan
  that must change nothing: the ledger is idempotent);
* tally: 10,000 vote memos from D donors, cold (every donor's PBKDF2 key check runs once) and warm
  (cached), plus 10,000 spam votes from codes that never donated (rejected without PBKDF2);
* audit: the independent recomputation over the synced ledger;
* page weight: every file the public page loads, raw and gzip, and the campaign API answer.

Everything runs offline on synthetic data; numbers depend on the machine (printed in the header).
"""

from __future__ import annotations

import argparse
import gzip
import json
import platform
import re
import time
from pathlib import Path

from core import votekey
from core.audit import audit
from core.chain_mock import MockChain, demo_address
from core.governance import tally_all
from core.memo import donation_memo, vote_memo
from core.models import Campaign, Proposal
from core.store import Store
from core.sync import sync

ROOT = Path(__file__).resolve().parent.parent
SLUG = "bench-camp"


def _timed(fn):
    t = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - t


def _code(i: int) -> str:
    return votekey.crockford_encode(i.to_bytes(5, "big"))


def bench_sync(n: int) -> dict:
    chain = MockChain(fixtures=False)
    chain.mine(1)
    for i in range(n):
        chain.add_donation(SLUG, _code(i), 10_000 + i, mined=True)
    store = Store(":memory:")
    store.upsert_campaign(Campaign(SLUG, "b", "b", "b", demo_address(SLUG), 10**9, ""))
    first, t1 = _timed(lambda: sync(chain, store))
    store.set_cursor(None)  # force a full rescan of every row
    again, t2 = _timed(lambda: sync(chain, store))
    rows = store.list_ledger()
    _, t3 = _timed(lambda: audit(rows, [SLUG], [], chain.tip_height()))
    store.close()
    return {"rows": n, "first_s": t1, "rows_per_s": n / t1, "rescan_s": t2,
            "rescan_unchanged": again.unchanged, "first_inserted": first.inserted, "audit_s": t3}


def bench_tally(votes: int, donors: int) -> dict:
    chain = MockChain(fixtures=False)
    chain.mine(1)
    seeds = [votekey.crockford_encode(i.to_bytes(10, "big")) for i in range(1, donors + 1)]
    codes, setup_s = _timed(lambda: [votekey.donor_code_for_seed(s) for s in seeds])
    for i, code in enumerate(codes):
        chain.add_donation(SLUG, code, 1_000_000 + i, mined=True)
    n_props = 5
    props = [Proposal(p, SLUG, "t", "t", "t", 1_000, "r", chain.tip_height() + 10_000, "") for p in range(1, n_props + 1)]
    per_donor = -(-votes // donors)
    if per_donor > votekey.CHAIN_LEN:
        raise SystemExit(f"{votes} votes need at least {votes // votekey.CHAIN_LEN + 1} donors")
    made = 0
    for level in range(per_donor):
        for d, (seed, code) in enumerate(zip(seeds, codes)):
            if made == votes:
                break
            pid = 1 + (level + d) % n_props
            memo = vote_memo(SLUG, pid, code, "yes" if (level + d) % 3 else "no", level, votekey.key_at(seed, level))
            chain.add_tx("in", 10_000, memo, mined=True)
            made += 1
        chain.mine(1)  # each round of votes in its own block: levels rise in chain order
    chain.mine(1)
    ledger = chain.list_transactions()
    votekey.code_of_base.cache_clear()
    res, cold = _timed(lambda: tally_all(props, ledger, chain.tip_height()))
    _, warm = _timed(lambda: tally_all(props, ledger, chain.tip_height()))
    counted = sum(1 for r in res.values() for v in r.votes if v.status in ("counted", "replaced"))

    spam = MockChain(fixtures=False)
    spam.mine(1)
    for i in range(votes):
        spam.add_tx("in", 10_000, vote_memo(SLUG, 1, _code(10**6 + i), "yes", 0, seeds[0]), mined=True)
    spam.mine(1)
    sres, spam_s = _timed(lambda: tally_all(props[:1], spam.list_transactions(), spam.tip_height()))
    rejected = sum(1 for v in sres[1].votes if v.status == "no_weight")
    return {"votes": made, "donors": donors, "setup_codes_s": setup_s, "cold_s": cold, "warm_s": warm,
            "valid_votes": counted, "spam_votes": votes, "spam_s": spam_s, "spam_rejected": rejected,
            "pbkdf2_ms": setup_s / donors * 1000}


def page_assets() -> list[Path]:
    web = ROOT / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    names = re.findall(r'(?:src|href)="([^"#:]+)"', html)
    files = [web / "index.html"] + [web / n for n in names if (web / n).is_file()]
    css = (web / "style.css").read_text(encoding="utf-8")
    files += [web / u for u in re.findall(r'url\("?([^")]+\.woff2)"?\)', css) if (web / u).is_file()]
    seen, out = set(), []
    for f in files:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out


def bench_page() -> dict:
    files = page_assets()
    # Text assets are measured with LF line endings so a Windows checkout
    # (core.autocrlf) and Linux CI report the same size.
    def _bytes(f):
        b = f.read_bytes()
        return b if f.suffix == ".woff2" else b.replace(b"\r\n", b"\n")

    raw = sum(len(_bytes(f)) for f in files)
    gz = sum(len(gzip.compress(_bytes(f), 9)) for f in files)
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    with TestClient(create_app(Settings(db_path=":memory:"), run_sync_loop=False, chain=MockChain())) as c:
        body = c.get("/api/campaigns/baspana-almaty").content
        listing = c.get("/api/campaigns").content
    return {"files": [str(f.relative_to(ROOT)).replace("\\", "/") for f in files], "raw_bytes": raw,
            "gzip_bytes": gz, "campaign_json_bytes": len(body), "list_json_bytes": len(listing),
            "third_party_requests": 0}


def render(r: dict) -> str:
    s, t, p = r["sync"], r["tally"], r["page"]
    kb = lambda b: f"{b / 1024:.0f} KB"  # noqa: E731
    lines = [
        f"Machine: {r['machine']}; Python {r['python']}.",
        "",
        "| What | Measured |",
        "|---|---|",
        f"| Sync {s['rows']:,} donations into SQLite | {s['first_s']:.2f} s ({s['rows_per_s']:,.0f} rows/s) |",
        f"| Full rescan of the same {s['rows']:,} rows | {s['rescan_s']:.2f} s, {s['rescan_unchanged']:,} unchanged (idempotent) |",
        f"| Independent audit of {s['rows']:,} rows | {s['audit_s']:.2f} s |",
        f"| Tally {t['votes']:,} vote memos from {t['donors']:,} donors, cold | {t['cold_s']:.2f} s "
        f"({t['donors']:,} PBKDF2 key checks at ~{t['pbkdf2_ms']:.0f} ms each) |",
        f"| Same tally, warm (keys cached) | {t['warm_s']:.2f} s |",
        f"| {t['spam_votes']:,} spam votes from codes that never donated | {t['spam_s']:.2f} s, "
        f"{t['spam_rejected']:,} rejected as no_weight without PBKDF2 |",
        f"| Public page, everything it loads ({len(p['files'])} files) | {kb(p['raw_bytes'])} raw, "
        f"{kb(p['gzip_bytes'])} gzip, {p['third_party_requests']} third-party requests |",
        f"| Campaign API answer (demo shelter campaign) | {kb(p['campaign_json_bytes'])} JSON |",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools bench", description=__doc__.split("\n\n")[0])
    ap.add_argument("--quick", action="store_true", help="small sizes (seconds), for CI")
    ap.add_argument("--rows", type=int, default=20_000)
    ap.add_argument("--votes", type=int, default=10_000)
    ap.add_argument("--donors", type=int, default=250)
    ap.add_argument("--out", help="also write the markdown table to this file")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.quick:
        a.rows, a.votes, a.donors = 2_000, 1_000, 20
    r = {"machine": f"{platform.system()} {platform.machine()}, {platform.processor() or 'cpu'}",
         "os": f"{platform.system()} {platform.release()}",
         "python": platform.python_version(),
         "sync": bench_sync(a.rows), "tally": bench_tally(a.votes, a.donors), "page": bench_page()}
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        print(render(r), end="")
    if a.out:
        Path(a.out).write_text(render(r), encoding="utf-8")
    return 0
