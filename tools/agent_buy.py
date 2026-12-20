"""python -m tools agent-buy: an AI agent buys the paid report by itself (docs/AGENT_402.md).

request -> HTTP 402 (order_id, network, payTo, amount_zat, memo with the order code, zip321) -> the agent's
own checks -> a shielded payment with the order code in the memo -> poll -> 200 with the report and receipt.

The buyer program (tools/buyer.py) does the 402 checks, the payment and the receipt check; this adds the three
rails an unattended agent needs:

* a pinned address: the agent pays only the fund address it was given beforehand (``--pin``, else the
  published address in docs/agent-pins.json), never whatever the server names;
* a cap per payment (``--cap-zat``);
* a ledger file: a payment is written down before it is sent, so a retry, a crash or a second agent run
  polls the order it already paid instead of paying twice.

    python -m tools agent-buy --sim                                    # offline: the simulated chain, no wallet
    python -m tools agent-buy --url http://127.0.0.1:8021 --campaign baspana-almaty --lang ru \\
        --wallet-url http://127.0.0.1:18232/ [--cap-zat 100000] [--pin utest1...] [--json-out FILE]

The payer is a spending testnet zecd wallet on 127.0.0.1 with z_sendmany (tools.buyer.zecd_payer: never the
mainnet port 18282). The MCP server tools/mcp_agent.py exposes the same steps as tools.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from core import paid_report as pr
from tools.buyer import BuyerAgent, Failed, Pay, Refused, now_iso, zecd_payer

ROOT = Path(__file__).resolve().parent.parent
PINS_FILE = ROOT / "docs" / "agent-pins.json"
DEFAULT_LEDGER = ROOT / "data" / "agent_ledger.json"
ACTIVE = ("paying", "paid", "delivered")  # a ledger entry in one of these: never pay this order again


# --- the pinned address ------------------------------------------------------------------------------


def sim_address() -> str:
    """The simulated service's address (DEMO DATA: not backed by a key)."""
    from core.chain_mock import demo_address

    return demo_address("paid-report")


def pinned_address(network: str, override: str | None = None, pins_file: Path = PINS_FILE) -> str:
    """The one address this agent pays: ``override``, else the published pin of ``network``; Refused if none."""
    if override:
        return override.strip()
    if network == "sim":
        return sim_address()
    try:
        pins = json.loads(pins_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pins = {}
    pin = (pins.get("pins") or {}).get(network)
    if not pin:
        raise Refused(f"no pinned {network} address (--pin or {pins_file.name}): nothing is paid")
    return str(pin)


# --- the ledger --------------------------------------------------------------------------------------


class Ledger:
    """Every payment this agent makes, written before it is sent (status "paying") and after ("paid" with the
    txid, then "delivered"). A JSON file, replaced atomically. Holds order codes: keep it out of git."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def load(self) -> list[dict[str, Any]]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return list(d.get("orders") or []) if isinstance(d, dict) else []

    def _save(self, orders: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".ledger-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"format": "ashyq-qor agent ledger 1", "orders": orders}, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, self.path)

    def by_nonce(self, nonce: str) -> dict[str, Any] | None:
        return next((o for o in self.load() if o.get("nonce") == nonce), None)

    def by_request(self, request_key: str) -> dict[str, Any] | None:
        hits = [o for o in self.load() if o.get("request") == request_key and o.get("status") in ACTIVE]
        return hits[-1] if hits else None

    def put(self, nonce: str, **fields: Any) -> dict[str, Any]:
        orders = self.load()
        row = next((o for o in orders if o.get("nonce") == nonce), None)
        if row is None:
            row = {"nonce": nonce}
            orders.append(row)
        row.update(fields, updated_at=now_iso())
        self._save(orders)
        return row


def request_key(server: str, campaign: str, lang: str, proposal: int | None) -> str:
    return f"{server.rstrip('/')}|{campaign}|{lang}|{'' if proposal is None else proposal}"


def guarded_pay(pay: Pay, *, ledger: Ledger, pin: str, cap_zat: int, request: str | None = None,
                log: Callable[[str], None] = print) -> Pay:
    """``pay`` behind the agent's rails: the pinned address only, at most ``cap_zat``, and never an order (or a
    request) the ledger already holds. The ledger row is written before the payment is sent."""
    def paid(address: str, amount_zat: int, memo: str) -> str:
        if address != pin:
            raise Refused("the server names another address than the pinned one: nothing is paid")
        if not isinstance(amount_zat, int) or amount_zat <= 0 or amount_zat > cap_zat:
            raise Refused(f"amount {amount_zat} zat is above the cap {cap_zat} zat: nothing is paid")
        m = pr.parse_paid_memo(memo)
        if m is None:
            raise Refused("the memo carries no order code: nothing is paid")
        nonce = m["nonce"]
        old = ledger.by_nonce(nonce)
        if old is not None and old.get("status") in ACTIVE:
            raise Refused(f"order already {old['status']} (txid {old.get('txid') or 'pending'}): not paying twice")
        if request is not None and ledger.by_request(request) is not None:
            raise Refused("this request is already paid (ledger): not paying twice")
        ledger.put(nonce, request=request, address=address, amount_zat=amount_zat, status="paying")
        try:
            txid = pay(address, amount_zat, memo)
        except Exception as e:  # noqa: BLE001 - nothing was sent: the row may go, the next try may pay
            ledger.put(nonce, status="failed", error=type(e).__name__)
            raise
        ledger.put(nonce, status="paid", txid=txid)
        log(f"ledger: {nonce[:2]}... paid, txid {txid}")
        return txid

    return paid


# --- the simulated service (offline, CI) ---------------------------------------------------------------


class SimService:
    """The real API (api/main.py) in this process on the MockChain (DEMO DATA), its watcher run by hand.
    ``http`` is the buyer's HTTP function, ``pay`` puts the payment in the mock mempool, ``tick`` runs the
    watcher (the agent's sleep)."""

    def __init__(self, data_dir: str | None = None, pay_to: str | None = None):
        from fastapi.testclient import TestClient

        from api.backend import Settings
        from api.main import create_app

        self._tmp = None if data_dir else tempfile.TemporaryDirectory(prefix="agent402-")
        d = data_dir or self._tmp.name
        env = {"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": d, "INFERENCE_BACKEND": "none",
               "PAID_REPORTS_PAY_TO": pay_to or sim_address(), "PAID_REPORTS_MAX_PENDING": "20"}
        self.app = create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False, paid_env=env)
        self.paid = self.app.state.paid
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.sent: list[tuple[str, int, str]] = []

    def close(self) -> None:
        self.client.__exit__(None, None, None)
        if self._tmp is not None:
            self._tmp.cleanup()

    def http(self, method: str, url: str, headers: dict[str, str], body: bytes | None):
        from urllib.parse import urlsplit

        u = urlsplit(url)
        path = u.path + (f"?{u.query}" if u.query else "")
        r = self.client.request(method, path, headers=headers, content=body)
        return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content

    def pay(self, address: str, amount_zat: int, memo: str) -> str:
        self.sent.append((address, amount_zat, memo))
        backend = self.paid.backend
        with backend._lock:
            txid = backend.chain.add_tx("in", amount_zat, memo)
        return str(txid)

    def tick(self, _seconds: float = 0) -> None:
        for _ in range(3):
            self.paid.run_once()


# --- the purchase --------------------------------------------------------------------------------------


def buy(base_url: str, campaign: str, lang: str, *, pay: Pay, pin: str, cap_zat: int, ledger: Ledger,
        proposal: int | None = None, http=None, sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] = print, poll_s: float = 15, timeout_s: float = 1800,
        network: str = "test") -> dict[str, Any]:
    """One report, bought at most once per request: a paid order in the ledger is polled, not paid again."""
    from tools.buyer import urllib_http

    req = request_key(base_url, campaign, lang, proposal)
    kw: dict[str, Any] = {"http": http or urllib_http, "sleep": sleep, "log": log, "poll_s": poll_s,
                          "timeout_s": timeout_s, "network": network}
    agent = BuyerAgent(base_url, cap_zat=cap_zat, pay=guarded_pay(pay, ledger=ledger, pin=pin, cap_zat=cap_zat,
                                                                  request=req, log=log), **kw)
    agent.order_path = "/api/paid-report/order"
    want: dict[str, Any] = {"campaign": campaign, "lang": lang}
    if proposal is not None:
        want["proposal"] = proposal
    old = ledger.by_request(req)
    if old is not None:
        if old["status"] == "paying" and not old.get("txid"):
            raise Refused("an earlier payment for this request was being sent when the agent stopped: check the "
                          "wallet; not paying again")
        log(f"ledger: this request is already {old['status']} (txid {old.get('txid')}): polling, not paying")
        payment = {"nonce": old["nonce"], "address": old["address"], "amount_zat": old["amount_zat"]}
        out: dict[str, Any] = {"server": agent.base, "request": want, "network": network, "cap_zat": cap_zat,
                               "started_at": now_iso(), "quotes": [], "polls": [], "resumed": True,
                               "txid": old.get("txid"), "amount_zat": old["amount_zat"], "address": old["address"]}
        t = agent.clock()
        rec = agent.poll_until_delivered(out, "agent-resume-" + old["nonce"], f"/api/paid-report/{old['nonce']}",
                                         payment, want, str(old.get("txid")), t, t, t)
    else:
        rec = agent.buy(campaign, lang, proposal)
    if rec.get("result") == "verified":
        ledger.put(rec["receipt"]["nonce"], status="delivered", text_sha256=rec["receipt"]["text_sha256"])
    rec["pinned_address"] = "match"
    return rec


def transcript(rec: dict[str, Any]) -> list[str]:
    """The 402 -> 200 exchange in a few lines, without the order code."""
    lines = [f"POST /api/paid-report/order -> {q['status']}" for q in rec.get("quotes", [])]
    lines += [f"GET (poll) <order> -> {p['http']} {p['status']} (+{p['at_s']} s)" for p in rec.get("polls", [])]
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools agent-buy", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="the paid-report server, e.g. http://127.0.0.1:8021 (not with --sim)")
    ap.add_argument("--sim", action="store_true", help="offline: the real API on the simulated chain, no wallet")
    ap.add_argument("--campaign", default="auyl-mektep")
    ap.add_argument("--lang", default="en", choices=list(pr.LANGS))
    ap.add_argument("--proposal", type=int, default=None)
    ap.add_argument("--wallet-url", default="http://127.0.0.1:18232/", help="the paying testnet zecd wallet")
    ap.add_argument("--cap-zat", type=int, default=pr.PRICE_ZAT, help="the most one payment may be")
    ap.add_argument("--pin", default=None, help="the only address to pay (default: docs/agent-pins.json)")
    ap.add_argument("--ledger", default=None, help=f"the ledger file (default {DEFAULT_LEDGER.relative_to(ROOT)})")
    ap.add_argument("--timeout", type=float, default=1800)
    ap.add_argument("--poll", type=float, default=15)
    ap.add_argument("--json-out", default=None, help="write the run record (no order code) to this file")
    a = ap.parse_args(argv)
    if bool(a.url) == bool(a.sim):
        ap.error("give --url or --sim")
    sim = SimService() if a.sim else None
    try:
        pin = pinned_address("sim" if sim else "test", a.pin)
        ledger = Ledger(a.ledger or (Path(sim._tmp.name) / "ledger.json" if sim else DEFAULT_LEDGER))
        if sim:
            rec = buy("http://sim/", a.campaign, a.lang, proposal=a.proposal, pay=sim.pay, pin=pin,
                      cap_zat=a.cap_zat, ledger=ledger, http=sim.http, sleep=sim.tick, poll_s=1, timeout_s=60)
        else:
            rec = buy(a.url, a.campaign, a.lang, proposal=a.proposal, pay=zecd_payer(a.wallet_url, "test"), pin=pin,
                      cap_zat=a.cap_zat, ledger=ledger, poll_s=a.poll, timeout_s=a.timeout)
    except Refused as e:
        print(f"refused, nothing paid: {e}", file=sys.stderr)
        return 3
    except Failed as e:
        print(f"failed: {e}", file=sys.stderr)
        return 1
    finally:
        if sim:
            sim.close()
    print("\n".join(transcript(rec)))
    print(f"verified: {rec['amount_zat']} zat to the pinned address, receipt sha256 "
          f"{rec['receipt']['text_sha256'][:16]}..., source {rec.get('source')}" + (" (simulated chain)" if sim else ""))
    print(rec.get("text") or "")
    if a.json_out:
        safe = {k: v for k, v in rec.items() if k not in ("nonce", "memo", "idempotency_key", "quotes", "text")}
        safe["transcript"] = transcript(rec)
        if isinstance(safe.get("receipt"), dict):
            safe["receipt"] = {k: v for k, v in safe["receipt"].items() if k != "nonce"}
        with open(a.json_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(safe, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
