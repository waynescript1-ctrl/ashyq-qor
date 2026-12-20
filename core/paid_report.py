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
* overpaid: delivered, the surplus recorded as ``over_zat``;
* mined after the quote's last block (``paidreport quote --expires-in``, the quotes file next to the book):
  ``expired``, kept, no report;
* no memo, or a memo that starts like an order and is not one: recorded once (``no_memo`` / ``bad_memo``);
* a new book starts after the wallet's tip (``new_book_from``): payments an earlier book served are
  ``before_book``, never delivered again; the book is saved after each delivery, so a restart mid-pass
  orders nothing twice;
* one transaction paying several orders is read output by output (core.chain_zecd.entries_to_payments);
* refunds are out of scope: an overpayment, a duplicate or a payment for an unknown campaign is
  kept and shown in the books, nothing is sent back automatically.

The memo deliberately has no ``|``: core/memo.py reads it as a foreign memo with no campaign, so a
report payment never counts as a donation or a vote of any campaign.

Books (:func:`books`): ZEC received against what the model calls cost (Overpay ``captured_cents``),
per report and in total, and whether the service has paid for its own inference. Turning earned ZEC
into Overpay credits is a separate transfer from a spending wallet to the address Overpay gives
(``GET /api/v1/merchant_credits/allowance_address`` or ``POST /api/v1/merchant_credits/load/zcash``,
mainnet ZEC only); this module does not move money.

Pre-vote brief (same price, same book, same rules): the memo ``AQ1 BRF <slug>:P<id> <lang> <nonce>``
buys a brief of ONE proposal before voting: amount against the campaign balance, recipient, conflict of
interest disclosure, milestones, deadline and finality heights, the tally so far and the quorum, flags, and
the commands to check it yourself. The facts come from the recomputed tally (core/governance.py through
the API backend); the model only rewords the summary sentences behind the same fact guard, and the
recipient, the disclosure, the milestone titles, the flags and the commands are appended verbatim, never
reworded. A report memo (``AQ1 RPT``) reads exactly as before; a book row of a brief carries
``kind: brief`` and ``proposal``, a report row has no ``kind`` (old books read unchanged).

ZCG review (same price, same book, same rules): the memo ``AQ1 ZCG <lang> <nonce>`` buys a plain-language review of
the public Zcash Community Grants replay (tools/zcg_replay.py on docs/zcg_replay/grants.json). Every number is
computed by the replay; the model only rewords the summary behind the same fact guard and retry, and a summary that
names a grant falls back to the template. The questions, the caveats (a report post not found is not a missing
report; tracker dates are estimates; our rules are a model; questions, not findings about any grantee) and the
sources are appended verbatim. No grant and no person is named. A book row carries ``kind: zcg`` and the
campaign ``zcg``; it needs no campaign of this fund.

Same data, reused (docs/OVERPAY.md#same-data-reused): each maker carries ``snapshot(...)``, a sha256 of exactly
what it would send to the model. A paid order whose product, campaign, language and snapshot match an order
already delivered with the model's text gets that text again: no second model call, AI cost 0, the row marked
``reused`` and the note "same data, reused". The other buyer's nonce is kept in the private book only.

Network (docs/MAINNET.md): ``ZCASH_NETWORK`` (test|main, default test) is the one setting. A quote to an
address of the other network is refused, a book written on one network is never read on the other, and
:func:`receive_only` wraps the wallet so that no spend or send RPC can leave the service, on any network.

Two chains (docs/MAINNET.md): ``PAYMENT_NETWORK`` with ``PAYMENT_ZECD_URL`` reads payments from a wallet of
its own (e.g. a mainnet watch-only wallet) while the report still describes the fund of ``ZCASH_NETWORK``
(e.g. the public testnet fund). Quotes, the book and the receive-only checks follow the payment network.
"""

from __future__ import annotations

import hashlib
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
MARK_BRIEF = "AQ1 BRF"
MARK_ZCG = "AQ1 ZCG"
ZCG_TARGET = "zcg"           # the book's "campaign" of a ZCG review (it describes no campaign of this fund)
KINDS = ("report", "brief")     # what the page quotes (api/paidreports.py)
PRODUCTS = KINDS + ("zcg",)   # every memo kind the service sells (quote, serve, books)
MAX_PROPOSAL_ID = 999_999_999
_MEMO_RE = re.compile(rf"^AQ1[ \t]+(RPT|BRF)[ \t]+(\S+)[ \t]+(\S+)[ \t]+(\S+)$", re.I)
_ZCG_RE = re.compile(r"^AQ1[ \t]+ZCG[ \t]+(\S+)[ \t]+(\S+)$", re.I)
_TARGET_RE = re.compile(r"^([a-z0-9-]+):[pP]?([1-9][0-9]{0,8})$")
_NONCE_RE = re.compile(rf"^[{CROCKFORD}]{{{NONCE_LEN}}}$")
_FIX = str.maketrans({"I": "1", "L": "1", "O": "0"})
NETWORK_ENV = "ZCASH_NETWORK"
PAYMENT_NETWORK_ENV = "PAYMENT_NETWORK"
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


def payment_network(env: dict[str, str] | None = None) -> str:
    """The network the price is paid on: PAYMENT_NETWORK, else ZCASH_NETWORK (data and payments on one chain)."""
    from .address import AddressError, network_name

    env = dict(os.environ) if env is None else env
    raw = env.get(PAYMENT_NETWORK_ENV, "").strip()
    if not raw:
        return service_network(env)
    try:
        return network_name(raw) or "test"
    except AddressError as e:
        raise NetworkError(f"{PAYMENT_NETWORK_ENV}: {e}") from None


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


def brief_memo(slug: str, proposal: int, lang: str, nonce: str) -> str:
    """``AQ1 BRF <slug>:P<id> <lang> <nonce>``: a pre-vote brief of one proposal."""
    n = normalize_nonce(nonce)
    if (not SLUG_RE.match(slug or "") or lang not in LANGS or n is None or isinstance(proposal, bool)
            or not isinstance(proposal, int) or not 1 <= proposal <= MAX_PROPOSAL_ID):
        raise ValueError("brief memo needs a campaign slug, a proposal id, kk|ru|en and a nonce")
    return f"{MARK_BRIEF} {slug}:P{proposal} {lang} {n}"


def zcg_memo(lang: str, nonce: str) -> str:
    """``AQ1 ZCG <lang> <nonce>``: a plain-language review of the public ZCG grants replay."""
    n = normalize_nonce(nonce)
    if lang not in LANGS or n is None:
        raise ValueError("ZCG review memo needs kk|ru|en and a nonce")
    return f"{MARK_ZCG} {lang} {n}"


def parse_paid_memo(memo: str | bytes | None) -> dict[str, Any] | None:
    """{"kind": "report"|"brief"|"zcg", "campaign", "proposal" (None unless a brief), "lang", "nonce"} of
    ``AQ1 RPT <slug> <lang> <nonce>``, ``AQ1 BRF <slug>:P<id> <lang> <nonce>`` or ``AQ1 ZCG <lang> <nonce>``
    (campaign ``zcg``), else None. Never raises."""
    try:
        text = memo_to_text(memo).strip()
    except Exception:  # noqa: BLE001 - a memo from any wallet must not break the service
        return None
    if not text.isascii() or len(text) > 120:
        return None
    z = _ZCG_RE.match(text)
    if z:
        lang, nonce = z.group(1).lower(), normalize_nonce(z.group(2))
        if lang not in LANGS or nonce is None:
            return None
        return {"kind": "zcg", "campaign": ZCG_TARGET, "proposal": None, "lang": lang, "nonce": nonce}
    m = _MEMO_RE.match(text)
    if not m:
        return None
    kind = "brief" if m.group(1).upper() == "BRF" else "report"
    target, lang, nonce = m.group(2).lower(), m.group(3).lower(), normalize_nonce(m.group(4))
    pid = None
    if kind == "brief":
        t = _TARGET_RE.match(target)
        if not t:
            return None
        target, pid = t.group(1), int(t.group(2))
    if not SLUG_RE.match(target) or lang not in LANGS or nonce is None:
        return None
    return {"kind": kind, "campaign": target, "proposal": pid, "lang": lang, "nonce": nonce}


def parse_report_memo(memo: str | bytes | None) -> tuple[str, str, str] | None:
    """(slug, lang, nonce) of ``AQ1 RPT <slug> <lang> <nonce>``, else None (a brief memo too). Never raises."""
    p = parse_paid_memo(memo)
    if p is None or p["kind"] != "report":
        return None
    return p["campaign"], p["lang"], p["nonce"]


def quote(slug: str, lang: str, address: str, price_zat: int = PRICE_ZAT, nonce: str | None = None,
          network: str | None = None, proposal: int | None = None, kind: str | None = None) -> dict[str, Any]:
    """What the buyer pays: address, amount, memo and the ZIP 321 link (for a QR or a wallet).
    With ``proposal`` the memo buys a pre-vote brief of that proposal instead of the campaign report; with
    ``kind="zcg"`` a review of the public ZCG grants replay (``slug`` is ignored, the campaign is ``zcg``).

    The address must take memos on ``network`` (default: :func:`payment_network`, test): NetworkError
    otherwise, so a testnet address is never offered for mainnet ZEC, nor the other way round."""
    network = network or payment_network()
    problems = network_problems(network, addresses=[address])
    if problems:
        raise NetworkError(problems[0])
    n = normalize_nonce(nonce) if nonce else new_nonce()
    if n is None:
        raise ValueError("bad nonce")
    if kind == "zcg":
        if proposal is not None:
            raise ValueError("a ZCG review has no proposal")
        slug, memo = ZCG_TARGET, zcg_memo(lang, n)
    elif kind not in (None, "report", "brief"):
        raise ValueError(f"kind must be one of {PRODUCTS}")
    else:
        memo = report_memo(slug, lang, n) if proposal is None else brief_memo(slug, proposal, lang, n)
        kind = "report" if proposal is None else "brief"
    out = {"nonce": n, "campaign": slug, "lang": lang, "amount_zat": price_zat, "address": address,
           "memo": memo, "uri": payment_uri(address, price_zat, memo), "network": network, "kind": kind}
    if proposal is not None:
        out["proposal"] = proposal
    return out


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


def quotes_path(book: Path) -> Path:
    """The quotes written next to the book (``<book>.quotes.json``): nonce -> the block a quote expires after.
    Written by ``paidreport quote --expires-in``, only read by the service, so the two never race on the book."""
    book = Path(book)
    return book.with_name(book.stem + ".quotes.json")


def load_quotes(book: Path) -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(quotes_path(book).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


def add_quote(book: Path, nonce: str, expires_height: int, quoted_height: int) -> None:
    q = load_quotes(book)
    q[nonce] = {"expires_height": int(expires_height), "quoted_height": int(quoted_height)}
    p = quotes_path(book)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".quotes-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(q, fh, indent=1, sort_keys=True)
    os.replace(tmp, p)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# --- processing ---------------------------------------------------------------------------

# make_report(slug, lang) -> {"text", "source": model|model_retry|template, "note", "as_of_height",
#                             "charge": {charged_cents, ...} (all calls), "attempts": [...], "guard_reasons": [...]}
MakeReport = Callable[[str, str], "dict[str, Any]"]
# make_brief(slug, proposal_id, lang) -> the same shape, for one proposal
MakeBrief = Callable[[str, int, str], "dict[str, Any]"]
# make_zcg(lang) -> the same shape, a review of the public ZCG grants replay
MakeZcg = Callable[[str], "dict[str, Any]"]


def _what(r: dict[str, Any]) -> tuple[str, str, str, int | None]:
    """What a book row (or a parsed memo) is for: (kind, campaign, lang, proposal); old rows are reports."""
    return (r.get("kind") or "report", r["campaign"], r["lang"], r.get("proposal"))


def _label(r: dict[str, Any]) -> str:
    kind, slug, lang, pid = _what(r)
    return {"report": f"{slug} {lang}", "zcg": f"ZCG review {lang}"}.get(kind, f"brief {slug}:P{pid} {lang}")


@dataclass
class Event:
    kind: str       # waiting | paid | overpaid | underpaid | held | delivered | duplicate | conflict
    #                 | unknown_campaign | unknown_proposal | expired | before_book | no_memo | bad_memo | error
    nonce: str
    txid: str = ""
    detail: str = ""

    def line(self) -> str:
        return f"{self.kind:<16} {self.nonce} {self.txid[:12]} {self.detail}".rstrip()


def process(book: dict[str, Any], txs: Iterable[LedgerTx], *, campaigns: set[str], make_report: MakeReport,
            min_conf: int = MIN_CONF, now: Callable[[], str] = _now,
            can_order: Callable[[], bool] | None = None, network: str | None = None,
            proposals: dict[int, str] | None = None, make_brief: MakeBrief | None = None,
            make_zcg: MakeZcg | None = None, quotes: dict[str, dict[str, Any]] | None = None,
            new_book_from: int | None = None, checkpoint: Callable[[], None] | None = None) -> list[Event]:
    """Read incoming report and brief payments into ``book`` and deliver every nonce that is fully paid.

    ``quotes`` (nonce -> {"expires_height": H}, :func:`load_quotes`): a payment mined after block H for an order
    not yet paid is ``expired``: kept, no report. ``new_book_from`` (e.g. the wallet's tip): a book with nothing in
    it yet starts after this block (``start_height``), and order payments mined at or before it are
    ``before_book``: recorded, never delivered again by this book (another book served them). ``checkpoint`` is
    called after the payments are read and after each delivery (e.g. save the book), so a restart mid-pass
    never orders a delivered report again. A confirmed payment with no memo (``no_memo``) or with a memo that
    starts like an order and is not one (``bad_memo``) is recorded once, no report.

    ``proposals`` maps proposal id -> campaign slug; a brief for a proposal not in it (or of another
    campaign) is kept as ``unknown_proposal``, no model call. ``make_brief`` builds a brief (without it a
    paid brief waits with ``last_error``). ``make_zcg`` builds a ZCG review (default: :func:`zcg_maker` on
    docs/zcg_replay/grants.json with the model of INFERENCE_BACKEND); it needs no campaign of this fund.

    ``can_order`` (optional) is asked before each model order; False holds the paid report (status stays
    ``paid``, ``held: daily_cap``) until a later pass, e.g. when a daily AI spend cap is reached.
    ``network`` (optional) marks the book; a book of another network raises NetworkError, nothing read."""
    if network is not None:
        claim_book(book, network)
    if (new_book_from is not None and "start_height" not in book and not book["payments"]
            and not book["reports"]):
        book["start_height"] = int(new_book_from)  # a new book serves only payments mined after this block
    since = book.get("start_height")
    price = int(book.get("price_zat") or PRICE_ZAT)
    events: list[Event] = []
    waiting: dict[str, Any] = {}
    for tx in txs:
        if tx.direction != "in" or tx.txid in book["payments"]:
            continue  # spends are not sales; a txid already read is never read again (replay)
        parsed = parse_paid_memo(tx.memo_raw)
        confirmed = tx.block_height is not None and tx.confirmations >= min_conf
        if since is not None and tx.block_height is not None and tx.block_height <= int(since):
            if parsed is not None:  # served (or not) by whatever book existed then: never delivered again here
                book["payments"][tx.txid] = {"nonce": parsed["nonce"], "status": "before_book",
                                             "amount_zat": tx.amount_zat, "height": tx.block_height}
                events.append(Event("before_book", parsed["nonce"], tx.txid,
                                    f"mined at block {tx.block_height}, this book starts after block {since}"))
            continue
        if parsed is None:
            why = _unmatched(tx.memo_raw)
            if why and confirmed:  # no order to match: kept and shown, nothing ordered, no refund
                book["payments"][tx.txid] = {"nonce": "", "status": why, "amount_zat": tx.amount_zat,
                                             "height": tx.block_height, "seen_at": tx.seen_at}
                events.append(Event(why, "", tx.txid, f"{tx.amount_zat} zat, "
                                    + ("no memo" if why == "no_memo" else "memo is not a valid order")
                                    + ": no order to match; kept, no report"))
            continue
        slug, lang, nonce, pid = parsed["campaign"], parsed["lang"], parsed["nonce"], parsed["proposal"]
        brief = ({"kind": "brief", "proposal": pid} if parsed["kind"] == "brief"
                 else {"kind": "zcg"} if parsed["kind"] == "zcg" else {})
        if not confirmed:
            waiting[nonce] = {"campaign": slug, "lang": lang, "amount_zat": tx.amount_zat,
                              "confirmations": max(tx.confirmations, 0), "needs": min_conf} | brief
            events.append(Event("waiting", nonce, tx.txid, f"{max(tx.confirmations, 0)}/{min_conf} confirmations"))
            continue
        pay = {"nonce": nonce, "campaign": slug, "lang": lang, "amount_zat": tx.amount_zat,
               "height": tx.block_height, "seen_at": tx.seen_at} | brief
        r = book["reports"].get(nonce)
        expires = (quotes or {}).get(nonce, {}).get("expires_height")
        late = expires is not None and int(tx.block_height) > int(expires)
        if r is None:
            r = book["reports"][nonce] = {"nonce": nonce, "campaign": slug, "lang": lang, "status": "underpaid",
                                          "paid_zat": 0, "extra_zat": 0, "txids": [], "created_at": now()} | brief
        if _what(r) != _what(pay):
            pay["status"] = "conflict"  # someone reused a nonce for another report or brief: kept, not delivered
            r["extra_zat"] += tx.amount_zat
            events.append(Event("conflict", nonce, tx.txid, f"nonce belongs to {_label(r)}"))
        elif r["status"] == "delivered":
            pay["status"] = "duplicate"  # paid again after delivery: revenue, no second model call
            r["extra_zat"] += tx.amount_zat
            events.append(Event("duplicate", nonce, tx.txid, "already delivered; kept, no refund"))
        elif r["status"] == "expired" or (late and r["status"] == "underpaid"):
            pay["status"] = "expired"  # mined after the quote's last block: kept, no report, no refund
            r["status"] = "expired"
            r["paid_zat"] += tx.amount_zat
            r["txids"].append(tx.txid)
            r["expires_height"] = int(expires) if expires is not None else r.get("expires_height")
            events.append(Event("expired", nonce, tx.txid, f"mined at block {tx.block_height}, the quote expired "
                                                           f"after block {r['expires_height']}; kept, no report"))
        else:
            pay["status"] = "counted"
            r["paid_zat"] += tx.amount_zat
            r["confirmations"] = tx.confirmations
            r["txids"].append(tx.txid)
            if parsed["kind"] != "zcg" and slug not in campaigns:
                r["status"] = "unknown_campaign"
                events.append(Event("unknown_campaign", nonce, tx.txid, slug))
            elif parsed["kind"] == "brief" and (proposals or {}).get(pid) != slug:
                r["status"] = "unknown_proposal"  # no such proposal in that campaign: kept, no model call
                events.append(Event("unknown_proposal", nonce, tx.txid, f"{slug}:P{pid}"))
            elif r["paid_zat"] < price:
                r["status"] = "underpaid"
                events.append(Event("underpaid", nonce, tx.txid, f"{r['paid_zat']} of {price} zat"))
            elif r["paid_zat"] > price:
                r["status"] = "paid"
                r["over_zat"] = r["paid_zat"] - price  # delivered; the surplus is revenue, shown, no refund
                events.append(Event("overpaid", nonce, tx.txid, f"{r['paid_zat']} zat, {r['over_zat']} over the "
                                                                f"price; delivered, the surplus kept, no refund"))
            else:
                r["status"] = "paid"
                events.append(Event("paid", nonce, tx.txid, f"{r['paid_zat']} zat"))
        book["payments"][tx.txid] = pay
    book["waiting"] = waiting
    if checkpoint is not None:
        checkpoint()  # every payment read is on disk before the first model order of this pass
    for r in book["reports"].values():
        if r["status"] != "paid":
            continue
        maker, args = _maker_for(r, make_report, make_brief, make_zcg)
        snap = snapshot_of(maker, args)
        reused = _reuse(book, r, snap, now) if snap else None
        if reused is not None:  # same data delivered before: no model call, so the daily cap does not hold it
            r.pop("held", None)
            events.append(reused)
            if checkpoint is not None:
                checkpoint()
            continue
        if can_order is not None and not can_order():
            if r.get("held") != "daily_cap":
                events.append(Event("held", r["nonce"], "", "daily AI spend cap reached; ordered after it resets"))
            r["held"] = "daily_cap"
            continue
        r.pop("held", None)
        ev = _deliver(r, make_report, now, make_brief, make_zcg, network=network or book_network(book))
        if snap and r["status"] == "delivered":
            r["snapshot"] = snap
        events.append(ev)
        if checkpoint is not None:
            checkpoint()  # a delivery is on disk before the next order: a restart never orders it again
    return events


_OUR_MARK_RE = re.compile(r"^AQ1[ \t]+(RPT|BRF|ZCG)\b", re.I)


def _unmatched(memo: str | bytes | None) -> str | None:
    """``no_memo`` (empty memo), ``bad_memo`` (starts like an order, ``AQ1 RPT|BRF|ZCG``, but is not one), else
    None: a donation, a vote or any other memo of the fund is not the service's business."""
    try:
        text = memo_to_text(memo).strip().strip("\x00")
    except Exception:  # noqa: BLE001
        return None
    if not text:
        return "no_memo"
    return "bad_memo" if _OUR_MARK_RE.match(text) else None


REUSED_NOTE = ("same data, reused: an earlier order of the same product, campaign and language was answered from "
               "exactly the same data, so its text is delivered again with no new model call (AI cost 0)")
REUSABLE_SOURCES = ("model", "model_retry")  # a template text is ordered again: the model gets another chance


def snapshot_digest(kind: str, campaign: str, lang: str, proposal: int | None, *parts: str) -> str:
    """sha256 of what an order would send to the model, with what it is for: equal digests, equal input."""
    h = hashlib.sha256("\x1f".join([kind, campaign, lang, str(proposal or "")] + list(parts)).encode("utf-8"))
    return "sha256:" + h.hexdigest()


def _maker_for(r: dict[str, Any], make_report: MakeReport, make_brief: MakeBrief | None,
               make_zcg: MakeZcg | None) -> tuple[Any, tuple]:
    kind = r.get("kind")
    if kind == "zcg":
        return make_zcg or zcg_maker(zcg_source(), None), (r["lang"],)
    if kind == "brief":
        return make_brief, (r["campaign"], int(r["proposal"]), r["lang"])
    return make_report, (r["campaign"], r["lang"])


def snapshot_of(maker: Any, args: tuple) -> str | None:
    """The maker's ``snapshot(*args)``, or None (no snapshot: never reused; a failure: ordered as usual)."""
    fn = getattr(maker, "snapshot", None)
    if fn is None:
        return None
    try:
        out = fn(*args)
    except Exception:  # noqa: BLE001 - the data is not readable now: the order goes the usual way
        return None
    return out if isinstance(out, str) and out.startswith("sha256:") else None


def _reuse(book: dict[str, Any], r: dict[str, Any], snap: str, now: Callable[[], str]) -> Event | None:
    src = next((x for x in sorted(book.get("reports", {}).values(), key=lambda x: str(x.get("delivered_at", "")))
                if x is not r and x.get("status") == "delivered" and x.get("snapshot") == snap
                and _what(x) == _what(r) and x.get("source") in REUSABLE_SOURCES and x.get("text")), None)
    if src is None:
        return None
    r.update({"status": "delivered", "text": src["text"], "source": src.get("source"), "note": REUSED_NOTE,
              "backend": src.get("backend", ""), "as_of_height": src.get("as_of_height"), "delivered_at": now(),
              "charged_cents": 0.0, "authorized_cents": 0.0, "order_id": "", "attempts": [], "guard_reasons": [],
              "reused": True, "reused_from": src["nonce"], "snapshot": snap})
    if src.get("as_of"):
        r["as_of"] = src["as_of"]
    r.pop("last_error", None)
    return Event("delivered", r["nonce"], "", "same data, reused: no model call, AI cost 0 cents")


def _deliver(r: dict[str, Any], make_report: MakeReport, now: Callable[[], str],
             make_brief: MakeBrief | None = None, make_zcg: MakeZcg | None = None, *,
             network: str | None = None) -> Event:
    from .inference import paid_order

    try:  # every model call of this order gets an idempotency key derived from the payment (paid once)
        with paid_order(network or "", (r.get("txids") or [""])[0], r["nonce"]):
            if r.get("kind") == "zcg":
                out = (make_zcg or zcg_maker(zcg_source(), None))(r["lang"])
            elif r.get("kind") == "brief":
                if make_brief is None:
                    raise LookupError("no brief maker")
                out = make_brief(r["campaign"], int(r["proposal"]), r["lang"])
            else:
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
              "order_id": str(charge.get("order_id") or ""),
              # each model call of this report (a refused answer and its retry are both paid for)
              # (with the model that served it and each order the provider rejected on the way)
              "attempts": [{k: a[k] for k in ("guard", "charged_cents", "order_id", "idempotency_key", "reasons",
                                              "model", "rejections") if k in a}
                           for a in out.get("attempts") or []],
              "guard_reasons": list(out.get("guard_reasons") or [])})
    if out.get("as_of"):
        r["as_of"] = out["as_of"]  # a ZCG review: the day of the public data it read
    r.pop("last_error", None)
    calls = len(r["attempts"])
    return Event("delivered", r["nonce"], "", f"{r['source']} via {r['backend'] or 'none'}, "
                                              f"AI cost {r['charged_cents']} cents"
                                              + (f" for {calls} calls" if calls > 1 else ""))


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
                "confirmations": w["confirmations"], "needs_confirmations": w["needs"], "price_zat": price,
                "kind": w.get("kind") or "report"} | ({"proposal": w["proposal"]} if w.get("kind") == "brief" else {})
    out = {k: r.get(k) for k in ("nonce", "campaign", "lang", "status", "paid_zat", "extra_zat", "created_at")}
    out["price_zat"] = price
    out["kind"] = r.get("kind") or "report"
    if out["kind"] == "brief":
        out["proposal"] = r.get("proposal")
    if r["status"] == "underpaid":
        out["missing_zat"] = max(price - r["paid_zat"], 0)
    if r.get("over_zat"):
        out["over_zat"] = r["over_zat"]
    if r["status"] == "expired" and r.get("expires_height") is not None:
        out["expires_height"] = r["expires_height"]
    if r.get("confirmations") is not None:
        out["confirmations"] = r["confirmations"]
    if r["status"] == "paid" and r.get("held"):
        out["held"] = r["held"]
    if r["status"] == "delivered":
        out |= {k: r.get(k) for k in ("text", "source", "note", "backend", "as_of_height", "delivered_at",
                                      "charged_cents")}
        if out["kind"] == "zcg" and r.get("as_of"):
            out["as_of"] = r["as_of"]
        if r.get("reused"):
            out["reused"] = True  # same data, reused; whose order it came from stays in the private book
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
                     "margin_cents": margin, "kind": r.get("kind") or "report", "proposal": r.get("proposal"),
                     "calls": len(r.get("attempts") or []) or (1 if cost else 0),
                     "reused": bool(r.get("reused")),
                     "guard_reasons": list(r.get("guard_reasons") or [])})
    revenue = sum(x["received_zat"] for x in rows)
    from .inference import add_cents

    cost = 0.0
    for x in rows:
        cost = add_cents(cost, x["charged_cents"])
    out: dict[str, Any] = {"reports": len(rows), "delivered": sum(x["status"] == "delivered" for x in rows),
                           "briefs": sum(x["kind"] == "brief" for x in rows),
                           "zcg_reviews": sum(x["kind"] == "zcg" for x in rows),
                           "reused": sum(x["reused"] for x in rows),
                           "by_kind": {k: _kind_stats([x for x in rows if x["kind"] == k]) for k in PRODUCTS},
                           "revenue_zat": revenue, "ai_cost_cents": cost, "rows": rows,
                           "usd_per_zec": usd_per_zec, "revenue_cents": None, "margin_cents": None,
                           "self_funding": "unknown", "network": book_network(book)}
    out |= source_stats(rows)
    if usd_per_zec:
        out["revenue_cents"] = round(revenue / ZAT_PER_ZEC * usd_per_zec * 100, 4)
        out["margin_cents"] = round(out["revenue_cents"] - cost, 4)
        out["self_funding"] = ("no inference paid yet" if not cost
                               else "yes" if out["revenue_cents"] >= cost else "no")
    return out


SOURCES = ("model", "model_retry", "template")


def _kind_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """One product's count, deliveries, ZEC received and AI cost (the books per product)."""
    from .inference import add_cents

    cost = 0.0
    for x in rows:
        cost = add_cents(cost, x["charged_cents"])
    return {"count": len(rows), "delivered": sum(x["status"] == "delivered" for x in rows),
            "revenue_zat": sum(x["received_zat"] for x in rows), "ai_cost_cents": cost}


def source_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Of the delivered reports: how many carry the model's text (first try, after the retry) and how many the
    template; the share that is the model's; the average AI cost and model calls per delivered report."""
    done = [x for x in rows if x["status"] == "delivered"]
    by = {s: sum((x.get("source") or "template") == s for x in done) for s in SOURCES}
    from .inference import add_cents

    cost = 0.0
    for x in done:
        cost = add_cents(cost, x["charged_cents"])
    n = len(done)
    return {"by_source": by, "model_share": None if not n else round((by["model"] + by["model_retry"]) / n, 4),
            "avg_cost_cents": None if not n else round(cost / n, 4),
            "avg_calls": None if not n else round(sum(x.get("calls", 0) for x in done) / n, 4)}


# --- running it by itself: who rewords, how much was spent today --------------------------------


def report_maker(explain: Callable[[str, str], "dict[str, Any] | None"], ai: Any,
                 env: dict[str, str] | None = None, may_retry: Callable[[float], bool] | None = None) -> MakeReport:
    """(slug, lang) -> report: the template from the recomputed audit (``explain``, e.g. api.backend.Backend.explain),
    reworded by ``ai`` (core.inference backend) behind the strict fact guard, with one retry if the guard refuses
    the first answer (``may_retry(cents spent so far)``, e.g. a daily cap, may refuse it)."""
    from . import inference as inf

    def make(slug: str, lang: str) -> dict[str, Any]:
        text, height = report_input(explain, slug, lang)
        res = inf.rephrase_result(text, lang, ai, env=env, may_retry=may_retry)
        return res | {"as_of_height": height}
    make.snapshot = lambda slug, lang: snapshot_digest("report", slug, lang, None,  # type: ignore[attr-defined]
                                                       report_input(explain, slug, lang)[0])
    return make


def report_input(explain: Callable[[str, str], "dict[str, Any] | None"], slug: str, lang: str) -> tuple[str, int]:
    """The text a campaign report sends to the model, and the block it is counted to: the template sentences
    of the recomputed audit, never a reworded text. Shared by :func:`report_maker` and :func:`prompt_preview`."""
    data = explain(slug, lang)
    if data is None:
        raise KeyError(slug)
    return " ".join(data["sentences"]), data["as_of_height"]


# What never goes to the model with a campaign report (the page #/ai lists these; tests/test_ai_prompt_view*.py
# scans the built prompt for each kind).
NOT_SENT = ("donor_codes", "addresses", "viewing_keys", "memos", "buyer_code", "api_key")


def prompt_preview(explain: Callable[[str, str], "dict[str, Any] | None"], slug: str, lang: str) -> dict[str, Any]:
    """Exactly what a paid campaign report sends to the model, without sending it: the instruction template,
    the public input text (:func:`report_input`, the same call the real report makes), the facts the answer
    must keep and the whole first prompt as :func:`core.inference.build_prompt` writes it. Pure: no model,
    no network, nothing written. ``outbound_problem`` is the check the real call runs before anything
    leaves the machine (None: the text may be sent)."""
    from . import inference as inf

    text, height = report_input(explain, slug, lang)
    return {"product": "report", "campaign": slug, "lang": lang, "as_of_height": height,
            "instruction": inf.PROMPT[lang], "retry_instruction": inf.RETRY[lang],
            "input_text": text, "facts": inf.required_facts(text, lang), "prompt": inf.build_prompt(text, lang),
            "outbound_problem": inf.outbound_problem(text), "model": inf.OVERPAY_MODEL,
            "authorization_cents": inf.OVERPAY_MAX_CENTS, "not_sent": list(NOT_SENT)}


# --- the pre-vote brief: facts from the tally, a summary the model may reword, the rest verbatim ------

BRIEF_T: dict[str, dict[str, str]] = {
    "ask": {
        "en": "P{pid} «{title}» asks for {amt} ZEC; the campaign balance is {bal} ZEC at block {h}.",
        "ru": "P{pid} «{title}» просит {amt} ZEC; остаток кампании {bal} ZEC на блоке {h}.",
        "kk": "P{pid} «{title}» {amt} ZEC сұрайды; науқан қалдығы {h} блокта {bal} ZEC.",
    },
    "over": {"en": "The amount is larger than the balance.", "ru": "Сумма больше остатка.",
             "kk": "Сома қалдықтан көп."},
    "covered": {"en": "The balance covers the amount.", "ru": "Остатка хватает на эту сумму.",
                "kk": "Қалдық бұл сомаға жетеді."},
    "coi_yes": {"en": "Conflict of interest: declared, quoted below.", "ru": "Конфликт интересов: заявлен, текст ниже.",
                "kk": "Мүдделер қақтығысы: мәлімделген, мәтіні төменде."},
    "coi_no": {"en": "Conflict of interest: none declared.", "ru": "Конфликт интересов: не заявлен.",
               "kk": "Мүдделер қақтығысы: мәлімделмеген."},
    "ms": {"en": "Milestones: {n}, listed below.", "ru": "Этапов: {n}, список ниже.",
           "kk": "Кезеңдер саны: {n}, тізімі төменде."},
    "ms_none": {"en": "Milestones: none, the whole amount is one payment.",
                "ru": "Этапов нет: вся сумма одним платежом.", "kk": "Кезеңдер жоқ: бүкіл сома бір төлеммен."},
    "spent": {"en": "Spent under it so far: {s} ZEC.", "ru": "Потрачено по нему: {s} ZEC.",
              "kk": "Ол бойынша жұмсалғаны: {s} ZEC."},
    "open": {
        "en": "Voting is open until block {dl}, blocks left: {k}; results settle at block {fin}.",
        "ru": "Голосование открыто до блока {dl}, осталось блоков: {k}; итог закрепится на блоке {fin}.",
        "kk": "Дауыс беру {dl} блокқа дейін ашық, {k} блок қалды; нәтиже {fin} блокта бекиді.",
    },
    "closed": {"en": "Voting closed at block {dl}: {status}, {final}.",
               "ru": "Голосование закрыто на блоке {dl}: {status}, {final}.",
               "kk": "Дауыс беру {dl} блокта жабылды: {status}, {final}."},
    "tally": {
        "en": "Votes: yes {y} ZEC, voters: {yv}; no {no} ZEC, voters: {nv}; weight that may vote: {e} ZEC.",
        "ru": "Голоса: за {y} ZEC, голосов: {yv}; против {no} ZEC, голосов: {nv}; вес, который может голосовать: {e} ZEC.",
        "kk": "Дауыстар: иә {y} ZEC, дауыс: {yv}; жоқ {no} ZEC, дауыс: {nv}; дауыс бере алатын салмақ: {e} ZEC.",
    },
    "quorum": {"en": "Quorum: {q} ZEC of weight must vote, {took} ZEC has voted.",
               "ru": "Кворум: должен проголосовать вес {q} ZEC, проголосовало {took} ZEC.",
               "kk": "Кворум: {q} ZEC салмақ дауыс беруі керек, {took} ZEC берді."},
    "quorum_none": {"en": "Quorum: not set.", "ru": "Кворум: не задан.", "kk": "Кворум: белгіленбеген."},
    "flags": {"en": "Flags: {n}, listed below.", "ru": "Пометок: {n}, список ниже.",
              "kk": "Белгілер саны: {n}, тізімі төменде."},
    "flags_none": {"en": "Flags: none.", "ru": "Пометок нет.", "kk": "Белгілер жоқ."},
    # the part below is never sent to a model and never reworded
    "h_recipient": {"en": "Recipient", "ru": "Получатель", "kk": "Алушы"},
    "h_coi": {"en": "Conflict of interest, in the proposal's own words", "ru": "Конфликт интересов, словами предложения",
              "kk": "Мүдделер қақтығысы, ұсыныстың өз сөзімен"},
    "none": {"en": "none declared", "ru": "не заявлен", "kk": "мәлімделмеген"},
    "h_ms": {"en": "Milestones", "ru": "Этапы", "kk": "Кезеңдер"},
    "ms_row": {"en": "M{n} {title}: {amt} ZEC, spent {s} ZEC", "ru": "M{n} {title}: {amt} ZEC, потрачено {s} ZEC",
               "kk": "M{n} {title}: {amt} ZEC, жұмсалды {s} ZEC"},
    "h_flags": {"en": "Flags", "ru": "Пометки", "kk": "Белгілер"},
    "h_anchor": {"en": "Text pinned on chain", "ru": "Текст закреплён в сети", "kk": "Мәтін желіде бекітілген"},
    "anchor_yes": {"en": "block {h}, sha256 {d}", "ru": "блок {h}, sha256 {d}", "kk": "{h} блок, sha256 {d}"},
    "anchor_no": {"en": "not yet; the fund's memo would be {m}", "ru": "пока нет; памятка фонда будет {m}",
                  "kk": "әзірге жоқ; қор жазбасы {m} болады"},
    "h_check": {"en": "Check it yourself", "ru": "Проверьте сами", "kk": "Өзіңіз тексеріңіз"},
    "check_tally": {"en": "recount the tally from your own watch-only wallet (the fund's viewing key)",
                    "ru": "пересчитайте голоса своим кошельком только для просмотра (ключ просмотра фонда)",
                    "kk": "дауыстарды өз қарау әмияныңызбен қайта санаңыз (қордың қарау кілті)"},
    "check_audit": {"en": "recompute the balance and every check", "ru": "пересчитайте остаток и все проверки",
                    "kk": "қалдық пен барлық тексеруді қайта есептеңіз"},
    "check_anchor": {"en": "this outgoing memo must be in your watch-only wallet",
                     "ru": "эта исходящая памятка должна быть в вашем кошельке только для просмотра",
                     "kk": "бұл шығыс жазба сіздің қарау әмияныңызда болуы керек"},
}
FLAG_TEXT: dict[str, dict[str, str]] = {
    "amount_over_balance": {"en": "the amount is larger than the campaign balance now",
                            "ru": "сумма больше нынешнего остатка кампании",
                            "kk": "сома науқанның қазіргі қалдығынан көп"},
    "not_anchored": {"en": "the text is not pinned on chain: it could still be changed",
                     "ru": "текст не закреплён в сети: его ещё можно изменить",
                     "kk": "мәтін желіде бекітілмеген: оны әлі өзгертуге болады"},
    "anchor_mismatch": {"en": "an on-chain anchor names another text", "ru": "закрепление в сети указывает на другой текст",
                        "kk": "желідегі бекіту басқа мәтінді көрсетеді"},
    "anchored_late": {"en": "the text was pinned after the deadline", "ru": "текст закреплён после дедлайна",
                      "kk": "мәтін мерзімнен кейін бекітілген"},
    "not_approved": {"en": "money was sent without an approved vote", "ru": "деньги отправлены без одобрения",
                     "kk": "ақша мақұлдаусыз жіберілген"},
    "before_deadline": {"en": "money was sent while voting was open", "ru": "деньги отправлены до конца голосования",
                        "kk": "ақша дауыс беру аяқталмай жіберілген"},
    "before_finality": {"en": "money was sent before the result was final", "ru": "деньги отправлены до окончательного итога",
                        "kk": "ақша нәтиже бекімей жіберілген"},
    "over_amount": {"en": "more was spent than approved", "ru": "потрачено больше одобренного",
                    "kk": "мақұлданғаннан көп жұмсалған"},
    "over_milestone": {"en": "a milestone was paid past its amount", "ru": "этап оплачен сверх своей суммы",
                       "kk": "кезең өз сомасынан артық төленген"},
    "unknown_milestone": {"en": "a payment names a milestone the text does not have",
                          "ru": "платёж ссылается на этап, которого нет в тексте",
                          "kk": "төлем мәтінде жоқ кезеңді атайды"},
    "wrong_campaign": {"en": "a payment names another campaign", "ru": "платёж указывает другую кампанию",
                       "kk": "төлем басқа науқанды атайды"},
}


def _bt(key: str, lang: str, **kw: Any) -> str:
    return BRIEF_T[key][lang].format(**kw)


def brief_parts(tally: dict[str, Any], balance_zat: int, lang: str, *, require_anchor: bool = False,
                api: str = "URL") -> dict[str, Any]:
    """The brief of one proposal from its recomputed tally (``Tally.to_dict()``, GET /api/proposals/<id>) and
    the campaign balance: ``sentences`` (the summary a model may reword), ``tail`` (recipient, disclosure,
    milestones, flags, anchor and commands: shown verbatim), ``flags`` and ``as_of_height``. No model, no I/O."""
    from . import explain as ex
    from .governance import FINALITY_DEPTH

    if lang not in LANGS:
        raise ValueError(f"lang must be one of {LANGS}")
    p, z = tally["proposal"], (lambda v: ex.zec(int(v), lang))
    pid, slug, h = int(p["id"]), p["campaign_slug"], int(tally["tip_height"])
    amount, dl = int(p["amount_zat"]), int(p["deadline_height"])
    title = ex._short(p.get(f"title_{lang}") or p.get("title_en") or "", 80)
    flags = (["amount_over_balance"] if amount > balance_zat else []) + list(tally.get("flags") or [])
    ms = tally.get("milestones") or []
    disclosure = (p.get(f"disclosure_{lang}") or p.get("disclosure_en") or p.get("disclosure_ru")
                  or p.get("disclosure_kk") or "").strip()

    out = [_bt("ask", lang, pid=pid, title=title, amt=z(amount), bal=z(balance_zat), h=h),
           _bt("over" if amount > balance_zat else "covered", lang),
           _bt("coi_yes" if disclosure else "coi_no", lang),
           _bt("ms", lang, n=len(ms)) if ms else _bt("ms_none", lang),
           _bt("spent", lang, s=z(tally.get("spent_zat") or 0))]
    status = tally["status"]
    if status == "open":
        out.append(_bt("open", lang, dl=dl, k=int(tally["blocks_left"]), fin=dl + FINALITY_DEPTH))
    else:
        final = (ex._t("final", lang) if tally.get("finalized")
                 else ex._t("final_in", lang, k=max(1, dl + FINALITY_DEPTH - h)))
        out.append(_bt("closed", lang, dl=dl, status=ex.STATUS.get(status, {}).get(lang, status), final=final))
    yes, no = int(tally.get("yes_zat") or 0), int(tally.get("no_zat") or 0)
    out.append(_bt("tally", lang, y=z(yes), yv=int(tally.get("yes_voters") or 0), no=z(no),
                   nv=int(tally.get("no_voters") or 0), e=z(tally.get("eligible_zat") or 0)))
    q = int(tally.get("quorum_zat") or 0)
    out.append(_bt("quorum", lang, q=z(q), took=z(yes + no)) if q else _bt("quorum_none", lang))
    out.append(_bt("flags", lang, n=len(flags)) if flags else _bt("flags_none", lang))

    tail = [f"{_bt('h_recipient', lang)}: {' '.join(str(p.get('recipient') or '-').split())}",
            f"{_bt('h_coi', lang)}: {' '.join(disclosure.split()) if disclosure else _bt('none', lang)}"]
    if ms:
        tail.append(f"{_bt('h_ms', lang)}:")
        tail += ["  " + _bt("ms_row", lang, n=m.get("n", i + 1), amt=z(m["amount_zat"]), s=z(m.get("spent_zat") or 0),
                            title=ex._short(m.get(f"title_{lang}") or m.get("title_en") or "", 80))
                 for i, m in enumerate(ms)]
    if flags:
        tail.append(f"{_bt('h_flags', lang)}:")
        tail += [f"  {f}: {FLAG_TEXT.get(f, {}).get(lang, f)}" for f in flags]
    a = tally.get("anchor")
    tail.append(f"{_bt('h_anchor', lang)}: " + (_bt("anchor_yes", lang, h=a.get("block_height"), d=a.get("digest"))
                                                 if a else _bt("anchor_no", lang, m=tally.get("anchor_memo", ""))))
    tail += [f"{_bt('h_check', lang)}:",
             f"  {_bt('check_tally', lang)}: curl -s \"{api}/api/proposals?campaign={slug}\" -o proposals.json && "
             f"python -m core.governance proposals.json" + (" --require-anchor" if require_anchor else ""),
             f"  {_bt('check_audit', lang)}: {ex.VERIFY_CMD}",
             f"  {_bt('check_anchor', lang)}: {tally.get('anchor_memo', '')}"]
    return {"sentences": out, "tail": tail, "flags": flags, "as_of_height": h, "campaign": slug, "proposal": pid}


def brief_source(backend: Any, api: str = "URL") -> Callable[[str, int, str], "dict[str, Any]"]:
    """(slug, proposal id, lang) -> :func:`brief_parts` from the API backend (api/backend.py): the proposal's
    recomputed tally and the campaign's confirmed balance. KeyError if the proposal is not of that campaign."""
    def source(slug: str, pid: int, lang: str) -> dict[str, Any]:
        t = backend.proposal(int(pid))
        if t is None or t["proposal"]["campaign_slug"] != slug:
            raise KeyError(f"{slug}:P{pid}")
        bal = int(backend.store.totals(slug)["balance_zat"])
        return brief_parts(t, bal, lang, require_anchor=bool(getattr(backend.s, "require_anchor", False)), api=api)
    return source


def brief_maker(source: Callable[[str, int, str], "dict[str, Any]"], ai: Any,
                env: dict[str, str] | None = None, may_retry: Callable[[float], bool] | None = None) -> MakeBrief:
    """(slug, proposal id, lang) -> brief: the summary sentences reworded by ``ai`` behind the strict fact guard
    (else the template sentences), then the verbatim tail. Only the summary leaves the machine."""
    from . import inference as inf

    def make(slug: str, pid: int, lang: str) -> dict[str, Any]:
        data = source(slug, pid, lang)
        res = inf.rephrase_result(" ".join(data["sentences"]), lang, ai, env=env, may_retry=may_retry)
        return res | {"text": res["text"] + "\n\n" + "\n".join(data["tail"]), "summary": res["text"],
                      "as_of_height": data["as_of_height"]}

    def snapshot(slug: str, pid: int, lang: str) -> str:
        data = source(slug, pid, lang)
        return snapshot_digest("brief", slug, lang, pid, *data["sentences"], *data["tail"])
    make.snapshot = snapshot  # type: ignore[attr-defined]
    return make


# --- the ZCG review: facts from the public grants replay, a summary the model may reword, the rest verbatim ------

ZCG_T: dict[str, dict[str, str]] = {
    "grants": {
        "en": "ZCG public grant tracker as of {d}: {n} grants approved; open {o}, completed {c}, cancelled {x}{other}.",
        "ru": "Открытый трекер грантов ZCG на {d}: {n} грантов одобрено; открыто {o}, завершено {c}, отменено {x}{other}.",
        "kk": "ZCG гранттарының ашық трекері, {d}: {n} грант мақұлданды; ашық {o}, аяқталған {c}, тоқтатылған {x}{other}.",
    },
    "other": {"en": ", other {k}", "ru": ", прочих {k}", "kk": ", басқа {k}"},
    "paid": {
        "en": "Milestones: {ms}, of them paid {pm}; milestone amounts {a} USD, paid {p} USD, and the tracker shows "
              "{z} ZEC sent.",
        "ru": "Этапов: {ms}, из них оплачено {pm}; суммы этапов {a} USD, оплачено {p} USD, по трекеру отправлено {z} ZEC.",
        "kk": "Кезеңдер: {ms}, оның {pm} төленді; кезең сомалары {a} USD, төленгені {p} USD, трекер бойынша {z} ZEC "
              "жіберілген.",
    },
    "forum": {
        "en": "Forum threads read: {r} of {n}; report posts found: {k}, in {g} grants.",
        "ru": "Прочитано тем на форуме: {r} из {n}; найдено постов-отчётов: {k}, в {g} грантах.",
        "kk": "Форумдағы {n} тақырыптың {r} оқылды; есеп жазбалары табылды: {k}, {g} грантта.",
    },
    "pwr": {
        "en": "Of {c} payout days we could check, {d} days in {g} grants have no report post found in the grant's "
              "thread since the previous payout.",
        "ru": "Из {c} дней выплат, которые удалось проверить, в {d} днях по {g} грантам не найден пост-отчёт в теме "
              "гранта после предыдущей выплаты.",
        "kk": "Тексеруге болатын {c} төлем күнінің {d} күнінде, {g} грантта, алдыңғы төлемнен бері грант тақырыбында "
              "есеп жазбасы табылмады.",
    },
    "overdue": {
        "en": "{m} unpaid milestones in {g} open grants ({u} USD) are past the tracker's estimated date, with no "
              "report post found.",
        "ru": "{m} неоплаченных этапов в {g} открытых грантах ({u} USD) прошли оценочную дату трекера, пост-отчёт "
              "не найден.",
        "kk": "{g} ашық гранттағы {m} төленбеген кезең ({u} USD) трекердегі болжамды күннен өтті, есеп жазбасы табылмады.",
    },
    "decision": {
        "en": "{e} of {n} decisions came in under 30 days from submission; median {m} days.",
        "ru": "{e} из {n} решений приняты меньше чем за 30 дней от подачи; медиана в днях: {m}.",
        "kk": "{n} шешімнің {e} шешімі өтінімнен кейін 30 күннен аз уақытта шықты; медианасы {m} күн.",
    },
    "size": {
        "en": "The largest grant is {b} ZEC at the tracker's price, far below the 420000 ZEC a coinholder vote "
              "must reach.",
        "ru": "Самый крупный грант — {b} ZEC по цене трекера, намного меньше 420000 ZEC, которые должно набрать "
              "голосование держателей монет.",
        "kk": "Ең ірі грант трекер бағасымен {b} ZEC, бұл монета ұстаушылар дауысы жетуге тиіс 420000 ZEC-тен "
              "әлдеқайда аз.",
    },
    "fit": {
        "en": "Grants that do not fit our milestone model as is: {f}.",
        "ru": "Грантов, которые не укладываются в нашу модель этапов как есть: {f}.",
        "kk": "Біздің кезең моделімізге сол күйінде сай келмейтін гранттар: {f}.",
    },
    # the part below is never sent to a model and never reworded
    "h_q": {"en": "Questions to ask, not findings", "ru": "Вопросы, а не выводы", "kk": "Сұрақтар, қорытынды емес"},
    "q1": {"en": "Where are the reports for the payouts with no report post found: another thread, GitHub, a call, "
                 "a teammate's account?",
           "ru": "Где отчёты по выплатам, для которых пост-отчёт не найден: в другой теме, на GitHub, на созвоне, "
                 "с аккаунта коллеги?",
           "kk": "Есеп жазбасы табылмаған төлемдердің есебі қайда: басқа тақырыпта, GitHub-та, қоңырауда, "
                 "әріптестің аккаунтында ма?"},
    "q2": {"en": "Are the tracker's estimated dates still the plan, or were they simply not updated?",
           "ru": "Оценочные даты в трекере всё ещё план или их просто не обновили?",
           "kk": "Трекердегі болжамды күндер әлі де жоспар ма, әлде жай жаңартылмаған ба?"},
    "q3": {"en": "Would a 30-day public review, as in ZIP 1016, fit the committee's process?",
           "ru": "Подошло бы процессу комитета 30-дневное публичное обсуждение, как в ZIP 1016?",
           "kk": "ZIP 1016-дағыдай 30 күндік ашық талқылау комитет процесіне сай келер ме еді?"},
    "h_c": {"en": "Caveats", "ru": "Оговорки", "kk": "Ескертпелер"},
    "c1": {"en": "A report post our search did not find is not a missing report: it may be in another thread, on "
                 "GitHub or from another account.",
           "ru": "Пост-отчёт, который наш поиск не нашёл, — не пропавший отчёт: он может быть в другой теме, на GitHub "
                 "или с другого аккаунта.",
           "kk": "Іздеуіміз таппаған есеп жазбасы жоқ есеп дегенді білдірмейді: ол басқа тақырыпта, GitHub-та немесе "
                 "басқа аккаунтта болуы мүмкін."},
    "c2": {"en": "Dates in the tracker are estimates: a plan, not a deadline a grantee agreed to.",
           "ru": "Даты в трекере — оценки: план, а не срок, на который согласился грантополучатель.",
           "kk": "Трекердегі күндер — болжам: грант алушы келіскен мерзім емес, жоспар."},
    "c3": {"en": "Our rules are a model, not ZCG's process: ZCG is a committee that approves grants and pays "
                 "milestones on its own terms.",
           "ru": "Наши правила — модель, а не процесс ZCG: ZCG — комитет, который одобряет гранты и платит за этапы "
                 "на своих условиях.",
           "kk": "Біздің ережелер — модель, ZCG процесі емес: ZCG — гранттарды мақұлдап, кезеңдерді өз шарттарымен "
                 "төлейтін комитет."},
    "c4": {"en": "These are questions about the process, not findings about any grantee; no grant and no person is "
                 "named here.",
           "ru": "Это вопросы о процессе, а не выводы о каком-либо грантополучателе; ни грант, ни человек здесь не "
                 "названы.",
           "kk": "Бұл процесс туралы сұрақтар, ешбір грант алушы туралы қорытынды емес; мұнда ешбір грант пен адам "
                 "аталмайды."},
    "h_src": {"en": "Sources", "ru": "Источники", "kk": "Дереккөздер"},
    "src": {"en": "the ZCG public grant tracker {t}, the grant threads on {f}, every value with its row in "
                  "docs/zcg_replay/grants.json",
            "ru": "открытый трекер грантов ZCG {t}, темы грантов на {f}, каждое значение со ссылкой на строку в "
                  "docs/zcg_replay/grants.json",
            "kk": "ZCG гранттарының ашық трекері {t}, {f} форумындағы грант тақырыптары, әр мән жолымен бірге "
                  "docs/zcg_replay/grants.json ішінде"},
    "h_check": {"en": "Check it yourself", "ru": "Проверьте сами", "kk": "Өзіңіз тексеріңіз"},
    "check": {"en": "python -m tools zcg-replay (writes docs/zcg_replay/REPORT.md from the same data)",
              "ru": "python -m tools zcg-replay (пишет docs/zcg_replay/REPORT.md из тех же данных)",
              "kk": "python -m tools zcg-replay (сол деректерден docs/zcg_replay/REPORT.md жазады)"},
}
ZCG_STATUSES = ("Open", "Completed", "Cancelled")


def _zt(key: str, lang: str, **kw: Any) -> str:
    return ZCG_T[key][lang].format(**kw)


def _num(x: float, lang: str, places: int = 2) -> str:
    """12.50 -> "12.5" (en) / "12,5" (kk, ru); no thousands separators, so the guard reads one number."""
    s = f"{round(float(x), places):.{places}f}".rstrip("0").rstrip(".") if places else str(round(x))
    return s.replace(".", ",") if lang in ("kk", "ru") else s


def zcg_facts(data: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
    """The aggregate numbers of the public ZCG replay: ``tools.zcg_replay.replay`` on ``data`` (grants.json),
    summed the way its REPORT.md sums them. Counts and sums only: no grant, no person."""
    from tools import zcg_replay as z

    r = z.replay(data, as_of)
    rows = r["rows"]
    status: dict[str, int] = {}
    for g, _ in rows:
        k = g["status"]["value"] or "unknown"
        status[k] = status.get(k, 0) + 1
    pwr = [(g, c) for g, c in rows if c["paid_without_report"]]
    od = [c for _, c in rows if c["milestone_overdue"]]
    sizes = [c["size_zec"] for _, c in rows if c["size_zec"]]
    days = r["decision_days"]
    return {
        "as_of": r["as_of"], "grants": len(rows), "status": status,
        "milestones": sum(len(g["milestones"]) for g, _ in rows),
        "paid_milestones": sum(c["paid_milestones"] for _, c in rows),
        "approved_usd_cents": sum(g["approved_usd_cents"]["value"] or 0 for g, _ in rows),
        "paid_usd_cents": sum(c["paid_usd_cents"] for _, c in rows),
        "paid_zec": round(sum(c["paid_zec"] for _, c in rows), 2),
        "threads_read": sum(1 for _, c in rows if c["reports_found"] is not None),
        "report_posts": sum(c["reports_found"] or 0 for _, c in rows),
        "grants_with_posts": sum(1 for _, c in rows if c["reports_found"]),
        "payouts_checked": sum(c["payouts_checked"] for _, c in rows),
        "payout_days_no_post": sum(len({m["paid"] for m in g["milestones"]
                                        if z.label(m) in c["paid_without_report"] and m["paid"]}) for g, c in pwr),
        "grants_no_post": len(pwr),
        "overdue_milestones": sum(len(c["milestone_overdue"]) for c in od), "overdue_grants": len(od),
        "overdue_usd_cents": sum(o["amount_usd_cents"] or 0 for c in od for o in c["milestone_overdue"]),
        "early_decisions": sum(1 for _, c in rows if c["early_decision"]),
        "median_days": z._median(days), "largest_zec": max(sizes) if sizes else None,
        "model_misfit": sum(1 for _, c in rows if c["model_fit"]),
        "names": sorted({g["project"] for g, _ in rows if g.get("project")}),
        "sources": data.get("sources") or {},
    }


def zcg_parts(f: dict[str, Any], lang: str) -> dict[str, Any]:
    """The ZCG review from :func:`zcg_facts`: ``sentences`` (the summary a model may reword), ``tail``
    (questions, caveats, sources and the command: shown verbatim) and ``as_of``. No model, no I/O."""
    if lang not in LANGS:
        raise ValueError(f"lang must be one of {LANGS}")
    usd = (lambda c: str(round(int(c) / 100)))
    y, m, d = str(f["as_of"]).split("-")
    st = f["status"]
    other = sum(v for k, v in st.items() if k not in ZCG_STATUSES)
    out = [_zt("grants", lang, d=f"{d}.{m}.{y}", n=f["grants"], o=st.get("Open", 0), c=st.get("Completed", 0),
               x=st.get("Cancelled", 0), other=_zt("other", lang, k=other) if other else ""),
           _zt("paid", lang, ms=f["milestones"], pm=f["paid_milestones"], a=usd(f["approved_usd_cents"]),
               p=usd(f["paid_usd_cents"]), z=_num(f["paid_zec"], lang)),
           _zt("forum", lang, r=f["threads_read"], n=f["grants"], k=f["report_posts"], g=f["grants_with_posts"]),
           _zt("pwr", lang, c=f["payouts_checked"], d=f["payout_days_no_post"], g=f["grants_no_post"]),
           _zt("overdue", lang, m=f["overdue_milestones"], g=f["overdue_grants"], u=usd(f["overdue_usd_cents"])),
           _zt("decision", lang, e=f["early_decisions"], n=f["grants"], m=_num(f["median_days"] or 0, lang, 1))]
    if f["largest_zec"]:
        out.append(_zt("size", lang, b=_num(f["largest_zec"], lang, 1)))
    out.append(_zt("fit", lang, f=f["model_misfit"]))
    s = f.get("sources") or {}
    tail = [f"{_zt('h_q', lang)}:"] + [f"  - {_zt(k, lang)}" for k in ("q1", "q2", "q3")]
    tail += [f"{_zt('h_c', lang)}:"] + [f"  - {_zt(k, lang)}" for k in ("c1", "c2", "c3", "c4")]
    tail += [f"{_zt('h_src', lang)}: " + _zt("src", lang, t=s.get("tracker", "(tracker)"),
                                             f=s.get("forum", "forum.zcashcommunity.com")),
             f"{_zt('h_check', lang)}: {_zt('check', lang)}"]
    return {"sentences": out, "tail": tail, "as_of": f["as_of"]}


def zcg_source(path: str | Path | None = None, as_of: str | None = None) -> Callable[[str], "dict[str, Any]"]:
    """lang -> :func:`zcg_parts` of the replay of ``path`` (default docs/zcg_replay/grants.json), read at each call,
    plus ``names`` (the grants' titles, which a reworded summary must not contain)."""
    def source(lang: str) -> dict[str, Any]:
        from tools import zcg_replay as z

        data = json.loads(Path(path or z.DATA).read_text(encoding="utf-8"))
        f = zcg_facts(data, as_of)
        return zcg_parts(f, lang) | {"names": f["names"]}
    return source


def _names_in(text: str, names: Iterable[str]) -> list[str]:
    low = text.casefold()
    return [n for n in names if len(n.strip()) >= 4 and n.casefold().strip() in low]


def zcg_maker(source: Callable[[str], "dict[str, Any]"], ai: Any, env: dict[str, str] | None = None,
              may_retry: Callable[[float], bool] | None = None) -> MakeZcg:
    """lang -> ZCG review: the summary reworded by ``ai`` (None: the model of INFERENCE_BACKEND) behind the
    strict fact guard and its one retry, else the template sentences; a reworded summary that names a grant is
    refused too. Then the verbatim questions, caveats, sources and command. Only the summary leaves the machine."""
    from . import inference as inf

    def make(lang: str) -> dict[str, Any]:
        data = source(lang)
        template = " ".join(data["sentences"])
        res = inf.rephrase_result(template, lang, ai, env=env, may_retry=may_retry)
        named = _names_in(res["text"], data.get("names") or []) if res["source"] != "template" else []
        if named:  # the facts are aggregates: a summary that singles out a grant is not published
            res = res | {"text": template, "source": "template",
                         "guard_reasons": list(res.get("guard_reasons") or []) + ["named a grant"],
                         "note": "model output named a grant: template text"}
        return res | {"text": res["text"] + "\n\n" + "\n".join(data["tail"]), "summary": res["text"],
                      "as_of": data["as_of"], "as_of_height": None}

    def snapshot(lang: str) -> str:
        data = source(lang)
        return snapshot_digest("zcg", ZCG_TARGET, lang, None, *data["sentences"], *data["tail"])
    make.snapshot = snapshot  # type: ignore[attr-defined]
    return make


def utc_day(stamp: str | None = None) -> str:
    """YYYY-MM-DD of an ISO time (default: now), in UTC."""
    return (stamp or _now())[:10]


def spent_on(book: dict[str, Any], day: str) -> float:
    """US cents charged by the model for reports delivered on ``day`` (UTC, YYYY-MM-DD), every call of a report
    (a refused first answer and its retry) included."""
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
