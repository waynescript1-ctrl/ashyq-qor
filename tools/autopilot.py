"""python -m tools autopilot: the fund's books and the paid-report service, unattended, on TESTNET (docs/OVERPAY.md#runs-itself).

One cycle runs five steps in order and logs each one with its time and result; a step that fails is logged
and the next one still runs, so a wallet that is down for a minute does not stop the loop:

  fund      sync the testnet fund's watch-only wallet: tip, money raised, balance, rows
  orders    read paid-report payments and deliver every fully paid order; the model is Overpay
            (INFERENCE_BACKEND=overpay, key from infra/secrets) with its model fallback, and the checked
            template when Overpay rejects every model
  recount   recompute the audit from the wallet's rows: N of M checks PASS
  credits   read the Overpay credits balance and decide a reload from what the service earned
            (autoreload, DRY RUN: it decides and logs, it creates no order and pays nothing)
  status    write the cycle as JSON (--status, default data/autopilot.status.json)

  python -m tools autopilot --once
  python -m tools autopilot --loop --cycles 6 --every 90 --log docs/runs/autopilot-2026-12-20.txt

Testnet only: mainnet and port 18282 (the mainnet watch-only wallet) are refused. The wallet is
receive-only (core.paid_report.receive_only). No key is printed or written to the log or the status file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
STEPS = ("fund", "orders", "recount", "credits", "status")
MAINNET_WATCH_PORT = 18282

Step = Callable[[], tuple[str, str]]  # -> ("ok" | "skip" | "fail", one line of detail)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def run_cycle(n: int, steps: list[tuple[str, Step]], log: Callable[[str], None],
              clock: Callable[[], float] = time.monotonic, stamp: Callable[[], str] = now_utc,
              holder: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run each step once, in order. An exception is a ``fail`` with its type only (never its text: it may
    carry a URL or an RPC answer); the next step still runs. ``holder["cycle"]`` is the result being filled,
    so a later step (status) can write the steps done so far."""
    out: dict[str, Any] = {"cycle": n, "at": stamp(), "steps": []}
    if holder is not None:
        holder["cycle"] = out
    for name, fn in steps:
        t0 = clock()
        try:
            status, detail = fn()
        except Exception as e:  # noqa: BLE001 - one step down must not stop the loop
            status, detail = "fail", f"{type(e).__name__}"
        if status not in ("ok", "skip", "fail"):
            status, detail = "fail", f"bad step status {status!r}"
        ms = int((clock() - t0) * 1000)
        out["steps"].append({"step": name, "status": status, "detail": detail, "ms": ms})
        log(f"{stamp()} cycle {n} {name:<8} {status:<4} {detail} ({ms} ms)")
    out["ok"] = all(s["status"] != "fail" for s in out["steps"])
    return out


def write_status(path: Path, cycle: dict[str, Any]) -> None:
    """The last cycle, written atomically (a reader never sees half a file)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".autopilot.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cycle, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def refuse_mainnet(env: dict[str, str]) -> str | None:
    """Why this environment must not run, or None."""
    for k in ("ZECD_URL", "PAYMENT_ZECD_URL"):
        if env.get(k) and urlsplit(env[k]).port == MAINNET_WATCH_PORT:
            return f"refused: {k} is port {MAINNET_WATCH_PORT}, the mainnet watch-only wallet"
    if env.get("ZCASH_NETWORK", "testnet").strip().lower() in ("main", "mainnet"):
        return "refused: the autopilot runs on testnet only (ZCASH_NETWORK=mainnet is set)"
    return None


def testnet_env(env: dict[str, str]) -> dict[str, str]:
    """The fund-2 testnet service (the same defaults as ``trylive --testnet``), with its own database and book."""
    return {"CHAIN": "zecd", "ZECD_URL": env.get("ZECD_URL") or "http://127.0.0.1:18272/", "ZCASH_NETWORK": "testnet",
            "FUND_FILE": env.get("FUND_FILE") or str(ROOT / "infra" / "fund2.json"),
            "PAID_REPORTS": "1",
            "PAID_REPORT_DB": env.get("PAID_REPORT_DB") or str(ROOT / "data" / "autopilot.testnet.sqlite"),
            "PAID_REPORTS_FILE": env.get("PAID_REPORTS_FILE") or str(ROOT / "data" / "paid_reports.autopilot.test.json")}


def _zec(zat: int) -> str:
    return f"{zat / 1e8:.8f}".rstrip("0").rstrip(".")


# events listed one by one in the orders line (paid, waiting and before_book are counted only)
OUTCOME_KINDS = ("overpaid", "underpaid", "duplicate", "conflict", "unknown_campaign", "unknown_proposal", "expired",
                 "no_memo", "bad_memo", "held", "error")


def order_summary(events: list[Any], book: dict[str, Any]) -> str:
    """One line: how many payments and deliveries this pass, and for each delivery where its text came from
    (model and charge, or the template with the Overpay rejections that led to it)."""
    if not events:
        return "no new payment"
    kinds: dict[str, int] = {}
    for e in events:
        kinds[e.kind] = kinds.get(e.kind, 0) + 1
    parts = [", ".join(f"{k} {v}" for k, v in sorted(kinds.items()))]
    reports = book.get("reports") or {}
    for e in events:
        if e.kind in OUTCOME_KINDS:  # what happened to a payment that got no report, or got one and more
            parts.append(f"{e.kind} {e.nonce or '-'} tx {e.txid[:12]}: {e.detail}")
        if e.kind != "delivered":
            continue
        r = reports.get(e.nonce) or {}
        rej = [x for a in (r.get("attempts") or []) for x in (a.get("rejections") or [])]
        rej_line = (f"; Overpay rejected {len(rej)} model order(s): "
                    + ", ".join(sorted({str(x.get('reason_code')) for x in rej}))) if rej else ""
        tx = (e.txid or next(iter(r.get("txids") or []), ""))[:12]
        parts.append(f"{e.nonce} tx {tx}: text {r.get('source', '?')}, AI {r.get('charged_cents') or 0} cents"
                     + rej_line)
    return "; ".join(parts)


def book_line(book: dict[str, Any]) -> str:
    """How the book starts: after a block (it never delivers what an earlier book served), new, or an older book."""
    if book.get("start_height") is not None:
        return f", book starts after block {book['start_height']}, price {book.get('price_zat')} zat"
    if not book.get("payments") and not book.get("reports"):
        return ", new book: it will start after the wallet's tip"
    return ""


class Live:
    """The real steps against the testnet wallet, the paid-report book and Overpay."""

    def __init__(self, a: argparse.Namespace):
        from core import autoreload as ar
        from core import inference as inf
        from tools import paidreport as P

        self.a, self.ar, self.P = a, ar, P
        key = ar.read_key(a.key_file) if a.backend == "overpay" else ""
        ai_env = dict(os.environ) | ({"OVERPAY_API_KEY": key} if key else {})
        self.ai = inf.get_backend(a.backend, ai_env)
        self.credits = ar.HttpCredits(os.environ.get("OVERPAY_BASE_URL") or "https://overpay.com", key) if key else None
        self.backend = P.make_backend()
        from core import paid_report as pr

        self.pr = pr
        self.book_path = pr.book_path()
        self.network = pr.payment_network()
        if self.network == "main":
            raise SystemExit("refused: the autopilot runs on testnet only")
        if a.price_zat and not self.book_path.exists():  # a new book only: a book keeps the price it was opened at
            pr.save_book(self.book_path, pr.empty_book(int(a.price_zat)))
        P.start_guard(self.backend, self.network, self.book_path)
        self.last: dict[str, Any] = {}

    def fund(self) -> tuple[str, str]:
        self.backend.sync()
        if self.backend.last_error:
            return "fail", f"wallet sync failed ({self.backend.last_error})"
        a = self.backend._audit()
        f = a.fund
        return "ok", (f"tip {self.backend.store.get_tip()}, {len(a.slugs)} campaigns, raised {_zec(f.raised_zat)} TAZ "
                      f"in {f.donations} donations, spent {_zec(f.spent_zat)}, balance {_zec(f.balance_zat)}, "
                      f"{f.rows} rows")

    def orders(self) -> tuple[str, str]:
        cap = self.P.daily_cap(self.a.daily_cap_cents)
        start = self.a.since_height if self.a.since_height is not None else self.backend.store.get_tip()
        events = self.P.serve_once(self.backend, self.ai, self.book_path, min_conf=self.a.min_conf, cap_cents=cap,
                                   network=self.network, new_book_from=start)
        book = self.pr.load_book(self.book_path)
        bad = [e for e in events if e.kind == "error"]
        return ("fail" if bad else "ok"), f"model {self.ai.name}: " + order_summary(events, book)

    def recount(self) -> tuple[str, str]:
        a = self.backend._audit()
        passed = sum(1 for _, ok, _ in a.checks if ok)
        failed = [name for name, ok, _ in a.checks if not ok]
        return ("ok" if a.ok else "fail"), (f"{passed} of {len(a.checks)} checks PASS at height {a.as_of}"
                                            + (f"; FAIL: {', '.join(failed[:5])}" if failed else ""))

    def credits_step(self) -> tuple[str, str]:
        if self.credits is None:
            return "skip", f"no Overpay key in infra/secrets/{self.a.key_file}"
        book = self.pr.load_book(self.book_path)
        t = self.ar.tick(book, self.ar.empty_ledger(self.network), self.credits, network=self.network,
                         policy=self.ar.Policy(), now=datetime.now(timezone.utc), usd_per_zec=self.a.usd_per_zec,
                         dry_run=True)
        bal = t.numbers.get("balance_cents")
        return "ok", (f"Overpay credits {bal} cents; earned {_zec(int(t.numbers.get('earned_zat') or 0))} TAZ; "
                      f"reload decision (dry run): {t.action}" + (f" - {t.reasons[0]}" if t.reasons else ""))

    def steps(self, status_path: Path, holder: dict[str, Any]) -> list[tuple[str, Step]]:
        def status() -> tuple[str, str]:
            cur = holder["cycle"]
            write_status(status_path, cur | {"ok": all(s["status"] != "fail" for s in cur["steps"])})
            return "ok", f"wrote {status_path.name}"

        return [("fund", self.fund), ("orders", self.orders), ("recount", self.recount),
                ("credits", self.credits_step), ("status", status)]


def loop(make_steps: Callable[[dict[str, Any]], list[tuple[str, Step]]], *, cycles: int, every: float,
         log: Callable[[str], None], sleep: Callable[[float], None] = time.sleep) -> list[dict[str, Any]]:
    """``cycles`` cycles (0 = until stopped), ``every`` seconds apart. ``make_steps`` gets a holder whose
    ``cycle`` is the cycle being run, so the status step can write it."""
    out, n = [], 0
    while cycles <= 0 or n < cycles:
        n += 1
        if n > 1:
            sleep(every)
        holder: dict[str, Any] = {}
        out.append(run_cycle(n, make_steps(holder), log, holder=holder))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools autopilot", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    m = p.add_mutually_exclusive_group(required=True)
    m.add_argument("--once", action="store_true", help="one cycle")
    m.add_argument("--loop", action="store_true", help="cycle every --every seconds, --cycles times (0: until stopped)")
    p.add_argument("--cycles", type=int, default=0)
    p.add_argument("--every", type=float, default=90.0)
    p.add_argument("--backend", default=os.environ.get("INFERENCE_BACKEND", "overpay"),
                   choices=("none", "overpay", "http", "local"))
    p.add_argument("--key-file", default=os.environ.get("OVERPAY_KEY_FILE", "overpay2.key"))
    p.add_argument("--min-conf", type=int, default=1)
    p.add_argument("--daily-cap-cents", type=float, default=50.0)
    p.add_argument("--usd-per-zec", type=float, help="ZEC price for the reload decision (default: none, it then says so)")
    p.add_argument("--since-height", type=int,
                   help="a NEW book serves payments mined after this block (default: the wallet's tip at the first "
                        "cycle, so a new book never delivers again what an earlier book served); an existing book "
                        "keeps the block it started from")
    p.add_argument("--price-zat", type=int,
                   help="the price of a NEW book in zatoshi (default 100000, 0.001); an existing book keeps its price")
    p.add_argument("--status", default=str(ROOT / "data" / "autopilot.status.json"))
    p.add_argument("--log", help="also append every line to this file")
    a = p.parse_args(argv)

    if (why := refuse_mainnet(dict(os.environ))):
        print(why, file=sys.stderr)
        return 2
    os.environ.update(testnet_env(dict(os.environ)))
    logf = open(a.log, "a", encoding="utf-8") if a.log else None  # noqa: SIM115 - closed below

    def log(line: str) -> None:
        print(line, flush=True)
        if logf:
            logf.write(line + "\n")
            logf.flush()

    try:
        live = Live(a)
    except SystemExit as e:
        log(f"{now_utc()} {e}")
        return 2
    except Exception as e:  # noqa: BLE001 - e.g. the wallet is down at start: the type only
        log(f"{now_utc()} refused to start ({type(e).__name__})")
        return 2
    log(f"{now_utc()} autopilot on {live.pr.network_label(live.network)}: wallet {os.environ['ZECD_URL']}, "
        f"book {Path(os.environ['PAID_REPORTS_FILE']).name}, model {live.ai.name} ({live.ai.why}), "
        f"credits {'Overpay (read only)' if live.credits else 'not read'}" + book_line(live.pr.load_book(live.book_path)))
    status_path = Path(a.status)
    res = loop(lambda h: live.steps(status_path, h), cycles=1 if a.once else a.cycles, every=a.every, log=log)
    if logf:
        logf.close()
    return 0 if all(r["ok"] for r in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
