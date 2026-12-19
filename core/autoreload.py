"""Auto-reload of Overpay credits from earned ZEC: the decision, the order and the payment step (docs/OVERPAY.md#runs-itself).

One :func:`tick` does, in order:

1. reads what the service earned (the paid-report book, filled by the watch-only wallet) and what was
   already reloaded or is in flight (this module's ledger, plus the manual treasury ledger if given);
2. reads the Overpay core credits balance (``GET /api/v1/merchant_credits``);
3. if a paid order is not credited yet, waits (one reload in flight at a time, never a second order);
   if an open order expired unpaid, records ``order_expired`` and may create a new one;
4. if the balance is below the threshold, the ZEC price is known, and the earnings not yet reloaded cover
   the reload, creates the load order (``POST /api/v1/merchant_credits/load/zcash`` with
   ``{amount_cents}`` and an ``Idempotency-Key``), checks Overpay's ``amount_zec`` against the earnings and
   the daily cap, and writes ``order_created`` with the exact ZIP 321 link and the reason;
5. hands the order to the signer. The default signer is :class:`ManualSigner`: it signs nothing, a person
   pays the link. :class:`ZecdSigner` sends from a TESTNET spending wallet and refuses mainnet. On mainnet
   only the manual signer is accepted: the service's mainnet wallet is receive-only and stays so.

``dry_run`` reads and decides only: no POST, no ledger row, no payment. Nothing here holds a mainnet
spending key. The Overpay key is read by the caller and never printed or stored in the ledger.

Ledger rows (``data/autoreload.<network>.json``, written atomically): ``order_created``, ``order_refused``,
``order_expired``, ``order_paid``, ``order_credited``. Every row says why.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from . import treasury as tr
from .models import ZAT_PER_ZEC

FORMAT = "ashyq-qor-autoreload/1"
LOAD_PATH = "/api/v1/merchant_credits/load/zcash"
BALANCE_PATH = "/api/v1/merchant_credits"
ALLOWANCE_PATH = "/api/v1/merchant_credits/allowance_address"
MEMO_MARK = "AQ1 RELOAD"
MAINNET_WATCH_PORT = 18282  # the mainnet watch-only wallet: never a signer, never called from here
CREDIT_WAIT_HOURS = 6       # a paid order not credited after this is a question for a person, not a new order


class AutoReloadError(ValueError):
    """A refusal: a signer on mainnet, a bad order from Overpay, a wrong network."""


@dataclass
class Policy:
    threshold_cents: float = 200.0   # reload when the core credits balance is below this
    reload_cents: int = 500          # one load order, US cents ($5)
    day_cap_zat: int = 25_000_000    # at most 0.25 ZEC sent to Overpay per UTC day
    day_cap_orders: int = 3          # at most 3 orders created per UTC day (an expired one counts)
    min_cents: int = tr.OVERPAY_MIN_CENTS

    def problems(self) -> list[str]:
        out = []
        if not self.threshold_cents >= 0:
            out.append("threshold must be >= 0 cents")
        if int(self.reload_cents) < self.min_cents:
            out.append(f"reload must be at least {self.min_cents} cents (Overpay's minimum load)")
        if int(self.day_cap_zat) <= 0 or int(self.day_cap_orders) <= 0:
            out.append("daily caps must be > 0")
        return out


# --- Overpay credits: the client ---------------------------------------------------------------


class Credits(Protocol):
    label: str

    def balance_cents(self) -> float | None: ...
    def create_load_order(self, amount_cents: int, idempotency_key: str) -> dict[str, Any]: ...


class HttpCredits:
    """Overpay's credits API over https (plain http only on localhost, for the fake endpoint). The key goes
    in the Authorization header only (core.inference._json_request); errors never carry the response."""

    def __init__(self, base: str, key: str, timeout: float = 30.0, label: str = "overpay.com"):
        from . import inference as inf

        base = base.strip().rstrip("/")
        if (bad := inf._check_base(base)):
            raise AutoReloadError("Overpay base URL: " + bad)
        if not key:
            raise AutoReloadError("no Overpay key")
        import urllib.request

        self._opener = urllib.request.build_opener(inf._NoRedirect)
        self._base, self._key, self._timeout, self.label = base, key, timeout, label

    def __repr__(self) -> str:  # never the key
        return f"HttpCredits({self._base!r})"

    def _call(self, path: str, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> Any:
        from . import inference as inf

        return inf._json_request(self._opener, self._base + path, self._key, self._timeout, body, headers)

    def balance_cents(self) -> float | None:
        from .inference import cents

        rows = (self._call(BALANCE_PATH) or {}).get("data") or []
        core = [c for c in rows if isinstance(c, dict) and c.get("core")]
        return cents(core[0].get("balance_cents")) if core else None

    def allowance_address(self) -> str | None:
        d = (self._call(ALLOWANCE_PATH) or {}).get("data") or {}
        a = d.get("address") if isinstance(d, dict) else None
        return a if isinstance(a, str) and d.get("coin") == "zcash" else None

    def create_load_order(self, amount_cents: int, idempotency_key: str) -> dict[str, Any]:
        return self._call(LOAD_PATH, {"amount_cents": int(amount_cents)}, {"Idempotency-Key": idempotency_key})


def secrets_dirs(root: Path | None = None) -> list[Path]:
    """infra/secrets of this checkout, and of the main checkout when this one is a worktree under .claude/worktrees."""
    root = root or Path(__file__).resolve().parent.parent
    out = [root / "infra" / "secrets"]
    if root.parent.name == "worktrees" and root.parent.parent.name == ".claude":
        out.append(root.parent.parent.parent / "infra" / "secrets")
    return out


def read_key(name: str, root: Path | None = None) -> str:
    """The Overpay key from a file in infra/secrets (a bare file name, nothing else). '' if not found."""
    if not name or Path(name).name != name:
        raise AutoReloadError("the key file is a file name inside infra/secrets, e.g. overpay2.key")
    for d in secrets_dirs(root):
        p = d / name
        if p.is_file():
            return p.read_text(encoding="utf-8").strip()
    return ""


# --- orders as Overpay returns them -----------------------------------------------------------


def zec_to_zat(v: Any) -> int:
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        raise AutoReloadError(f"Overpay's amount_zec is not a number: {v!r}") from None
    z = d * ZAT_PER_ZEC
    if not d.is_finite() or d <= 0 or z != z.to_integral_value():
        raise AutoReloadError(f"Overpay's amount_zec is not a positive amount of at most 8 decimals: {v!r}")
    return int(z)


def parse_time(s: Any) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def parse_order(resp: Any, network: str) -> dict[str, Any]:
    """order_id, address, amount_zat, expires_at from Overpay's answer (``data`` or the top level).
    The address must be a Zcash address of ``network``; anything missing is a refusal, not a guess."""
    from .address import AddressError, classify

    d = resp.get("data") if isinstance(resp, dict) and isinstance(resp.get("data"), dict) else resp
    if not isinstance(d, dict):
        raise AutoReloadError("Overpay's load order answer is not an object")
    oid = d.get("order_id") or d.get("id")
    addr = d.get("address")
    if not isinstance(oid, str) or not oid or len(oid) > 80:
        raise AutoReloadError("the load order has no order_id")
    if not isinstance(addr, str):
        raise AutoReloadError("the load order has no address")
    try:
        info = classify(addr)
    except AddressError as e:
        raise AutoReloadError(f"the load order's address: {e}") from None
    if info.network != network:
        raise AutoReloadError(f"the load order's address is a {info.network}net address, the service is on {network}net")
    exp = parse_time(d.get("expires_at"))
    if exp is None:
        raise AutoReloadError("the load order has no expires_at")
    return {"order_id": oid, "address": addr, "amount_zat": zec_to_zat(d.get("amount_zec")),
            "expires_at": exp.isoformat(), "memo_ok": bool(info.supports_memo)}


def order_uri(address: str, amount_zat: int, memo: str | None, network: str) -> tuple[str, str]:
    """The exact ZIP 321 link: zip321-kit's, checked against core.zip321, when the address takes a memo;
    a transparent address gets no memo (ZIP 321 forbids it)."""
    if memo:
        return tr.build_uri(address, amount_zat, memo, network)
    from .zip321 import payment_uri

    return payment_uri(address, int(amount_zat)), "core.zip321 (no memo: transparent address)"


# --- the ledger --------------------------------------------------------------------------------


def ledger_path(network: str, env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    if env.get("AUTORELOAD_FILE"):
        return Path(env["AUTORELOAD_FILE"])
    from .inference import data_dir

    return data_dir(env) / f"autoreload.{network}.json"


def empty_ledger(network: str | None = None) -> dict[str, Any]:
    return {"format": FORMAT, "network": network, "rows": []}


def load_ledger(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_ledger()
    if not isinstance(d, dict) or d.get("format") != FORMAT or not isinstance(d.get("rows"), list):
        return empty_ledger()
    return d


def save_ledger(path: Path, ledger: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".autoreload-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _rows(ledger: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [r for r in ledger.get("rows") or [] if isinstance(r, dict) and r.get("kind") == kind]


def _closed(ledger: dict[str, Any], kind: str) -> set[str]:
    return {r.get("order_id") for r in _rows(ledger, kind)}


def orders(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    return _rows(ledger, "order_created")


def open_orders(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    done = _closed(ledger, "order_paid") | _closed(ledger, "order_expired")
    return [o for o in orders(ledger) if o.get("order_id") not in done]


def in_flight(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    """Paid orders Overpay has not credited yet (as far as the balance shows)."""
    credited = _closed(ledger, "order_credited")
    return [p for p in _rows(ledger, "order_paid") if p.get("order_id") not in credited]


def committed_zat(ledger: dict[str, Any]) -> int:
    """ZEC sent to Overpay or held by an open order: neither can be asked for again."""
    paid = {p.get("order_id"): int(p.get("amount_zat") or 0) for p in _rows(ledger, "order_paid")}
    return sum(paid.values()) + sum(int(o.get("amount_zat") or 0) for o in open_orders(ledger))


def idempotency_key(network: str, day: str, seq: int, amount_cents: int) -> str:
    """The same (network, day, order number of the day, amount) always sends the same key: a crash after
    the POST and before the ledger is saved re-sends it, and Overpay returns the order it already made."""
    d = hashlib.sha256("|".join(("ashyq-qor-autoreload", network, day, str(seq), str(int(amount_cents)))).encode()).digest()
    return str(uuid.UUID(bytes=d[:16], version=4))


# --- signers -----------------------------------------------------------------------------------


class Signer(Protocol):
    name: str
    automatic: bool

    def pay(self, order: dict[str, Any], network: str) -> str: ...


class ManualSigner:
    """Signs nothing: the order and its ZIP 321 link wait for a person, who pays it from their own wallet."""

    name = "manual (a person signs in their own wallet)"
    automatic = False

    def pay(self, order: dict[str, Any], network: str) -> str:  # pragma: no cover - never called
        raise AutoReloadError("the manual signer does not send")


def signer_url_problem(url: str) -> str | None:
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        return "the signer wallet must be on this machine (127.0.0.1)"
    if u.port == MAINNET_WATCH_PORT:
        return f"port {MAINNET_WATCH_PORT} is the mainnet watch-only wallet: never a signer"
    return None


class ZecdSigner:
    """Sends the order from a TESTNET spending zecd wallet (z_sendmany). Refuses mainnet, refuses the
    mainnet watch-only port, refuses an address of another network."""

    automatic = True

    def __init__(self, rpc: Any, url: str, network: str):
        if network == "main":
            raise AutoReloadError("refused: the mainnet wallet is receive-only; on mainnet a person signs (manual)")
        if (bad := signer_url_problem(url)):
            raise AutoReloadError("refused: " + bad)
        self.rpc, self.network = rpc, network
        self.name = f"zecd testnet wallet at {urlsplit(url).netloc}"

    def pay(self, order: dict[str, Any], network: str) -> str:
        from decimal import Decimal as D

        from .address import classify
        from .chain_zecd import ZecdError

        if network != self.network or classify(order["address"]).network != self.network:
            raise AutoReloadError("refused: the order is not on the signer's network")
        out: dict[str, Any] = {"address": order["address"], "amount": float(D(int(order["amount_zat"])) / ZAT_PER_ZEC)}
        if order.get("memo"):
            out["memo"] = order["memo"].encode("utf-8").hex()
        opid = self.rpc.call("z_sendmany", "ANY_ORCHARD", [out])
        res = self.rpc.call("z_waitforoperation", opid, 180) if opid else None
        if not isinstance(res, dict) or res.get("status") != "success" or not (res.get("result") or {}).get("txid"):
            raise ZecdError(f"z_sendmany {opid}: no txid")
        return str(res["result"]["txid"])


# --- one tick ----------------------------------------------------------------------------------


@dataclass
class Tick:
    action: str  # none | wait | would_order | ordered | existing | paid | refused
    reasons: list[str] = field(default_factory=list)
    order: dict[str, Any] | None = None
    numbers: dict[str, Any] = field(default_factory=dict)
    written: list[str] = field(default_factory=list)


def _zec(zat: int) -> str:
    return f"{Decimal(int(zat)) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".")


def zat_for_cents(cents: int, usd_per_zec: float) -> int:
    return math.ceil(Decimal(int(cents)) / 100 / Decimal(str(usd_per_zec)) * ZAT_PER_ZEC)


def _row(ledger: dict[str, Any], t: Tick, row: dict[str, Any]) -> None:
    ledger.setdefault("rows", []).append(row)
    t.written.append(row["kind"])


def tick(book: dict[str, Any], ledger: dict[str, Any], credits: Credits, *, network: str, policy: Policy,
         now: datetime, usd_per_zec: float | None, signer: Signer | None = None, dry_run: bool = True,
         other_committed_zat: int = 0, allowance_address: str | None = None) -> Tick:
    """One pass of the loop. Writes rows into ``ledger`` (the caller saves it) unless ``dry_run``."""
    if (bad := policy.problems()):
        raise AutoReloadError("; ".join(bad))
    if ledger.get("network") not in (None, network):
        raise AutoReloadError(f"the ledger was written on {ledger['network']}, the service is on {network}")
    signer = signer or ManualSigner()
    if network == "main" and signer.automatic:
        raise AutoReloadError("refused: on mainnet only a person signs (the service's wallet is receive-only)")
    ledger["network"] = network
    at, day = now.astimezone(timezone.utc).replace(microsecond=0).isoformat(), now.astimezone(timezone.utc).date().isoformat()
    earned = tr.earned_zat(book)
    balance = credits.balance_cents()
    t = Tick("none")
    t.numbers = {"network": network, "earned_zat": earned, "balance_cents": balance,
                 "threshold_cents": policy.threshold_cents, "reload_cents": policy.reload_cents,
                 "usd_per_zec": usd_per_zec, "overpay": credits.label, "signer": signer.name}

    # 1. a paid order not credited yet: wait, never a second order
    for p in in_flight(ledger):
        o = next((x for x in orders(ledger) if x.get("order_id") == p["order_id"]), {})
        before = o.get("balance_cents")
        if balance is not None and before is not None and balance > before:
            if not dry_run:
                _row(ledger, t, {"kind": "order_credited", "order_id": p["order_id"], "at": at, "balance_cents": balance,
                                 "why": f"credits rose from {before:g} to {balance:g} cents after payment {p['txid'][:12]}..."})
            continue
        paid_at = parse_time(p.get("at"))
        if paid_at and now - paid_at > timedelta(hours=CREDIT_WAIT_HOURS):
            t.action = "wait"
            t.reasons.append(f"order {p['order_id']} paid in {p['txid'][:12]}... {CREDIT_WAIT_HOURS} h ago and not credited: "
                             "a person checks it with Overpay; no new order until then")
        else:
            t.action = "wait"
            t.reasons.append(f"order {p['order_id']} paid in {p['txid'][:12]}..., waiting for Overpay to credit it")
        return _finish(t, ledger, earned, other_committed_zat, day)

    # 2. an open order: expired -> closed; else the same order again
    open_ = None
    for o in open_orders(ledger):
        exp = parse_time(o.get("expires_at"))
        if exp is not None and now >= exp:
            t.reasons.append(f"order {o['order_id']} expired at {o['expires_at']} unpaid")
            if not dry_run:
                _row(ledger, t, {"kind": "order_expired", "order_id": o["order_id"], "at": at,
                                 "why": f"expired at {o['expires_at']} before it was paid; its ZEC is free again"})
        else:
            open_ = o
    if open_ is not None:
        t.action, t.order = "existing", open_
        t.reasons.append(f"order {open_['order_id']} is open until {open_['expires_at']}: same order, same link")
        return _pay(t, ledger, open_, signer, network, at, dry_run, earned, other_committed_zat, day)

    # 3. should we reload?
    _finish(t, ledger, earned, other_committed_zat, day)
    avail = t.numbers["available_zat"]
    if balance is None:
        t.action = "wait"
        t.reasons.append("credits balance unknown")
        return t
    if balance >= policy.threshold_cents:
        t.reasons.append(f"credits {balance:g} cents, not below the threshold {policy.threshold_cents:g}: nothing to do")
        return t
    today = [o for o in orders(ledger) if str(o.get("at") or "")[:10] == day]
    if len(today) >= policy.day_cap_orders:
        t.action = "wait"
        t.reasons.append(f"daily cap: {len(today)} of {policy.day_cap_orders} orders already created today")
        return t
    if not usd_per_zec or usd_per_zec <= 0:
        t.action = "wait"
        t.reasons.append("no ZEC price (--usd-per-zec or INFERENCE_USD_PER_ZEC): cannot tell whether the earnings cover a load")
        return t
    est = zat_for_cents(policy.reload_cents, usd_per_zec)
    t.numbers["estimated_zat"] = est
    if est > avail:
        t.action = "wait"
        t.reasons.append(f"earned {_zec(avail)} ZEC not reloaded yet; a ${policy.reload_cents / 100:g} load needs about "
                         f"{_zec(est)} ZEC at {usd_per_zec:g} USD/ZEC: waiting for more earnings")
        return t
    left = policy.day_cap_zat - t.numbers["sent_today_zat"]
    if est > left:
        t.action = "wait"
        t.reasons.append(f"daily cap: {_zec(left)} ZEC left today, the load needs about {_zec(est)}")
        return t
    why = (f"credits {balance:g} cents below {policy.threshold_cents:g}; ${policy.reload_cents / 100:g} load, about "
           f"{_zec(est)} ZEC of the {_zec(avail)} earned and not reloaded")
    if dry_run:
        t.action = "would_order"
        t.reasons.append(why + " (dry run: no order created)")
        preview: dict[str, Any] = {"amount_cents": policy.reload_cents, "amount_zat": est,
                                   "request": f"POST {LOAD_PATH} {{\"amount_cents\": {policy.reload_cents}}}"}
        if allowance_address:
            memo = f"{MEMO_MARK} DRYRUN"
            from .address import classify

            try:
                ok = classify(allowance_address).supports_memo
            except Exception:  # noqa: BLE001
                ok = False
            preview["uri"], preview["builder"] = order_uri(allowance_address, est, memo if ok else None, network)
            preview["uri_note"] = "to Overpay's standing allowance address, at the estimated amount (no order was created)"
        t.order = preview
        return t

    key = idempotency_key(network, day, len(today), policy.reload_cents)
    try:
        o = parse_order(credits.create_load_order(policy.reload_cents, key), network)
    except AutoReloadError as e:
        t.action = "refused"
        t.reasons.append(f"Overpay's order refused: {e}")
        _row(ledger, t, {"kind": "order_refused", "at": at, "why": str(e), "idempotency_key": key})
        return t
    if any(x.get("order_id") == o["order_id"] for x in orders(ledger)):
        t.action = "refused"
        t.reasons.append(f"Overpay returned order {o['order_id']} again, already in the ledger; nothing paid twice")
        return t
    problem = None
    if o["amount_zat"] > avail:
        problem = f"Overpay asks {_zec(o['amount_zat'])} ZEC, only {_zec(avail)} earned and not reloaded"
    elif o["amount_zat"] > left:
        problem = f"Overpay asks {_zec(o['amount_zat'])} ZEC, the daily cap leaves {_zec(left)}"
    if problem:
        t.action = "refused"
        t.reasons.append(problem + ": order left to expire, not paid")
        _row(ledger, t, {"kind": "order_created", **o, "at": at, "amount_cents": policy.reload_cents,
                         "balance_cents": balance, "why": why, "idempotency_key": key, "uri": None, "memo": None})
        _row(ledger, t, {"kind": "order_refused", "order_id": o["order_id"], "at": at, "why": problem,
                         "idempotency_key": key})
        _row(ledger, t, {"kind": "order_expired", "order_id": o["order_id"], "at": at, "why": "refused: " + problem})
        return t
    memo = f"{MEMO_MARK} {o['order_id'][:24]}" if o["memo_ok"] else None
    uri, builder = order_uri(o["address"], o["amount_zat"], memo, network)
    row = {"kind": "order_created", **o, "at": at, "amount_cents": policy.reload_cents, "balance_cents": balance,
           "why": why, "idempotency_key": key, "memo": memo, "uri": uri, "builder": builder}
    _row(ledger, t, row)
    t.action, t.order = "ordered", row
    t.reasons.append(why)
    _finish(t, ledger, earned, other_committed_zat, day)
    return _pay(t, ledger, row, signer, network, at, dry_run, earned, other_committed_zat, day)


def _pay(t: Tick, ledger: dict[str, Any], order: dict[str, Any], signer: Signer, network: str, at: str,
         dry_run: bool, earned: int, other: int, day: str) -> Tick:
    _finish(t, ledger, earned, other, day)
    if dry_run or not signer.automatic:
        t.reasons.append(f"signer: {signer.name}; pay the link, Overpay credits what arrives"
                         + (" (dry run: nothing sent)" if dry_run else ""))
        return t
    txid = signer.pay(order, network)
    _row(ledger, t, {"kind": "order_paid", "order_id": order["order_id"], "txid": txid, "at": at,
                     "amount_zat": int(order["amount_zat"]), "signer": signer.name,
                     "why": f"sent by {signer.name}"})
    t.action = "paid"
    t.reasons.append(f"paid by {signer.name}: txid {txid}")
    return _finish(t, ledger, earned, other, day)


def _finish(t: Tick, ledger: dict[str, Any], earned: int, other: int, day: str) -> Tick:
    committed = committed_zat(ledger) + int(other)
    t.numbers |= {"committed_zat": committed, "available_zat": max(earned - committed, 0),
                  "sent_today_zat": sum(int(p.get("amount_zat") or 0) for p in _rows(ledger, "order_paid")
                                        if str(p.get("at") or "")[:10] == day)
                  + sum(int(o.get("amount_zat") or 0) for o in open_orders(ledger) if str(o.get("at") or "")[:10] == day)}
    return t


def history(ledger: dict[str, Any]) -> list[str]:
    """One line per ledger row, oldest first: what happened to each reload and why."""
    out = []
    for r in ledger.get("rows") or []:
        if not isinstance(r, dict):
            continue
        k = r.get("kind")
        amt = f" {_zec(r['amount_zat'])} ZEC" if isinstance(r.get("amount_zat"), int) else ""
        tx = f" tx {r['txid']}" if r.get("txid") else ""
        out.append(f"  {r.get('at', '?')}  {k:<15} {r.get('order_id') or '-'}{amt}{tx}  ({r.get('why', '')})")
    return out
