"""python -m tools autoreload: Overpay credits reloaded from earned ZEC, by itself (docs/OVERPAY.md#runs-itself).

  autoreload                       DRY RUN (the default): read the earnings (paid-report book) and the Overpay
                                   credits balance (GET), print the decision, the order it would create and the
                                   ZIP 321 link; no order, no ledger row, nothing spent
  autoreload --live                create the Overpay ZEC load order when due (POST .../load/zcash) and write it
                                   to the ledger; the signer is manual: a person pays the printed link
  autoreload --testnet             the whole loop on testnet against a FAKE Overpay endpoint on 127.0.0.1
                                   (labelled FAKE OVERPAY, not overpay.com): order, payment signed by a testnet
                                   spending wallet (--signer-url, default the donor wallet 18242), credit once
                                   the deposit wallet sees it confirmed; the TAZ stays in our wallets
  autoreload --history             every reload in the ledger with its reason

Options: --threshold-cents (200), --reload-cents (500), --day-cap-zec (0.25), --day-cap-orders (3),
--usd-per-zec (or INFERENCE_USD_PER_ZEC), --balance-cents (dry run without a key), --key-file (a file name in
infra/secrets, default overpay2.key; the key is never printed), --ticks N --every S (repeat), --json.
The mainnet wallet is receive-only and stays so: on mainnet only the manual signer is accepted, and port
18282 (the mainnet watch-only wallet) is never a signer.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from core import autoreload as ar
from core import paid_report as pr
from core import treasury as tr
from core.models import ZAT_PER_ZEC

FAKE_LABEL = "FAKE OVERPAY (local test double on 127.0.0.1, not overpay.com; its credits are not real)"


# --- the fake Overpay endpoint (tests and --testnet only) ---------------------------------------


class FakeOverpay:
    """A local stand-in for Overpay's credits API: GET /api/v1/merchant_credits and
    POST /api/v1/merchant_credits/load/zcash (idempotent on the Idempotency-Key). Every answer carries
    ``"fake": FAKE_LABEL``. ``credit_check(order) -> bool`` decides when a paid order is credited."""

    def __init__(self, address: str | Callable[[], str], *, usd_per_zec: float, balance_cents: float = 150.0,
                 ttl_seconds: int = 3600, clock: Callable[[], datetime] | None = None,
                 credit_check: Callable[[dict[str, Any]], bool] | None = None, key: str = "fake-key"):
        self.address, self.rate, self.balance, self.ttl = address, usd_per_zec, float(balance_cents), ttl_seconds
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.credit_check, self.key = credit_check, key
        self.orders: dict[str, dict[str, Any]] = {}
        self.by_key: dict[str, str] = {}
        self.posts = 0
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None

    @property
    def base(self) -> str:
        assert self.server is not None
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def credit(self, order_id: str) -> None:
        with self.lock:
            o = self.orders[order_id]
            if not o["credited"]:
                o["credited"] = True
                self.balance += o["amount_cents"]

    def _balance(self) -> float:
        if self.credit_check:
            for o in list(self.orders.values()):
                if not o["credited"] and self.credit_check(o):
                    self.credit(o["order_id"])
        return self.balance

    def _order(self, cents: int, key: str) -> dict[str, Any]:
        with self.lock:
            self.posts += 1
            if key in self.by_key:
                return self.orders[self.by_key[key]]
            oid = f"fake-{len(self.orders) + 1:04d}"
            zat = math.ceil(Decimal(cents) / 100 / Decimal(str(self.rate)) * ZAT_PER_ZEC)
            addr = self.address() if callable(self.address) else self.address
            o = {"order_id": oid, "address": addr, "amount_cents": cents,
                 "amount_zec": str((Decimal(zat) / ZAT_PER_ZEC).normalize()),
                 "expires_at": (self.clock() + timedelta(seconds=self.ttl)).isoformat(), "credited": False}
            self.orders[oid], self.by_key[key] = o, oid
            return o

    def start(self) -> "FakeOverpay":
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def _send(self, code: int, body: dict[str, Any]) -> None:
                raw = json.dumps(body | {"fake": FAKE_LABEL}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _auth(self) -> bool:
                if self.headers.get("Authorization") != "Bearer " + fake.key:
                    self._send(401, {"error": "unauthorized"})
                    return False
                return True

            def do_GET(self) -> None:
                if not self._auth():
                    return
                if self.path == ar.BALANCE_PATH:
                    self._send(200, {"data": [{"core": True, "balance_cents": fake._balance()}]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self) -> None:
                if not self._auth():
                    return
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path != ar.LOAD_PATH:
                    self._send(404, {"error": "not found"})
                    return
                cents = body.get("amount_cents")
                if not isinstance(cents, int) or cents < 100:
                    self._send(422, {"error": "amount_cents must be >= 100"})
                    return
                o = fake._order(cents, self.headers.get("Idempotency-Key") or "")
                self._send(201, {"data": {k: v for k, v in o.items() if k != "credited"}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()

    def client(self) -> ar.HttpCredits:
        return ar.HttpCredits(self.base, self.key, timeout=10, label=FAKE_LABEL)


# --- the command ---------------------------------------------------------------------------------


class Given:
    """A balance given on the command line (dry run without a key)."""

    label = "given (--balance-cents)"

    def __init__(self, cents: float):
        self.cents = cents

    def balance_cents(self) -> float | None:
        return self.cents

    def create_load_order(self, amount_cents: int, idempotency_key: str) -> dict[str, Any]:  # pragma: no cover
        raise ar.AutoReloadError("no Overpay client: a given balance cannot create orders")


def _zat(value: str) -> int:
    d = Decimal(value)
    z = d * ZAT_PER_ZEC
    if not d.is_finite() or d <= 0 or z != z.to_integral_value():
        raise argparse.ArgumentTypeError(f"amount must be > 0 with at most 8 decimals: {value!r}")
    return int(z)


def _rate(value: float | None) -> float | None:
    if value is None:
        try:
            value = float(os.environ.get("INFERENCE_USD_PER_ZEC", "") or "nan")
        except ValueError:
            return None
    return value if value == value and value > 0 else None


def _zec(zat: int) -> str:
    return f"{Decimal(int(zat)) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".")


def _print_tick(t: ar.Tick, network: str) -> None:
    n = t.numbers
    coin = pr.coin_name(network)
    bal = n.get("balance_cents")
    print(f"autoreload on {pr.network_label(network)} via {n['overpay']}")
    print(f"  earned {_zec(n['earned_zat'])} {coin}, sent or held by an order {_zec(n.get('committed_zat', 0))}, "
          f"free {_zec(n.get('available_zat', 0))}")
    print(f"  credits {'unknown' if bal is None else f'{bal:g} cents'}, threshold {n['threshold_cents']:g}, "
          f"load ${n['reload_cents'] / 100:g}, price {n['usd_per_zec'] or 'unknown'} USD/ZEC")
    print(f"  decision: {t.action}")
    for r in t.reasons:
        print(f"  - {r}")
    o = t.order
    if o:
        if o.get("order_id"):
            print(f"  order {o['order_id']}: {_zec(o['amount_zat'])} {coin} to {o['address']}, expires {o['expires_at']}")
        elif o.get("request"):
            print(f"  would send: {o['request']} (about {_zec(o['amount_zat'])} {coin})")
        if o.get("uri"):
            print(f"  ZIP 321 ({o.get('builder', '?')}{'; ' + o['uri_note'] if o.get('uri_note') else ''}):")
            print(f"  {o['uri']}")
    if t.written:
        print(f"  ledger: {', '.join(t.written)}")


def _rpc(url: str) -> Any:
    from core.chain_zecd import INFRA_DIR, ZecdRpc, _read_env_file

    if (bad := ar.signer_url_problem(url)):
        raise ar.AutoReloadError("refused: " + bad)
    pw = os.environ.get("ZECD_RPC_PASSWORD") or _read_env_file(INFRA_DIR / ".env").get("ZECD_RPC_PASSWORD")
    if not pw:
        raise ar.AutoReloadError("ZECD_RPC_PASSWORD is not set (env or the infra env file)")
    return ZecdRpc(url, os.environ.get("ZECD_RPC_USER", "zec"), pw, timeout=240)


def _signer(a: argparse.Namespace, network: str) -> Any:
    if not a.testnet:
        return ar.ManualSigner()
    return ar.ZecdSigner(_rpc(a.signer_url), a.signer_url, network)


def _testnet_fake(a: argparse.Namespace, network: str) -> FakeOverpay:
    """The fake endpoint for --testnet. Its "deposit address" is a fresh address of a testnet wallet of ours
    (--fake-deposit-url, default the donor wallet), standing in for Overpay's; an order counts as credited
    once that wallet, read through the receive-only guard, sees the paying tx with a confirmation. The
    audited fund wallets (fund2/watch2) are not used: a reload out of them would show as a payout."""
    from core.chain_zecd import ZecdChain

    deposit = ZecdChain(_rpc(a.fake_deposit_url))
    pr.require_network(network, wallet_network=deposit.wallet_network())
    chain = pr.receive_only(ZecdChain(_rpc(a.fake_deposit_url)))
    paid: dict[str, str] = {}

    def seen(order: dict[str, Any]) -> bool:
        txid = paid.get(order["order_id"])
        if not txid:
            led = ar.load_ledger(a.ledger_path)
            txid = next((p["txid"] for p in led["rows"] if p.get("kind") == "order_paid"
                         and p.get("order_id") == order["order_id"]), None)
            if not txid:
                return False
            paid[order["order_id"]] = txid
        return any(t.txid == txid and t.block_height is not None and t.confirmations >= 1
                   for t in chain.list_transactions())

    return FakeOverpay(deposit.new_address, usd_per_zec=_rate(a.usd_per_zec) or 40.0,
                       balance_cents=a.fake_balance_cents, ttl_seconds=a.fake_ttl, credit_check=seen).start()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools autoreload", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="the default: decide and show, create and spend nothing")
    mode.add_argument("--live", action="store_true", help="create the Overpay load order when due (manual signer)")
    mode.add_argument("--testnet", action="store_true", help="end to end on testnet against a FAKE Overpay endpoint")
    mode.add_argument("--history", action="store_true", help="print the ledger: each reload with its reason")
    p.add_argument("--book", help="the paid-report book (default PAID_REPORTS_FILE or data/paid_reports.json)")
    p.add_argument("--ledger", help="the autoreload ledger (default AUTORELOAD_FILE or data/autoreload.<net>.json)")
    p.add_argument("--treasury-ledger", help="the manual treasury ledger, counted as already reloaded (default TREASURY_FILE)")
    p.add_argument("--network", choices=("main", "test", "regtest"), help="default: the book's network")
    p.add_argument("--key-file", default=os.environ.get("OVERPAY_KEY_FILE", "overpay2.key"),
                   help="file name in infra/secrets holding the Overpay key")
    p.add_argument("--balance-cents", type=float, help="dry run with this balance instead of reading Overpay")
    p.add_argument("--threshold-cents", type=float, default=ar.Policy.threshold_cents)
    p.add_argument("--reload-cents", type=int, default=ar.Policy.reload_cents)
    p.add_argument("--day-cap-zec", type=_zat, default=ar.Policy.day_cap_zat, dest="day_cap_zat")
    p.add_argument("--day-cap-orders", type=int, default=ar.Policy.day_cap_orders)
    p.add_argument("--usd-per-zec", type=float)
    p.add_argument("--signer-url", default="http://127.0.0.1:18242/",
                   help="--testnet: the spending testnet wallet that signs (default the donor wallet)")
    p.add_argument("--fake-deposit-url", default="http://127.0.0.1:18242/",
                   help="--testnet: the wallet whose fresh address stands in for Overpay's (default the donor wallet)")
    p.add_argument("--fake-balance-cents", type=float, default=150.0, help="--testnet: the fake account's start balance")
    p.add_argument("--fake-ttl", type=int, default=3600, help="--testnet: seconds until a fake order expires")
    p.add_argument("--ticks", type=int, default=1)
    p.add_argument("--every", type=float, default=60.0, help="seconds between ticks")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    book = pr.load_book(Path(a.book) if a.book else pr.book_path())
    try:
        network = a.network or pr.book_network(book) or pr.payment_network()
    except pr.NetworkError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    if a.testnet and network == "main":
        print("refused: --testnet runs on testnet only; the mainnet book and wallet are not touched", file=sys.stderr)
        return 2
    a.ledger_path = Path(a.ledger) if a.ledger else ar.ledger_path(network)
    ledger = ar.load_ledger(a.ledger_path)
    if a.history:
        print(f"autoreload ledger {a.ledger_path} ({ledger.get('network') or 'empty'}):")
        for line in ar.history(ledger) or ["  (no reloads yet)"]:
            print(line)
        return 0
    dry = not (a.live or a.testnet)
    other = 0
    tpath = Path(a.treasury_ledger) if a.treasury_ledger else tr.ledger_path()
    if tpath.is_file():
        tled = tr.load_ledger(tpath)
        if tled.get("network") in (None, network):
            other = tr.committed_zat(tled)
    policy = ar.Policy(a.threshold_cents, a.reload_cents, a.day_cap_zat, a.day_cap_orders)
    fake = None
    allowance = None
    try:
        signer = _signer(a, network)
        if a.testnet:
            fake = _testnet_fake(a, network)
            credits: Any = fake.client()
            print(f"*** {FAKE_LABEL} at {fake.base} ***")
        elif a.balance_cents is not None and dry:
            credits = Given(a.balance_cents)
        else:
            key = ar.read_key(a.key_file)
            if not key:
                print(f"no Overpay key in infra/secrets/{a.key_file}: give --balance-cents for an offline dry run",
                      file=sys.stderr)
                return 1
            credits = ar.HttpCredits(os.environ.get("OVERPAY_BASE_URL") or "https://overpay.com", key)
            if dry:
                try:
                    allowance = credits.allowance_address()
                except Exception:  # noqa: BLE001 - the link is a convenience; never echo the answer
                    allowance = None
        rc = 0
        for i in range(max(a.ticks, 1)):
            if i:
                time.sleep(a.every)
            try:
                t = ar.tick(book, ledger, credits, network=network, policy=policy, now=datetime.now(timezone.utc),
                            usd_per_zec=_rate(a.usd_per_zec), signer=signer, dry_run=dry,
                            other_committed_zat=other, allowance_address=allowance)
            finally:
                if not dry:
                    ar.save_ledger(a.ledger_path, ledger)
            if a.json:
                print(json.dumps({"action": t.action, "reasons": t.reasons, "order": t.order, "numbers": t.numbers,
                                  "written": t.written, "dry_run": dry}, ensure_ascii=False, indent=1))
            else:
                _print_tick(t, network)
            rc = 1 if t.action == "refused" else rc
        return rc
    except ar.AutoReloadError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 - a network or wallet failure: never echo a response or the key
        print(f"failed ({type(e).__name__}); nothing more written", file=sys.stderr)
        return 1
    finally:
        if fake is not None:
            fake.stop()


if __name__ == "__main__":
    raise SystemExit(main())
