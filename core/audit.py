"""Independent audit: the fund's books and every vote, recomputed from chain rows only.

Nothing here reads the app's database. The input is what a viewing key shows
(txid, direction, amount, block height, memo) plus the public list of campaign
slugs and proposals; the proposals' texts are themselves checked against the
anchors the fund pinned on chain. So anyone who imports the published UFVK into
their own wallet can run this and get the same numbers, byte for byte.

    python -m core.audit verify --mock                 # demo chain vs the app's API, in-process
    python -m core.audit verify --zecd --api URL       # your own watch-only zecd vs a running app
    python -m core.audit verify --ufvk KEY --birthday H --api URL   # throwaway zecd from the key alone
    python -m core.audit report --mock --out reports/  # CSV + JSON + SHA256SUMS
    python -m core.audit receipt --mock 7KQ2M9XD       # what one donor code proves
    python -m core.audit export --zecd --api URL --out snap.json   # chain rows + the app's answers, one file
    python -m core.audit verify --from-export snap.json            # the same audit later, with no network

Rules (same as the app, CONTRACT.md):

* a row counts once it is mined at or below the audit height ``as_of``;
* ``raised`` = every confirmed coin that came in (votes are tiny real payments),
  ``spent`` = every confirmed coin that went out (anchors cost their fee),
  ``balance`` = raised - spent;
* the campaign of a row is the slug in its AQ1 memo, if that campaign is published;
* the tally is :func:`core.governance.tally_all` over the same rows.

Reports are deterministic: rows sorted by (height, txid, direction), fixed
columns, no wall-clock time. Two auditors with the same chain data and the same
``--from-height`` / ``--as-of`` get files with the same sha256.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable

from .explorer import tx_template, tx_url
from .governance import DisputeRule, ReviewDrawRule, SecretBallotRule, VoteRule, load_proposal, tally_all
from .memo import MemoError, normalize_donor_code, parse_memo, parse_period_seal
from .models import POOL_NOTE, LedgerTx, Proposal, ZAT_PER_ZEC
from .sync import classify_tx

REPORT_FORMAT = "ashyq-qor-report/1"
CSV_COLUMNS = ["block_height", "txid", "direction", "kind", "campaign", "amount_zat", "amount_zec",
               "donor_code", "proposal", "choice", "memo", "explorer", "pool"]
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# --- rows --------------------------------------------------------------------


def at_height(txs: Iterable[LedgerTx], as_of: int) -> list[LedgerTx]:
    """The chain as it looked at height ``as_of``: later or unmined rows are pending."""
    out = []
    for t in txs:
        h = t.block_height if t.block_height is not None and t.block_height <= as_of else None
        out.append(replace(t, block_height=h, confirmations=0 if h is None else as_of - h + 1))
    return out


def classify_all(txs: Iterable[LedgerTx], slugs: set[str]) -> list[LedgerTx]:
    """Campaign, donor code and kind from each memo (the same function the app's sync uses)."""
    return [classify_tx(replace(t, campaign_slug=None, donor_code=None, note="", kind=""), slugs) for t in txs]


def _order(t: LedgerTx) -> tuple[int, str, str]:
    return (t.block_height if t.block_height is not None else 1 << 62, t.txid, t.direction)


def _zec(zat: int) -> str:
    whole, frac = divmod(zat, ZAT_PER_ZEC)
    return f"{whole}.{frac:08d}"


# --- totals ------------------------------------------------------------------


@dataclass
class Totals:
    raised_zat: int = 0
    spent_zat: int = 0
    balance_zat: int = 0
    pending_in_zat: int = 0
    donations: int = 0
    votes_zat: int = 0
    rows: int = 0

    def to_dict(self) -> dict[str, int]:
        return dict(self.__dict__)


def totals(rows: Iterable[LedgerTx], campaign_slug: str | None = None) -> Totals:
    """Same definitions as Store.totals; ``campaign_slug=None`` is the whole fund."""
    t = Totals()
    for r in rows:
        if campaign_slug is not None and r.campaign_slug != campaign_slug:
            continue
        t.rows += 1
        confirmed = r.block_height is not None and r.confirmations > 0
        if r.direction == "in":
            if confirmed:
                t.raised_zat += r.amount_zat
                if r.kind == "vote":
                    t.votes_zat += r.amount_zat
                else:
                    t.donations += 1
            else:
                t.pending_in_zat += r.amount_zat
        elif confirmed:
            t.spent_zat += r.amount_zat
    t.balance_zat = t.raised_zat - t.spent_zat
    return t


# --- the audit ---------------------------------------------------------------


@dataclass
class Audit:
    as_of: int
    slugs: list[str]
    rows: list[LedgerTx]
    fund: Totals
    campaigns: dict[str, Totals]
    tallies: dict[int, dict[str, Any]]
    checks: list[tuple[str, bool, str]] = field(default_factory=list)
    reviews: dict[int, dict[str, Any]] = field(default_factory=dict)  # rule review_draw (core/draw.py)

    @property
    def ok(self) -> bool:
        return all(ok for _, ok, _ in self.checks)


def audit(txs: Iterable[LedgerTx], slugs: Iterable[str], proposals: Iterable[Proposal], as_of: int,
          *, require_anchor: bool = False, vote_rules: dict[str, VoteRule] | None = None,
          seal_rules: dict[str, Any] | None = None, review_rules: dict[str, ReviewDrawRule] | None = None,
          block_hashes: dict[int, str] | None = None, dispute_rules: dict[str, DisputeRule] | None = None,
          dispute_seal: Any = None, period_seals: dict[str, Any] | None = None,
          ballot_rules: dict[str, SecretBallotRule] | None = None) -> Audit:
    """Recompute totals and tallies at height ``as_of`` and check the invariants that need no server.

    ``vote_rules``: the campaigns' optional :class:`core.governance.VoteRule` (abstain, conflicts, delegation,
    self votes, weight cap), applied by the same ``tally_all`` as ``python -m tools quarterly``. A proposal of a
    campaign without a rule is checked exactly as before (same lines, same words).
    ``seal_rules``: ``{slug: core.audit_seal.MorSeals}``, the rule ``milestone_needs_seal``: a milestone payout of
    that campaign counts only after a verified Mör seal of its report, and each of its proposals gets the line
    "milestone reports sealed". Campaigns without it: no new line.
    ``review_rules``: ``{slug: ReviewDrawRule}``, the rule ``review_draw`` (core/draw.py): reviewers drawn from the
    hash of a block after the proposal's pin, ``block_hashes`` ``{height: hash}`` supplying it. Each proposal of such a
    campaign gets the lines "reviewers drawn from block hash" and "review opinions only from drawn reviewers" (and
    "sealed opinions revealed after the commit phase" with ``review_commit_reveal``). Campaigns without it: no new line.
    ``dispute_rules``: ``{slug: DisputeRule}``, the rule ``dispute_window`` (core/disputes.py, docs/DISPUTES.md), with
    ``dispute_seal`` (a ``core.audit_seal.MorSeals``) to check the seal each resolution names. Each proposal of such a
    campaign gets the lines "payouts held while disputed" and "dispute resolutions sealed". Others: no new line.
    ``period_seals``: ``{slug: core.audit_seal.PeriodSeals}``, the rule ``payout_needs_period_seal`` (docs/SEALING.md):
    every spend of that campaign mined after a reporting period ended (under a proposal or not) must cite the Mör
    seal of that period's outputs; a proposal's payout without it is ``paid_without_period_seal``, and the campaign
    gets the line "payouts cite the last period seal". Campaigns without it: no new line.
    ``ballot_rules``: ``{slug: SecretBallotRule}``, the rule ``secret_ballot`` (core/ballot.py): votes are sealed
    until the deadline and count only when opened in the reveal window. Each proposal of such a campaign gets the
    lines "sealed ballots: no choice public before the deadline" and "counted ballots open their commitments".
    Campaigns without it: no new line.
    """
    slugs = sorted(set(slugs))
    rows = sorted(classify_all(at_height(txs, as_of), set(slugs)), key=_order)
    props = list(proposals)
    res = tally_all(props, rows, as_of, require_anchor=require_anchor, vote_rules=vote_rules or None,
                    seal_rules=seal_rules or None, dispute_rules=dispute_rules or None, dispute_seal=dispute_seal,
                    period_seals=period_seals or None, ballot_rules=ballot_rules or None)
    a = Audit(as_of=as_of, slugs=slugs, rows=rows, fund=totals(rows),
              campaigns={s: totals(rows, s) for s in slugs},
              tallies={pid: res[pid].to_dict() for pid in sorted(res)})
    if review_rules:
        from .draw import review_all

        a.reviews = review_all(props, rows, as_of, review_rules, block_hashes)

    def check(name: str, ok: bool, detail: str) -> None:
        a.checks.append((name, bool(ok), detail))

    ids = [r.txid + r.direction for r in rows]
    check("rows are unique (txid, direction)", len(ids) == len(set(ids)), f"{len(ids)} rows")
    parts = sum(c.raised_zat for c in a.campaigns.values()) + sum(
        r.amount_zat for r in rows if r.direction == "in" and r.confirmations > 0 and r.campaign_slug is None)
    check("fund raised = campaigns + unassigned", parts == a.fund.raised_zat,
          f"{parts} = {a.fund.raised_zat} zat")
    check("balance = raised - spent", a.fund.balance_zat == a.fund.raised_zat - a.fund.spent_zat,
          f"{a.fund.raised_zat} - {a.fund.spent_zat} = {a.fund.balance_zat} zat")
    for pid, t in a.tallies.items():
        counted = [v for v in t["votes"] if v["status"] == "counted"]
        yes = sum(v["weight_zat"] for v in counted if v["choice"] == "yes")
        no = sum(v["weight_zat"] for v in counted if v["choice"] == "no")
        if "vote_rule" in t:  # a campaign rule: the three-way sum, as tools/quarterly.py checks it
            ab = sum(v["weight_zat"] for v in counted if v["choice"] == "abstain")
            check(f"P{pid} tally = sum of counted votes", (yes, no, ab) == (t["yes_zat"], t["no_zat"],
                                                                            t.get("abstain_zat", 0)),
                  f"yes {yes} no {no} abstain {ab} zat")
        else:
            check(f"P{pid} tally = sum of counted votes", (yes, no) == (t["yes_zat"], t["no_zat"]),
                  f"yes {yes} no {no} zat")
        codes = [v["donor_code"] for v in counted]
        check(f"P{pid} one counted vote per donor code", len(codes) == len(set(codes)), f"{len(codes)} counted")
        bad = [f"{s['txid'][:12]} ({s['flag']})" for s in t["spends"] if s.get("flag")]
        check(f"P{pid} spends backed by the vote", not bad, "none flagged" if not bad else "flagged " + ",".join(bad))
        anchor = t.get("anchor")
        mismatch = "anchor_mismatch" in t["flags"]
        late = "anchored_late" in t["flags"]
        if anchor and anchor.get("matches") and not mismatch:
            # A late anchor blocks approval only with REQUIRE_ANCHOR (core/governance.py), so it fails only then.
            check(f"P{pid} text pinned on chain", not (late and require_anchor),
                  f"anchor at {anchor['block_height']}" + (", after the deadline" if late else ""))
        elif anchor or mismatch:
            # An anchor that does not match the published text always fails: the text changed.
            again = [x for x in t.get("repins", []) if x["digest"] == t["proposal"]["digest"]]
            check(f"P{pid} text pinned on chain", False, "anchor does not match the published text" + (
                f": the published text is the re-pin at block {again[0]['block_height']}, the first pin at "
                f"{anchor['block_height']} binds" if again and anchor else ""))
        elif require_anchor:
            check(f"P{pid} text pinned on chain", False, "no anchor (anchors are required)")
        else:
            # Without REQUIRE_ANCHOR a missing anchor is a flag on the proposal, not a failed invariant
            # (CONTRACT.md, SECURITY_REVIEW.md): the line passes and says so, the tally keeps `not_anchored`.
            check(f"P{pid} text pinned on chain", True,
                  "WARNING no anchor: the text is not pinned on chain (a flag; anchors are not required)")
        for x in t.get("repins", []):
            # The first anchor binds (core/governance.py). A later one with the same id is reported, never used:
            # a different text would change what donors voted on, so it fails; the same text is only a warning.
            where = f"at block {x['block_height']} ({x['txid'][:12]})"
            if x["same_text"]:
                check(f"P{pid} pinned once", True, f"WARNING re-pinned with the same text {where}: the first pin binds")
            else:
                check(f"P{pid} pinned once", False,
                      f"P{pid} re-pinned with different text {where}: ignored, the first pin binds")
        q = quorum_check(t)
        if q is not None:
            check(f"P{pid} quorum applied", *q)
        if seal_rules and t["proposal"]["campaign_slug"] in seal_rules:
            from .audit_seal import seal_check_line

            check(*seal_check_line(pid, t))
        if pid in a.reviews:
            from .draw import check_lines

            for line in check_lines(pid, a.reviews[pid]):
                check(*line)
        if "disputes" in t:
            from .disputes import check_lines as dispute_lines

            for line in dispute_lines(pid, t):
                check(*line)
        if "ballot" in t:
            from .ballot import check_lines as ballot_lines

            for line in ballot_lines(pid, t):
                check(*line)
    for slug in sorted(period_seals or {}):
        check(*period_seal_payouts(slug, period_seals[slug], rows, a.tallies, as_of))
    ps = pool_summary(rows)
    # Informational: a pool name is never a reason to fail (Orchard and Ironwood are both the fund's money).
    check("incoming pools are counted, none dropped", True,
          (", ".join(f"{k} {v} zat" for k, v in ps["in_zat"].items()) or "no incoming rows")
          + (f"; WARNING unexpected pool names: {', '.join(ps['unknown'])}" if ps["unknown"] else ""))
    return a


def period_seal_payouts(slug: str, check: Any, rows: Iterable[LedgerTx], tallies: dict[int, dict[str, Any]],
                        as_of: int) -> tuple[str, bool, str]:
    """Rule ``payout_needs_period_seal`` for one campaign: its proposals' payouts as the tally judged them, plus its
    spends without a proposal (``AQ1|slug|OUT|receipt``), checked here with the same ``check``."""
    from .audit_seal import period_seal_line

    checked = [{"txid": s["txid"], "period_seal": s["period_seal"]} for t in tallies.values()
               if t["proposal"]["campaign_slug"] == slug for s in t["spends"] if "period_seal" in s]
    for r in rows:
        if r.direction != "out":
            continue
        pm = parse_memo(r.memo_raw)
        if pm.kind != "spend" or pm.campaign_slug != slug or pm.proposal_id is not None:
            continue
        h = r.block_height if r.confirmations > 0 and r.block_height is not None else as_of + 1
        res = check(parse_period_seal(pm.text), h)
        if res is not None:
            checked.append({"txid": r.txid, "period_seal": res})
    return period_seal_line(slug, checked)


def quorum_check(t: dict[str, Any]) -> tuple[bool, str] | None:
    """Under a VoteRule with abstain and a quorum: does the status follow the quorum (for + against, plus abstain
    with ``abstain_in_quorum``)? The same test as tools/quarterly.py; None for every other proposal."""
    vr = t.get("vote_rule") or {}
    if t.get("rule") or not (vr.get("abstain") and t["quorum_zat"]):
        return None
    took = t["yes_zat"] + t["no_zat"] + (t.get("abstain_zat", 0) if vr.get("abstain_in_quorum") else 0)
    if t["status"] in ("approved", "rejected"):
        ok = took >= t["quorum_zat"]
    elif t["status"] == "no_quorum":
        ok = took < t["quorum_zat"]
    else:
        ok = True
    return ok, f"{t['status']}: took part {took} of quorum {t['quorum_zat']} zat"


# --- campaign rules ----------------------------------------------------------

VOTE_RULE_KEYS = ("exclude_self_votes", "weight_cap_zat", "abstain", "abstain_in_quorum", "exclude_conflicted",
                  "delegation")


def vote_rule_from_dict(raw: Any, where: str = "vote_rule") -> VoteRule | None:
    """A campaign's ``vote_rule`` object from a fund file or an export: known keys only, booleans and one
    non-negative integer (``weight_cap_zat``). None when absent or with every switch off (the default rules)."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or any(k not in VOTE_RULE_KEYS for k in raw):
        raise ValueError(f"{where} must be an object with keys from {', '.join(VOTE_RULE_KEYS)}")
    for k, v in raw.items():
        if k != "weight_cap_zat" and not isinstance(v, bool):
            raise ValueError(f"{where}.{k} must be true or false")
    try:
        rule = VoteRule(**raw)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{where}: {e}") from None
    return rule if rule != VoteRule() else None


def vote_rules_of(campaigns: Iterable[dict[str, Any]]) -> dict[str, VoteRule]:
    """``{slug: VoteRule}`` for the campaigns of a fund file that declare a ``vote_rule``."""
    out = {}
    for c in campaigns:
        if not isinstance(c, dict):
            continue
        rule = vote_rule_from_dict(c.get("vote_rule"), f"campaign {c.get('slug')!r}: vote_rule")
        if rule is not None:
            out[str(c.get("slug"))] = rule
    return out


def load_vote_rules(path: str | Path) -> dict[str, VoteRule]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return vote_rules_of(doc.get("campaigns", [])) if isinstance(doc, dict) else {}


def review_rules_of(campaigns: Iterable[dict[str, Any]]) -> dict[str, ReviewDrawRule]:
    """``{slug: ReviewDrawRule}`` for the campaigns of a fund file that declare ``review_draw``."""
    return {str(c.get("slug")): ReviewDrawRule.from_dict(c["review_draw"], f"campaign {c.get('slug')!r}: review_draw")
            for c in campaigns if isinstance(c, dict) and c.get("review_draw") is not None}


def ballot_rules_of(campaigns: Iterable[dict[str, Any]]) -> dict[str, SecretBallotRule]:
    """``{slug: SecretBallotRule}`` for the campaigns of a fund file that declare ``secret_ballot``."""
    return {str(c.get("slug")): SecretBallotRule.from_dict(c["secret_ballot"],
                                                           f"campaign {c.get('slug')!r}: secret_ballot")
            for c in campaigns if isinstance(c, dict) and c.get("secret_ballot") is not None}


def load_ballot_rules(path: str | Path) -> dict[str, SecretBallotRule]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return ballot_rules_of(doc.get("campaigns", [])) if isinstance(doc, dict) else {}


def load_review_rules(path: str | Path) -> dict[str, ReviewDrawRule]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return review_rules_of(doc.get("campaigns", [])) if isinstance(doc, dict) else {}


def load_period_seal_rules(path: str | Path) -> dict[str, Any]:
    """``{slug: PeriodSealRule}`` for the campaigns of a fund file that declare ``payout_needs_period_seal``."""
    from .governance import PAYOUT_NEEDS_PERIOD_SEAL, PeriodSealRule

    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    camps = doc.get("campaigns", []) if isinstance(doc, dict) else []
    return {str(c.get("slug")): PeriodSealRule.from_dict(c[PAYOUT_NEEDS_PERIOD_SEAL],
                                                         f"campaign {c.get('slug')!r}: {PAYOUT_NEEDS_PERIOD_SEAL}")
            for c in camps if isinstance(c, dict) and c.get(PAYOUT_NEEDS_PERIOD_SEAL) is not None}


def load_dispute_rules(path: str | Path) -> dict[str, DisputeRule]:
    """``{slug: DisputeRule}`` for the campaigns of a fund file that declare ``dispute_window``."""
    from .disputes import rules_of

    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return rules_of(doc.get("campaigns", [])) if isinstance(doc, dict) else {}


# --- comparing with the app --------------------------------------------------


def compare_with_api(a: Audit, summaries: dict[str, dict[str, Any]], api_proposals: list[dict[str, Any]]) -> list[tuple[str, bool, str]]:
    """PASS/FAIL lines: the app's published numbers against the recomputed ones."""
    out: list[tuple[str, bool, str]] = []
    for slug in a.slugs:
        s = summaries.get(slug)
        mine = a.campaigns[slug]
        if s is None:
            out.append((f"{slug}: published", False, "the app does not publish this campaign"))
            continue
        for k in ("raised_zat", "spent_zat", "balance_zat"):
            out.append((f"{slug}: {k[:-4]}", s.get(k) == getattr(mine, k), f"chain {getattr(mine, k)} app {s.get(k)}"))
        rows_app = {(x["txid"], x["direction"], x["amount_zat"]) for x in s.get("in", []) + s.get("out", [])
                    if x.get("block_height") is not None and x["block_height"] <= a.as_of}
        rows_chain = {(r.txid, r.direction, r.amount_zat) for r in a.rows
                      if r.campaign_slug == slug and r.block_height is not None}
        out.append((f"{slug}: same rows", rows_app == rows_chain,
                    f"chain {len(rows_chain)} app {len(rows_app)}"
                    + (f", missing {len(rows_chain - rows_app)}, extra {len(rows_app - rows_chain)}"
                       if rows_app != rows_chain else "")))
    by_id = {int(t["proposal"]["id"]): t for t in api_proposals}
    for pid, t in a.tallies.items():
        app = by_id.get(pid)
        if app is None:
            out.append((f"P{pid}: published", False, "missing in the app"))
            continue
        for k in ("status", "yes_zat", "no_zat", "spent_zat") + (("abstain_zat",) if "abstain_zat" in t else ()):
            out.append((f"P{pid}: {k.removesuffix('_zat')}", app.get(k) == t[k], f"chain {t[k]} app {app.get(k)}"))
    return out


# --- reports -----------------------------------------------------------------


def _csv_safe(s: str) -> str:
    """Memos are written by anyone who pays: never let a spreadsheet run one as a formula."""
    return "'" + s if s and s.startswith(_FORMULA_START) else s


def report_rows(a: Audit, from_height: int = 0) -> list[LedgerTx]:
    return [r for r in a.rows if r.block_height is not None and from_height <= r.block_height <= a.as_of]


def report_csv(a: Audit, from_height: int = 0, network: str = "testnet") -> bytes:
    """One row per chain row; the last column links the txid in the public explorer of ``network``
    (empty on the demo chain and regtest, which have none)."""
    tpl = tx_template(network)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in report_rows(a, from_height):
        pm = parse_memo(r.memo_raw)
        w.writerow([r.block_height, r.txid, r.direction, r.kind, r.campaign_slug or "", r.amount_zat,
                    _zec(r.amount_zat), r.donor_code or "",
                    f"P{pm.proposal_id}" if pm.proposal_id else "", pm.choice or "", _csv_safe(r.memo_raw),
                    tx_url(r.txid, tpl), r.pool])
    return buf.getvalue().encode("utf-8")


def pool_summary(rows: Iterable[LedgerTx]) -> dict[str, Any]:
    """Incoming value by shielded pool. Orchard and Ironwood both count; other names are listed under
    ``unknown`` as a warning for the reader and are never dropped or failed."""
    by: dict[str, int] = {}
    unknown: list[str] = []
    for r in rows:
        if r.direction != "in":
            continue
        key = r.pool or "unreported"
        by[key] = by.get(key, 0) + r.amount_zat
        if r.pool_warning and key not in unknown:
            unknown.append(key)
    return {"in_zat": dict(sorted(by.items())), "unknown": sorted(unknown)}


def report_doc(a: Audit, from_height: int = 0, network: str = "testnet") -> dict[str, Any]:
    rows = report_rows(a, from_height)
    period = [r for r in rows]

    def flows(slug: str | None) -> dict[str, int]:
        sel = [r for r in period if slug is None or r.campaign_slug == slug]
        return {"in_zat": sum(r.amount_zat for r in sel if r.direction == "in"),
                "out_zat": sum(r.amount_zat for r in sel if r.direction == "out"),
                "rows": len(sel)}

    return {
        "format": REPORT_FORMAT,
        "network": network,
        "explorer_tx": tx_template(network),  # {txid} -> public explorer page; null without one
        "from_height": from_height,
        "as_of_height": a.as_of,
        "period": {"fund": flows(None), "campaigns": {s: flows(s) for s in a.slugs}},
        "closing": {"fund": a.fund.to_dict(), "campaigns": {s: c.to_dict() for s, c in a.campaigns.items()}},
        "proposals": [
            {"id": pid, "campaign": t["proposal"]["campaign_slug"], "digest": t["proposal"]["digest"],
             "status": t["status"], "finalized": t["finalized"], "yes_zat": t["yes_zat"], "no_zat": t["no_zat"],
             "yes_voters": t["yes_voters"], "no_voters": t["no_voters"], "spent_zat": t["spent_zat"],
             "flags": t["flags"],
             "votes": [{"txid": v["txid"], "donor_code": v["donor_code"], "choice": v["choice"],
                        "level": v["level"], "block_height": v["block_height"], "weight_zat": v["weight_zat"],
                        "status": v["status"]} for v in t["votes"] if v["block_height"] is not None]}
            for pid, t in a.tallies.items()],
        "pool_note": POOL_NOTE,
        "pools": pool_summary(rows),
        "rows": len(rows),
    }


def canonical_json(doc: Any) -> bytes:
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def report_files(a: Audit, from_height: int = 0, network: str = "testnet") -> dict[str, bytes]:
    """report.csv, report.json and SHA256SUMS (sha256sum -c compatible)."""
    files = {"report.csv": report_csv(a, from_height, network), "report.json": canonical_json(report_doc(a, from_height, network))}
    sums = "".join(f"{sha256_hex(b)}  {name}\n" for name, b in files.items())
    files["SHA256SUMS"] = sums.encode("ascii")
    return files


def month_heights(rows: Iterable[LedgerTx], month: str) -> tuple[int, int] | None:
    """(first, last) height of mined rows whose block time falls in ``YYYY-MM``."""
    hs = [r.block_height for r in rows if r.block_height is not None and (r.seen_at or "").startswith(month)]
    return (min(hs), max(hs)) if hs else None


# --- a donor's receipt ---------------------------------------------------------


def receipt(a: Audit, code: str) -> dict[str, Any] | None:
    """What a donor code proves: its donations, the totals that include them, its votes and their weight.

    None when the code has no donation on chain (same answer for unknown and malformed codes).
    """
    try:
        code = normalize_donor_code(code)
    except MemoError:
        return None
    gifts = [r for r in a.rows if r.direction == "in" and r.kind == "donation" and r.donor_code == code]
    if not gifts:
        return None
    camps = sorted({r.campaign_slug for r in gifts if r.campaign_slug})
    out_gifts = []
    for r in gifts:
        c = a.campaigns.get(r.campaign_slug or "")
        out_gifts.append({
            "txid": r.txid, "campaign": r.campaign_slug, "amount_zat": r.amount_zat,
            "block_height": r.block_height, "confirmations": r.confirmations, "memo": r.memo_raw,
            "in_total": r.confirmations > 0 and c is not None,
            "campaign_raised_zat": c.raised_zat if c else None,
        })
    props = []
    for pid, t in a.tallies.items():
        if t["proposal"]["campaign_slug"] not in camps:
            continue
        deadline = t["proposal"]["deadline_height"]
        weight = sum(r.amount_zat for r in gifts if r.confirmations > 0 and r.campaign_slug == t["proposal"]["campaign_slug"]
                     and r.block_height <= deadline)
        mine = [v for v in t["votes"] if v["donor_code"] == code]
        counted = next((v for v in mine if v["status"] == "counted"), None)
        props.append({
            "id": pid, "title_en": t["proposal"]["title_en"], "status": t["status"],
            "titles": {lang: t["proposal"][f"title_{lang}"] for lang in ("kk", "ru", "en")},
            "weight_zat": weight, "yes_zat": t["yes_zat"], "no_zat": t["no_zat"],
            "votes": [{k: v[k] for k in ("txid", "choice", "level", "block_height", "weight_zat", "status")} for v in mine],
            "counted_as": counted["choice"] if counted else None,
            "counted_weight_zat": counted["weight_zat"] if counted else 0,
        })
    doc = {"format": "ashyq-qor-receipt/1", "donor_code": code, "as_of_height": a.as_of,
           "donations": out_gifts, "proposals": props}
    doc["sha256"] = sha256_hex(canonical_json(doc))
    return doc


# --- sources -----------------------------------------------------------------


def load_fund(path: str | Path) -> tuple[list[str], list[Proposal]]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    slugs = [c["slug"] for c in doc.get("campaigns", [])]
    return slugs, [load_proposal(p) for p in doc.get("proposals", [])]


def load_zns(path: str | Path) -> tuple[dict[str, str], dict[str, str], str | None]:
    """({slug: zns_name}, {slug: address}, registry key) from the fund file. Optional: a campaign
    without ``zns_name`` is not checked; ``address: "auto"`` is not a known address here."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    names, addrs = {}, {}
    for c in doc.get("campaigns", []):
        if c.get("zns_name"):
            names[c["slug"]] = c["zns_name"]
        if c.get("address") not in (None, "auto"):
            addrs[c["slug"]] = c["address"]
    key = doc.get("zns_registry_key")
    return names, addrs, key if isinstance(key, str) and key else None


def load_proposals_file(path: str | Path) -> list[Proposal]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    items = raw.get("proposals", raw) if isinstance(raw, dict) else raw
    return [load_proposal(x.get("proposal", x)) for x in items]


def _get_json(url: str) -> Any:
    import urllib.request

    with urllib.request.urlopen(url, timeout=30) as r:  # noqa: S310 (an http(s) URL the auditor typed)
        return json.loads(r.read())


def api_snapshot(base: str, slugs: Iterable[str]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    import urllib.error

    base = base.rstrip("/")

    def one(slug: str) -> dict[str, Any] | None:
        try:
            return _get_json(f"{base}/api/campaigns/{slug}")
        except urllib.error.HTTPError:
            return None  # reported as "not published by the app"

    return ({s: one(s) for s in slugs}, _get_json(f"{base}/api/proposals"))


def inprocess_snapshot(slugs: Iterable[str]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """The app's own answers on a separate demo chain: database, sync and API code paths included."""
    import tempfile

    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    from .chain_mock import MockChain

    with tempfile.TemporaryDirectory() as d:
        app = create_app(Settings(chain="mock", db_path=str(Path(d) / "app.sqlite"), rate_limit=False),
                         run_sync_loop=False, chain=MockChain())
        with TestClient(app) as c:
            summaries = {s: c.get(f"/api/campaigns/{s}").json() for s in slugs}
            props = c.get("/api/proposals").json()
        app.state.backend.store.close()
    return summaries, props


# --- offline export ----------------------------------------------------------

EXPORT_FORMAT = "ashyq-qor-export/1"
_ROW_FIELDS = ("txid", "direction", "amount_zat", "memo_raw", "block_height", "seen_at")  # + "pool" when set


def export_doc(txs: Iterable[LedgerTx], tip: int, slugs: Iterable[str], proposals: Iterable[Proposal], network: str,
               app: tuple[dict[str, Any], list[dict[str, Any]]] | None = None,
               vote_rules: dict[str, VoteRule] | None = None, review_rules: dict[str, ReviewDrawRule] | None = None,
               block_hashes: dict[int, str] | None = None,
               dispute_rules: dict[str, DisputeRule] | None = None,
               ballot_rules: dict[str, SecretBallotRule] | None = None) -> dict[str, Any]:
    """Everything an audit needs, in one file: the raw chain rows (only what a viewing key shows; campaign,
    donor code and kind are re-derived from the memo on import), the published campaigns and proposals,
    and optionally the app's own answers to compare with. ``rows_sha256`` lets two people check they
    hold the same snapshot. ``review_rules`` and ``block_hashes`` (``{height: hash}``, the blocks the reviewer draws
    use) are written only when a campaign has the rule ``review_draw``, so other exports keep their bytes. Block
    hashes are public: anyone checks them against any node or explorer."""
    rows = sorted(({**{k: getattr(t, k) for k in _ROW_FIELDS}, **({"pool": t.pool} if t.pool else {})} for t in txs),
                  key=lambda r: (r["block_height"] if r["block_height"] is not None else 1 << 62, r["txid"], r["direction"]))
    doc: dict[str, Any] = {
        "format": EXPORT_FORMAT, "network": network, "tip_height": int(tip), "slugs": sorted(set(slugs)),
        "proposals": [p.to_dict() for p in proposals], "rows": rows,
        "rows_sha256": sha256_hex(canonical_json(rows)),
    }
    if vote_rules:  # only when a campaign has a rule: exports without one keep their bytes
        doc["vote_rules"] = {s: r.to_dict() for s, r in sorted(vote_rules.items())}
    if review_rules:
        doc["review_rules"] = {s: r.to_dict() for s, r in sorted(review_rules.items())}
        doc["block_hashes"] = {str(h): v for h, v in sorted((block_hashes or {}).items())}
    if dispute_rules:  # rule dispute_window: only when a campaign has it
        doc["dispute_rules"] = {s: r.to_dict() for s, r in sorted(dispute_rules.items())}
    if ballot_rules:  # rule secret_ballot: only when a campaign has it
        doc["ballot_rules"] = {s: r.to_dict() for s, r in sorted(ballot_rules.items())}
    if app is not None:
        doc["app"] = {"campaigns": app[0], "proposals": app[1]}
    return doc


class ExportChain:
    """A chain adapter over an export file: no network, no wallet."""

    def __init__(self, doc: dict[str, Any]):
        if not isinstance(doc, dict) or doc.get("format") != EXPORT_FORMAT:
            raise ValueError(f"not an {EXPORT_FORMAT} file")
        if sha256_hex(canonical_json(doc["rows"])) != doc.get("rows_sha256"):
            raise ValueError("rows_sha256 does not match the rows: the file was changed after export")
        self.doc = doc

    def tip_height(self) -> int:
        return int(self.doc["tip_height"])

    def block_hashes(self) -> dict[int, str]:
        """``{height: hash}`` stored for reviewer draws (empty in exports without the rule ``review_draw``)."""
        from .draw import check_block_hash

        raw = self.doc.get("block_hashes") or {}
        if not isinstance(raw, dict):
            raise ValueError("block_hashes must be an object {height: hash}")
        out = {}
        for h, v in raw.items():
            if not str(h).isdigit():
                raise ValueError(f"block_hashes: bad height {str(h)[:12]!r}")
            out[int(h)] = check_block_hash(v)
        return out

    def review_rules(self) -> dict[str, ReviewDrawRule]:
        raw = self.doc.get("review_rules") or {}
        if not isinstance(raw, dict):
            raise ValueError("review_rules must be an object")
        return {s: ReviewDrawRule.from_dict(r, f"review_rules.{s}") for s, r in raw.items()}

    def dispute_rules(self) -> dict[str, DisputeRule]:
        raw = self.doc.get("dispute_rules") or {}
        if not isinstance(raw, dict):
            raise ValueError("dispute_rules must be an object")
        return {s: DisputeRule.from_dict(r, f"dispute_rules.{s}") for s, r in raw.items()}

    def ballot_rules(self) -> dict[str, SecretBallotRule]:
        raw = self.doc.get("ballot_rules") or {}
        if not isinstance(raw, dict):
            raise ValueError("ballot_rules must be an object")
        return {s: SecretBallotRule.from_dict(r, f"ballot_rules.{s}") for s, r in raw.items()}

    def list_transactions(self) -> list[LedgerTx]:
        out = []
        for r in self.doc["rows"]:
            h = r.get("block_height")
            if (r.get("direction") not in ("in", "out") or type(r.get("amount_zat")) is not int or r["amount_zat"] < 0
                    or not (h is None or type(h) is int)):
                raise ValueError(f"bad row {str(r.get('txid'))[:16]}")
            out.append(LedgerTx(txid=str(r["txid"]), campaign_slug=None, direction=r["direction"],
                                amount_zat=r["amount_zat"], memo_raw=str(r.get("memo_raw") or ""), donor_code=None,
                                note="", block_height=h, confirmations=0, seen_at=str(r.get("seen_at") or ""),
                                pool=str(r.get("pool") or "")))
        return out


def load_export(path: str | Path) -> ExportChain:
    return ExportChain(json.loads(Path(path).read_text(encoding="utf-8")))


# --- CLI ---------------------------------------------------------------------


def _source(a: argparse.Namespace):
    """(chain, slugs, proposals, network) for the chosen source."""
    if getattr(a, "from_export", None):
        chain = load_export(a.from_export)
        slugs, props = list(chain.doc["slugs"]), [load_proposal(p) for p in chain.doc["proposals"]]
        network = chain.doc["network"]
    elif a.mock:
        from .chain_mock import DEMO_CAMPAIGNS, MockChain

        chain: Any = MockChain()
        slugs, props = [c.slug for c in DEMO_CAMPAIGNS], list(chain.proposals)
        network = "demo (MockChain)"
    else:
        if a.ufvk:
            from .auditor import throwaway_watch_wallet

            chain = throwaway_watch_wallet(a.ufvk, a.birthday, server=a.server, timeout=a.sync_timeout)
        else:
            from .chain_zecd import ZecdChain

            chain = ZecdChain.from_env()
        slugs, props = load_fund(a.fund)
        network = a.network
    if a.proposals:
        props = load_proposals_file(a.proposals)
    return chain, slugs, props, network


def _vote_rules(a: argparse.Namespace, chain: Any) -> dict[str, VoteRule]:
    """The campaigns' rules: from the export, or from the fund file (the demo chain has none)."""
    if getattr(a, "from_export", None):
        rules = chain.doc.get("vote_rules") or {}
        if not isinstance(rules, dict):
            raise ValueError("vote_rules must be an object")
        out = {s: vote_rule_from_dict(r, f"vote_rules.{s}") for s, r in rules.items()}
        return {s: r for s, r in out.items() if r is not None}
    if a.mock:
        return {}
    return load_vote_rules(a.fund)


def _review_rules(a: argparse.Namespace, chain: Any) -> dict[str, ReviewDrawRule]:
    """The campaigns' ``review_draw`` rules: from the export, or from the fund file (the demo chain has none)."""
    if getattr(a, "from_export", None):
        return chain.review_rules()
    if a.mock:
        return {}
    return load_review_rules(a.fund)


def _dispute_rules(a: argparse.Namespace, chain: Any) -> dict[str, DisputeRule]:
    """The campaigns' ``dispute_window`` rules: from the export, or from the fund file (the demo chain has none)."""
    if getattr(a, "from_export", None):
        return chain.dispute_rules()
    if a.mock:
        return {}
    return load_dispute_rules(a.fund)


def _ballot_rules(a: argparse.Namespace, chain: Any) -> dict[str, SecretBallotRule]:
    """The campaigns' ``secret_ballot`` rules: from the export, or from the fund file (the demo chain has none)."""
    if getattr(a, "from_export", None):
        return chain.ballot_rules()
    if a.mock:
        return {}
    return load_ballot_rules(a.fund)


def _dispute_seal(a: argparse.Namespace) -> Any:
    """Mör evidence for resolutions (``--mor-proof`` and ``--mor-seals``), when a campaign has ``dispute_window``."""
    if not (a.dispute_rules and a.mor_proof and a.mor_seals):
        return None
    from .audit_seal import load_mor

    return load_mor(a.mor_proof, a.mor_seals)


def _seal_rules(a: argparse.Namespace) -> dict[str, Any]:
    """``{slug: MorSeals}`` for ``--milestone-needs-seal``; one evidence object shared by those campaigns."""
    if not a.milestone_needs_seal:
        return {}
    if not (a.mor_proof and a.mor_seals):
        raise ValueError("--milestone-needs-seal needs --mor-proof and --mor-seals")
    from .audit_seal import load_mor

    ev = load_mor(a.mor_proof, a.mor_seals)
    return {s: ev for s in a.milestone_needs_seal}


def parse_period_arg(text: str) -> tuple[str, int, int]:
    """``LABEL:FROM:TO`` -> (label, from, to)."""
    parts = text.split(":")
    try:
        if len(parts) != 3:
            raise ValueError
        return parts[0], int(parts[1]), int(parts[2])
    except ValueError:
        raise ValueError(f"--period must be LABEL:FROM:TO, e.g. 2026-Q4:4762185:4762252 (got {text!r})") from None


def _period_seals(a: argparse.Namespace) -> dict[str, Any]:
    """``{slug: PeriodSeals}``: campaigns named by ``--payout-needs-period-seal`` (periods from ``--period``, else the
    fund file's rule of that campaign) and, reading a wallet (not the demo chain or an export), campaigns whose
    fund-file entry declares ``payout_needs_period_seal``."""
    from .audit_seal import load_period_seals
    from .governance import PeriodSealRule

    declared: dict[str, PeriodSealRule] = {}
    if not (getattr(a, "from_export", None) or a.mock) and a.fund and Path(a.fund).is_file():
        declared = load_period_seal_rules(a.fund)
    rules = dict(declared)
    if a.payout_needs_period_seal:
        if a.period:
            rule = PeriodSealRule(periods=tuple(parse_period_arg(p) for p in a.period))
            rules.update({s: rule for s in a.payout_needs_period_seal})
        missing = [s for s in a.payout_needs_period_seal if s not in rules]
        if missing:
            raise ValueError(f"--payout-needs-period-seal {missing[0]}: give --period LABEL:FROM:TO "
                             "(or declare the rule in the fund file)")
    elif a.period:
        raise ValueError("--period needs --payout-needs-period-seal SLUG")
    return load_period_seals(rules, a.seals_dir) if rules else {}


def _print_checks(title: str, lines: list[tuple[str, bool, str]]) -> None:
    print(f"\n{title}")
    for name, ok, detail in lines:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}")


def _print_zns(lines: list[tuple[str, str, str]]) -> None:
    if lines:
        print("\nZcash names:")
        for name, state, detail in lines:
            print(f"  {state}  {name}: {detail}")


def _print_summary(a: Audit, network: str) -> None:
    f = a.fund
    print(f"Ashyq Qor audit, {network}, as of block {a.as_of}: {len(a.rows)} rows from the viewing key")
    print(f"  fund: raised {_zec(f.raised_zat)} ZEC, spent {_zec(f.spent_zat)} ZEC, "
          f"balance {_zec(f.balance_zat)} ZEC, {f.donations} donations")
    for s, c in a.campaigns.items():
        print(f"  {s}: raised {_zec(c.raised_zat)}, spent {_zec(c.spent_zat)}, balance {_zec(c.balance_zat)}")
    for pid, t in a.tallies.items():
        print(f"  P{pid} [{t['status']}] yes {_zec(t['yes_zat'])} ({t['yes_voters']}) "
              f"no {_zec(t['no_zat'])} ({t['no_voters']}) spent {_zec(t['spent_zat'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m core.audit", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        src = p.add_mutually_exclusive_group()
        src.add_argument("--mock", action="store_true", help="the built-in demo chain (DEMO DATA)")
        src.add_argument("--zecd", action="store_true", help="your watch-only zecd (ZECD_URL, ZECD_RPC_PASSWORD)")
        src.add_argument("--ufvk", help="start a throwaway watch-only zecd from this UFVK (or a file holding it)")
        src.add_argument("--from-export", metavar="FILE", help="an export file (python -m core.audit export): no network")
        p.add_argument("--birthday", type=int, help="birthday height of the UFVK (with --ufvk)")
        p.add_argument("--server", default="zecrocks", help="lightwalletd for --ufvk (default: zecrocks)")
        p.add_argument("--sync-timeout", type=int, default=600, help="seconds to wait for --ufvk to sync")
        p.add_argument("--fund", default=str(Path(__file__).resolve().parent.parent / "infra" / "fund.json"),
                       help="published campaigns and proposals (default infra/fund.json)")
        p.add_argument("--proposals", help="proposals JSON (e.g. GET /api/proposals) instead of the fund file")
        p.add_argument("--as-of", type=int, help="audit height (default: the wallet's tip)")
        p.add_argument("--require-anchor", action="store_true")
        p.add_argument("--network", default="testnet", help="label written into reports (as the app's ZCASH_NETWORK)")
        p.add_argument("--milestone-needs-seal", metavar="SLUG", action="append", default=[],
                       help="campaign rule: a milestone payout counts only after a Mör seal of its report "
                            "(needs --mor-proof and --mor-seals; docs/SEALED_MILESTONES.md)")
        p.add_argument("--mor-proof", metavar="PATH", action="append", default=[],
                       help="a Mör proof file (*.mor-proof.json) or a directory of them; repeatable")
        p.add_argument("--mor-seals", metavar="FILE", help="the sealer's seal transactions: Mör's mor-seals/1 list "
                                                          "or an ashyq-qor-export/1 file of the sealer's wallet")
        p.add_argument("--payout-needs-period-seal", metavar="SLUG", action="append", default=[],
                       help="campaign rule: a payout after a reporting period ended must cite that period's Mör seal "
                            "(SEAL:<txid>:<root>; periods from --period or the fund file; docs/SEALING.md)")
        p.add_argument("--period", metavar="LABEL:FROM:TO", action="append", default=[],
                       help="a reporting period for --payout-needs-period-seal, e.g. 2026-Q4:4762185:4762252")
        p.add_argument("--seals-dir", default=str(Path(__file__).resolve().parent.parent / "docs" / "seals"),
                       help="sealed periods, one folder each with manifest.json (default docs/seals)")

    v = sub.add_parser("verify", help="recompute everything and compare with the app (PASS/FAIL)")
    common(v)
    v.add_argument("--api", help="base URL of a running app to compare with; with --mock the default is an "
                                 "in-process app on its own demo chain")
    v.add_argument("--frost", metavar="FILE", help="the fund's public FROST record (a fund file with the key 'frost', "
                                                   "written by infra/live.py): every payout of its campaigns must name "
                                                   "a valid 2-of-3 authorization of exactly that payout")
    r = sub.add_parser("report", help="write report.csv, report.json and SHA256SUMS")
    common(r)
    r.add_argument("--from-height", type=int, default=0)
    r.add_argument("--month", help="YYYY-MM: rows whose block time is in this month")
    r.add_argument("--out", default="reports", help="output directory")
    c = sub.add_parser("receipt", help="what one donor code proves")
    common(c)
    c.add_argument("code")
    e = sub.add_parser("export", help="chain rows, campaigns, proposals (and the app's answers) into one file")
    common(e)
    e.add_argument("--api", help="also store this running app's answers, to compare offline later; with --mock "
                                 "the default is an in-process app")
    e.add_argument("--out", required=True, help="output JSON file")

    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure") and (sys.stdout.encoding or "").lower().replace("-", "") != "utf8":
        sys.stdout.reconfigure(errors="replace")  # memos may hold any script; never crash a cp1252 console
    if a.ufvk and a.birthday is None:
        ap.error("--ufvk needs --birthday")
    if not (a.mock or a.zecd or a.ufvk or a.from_export):
        a.mock = True
        print("no source given: using the demo chain (--mock). DEMO DATA, not real coins.", file=sys.stderr)
    try:
        chain, slugs, props, network = _source(a)
        a.vote_rules = _vote_rules(a, chain)
        a.review_rules = _review_rules(a, chain)
        a.seal_rules = _seal_rules(a)
        a.dispute_rules = _dispute_rules(a, chain)
        a.dispute_seal = _dispute_seal(a)
        a.period_seals = _period_seals(a)
        a.ballot_rules = _ballot_rules(a, chain)
    except Exception as e:  # zecd unreachable, docker missing, bad key: say what, no traceback
        print(f"FAIL: cannot read the chain: {e}", file=sys.stderr)
        return 2
    try:
        return _run(a, chain, slugs, props, network)
    finally:
        close = getattr(chain, "close", None)
        if close:
            close()  # a throwaway --ufvk wallet is removed with its data


def address_checks(chain: Any, addresses: dict[str, str]) -> list[tuple[str, bool, str]]:
    """Does each campaign address belong to the viewing key? Asks the auditor's own wallet
    (zecd ``z_validateaddress`` -> ``ismine``); a fresh wallet from the same UFVK recognises
    every diversified address of the account, also ones it never generated."""
    rpc = getattr(chain, "rpc", None)
    if rpc is None:
        return []
    out = []
    for slug, addr in sorted(addresses.items()):
        try:
            r = rpc.call("z_validateaddress", addr) or {}
        except Exception as e:  # an older zecd without the method: say so, do not guess
            out.append((f"{slug}: address belongs to the viewing key", False, f"cannot check: {str(e)[:80]}"))
            continue
        ok = bool(r.get("isvalid") and r.get("ismine"))
        out.append((f"{slug}: address belongs to the viewing key", ok,
                    f"{addr[:16]}... {'ismine' if ok else 'NOT this key: donations to it would be invisible'}"))
    return out


def zns_checks(names: dict[str, str], addresses: dict[str, str], *, url: str | None = None,
               registry_key: str | None = None, client: Any = None,
               now: float | None = None) -> list[tuple[str, str, str]]:
    """One line per campaign that has a ZNS name: (check, "PASS" | "FAIL" | "WARN", detail).

    WARN means not checked (resolver down, address unknown here): never a PASS, and it does not
    fail the audit. Campaigns without a name produce no line."""
    from .zns import ZnsClient, ZnsNameError, zns_binding

    out = []
    if names and client is None:
        client = ZnsClient(url, check_registry=True) if url else ZnsClient(check_registry=True)
    for slug, name in sorted(names.items()):
        label = f"{slug}: name resolves to the published fund address"
        addr = addresses.get(slug)
        if not addr:
            out.append((label, "WARN", "the published address is not known here: not checked"))
            continue
        try:
            b = zns_binding(name, addr, client.resolve(name), registry_key=registry_key, now=now)
        except ZnsNameError as e:
            out.append((label, "FAIL", str(e)))
            continue
        out.append((label, {"match": "PASS", "mismatch": "FAIL"}.get(b.status, "WARN"), b.detail))
    return out


def ufvk_fingerprint(key: str) -> str:
    """sha256 of the key text, as the page shows it next to the key: compare at a glance."""
    return sha256_hex("".join(key.split()).encode("ascii"))


def _run(a: argparse.Namespace, chain: Any, slugs: list[str], props: list[Proposal], network: str) -> int:
    as_of = a.as_of if a.as_of is not None else int(chain.tip_height())
    if a.cmd == "verify" and a.api and a.as_of is None:
        app_tip = _get_json(a.api.rstrip("/") + "/api/health").get("tip_height")
        if isinstance(app_tip, int) and app_tip <= as_of:
            as_of = app_tip  # compare at the height the app has synced to
        elif isinstance(app_tip, int):
            print(f"note: the app is at {app_tip}, your wallet at {as_of}: wait for your wallet to sync",
                  file=sys.stderr)
    txs = chain.list_transactions()
    hashes: dict[int, str] = {}
    if getattr(a, "review_rules", None):  # the blocks the reviewer draws use: from the export or the node
        from .draw import draw_heights, fetch_block_hashes

        hashes = fetch_block_hashes(chain, draw_heights(props, at_height(txs, as_of), as_of, a.review_rules))
    if a.cmd == "export":
        app = None
        if a.api or a.mock:
            app = api_snapshot(a.api, slugs) if a.api else inprocess_snapshot(slugs)
        doc = export_doc(txs, as_of, slugs, props, network, app, getattr(a, "vote_rules", None),
                         getattr(a, "review_rules", None), hashes, getattr(a, "dispute_rules", None),
                         getattr(a, "ballot_rules", None))
        Path(a.out).write_bytes(canonical_json(doc))
        print(f"{a.out}: {len(doc['rows'])} rows at block {as_of}, rows sha256 {doc['rows_sha256']}"
              + (", with the app's answers" if app else "")
              + f"\ncheck it anywhere, offline: python -m core.audit verify --from-export {a.out}")
        return 0
    res = audit(txs, slugs, props, as_of, require_anchor=a.require_anchor, vote_rules=getattr(a, "vote_rules", None),
                seal_rules=getattr(a, "seal_rules", None), review_rules=getattr(a, "review_rules", None),
                block_hashes=hashes, dispute_rules=getattr(a, "dispute_rules", None),
                dispute_seal=getattr(a, "dispute_seal", None), period_seals=getattr(a, "period_seals", None),
                ballot_rules=getattr(a, "ballot_rules", None))

    if a.cmd == "receipt":
        doc = receipt(res, a.code)
        if doc is None:
            print("not found: no donation with this code on chain", file=sys.stderr)
            return 1
        sys.stdout.buffer.write(canonical_json(doc))
        return 0

    if a.cmd == "report":
        start = a.from_height
        if a.month:
            hs = month_heights(res.rows, a.month)
            if hs is None:
                print(f"no mined rows in {a.month}", file=sys.stderr)
                return 1
            start, end = hs
            res = audit(txs, slugs, props, min(end, as_of), require_anchor=a.require_anchor,
                        vote_rules=getattr(a, "vote_rules", None), seal_rules=getattr(a, "seal_rules", None),
                        review_rules=getattr(a, "review_rules", None), block_hashes=hashes,
                        dispute_rules=getattr(a, "dispute_rules", None), dispute_seal=getattr(a, "dispute_seal", None),
                        period_seals=getattr(a, "period_seals", None), ballot_rules=getattr(a, "ballot_rules", None))
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        for name, data in report_files(res, start, network).items():
            (out / name).write_bytes(data)
        print((out / "SHA256SUMS").read_text(), end="")
        src = "--mock" if a.mock else "--zecd" if a.zecd else f"--ufvk {a.ufvk} --birthday {a.birthday}"
        print(f"heights {start}..{res.as_of}; reproduce: python -m core.audit report {src} --from-height {start} "
              f"--as-of {res.as_of} (same chain data -> same sha256)")
        return 0

    if a.ufvk:
        from .auditor import read_ufvk

        print(f"viewing key sha256 {ufvk_fingerprint(read_ufvk(a.ufvk))} (compare with the fund's page)")
    _print_summary(res, network)
    _print_checks("Invariants (chain rows only):", res.checks)
    lines: list[tuple[str, bool, str]] = []
    addrs_seen: dict[str, str] = {}
    if a.from_export and not a.api:
        app = chain.doc.get("app")
        print(f"offline: export of {network} at block {chain.tip_height()}, rows sha256 {chain.doc['rows_sha256']}")
        if app:
            lines = compare_with_api(res, app["campaigns"], app["proposals"])
            _print_checks("App vs chain (the app's answers stored in the export):", lines)
        else:
            print("\nthe export holds no app answers: only the invariants were checked")
    elif a.api or a.mock:
        summaries, api_props = api_snapshot(a.api, slugs) if a.api else inprocess_snapshot(slugs)
        lines = compare_with_api(res, summaries, api_props)
        addrs = {slug: s["campaign"]["address"] for slug, s in summaries.items() if s and "campaign" in s}
        lines += address_checks(chain, addrs)
        addrs_seen = addrs
        _print_checks(f"App vs chain ({a.api or 'in-process app on its own demo chain'}):", lines)
    if getattr(a, "frost", None):  # each payout next to its 2-of-3 FROST authorization (docs/FROST.md)
        from .frost_auth import audit_lines, load_frost_doc

        try:
            frost_doc = load_frost_doc(a.frost)
        except (OSError, ValueError) as e:
            print(f"FAIL: cannot read the FROST record: {e}", file=sys.stderr)
            return 2
        flines = audit_lines(txs, slugs, props, as_of, frost_doc, network=network)
        _print_checks(f"FROST: each payout of {', '.join(frost_doc.get('campaigns') or [])} and its authorization "
                      f"(group key {str(frost_doc['group']['group_vk'])[:16]}…):", flines)
        lines = lines + flines
    zns: list[tuple[str, str, str]] = []
    if not a.from_export:
        names, fund_addrs, zkey = load_zns(a.fund) if not a.mock else ({}, {}, None)
        if names:
            zns = zns_checks(names, {**fund_addrs, **addrs_seen}, registry_key=zkey)
            _print_zns(zns)
    ok = res.ok and all(x for _, x, _ in lines) and not any(st == "FAIL" for _, st, _ in zns)
    n = len(res.checks) + len(lines) + len(zns)
    warn = sum(1 for _, st, _ in zns if st == "WARN")
    passed = sum(1 for _, x, _ in res.checks + lines if x) + sum(1 for _, st, _ in zns if st == "PASS")
    print(f"\n{'PASS' if ok else 'FAIL'}: {passed}/{n} checks" + (f", {warn} not checked (warning)" if warn else ""))
    return 0 if ok else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
