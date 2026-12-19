"""python -m tools treasury: ask for an Overpay credits reload paid from ZEC the service earned (docs/OVERPAY.md).

  treasury [--live | --balance-cents C] [--deposit-address A]   read the books and the credits balance, apply
                                    the policy, write a reload REQUEST (ZIP 321 link + memo) to the ledger
  treasury --dry-run ...            the same decision, nothing written
  treasury --confirm TXID [--request ID] [--offline]   record that the treasurer paid it: checked on chain
                                    through the watch-only wallet when it sees the tx, else marked unverified
  treasury --public                 the credits line of #/books as JSON (no address, memo or link)

Policy flags: --threshold-cents (200), --reload-zec (0.05), --day-cap-zec (0.1), --day-cap-count (1),
--usd-per-zec (or INFERENCE_USD_PER_ZEC: checks Overpay's $1 minimum). The book is the paid-report book
(PAID_REPORTS_FILE); the ledger is data/treasury.json (TREASURY_FILE). --live calls only GETs on Overpay
(OVERPAY_API_KEY): the credits balance and the standing deposit address. Nothing here sends ZEC or orders
anything: the server has no spending key, the treasurer pays the link from their own wallet.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core import paid_report as pr
from core import treasury as tr
from core.models import ZAT_PER_ZEC


def _zat(value: str) -> int:
    try:
        d = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not an amount: {value!r}") from None
    z = d * ZAT_PER_ZEC
    if not d.is_finite() or d <= 0 or z != z.to_integral_value():
        raise argparse.ArgumentTypeError(f"amount must be > 0 with at most 8 decimals: {value!r}")
    return int(z)


def _zec(zat: int) -> str:
    return f"{Decimal(int(zat)) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".")


def _rate(value: float | None) -> float | None:
    if value is None:
        try:
            value = float(os.environ.get("INFERENCE_USD_PER_ZEC", "") or "nan")
        except ValueError:
            return None
    return value if value == value and value > 0 else None


def confirm_chain(offline: bool) -> tuple[Any, str]:
    """(chain, why): the service's watch-only wallet behind receive_only, or (None, why it is offline)."""
    if offline:
        return None, "offline (--offline): recorded as unverified"
    from core.chain_zecd import ZecdChain, ZecdError

    from .paidreport import payment_chain

    chain = payment_chain(None)
    if chain is None:
        try:
            chain = pr.receive_only(ZecdChain.from_env())
        except ZecdError:
            return None, "offline: no zecd wallet configured (ZECD_URL / ZECD_RPC_PASSWORD); recorded as unverified"
    return chain, ""


def cmd_confirm(a: argparse.Namespace, ledger: dict[str, Any], book: dict[str, Any], path: Path) -> int:
    chain, why = confirm_chain(a.offline)
    try:
        row = tr.confirm(ledger, a.confirm, book=book, chain=chain, rid=a.request, now=pr._now(),
                         min_conf=a.min_conf, offline_why=why)
    except tr.TreasuryError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - a wallet that does not answer: say so, write nothing
        print(f"the wallet did not answer ({type(e).__name__}); nothing written. Retry, or --offline to record "
              "the payment as unverified", file=sys.stderr)
        return 1
    tr.save_ledger(path, ledger)
    print(f"reload_paid: request {row['id']}, tx {row['txid']}, {_zec(row['amount_zat'])} ZEC, "
          + ("verified on chain" if row["verified"] else "UNVERIFIED") + f" ({row['why']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools treasury", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--book", help="the paid-report book (default PAID_REPORTS_FILE or data/paid_reports.json)")
    p.add_argument("--ledger", help="the treasury ledger (default TREASURY_FILE or data/treasury.json)")
    p.add_argument("--live", action="store_true", help="read the credits balance and the deposit address from "
                                                       "Overpay (GET only, OVERPAY_API_KEY)")
    p.add_argument("--balance-cents", type=float, help="the core credits balance, as read elsewhere")
    p.add_argument("--deposit-address", default=os.environ.get("OVERPAY_DEPOSIT_ADDRESS", ""),
                   help="Overpay's standing ZEC address (OVERPAY_DEPOSIT_ADDRESS)")
    p.add_argument("--threshold-cents", type=float, default=tr.Policy.threshold_cents)
    p.add_argument("--reload-zec", type=_zat, default=tr.Policy.reload_zat, dest="reload_zat")
    p.add_argument("--day-cap-zec", type=_zat, default=tr.Policy.day_cap_zat, dest="day_cap_zat")
    p.add_argument("--day-cap-count", type=int, default=tr.Policy.day_cap_count)
    p.add_argument("--usd-per-zec", type=float)
    p.add_argument("--network", choices=("main", "test", "regtest"), help="default: the book's network")
    p.add_argument("--dry-run", action="store_true", help="decide only, write nothing")
    p.add_argument("--confirm", metavar="TXID", help="record that this tx paid the open request")
    p.add_argument("--request", metavar="ID", help="with --confirm: which request (default: the oldest open one)")
    p.add_argument("--offline", action="store_true", help="with --confirm: do not ask the wallet (unverified)")
    p.add_argument("--min-conf", type=int, default=tr.Policy.min_conf)
    p.add_argument("--public", action="store_true", help="print the credits line of #/books as JSON")
    p.add_argument("--json", action="store_true", help="print the decision as JSON")
    a = p.parse_args(argv)

    book = pr.load_book(Path(a.book) if a.book else pr.book_path())
    path = Path(a.ledger) if a.ledger else tr.ledger_path()
    ledger = tr.load_ledger(path)
    try:
        network = a.network or pr.book_network(book) or pr.payment_network()
        tr.claim_ledger(ledger, network)
    except (tr.TreasuryError, pr.NetworkError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    if a.public:
        src = "overpay" if any(r.get("kind") == "balance_read" for r in ledger["rows"]) else "none"
        print(json.dumps(tr.public_credits(ledger, balance_source=src), ensure_ascii=False, indent=1))
        return 0
    if a.confirm:
        return cmd_confirm(a, ledger, book, path)

    balance, source, address = a.balance_cents, "given (--balance-cents)", a.deposit_address.strip() or None
    lines: list[str] = []
    if a.live:
        try:
            balance, source = tr.overpay_core_balance(), "overpay (GET /api/v1/merchant_credits)"
            if balance is not None and not a.dry_run:
                tr.record_balance(ledger, balance, pr._now())
            if address is None:
                allow = tr.overpay_allowance()
                address = allow["address"]
                lines.append(f"deposit address: Overpay's standing allowance address, credited after "
                             f"{allow['required_confirmations']} confirmations")
        except Exception as e:  # noqa: BLE001 - never echo a response or the key
            print(f"Overpay read failed ({type(e).__name__}: {e if isinstance(e, tr.TreasuryError) else 'no details'})",
                  file=sys.stderr)
            return 1
    elif balance is None:
        balance, source = tr.estimated_balance(ledger, book)
    policy = tr.Policy(a.threshold_cents, a.reload_zat, a.day_cap_zat, a.day_cap_count, a.min_conf)
    try:
        d = tr.decide(book, ledger, network=network, policy=policy, balance_cents=balance, balance_source=source,
                      address=address, today=pr.utc_day(), usd_per_zec=_rate(a.usd_per_zec), now=pr._now())
    except tr.TreasuryError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    wrote = False
    if not a.dry_run:
        wrote = tr.record_request(ledger, d)
        if wrote or a.live:
            tr.save_ledger(path, ledger)
    if a.json:
        print(json.dumps({"action": d.action, "written": wrote, "reasons": d.reasons, "request": d.request,
                          "numbers": d.numbers}, ensure_ascii=False, indent=1))
        return 0
    n = d.numbers
    coin = pr.coin_name(network)
    print(f"treasury on {pr.network_label(network)}: earned {_zec(n['earned_zat'])} {coin}, reloaded or asked "
          f"{_zec(n['committed_zat'])}, left {_zec(n['available_zat'])}")
    for day, z in n["income_by_day"].items():
        print(f"  {day}: in {_zec(z)} {coin}, AI {n['ai_spend_by_day'].get(day, 0):g} cents")
    print(f"credits: {'unknown' if balance is None else f'{balance:g} cents'} ({source}); threshold "
          f"{policy.threshold_cents:g} cents")
    for line in lines:
        print(line)
    for r in d.reasons:
        print(("" if d.action == "none" else "-> ") + r)
    if d.request is not None:
        r = d.request
        print(f"reload_requested {r['id']} ({'new' if wrote else 'already in the ledger' if d.action == 'existing' else 'dry run, not written'}): "
              f"{_zec(r['amount_zat'])} ZEC, memo {r['memo']!r}, link by {r.get('builder', '?')}")
        print(r["uri"])
        print("Pay it from the treasurer's wallet (best: the service's own wallet, so the watch-only reader sees it),"
              " then: python -m tools treasury --confirm <txid>")
    for line in tr.summary(ledger):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
