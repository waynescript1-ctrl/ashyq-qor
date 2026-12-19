"""python -m tools paidreport quote|serve|show|books|pay: the paid AI report (docs/OVERPAY.md).

  quote <slug> [--lang ru]          a nonce, the memo, the price and the address to pay (ZIP 321 link)
  serve [--once] [--min-conf N]     watch the service's wallet, order a report for every paid nonce
        [--daily-cap-cents C]       (python -m api with PAID_REPORTS=1 does the same inside the web server)
  show <nonce>                      the report (or its status) as GET /api/reports/<nonce> returns it
  books [--usd-per-zec X]           ZEC received vs AI cost per report and in total: self-funding yes/no
  pay --wallet-url URL --to ADDR --memo M   send the price from a spending zecd wallet (the buyer's side)
  demo [slug]                       the whole flow on the MockChain (DEMO DATA, nothing is paid)

The chain is CHAIN=mock (DEMO DATA) or CHAIN=zecd (ZECD_URL, ZECD_RPC_PASSWORD, FUND_FILE, as the API).
The model is INFERENCE_BACKEND / --backend (overpay with OVERPAY_API_KEY). The book is
data/paid_reports.json (PAID_REPORTS_FILE), read by the API.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from core import inference as inf
from core import paid_report as pr
from core.models import ZAT_PER_ZEC

ROOT = Path(__file__).resolve().parent.parent


def zec(zat: int) -> str:
    return f"{Decimal(zat) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".")


def make_backend(chain: Any = None, db: str | None = None):
    """The app's own Backend (api/backend.py) on the configured chain, with its own database file."""
    from api.backend import Backend, Settings

    s = Settings.from_env()
    s = dataclasses.replace(s, db_path=db or os.environ.get("PAID_REPORT_DB") or str(ROOT / "data" / "paid_report.sqlite"))
    if s.db_path != ":memory:":
        Path(s.db_path).parent.mkdir(parents=True, exist_ok=True)
    return Backend(s, chain=chain)


def report_maker(backend, ai: inf.Backend, env: dict[str, str] | None = None):
    """(slug, lang) -> report: the template from the recomputed audit, reworded by ``ai`` behind the guard."""
    return pr.report_maker(backend.explain, ai, env)


def daily_cap(value: float | None = None) -> float | None:
    """US cents of AI spend per UTC day (--daily-cap-cents or PAID_REPORTS_DAILY_CAP_CENTS); None: no cap."""
    if value is None:
        try:
            value = float(os.environ.get("PAID_REPORTS_DAILY_CAP_CENTS", ""))
        except ValueError:
            return None
    return value if value > 0 else None


def serve_once(backend, ai: inf.Backend, path: Path, *, min_conf: int, env: dict[str, str] | None = None,
               cap_cents: float | None = None) -> list[pr.Event]:
    backend.sync()
    txs = backend.chain.list_transactions()
    campaigns = {c.slug for c in backend.store.list_campaigns()}
    book = pr.load_book(path)
    can = None if cap_cents is None else (lambda: pr.spent_on(book, pr.utc_day()) < cap_cents)
    events = pr.process(book, txs, campaigns=campaigns, make_report=report_maker(backend, ai, env), min_conf=min_conf,
                        can_order=can)
    pr.save_book(path, book)
    return events


def cmd_quote(a: argparse.Namespace) -> int:
    if a.address:
        address = a.address
    elif os.environ.get("CHAIN", "mock").strip().lower() == "zecd":
        from core.chain_zecd import ZecdChain

        address = ZecdChain.from_env().new_address()  # a fresh diversified address of the service's wallet
    else:
        from core.chain_mock import demo_address

        address = demo_address("paid-report")  # DEMO DATA: not backed by a key, never pay it
    q = pr.quote(a.slug, a.lang, address)
    print(f"nonce:   {q['nonce']}\namount:  {zec(q['amount_zat'])} ZEC\naddress: {q['address']}\n"
          f"memo:    {q['memo']}\nlink:    {q['uri']}")
    print(f"then: python -m tools paidreport show {q['nonce']}  (or GET /api/reports/{q['nonce']})")
    return 0


def cmd_serve(a: argparse.Namespace) -> int:
    path = pr.book_path()
    ai = inf.get_backend(a.backend)
    print(f"paid report service: price {zec(pr.load_book(path).get('price_zat') or pr.PRICE_ZAT)} ZEC, "
          f"min {a.min_conf} confirmation(s), model: {ai.name} ({ai.why}), book {path}")
    if ai.call is None or ai.name not in inf.PAID:
        print("note: no paid model configured, reports are the template text (set INFERENCE_BACKEND=overpay)")
    cap = daily_cap(a.daily_cap_cents)
    if cap is not None:
        print(f"daily AI spend cap: {cap:g} US cents (UTC day); over it paid reports wait for the next day")
    backend = make_backend()
    while True:
        try:
            for e in serve_once(backend, ai, path, min_conf=a.min_conf, cap_cents=cap):
                print(e.line(), flush=True)
        except Exception as e:  # noqa: BLE001 - a wallet that is down must not stop the loop; no message text
            print(f"pass failed: {type(e).__name__}", file=sys.stderr, flush=True)
            if a.once:
                return 1
        if a.once:
            return 0
        time.sleep(a.interval)


def cmd_show(a: argparse.Namespace) -> int:
    v = pr.public_view(pr.load_book(pr.book_path()), a.nonce)
    if v is None:
        print("not found: never paid, not seen yet, or a wrong nonce", file=sys.stderr)
        return 1
    for k, val in v.items():
        if k != "text":
            print(f"{k}: {val}")
    if v.get("text"):
        print("\n" + v["text"])
    return 0


def _usd_per_zec(value: float | None) -> float | None:
    if value:
        return value
    try:
        v = float(os.environ.get("INFERENCE_USD_PER_ZEC", ""))
    except ValueError:
        return None
    return v if v > 0 else None


def cmd_books(a: argparse.Namespace) -> int:
    from .explain import fmt_cents, overpay_lines

    book = pr.load_book(pr.book_path())
    rate = _usd_per_zec(a.usd_per_zec)
    b = pr.books(book, rate)
    print(f"paid AI reports: {b['reports']} ({b['delivered']} delivered), price {zec(book.get('price_zat') or pr.PRICE_ZAT)} ZEC")
    for r in b["rows"]:
        m = "" if r["margin_cents"] is None else f", margin {fmt_cents(abs(r['margin_cents']))} cents" + (
            "" if r["margin_cents"] >= 0 else " LOSS")
        print(f"  {r['nonce']} {r['campaign']} {r['lang']} {r['status']:<16} received {zec(r['received_zat'])} ZEC, "
              f"AI cost {fmt_cents(r['charged_cents'])} cents ({r['source'] or '-'}){m}")
    print(f"revenue: {zec(b['revenue_zat'])} ZEC; AI cost: {fmt_cents(b['ai_cost_cents'])} US cents "
          f"(= ${b['ai_cost_cents'] / 100:.6f})")
    if rate:
        print(f"at {rate:g} USD per ZEC: revenue {fmt_cents(b['revenue_cents'])} cents, margin "
              f"{fmt_cents(b['margin_cents'])} cents; self-funding: {b['self_funding']}")
        print("  (testnet TAZ has no market price: the rate values it as if it were ZEC)")
    else:
        print("self-funding: unknown, give --usd-per-zec or INFERENCE_USD_PER_ZEC to compare ZEC with cents")
    if a.from_overpay:
        for line in overpay_lines(inf.month_now(), b["ai_cost_cents"]):
            print(line)
    print(pr.CREDITS_NOTE)
    return 0


def cmd_pay(a: argparse.Namespace) -> int:
    """The buyer's side, for the live run: send the price with the memo from a spending zecd wallet."""
    from core.chain_zecd import INFRA_DIR, ZecdRpc, _read_env_file, send_with_memo

    if pr.parse_report_memo(a.memo) is None:
        print("the memo must be 'AQ1 RPT <slug> <lang> <nonce>' (python -m tools paidreport quote)", file=sys.stderr)
        return 2
    pw = os.environ.get("ZECD_RPC_PASSWORD") or _read_env_file(INFRA_DIR / ".env").get("ZECD_RPC_PASSWORD")
    if not pw:
        print("ZECD_RPC_PASSWORD is not set (env or the infra env file)", file=sys.stderr)
        return 2
    rpc = ZecdRpc(a.wallet_url, os.environ.get("ZECD_RPC_USER", "zec"), pw, timeout=240)
    txid = send_with_memo(rpc, a.to, a.amount_zat, a.memo)
    print(f"sent {zec(a.amount_zat)} ZEC, txid {txid}")
    return 0


def cmd_demo(a: argparse.Namespace) -> int:
    """The whole flow on the MockChain (DEMO DATA, nothing is paid): quote, pay, confirm, deliver, books."""
    import tempfile

    from core.chain_mock import MockChain

    chain = MockChain()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / pr.BOOK_FILE
        ai = inf.get_backend(a.backend)
        backend = make_backend(chain, ":memory:")
        q = pr.quote(a.slug, a.lang, chain.campaigns[0].address)
        print(f"[DEMO DATA, MockChain] quote: {q['memo']} for {zec(q['amount_zat'])} ZEC")
        chain.add_tx("in", q["amount_zat"], q["memo"])
        for e in serve_once(backend, ai, path, min_conf=1):
            print("  " + e.line())
        chain.mine()
        for e in serve_once(backend, ai, path, min_conf=1):
            print("  " + e.line())
        chain.add_tx("in", q["amount_zat"], q["memo"], mined=True)  # the same memo paid twice
        for e in serve_once(backend, ai, path, min_conf=1):
            print("  " + e.line())
        v = pr.public_view(pr.load_book(path), q["nonce"])
        print(f"report {q['nonce']} ({v['source']}): {v['text']}")
        b = pr.books(pr.load_book(path), _usd_per_zec(None))
        print(f"books [DEMO DATA: these payments are MockChain rows, not real]: revenue {zec(b['revenue_zat'])} ZEC, "
              f"AI cost {b['ai_cost_cents']} cents, self-funding: {b['self_funding']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools paidreport", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quote", help="nonce, memo, price and address to pay")
    q.add_argument("slug")
    q.add_argument("--lang", choices=pr.LANGS, default="en")
    q.add_argument("--address", help="pay to this address (default: a fresh one from the service's wallet)")
    s = sub.add_parser("serve", help="watch the wallet and deliver paid reports")
    s.add_argument("--once", action="store_true", help="one pass, then exit")
    s.add_argument("--interval", type=float, default=20.0)
    s.add_argument("--min-conf", type=int, default=pr.MIN_CONF)
    s.add_argument("--backend", choices=inf.BACKENDS, help="who rewords (default: INFERENCE_BACKEND or none)")
    s.add_argument("--daily-cap-cents", type=float, help="stop ordering for the UTC day once the model charged this "
                                                         "many US cents (default PAID_REPORTS_DAILY_CAP_CENTS, none)")
    sh = sub.add_parser("show", help="one report by nonce")
    sh.add_argument("nonce")
    b = sub.add_parser("books", help="revenue vs AI cost, self-funding yes/no")
    b.add_argument("--usd-per-zec", type=float)
    b.add_argument("--from-overpay", action="store_true", help="also read the Overpay account (GET only)")
    p = sub.add_parser("pay", help="send the price from a spending zecd wallet (live run)")
    p.add_argument("--wallet-url", required=True, help="the buyer's zecd RPC, e.g. http://127.0.0.1:18242/")
    p.add_argument("--to", required=True)
    p.add_argument("--memo", required=True)
    p.add_argument("--amount-zat", type=int, default=pr.PRICE_ZAT)
    d = sub.add_parser("demo", help="the whole flow on the MockChain (DEMO DATA)")
    d.add_argument("slug", nargs="?", default="auyl-mektep")
    d.add_argument("--lang", choices=pr.LANGS, default="en")
    d.add_argument("--backend", choices=inf.BACKENDS)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    return {"quote": cmd_quote, "serve": cmd_serve, "show": cmd_show, "books": cmd_books, "pay": cmd_pay,
            "demo": cmd_demo}[a.cmd](a)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
