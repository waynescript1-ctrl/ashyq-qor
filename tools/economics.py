"""python -m tools economics: what one paid AI report costs and earns, from the public books and a dated rate.

Inputs, all committed: the public books (docs/runs/paid-report-books.public.json: every paid order with the
AI cents Overpay charged) and the ZEC rate read on 2026-12-20 (docs/runs/zec-kzt.rate.json: tenge and US
dollars per ZEC from one reading). Nothing is assumed about buyers: the output is per report, plus how many
reports a given monthly fixed cost needs. The network fee is paid by the buyer, so the service's cost per
report is the AI charge only (0 when Overpay rejected every model and the template went out).

  python -m tools economics                 per-report table and break-even
  python -m tools economics --fixed-kzt 20000 --fixed-kzt 50000
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BOOKS = ROOT / "docs" / "runs" / "paid-report-books.public.json"
RATE = ROOT / "docs" / "runs" / "zec-kzt.rate.json"
ZAT_PER_ZEC = 100_000_000


def load_rate(path: Path = RATE) -> dict[str, Any]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    kzt, usd = d.get("kzt_per_zec"), d.get("usd_per_zec")
    for v in (kzt, usd):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            raise ValueError("the rate file needs kzt_per_zec and usd_per_zec from one dated reading")
    return {"kzt_per_zec": float(kzt), "usd_per_zec": float(usd), "date": d.get("date"),
            "kzt_per_usd": float(kzt) / float(usd)}


def unit_economics(orders: list[dict[str, Any]], price_zat: int, kzt_per_zec: float, usd_per_zec: float) -> dict[str, Any]:
    """Per report: price in ZEC, tenge and US cents; AI cost (mean and max of the orders that called a model)
    in cents and tenge; margin; and the ZEC price below which the worst order would not cover its AI."""
    paid = [o for o in orders if o.get("calls", 0) > 0]
    cents = [float(o.get("ai_cost_cents") or 0) for o in paid]
    mean_c = sum(cents) / len(cents) if cents else 0.0
    max_c = max(cents) if cents else 0.0
    zec = price_zat / ZAT_PER_ZEC
    kzt_per_usd = kzt_per_zec / usd_per_zec
    price_kzt, price_cents = zec * kzt_per_zec, zec * usd_per_zec * 100
    return {"price_zat": price_zat, "price_kzt": round(price_kzt, 2), "price_cents": round(price_cents, 2),
            "model_orders": len(paid), "ai_mean_cents": round(mean_c, 4), "ai_max_cents": round(max_c, 4),
            "ai_mean_kzt": round(mean_c / 100 * kzt_per_usd, 2), "ai_max_kzt": round(max_c / 100 * kzt_per_usd, 2),
            "margin_mean_kzt": round(price_kzt - mean_c / 100 * kzt_per_usd, 2),
            "margin_worst_kzt": round(price_kzt - max_c / 100 * kzt_per_usd, 2),
            "ai_share_mean_pct": round(mean_c / price_cents * 100, 2) if price_cents else None,
            "breakeven_usd_per_zec": round(max_c / 100 / zec, 2) if zec else None}


def break_even_reports(fixed_kzt: float, margin_kzt: float) -> int | None:
    """Reports a month needed to cover ``fixed_kzt`` at ``margin_kzt`` each; None if a report loses money."""
    if fixed_kzt < 0:
        raise ValueError("fixed cost must be >= 0")
    if margin_kzt <= 0:
        return None
    return math.ceil(fixed_kzt / margin_kzt) if fixed_kzt else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools economics", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--fixed-kzt", type=float, action="append",
                   help="a monthly fixed cost in tenge to break even on (repeatable; default 5000 and 20000)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    books = json.loads(BOOKS.read_text(encoding="utf-8"))
    rate = load_rate()
    u = unit_economics(books["orders"], int(books["price_zat"]), rate["kzt_per_zec"], rate["usd_per_zec"])
    fixed = a.fixed_kzt or [5000.0, 20000.0]
    be = {f: break_even_reports(f, u["margin_worst_kzt"]) for f in fixed}
    if a.json:
        print(json.dumps({"rate": rate, "unit": u, "break_even_reports": {str(k): v for k, v in be.items()}}, indent=1))
        return 0
    print(f"rate {rate['date']}: 1 ZEC = {rate['kzt_per_zec']:,.0f} KZT = {rate['usd_per_zec']} USD "
          f"({rate['kzt_per_usd']:.1f} KZT per USD, same reading)")
    print(f"price per report: {u['price_zat']} zat = {u['price_kzt']} KZT = {u['price_cents']} US cents")
    print(f"AI per report ({u['model_orders']} orders that called a model, public books): mean {u['ai_mean_cents']} "
          f"cents = {u['ai_mean_kzt']} KZT, worst {u['ai_max_cents']} cents = {u['ai_max_kzt']} KZT "
          f"({u['ai_share_mean_pct']} % of the price on average)")
    print(f"margin per report: {u['margin_mean_kzt']} KZT on average, {u['margin_worst_kzt']} KZT at the worst order")
    print(f"a report pays for its AI while ZEC is above {u['breakeven_usd_per_zec']} USD (worst order)")
    for f, n in be.items():
        print(f"a monthly fixed cost of {f:,.0f} KZT (hypothetical, none is recorded) needs {n} reports a month")
    from tools.snapshot import MAINNET_SALES  # the mainnet sales on record (docs/MAINNET.md), oldest first

    n = len(MAINNET_SALES)
    words = {1: "one mainnet sale", 2: "two mainnet sales"}.get(n, f"{n} mainnet sales")
    print(f"buyers: {words} and our own testnet orders so far; no outside demand is assumed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
