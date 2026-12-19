"""Credits from earned ZEC: the paid AI service asks for its own Overpay reload (docs/OVERPAY.md).

The service sells reports for ZEC (core/paid_report.py) and pays Overpay for inference from prepaid
credits. This module closes the loop without ever holding a spending key:

* it reads the books (ZEC earned per UTC day, AI spend per day) and the Overpay credits balance
  (``GET /api/v1/merchant_credits``, read-only; or the last reading minus the AI spend since);
* when the balance is below the threshold, it writes a reload REQUEST: a ZIP 321 payment link to
  Overpay's standing deposit address (``GET /api/v1/merchant_credits/allowance_address``: "whatever
  arrives there, at any time, is credited") with the amount and a memo naming the request;
* the treasurer pays that link from their own wallet; ``confirm`` then records the payment, checked
  on chain through the service's watch-only wallet when it can see it, else marked unverified.

Policy, all enforced in :func:`decide` and :func:`confirm`:

* never more than earned: requests (open and paid) never add up to more ZEC than the books say the
  service received on this network;
* one open request at a time: while a request is unpaid, the same request is returned;
* daily caps in ZEC and in number of requests (UTC day);
* idempotent: the same network, day, amount and address give the same request id; a second run
  returns the existing row and writes nothing;
* a txid confirms one request once: a replayed txid is refused, so is a txid that is an incoming
  sale of the service;
* testnet coins buy no credits: on any network but mainnet the decision is computed and shown, and
  no request is written.

The ledger is one JSON file (``data/treasury.json`` or ``TREASURY_FILE``), written atomically; rows are
``balance_read``, ``reload_requested`` and ``reload_paid``. Nothing here sends money or orders anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from .memo import CROCKFORD
from .models import ZAT_PER_ZEC

LEDGER_FILE = "treasury.json"
FORMAT = "ashyq-qor-treasury/1"
MEMO_MARK = "AQ1 RELOAD"
ID_LEN = 10
OVERPAY_MIN_CENTS = 100  # "in ZEC, at least $1" (overpay.com/docs/credits)
_TXID = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(rf"^[{CROCKFORD}]{{{ID_LEN}}}$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class TreasuryError(ValueError):
    """A confirm or a request the policy refuses (replay, wrong tx, nothing to confirm, ...)."""


@dataclass
class Policy:
    threshold_cents: float = 200.0       # reload when the core credits balance is below this (US cents)
    reload_zat: int = 5_000_000          # 0.05 ZEC per reload, at most
    day_cap_zat: int = 10_000_000        # at most 0.1 ZEC requested per UTC day
    day_cap_count: int = 1               # at most one request per UTC day
    min_conf: int = 1                    # confirmations a paid reload needs to count as verified

    def problems(self) -> list[str]:
        out = []
        if not (self.threshold_cents >= 0):
            out.append("threshold must be >= 0 cents")
        for k in ("reload_zat", "day_cap_zat", "day_cap_count"):
            if int(getattr(self, k)) <= 0:
                out.append(f"{k} must be > 0")
        if self.min_conf < 1:
            out.append("min_conf must be >= 1")
        return out


# --- the books: what the service earned and spent ----------------------------------------------


def income_by_day(book: dict[str, Any]) -> dict[str, int]:
    """zat received per UTC day: every confirmed incoming sale the book read (duplicates and conflicts
    included, as in the books), by the day the payment was seen."""
    out: dict[str, int] = {}
    for p in (book.get("payments") or {}).values():
        if not isinstance(p, dict):
            continue
        z = p.get("amount_zat")
        if not isinstance(z, int) or isinstance(z, bool) or z <= 0:
            continue
        day = str(p.get("seen_at") or "")[:10]
        day = day if _DAY.match(day) else "unknown"
        out[day] = out.get(day, 0) + z
    return dict(sorted(out.items()))


def spend_by_day(book: dict[str, Any]) -> dict[str, float]:
    """US cents Overpay charged per UTC day of delivery (every model call of a report)."""
    from .inference import add_cents

    out: dict[str, float] = {}
    for r in (book.get("reports") or {}).values():
        if not isinstance(r, dict) or r.get("status") != "delivered":
            continue
        day = str(r.get("delivered_at") or "")[:10]
        day = day if _DAY.match(day) else "unknown"
        out[day] = add_cents(out.get(day, 0), r.get("charged_cents") or 0)
    return dict(sorted(out.items()))


def earned_zat(book: dict[str, Any]) -> int:
    return sum(income_by_day(book).values())


# --- the ledger -------------------------------------------------------------------------------


def ledger_path(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    if env.get("TREASURY_FILE"):
        return Path(env["TREASURY_FILE"])
    from .inference import data_dir

    return data_dir(env) / LEDGER_FILE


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
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".treasury-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def claim_ledger(ledger: dict[str, Any], network: str) -> None:
    if ledger.get("network") not in (None, network):
        raise TreasuryError(f"the ledger was written on {ledger['network']}, the service is on {network}")
    ledger["network"] = network


def _rows(ledger: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [r for r in ledger.get("rows") or [] if isinstance(r, dict) and r.get("kind") == kind]


def requests(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    return _rows(ledger, "reload_requested")


def paid_rows(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    return _rows(ledger, "reload_paid")


def paid_for(ledger: dict[str, Any], rid: str) -> dict[str, Any] | None:
    return next((p for p in paid_rows(ledger) if p.get("id") == rid), None)


def open_requests(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in requests(ledger) if paid_for(ledger, r.get("id")) is None]


def committed_zat(ledger: dict[str, Any]) -> int:
    """ZEC already reloaded or asked for: each request counts with its amount, or with what was paid
    for it if that was more. Open requests count too, so two runs can never ask for the same coins."""
    total = 0
    for r in requests(ledger):
        p = paid_for(ledger, r.get("id"))
        total += max(int(r.get("amount_zat") or 0), int((p or {}).get("amount_zat") or 0))
    return total


def request_id(network: str, day: str, amount_zat: int, address: str) -> str:
    """10 Crockford characters of sha256(network|day|amount|address): same inputs, same request."""
    d = hashlib.sha256("|".join(("ashyq-qor-reload", network, day, str(int(amount_zat)), address)).encode()).digest()
    n = int.from_bytes(d[:8], "big") >> (64 - 5 * ID_LEN)
    return "".join(CROCKFORD[(n >> (5 * i)) & 31] for i in reversed(range(ID_LEN)))


def reload_memo(rid: str) -> str:
    return f"{MEMO_MARK} {rid}"


# --- Overpay, read-only ------------------------------------------------------------------------
#
# Overpay's public API (overpay.com/api/v1/docs, read 19 Dec 2026), credits side:
#   GET  /api/v1/merchant_credits                     data[]: balance_cents, core (true: what inference spends), ...
#   GET  /api/v1/merchant_credits/allowance_address   data: coin, address, payment_uri, required_confirmations,
#                                                     balance_cents, created_at ("whatever arrives there is credited")
#   GET  /api/v1/merchant_credits/transactions        data[]: type (load|spend|refund), amount_cents,
#                                                     balance_before_cents, balance_after_cents, ...; next_cursor
#   POST /api/v1/merchant_credits/load/zcash          {amount_cents} -> order_id, address, amount_zec, expires_at, ...
# Only the GETs are called here. The POST creates an order with a fresh address and an expiry; the
# standing allowance address needs neither, so the service never calls it. None of them takes a memo.


def _overpay(env: dict[str, str] | None) -> tuple[Any, str, str, float]:
    from . import inference as inf

    env = dict(os.environ) if env is None else env
    key = env.get("OVERPAY_API_KEY", "").strip()
    if not key:
        raise TreasuryError("OVERPAY_API_KEY is not set")
    base = (env.get("OVERPAY_BASE_URL") or inf.OVERPAY_BASE).strip().rstrip("/")
    if (bad := inf._check_base(base)):
        raise TreasuryError("OVERPAY_BASE_URL: " + bad)
    import urllib.request

    return urllib.request.build_opener(inf._NoRedirect), base, key, inf._timeout(env)


def overpay_core_balance(env: dict[str, str] | None = None) -> float | None:
    """The core credits balance in US cents (GET /api/v1/merchant_credits, the row with ``core: true``)."""
    from . import inference as inf

    opener, base, key, timeout = _overpay(env)
    rows = inf._json_request(opener, f"{base}/api/v1/merchant_credits", key, timeout).get("data") or []
    core = [c for c in rows if isinstance(c, dict) and c.get("core")]
    return inf.cents(core[0].get("balance_cents")) if core else None


def overpay_allowance(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Overpay's standing ZEC deposit address for the account (GET only): address, coin,
    required_confirmations, balance_cents. Raises if the answer is not a mainnet shielded address."""
    from . import inference as inf
    from .address import AddressError, classify

    opener, base, key, timeout = _overpay(env)
    d = inf._json_request(opener, f"{base}/api/v1/merchant_credits/allowance_address", key, timeout).get("data") or {}
    addr = d.get("address") if isinstance(d, dict) else None
    if not isinstance(addr, str) or d.get("coin") != "zcash":
        raise TreasuryError("Overpay gave no zcash allowance address")
    try:
        info = classify(addr)
    except AddressError as e:
        raise TreasuryError(f"Overpay's allowance address: {e}") from None
    if info.network != "main" or not info.supports_memo:
        raise TreasuryError("Overpay's allowance address is not a mainnet shielded address")
    conf = d.get("required_confirmations")
    return {"address": addr, "coin": "zcash", "balance_cents": inf.cents(d.get("balance_cents")),
            "required_confirmations": conf if isinstance(conf, int) and not isinstance(conf, bool) else None}


# --- the payment link ------------------------------------------------------------------------


def find_zip321_kit() -> Path | None:
    """The sibling zip321-kit checkout (ZIP321_KIT_DIR, else a folder next to this repository or one of
    its parents); None if not found. Only read."""
    root = Path(__file__).resolve().parent.parent
    if os.environ.get("ZIP321_KIT_DIR"):
        p = Path(os.environ["ZIP321_KIT_DIR"])
        return p if (p / "zip321" / "uri.py").is_file() else None
    for anc in [root, *root.parents]:
        p = anc.parent / "zip321-kit"
        if (p / "zip321" / "uri.py").is_file():
            return p
    return None


def kit_uri(address: str, amount_zat: int, memo: str, network: str | None = "main") -> str | None:
    """The link as zip321-kit builds it (it parses its own output back), or None if the kit is not
    importable. The kit is on sys.path only during this call, and its modules are dropped afterwards
    unless it was already imported, so the rest of the process sees no change."""
    kit = find_zip321_kit()
    before = {k for k in sys.modules if k == "zip321" or k.startswith("zip321.")}
    added = kit is not None and str(kit) not in sys.path
    if added:
        sys.path.insert(0, str(kit))
    try:
        try:
            from zip321.uri import Payment as KP, build  # type: ignore[import-not-found]
        except ImportError:
            return None
        return build(KP(address=address, amount_zat=int(amount_zat), memo=memo.encode("utf-8")), network=network)
    finally:
        if added:
            sys.path.remove(str(kit))
            for k in [k for k in sys.modules if (k == "zip321" or k.startswith("zip321.")) and k not in before]:
                del sys.modules[k]


def own_uri(address: str, amount_zat: int, memo: str) -> str:
    from .zip321 import payment_uri

    return payment_uri(address, int(amount_zat), memo)


def build_uri(address: str, amount_zat: int, memo: str, network: str = "main") -> tuple[str, str]:
    """(uri, builder): zip321-kit's link when importable, else ours. Both are built when the kit is
    there, and a disagreement is an error (tests/test_treasury.py checks the same on fixed vectors)."""
    mine = own_uri(address, amount_zat, memo)
    try:
        theirs = kit_uri(address, amount_zat, memo, network if network in ("main", "test", "regtest") else None)
    except Exception as e:  # noqa: BLE001 - the kit refused the address or the memo: say so, never guess
        raise TreasuryError(f"zip321-kit refused the link: {e}") from None
    if theirs is None:
        return mine, "core.zip321"
    if theirs != mine:
        raise TreasuryError("zip321-kit and core.zip321 built different links; nothing written")
    return theirs, "zip321-kit (checked against core.zip321)"


# --- the decision -----------------------------------------------------------------------------


@dataclass
class Decision:
    action: str                     # request | existing | none
    reasons: list[str] = field(default_factory=list)
    request: dict[str, Any] | None = None
    numbers: dict[str, Any] = field(default_factory=dict)


def _zec(zat: int) -> str:
    return f"{Decimal(int(zat)) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".")


def decide(book: dict[str, Any], ledger: dict[str, Any], *, network: str, policy: Policy,
           balance_cents: float | None, balance_source: str, address: str | None, today: str,
           usd_per_zec: float | None = None, now: str | None = None) -> Decision:
    """Whether to ask for a reload now, and for how much. Pure: writes nothing (see :func:`record_request`)."""
    if (bad := policy.problems()):
        raise TreasuryError("; ".join(bad))
    earned, committed = earned_zat(book), committed_zat(ledger)
    today_rows = [r for r in requests(ledger) if r.get("day") == today]
    numbers = {"network": network, "earned_zat": earned, "committed_zat": committed,
               "available_zat": max(earned - committed, 0), "balance_cents": balance_cents,
               "balance_source": balance_source, "threshold_cents": policy.threshold_cents,
               "today": today, "requested_today_zat": sum(int(r.get("amount_zat") or 0) for r in today_rows),
               "requests_today": len(today_rows), "income_by_day": income_by_day(book),
               "ai_spend_by_day": spend_by_day(book)}
    d = Decision("none", numbers=numbers)
    if (open_ := open_requests(ledger)):
        r = open_[0]
        return Decision("existing", [f"request {r['id']} of {r['day']} is not paid yet: pay it or confirm it first"],
                        r, numbers)
    if balance_cents is None:
        d.reasons.append("credits balance unknown: read it live (--live) or give --balance-cents")
        return d
    if balance_cents >= policy.threshold_cents:
        d.reasons.append(f"credits {balance_cents:g} cents, not below the threshold {policy.threshold_cents:g}")
        return d
    if len(today_rows) >= policy.day_cap_count:
        d.reasons.append(f"daily cap: {len(today_rows)} of {policy.day_cap_count} requests already today")
        return d
    left_today = policy.day_cap_zat - numbers["requested_today_zat"]
    amount = min(policy.reload_zat, numbers["available_zat"], left_today)
    if numbers["available_zat"] <= 0:
        d.reasons.append(f"nothing earned left to reload: earned {_zec(earned)}, already reloaded or asked "
                         f"{_zec(committed)}")
        return d
    if left_today <= 0:
        d.reasons.append(f"daily cap: {_zec(policy.day_cap_zat)} ZEC already requested today")
        return d
    numbers["amount_zat"] = amount
    if usd_per_zec:
        usd_cents = float(Decimal(amount) / ZAT_PER_ZEC * Decimal(str(usd_per_zec)) * 100)
        numbers["amount_cents_at_rate"] = round(usd_cents, 4)
        if usd_cents < OVERPAY_MIN_CENTS:
            d.reasons.append(f"{_zec(amount)} ZEC is about {usd_cents / 100:.2f} USD at {usd_per_zec:g} USD/ZEC: "
                             "below Overpay's $1 minimum load; waiting for more earnings")
            return d
    if network != "main":
        d.reasons.append(f"{network}net coins buy no Overpay credits: would ask {_zec(amount)}, nothing written")
        return d
    if not address:
        d.reasons.append("no Overpay deposit address: read it live (--live) or give --deposit-address")
        return d
    from .address import AddressError, classify

    try:
        info = classify(address)
    except AddressError as e:
        raise TreasuryError(f"deposit address: {e}") from None
    if info.network != "main" or not info.supports_memo:
        raise TreasuryError("deposit address must be a mainnet shielded address (it carries the memo)")
    rid = request_id(network, today, amount, address)
    if (same := next((r for r in requests(ledger) if r.get("id") == rid), None)) is not None:
        return Decision("existing", [f"request {rid} was already written for this day and amount"], same, numbers)
    memo = reload_memo(rid)
    uri, builder = build_uri(address, amount, memo, network)
    req = {"kind": "reload_requested", "id": rid, "day": today, "at": now or today, "network": network,
           "amount_zat": amount, "address": address, "memo": memo, "uri": uri, "builder": builder,
           "balance_cents": balance_cents, "balance_source": balance_source}
    return Decision("request", [f"credits {balance_cents:g} cents below {policy.threshold_cents:g}: ask "
                                f"{_zec(amount)} ZEC of the {_zec(numbers['available_zat'])} earned and not reloaded"],
                    req, numbers)


def record_request(ledger: dict[str, Any], d: Decision) -> bool:
    """Append the decision's request to the ledger; False if there is nothing new to write."""
    if d.action != "request" or d.request is None:
        return False
    if any(r.get("id") == d.request["id"] for r in requests(ledger)):
        return False
    ledger.setdefault("rows", []).append(dict(d.request))
    return True


def record_balance(ledger: dict[str, Any], cents: float, at: str, source: str = "overpay") -> None:
    ledger.setdefault("rows", []).append({"kind": "balance_read", "cents": cents, "at": at, "source": source})


def estimated_balance(ledger: dict[str, Any], book: dict[str, Any]) -> tuple[float | None, str]:
    """The last live reading minus every AI charge delivered after it (a lower bound: loads that
    arrived since are not added). (None, why) if nothing was ever read."""
    from .inference import add_cents

    reads = [r for r in _rows(ledger, "balance_read") if isinstance(r.get("cents"), (int, float))]
    if not reads:
        return None, "no reading yet"
    last = max(reads, key=lambda r: str(r.get("at") or ""))
    spent = 0.0
    for r in (book.get("reports") or {}).values():
        if isinstance(r, dict) and r.get("status") == "delivered" and str(r.get("delivered_at") or "") > str(last["at"]):
            spent = add_cents(spent, r.get("charged_cents") or 0)
    return float(round(Decimal(str(last["cents"])) - Decimal(str(spent)), 4)), \
        f"books: Overpay reading of {last['at']} minus {spent:g} cents of AI charged since"


# --- confirming a paid reload -------------------------------------------------------------------


def confirm(ledger: dict[str, Any], txid: str, *, book: dict[str, Any] | None = None, chain: Any = None,
            rid: str | None = None, now: str = "", min_conf: int = 1, offline_why: str = "") -> dict[str, Any]:
    """Record ``reload_paid`` for one open request (``rid``, else the oldest open one) and return the row.

    With ``chain`` (the service's watch-only wallet behind core.paid_report.receive_only) the tx must be
    an outgoing one of that wallet, confirmed, of at least the requested amount (fee included) and with
    the request's memo; anything else is refused. A tx the wallet does not see (paid from a wallet that
    is not the service's) and a confirm without a chain are recorded with ``verified: false`` and why."""
    txid = (txid or "").strip().lower()
    if not _TXID.match(txid):
        raise TreasuryError("txid must be 64 hex characters")
    if any(p.get("txid") == txid for p in paid_rows(ledger)):
        raise TreasuryError(f"txid {txid[:12]}... already confirmed a reload: replay refused")
    if txid in ((book or {}).get("payments") or {}):
        raise TreasuryError("this txid is an incoming sale of the service, not a reload")
    open_ = open_requests(ledger)
    if rid is not None:
        if not _ID.match(rid):
            raise TreasuryError("request id must be 10 Crockford characters")
        req = next((r for r in requests(ledger) if r.get("id") == rid), None)
        if req is None:
            raise TreasuryError(f"no request {rid}")
        if paid_for(ledger, rid) is not None:
            raise TreasuryError(f"request {rid} is already paid")
    elif open_:
        req = min(open_, key=lambda r: str(r.get("at") or ""))
    else:
        raise TreasuryError("no open reload request to confirm")
    row: dict[str, Any] = {"kind": "reload_paid", "id": req["id"], "txid": txid, "at": now,
                           "amount_zat": int(req["amount_zat"]), "verified": False}
    if chain is None:
        row["why"] = offline_why or "offline: no wallet to check the tx against; recorded as unverified"
    else:
        tx = next((t for t in chain.list_transactions() if t.txid == txid), None)
        if tx is None:
            row["why"] = ("not seen by the service's watch-only wallet (paid from another wallet?): "
                          "recorded as unverified")
        else:
            if tx.direction != "out":
                raise TreasuryError("the tx is not a payment out of the service's wallet")
            if tx.block_height is None or tx.confirmations < min_conf:
                raise TreasuryError(f"the tx has {max(tx.confirmations, 0)} of {min_conf} confirmations: try later")
            if tx.amount_zat < int(req["amount_zat"]):
                raise TreasuryError(f"the tx moved {tx.amount_zat} zat, the request asks {req['amount_zat']}")
            if (tx.memo_raw or "").strip() != req["memo"]:
                raise TreasuryError(f"the tx memo is not {req['memo']!r}")
            row |= {"verified": True, "amount_zat": int(tx.amount_zat), "height": tx.block_height,
                    "why": f"outgoing tx of the watch-only wallet, {tx.confirmations} confirmations, memo matches "
                           "(amount includes the network fee)"}
    ledger.setdefault("rows", []).append(row)
    return row


# --- what #/books shows -------------------------------------------------------------------------


def public_credits(ledger: dict[str, Any], *, balance_source: str | None = None) -> dict[str, Any]:
    """The credits line of #/books: where the balance comes from, the last request (day, amount, paid or
    not, verified or not, txid). No address, memo, link or balance figure beyond what is listed."""
    reqs = sorted(requests(ledger), key=lambda r: str(r.get("at") or ""))
    out: dict[str, Any] = {"balance_source": balance_source if balance_source in ("overpay", "books") else "none",
                           "requests": len(reqs), "paid": sum(paid_for(ledger, r.get("id")) is not None for r in reqs)}
    if reqs:
        r = reqs[-1]
        p = paid_for(ledger, r.get("id"))
        out["last"] = {"day": r.get("day") if _DAY.match(str(r.get("day") or "")) else None,
                       "amount_zat": int(r.get("amount_zat") or 0),
                       "status": "unpaid" if p is None else "paid_verified" if p.get("verified") else "paid_unverified",
                       "txid": (p or {}).get("txid") if _TXID.match(str((p or {}).get("txid") or "")) else None}
    return out


def summary(ledger: dict[str, Any]) -> list[str]:
    out = []
    for r in requests(ledger):
        p = paid_for(ledger, r.get("id"))
        st = "unpaid" if p is None else ("paid, verified" if p.get("verified") else "paid, UNVERIFIED")
        out.append(f"  {r['day']} {r['id']} {_zec(r['amount_zat'])} ZEC  {st}" + (f"  tx {p['txid']}" if p else ""))
    return out
