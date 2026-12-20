"""python -m tools paidreport quote|serve|show|books|pay: the paid AI report (docs/OVERPAY.md).

  quote <slug> [--lang ru]          a nonce, the memo, the price and the address to pay (ZIP 321 link)
        [--proposal P1]             ... for a pre-vote brief of one proposal instead (memo AQ1 BRF <slug>:P1 ...)
  quote --zcg [--lang ru]           ... for a plain-language review of the public ZCG grants replay (memo AQ1 ZCG ru ...)
        [--expires-in BLOCKS]       a payment mined later than BLOCKS blocks after the quote is kept, not served
  serve [--once] [--min-conf N]     watch the service's wallet, order a report for every paid nonce
        [--daily-cap-cents C]       (python -m api with PAID_REPORTS=1 does the same inside the web server)
  show <nonce>                      the report (or its status) as GET /api/reports/<nonce> returns it
  books [--usd-per-zec X]           ZEC received vs AI cost per report, per product and in total: self-funding yes/no
  pay --wallet-url URL --to ADDR --memo M   send the price from a spending zecd wallet (the buyer's side;
                                    testnet only, refused when ZCASH_NETWORK=main)
  buy <slug> [--proposal P1] | --zcg  --wallet-url URL   quote + pay from a spending testnet wallet + wait for the
                                    watcher (serve, or python -m api with PAID_REPORTS=1) + print it
  demo [slug] [--proposal P1] [--zcg]  the whole flow on the MockChain (DEMO DATA, nothing is paid)
  preflight [--network main]        is the configuration complete for that network (no network calls)
  prompt [slug] [--lang ru] [--json]  what a paid report sends to the model, built offline (nothing is sent)

The chain is CHAIN=mock (DEMO DATA) or CHAIN=zecd (ZECD_URL, ZECD_RPC_PASSWORD, FUND_FILE, as the API).
The network is ZCASH_NETWORK (test|main, default test): the viewing key, the addresses, the wallet and the
book must all be on it, or serve and quote refuse (docs/MAINNET.md). PAYMENT_NETWORK + PAYMENT_ZECD_URL read
payments from a wallet of their own (e.g. mainnet) while reports describe the ZCASH_NETWORK fund. The service is receive-only: its
wallet RPC is behind core.paid_report.receive_only, which refuses every send method.
The model is INFERENCE_BACKEND / --backend (overpay with OVERPAY_API_KEY). The book is
data/paid_reports.json (PAID_REPORTS_FILE), read by the API.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from core import inference as inf
from core import paid_report as pr
from core.models import ZAT_PER_ZEC

ROOT = Path(__file__).resolve().parent.parent


def zec(zat: int) -> str:
    return f"{Decimal(zat) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".")


def make_backend(chain: Any = None, db: str | None = None):
    """The app's own Backend (api/backend.py) on the configured chain, with its own database file.
    The wallet is receive-only from the first call on (core.paid_report.receive_only)."""
    from api.backend import Backend, Settings

    s = Settings.from_env()
    s = dataclasses.replace(s, db_path=db or os.environ.get("PAID_REPORT_DB") or str(ROOT / "data" / "paid_report.sqlite"))
    if s.db_path != ":memory:":
        Path(s.db_path).parent.mkdir(parents=True, exist_ok=True)
    if chain is None and s.chain == "zecd" and not s.chain_factory:
        from core.chain_zecd import ZecdChain

        chain = ZecdChain.from_env()
    if chain is not None:
        pr.receive_only(chain)
    backend = Backend(s, chain=chain)
    pr.receive_only(backend.chain)
    return backend


def _payment_rpc(url: str, user: str, password: str) -> Any:
    from core.chain_zecd import ZecdRpc

    return ZecdRpc(url, user, password)


def payment_chain(backend=None):
    """The wallet the price is paid to, behind :func:`core.paid_report.receive_only`: PAYMENT_ZECD_URL (a wallet
    of its own, e.g. a mainnet watch-only wallet, while the report describes the fund of ZCASH_NETWORK), else
    the fund's own chain (``backend.chain``; None without a backend)."""
    url = os.environ.get("PAYMENT_ZECD_URL", "").strip()
    if not url:
        return None if backend is None else pr.receive_only(backend.chain)
    from core.chain_zecd import INFRA_DIR, ZecdChain, _read_env_file

    pw = os.environ.get("PAYMENT_ZECD_RPC_PASSWORD") or _read_env_file(INFRA_DIR / ".env").get("PAYMENT_ZECD_RPC_PASSWORD")
    if not pw:
        raise pr.NetworkError("PAYMENT_ZECD_URL is set, PAYMENT_ZECD_RPC_PASSWORD is not (env or the infra env file)")
    user = os.environ.get("PAYMENT_ZECD_RPC_USER") or os.environ.get("ZECD_RPC_USER") or "zec"
    return pr.receive_only(ZecdChain(_payment_rpc(url, user, pw)))


def start_guard(backend, network: str, path: Path, pay: Any = None) -> list[str]:
    """Before the first pass: the viewing key, the campaign addresses, the wallet's own network and the book
    must all be on ``network``; on mainnet the wallet must also be watch-only. Raises NetworkError.

    With ``pay`` (a separate payment wallet, :func:`payment_chain`) the fund's pieces are checked against
    ZCASH_NETWORK and the payment wallet, its viewing key (PAYMENT_VIEWING_KEY) and the book against ``network``;
    the watch-only check is then made on the payment wallet, the one money arrives at."""
    chain = pr.receive_only(backend.chain)
    pay = chain if pay is None else pr.receive_only(pay)
    split = pay is not chain
    data_net = pr.service_network() if split else network
    real = hasattr(chain, "wallet_network")  # the MockChain has no wallet and a placeholder key (DEMO DATA)
    wallet_net = chain.wallet_network() if real else None
    pr.require_network(data_net, ufvk=(backend.viewing_key or None) if real else None,
                       addresses=[c.address for c in backend.store.list_campaigns()],
                       wallet_network=wallet_net, book=None if split else pr.load_book(path))
    pay_net = wallet_net
    if split:
        pay_net = pay.wallet_network()
        pr.require_network(network, ufvk=os.environ.get("PAYMENT_VIEWING_KEY", "").strip() or None,
                           wallet_network=pay_net, book=pr.load_book(path))
    if network == "main":
        if not hasattr(pay, "can_spend"):
            raise pr.NetworkError("mainnet needs CHAIN=zecd with a watch-only wallet (the MockChain is DEMO DATA)")
        if pay.can_spend():
            raise pr.NetworkError("the wallet holds spending keys: on mainnet the service reads a watch-only "
                                  "wallet made from the UFVK only")
    lines = [f"network {pr.network_label(network)}" + (f", wallet on {pr.network_label(pay_net)}" if pay_net else ""),
             "receive-only: the wallet RPC refuses every send method"]
    if split:
        lines.append(f"two chains: payments in {pr.coin_name(network)} on {pr.network_label(network)} (PAYMENT_ZECD_URL); "
                     f"reports describe the {pr.network_label(data_net)} fund (ZECD_URL)")
    return lines


def report_maker(backend, ai: inf.Backend, env: dict[str, str] | None = None, may_retry=None):
    """(slug, lang) -> report: the template from the recomputed audit, reworded by ``ai`` behind the guard."""
    return pr.report_maker(backend.explain, ai, env, may_retry)


def daily_cap(value: float | None = None) -> float | None:
    """US cents of AI spend per UTC day (--daily-cap-cents or PAID_REPORTS_DAILY_CAP_CENTS); None: no cap."""
    if value is None:
        try:
            value = float(os.environ.get("PAID_REPORTS_DAILY_CAP_CENTS", ""))
        except ValueError:
            return None
    return value if value > 0 else None


def brief_maker(backend, ai: inf.Backend, env: dict[str, str] | None = None, may_retry=None):
    """(slug, proposal id, lang) -> brief: the facts from the recomputed tally, the summary reworded behind the guard."""
    return pr.brief_maker(pr.brief_source(backend), ai, env, may_retry)


def zcg_maker(ai: inf.Backend, env: dict[str, str] | None = None, may_retry=None):
    """lang -> ZCG review: the facts from tools/zcg_replay.py on docs/zcg_replay/grants.json (ZCG_REPLAY_FILE),
    the summary reworded behind the guard, the questions and caveats verbatim."""
    return pr.zcg_maker(pr.zcg_source(os.environ.get("ZCG_REPLAY_FILE") or None), ai, env, may_retry)


def proposal_map(backend) -> dict[int, str]:
    """proposal id -> campaign slug, for the briefs a payment may buy."""
    return {p.id: p.campaign_slug for p in backend.store.list_proposals()}


OTHER_NETWORK_NOTE = {
    "en": "This report describes the public fund on the Zcash {data}: its amounts are {data} coins ({coin}), "
          "with no market price. Your payment is real {pay} ZEC.",
    "ru": "Этот отчёт описывает открытый фонд в сети Zcash {data}: суммы в нём — монеты {data} ({coin}), "
          "у них нет рыночной цены. Ваш платёж — настоящие ZEC в сети {pay}.",
    "kk": "Бұл есеп Zcash {data} желісіндегі ашық қорды сипаттайды: сомалары — {data} монеталары ({coin}), "
          "нарықтық бағасы жоқ. Сіздің төлеміңіз — {pay} желісіндегі нақты ZEC.",
}


def other_network_note(make, data_net: str, pay_net: str):
    """``make`` (report or brief maker, language last) with a verbatim first line saying which network the
    report describes and which one was paid on. Added after the fact guard; never sent to a model."""
    def wrapped(*args):
        out = dict(make(*args))
        note = OTHER_NETWORK_NOTE[args[-1]].format(data=pr.network_label(data_net), pay=pr.network_label(pay_net),
                                                   coin=pr.coin_name(data_net))
        out["text"] = note + "\n\n" + out["text"]
        return out
    if hasattr(make, "snapshot"):  # the note is the same for every order: same data, same text
        wrapped.snapshot = make.snapshot  # type: ignore[attr-defined]
    return wrapped


def serve_once(backend, ai: inf.Backend, path: Path, *, min_conf: int, env: dict[str, str] | None = None,
               cap_cents: float | None = None, network: str | None = None, pay: Any = None,
               new_book_from: int | None = None) -> list[pr.Event]:
    """One pass: read the payments, deliver what is paid. The book is saved after the payments are read and
    after each delivery (a restart mid-pass orders nothing twice). ``new_book_from``: see core.paid_report.process."""
    backend.sync()
    src = pay or backend.chain  # payments: the payment wallet if separate, else the fund's
    # one row per order output when a transaction pays several orders (core.chain_zecd.entries_to_payments)
    txs = src.list_payments() if hasattr(src, "list_payments") else src.list_transactions()
    campaigns = {c.slug for c in backend.store.list_campaigns()}
    book = pr.load_book(path)
    can = None if cap_cents is None else (lambda: pr.spent_on(book, pr.utc_day()) < cap_cents)
    # the retry of a refused answer counts against the same cap: what was spent today plus this report's first call
    retry = None if cap_cents is None else (lambda c: pr.spent_on(book, pr.utc_day()) + c < cap_cents)
    make_r, make_b = report_maker(backend, ai, env, retry), brief_maker(backend, ai, env, retry)
    make_z = zcg_maker(ai, env, retry)  # describes public ZCG data, not the fund: no network note
    data_net = pr.service_network()
    if pay is not None and network and data_net != network:  # two chains: say so first, in the buyer's language
        make_r, make_b = (other_network_note(make_r, data_net, network), other_network_note(make_b, data_net, network))
    events = pr.process(book, txs, campaigns=campaigns, make_report=make_r, min_conf=min_conf,
                        can_order=can, network=network, proposals=proposal_map(backend), make_brief=make_b,
                        make_zcg=make_z, quotes=pr.load_quotes(path), new_book_from=new_book_from,
                        checkpoint=lambda: pr.save_book(path, book))
    pr.save_book(path, book)
    return events


def proposal_id(value: str | None) -> int | None:
    """``P3``, ``p3`` or ``3`` -> 3 (argparse type); None stays None."""
    if value is None:
        return None
    v = str(value).strip().lstrip("Pp")
    if not v.isdigit() or not 1 <= int(v) <= pr.MAX_PROPOSAL_ID:
        raise argparse.ArgumentTypeError("a proposal id such as P1")
    return int(v)


def service_address(network: str) -> str:
    """A fresh address of the service's wallet (PAYMENT_ZECD_URL, else CHAIN=zecd), else the MockChain's
    placeholder (DEMO DATA)."""
    pay = payment_chain()
    if pay is not None:
        pr.require_network(network, wallet_network=pay.wallet_network())
        return pay.new_address()
    if os.environ.get("CHAIN", "mock").strip().lower() == "zecd":
        from core.chain_zecd import ZecdChain

        chain = pr.receive_only(ZecdChain.from_env())
        pr.require_network(network, wallet_network=chain.wallet_network())
        return chain.new_address()  # a fresh diversified address of the service's wallet
    from core.chain_mock import demo_address

    return demo_address("paid-report")  # DEMO DATA: not backed by a key, never pay it


def book_price() -> int:
    """The price the service's book asks (``price_zat`` of PAID_REPORTS_FILE), else :data:`core.paid_report.PRICE_ZAT`."""
    return int(pr.load_book(pr.book_path()).get("price_zat") or pr.PRICE_ZAT)


def service_tip() -> int:
    """The block the service's wallet has scanned to (the payment wallet, else CHAIN=zecd, else the MockChain)."""
    pay = payment_chain()
    if pay is not None:
        return int(pay.tip_height())
    if os.environ.get("CHAIN", "mock").strip().lower() == "zecd":
        from core.chain_zecd import ZecdChain

        return int(pr.receive_only(ZecdChain.from_env()).tip_height())
    from core.chain_mock import MockChain

    return int(MockChain().tip_height())


def _expires_in(env: dict[str, str] | None = None) -> int | None:
    try:
        v = int((env if env is not None else os.environ).get("PAID_REPORT_QUOTE_BLOCKS", ""))
    except ValueError:
        return None
    return v if v > 0 else None


def _product(a: argparse.Namespace) -> str | None:
    """None if the arguments name one product (a campaign report, a brief, or --zcg), else why not."""
    if getattr(a, "zcg", False):
        return "--zcg takes no campaign and no --proposal" if (a.slug or a.proposal) else None
    return None if a.slug else "give a campaign slug, or --zcg for the ZCG grants review"


def cmd_quote(a: argparse.Namespace) -> int:
    if _product(a):
        print(f"no quote: {_product(a)}", file=sys.stderr)
        return 2
    try:
        network = pr.payment_network()
        address = a.address or service_address(network)
        q = pr.quote(a.slug or "", a.lang, address, book_price(), network=network, proposal=a.proposal,
                     kind="zcg" if getattr(a, "zcg", False) else None)
    except pr.NetworkError as e:
        print(f"no quote: {e}", file=sys.stderr)
        return 2
    blocks = getattr(a, "expires_in", None)
    if blocks:
        tip = service_tip()
        pr.add_quote(pr.book_path(), q["nonce"], tip + blocks, tip)
        print(f"expires: a payment mined after block {tip + blocks} is not served (quoted at block {tip})")
    print(f"network: {pr.network_label(network)}" + (f"\nbrief:   P{a.proposal} of {a.slug}" if a.proposal else "")
          + ("\nproduct: review of the public ZCG grants replay (docs/zcg_replay)" if getattr(a, "zcg", False) else ""))
    print(f"nonce:   {q['nonce']}\namount:  {zec(q['amount_zat'])} {pr.coin_name(network)}\naddress: {q['address']}\n"
          f"memo:    {q['memo']}\nlink:    {q['uri']}")
    print(f"then: python -m tools paidreport show {q['nonce']}  (or GET /api/reports/{q['nonce']})")
    return 0


def cmd_serve(a: argparse.Namespace) -> int:
    path = pr.book_path()
    ai = inf.get_backend(a.backend)
    try:
        network = pr.payment_network()
    except pr.NetworkError as e:
        print(f"refused to start: {e}", file=sys.stderr)
        return 2
    print(f"paid report service: {pr.network_label(network)}, price {zec(pr.load_book(path).get('price_zat') or pr.PRICE_ZAT)} ZEC, "
          f"min {a.min_conf} confirmation(s), model: {ai.name} ({ai.why}), book {path}")
    if ai.call is None or ai.name not in inf.PAID:
        print("note: no paid model configured, reports are the template text (set INFERENCE_BACKEND=overpay)")
    cap = daily_cap(a.daily_cap_cents)
    if cap is not None:
        print(f"daily AI spend cap: {cap:g} US cents (UTC day); over it paid reports wait for the next day")
    if network == "main" and cap is None:
        print("refused to start: on mainnet set a daily AI spend cap (--daily-cap-cents or "
              "PAID_REPORTS_DAILY_CAP_CENTS)", file=sys.stderr)
        return 2
    try:
        backend = make_backend()
        pay = payment_chain(backend)
        for line in start_guard(backend, network, path, pay):
            print(line)
    except pr.NetworkError as e:
        print(f"refused to start: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 - e.g. the wallet is down: no message text (it may hold a URL)
        print(f"refused to start: the wallet could not be checked ({type(e).__name__})", file=sys.stderr)
        return 2
    while True:
        try:
            for e in serve_once(backend, ai, path, min_conf=a.min_conf, cap_cents=cap, network=network,
                                  pay=pay):
                print(e.line(), flush=True)
        except Exception as e:  # noqa: BLE001 - a wallet that is down must not stop the loop; no message text
            print(f"pass failed: {type(e).__name__}", file=sys.stderr, flush=True)
            if a.once:
                return 1
        if a.once:
            return 0
        time.sleep(a.interval)


def cmd_show(a: argparse.Namespace) -> int:
    v = pr.public_view(pr.load_book(pr.book_path()), a.nonce)
    if v is None:
        print("not found: never paid, not seen yet, or a wrong nonce", file=sys.stderr)
        return 1
    for k, val in v.items():
        if k != "text":
            print(f"{k}: {val}")
    if v.get("text"):
        print("\n" + v["text"])
    return 0


def _usd_per_zec(value: float | None) -> float | None:
    if value:
        return value
    try:
        v = float(os.environ.get("INFERENCE_USD_PER_ZEC", ""))
    except ValueError:
        return None
    return v if v > 0 else None


PRODUCT = {"report": "campaign report (AQ1 RPT)", "brief": "pre-vote brief (AQ1 BRF)",
           "zcg": "ZCG grants review (AQ1 ZCG)"}


# --- the public accounts (#/books): what anyone may see of the book --------------------------------------

PUBLIC_FORMAT = "ashyq-qor-books-public/1"
PUBLIC_RECORD = ROOT / "docs" / "runs" / "paid-report-books.public.json"  # the committed testnet record
PUBLIC_STATUSES = ("delivered", "held", "paid", "waiting", "duplicate", "conflict", "unknown_campaign",
                   "unknown_proposal", "repeat_order")
_TXID = re.compile(r"^[0-9a-f]{64}$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
_IDEM = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
GUARDS = ("passed", "rejected", "failed")


def _pub_cents(v: Any) -> float:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    return round(f, 4) if f == f and 0 <= f < 1e9 else 0.0


def public_row(r: dict[str, Any]) -> dict[str, Any]:
    """One order as the public may see it: product, network, txids, ZEC received, payment time, UTC day,
    AI cost, model calls, text source, status. Everything else (nonce, campaign, language, text, order id,
    notes) is left out; values outside their known shapes are replaced, never passed through."""
    net = r.get("network") if r.get("network") in ("test", "main") else "test"
    txids = [x for x in (r.get("txids") or []) if isinstance(x, str) and _TXID.match(x)]
    paid_at = r.get("paid_at") if isinstance(r.get("paid_at"), str) and _STAMP.match(r["paid_at"]) else None
    day = r.get("day") if isinstance(r.get("day"), str) and _DAY.match(r["day"]) else (paid_at or "")[:10] or None
    got = r.get("received_zat")
    return {"product": r.get("product") if r.get("product") in pr.PRODUCTS else "report", "network": net,
            "txids": txids, "received_zat": got if isinstance(got, int) and 0 <= got < 21 * 10**14 else 0,
            "paid_at": paid_at, "day": day, "ai_cost_cents": _pub_cents(r.get("ai_cost_cents")),
            "calls": r.get("calls") if isinstance(r.get("calls"), int) and 0 <= r["calls"] < 100 else 0,
            "source": r.get("source") if r.get("source") in pr.SOURCES else "",
            "status": r.get("status") if r.get("status") in PUBLIC_STATUSES else "other"} | _held_and_calls(r) | (
        {"reused": True} if r.get("reused") is True else {})  # same data, reused: no model call, AI cost 0


def _held_and_calls(r: dict[str, Any]) -> dict[str, Any]:
    """What the book recorded of the Overpay side, only if it did (an older order has no such field, and the
    page then says "not recorded" instead of guessing): ``held_cents``, the authorization Overpay held for
    the order's calls; ``attempts``, each model call with its fact-guard result, its charge and its
    idempotency key (a one-way hash, not secret). Never an order id, a prompt, a text or a key."""
    out: dict[str, Any] = {}
    if isinstance(r.get("held_cents"), (int, float)) and not isinstance(r["held_cents"], bool):
        out["held_cents"] = _pub_cents(r["held_cents"])
    calls = r.get("attempts")
    if isinstance(calls, list) and calls:
        out["attempts"] = [{"guard": a.get("guard") if a.get("guard") in GUARDS else "other",
                            "charged_cents": _pub_cents(a["charged_cents"])
                            if isinstance(a.get("charged_cents"), (int, float)) else None,
                            "idempotency_key": a.get("idempotency_key")
                            if isinstance(a.get("idempotency_key"), str) and _IDEM.match(a["idempotency_key"]) else None}
                           | _model_and_rejections(a)
                           for a in calls[:10] if isinstance(a, dict)]
    return out


def _model_and_rejections(a: dict[str, Any]) -> dict[str, Any]:
    """The model that served a call and the orders its provider rejected before it (model, reason code,
    cents), only when the book has them and they have the expected shape; never an order id."""
    MODEL_RE = inf.MODEL_RE
    out: dict[str, Any] = {}
    if isinstance(a.get("model"), str) and MODEL_RE.fullmatch(a["model"]):
        out["model"] = a["model"]
    rej = a.get("rejections")
    if isinstance(rej, list) and rej:
        out["rejections"] = [{"model": r["model"] if isinstance(r.get("model"), str) and MODEL_RE.fullmatch(r["model"])
                              else None,
                              "reason_code": r["reason_code"] if isinstance(r.get("reason_code"), str)
                              and re.fullmatch(r"[a-z0-9_]{1,40}", r["reason_code"]) else "other",
                              "charged_cents": _pub_cents(r.get("charged_cents"))}
                             for r in rej[:10] if isinstance(r, dict)]
    return out


def public_orders(book: dict[str, Any]) -> list[dict[str, Any]]:
    """The book's orders as :func:`public_row` rows, in payment order."""
    pays, net = book.get("payments") or {}, pr.book_network(book) or "test"
    out = []
    for r in sorted((book.get("reports") or {}).values(), key=lambda x: str(x.get("created_at", ""))):
        txids = [t for t in (r.get("txids") or []) if isinstance(t, str)]
        seen = sorted(str(pays.get(t, {}).get("seen_at") or "") for t in txids if pays.get(t, {}).get("seen_at"))
        cost = float(r.get("charged_cents") or 0.0)
        out.append(public_row({
            "product": r.get("kind") or "report", "network": net, "txids": txids,
            "received_zat": int(r.get("paid_zat", 0)) + int(r.get("extra_zat", 0)),
            "paid_at": seen[0] if seen else None,
            "day": str(r.get("delivered_at") or (seen[0] if seen else ""))[:10] or None,
            "ai_cost_cents": cost, "calls": len(r.get("attempts") or []) or (1 if cost else 0),
            "source": r.get("source", ""), "status": r.get("status", ""),
            # the hold and each call, as the book has them (absent in a book that predates the field)
            "held_cents": r.get("authorized_cents"), "attempts": r.get("attempts"), "reused": r.get("reused")}))
    return out


def _sum_cents(rows: list[dict[str, Any]]) -> float:
    total = 0.0
    for x in rows:
        total = inf.add_cents(total, x["ai_cost_cents"])
    return total


def _stats(rows: list[dict[str, Any]], usd_per_zec: float | None) -> dict[str, Any]:
    got, cost = sum(x["received_zat"] for x in rows), _sum_cents(rows)
    zec_in = Decimal(got) / ZAT_PER_ZEC
    main_in = sum(x["received_zat"] for x in rows if x["network"] == "main")
    return {"orders": sum(bool(x["txids"]) for x in rows), "model_orders": sum(x["calls"] > 0 for x in rows),
            "delivered": sum(x["status"] == "delivered" for x in rows),
            "template": sum(x["status"] == "delivered" and x["source"] == "template" for x in rows),
            "reused": sum(bool(x.get("reused")) for x in rows),
            "received_zat": got, "ai_cost_cents": cost,
            # testnet coins have no value: the net in money is the mainnet revenue (at the given rate) minus the cost
            "net_cents": round(float(Decimal(main_in) / ZAT_PER_ZEC) * (usd_per_zec or 0) * 100 - cost, 4)
            if (usd_per_zec or not main_in) else None,
            "breakeven_usd_per_zec": round(cost / 100 / float(zec_in), 2) if got and cost else None}


USD_RATE_FILE = ROOT / "docs" / "runs" / "zec-usd.rate.json"  # {"usd_per_zec", "date", "source"}; none committed yet


def dated_usd_rate(path: Path = USD_RATE_FILE) -> dict[str, Any] | None:
    """A ZEC-to-USD price stored in the repository with the day it was read, or None (then the payback line
    says it needs a price instead of guessing one)."""
    import json

    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rate, day, src = (d.get(k) if isinstance(d, dict) else None for k in ("usd_per_zec", "date", "source"))
    if not (isinstance(rate, (int, float)) and not isinstance(rate, bool) and 0 < rate < 1e7
            and isinstance(day, str) and _DAY.match(day)):
        return None
    return {"usd_per_zec": float(rate), "date": day, "source": src[:200] if isinstance(src, str) else ""}


def _when(r: dict[str, Any]) -> str:
    return r["paid_at"] or (f"{r['day']}T23:59:59+00:00" if r["day"] else "")


def payback(rows: list[dict[str, Any]], usd_per_zec: float | None = None, rate_date: str | None = None) -> dict[str, Any]:
    """The one payback line of the front page and #/books, from the public rows: mainnet ZEC received (and its
    USD value at a given price) against every cent of AI the service paid Overpay, testnet orders included (that
    money was real). ``status``: ``since`` (revenue has covered the AI cost from ``since`` on, order by order),
    ``not_yet``, or ``needs_price`` (mainnet ZEC came in but no price is given: then ``breakeven_usd_per_zec``,
    the price above which it covers its AI). Testnet coins are counted apart and never valued."""
    rows = sorted(rows, key=_when)
    main_zat = sum(x["received_zat"] for x in rows if x["network"] == "main")
    test_zat = sum(x["received_zat"] for x in rows if x["network"] != "main")
    cost = _sum_cents(rows)
    rate = usd_per_zec if usd_per_zec and usd_per_zec > 0 else None
    since = None
    if rate:
        got = spent = 0.0
        for x in rows:
            spent = inf.add_cents(spent, x["ai_cost_cents"])
            if x["network"] == "main":
                got += x["received_zat"] / ZAT_PER_ZEC * rate * 100
            covered = (got > 0 or spent > 0) and round(got, 4) >= spent
            since = (since or x["paid_at"] or x["day"]) if covered else None
    status = "since" if since else "not_yet" if rate or not main_zat else "needs_price"
    days, paid = [x["day"] for x in rows if x["day"]], [x["paid_at"] for x in rows if x["paid_at"]]
    # as of the last UTC day in the books; the last payment time only where a row recorded one
    return {"status": status, "since": since, "as_of": max(days) if days else None,
            "last_paid_at": max(paid) if paid else None,
            "revenue_main_zat": main_zat, "revenue_test_zat": test_zat,
            "revenue_usd": round(main_zat / ZAT_PER_ZEC * rate, 4) if rate else None,
            "ai_cost_cents": cost, "usd_per_zec": rate, "rate_date": rate_date if rate else None,
            "breakeven_usd_per_zec": round(cost / 100 / (main_zat / ZAT_PER_ZEC), 2) if main_zat and cost else None}


def public_books(book: dict[str, Any], *, cap_cents: float | None = None, usd_per_zec: float | None = None,
                 also: list[dict[str, Any]] | None = None, rate_date: str | None = None) -> dict[str, Any]:
    """The public accounts: per order, per product, per UTC day and in total; no nonce, no buyer data beyond
    txid, amount and time, no key. ``also``: rows recorded elsewhere (already in the public shape)."""
    rows = public_orders(book) + [public_row(x) for x in (also or [])]
    rows.sort(key=lambda x: (x["day"] or "", x["paid_at"] or "~"))
    days = sorted({x["day"] for x in rows if x["day"]})
    from core.explorer import DEFAULT_TX

    return {"format": PUBLIC_FORMAT, "price_zat": int(book.get("price_zat") or pr.PRICE_ZAT),
            # where a txid can be looked up (core/explorer.py): a public explorer, per network
            "explorer_tx": {"test": DEFAULT_TX["testnet"], "main": DEFAULT_TX["mainnet"]},
            "daily_cap_cents": cap_cents, "usd_per_zec": usd_per_zec,
            "networks": sorted({x["network"] for x in rows}) or [pr.book_network(book) or "test"],
            "mainnet_orders": sum(x["network"] == "main" and bool(x["txids"]) for x in rows),
            "orders": rows,
            "products": {k: _stats([x for x in rows if x["product"] == k], usd_per_zec) for k in pr.PRODUCTS},
            "days": [dict(day=d, **_stats([x for x in rows if x["day"] == d], usd_per_zec)) for d in days],
            # testnet coins and mainnet ZEC never add up to one amount: each network on its own as well
            "by_network": {n: _stats([x for x in rows if x["network"] == n], usd_per_zec)
                           for n in ("test", "main") if any(x["network"] == n for x in rows)},
            "totals": _stats(rows, usd_per_zec),
            # one line for the front page and #/books: does the service pay for its own AI, and since when
            "payback": payback(rows, usd_per_zec, rate_date)}


def load_public(path: Path = PUBLIC_RECORD) -> dict[str, Any] | None:
    """A public export read back and cleaned again (the snapshot freezes this); None if missing or not one."""
    import json

    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("format") != PUBLIC_FORMAT or not isinstance(d.get("orders"), list):
        return None
    cap = d.get("daily_cap_cents")
    rate = d.get("usd_per_zec")
    rate = float(rate) if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate > 0 else None
    dated = None if rate else dated_usd_rate()  # a price only with the day it was read; else none at all
    out = public_books({"price_zat": d.get("price_zat") if isinstance(d.get("price_zat"), int) else None},
                       cap_cents=_pub_cents(cap) or None if isinstance(cap, (int, float)) else None,
                       usd_per_zec=rate or (dated or {}).get("usd_per_zec"),
                       also=[x for x in d["orders"] if isinstance(x, dict)],
                       rate_date=(dated or {}).get("date"))
    for k in ("record", "note"):  # where the rows come from, a plain sentence
        if isinstance(d.get(k), str):
            out[k] = d[k][:500]
    try:  # #/ai "What is sent to the AI" reads it from the same frozen answer (no network, built here)
        out["ai_input"] = ai_input()
    except Exception:  # noqa: BLE001 - the books stand without it; the page then says it is not available
        pass
    return out


# --- what a paid report sends to the model (#/ai), built offline by the code the real call runs ----------

AI_INPUT_FORMAT = "ashyq-qor-ai-input/1"
AI_SAMPLE_CAMPAIGN = "baspana-almaty"  # a campaign of the recorded live testnet run (CHAIN=replay)
KZT_RATE_FILE = ROOT / "docs" / "runs" / "zec-kzt.rate.json"  # {"kzt_per_zec", "date", "source"}; read 2026-12-20


def dated_kzt_rate(path: Path = KZT_RATE_FILE) -> dict[str, Any] | None:
    """A ZEC-to-tenge rate stored in the repository with the day it was read, or None (then prices stay in ZEC)."""
    import json

    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rate, day, src = (d.get(k) if isinstance(d, dict) else None for k in ("kzt_per_zec", "date", "source"))
    if not (isinstance(rate, (int, float)) and not isinstance(rate, bool) and 0 < rate < 1e9
            and isinstance(day, str) and _DAY.match(day)):
        return None
    return {"kzt_per_zec": float(rate), "date": day, "source": src[:200] if isinstance(src, str) else ""}


_AI_INPUT: dict[str, Any] | None = None


def ai_input(slug: str = AI_SAMPLE_CAMPAIGN) -> dict[str, Any]:
    """The sample campaign report's prompt in kk / ru / en, as :func:`core.paid_report.prompt_preview` builds it
    on the recorded live run (CHAIN=replay, read-only, offline): the backend's own ``explain`` is the input of a
    real report (:func:`report_maker`), so the text shown is the text a buyer's payment would send."""
    import copy

    global _AI_INPUT
    if _AI_INPUT is None or _AI_INPUT.get("campaign") != slug:
        from api.backend import Backend, Settings

        backend = Backend(Settings(db_path=":memory:", chain="replay", rate_limit=False))
        backend.sync()
        camp = backend.store.get_campaign(slug)
        _AI_INPUT = {"format": AI_INPUT_FORMAT, "chain": "replay", "campaign": slug, "price_zat": pr.PRICE_ZAT,
                     "titles": {lang: camp.title(lang) for lang in pr.LANGS} if camp else {},
                     "kzt_rate": dated_kzt_rate(), "command": "python -m tools paidreport prompt --lang",
                     "by_lang": {lang: pr.prompt_preview(backend.explain, slug, lang) for lang in pr.LANGS}}
    return copy.deepcopy(_AI_INPUT)


def cmd_prompt(a: argparse.Namespace) -> int:
    """Print what a paid campaign report sends to the model; nothing is sent."""
    import json

    d = ai_input(a.slug)
    if a.json:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    v = d["by_lang"][a.lang]
    print(f"# the prompt of a paid report of {d['campaign']} ({a.lang}) on the recorded live run, block "
          f"{v['as_of_height']}; model {v['model']}, at most {v['authorization_cents']} cents held per call; "
          f"not sent: {', '.join(v['not_sent'])}")
    print(v["prompt"])
    return 0


def cmd_books(a: argparse.Namespace) -> int:
    from .explain import fmt_cents, overpay_lines

    book = pr.load_book(Path(a.book) if getattr(a, "book", None) else pr.book_path())
    rate = _usd_per_zec(a.usd_per_zec)
    if getattr(a, "json", False):
        import json

        if not a.public:
            print("--json needs --public: the export leaves out nonces, campaigns, texts and order ids",
                  file=sys.stderr)
            return 2
        also = json.loads(Path(a.also).read_text(encoding="utf-8")) if a.also else []
        out = public_books(book, cap_cents=daily_cap(a.daily_cap_cents), usd_per_zec=rate, also=also)
        if a.record:
            out["record"] = a.record[:500]
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    b = pr.books(book, rate)
    net = b["network"] or pr.payment_network()
    print(f"paid AI reports on {pr.network_label(net)}: {b['reports']} ({b['delivered']} delivered), "
          f"price {zec(book.get('price_zat') or pr.PRICE_ZAT)} {pr.coin_name(net)}")
    for r in b["rows"]:
        m = "" if r["margin_cents"] is None else f", margin {fmt_cents(abs(r['margin_cents']))} cents" + (
            "" if r["margin_cents"] >= 0 else " LOSS")
        calls = f", {r['calls']} calls" if r["calls"] > 1 else ""
        why = f"; guard: {'; '.join(r['guard_reasons'])}" if r["guard_reasons"] else ""
        what = {"brief": f"brief {r['campaign']}:P{r['proposal']}", "zcg": "ZCG review"}.get(r["kind"], r["campaign"])
        print(f"  {r['nonce']} {what} {r['lang']} {r['status']:<16} received {zec(r['received_zat'])} ZEC, "
              f"AI cost {fmt_cents(r['charged_cents'])} cents ({r['source'] or '-'}{calls}){m}{why}")
    for k, st in b["by_kind"].items():
        if st["count"]:
            print(f"  product {PRODUCT[k]}: {st['count']} ({st['delivered']} delivered), received "
                  f"{zec(st['revenue_zat'])} ZEC, AI cost {fmt_cents(st['ai_cost_cents'])} cents")
    print(f"revenue: {zec(b['revenue_zat'])} ZEC; AI cost: {fmt_cents(b['ai_cost_cents'])} US cents "
          f"(= ${b['ai_cost_cents'] / 100:.6f})")
    if b["delivered"]:
        by = b["by_source"]
        print(f"delivered text: model {by['model']}, model after one retry {by['model_retry']}, template "
              f"{by['template']}; model share {b['model_share']:.0%}; average AI cost "
              f"{fmt_cents(b['avg_cost_cents'])} cents and {b['avg_calls']:g} model calls per delivered report")
    if rate:
        print(f"at {rate:g} USD per ZEC: revenue {fmt_cents(b['revenue_cents'])} cents, margin "
              f"{fmt_cents(b['margin_cents'])} cents; self-funding: {b['self_funding']}")
        if net != "main":
            print(f"  ({pr.network_label(net)} {pr.coin_name(net)} has no market price: the rate values it as if it were ZEC)")
    else:
        print("self-funding: unknown, give --usd-per-zec or INFERENCE_USD_PER_ZEC to compare ZEC with cents")
    if a.from_overpay:
        for line in overpay_lines(inf.month_now(), b["ai_cost_cents"]):
            print(line)
    print(pr.credits_note(net))
    return 0


def cmd_pay(a: argparse.Namespace) -> int:
    """The buyer's side, for the live run: send the price with the memo from a spending zecd wallet."""
    from core.chain_zecd import INFRA_DIR, ZecdRpc, _read_env_file, send_with_memo

    if pr.payment_network() == "main":
        print("refused: pay spends from a wallet; on mainnet the buyer pays from their own wallet "
              "(the service is receive-only)", file=sys.stderr)
        return 2
    if pr.parse_paid_memo(a.memo) is None:
        print("the memo must be 'AQ1 RPT <slug> <lang> <nonce>', 'AQ1 BRF <slug>:P<id> <lang> <nonce>' or "
              "'AQ1 ZCG <lang> <nonce>' (python -m tools paidreport quote)", file=sys.stderr)
        return 2
    pw = os.environ.get("ZECD_RPC_PASSWORD") or _read_env_file(INFRA_DIR / ".env").get("ZECD_RPC_PASSWORD")
    if not pw:
        print("ZECD_RPC_PASSWORD is not set (env or the infra env file)", file=sys.stderr)
        return 2
    rpc = ZecdRpc(a.wallet_url, os.environ.get("ZECD_RPC_USER", "zec"), pw, timeout=240)
    txid = send_with_memo(rpc, a.to, a.amount_zat, a.memo)
    print(f"sent {zec(a.amount_zat)} ZEC, txid {txid}")
    return 0


def wait_and_show(nonce: str, timeout: float, interval: float = 10.0, *, sleep=time.sleep, clock=time.monotonic) -> int:
    """Read the book until ``nonce`` is delivered (or ``timeout`` seconds pass), then print it as show does."""
    end, last = clock() + timeout, None
    while True:
        v = pr.public_view(pr.load_book(pr.book_path()), nonce)
        st = (v or {}).get("status", "not seen yet")
        if st != last:
            print(f"status: {st}", flush=True)
            last = st
        if v is not None and st in ("delivered", "duplicate", "conflict", "unknown_campaign", "unknown_proposal",
                                    "expired"):
            return cmd_show(argparse.Namespace(nonce=nonce))
        if clock() >= end:
            print(f"not delivered within {timeout:g} s; is the watcher running? python -m tools paidreport show {nonce}",
                  file=sys.stderr)
            return 1
        sleep(interval)


def cmd_buy(a: argparse.Namespace) -> int:
    """The buyer's whole side on testnet: quote, pay with the memo, wait for the watcher, print the result."""
    if _product(a):
        print(f"no quote: {_product(a)}", file=sys.stderr)
        return 2
    try:
        network = pr.payment_network()
        if network == "main":
            print("refused: buy spends from a wallet; on mainnet the buyer pays from their own wallet", file=sys.stderr)
            return 2
        q = pr.quote(a.slug or "", a.lang, a.address or service_address(network), network=network,
                     proposal=a.proposal, kind="zcg" if getattr(a, "zcg", False) else None)
    except pr.NetworkError as e:
        print(f"no quote: {e}", file=sys.stderr)
        return 2
    print(f"quote: {q['memo']} for {zec(q['amount_zat'])} {pr.coin_name(network)} to {q['address']}")
    rc = cmd_pay(argparse.Namespace(wallet_url=a.wallet_url, to=q["address"], memo=q["memo"],
                                    amount_zat=q["amount_zat"]))
    if rc:
        return rc
    return wait_and_show(q["nonce"], a.wait)


DEMO_MAX_SPEND_CENTS = 5.0  # the demo's AI budget for the whole session unless --max-spend-cents says otherwise


def demo_env(budget: float | None, env: dict[str, str] | None = None) -> dict[str, str]:
    """The environment of a demo session with an AI budget: each Overpay call may hold at most the budget
    (OVERPAY_MAX_CENTS lowered to it, whole cents, at least 1), never more than the environment allows."""
    env = dict(os.environ) if env is None else dict(env)
    if budget is not None:
        try:
            now = int(float(env.get("OVERPAY_MAX_CENTS", inf.OVERPAY_MAX_CENTS)))
        except ValueError:
            now = inf.OVERPAY_MAX_CENTS
        env["OVERPAY_MAX_CENTS"] = str(max(1, min(now, int(budget))))
    return env


def cmd_demo(a: argparse.Namespace) -> int:
    """The whole flow on the MockChain (DEMO DATA, nothing is paid): quote, pay, confirm, deliver, books.
    With a paid model (--backend overpay and OVERPAY_API_KEY) the report is ordered for real, inside the
    session budget --max-spend-cents: no model call once the session's charges reach it."""
    import tempfile

    from core.chain_mock import MockChain

    budget = a.max_spend_cents if a.max_spend_cents and a.max_spend_cents > 0 else None
    env = demo_env(budget)
    chain = MockChain()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / pr.BOOK_FILE
        ai = inf.get_backend(a.backend, env)
        print(f"model: {ai.name} ({ai.why})" + (f"; session AI budget {budget:g} US cents, each Overpay call holds "
                                                 f"at most {env['OVERPAY_MAX_CENTS']} cents" if budget else
                                                 "; no session AI budget"))
        backend = make_backend(chain, ":memory:")
        if a.proposal is not None and a.slug == "auyl-mektep":
            props = proposal_map(backend)
            a.slug = props.get(a.proposal, a.slug)
        q = pr.quote(a.slug, a.lang, chain.campaigns[0].address, proposal=a.proposal,
                     kind="zcg" if getattr(a, "zcg", False) else None)
        print(f"[DEMO DATA, MockChain] quote: {q['memo']} for {zec(q['amount_zat'])} ZEC")
        chain.add_tx("in", q["amount_zat"], q["memo"])
        for e in serve_once(backend, ai, path, min_conf=1, env=env, cap_cents=budget):
            print("  " + e.line())
        chain.mine()
        for e in serve_once(backend, ai, path, min_conf=1, env=env, cap_cents=budget):
            print("  " + e.line())
        chain.add_tx("in", q["amount_zat"], q["memo"], mined=True)  # the same memo paid twice
        for e in serve_once(backend, ai, path, min_conf=1, env=env, cap_cents=budget):
            print("  " + e.line())
        v = pr.public_view(pr.load_book(path), q["nonce"])
        if v.get("text") is None:
            print(f"report {q['nonce']}: not delivered ({v.get('status')}): the session AI budget is spent")
            return 0
        print(f"report {q['nonce']} ({v['source']}): {v['text']}")
        b = pr.books(pr.load_book(path), _usd_per_zec(None))
        print(f"books [DEMO DATA: these payments are MockChain rows, not real]: revenue {zec(b['revenue_zat'])} ZEC, "
              f"AI cost {b['ai_cost_cents']} cents, self-funding: {b['self_funding']}")
    return 0


NU5_MAINNET = 1_687_104  # Orchard activation height on mainnet: a fresh Orchard wallet's birthday is above it


def preflight(network: str, env: dict[str, str] | None = None, infra: Path | None = None) -> list[tuple[str, str, str]]:
    """(status, setting, detail) for every setting the service needs on ``network``; status ok | MISSING | WRONG
    | note. Reads the environment and local files only: no wallet, no model, no network call. Secret values
    (RPC password, API key) are reported as set or not, never printed."""
    import json

    from core.chain_zecd import _read_env_file
    from core.address import AddressError, classify_viewing_key
    from tools.secrets_scan import SECRET_PATTERNS

    env = dict(os.environ) if env is None else env
    infra = infra or ROOT / "infra"
    file_env = _read_env_file(infra / ".env")
    main = network == "main"
    out: list[tuple[str, str, str]] = []

    def add(ok: bool, name: str, good: str, bad: str, *, hard: bool = True) -> None:
        out.append(("ok", name, good) if ok else ("MISSING" if hard else "note", name, bad))

    def network_row(name: str, raw: str, cur: str | None, want: str, required: bool) -> None:
        if cur == want and (raw or not required):
            out.append(("ok", name, f"{raw or '(unset)'} = {pr.network_label(want)}"))
        elif not raw:
            out.append(("MISSING", name, f"set {name}={want}"))
        else:
            out.append(("WRONG", name, f"{raw!r} is not {pr.network_label(want)}"))

    def key_row(name: str, key: str, src: str, want: str | None, required: bool) -> None:
        if not key:
            out.append(("MISSING" if required else "note", name, f"set {name} to the wallet's UFVK"))
            return
        try:
            vk = classify_viewing_key(key)
        except AddressError as e:
            out.append(("WRONG", name, f"{src}: {e}"))
            return
        if want and vk.network != want:
            out.append(("WRONG", name, f"{src} is a {pr.network_label(vk.network)} key; set {name} "
                                       f"to the {pr.network_label(want)} UFVK"))
        elif vk.kind != "ufvk":
            out.append(("WRONG", name, f"{src} is a {vk.kind}; give the Unified Full Viewing Key"))
        else:
            out.append(("ok", name, f"{src}: {pr.network_label(vk.network)} UFVK, {len(key)} characters"))

    def birthday_row(name: str) -> None:
        bday = env.get(name, "").strip()
        if not bday.isdigit():
            out.append(("MISSING", name, "the mainnet height the new wallet was made at "
                                         "(infra/fund.birthday.txt is the testnet one)"))
        elif int(bday) < NU5_MAINNET:
            out.append(("WRONG", name, f"{bday} is below Orchard activation ({NU5_MAINNET})"))
        else:
            out.append(("ok", name, bday))

    def net_or_none(fn) -> str | None:
        try:
            return fn(env)
        except pr.NetworkError:
            return None

    # two chains (PAYMENT_ZECD_URL): payments on ``network``, the fund the reports describe on ZCASH_NETWORK
    split = bool(env.get("PAYMENT_ZECD_URL", "").strip())
    raw, praw = env.get(pr.NETWORK_ENV, "").strip(), env.get(pr.PAYMENT_NETWORK_ENV, "").strip()
    data_net = net_or_none(pr.service_network)
    if split:
        network_row(pr.PAYMENT_NETWORK_ENV, praw, net_or_none(pr.payment_network), network, True)
        if data_net is None:
            out.append(("WRONG", pr.NETWORK_ENV, f"{raw!r} is not a network"))
        else:
            out.append(("note", pr.NETWORK_ENV, f"{pr.network_label(data_net)}: the fund the reports describe "
                                                f"(ZECD_URL); payments are {pr.coin_name(network)} on "
                                                f"{pr.network_label(network)} (PAYMENT_ZECD_URL)"))
        ppw = env.get("PAYMENT_ZECD_RPC_PASSWORD") or file_env.get("PAYMENT_ZECD_RPC_PASSWORD")
        out.append(("ok", "PAYMENT_ZECD_URL", f"set: the {pr.network_label(network)} payment wallet's RPC"))
        add(bool(ppw), "PAYMENT_ZECD_RPC_PASSWORD", "set (not shown)",
            "set it in the environment or the git-ignored infra env file")
        key_row("PAYMENT_VIEWING_KEY", env.get("PAYMENT_VIEWING_KEY", "").strip(), "PAYMENT_VIEWING_KEY", network, True)
        if main:
            birthday_row("PAYMENT_VIEWING_KEY_BIRTHDAY")
    else:
        network_row(pr.NETWORK_ENV, raw, data_net, network, main)
        if praw and net_or_none(pr.payment_network) != network:
            out.append(("WRONG", pr.PAYMENT_NETWORK_ENV, f"{praw!r} is not {pr.network_label(network)}"))
        elif praw and data_net != network:
            out.append(("MISSING", "PAYMENT_ZECD_URL", f"{pr.PAYMENT_NETWORK_ENV}={praw} differs from "
                                                       f"{pr.NETWORK_ENV}: set the payment wallet's RPC URL"))
        data_net = network
    chain = env.get("CHAIN", "mock").strip().lower() or "mock"
    if main:
        add(chain == "zecd", "CHAIN", "zecd (watch-only wallet)", f"{chain!r}: set CHAIN=zecd (mock is DEMO DATA)")
        add(bool(env.get("ZECD_URL", "").strip()), "ZECD_URL",
            "set: the fund's watch-only wallet's RPC" if split else "set: the mainnet watch-only wallet's RPC",
            "set the RPC URL of the mainnet watch-only wallet (the default port is the testnet watch wallet)")
    else:
        out.append(("note", "CHAIN", f"{chain} ({'DEMO DATA' if chain == 'mock' else 'watch-only wallet'})"))
    pw = env.get("ZECD_RPC_PASSWORD") or file_env.get("ZECD_RPC_PASSWORD")
    add(bool(pw) or chain != "zecd", "ZECD_RPC_PASSWORD", "set (not shown)" if pw else "not needed on the MockChain",
        "set it in the environment or the git-ignored infra env file")

    # the viewing key: the same source the API reads (VIEWING_KEY, else infra/fund.ufvk.txt)
    key, src = env.get("VIEWING_KEY", "").strip(), "VIEWING_KEY"
    if not key:
        try:
            key, src = (infra / "fund.ufvk.txt").read_text(encoding="ascii").strip(), "infra/fund.ufvk.txt"
        except OSError:
            key = ""
    key_row("VIEWING_KEY", key, src, data_net, main)
    if main and not split:
        birthday_row("VIEWING_KEY_BIRTHDAY")

    fund = env.get("FUND_FILE", "").strip()
    if not fund:
        out.append(("MISSING" if main else "note", "FUND_FILE", "the campaigns a report can be bought for"))
    else:
        try:
            doc = json.loads(Path(fund).read_text(encoding="utf-8"))
            camps = doc.get("campaigns") or []
            fixed = [c.get("address") for c in camps if c.get("address", "auto") != "auto"]
            bad = pr.network_problems(data_net or network, addresses=[a for a in fixed if isinstance(a, str)])
            if not camps:
                out.append(("MISSING", "FUND_FILE", f"{fund}: no campaigns"))
            elif bad:
                out.append(("WRONG", "FUND_FILE", f"{fund}: {bad[0]}"))
            else:
                out.append(("ok", "FUND_FILE", f"{fund}: {len(camps)} campaign(s), "
                                               f"{len(camps) - len(fixed)} address(es) from the wallet"))
        except (OSError, ValueError, AttributeError) as e:
            out.append(("WRONG", "FUND_FILE", f"{fund}: {type(e).__name__}"))

    book_env = env.get("PAID_REPORTS_FILE", "").strip()
    path = pr.book_path(env)
    bad = pr.network_problems(network, book=pr.load_book(path))
    if bad:
        out.append(("WRONG", "PAID_REPORTS_FILE", f"{path}: {bad[0]}"))
    elif main and not book_env:
        out.append(("MISSING", "PAID_REPORTS_FILE", "a separate mainnet book, e.g. data/paid_reports.main.json"))
    else:
        out.append(("ok", "PAID_REPORTS_FILE", str(path)))

    backend = env.get("INFERENCE_BACKEND", "").strip().lower()
    add(backend == "overpay", "INFERENCE_BACKEND", "overpay",
        f"{backend or 'none'}: reports are the template text (set INFERENCE_BACKEND=overpay)", hard=main)
    if backend == "overpay":
        add(bool(env.get("OVERPAY_API_KEY", "").strip()), "OVERPAY_API_KEY", "set (not shown)", "not set")
    cap = daily_cap(_num_env(env, "PAID_REPORTS_DAILY_CAP_CENTS"))
    add(cap is not None, "PAID_REPORTS_DAILY_CAP_CENTS", f"{cap:g} US cents a UTC day" if cap else "",
        "no daily AI spend cap (python -m api defaults to 50; serve has none)", hard=main)
    add(env.get("PAID_REPORTS", "").strip().lower() in ("1", "true", "yes", "on"), "PAID_REPORTS",
        "1: python -m api sells reports on the page", "not 1: only python -m tools paidreport serve sells reports",
        hard=False)
    out.append(("note", "price", f"{zec(pr.PRICE_ZAT)} {pr.coin_name(network)} ({pr.PRICE_ZAT} zat) per report"))
    leaked = sorted(k for k, v in env.items() if any(rx.search(str(v)) for _, rx in SECRET_PATTERNS[:2]))
    add(not leaked, "no spending key", "no spending key in the environment",
        f"a spending key is in {', '.join(leaked)}: the server needs the UFVK only")
    if main:
        out.append(("note", "receive-only", "checked at serve start: the wallet must answer "
                                            "private_keys_enabled=false; every send RPC is refused"))
    return out


def _num_env(env: dict[str, str], name: str) -> float | None:
    try:
        return float(env.get(name, "").strip())
    except ValueError:
        return None


def cmd_preflight(a: argparse.Namespace) -> int:
    network = {"mainnet": "main", "testnet": "test"}.get(a.network, a.network)
    rows = preflight(network)
    print(f"paid report preflight for {pr.network_label(network)} (no network calls, secrets not shown)")
    for status, name, detail in rows:
        print(f"  {status:<8} {name:<28} {detail}")
    bad = [n for st, n, _ in rows if st in ("MISSING", "WRONG")]
    if bad:
        print(f"not ready: {len(bad)} to fix ({', '.join(bad)}); docs/MAINNET.md has each step")
        return 1
    print("ready: start python -m tools paidreport serve (it checks the wallet's network and that it is watch-only)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools paidreport", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("quote", help="nonce, memo, price and address to pay")
    q.add_argument("slug", nargs="?")
    q.add_argument("--lang", choices=pr.LANGS, default="en")
    q.add_argument("--address", help="pay to this address (default: a fresh one from the service's wallet)")
    q.add_argument("--proposal", type=proposal_id, help="a pre-vote brief of this proposal (P1) instead of the report")
    q.add_argument("--zcg", action="store_true", help="a review of the public ZCG grants replay instead (no slug)")
    q.add_argument("--expires-in", type=int, default=_expires_in(), metavar="BLOCKS",
                   help="a payment mined more than BLOCKS blocks after the quote is kept and not served "
                        "(default PAID_REPORT_QUOTE_BLOCKS, none)")
    s = sub.add_parser("serve", help="watch the wallet and deliver paid reports")
    s.add_argument("--once", action="store_true", help="one pass, then exit")
    s.add_argument("--interval", type=float, default=20.0)
    s.add_argument("--min-conf", type=int, default=pr.MIN_CONF)
    s.add_argument("--backend", choices=inf.BACKENDS, help="who rewords (default: INFERENCE_BACKEND or none)")
    s.add_argument("--daily-cap-cents", type=float, help="stop ordering for the UTC day once the model charged this "
                                                         "many US cents (default PAID_REPORTS_DAILY_CAP_CENTS, none)")
    sh = sub.add_parser("show", help="one report by nonce")
    sh.add_argument("nonce")
    b = sub.add_parser("books", help="revenue vs AI cost, self-funding yes/no")
    b.add_argument("--usd-per-zec", type=float)
    b.add_argument("--from-overpay", action="store_true", help="also read the Overpay account (GET only)")
    b.add_argument("--book", help="the book file (default PAID_REPORTS_FILE or data/paid_reports.json)")
    b.add_argument("--json", action="store_true", help="print JSON (needs --public)")
    b.add_argument("--public", action="store_true", help="the public accounts of #/books: per order, product and "
                                                         "day; no nonce, campaign, text or order id")
    b.add_argument("--daily-cap-cents", type=float, help="the daily AI cap to state (default PAID_REPORTS_DAILY_CAP_CENTS)")
    b.add_argument("--also", help="a JSON list of public rows recorded elsewhere, added to the export")
    b.add_argument("--record", help="one sentence: where these rows come from")
    p = sub.add_parser("pay", help="send the price from a spending zecd wallet (live run)")
    p.add_argument("--wallet-url", required=True, help="the buyer's zecd RPC, e.g. http://127.0.0.1:18242/")
    p.add_argument("--to", required=True)
    p.add_argument("--memo", required=True)
    p.add_argument("--amount-zat", type=int, default=pr.PRICE_ZAT)
    by = sub.add_parser("buy", help="quote + pay from a spending testnet wallet + wait + show (live run)")
    by.add_argument("slug", nargs="?")
    by.add_argument("--proposal", type=proposal_id, help="a pre-vote brief of this proposal (P1)")
    by.add_argument("--zcg", action="store_true", help="a review of the public ZCG grants replay (no slug)")
    by.add_argument("--lang", choices=pr.LANGS, default="en")
    by.add_argument("--wallet-url", required=True, help="the buyer's spending zecd RPC, e.g. http://127.0.0.1:18242/")
    by.add_argument("--address", help="pay to this address (default: a fresh one from the service's wallet)")
    by.add_argument("--wait", type=float, default=900.0, help="seconds to wait for delivery (default 900)")
    d = sub.add_parser("demo", help="the whole flow on the MockChain (DEMO DATA)")
    d.add_argument("slug", nargs="?", default="auyl-mektep")
    d.add_argument("--proposal", type=proposal_id, help="a brief of this proposal (its campaign by default)")
    d.add_argument("--zcg", action="store_true", help="a review of the public ZCG grants replay")
    d.add_argument("--lang", choices=pr.LANGS, default="en")
    d.add_argument("--backend", choices=inf.BACKENDS)
    d.add_argument("--max-spend-cents", type=float, default=DEMO_MAX_SPEND_CENTS, metavar="CENTS",
                   help=f"AI budget of this session in US cents (default {DEMO_MAX_SPEND_CENTS:g}; 0: none); no "
                        "model call once the charges reach it, and each Overpay call holds at most this much")
    pm = sub.add_parser("prompt", help="what a paid report sends to the model (sample, offline, nothing is sent)")
    pm.add_argument("slug", nargs="?", default=AI_SAMPLE_CAMPAIGN)
    pm.add_argument("--lang", choices=pr.LANGS, default="en")
    pm.add_argument("--json", action="store_true", help="all three languages as JSON (the page #/ai reads this)")
    pf = sub.add_parser("preflight", help="is the configuration complete for a network (no network calls)")
    pf.add_argument("--network", choices=("test", "main", "testnet", "mainnet"), default="test")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    return {"quote": cmd_quote, "serve": cmd_serve, "show": cmd_show, "books": cmd_books, "pay": cmd_pay,
            "buy": cmd_buy, "demo": cmd_demo, "preflight": cmd_preflight, "prompt": cmd_prompt}[a.cmd](a)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
