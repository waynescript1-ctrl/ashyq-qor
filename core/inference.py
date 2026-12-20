"""Provider-agnostic rewording of the explainer's template text (docs/AI_HELPER.md).

The code computes every number and verdict (core/explain.py). A model may only
reword that text, and its wording is used only if :func:`guard` passes: the same
numbers, amounts, txids, donor codes and verdict words as the template, nothing
added. Otherwise the template text is kept and the reason is returned with it.

Backends (``INFERENCE_BACKEND`` or ``--backend``):

* ``none``  (default): the template text as is, nothing leaves the machine;
* ``local``: the small local model core/explain.py uses (llama-server or llama_cpp);
* ``http``:  any OpenAI-compatible ``POST {INFERENCE_BASE_URL}/chat/completions``
  with ``INFERENCE_MODEL`` and ``INFERENCE_API_KEY``, read from the environment only;
* ``overpay``: Overpay's AI Inference listing as its public docs describe it
  (``POST /api/v1/orders`` paid from credits with ``authorization_cents`` as the
  per-call cap, then ``GET /api/v1/orders/{id}`` until ``fulfillment_status`` is
  ``delivered``), with ``OVERPAY_API_KEY``, ``OVERPAY_LISTING_ID``, ``OVERPAY_MAX_CENTS``
  (default 5). Called against the live service on 2026-12-19 (3 orders, all delivered); the charge
  is read from the order's ``captured_cents``, a fractional number of cents (see :func:`charge_of`).
  An order rejected with ``rejection.reason_code`` "upstream_unavailable" moves on to the next model of
  ``OVERPAY_MODELS``, each its own order and idempotency key; every rejection is kept with the result.

What leaves the machine with a remote backend: one fixed instruction, the template's own
facts listed with their labels, the guard's reasons on a retry, and the public template text
(campaign title, totals, proposal numbers and titles, verdicts, the verify command). Text that holds a donor code, a vote key or a viewing key
is not sent at all. The key goes only into the Authorization header: it is never
logged, printed, stored or put into an error message.

Every call that reaches a model is counted in ``INFERENCE_DATA_DIR`` (default
``data/``, not tracked by git) so donors can see what the helper costs
(``python -m tools explain --cost``) and vote on paying for it.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import math
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Iterator

from . import explain as ex
from . import fact_guard as fg
from .memo import CROCKFORD
from .models import ZAT_PER_ZEC

log = logging.getLogger("ashyq.inference")

ROOT = Path(__file__).resolve().parent.parent
BACKENDS = ("none", "local", "http", "overpay")
PAID = ("http", "overpay")
USAGE_FILE = "inference_usage.json"

MAX_INPUT_CHARS = 6000      # a template longer than this is not sent anywhere
MAX_OUTPUT_CHARS = 4000     # a longer answer is rejected
MAX_RESPONSE_BYTES = 256 * 1024
MAX_TOKENS = 600
DEFAULT_TIMEOUT = 30.0
MAX_TIMEOUT = 120.0

TXID = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{64}(?![0-9a-fA-F])")
_C = f"[{CROCKFORD}]"
DONOR_CODE = re.compile(rf"(?<![0-9A-Za-z])(?=[0-9A-Z-]*[0-9])(?=[0-9A-Z-]*[A-Z]){_C}{{4}}-?{_C}{{4,5}}(?![0-9A-Za-z])")
VOTE_KEY = re.compile(rf"(?<![0-9A-Za-z])[0-9]{{1,3}}\.{_C}{{16}}(?![0-9A-Za-z])")
VIEWING_KEY = re.compile(r"\b(?:uview|uivk|zxview|zxivk|uviewtest|uivktest)[0-9a-z]{20,}", re.I)


def verdict_words(lang: str) -> list[str]:
    """Words that state a verdict: proposal statuses, "final", the failed-checks warning."""
    words = [s[lang] for s in ex.STATUS.values()]
    words.append(ex.T["final"][lang])
    words.append(ex.T["fail"][lang].split(":")[0])  # "Warning" / "Внимание" / "Назар аударыңыз"
    return sorted(set(words), key=len, reverse=True)


def _found_verdicts(text: str, lang: str) -> set[str]:
    low, out = text.lower(), set()
    for w in verdict_words(lang):  # longest first, so "no quorum" is not also read as a shorter word
        if w.lower() in low:
            out.add(w)
            low = low.replace(w.lower(), " ")
    return out


def tokens(text: str, lang: str) -> dict[str, set[str]]:
    """Txids, donor codes, numbers and verdict words of a text (numbers outside txids and codes)."""
    txids = set(TXID.findall(text))
    rest = TXID.sub(" ", text)
    codes = {c.replace("-", "") for c in DONOR_CODE.findall(rest)}
    rest = DONOR_CODE.sub(" ", rest)
    return {"txids": txids, "donor codes": codes, "numbers": set(ex.NUMBER.findall(rest)),
            "verdict words": _found_verdicts(text, lang)}


def guard(template: str, rewritten: str, lang: str) -> tuple[bool, list[str]]:
    """(ok, reasons): the rewording keeps every fact token of the template and adds none, and
    (core/fact_guard.py) keeps each key number next to its own label, adds no unit, hedge, fraction,
    percentage, claim or hash-like token. Numbers written as words count as digits."""
    if not rewritten.strip():
        return False, ["empty answer"]
    if len(rewritten) > MAX_OUTPUT_CHARS:
        return False, [f"answer longer than {MAX_OUTPUT_CHARS} characters"]
    if lang not in ex.LANGS:
        return False, [f"unknown language {lang}"]
    t_txt = fg.words_to_digits(template, lang)
    r_txt = fg.words_to_digits(rewritten, lang)
    a, b = tokens(t_txt, lang), tokens(r_txt, lang)
    why = []
    for kind in a:
        lost, added = sorted(a[kind] - b[kind]), sorted(b[kind] - a[kind])
        if lost:
            why.append(f"lost {kind} " + ", ".join(lost))
        if added:
            why.append(f"added {kind} " + ", ".join(added))
    strip = lambda s: DONOR_CODE.sub(" ", TXID.sub(" ", s))  # noqa: E731
    why += fg.problems(strip(t_txt), strip(r_txt), lang)
    return not why, why


def outbound_problem(text: str) -> str | None:
    """Why this text must not leave the machine, or None."""
    if len(text) > MAX_INPUT_CHARS:
        return f"text longer than {MAX_INPUT_CHARS} characters"
    if VOTE_KEY.search(text):
        return "text holds a vote key"
    if VIEWING_KEY.search(text):
        return "text holds a viewing key"
    if DONOR_CODE.search(TXID.sub(" ", text)):
        return "text holds a donor code"
    return None


# --- backends ---------------------------------------------------------------------

Call = Callable[[str], "tuple[str, dict[str, Any] | None]"]


@dataclass
class Backend:
    name: str
    call: Call | None  # None: no model, the template is used
    why: str           # where the text goes, or why there is no model
    remote: bool = False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kw: Any) -> None:  # the key must not follow a redirect
        return None


def _timeout(env: dict[str, str]) -> float:
    try:
        t = float(env.get("INFERENCE_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        t = DEFAULT_TIMEOUT
    return min(max(t, 1.0), MAX_TIMEOUT)


def _check_base(base: str) -> str | None:
    u = urllib.parse.urlsplit(base)
    local = u.hostname in ("127.0.0.1", "localhost", "::1")
    if u.scheme != "https" and not (u.scheme == "http" and local):
        return "the base URL must be https:// (plain http only for localhost)"
    return None


def _json_request(opener: urllib.request.OpenerDirector, url: str, key: str, timeout: float,
                  body: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> Any:
    """One JSON request with the key in the Authorization header only; capped response, no redirects."""
    h = {"Authorization": "Bearer " + key, "Accept": "application/json"} | (headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET", headers=h)
    with opener.open(req, timeout=timeout) as r:
        raw = r.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("response too large")
    return json.loads(raw)


def _int_fields(d: Any, names: tuple[str, ...]) -> dict[str, int]:
    if not isinstance(d, dict):
        return {}
    return {k: int(d[k]) for k in names if isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool)
            and d[k] >= 0}


CENT_PLACES = 4  # Overpay amounts are US cents with up to 4 decimals ($0.000001), docs/protocol/money


def cents(v: Any) -> float | None:
    """A ``*_cents`` amount as Overpay sends it (a JSON number, fractional below a cent, e.g. 0.4761),
    parsed as a decimal and kept to 4 places; None if it is not a finite non-negative number.
    Never ``int()``: that turned every real inference charge (well under a cent) into 0."""
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None
    if not d.is_finite() or d < 0:
        return None
    return float(round(d, CENT_PLACES))


def add_cents(a: Any, b: Any) -> float:
    """a + b in cents, exact to 4 places (no binary float drift in the counter)."""
    return float(round(Decimal(str(cents(a) or 0)) + Decimal(str(cents(b) or 0)), CENT_PLACES))


def _http_backend(env: dict[str, str]) -> Backend:
    base = env.get("INFERENCE_BASE_URL", "").strip().rstrip("/")
    model = env.get("INFERENCE_MODEL", "").strip()
    key = env.get("INFERENCE_API_KEY", "").strip()
    missing = [n for n, v in (("INFERENCE_BASE_URL", base), ("INFERENCE_MODEL", model), ("INFERENCE_API_KEY", key))
               if not v]
    if missing:
        return Backend("http", None, "http backend not configured: set " + ", ".join(missing))
    if (bad := _check_base(base)):
        return Backend("http", None, "INFERENCE_BASE_URL: " + bad)
    timeout = _timeout(env)
    opener = urllib.request.build_opener(_NoRedirect)
    u = urllib.parse.urlsplit(base)

    def call(prompt: str) -> tuple[str, dict[str, int] | None]:
        d = _json_request(opener, base + "/chat/completions", key, timeout,
                          {"model": model, "messages": [{"role": "user", "content": prompt}],
                           "temperature": 0, "max_tokens": MAX_TOKENS})
        text = d["choices"][0]["message"]["content"]
        if not isinstance(text, str):
            raise ValueError("no text in the response")
        return text, _int_fields(d.get("usage"), ("prompt_tokens", "completion_tokens")) or None

    return Backend("http", call, f"OpenAI-compatible endpoint at {u.scheme}://{u.hostname}", remote=True)


OVERPAY_BASE = "https://overpay.com"
OVERPAY_LISTING = "7d695e95-6c9c-5a26-a685-57fec7f8bfad"  # "AI Inference" in Overpay's docs (docs/services/inference)
OVERPAY_MODEL = "openai/gpt-5-mini"
# Tried in this order when Overpay rejects an order with reason_code "upstream_unavailable" (the model's
# provider could not serve it, nothing was charged): five providers, each a model of the listing
# (GET /api/v1/listings/{id}, 2026-12-20) whose min_authorization_cents fits the 5-cent cap (2, 5, 2, 1, 2).
# Aliases such as "~google/gemini-flash-latest" need 6 cents and "anthropic/claude-haiku-latest" is not a
# listing name without "~". OVERPAY_MODELS (comma-separated) replaces the list; OVERPAY_MODEL puts one first.
OVERPAY_MODELS = ("openai/gpt-5-mini", "anthropic/claude-haiku-4.5", "deepseek/deepseek-chat",
                  "meta-llama/llama-3.3-70b-instruct", "mistralai/mistral-large-2512")
OVERPAY_FALLBACK_CODES = ("upstream_unavailable",)  # a rejection that the next model may not have
OVERPAY_FAILED = ("failed", "cancelled", "rejected")
OVERPAY_MAX_CENTS = 5  # authorization_cents per call: the cap one call may hold
MODEL_RE = re.compile(r"~?[a-z0-9][a-z0-9._-]{0,40}/[a-z0-9][a-z0-9._:-]{0,60}")


def overpay_models(env: dict[str, str]) -> list[str]:
    """The models to try, in order: OVERPAY_MODELS, else OVERPAY_MODEL then the default chain."""
    raw = env.get("OVERPAY_MODELS", "").strip()
    first = env.get("OVERPAY_MODEL", "").strip()
    names = [m.strip() for m in raw.split(",")] if raw else [first, *OVERPAY_MODELS]
    out: list[str] = []
    for m in names:
        if m and MODEL_RE.fullmatch(m) and m not in out:
            out.append(m)
    return out or [OVERPAY_MODEL]


# --- paid once: the same paid order always maps to the same Overpay idempotency key -------------
#
# A random key per POST meant that a connection dropped after Overpay accepted the order (or a service
# restarted before the book was saved) ordered and paid a second time on the next try. The key is now
# derived from the payment the order is for: the network, the first txid that paid it, its nonce and
# which call of the fact-guard loop it is ("first", or "retry1" for the deliberate second call after a
# refusal). The same key with the same body returns the order Overpay already made (standard
# Idempotency-Key semantics), so a resend is never a second charge. Overpay's order API as this code
# uses it has no client reference field and no lookup by key, so the key itself is the safeguard; it is
# recorded in the book with each call (it is not secret: a one-way hash of public-to-the-buyer values).

_PAID_ORDER: ContextVar["tuple[str, str, str] | None"] = ContextVar("paid_order", default=None)
_ATTEMPT: ContextVar[str] = ContextVar("attempt_kind", default="first")
OVERPAY_RESENDS = 2  # resends of one POST after a transport failure, always with the same key


def idempotency_key(network: str, txid: str, nonce: str, attempt_kind: str = "first") -> str:
    """sha256("ashyq-qor|network|txid|nonce|attempt_kind"), the first 16 bytes shaped as a UUID
    (version 8, custom) like the random key it replaces. Deterministic: one paid call, one key."""
    d = hashlib.sha256("|".join(("ashyq-qor", network, txid, nonce, attempt_kind)).encode()).digest()[:16]
    n = int.from_bytes(d, "big")
    n = (n & ~(0xF << 76)) | (0x8 << 76)  # version 8
    n = (n & ~(0x3 << 62)) | (0x2 << 62)  # RFC 4122 variant
    return str(uuid.UUID(int=n))


@contextmanager
def paid_order(network: str, txid: str, nonce: str) -> Iterator[None]:
    """Every model call inside is for this paid order: its idempotency keys derive from it."""
    token = _PAID_ORDER.set((network or "", txid or "", nonce or ""))
    try:
        yield
    finally:
        _PAID_ORDER.reset(token)


def current_key(model: str | None = None) -> str | None:
    """The idempotency key of the call about to be made, None outside :func:`paid_order`. Each model of
    the fallback chain is its own order with its own key ("first@anthropic/claude-haiku-latest"); the
    first model of the default chain keeps the plain key every earlier order of that model used."""
    ref = _PAID_ORDER.get()
    if not ref:
        return None
    kind = _ATTEMPT.get() if model in (None, OVERPAY_MODEL) else f"{_ATTEMPT.get()}@{model}"
    return idempotency_key(*ref, kind)


def _transient(e: BaseException) -> bool:
    """A failure where the order may or may not exist: no answer, a cut connection, a 5xx."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code >= 500
    return isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException))


class ProviderError(Exception):
    """A provider's own failure code (never its message text, which may echo a request).
    ``rejections``: each Overpay order rejected on the way (model, reason code, order id, key, cents)."""

    def __init__(self, msg: str, rejections: list[dict[str, Any]] | None = None):
        super().__init__(msg)
        self.rejections = list(rejections or [])


class _Rejected(Exception):
    """One Overpay order refused (``rejection`` set, or a failed status): ``row`` is what the book keeps."""

    def __init__(self, row: dict[str, Any], why: str = ""):
        super().__init__(row.get("reason_code"))
        self.row, self.why = row, why or f"order rejected: {row.get('reason_code')}"


def _reason_code(order: Any) -> str | None:
    """The order's ``rejection.reason_code`` (letters, digits, underscores only), or None."""
    rej = order.get("rejection") if isinstance(order, dict) else None
    if not isinstance(rej, dict) or not rej.get("reason_code"):
        return None
    return re.sub(r"[^a-z0-9_]", "", str(rej["reason_code"]).lower())[:40] or "unknown"


def charge_of(order: Any, delivery: Any = None) -> float | None:
    """Cents an Overpay order actually cost, from the fields its order object reports
    (docs/reference/objects): ``captured_cents``, else the delivery's ``charged_cents``
    (docs/services/inference), else ``settled_amount_cents``; the first that is above zero, since a
    field not filled in yet reads 0 or null. Checked on a live order: captured 0.4761 = settled
    0.4761 = charged 0.4761 of authorized 5, released 4.5239. None if no field is given."""
    found = [c for src, k in ((order, "captured_cents"), (delivery, "charged_cents"), (order, "settled_amount_cents"))
             if isinstance(src, dict) and (c := cents(src.get(k))) is not None]
    return next((c for c in found if c > 0), found[0] if found else None)


def _overpay_backend(env: dict[str, str]) -> Backend:
    key = env.get("OVERPAY_API_KEY", "").strip()
    if not key:
        return Backend("overpay", None, "overpay backend not configured: set OVERPAY_API_KEY")
    base = (env.get("OVERPAY_BASE_URL") or OVERPAY_BASE).strip().rstrip("/")
    if (bad := _check_base(base)):
        return Backend("overpay", None, "OVERPAY_BASE_URL: " + bad)
    models = overpay_models(env)
    model = models[0]
    listing = (env.get("OVERPAY_LISTING_ID") or OVERPAY_LISTING).strip()
    cap = _int_fields({"c": _num(env.get("OVERPAY_MAX_CENTS", OVERPAY_MAX_CENTS))}, ("c",)).get("c", OVERPAY_MAX_CENTS)
    timeout = _timeout(env)
    try:
        poll = min(max(float(env.get("OVERPAY_POLL_SECONDS", "1")), 0.05), 10.0)
    except ValueError:
        poll = 1.0
    opener = urllib.request.build_opener(_NoRedirect)
    api = base + "/api/v1/orders"

    def call(prompt: str) -> tuple[str, dict[str, Any] | None]:
        """One reworded text. If Overpay rejects the order with ``upstream_unavailable`` (the provider of
        that model could not serve it; nothing is charged), the next model of the chain gets its own
        order and key; the first delivered one is used. Every rejection is returned with the result,
        or with the ProviderError when every model was rejected."""
        deadline = time.monotonic() + timeout
        rejections: list[dict[str, Any]] = []
        for m in models:
            if rejections and deadline - time.monotonic() <= 0:
                break
            try:
                text, usage = _one(prompt, m, deadline)
            except _Rejected as r:
                rejections.append(r.row)
                if r.row["reason_code"] not in OVERPAY_FALLBACK_CODES:
                    raise ProviderError(r.why, rejections) from None
                log.info("overpay: %s rejected (%s), next model", m, r.row["reason_code"])
                continue
            except ProviderError as e:
                e.rejections = rejections + e.rejections
                raise
            except Exception as e:  # noqa: BLE001 - a transport error after rejections keeps them on record
                if rejections:
                    raise ProviderError(type(e).__name__ + f" after {len(rejections)} rejected", rejections) from None
                raise
            return text, usage | {"model": m, "rejections": rejections}
        spent = 0.0
        for r in rejections:
            spent = add_cents(spent, r.get("charged_cents"))
        codes = sorted({r["reason_code"] for r in rejections})
        raise ProviderError(f"Overpay rejected: {', '.join(codes) or 'no model tried'} on {len(rejections)} "
                            f"models, {spent:g} cents charged", rejections)

    def _one(prompt: str, model: str, deadline: float) -> tuple[str, dict[str, Any]]:
        body: dict[str, Any] = {"listing_id": listing, "pay": "merchant_credits",
                                "buyer_note": json.dumps({"model": model, "prompt": prompt}),
                                "authorization_cents": cap}  # the most one call may hold; the unused part is refunded
        idem = current_key(model) or str(uuid.uuid4())  # outside a paid order: random, but one per call
        for resend in range(OVERPAY_RESENDS + 1):
            try:
                order = _json_request(opener, api, key, max(deadline - time.monotonic(), 1.0), body,
                                      {"Idempotency-Key": idem})["data"]
                break
            except Exception as e:  # noqa: BLE001 - only a transport failure is resent, with the same key
                if not _transient(e) or resend == OVERPAY_RESENDS or deadline - time.monotonic() <= 0:
                    raise
                log.info("overpay order: %s, resent with the same idempotency key", type(e).__name__)
                time.sleep(min(poll, max(deadline - time.monotonic(), 0)))
        oid = str(order["id"])
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", oid):
            raise ValueError("odd order id")
        while order.get("fulfillment_status") != "delivered" or order.get("delivered_content") is None:
            code = _reason_code(order)
            if code or order.get("fulfillment_status") in OVERPAY_FAILED:
                charged = charge_of(order)
                status = re.sub(r"[^a-z0-9_]", "", str(order.get("fulfillment_status")))[:40]
                raise _Rejected({"model": model, "reason_code": code or status, "order_id": oid,
                                 "idempotency_key": idem, "charged_cents": charged if charged is not None else 0.0},
                                "" if code else f"order {status}")
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("order not delivered in time")
            time.sleep(min(poll, left))
            try:
                order = _json_request(opener, f"{api}/{oid}", key, max(left, 1.0))["data"]
            except Exception as e:  # noqa: BLE001 - a failed read orders nothing; read again until the deadline
                if not _transient(e):
                    raise
        out = json.loads(order["delivered_content"])
        if out.get("error"):
            code = re.sub(r"[^a-z0-9_]", "", str(out.get("reason_code") or ""))[:40]
            if code in OVERPAY_FALLBACK_CODES:
                charged = charge_of(order, out)
                raise _Rejected({"model": model, "reason_code": code, "order_id": oid, "idempotency_key": idem,
                                 "charged_cents": charged if charged is not None else 0.0})
            raise ProviderError("delivery error " + code)
        text = out.get("description")
        if not isinstance(text, str):
            raise ValueError("no text in the delivery")
        usage = _int_fields(out.get("usage"), ("prompt_tokens", "completion_tokens", "input_tokens", "output_tokens"))
        usage = {"prompt_tokens": usage.get("prompt_tokens", usage.get("input_tokens", 0)),
                 "completion_tokens": usage.get("completion_tokens", usage.get("output_tokens", 0))} if usage else {}
        # What the call cost: the order's captured_cents (what Overpay kept of the hold; the rest is
        # released_cents), else settled_amount_cents, else the delivery's own charged_cents. All three
        # are fractional cents (0.4761 on a live call), see charge_of().
        charged = charge_of(order, out)
        authorized = cents(order.get("authorized_cents"))
        return text, usage | {"charged_cents": charged if charged is not None else 0,
                              "authorized_cents": authorized if authorized is not None else cap,
                              "order_id": oid, "idempotency_key": idem}

    which = model if len(models) == 1 else f"{model} first, {len(models) - 1} fallback models"
    return Backend("overpay", call, f"Overpay AI Inference ({which}) at {urllib.parse.urlsplit(base).hostname}",
                   remote=True)


def overpay_statement(env: dict[str, str] | None = None, *, month: str | None = None,
                      max_pages: int = 20) -> dict[str, Any]:
    """What the Overpay account itself says, read-only (GET only, nothing is ordered or paid):
    the orders of the key (``GET /api/v1/orders``, paged by ``next_cursor``) with their authorized,
    captured and released cents, and the core credits balance (``GET /api/v1/merchant_credits``).
    ``month`` (YYYY-MM) keeps only orders created in it. Raises on a transport error; the key goes
    only into the Authorization header."""
    env = dict(os.environ) if env is None else env
    key = env.get("OVERPAY_API_KEY", "").strip()
    if not key:
        raise ValueError("OVERPAY_API_KEY is not set")
    base = (env.get("OVERPAY_BASE_URL") or OVERPAY_BASE).strip().rstrip("/")
    if (bad := _check_base(base)):
        raise ValueError("OVERPAY_BASE_URL: " + bad)
    opener, timeout = urllib.request.build_opener(_NoRedirect), _timeout(env)
    out: dict[str, Any] = {"orders": 0, "authorized_cents": 0.0, "captured_cents": 0.0, "released_cents": 0.0,
                           "core_balance_cents": None, "order_ids": []}
    cursor: str | None = None
    for _ in range(max_pages):
        q = "?" + urllib.parse.urlencode({"cursor": cursor}) if cursor else ""
        page = _json_request(opener, f"{base}/api/v1/orders{q}", key, timeout)
        for o in page.get("data") or []:
            if not isinstance(o, dict) or (month and not str(o.get("created_at", "")).startswith(month)):
                continue
            out["orders"] += 1
            out["order_ids"].append(str(o.get("id")))
            out["captured_cents"] = add_cents(out["captured_cents"], charge_of(o))
            for k in ("authorized_cents", "released_cents"):
                out[k] = add_cents(out[k], o.get(k))
        cursor = page.get("next_cursor")
        if not cursor:
            break
    credits = _json_request(opener, f"{base}/api/v1/merchant_credits", key, timeout).get("data") or []
    core = [c for c in credits if isinstance(c, dict) and c.get("core")]
    if core:
        out["core_balance_cents"] = cents(core[0].get("balance_cents"))
    return out


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def get_backend(name: str | None = None, env: dict[str, str] | None = None) -> Backend:
    env = dict(os.environ) if env is None else env
    name = (name or env.get("INFERENCE_BACKEND") or "none").strip().lower()
    if name not in BACKENDS:
        raise ValueError(f"backend must be one of {BACKENDS}")
    if name == "none":
        return Backend("none", None, "no model: template text")
    if name == "local":
        runtime, why = ex.find_runtime(env)
        if runtime is None:
            return Backend("local", None, why)
        return Backend("local", lambda p: (runtime(p), None), why)
    return _http_backend(env) if name == "http" else _overpay_backend(env)


# --- usage counter -----------------------------------------------------------------


def data_dir(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    return Path(env.get("INFERENCE_DATA_DIR") or ROOT / "data")


def month_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def load_usage(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("months"), dict) else {"months": {}}
    except (OSError, ValueError):
        return {"months": {}}


def record(path: Path, backend: str, outcome: str, prompt: str, answer: str,
           usage: dict[str, int] | None, month: str | None = None) -> None:
    """Count one model call. Only counts and sizes are stored, never the text."""
    d = load_usage(path)
    m = d["months"].setdefault(month or month_now(), {}).setdefault(
        backend, {"calls": 0, "accepted": 0, "rejected": 0, "failed": 0, "tokens": 0, "estimated_tokens": 0,
                  "charged_cents": 0, "authorized_cents": 0})
    m["calls"] += 1
    m[outcome] = m.get(outcome, 0) + 1
    for k in ("charged_cents", "authorized_cents"):  # what a call was allowed to hold vs what it cost (fractional cents)
        m[k] = add_cents(m.get(k, 0), (usage or {}).get(k, 0))
    rej = (usage or {}).get("rejections") or []
    if rej:  # orders the provider refused on the way (another model was tried); their cents, usually 0
        m["provider_rejected"] = m.get("provider_rejected", 0) + len(rej)
        for r in rej:
            m["charged_cents"] = add_cents(m["charged_cents"], r.get("charged_cents"))
    if (usage or {}).get("model"):
        by = m.setdefault("models", {})
        by[usage["model"]] = by.get(usage["model"], 0) + 1
    if usage and (usage.get("prompt_tokens") or usage.get("completion_tokens")):
        m["tokens"] += usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
    else:  # the provider gave no count: about 4 characters per token
        n = math.ceil((len(prompt) + len(answer)) / 4)
        m["tokens"] += n
        m["estimated_tokens"] += n
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".usage-")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, sort_keys=True)
        os.replace(tmp, path)
    except OSError as e:  # counting must never break the explainer
        log.warning("inference usage not saved: %s", type(e).__name__)


# --- prompt: the facts the answer must keep, listed with their labels ----------------

PROMPT = {  # short on purpose; the first blank line of a prompt is the one before the text
    "en": "Rewrite this text in simpler English for a non-technical donor. Do not add any number, fact or opinion. "
          "Keep every item of this list exactly as written (same digits, same decimal point or comma, same unit), "
          "next to the same word:\n{facts}\n{retry}Text:\n\n{text}",
    "ru": "Перескажи этот текст проще, для донора без технических знаний, на русском. Не добавляй чисел, фактов и "
          "оценок. Каждый пункт списка оставь точно как написано (те же цифры, та же запятая, та же единица), "
          "рядом с тем же словом:\n{facts}\n{retry}Текст:\n\n{text}",
    "kk": "Осы мәтінді техникадан алыс донорға түсінікті етіп, қазақ тілінде қарапайым айтып бер. Жаңа сан, дерек "
          "немесе баға қоспа. Тізімдегі әр тармақты дәл солай қалдыр (сол цифрлар, сол үтір, сол бірлік), сол "
          "сөздің қасында:\n{facts}\n{retry}Мәтін:\n\n{text}",
}
RETRY = {
    "en": "Your previous answer was refused: {why}. Write it again and keep every item of the list.\n",
    "ru": "Предыдущий ответ отклонён: {why}. Перепиши заново и сохрани каждый пункт списка.\n",
    "kk": "Алдыңғы жауап қабылданбады: {why}. Қайта жаз, тізімнің әр тармағын сақта.\n",
}
FACT_LABEL = {"raised": "raised", "donations": "donations", "spent": "spent", "balance": "balance",
              "height": "block height", "yes": "yes", "no": "no"}
MAX_ATTEMPTS = 2  # the first answer, and one retry with the guard's reasons if the guard refused it


def required_facts(text: str, lang: str) -> list[str]:
    """The facts the guard will look for, in the order of the text: each number with its unit and the
    labels the fact guard ties it to ("4762020 (block height)"), then the verdict words and txids."""
    t = fg.words_to_digits(text, lang)
    rest = DONOR_CODE.sub(" ", TXID.sub(" ", t))
    labels: dict[str, list[str]] = {}
    for k, nums in fg.label_numbers(rest, lang).items():
        for n in nums:
            if FACT_LABEL[k] not in labels.setdefault(n, []):
                labels[n].append(FACT_LABEL[k])
    units: dict[str, str] = {}  # the unit as the text writes it (ZEC, TAZ, zat)
    for m in fg.NUM_UNIT.finditer(rest):
        units.setdefault(m.group(1), m.group(0)[len(m.group(1)):].strip())
    out, seen = [], set()
    for n in ex.NUMBER.findall(DONOR_CODE.sub(" ", TXID.sub(" ", text))):  # digits as written; words stay words
        if n in seen:
            continue
        seen.add(n)
        unit = f" {units[n]}" if n in units else ""
        out.append(f"- {n}{unit}" + (f" ({', '.join(labels[n])})" if labels.get(n) else ""))
    out += [f"- «{w}»" for w in sorted(_found_verdicts(t, lang))]
    out += [f"- {x}" for x in sorted(set(TXID.findall(t)))]
    return out


def retry_why(reasons: list[str]) -> str:
    """The guard's reasons as plain instructions for the second try ("you dropped 4762020")."""
    said = []
    for r in reasons:
        m = re.match(r"(lost|added) (numbers|txids|donor codes|verdict words) (.+)$", r)
        if m:
            said.append(("you dropped " if m.group(1) == "lost" else "you added, not in the text: ") + m.group(3))
        else:
            said.append("you changed: " + r)
    return "; ".join(said)


def build_prompt(text: str, lang: str, reasons: list[str] | None = None) -> str:
    """The instruction, the required facts with their labels, the guard's reasons on a retry, then the text."""
    facts = "\n".join(required_facts(text, lang)) or "-"
    retry = RETRY[lang].format(why=retry_why(reasons)) if reasons else ""
    return PROMPT[lang].format(facts=facts, retry=retry, text=text)


# --- rephrase ----------------------------------------------------------------------


def _charge(usage: dict[str, Any] | None) -> dict[str, Any]:
    return {k: (usage or {})[k] for k in ("charged_cents", "authorized_cents", "order_id", "idempotency_key",
                                          "model") if k in (usage or {})} | _rejections(usage)


def _rejections(src: Any) -> dict[str, Any]:
    """{"rejections": [...]} for the book when a provider refused orders on the way, else {}."""
    rows = (src.get("rejections") if isinstance(src, dict) else getattr(src, "rejections", None)) or []
    return {"rejections": [dict(r) for r in rows]} if rows else {}


def _served(usage: dict[str, Any] | None) -> str:
    """", model anthropic/claude-haiku-latest after 1 rejected (upstream_unavailable, 0 cents)" or ""."""
    u = usage or {}
    if not u.get("model"):
        return ""
    rej = u.get("rejections") or []
    if not rej:
        return f", model {u['model']}"
    spent = 0.0
    for r in rej:
        spent = add_cents(spent, r.get("charged_cents"))
    codes = ", ".join(sorted({str(r.get("reason_code")) for r in rej}))
    return f", model {u['model']} after {len(rej)} rejected ({codes}, {spent:g} cents)"


def rephrase_result(text: str, lang: str, backend: Backend | None = None, *,
                    env: dict[str, str] | None = None, usage_file: Path | None = None,
                    may_retry: Callable[[float], bool] | None = None,
                    max_attempts: int = MAX_ATTEMPTS) -> dict[str, Any]:
    """{"text", "source": "model"|"model_retry"|"template", "backend", "note", "guard_reasons", "attempts",
    "charge"}.

    If the guard refuses the first answer, the model is asked once more with the guard's reasons
    appended; the second answer goes through the same guard, else the template is kept. Every call is
    counted and paid for: ``charge`` sums the cents of all attempts, ``attempts`` lists each one.
    ``may_retry(cents spent so far)`` (e.g. a daily cap) can refuse the second call."""
    if lang not in ex.LANGS:
        raise ValueError(f"lang must be one of {ex.LANGS}")
    env = dict(os.environ) if env is None else env
    b = backend or get_backend(None, env)
    res: dict[str, Any] = {"text": text, "source": "template", "backend": b.name, "guard_reasons": [],
                           "attempts": []}
    if b.call is None:
        return res | {"note": b.why}
    problem = outbound_problem(text) if b.remote else (
        f"text longer than {MAX_INPUT_CHARS} characters" if len(text) > MAX_INPUT_CHARS else None)
    if problem:
        return res | {"note": f"not sent ({problem}): template text"}
    usage_path = usage_file or data_dir(env) / USAGE_FILE
    attempts: list[dict[str, Any]] = res["attempts"]
    reasons: list[str] = []
    note = ""
    for n in range(max(1, max_attempts)):
        if n:
            spent = sum(cents(a.get("charged_cents")) or 0 for a in attempts)
            if may_retry is not None and not may_retry(spent):
                note = "; no retry (daily AI spend cap)"
                break
        prompt = build_prompt(text, lang, reasons if n else None)
        if b.remote and n and outbound_problem(prompt.replace(text, " ")):
            note = "; no retry (the reasons hold a token that must not leave the machine)"
            break
        kind_token = _ATTEMPT.set(f"retry{n}" if n else "first")  # the fact-guard retry is its own order
        key = current_key()
        try:
            raw, usage = b.call(prompt)
        except Exception as e:  # noqa: BLE001 - a model failure never breaks the explainer; no message text (it may echo a header)
            kind = (f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError)
                    else f"ProviderError: {e}" if isinstance(e, ProviderError) else type(e).__name__)
            log.info("inference %s failed: %s", b.name, kind)
            record(usage_path, b.name, "failed", prompt, "", _rejections(e) or None)
            attempts.append({"guard": "failed", "reasons": [kind]} | ({"idempotency_key": key} if key else {})
                            | _rejections(e))
            if getattr(e, "rejections", None):
                res["charge"] = _total_charge(attempts)  # the rejected orders, at what they cost (0 so far)
            if not n:
                return res | {"note": f"model failed ({kind}): template text"}
            note = f"; the retry failed ({kind})"
            break
        finally:
            _ATTEMPT.reset(kind_token)
        out = ex._strip_think(raw)
        ok, why = guard(text, out, lang)
        record(usage_path, b.name, "accepted" if ok else "rejected", prompt, raw, usage)
        attempts.append(_charge(usage) | {"guard": "passed" if ok else "rejected", "reasons": why})
        res["charge"] = _total_charge(attempts)  # a rejected answer is paid for too
        if ok:
            res["text"], res["source"] = out, "model_retry" if n else "model"
            first = f" on the second try, after the guard refused the first ({'; '.join(reasons)})" if n else ""
            return res | {"note": f"reworded by {b.why}{_served(usage)}{first}; every number, txid, donor code and verdict "
                                  "checked against the template"}
        reasons = why
        res["guard_reasons"] = res["guard_reasons"] + why
    tries = sum(a["guard"] == "rejected" for a in attempts)
    return res | {"note": f"model output rejected by the guard ({'; '.join(reasons)})"
                          + (f" on {tries} tries" if tries > 1 else "") + note + ": template text"}


def _total_charge(attempts: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for a in attempts:
        for k in ("charged_cents", "authorized_cents"):
            if k in a:
                out[k] = add_cents(out.get(k, 0), a[k])
        for r in a.get("rejections") or []:  # an order rejected on the way: what it cost (0 when nothing was charged)
            out["charged_cents"] = add_cents(out.get("charged_cents", 0), r.get("charged_cents"))
        if "order_id" in a:
            out["order_id"] = a["order_id"] if "order_id" not in out else f"{out['order_id']},{a['order_id']}"
    return out


def rephrase(text: str, lang: str, backend: Backend | None = None, **kw: Any) -> str:
    """The reworded text if the guard passes, else the template text."""
    return rephrase_result(text, lang, backend, **kw)["text"]


# --- cost of the helper's inference, for a donor vote -------------------------------


def cost_report(usage: dict[str, Any], month: str, *, zec_per_1k_tokens: float | None,
                fund_balance_zat: int | None, usd_per_zec: float | None = None) -> dict[str, Any]:
    """Calls and tokens of one month, the cost of the paid backends (http, overpay), its share of the fund.

    Cost: what Overpay reports it charged (``charged_cents``) at ``usd_per_zec``, plus the tokens of
    providers that report no charge at ``zec_per_1k_tokens``. Unknown if a needed price is not given."""
    m = usage.get("months", {}).get(month, {})
    paid = [m[b] for b in PAID if b in m]
    calls, toks = sum(x.get("calls", 0) for x in paid), sum(x.get("tokens", 0) for x in paid)
    charged = authorized = 0.0
    for x in paid:
        charged, authorized = add_cents(charged, x.get("charged_cents")), add_cents(authorized, x.get("authorized_cents"))
    priced_by_tokens = sum(x.get("tokens", 0) for x in paid if not x.get("charged_cents"))
    out: dict[str, Any] = {"month": month, "backends": m, "paid_calls": calls, "paid_tokens": toks,
                           "estimated_tokens": sum(x.get("estimated_tokens", 0) for x in paid),
                           "charged_cents": charged, "authorized_cents": authorized, "cost_zat": None,
                           "share_of_fund": None}
    zat = 0.0
    if charged:
        if not usd_per_zec:
            return out
        zat += charged / 100 / usd_per_zec * ZAT_PER_ZEC
    if priced_by_tokens:
        if zec_per_1k_tokens is None:
            return out
        zat += priced_by_tokens / 1000 * zec_per_1k_tokens * ZAT_PER_ZEC
    out["cost_zat"] = math.ceil(zat)
    if fund_balance_zat:
        out["share_of_fund"] = out["cost_zat"] / fund_balance_zat
    return out


DRAFT_FILE = ROOT / "knowledge" / "inference_proposal.json"
PLACEHOLDER = "PLACEHOLDER"


def load_draft(path: Path = DRAFT_FILE) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def draft_ready(draft: dict[str, Any]) -> bool:
    """False while the recipient is still the placeholder (no provider address yet)."""
    return PLACEHOLDER not in str(draft.get("recipient", ""))
