"""python -m tools buyer: a program that buys a paid report over HTTP 402 and pays it from a testnet wallet.

The other side of ``POST /api/reports`` (docs/OVERPAY.md#a-buyer-program-machine-pays-machine): no person in
the loop. It asks for a report, gets 402 Payment Required with the nonce, amount, address, memo and ZIP 321
link, checks the quote, pays it, polls the same URL (402 -> 202 -> 200) and checks the delivered text against
the receipt. It refuses to pay when:

* the amount is above its spending cap (``--cap-zat``, default the list price 0.001);
* the ZIP 321 link names another address, amount or memo than the quote (or more than one payment);
* the memo is not the quoted product (another campaign, language or nonce);
* the address is not a shielded address of the expected network (testnet unless --network says otherwise);
* the same Idempotency-Key, sent again, gives back another quote, or the poll URL shows other terms.

An expired quote, a quote about to expire and a 409 are answered with a new quote under a new key, never with
a second payment: once a payment is sent, the agent only polls. Testnet only here: the payer is a spending
zecd wallet on 127.0.0.1 (never port 18282, the mainnet watch-only wallet); keys are never read or printed.

    python -m tools buyer --url http://127.0.0.1:8021 --campaign baspana-almaty --lang ru \\
        --wallet-url http://127.0.0.1:18242/ [--cap-zat 100000] [--timeout 1800] [--json-out FILE]
    python -m tools buyer --url ... --campaign ... --dry-run     # quote and check, pay nothing

A second, independent check (``--guard``, on by default when the kit is found): the ZIP 321 link goes through
the guard of zip321-kit (https://github.com/waynescript1-ctrl/zip321-kit: ``pip install -e ../zip321-kit``,
``pip install "ashyq-qor[guard]"``, or a checkout next to this one / ZIP321_KIT_DIR) with the buyer's policy:
this network, one recipient, the cap per payment and per run, memo safety (seed phrases, keys, hidden text),
allowed payees (``--payee``, repeatable; without it the quoted address, since the service quotes a fresh
diversified address each time). DENY means nothing is
paid; ALLOW means the kit's canonical link must name the same address, amount and memo as the payment.
``--guard off`` skips it; ``--guard on`` fails when the kit is missing; ``--guard-policy FILE`` uses a full
kit policy file instead. Without the kit the program runs on its own parser alone and says so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urljoin, urlsplit

from core import paid_report as pr
from core.address import AddressError, classify
from core.zip321 import Zip321Error, parse_uri

MAINNET_WATCH_PORT = 18282
EXPLORER = {"test": "https://testnet.cipherscan.app/tx/", "main": "https://cipherscan.app/tx/"}

Http = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, str], bytes]]
Pay = Callable[[str, int, str], str]


class Refused(Exception):
    """The agent will not pay this quote (the reason is the message)."""


class Failed(Exception):
    """The purchase did not end with a verified report (the reason is the message)."""


# --- the optional second guard: zip321-kit ------------------------------------------------------

KIT_HINT = "pip install -e ../zip321-kit (or: pip install \"ashyq-qor[guard]\")"
Guard = Callable[[str, dict[str, Any], bool], dict[str, Any]]


def load_kit():
    """The zip321-kit guard module, or None: the installed kit, else a checkout of it next to this repository
    (ZIP321_KIT_DIR or a sibling folder, as core.treasury finds it). Imported, never copied."""
    try:
        from zip321 import guard as kit_guard
        return kit_guard
    except ImportError:
        pass
    from core.treasury import find_zip321_kit

    kit = find_zip321_kit()
    if kit is None or not (kit / "zip321" / "guard.py").is_file():
        return None
    sys.path.insert(0, str(kit))  # this process is a one-shot CLI: the kit stays importable for its life
    try:
        from zip321 import guard as kit_guard
    except ImportError:
        sys.path.remove(str(kit))
        return None
    return kit_guard


def zec(zat: int) -> str:
    """Zatoshis as the exact ZEC string the kit's policy wants ("0.001", not a float)."""
    whole, frac = divmod(int(zat), 100_000_000)
    return f"{whole}.{frac:08d}".rstrip("0").rstrip(".")


def kit_policy(network: str, cap_zat: int, payees: list[str]) -> dict[str, Any]:
    """The buyer's policy in the kit's format: its network, its cap per payment and per run, one recipient."""
    return {"comment": "ashyq-qor buyer (tools/buyer.py): built from --cap-zat and --payee",
            "network": network,
            "payees": [{"name": f"seller {i + 1}" if len(payees) > 1 else "seller", "address": a}
                       for i, a in enumerate(payees)],
            "limits": {"max_per_payment": zec(cap_zat), "max_per_day": zec(cap_zat), "max_per_request": zec(cap_zat),
                       "max_recipients": 1},
            "allowed_pools": ["orchard", "sapling"]}


def make_kit_guard(kit, *, network: str, cap_zat: int, payees: list[str] | None = None,
                   policy_file: str | None = None) -> Guard:
    """A check that runs the kit's guard on the quoted ZIP 321 link: Refused with the kit's reasons on DENY,
    the verdict as JSON on ALLOW. ``payees`` empty: the quoted address is the one allowed payee."""
    def guard(uri: str, payment: dict[str, Any], record: bool) -> dict[str, Any]:
        try:
            if policy_file:
                pol = kit.Policy.load(policy_file)
            else:
                pol = kit.Policy.from_dict(kit_policy(network, cap_zat, list(payees or [payment["address"]])))
        except Exception as e:  # noqa: BLE001 - fail closed: an unusable policy pays nothing
            raise Refused(f"zip321-kit guard: unusable policy: {e}") from None
        if pol.network != network:
            raise Refused(f"zip321-kit guard: the policy is for {pol.network}, this agent pays on {network}")
        v = kit.Guard(pol).check(uri, record=record)
        if not v.allowed:
            raise Refused("zip321-kit guard: DENY\n" + "\n".join("  " + r.line() for r in v.reasons))
        # ALLOW: the kit's canonical link, read by our parser, must be exactly the payment we are about to send
        try:
            canon = parse_uri(v.canonical_uri or "")
        except Zip321Error as e:
            raise Refused(f"zip321-kit guard: its canonical link does not parse here: {e}") from None
        if len(canon) != 1 or (canon[0].address, canon[0].amount_zat, (canon[0].memo or b"").decode("utf-8", "replace")) != (
                payment["address"], payment["amount_zat"], payment["memo"]):
            raise Refused("zip321-kit guard: its canonical link names another payment than ours (parser disagreement)")
        out = v.to_json()
        out["policy"] = "file " + os.path.basename(policy_file) if policy_file else (
            "--payee allowlist" if payees else "the quoted address (no --payee)")
        return out

    return guard


def urllib_http(method: str, url: str, headers: dict[str, str], body: bytes | None,
                timeout: float = 30) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - the URL is the operator's
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:  # 402, 409 and friends are answers, not failures
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_text(text: str | None) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


class BuyerAgent:
    def __init__(self, base_url: str, *, cap_zat: int, pay: Pay, network: str = "test", http: Http = urllib_http,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 log: Callable[[str], None] = print, max_quotes: int = 3, min_ttl_s: int = 120,
                 poll_s: float = 15, timeout_s: float = 1800, dry_run: bool = False, guard: Guard | None = None):
        if cap_zat <= 0:
            raise ValueError("cap_zat must be positive")
        self.base = base_url.rstrip("/") + "/"
        self.cap_zat, self.pay, self.network = int(cap_zat), pay, network
        self.http, self.sleep, self.clock, self.log = http, sleep, clock, log
        self.max_quotes, self.min_ttl_s, self.poll_s, self.timeout_s = max_quotes, min_ttl_s, poll_s, timeout_s
        self.dry_run, self.guard = dry_run, guard
        self.paid_zat = 0  # what this agent has sent (one payment at most)
        self.order_path = "/api/reports"  # tools.agent_buy asks POST /api/paid-report/order (the same 402)

    # --- HTTP ---------------------------------------------------------------------------------

    def _call(self, method: str, path: str, key: str, payload: dict[str, Any] | None = None):
        headers = {"Accept": "application/json", "Idempotency-Key": key}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        status, h, raw = self.http(method, urljoin(self.base, path.lstrip("/")), headers, body)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            data = {}
        return status, h, data if isinstance(data, dict) else {}

    # --- the quote ----------------------------------------------------------------------------

    def check_quote(self, q: dict[str, Any], want: dict[str, Any]) -> dict[str, Any]:
        """The payment this agent would make for quote ``q``, or Refused. Pays only what the ZIP 321 link,
        the JSON fields and the memo all agree on, within the cap, to a shielded address of its network."""
        if q.get("sample") or q.get("payable") is False or not q.get("nonce"):
            raise Refused("the server sells nothing (a sample quote)")
        amount = q.get("amount_zat")
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise Refused("no amount in the quote")
        if amount > self.cap_zat:
            raise Refused(f"amount {amount} zat is above the spending cap {self.cap_zat} zat")
        address, memo, nonce = q.get("address"), q.get("memo"), q.get("nonce")
        if not isinstance(address, str) or not isinstance(memo, str):
            raise Refused("no address or memo in the quote")
        try:
            payments = parse_uri(str(q.get("zip321") or ""))
        except Zip321Error as e:
            raise Refused(f"the ZIP 321 link does not parse: {e}") from None
        if len(payments) != 1:
            raise Refused(f"the ZIP 321 link asks for {len(payments)} payments, not one")
        p = payments[0]
        if p.address != address:
            raise Refused("the ZIP 321 link pays an address that is not the quoted one")
        if p.amount_zat != amount:
            raise Refused(f"the ZIP 321 link asks {p.amount_zat} zat, the quote {amount} zat")
        if (p.memo or b"").decode("utf-8", "replace") != memo:
            raise Refused("the ZIP 321 memo is not the quoted memo")
        try:
            info = classify(address)
        except AddressError as e:
            raise Refused(f"not a Zcash address: {e}") from None
        if info.network != self.network:
            raise Refused(f"the address is on {info.network}, this agent pays on {self.network} only")
        if not info.supports_memo:
            raise Refused("a transparent address cannot carry the memo")
        m = pr.parse_paid_memo(memo)
        if m is None or m["nonce"] != nonce:
            raise Refused("the memo does not carry the quoted nonce")
        if m["campaign"] != want["campaign"] or m["lang"] != want["lang"] or m.get("proposal") != want.get("proposal"):
            raise Refused("the memo orders another product than requested")
        return {"nonce": nonce, "address": address, "amount_zat": amount, "memo": memo}

    def _quote(self, want: dict[str, Any], tries: list[dict[str, Any]]) -> tuple[str, dict[str, Any], dict[str, Any]]:
        """A fresh, checked quote: (Idempotency-Key, quote, payment). Expired, nearly expired or 409: a new key."""
        for _ in range(self.max_quotes):
            key = "buyer-" + secrets.token_hex(8)
            t0 = self.clock()
            status, _h, q = self._call("POST", self.order_path, key, want)
            tries.append({"key": key, "status": status, "nonce": q.get("nonce"), "ms": int((self.clock() - t0) * 1000)})
            if status == 409:
                self.log(f"409 {q.get('detail', 'conflict')}: asking again under a new key")
                continue
            if status != 402:
                raise Failed(f"the server answered {status} {q.get('detail', '')}".strip())
            if q.get("status") == "expired" or int(q.get("expires_in_s") or 0) < self.min_ttl_s:
                self.log(f"quote {q.get('nonce')} expires in {q.get('expires_in_s')} s: asking for a new one")
                continue
            payment = self.check_quote(q, want)
            # the same key again must give back the same quote: a server that changes terms is not paid
            s2, _h2, again = self._call("POST", self.order_path, key, want)
            if s2 != 402 or {k: again.get(k) for k in ("nonce", "address", "amount_zat", "memo")} != {
                    k: payment[k] for k in ("nonce", "address", "amount_zat", "memo")}:
                raise Refused("the same Idempotency-Key gave back other terms")
            s3, _h3, polled = self._call("GET", str(q.get("poll") or f"/api/reports/{payment['nonce']}"), key)
            if s3 != 402 or polled.get("address") != payment["address"] or polled.get("amount_zat") != payment["amount_zat"]:
                raise Refused("the poll URL shows other terms than the quote")
            return key, q, payment
        raise Failed(f"no usable quote after {self.max_quotes} tries")

    # --- the purchase -------------------------------------------------------------------------

    def verify(self, body: dict[str, Any], headers: dict[str, str], payment: dict[str, Any],
               want: dict[str, Any]) -> dict[str, Any]:
        rc = body.get("receipt")
        if not isinstance(rc, dict):
            raise Failed("the 200 has no receipt")
        got = sha256_text(body.get("text"))
        if rc.get("text_sha256") != got:
            raise Failed("the report text does not match the receipt's sha256")
        if headers.get("x-report-sha256") not in (None, got):
            raise Failed("the X-Report-SHA256 header does not match the text")
        if rc.get("nonce") != payment["nonce"] or rc.get("campaign") != want["campaign"] or rc.get("lang") != want["lang"]:
            raise Failed("the receipt is for another order")
        if not isinstance(rc.get("paid_zat"), int) or rc["paid_zat"] < payment["amount_zat"]:
            raise Failed("the receipt does not show the payment")
        return rc

    def buy(self, campaign: str, lang: str, proposal: int | None = None) -> dict[str, Any]:
        want: dict[str, Any] = {"campaign": campaign, "lang": lang}
        if proposal is not None:
            want["proposal"] = proposal
        out: dict[str, Any] = {"server": self.base, "request": want, "network": self.network, "cap_zat": self.cap_zat,
                               "started_at": now_iso(), "quotes": [], "polls": []}
        t0 = self.clock()
        key, q, payment = self._quote(want, out["quotes"])
        out |= {"nonce": payment["nonce"], "amount_zat": payment["amount_zat"], "memo": payment["memo"],
                "address": payment["address"], "expires_at": q.get("expires_at"), "idempotency_key": key,
                "guard": "passed: amount <= cap; ZIP 321 address, amount and memo = the quote; memo = the request; "
                         f"shielded {self.network} address; same key, same quote; poll URL, same terms"}
        self.log(f"402: {payment['amount_zat']} zat to {payment['address'][:16]}... memo {payment['memo']!r}; guard passed")
        if self.guard is not None:
            v = self.guard(str(q.get("zip321") or ""), payment, not self.dry_run)
            out["kit_guard"] = v
            self.log(f"zip321-kit guard: {v['verdict']} (policy: {v.get('policy', 'file')}; "
                     f"{len(v.get('warnings') or [])} warnings); canonical link = the payment")
        if self.dry_run:
            return out | {"result": "dry_run", "seconds": {"quote": round(self.clock() - t0, 2)}}
        t_pay = self.clock()
        txid = self.pay(payment["address"], payment["amount_zat"], payment["memo"])
        self.paid_zat += payment["amount_zat"]
        t_sent = self.clock()
        out |= {"txid": txid, "paid_at": now_iso()}
        if self.network in EXPLORER:
            out["explorer"] = EXPLORER[self.network] + txid
        self.log(f"paid: txid {txid}")
        poll = str(q.get("poll") or f"/api/reports/{payment['nonce']}")
        return self.poll_until_delivered(out, key, poll, payment, want, txid, t0, t_pay, t_sent)

    def poll_until_delivered(self, out: dict[str, Any], key: str, poll: str, payment: dict[str, Any],
                             want: dict[str, Any], txid: str, t0: float, t_pay: float,
                             t_sent: float) -> dict[str, Any]:
        """After the payment: poll ``poll`` (402 -> 202 -> 200) and check the receipt. Never pays."""
        last, seen_at = None, None
        while True:
            status, h, body = self._call("GET", poll, key)
            st = body.get("status")
            if (status, st) != last:
                out["polls"].append({"at_s": round(self.clock() - t_sent, 1), "http": status, "status": st})
                self.log(f"poll: {status} {st}")
                last = (status, st)
            if status == 202 and seen_at is None:
                seen_at = self.clock()
            if status == 200:
                rc = self.verify(body, h, payment, want)
                t_done = self.clock()
                return out | {"result": "verified", "receipt": rc, "text": body.get("text"), "source": body.get("source"),
                              "backend": body.get("backend"), "delivered_at": body.get("delivered_at"),
                              "seconds": {"quote": round(t_pay - t0, 2), "pay": round(t_sent - t_pay, 2),
                                          "seen": None if seen_at is None else round(seen_at - t_sent, 1),
                                          "delivered": round(t_done - t_sent, 1), "total": round(t_done - t0, 1)}}
            if status == 409:
                raise Failed(f"409 after payment ({st}): not paying again; txid {txid}")
            if status not in (402, 202):
                raise Failed(f"poll answered {status}; txid {txid}")
            if self.clock() - t_sent > self.timeout_s:
                raise Failed(f"not delivered within {self.timeout_s:g} s; txid {txid}")
            try:
                wait = float(h.get("retry-after") or self.poll_s)
            except ValueError:
                wait = self.poll_s
            self.sleep(min(max(wait, 1.0), self.poll_s))


# --- the payer: a spending zecd wallet on testnet ------------------------------------------------


def zecd_payer(wallet_url: str, network: str) -> Pay:
    """Pays from a spending zecd wallet on 127.0.0.1 with z_sendmany. Testnet only; the RPC password comes
    from ZECD_RPC_PASSWORD or the infra env file and is never printed."""
    from core.chain_zecd import INFRA_DIR, ZecdRpc, _read_env_file, send_with_memo

    u = urlsplit(wallet_url)
    if (u.hostname or "") not in ("127.0.0.1", "localhost", "::1"):
        raise Refused("the paying wallet must be on this machine (127.0.0.1)")
    if u.port == MAINNET_WATCH_PORT:
        raise Refused(f"port {MAINNET_WATCH_PORT} is the mainnet watch-only wallet: never a payer")
    if network != "test":
        raise Refused("this agent spends on testnet only; on mainnet a person pays from their own wallet")
    pw = os.environ.get("ZECD_RPC_PASSWORD") or _read_env_file(INFRA_DIR / ".env").get("ZECD_RPC_PASSWORD")
    if not pw:
        raise Refused("ZECD_RPC_PASSWORD is not set (env or the infra env file)")
    rpc = ZecdRpc(wallet_url, os.environ.get("ZECD_RPC_USER", "zec"), pw, timeout=240)

    def pay(address: str, amount_zat: int, memo: str) -> str:
        if classify(address).network != "test":
            raise Refused("refused: not a testnet address")
        return send_with_memo(rpc, address, amount_zat, memo)

    return pay


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools buyer", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True, help="the paid-report server, e.g. http://127.0.0.1:8021")
    ap.add_argument("--campaign", required=True)
    ap.add_argument("--lang", default="ru", choices=list(pr.LANGS))
    ap.add_argument("--proposal", type=int, default=None, help="a pre-vote brief of this proposal instead")
    ap.add_argument("--wallet-url", default="http://127.0.0.1:18242/", help="the paying testnet zecd wallet")
    ap.add_argument("--cap-zat", type=int, default=pr.PRICE_ZAT, help="the most this agent pays for one report")
    ap.add_argument("--timeout", type=float, default=1800, help="seconds to wait for delivery after paying")
    ap.add_argument("--poll", type=float, default=15, help="the longest wait between polls")
    ap.add_argument("--json-out", default=None, help="write the run record (no text of keys) to this file")
    ap.add_argument("--dry-run", action="store_true", help="quote and check only, pay nothing")
    ap.add_argument("--guard", choices=["auto", "on", "off"], default="auto",
                    help="also check the link with the zip321-kit guard (auto: when it is installed)")
    ap.add_argument("--payee", action="append", default=[],
                    help="an address the kit guard allows (repeatable); default: the quoted address")
    ap.add_argument("--guard-policy", default=None, help="a zip321-kit policy file instead of the built policy")
    a = ap.parse_args(argv)

    network = "test"
    guard: Guard | None = None
    if a.guard != "off":
        kit = load_kit()
        if kit is None:
            if a.guard == "on" or a.payee or a.guard_policy:
                print(f"zip321-kit is not installed, nothing paid: {KIT_HINT}", file=sys.stderr)
                return 2
            print(f"guard: own checks only (zip321-kit not installed; {KIT_HINT})")
        else:
            guard = make_kit_guard(kit, network=network, cap_zat=a.cap_zat, payees=a.payee,
                                   policy_file=a.guard_policy)
            where = "installed" if "site-packages" in kit.__file__ else "the checkout next to this repository"
            print(f"guard: own checks, then zip321-kit {getattr(sys.modules.get('zip321'), '__version__', '?')} "
                  f"({where})")
    else:
        print("guard: own checks only (--guard off)")
    try:
        pay: Pay = (lambda *_: "") if a.dry_run else zecd_payer(a.wallet_url, network)
        agent = BuyerAgent(a.url, cap_zat=a.cap_zat, pay=pay, network=network, poll_s=a.poll,
                           timeout_s=a.timeout, dry_run=a.dry_run, guard=guard)
        rec = agent.buy(a.campaign, a.lang, a.proposal)
    except Refused as e:
        print(f"refused, nothing paid: {e}", file=sys.stderr)
        return 3
    except Failed as e:
        print(f"failed: {e}", file=sys.stderr)
        return 1
    if rec["result"] == "verified":
        s = rec["seconds"]
        print(f"verified: sha256 {rec['receipt']['text_sha256'][:16]}... = receipt; paid {rec['amount_zat']} zat; "
              f"seen after {s['seen']} s, delivered after {s['delivered']} s, total {s['total']} s")
        print(rec.get("explorer", rec.get("txid", "")))
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
