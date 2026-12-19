"""The stable public surface of Ashyq Qor: import from here, not from the modules behind it.

    from core.api_public import parse_memo, donation_memo, payment_uri, evaluate, verify, newfund

Everything listed in ``__all__`` keeps its name, its arguments and the meaning of its result for the
whole ``1.x`` line of ``API_VERSION``. Modules behind it (``core.memo``, ``core.governance``,
``core.audit``, ``tools.newfund``) may move or grow; a name here is changed only with a new major
``API_VERSION`` and a note in docs/ARCHITECTURE.md ("Stable interfaces"). Tests that import only this
module: tests/test_public_api.py.

Four groups, all pure Python (standard library only, no network, no keys):

* **memos** (spec: docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md): ``parse_memo`` never raises; the builders raise
  ``MemoError`` on a bad field and always produce a memo of at most 512 UTF-8 bytes;
* **links**: ZIP 321 ``payment_uri`` / ``parse_uri`` that carry the memo (base64url, no padding);
* **governance**: ``evaluate`` recounts every proposal from the rows a viewing key shows, ``proposal_digest``
  is the hash a fund pins on chain (``anchor_memo``);
* **audit and setup**: ``verify`` recomputes totals and tallies and checks the invariants, ``newfund`` makes a
  fund's configuration files in memory.

Amounts are integers in zatoshi (1 ZEC = 100 000 000). A "row" is a ``LedgerTx``: what a watch-only
wallet lists for the fund (txid, direction ``in``/``out``, amount, memo, block height); campaign, donor
code and kind are derived from the memo here, so a caller can leave them empty.
"""

from __future__ import annotations

from typing import Any, Iterable

from . import audit as _audit
from .address import AddressError, classify as classify_address, classify_viewing_key, is_valid as is_valid_address
from .chain import ChainAdapter
from .governance import (
    FINALITY_DEPTH,
    VOTE_AMOUNT_ZAT,
    Tally,
    VoteRule,
    Zip1016Rule,
    load_proposal,
    proposal_digest,
    tally_all,
)
from .memo import (
    MEMO_MAX_BYTES,
    PREFIX as MEMO_PREFIX,
    MemoError,
    ParsedMemo,
    anchor_memo,
    donation_memo,
    generate_donor_code,
    memo_to_text,
    normalize_donor_code,
    parse_memo,
    report_memo,
    spend_memo,
    veto_memo,
    vote_memo,
)
from .models import ZAT_PER_ZEC, Campaign, LedgerTx, Proposal
from .votekey import donor_code_for_seed, generate_seed as generate_vote_seed, key_at as vote_key_at
from .votekey import verify as verify_vote_key
from .zip321 import Payment, Zip321Error, parse_uri, payment_uri

API_VERSION = "1.0"
"""Version of this module's surface (semantic: a new major only when a name or a result changes)."""

MEMO_FORMAT = "AQ1"
"""Version tag of the memo format: the first field of every memo. A new incompatible format gets a new
tag (``AQ2``); readers of ``AQ1`` return any other tag as ``kind="foreign"``."""

__all__ = [
    "API_VERSION", "MEMO_FORMAT", "MEMO_PREFIX", "MEMO_MAX_BYTES", "ZAT_PER_ZEC", "FINALITY_DEPTH", "VOTE_AMOUNT_ZAT",
    # types
    "LedgerTx", "Proposal", "Campaign", "ParsedMemo", "Tally", "VoteRule", "Zip1016Rule", "Payment",
    "ChainAdapter", "MemoError", "Zip321Error", "AddressError", "FundError",
    # memos
    "parse_memo", "donation_memo", "spend_memo", "vote_memo", "anchor_memo", "veto_memo", "report_memo",
    "generate_donor_code", "normalize_donor_code",
    # vote keys
    "generate_vote_seed", "vote_key_at", "donor_code_for_seed", "verify_vote_key",
    # links and addresses
    "payment_uri", "parse_uri", "classify_address", "is_valid_address", "classify_viewing_key",
    # governance and audit
    "proposal_digest", "load_proposal", "evaluate", "verify", "row",
    # setup
    "newfund", "newfund_files",
]


class FundError(ValueError):
    """A ``newfund`` answer is invalid (the message names the first problem)."""


def row(txid: str, direction: str, amount_zat: int, memo: str | bytes | None = "", block_height: int | None = None,
        *, pool: str = "") -> LedgerTx:
    """One row as a watch-only wallet shows it; confirmations and campaign are derived later.

    ``memo`` may be the raw 512-byte field (trailing zero bytes are dropped) or text.
    """
    if direction not in ("in", "out"):
        raise ValueError("direction must be 'in' or 'out'")
    if isinstance(amount_zat, bool) or not isinstance(amount_zat, int) or amount_zat < 0:
        raise ValueError("amount_zat must be a non-negative integer (zatoshi)")
    return LedgerTx(txid=str(txid), campaign_slug=None, direction=direction, amount_zat=amount_zat,
                    memo_raw=memo_to_text(memo), donor_code=None, note="", block_height=block_height,
                    confirmations=0, seen_at="", pool=pool)


def _rows_at(rows: Iterable[LedgerTx], slugs: Iterable[str], tip_height: int) -> list[LedgerTx]:
    return _audit.classify_all(_audit.at_height(rows, tip_height), set(slugs))


def evaluate(
    proposals: Iterable[Proposal | dict[str, Any]],
    rows: Iterable[LedgerTx],
    tip_height: int,
    *,
    slugs: Iterable[str] | None = None,
    require_anchor: bool = False,
    zip1016: dict[str, Zip1016Rule] | None = None,
    vote_rules: dict[str, VoteRule] | None = None,
) -> dict[int, dict[str, Any]]:
    """Every proposal's tally at ``tip_height``, as plain dicts keyed by proposal id.

    ``proposals``: ``Proposal`` objects or the dicts of a fund file / ``GET /api/proposals``.
    ``rows``: what the fund's viewing key shows; rows above ``tip_height`` count as pending.
    ``slugs``: the fund's campaigns (default: the proposals' campaigns).
    ``zip1016`` / ``vote_rules``: optional per-campaign rules (review window, absolute quorum, veto;
    self-vote exclusion, weight cap); campaigns without one use the default rules.

    Each result has ``status`` (``open``, ``approved``, ``rejected``, ``no_votes``, ``no_quorum``,
    ``not_anchored``, ``vetoed``), ``yes_zat``/``no_zat``, ``votes`` (each with its own ``status``),
    ``spends`` (each with its ``flag`` if any), ``flags``, ``anchor`` and ``anchor_memo``.
    """
    props = [p if isinstance(p, Proposal) else load_proposal(p) for p in proposals]
    known = set(slugs) if slugs is not None else {p.campaign_slug for p in props}
    res = tally_all(props, _rows_at(rows, known, tip_height), tip_height, require_anchor=require_anchor,
                    rules=zip1016, vote_rules=vote_rules)
    return {pid: res[pid].to_dict() for pid in sorted(res)}


def verify(
    rows: Iterable[LedgerTx],
    slugs: Iterable[str],
    proposals: Iterable[Proposal | dict[str, Any]],
    as_of: int,
    *,
    require_anchor: bool = False,
    published: tuple[dict[str, dict[str, Any]], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Recompute a fund's books from its rows and check them; optionally compare with published numbers.

    ``published``: ``(summaries, proposals)`` as the app serves them (``GET /api/campaigns/<slug>`` per
    campaign, ``GET /api/proposals``); each published number is then checked against the recount.

    Returns ``{"ok", "as_of", "fund", "campaigns", "tallies", "checks"}``; ``checks`` is a list of
    ``{"name", "ok", "detail"}``, ``ok`` is true only when every check passes.
    """
    props = [p if isinstance(p, Proposal) else load_proposal(p) for p in proposals]
    a = _audit.audit(rows, slugs, props, as_of, require_anchor=require_anchor)
    checks = list(a.checks)
    if published is not None:
        checks += _audit.compare_with_api(a, published[0], published[1])

    return {
        "ok": all(ok for _, ok, _ in checks),
        "as_of": a.as_of,
        "fund": a.fund.to_dict(),
        "campaigns": {s: t.to_dict() for s, t in a.campaigns.items()},
        "tallies": a.tallies,
        "checks": [{"name": n, "ok": bool(ok), "detail": d} for n, ok, d in checks],
    }


def newfund_files(*, name: str, slug: str | None = None, langs: str = "kk,ru,en", preset: str = "simple",
                  network: str = "test", address: str = "auto", goal: str | None = None,
                  ufvk: str | None = None, birthday: int | None = None) -> dict[str, str]:
    """A fund's configuration as ``{file name: text}``: ``fund.json``, ``README.md``, ``VIEWING_KEY.md``, and
    ``donate-qr.html`` / ``fund.ufvk.txt`` / ``fund.birthday.txt`` when given. Nothing is written or sent.

    ``preset``: ``simple`` (no voting), ``club`` (members vote, quorum 50%), ``grants`` (a week of voting,
    quorum 20%, milestones, conflict-of-interest disclosure). Never takes a seed or a spending key: a
    viewing key that looks like one is refused. Raises ``FundError``.
    """
    from tools import newfund as nf

    try:
        cfg = nf.make_config(name=name, slug=slug, langs=langs, preset=preset, network=network, address=address,
                             goal=goal, ufvk=ufvk, birthday=birthday)
        return nf.build(cfg)
    except nf.FundError as e:
        raise FundError(str(e)) from None


def newfund(out: str, **answers: Any) -> list[str]:
    """``newfund_files(**answers)`` written into the empty folder ``out``; returns the written paths."""
    from pathlib import Path

    from tools import newfund as nf

    try:
        cfg = nf.make_config(**answers)
        return [p.as_posix() for p in nf.write(cfg, Path(out))]
    except nf.FundError as e:
        raise FundError(str(e)) from None

