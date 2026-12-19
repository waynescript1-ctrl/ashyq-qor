"""Paid AI report: pay a little ZEC with a memo, get a campaign's audit in plain words (docs/OVERPAY.md).

Flow. Anyone asks for a quote (``python -m tools paidreport quote <slug> --lang ru``): a fresh nonce
and the memo ``AQ1 RPT <slug> <lang> <nonce>`` for :data:`PRICE_ZAT` to the service's shielded
address. The service reads its own wallet through the watch-only view (the same ChainAdapter as the
fund: core/chain_zecd.py or the MockChain), finds the payment by its memo, and only then orders the
rewording from a model (core/inference.py, e.g. Overpay's inference API). The numbers come from the
recomputed audit (core/explain.py); the model's wording is used only if the strict fact guard passes,
otherwise the template text is published. The report is kept under its nonce
(``GET /api/reports/<nonce>``, ``python -m tools paidreport show <nonce>``).

Rules, all in :func:`process`:

* a payment counts once its transaction has ``min_conf`` confirmations; before that it is listed as
  waiting and nothing is ordered;
* a transaction is read once (``payments`` is keyed by txid): a rescan or a reorg replaying the same
  txid never orders a second report;
* underpaid: kept, the nonce waits; another payment with the same memo tops it up;
* the same nonce paid again after delivery (or with another campaign or language): recorded as
  revenue, flagged ``duplicate`` / ``conflict``, no second model call;
* unknown campaign: recorded, no report;
* refunds are out of scope: an overpayment, a duplicate or a payment for an unknown campaign is
  kept and shown in the books, nothing is sent back automatically.

The memo deliberately has no ``|``: core/memo.py reads it as a foreign memo with no campaign, so a
report payment never counts as a donation or a vote of any campaign.

Books (:func:`books`): ZEC received against what the model calls cost (Overpay ``captured_cents``),
per report and in total, and whether the service has paid for its own inference. Turning earned ZEC
into Overpay credits is a separate transfer from a spending wallet to the address Overpay gives
(``GET /api/v1/merchant_credits/allowance_address`` or ``POST /api/v1/merchant_credits/load/zcash``,
mainnet ZEC only); this module does not move money.

Network (docs/MAINNET.md): ``ZCASH_NETWORK`` (test|main, default test) is the one setting. A quote to an
address of the other network is refused, a book written on one network is never read on the other, and
:func:`receive_only` wraps the wallet so that no spend or send RPC can leave the service, on any network.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .memo import CROCKFORD, SLUG_RE, memo_to_text
from .models import ZAT_PER_ZEC, LedgerTx
from .zip321 import payment_uri

PRICE_ZAT = 100_000          # 0.001 of the network's coin per report (coin_name: ZEC on mainnet)
NONCE_LEN = 10               # Crockford base32, 50 random bits
MIN_CONF = 1
LANGS = ("kk", "ru", "en")
BOOK_FILE = "paid_reports.json"
MARK = "AQ1 RPT"
_MEMO_RE = re.compile(rf"^AQ1[ \t]+RPT[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\S+)$", re.I)
_NONCE_RE = re.compile(rf"^[{CROCKFORD}]{{{NONCE_LEN}}}$")
_FIX = str.maketrans({"I": "1", "L": "1", "O": "0"})
NETWORK_ENV = "ZCASH_NETWORK"
# what a receive-only service may ask its wallet; anything else (z_sendmany, sendtoaddress, ...) is refused
READ_RPCS = frozenset({"getblockcount", "getblockhash", "getblockheader", "getblockchaininfo", "getwalletinfo",
                       "getbalance", "getnewaddress", "z_listtransactions", "z_validateaddress", "listaddresses"})


class NetworkError(ValueError):
    """The service's network, its viewing key, its addresses, its wallet or its book disagree."""


class SpendRefused(RuntimeError):
    """A receive-only service was asked to call a wallet method that is not a read."""


def service_network(env: dict[str, str] | None = None) -> str:
    """``test`` (default) or ``main`` (also ``regtest``) from ZCASH_NETWORK; NetworkError on anything else."""
    from .address import AddressError, network_name

    env = dict(os.environ) if env is None else env
    try:
        return network_name(env.get(NETWORK_ENV, "").strip() or "test") or "test"
    except AddressError as e:
        raise NetworkError(f"{NETWORK_ENV}: {e}") from None


def network_label(network: str) -> str:
    return {"main": "mainnet", "test": "testnet"}.get(network, network)


def coin_name(network: str) -> str:
    """ZEC on mainnet; TAZ (free test coins, no market price) elsewhere."""
    return "ZEC" if network == "main" else "TAZ"


def credits_note(network: str = "test") -> str:
    tail = ("" if network == "main" else
            f" {network_label(network).capitalize()} {coin_name(network)} cannot load credits.")
    return ("Converting earned ZEC into Overpay credits is a separate step: send mainnet ZEC from a spending "
            "wallet to the address Overpay gives (GET /api/v1/merchant_credits/allowance_address, or "
            "POST /api/v1/merchant_credits/load/zcash for one load; overpay.com/credits/load in the browser)."
            + tail + " This service does not move money by itself.")


CREDITS_NOTE = credits_note("test")


def network_problems(network: str, *, ufvk: str | None = None, addresses: Iterable[str] = (),
                     wallet_network: str | None = None, book: dict[str, Any] | None = None) -> list[str]:
    """Every way the given pieces disagree with ``network`` (empty list: they agree). No network calls."""
    from .address import AddressError, classify, classify_viewing_key

    out: list[str] = []
    want = network_label(network)
    if ufvk:
        try:
            vk = classify_viewing_key(ufvk.strip())
            if vk.network != network:
                out.append(f"viewing key is for {network_label(vk.network)}, the service runs on {want}")
            elif vk.kind not in ("ufvk", "uivk"):
                out.append(f"viewing key is a {vk.kind}; give the Unified Full Viewing Key")
        except AddressError as e:
            out.append(f"viewing key: {e}")
    for a in addresses:
        try:
            info = classify(a)
        except AddressError as e:
            out.append(f"address {a[:16]}...: {e}")
            continue
        if info.network != network:
            out.append(f"address {a[:16]}... is for {network_label(info.network)}, the service runs on {want}")
        elif not info.supports_memo:
            out.append(f"address {a[:16]}... is {info.kind}: it cannot receive the report memo")
    if wallet_network and wallet_network != network:
        out.append(f"the wallet is on {network_label(wallet_network)}, the service runs on {want}")
    if book is not None and book_network(book) not in (None, network):
        out.append(f"the book {BOOK_FILE} holds {network_label(book_network(book) or '')} payments, the service "
                   f"runs on {want}: give PAID_REPORTS_FILE a separate file")
    return out


def require_network(network: str, **pieces: Any) -> None:
    """:func:`network_problems`, raised as one NetworkError (the service refuses to start)."""
    problems = network_problems(network, **pieces)
    if problems:
        raise NetworkError("; ".join(problems))


class ReceiveOnlyRpc:
    """Passes the read methods of :data:`READ_RPCS` to the wallet; every other method raises SpendRefused
    before anything is sent (an allow list: a send method nobody thought of is refused too)."""

    receive_only = True

    def __init__(self, rpc: Any):
        self._rpc = rpc

    def call(self, method: str, *params: Any) -> Any:
        if str(method).strip().lower() not in READ_RPCS:
            raise SpendRefused(f"{method}: refused, the paid report service is receive-only")
        return self._rpc.call(method, *params)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rpc, name)


def receive_only(chain: Any) -> Any:
    """The same chain with its wallet RPC behind :class:`ReceiveOnlyRpc` (a chain without one is unchanged)."""
    rpc = getattr(chain, "rpc", None)
    if rpc is not None and not getattr(rpc, "receive_only", False):
        chain.rpc = ReceiveOnlyRpc(rpc)
    return chain


# --- memo -----------------------------------------------------------------------------


def new_nonce() -> str:
    return "".join(secrets.choice(CROCKFORD) for _ in range(NONCE_LEN))


def normalize_nonce(nonce: str) -> str | None:
    """Upper case, O->0, I/L->1; None unless it is NONCE_LEN Crockford characters."""
    if not isinstance(nonce, str):
        return None
    n = nonce.strip().upper().translate(_FIX)
    return n if _NONCE_RE.match(n) else None


def report_memo(slug: str, lang: str, nonce: str) -> str:
    n = normalize_nonce(nonce)
    if not SLUG_RE.match(slug or "") or lang not in LANGS or n is None:
        raise ValueError("report memo needs a campaign slug, kk|ru|en and a nonce")
    return f"{MARK} {slug} {lang} {n}"


def parse_report_memo(memo: str | bytes | None) -> tuple[str, str, str] | None:
    """(slug, lang, nonce) of ``AQ1 RPT <slug> <lang> <nonce>``, else None. Never raises."""
    try:
        text = memo_to_text(memo).strip()
    except Exception:  # noqa: BLE001 - a memo from any wallet must not break the service
        return None
    if not text.isascii() or len(text) > 120:
        return None
    m = _MEMO_RE.match(text)
    if not m:
        return None
    slug, lang, nonce = m.group(1).lower(), m.group(2).lower(), normalize_nonce(m.group(3))
    if not SLUG_RE.match(slug) or lang not in LANGS or nonce is None:
        return None
    return slug, lang, nonce


def quote(slug: str, lang: str, address: str, price_zat: int = PRICE_ZAT, nonce: str | None = None,
          network: str | None = None) -> dict[str, Any]:
    """What the buyer pays: address, amount, memo and the ZIP 321 link (for a QR or a wallet).

    The address must take memos on ``network`` (default: ZCASH_NETWORK, test): NetworkError otherwise,
    so a testnet address is never offered for mainnet ZEC, nor the other way round."""
    network = network or service_network()
    problems = network_problems(network, addresses=[address])
    if problems:
        raise NetworkError(problems[0])
    n = normalize_nonce(nonce) if nonce else new_nonce()
    if n is None:
        raise ValueError("bad nonce")
    memo = report_memo(slug, lang, n)
    return {"nonce": n, "campaign": slug, "lang": lang, "amount_zat": price_zat, "address": address,
            "memo": memo, "uri": payment_uri(address, price_zat, memo), "network": network}


# --- the book (one JSON file, written atomically by the service, read by the API) ---------


def book_path(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    if env.get("PAID_REPORTS_FILE"):
        return Path(env["PAID_REPORTS_FILE"])
    from .inference import data_dir

    return data_dir(env) / BOOK_FILE


def empty_book(price_zat: int = PRICE_ZAT) -> dict[str, Any]:
    return {"version": 1, "price_zat": price_zat, "reports": {}, "payments": {}, "waiting": {}}


def load_book(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_book()
    if not isinstance(d, dict) or not all(isinstance(d.get(k), dict) for k in ("reports", "payments")):
        return empty_book()
    d.setdefault("waiting", {})
    d.setdefault("price_zat", PRICE_ZAT)
    return d


def book_network(book: dict[str, Any]) -> str | None:
    """The network a book was written on; an older book with entries and no mark is testnet; None: fresh."""
    if book.get("network"):
        return str(book["network"])
    return "test" if book.get("reports") or book.get("payments") or book.get("waiting") else None


def claim_book(book: dict[str, Any], network: str) -> None:
    """Mark ``book`` as written on ``network``; NetworkError if it already holds another network's payments."""
    require_network(network, book=book)
    book["network"] = network


def save_book(path: Path, book: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".paid-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(book, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# --- processing ---------------------------------------------------------------------------

# make_report(slug, lang) -> {"text", "source", "note", "as_of_height", "charge": {charged_cents, ...}}
MakeReport = Callable[[str, str], "dict[str, Any]"]


@dataclass
class Event:
    kind: str       # waiting | paid | underpaid | held | delivered | duplicate | conflict | unknown_campaign | error
    nonce: str
    txid: str = ""
    detail: str = ""

    def line(self) -> str:
        return f"{self.kind:<16} {self.nonce} {self.txid[:12]} {self.detail}".rstrip()


def process(book: dict[str, Any], txs: Iterable[LedgerTx], *, campaigns: set[str], make_report: MakeReport,
            min_conf: int = MIN_CONF, now: Callable[[], str] = _now,
            can_order: Callable[[], bool] | None = None, network: str | None = None) -> list[Event]:
    """Read incoming report payments into ``book`` and deliver every nonce that is fully paid.

    ``can_order`` (optional) is asked before each model order; False holds the paid report (status stays
    ``paid``, ``held: daily_cap``) until a later pass, e.g. when a daily AI spend cap is reached.
    ``network`` (optional) marks the book; a book of another network raises NetworkError, nothing read."""
    if network is not None:
        claim_book(book, network)
    price = int(book.get("price_zat") or PRICE_ZAT)
    events: list[Event] = []
    waiting: dict[str, Any] = {}
    for tx in txs:
        if tx.direction != "in" or tx.txid in book["payments"]:
            continue  # spends are not sales; a txid already read is never read again (replay)
        parsed = parse_report_memo(tx.memo_raw)
        if parsed is None:
            continue
        slug, lang, nonce = parsed
        if tx.block_height is None or tx.confirmations < min_conf:
            waiting[nonce] = {"campaign": slug, "lang": lang, "amount_zat": tx.amount_zat,
                              "confirmations": max(tx.confirmations, 0), "needs": min_conf}
            events.append(Event("waiting", nonce, tx.txid, f"{max(tx.confirmations, 0)}/{min_conf} confirmations"))
            continue
        pay = {"nonce": nonce, "campaign": slug, "lang": lang, "amount_zat": tx.amount_zat,
               "height": tx.block_height, "seen_at": tx.seen_at}
        r = book["reports"].get(nonce)
        if r is None:
            r = book["reports"][nonce] = {"nonce": nonce, "campaign": slug, "lang": lang, "status": "underpaid",
                                          "paid_zat": 0, "extra_zat": 0, "txids": [], "created_at": now()}
        if (r["campaign"], r["lang"]) != (slug, lang):
            pay["status"] = "conflict"  # someone reused a nonce for another report: kept, not delivered
            r["extra_zat"] += tx.amount_zat
            events.append(Event("conflict", nonce, tx.txid, f"nonce belongs to {r['campaign']} {r['lang']}"))
        elif r["status"] == "delivered":
            pay["status"] = "duplicate"  # paid again after delivery: revenue, no second model call
            r["extra_zat"] += tx.amount_zat
            events.append(Event("duplicate", nonce, tx.txid, "already delivered; kept, no refund"))
        else:
            pay["status"] = "counted"
            r["paid_zat"] += tx.amount_zat
            r["confirmations"] = tx.confirmations
            r["txids"].append(tx.txid)
            if slug not in campaigns:
                r["status"] = "unknown_campaign"
                events.append(Event("unknown_campaign", nonce, tx.txid, slug))
            elif r["paid_zat"] < price:
                r["status"] = "underpaid"
                events.append(Event("underpaid", nonce, tx.txid, f"{r['paid_zat']} of {price} zat"))
            else:
                r["status"] = "paid"
                events.append(Event("paid", nonce, tx.txid, f"{r['paid_zat']} zat"))
        book["payments"][tx.txid] = pay
    book["waiting"] = waiting
    for r in book["reports"].values():
        if r["status"] != "paid":
            continue
        if can_order is not None and not can_order():
            if r.get("held") != "daily_cap":
                events.append(Event("held", r["nonce"], "", "daily AI spend cap reached; ordered after it resets"))
            r["held"] = "daily_cap"
            continue
        r.pop("held", None)
        events.append(_deliver(r, make_report, now))
    return events


def _deliver(r: dict[str, Any], make_report: MakeReport, now: Callable[[], str]) -> Event:
    try:
        out = make_report(r["campaign"], r["lang"])
    except Exception as e:  # noqa: BLE001 - the payment stays "paid" and is tried again next pass
        r["last_error"] = type(e).__name__
        return Event("error", r["nonce"], "", f"report not built ({type(e).__name__}); retried next pass")
    charge = out.get("charge") or {}
    from .inference import cents

    r.update({"status": "delivered", "text": out["text"], "source": out.get("source", "template"),
              "note": out.get("note", ""), "backend": out.get("backend", ""),
              "as_of_height": out.get("as_of_height"), "delivered_at": now(),
              "charged_cents": cents(charge.get("charged_cents")) or 0.0,
              "authorized_cents": cents(charge.get("authorized_cents")) or 0.0,
              "order_id": str(charge.get("order_id") or "")})
    r.pop("last_error", None)
    return Event("delivered", r["nonce"], "", f"{r['source']} via {r['backend'] or 'none'}, "
                                              f"AI cost {r['charged_cents']} cents")


# --- what the buyer sees, and the books ------------------------------------------------------


def public_view(book: dict[str, Any], nonce: str) -> dict[str, Any] | None:
    """The report under its nonce (no txids), or a status while it waits; None if never seen."""
    n = normalize_nonce(nonce)
    if n is None:
        return None
    price = int(book.get("price_zat") or PRICE_ZAT)
    r = book.get("reports", {}).get(n)
    if r is None:
        w = book.get("waiting", {}).get(n)
        if w is None:
            return None
        return {"nonce": n, "status": "waiting", "campaign": w["campaign"], "lang": w["lang"],
                "confirmations": w["confirmations"], "needs_confirmations": w["needs"], "price_zat": price}
    out = {k: r.get(k) for k in ("nonce", "campaign", "lang", "status", "paid_zat", "extra_zat", "created_at")}
    out["price_zat"] = price
    if r["status"] == "underpaid":
        out["missing_zat"] = max(price - r["paid_zat"], 0)
    if r.get("confirmations") is not None:
        out["confirmations"] = r["confirmations"]
    if r["status"] == "paid" and r.get("held"):
        out["held"] = r["held"]
    if r["status"] == "delivered":
        out |= {k: r.get(k) for k in ("text", "source", "note", "backend", "as_of_height", "delivered_at",
                                      "charged_cents")}
    return out


def books(book: dict[str, Any], usd_per_zec: float | None = None) -> dict[str, Any]:
    """Revenue (every ZEC received for reports, duplicates included) against AI cost (cents charged)."""
    rows = []
    for r in sorted(book.get("reports", {}).values(), key=lambda x: x.get("created_at", "")):
        got = r.get("paid_zat", 0) + r.get("extra_zat", 0)
        cost = float(r.get("charged_cents") or 0.0)
        margin = None if not usd_per_zec else round(got / ZAT_PER_ZEC * usd_per_zec * 100 - cost, 4)
        rows.append({"nonce": r["nonce"], "campaign": r["campaign"], "lang": r["lang"], "status": r["status"],
                     "received_zat": got, "charged_cents": cost, "source": r.get("source", ""),
                     "margin_cents": margin})
    revenue = sum(x["received_zat"] for x in rows)
    from .inference import add_cents

    cost = 0.0
    for x in rows:
        cost = add_cents(cost, x["charged_cents"])
    out: dict[str, Any] = {"reports": len(rows), "delivered": sum(x["status"] == "delivered" for x in rows),
                           "revenue_zat": revenue, "ai_cost_cents": cost, "rows": rows,
                           "usd_per_zec": usd_per_zec, "revenue_cents": None, "margin_cents": None,
                           "self_funding": "unknown", "network": book_network(book)}
    if usd_per_zec:
        out["revenue_cents"] = round(revenue / ZAT_PER_ZEC * usd_per_zec * 100, 4)
        out["margin_cents"] = round(out["revenue_cents"] - cost, 4)
        out["self_funding"] = ("no inference paid yet" if not cost
                               else "yes" if out["revenue_cents"] >= cost else "no")
    return out


# --- running it by itself: who rewords, how much was spent today --------------------------------


def report_maker(explain: Callable[[str, str], "dict[str, Any] | None"], ai: Any,
                 env: dict[str, str] | None = None) -> MakeReport:
    """(slug, lang) -> report: the template from the recomputed audit (``explain``, e.g. api.backend.Backend.explain),
    reworded by ``ai`` (core.inference backend) behind the strict fact guard."""
    from . import inference as inf

    def make(slug: str, lang: str) -> dict[str, Any]:
        data = explain(slug, lang)
        if data is None:
            raise KeyError(slug)
        text = " ".join(data["sentences"])  # the template, never a reworded text
        res = inf.rephrase_result(text, lang, ai, env=env)
        return res | {"as_of_height": data["as_of_height"]}
    return make


def utc_day(stamp: str | None = None) -> str:
    """YYYY-MM-DD of an ISO time (default: now), in UTC."""
    return (stamp or _now())[:10]


def spent_on(book: dict[str, Any], day: str) -> float:
    """US cents charged by the model for reports delivered on ``day`` (UTC, YYYY-MM-DD)."""
    from .inference import add_cents

    total = 0.0
    for r in book.get("reports", {}).values():
        if r.get("status") == "delivered" and str(r.get("delivered_at", ""))[:10] == day:
            total = add_cents(total, r.get("charged_cents") or 0.0)
    return total


def books_public(book: dict[str, Any], usd_per_zec: float | None = None) -> dict[str, Any]:
    """:func:`books` without the per-report rows: aggregates only, no nonce of anyone's report."""
    b = books(book, usd_per_zec)
    b.pop("rows", None)
    return b
