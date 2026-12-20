"""Donors decide: proposals, votes and a tally anyone can recompute.

The fund publishes spend proposals (campaign, title, amount, recipient,
deadline height). A donor votes with a tiny shielded payment to the fund whose
memo is ``AQ1|<slug>|VOTE|P<id>|<donor_code>|<yes|no>|<level>.<vote_key>``.
The tally uses only data visible with the fund's viewing key (amounts, heights,
memos), so anyone who imports the key can run :func:`tally` and get the same
result. Rules (CONTRACT.md, "Governance"):

1. Weight of a donor code = sum of its *confirmed donations to the proposal's
   campaign* mined at or below the deadline height. Votes, spends and
   donations to other campaigns give no weight.
2. A vote counts only if it is confirmed, mined at or below the deadline, names
   a proposal of the same campaign, and its vote key verifies against the
   donor code (core/votekey.py).
3. Votes are processed block by block (the order inside a block is not visible
   with the viewing key). A verified key must use a higher level than every
   verified key of the same code in earlier blocks, otherwise it is a replay and
   is ignored. Within one block only the code's highest level can count; lower
   levels are ``stale_key``, and if that level appears in transactions with
   different content (a copy) none of them counts. Every verified key, even one
   in a vote that does not count (late, wrong proposal), raises that level.
4. One code = one vote per proposal: the last counted vote wins.
5. After the deadline: approved if yes weight > no weight, rejected otherwise
   ("no_votes" when nobody with weight voted). With a quorum (``quorum_bps``)
   the yes + no weight must reach that share of the weight eligible at the
   deadline, otherwise the status is "no_quorum".
6. The fund pins each proposal's text on chain with an outgoing memo
   ``AQ1|slug|PROP|P<id>|<sha256>`` (an "anchor"; only the spending key can send).
   The FIRST anchor of a (slug, id) binds the text (and so the deadline inside it);
   a later anchor with the same id is a re-pin, listed in ``repins`` and ignored.
   The tally flags ``not_anchored``, ``anchor_mismatch`` (the first anchor names
   another text) and ``anchored_late`` (after the deadline). With ``require_anchor``
   an unanchored or mismatched proposal cannot pass (status "not_anchored").
7. A result is ``finalized`` once the tip is FINALITY_DEPTH blocks past the
   deadline; before that a reorg can still change it.

A code that never received a confirmed donation can never give weight, so its
votes are rejected as ``no_weight`` without the slow key check (votes are
memos anyone can send; this keeps chain spam cheap to process).

Spends may reference a proposal (``AQ1|slug|OUT|P<id>|receipt``); the tally
lists them and flags a spend that is not backed by an approved proposal
(``not_approved``), was mined at or before the deadline (``before_deadline``),
was mined before the result was final, i.e. at or below deadline +
FINALITY_DEPTH (``before_finality``), or goes over its amount
(``over_amount``). Flagged spends do not count toward ``spent_zat``.

A proposal may declare a conflict of interest (``disclosure_*``) and split its
amount into milestones (tranches). Both enter the digest only when set, so the
anchored hash pins them and they cannot be changed silently. A spend names a
milestone with ``AQ1|slug|OUT|P<id>|M<n>|receipt``; the tally reports spent per
milestone, flags ``over_milestone`` when one tranche is paid past its amount,
and flags a spend naming a milestone the proposal does not have
(``unknown_milestone``, not counted).

Optional, after Zcash's Coinholder-Controlled Fund (ZIP 1016): the rule ``zip1016`` per campaign
(:class:`Zip1016Rule`, passed to :func:`tally_all` as ``rules={slug: rule}``). A campaign without
it is tallied exactly as before: VETO and RPT memos and milestone due heights change nothing, and
an abstain vote is not a vote. With it:

* An absolute quorum in zatoshi (yes + no + abstain weight must reach it, replacing
  ``quorum_bps``), simple majority of yes over no, and a public review window: votes mined at or
  below ``review_until`` are ``voted_before_review_end`` and do not count (the proposal gets the
  same flag). ``abstain`` votes count toward the quorum only (``abstain_ignored`` when the rule
  says ``abstain=False``).
* Veto: the fund sends ``AQ1|slug|VETO|P<id>|<sha256 of the reason>`` (outgoing, so only the
  spending key can). The proposal's status becomes ``vetoed``; a spend mined after the veto is
  flagged ``vetoed`` and not counted (spends before it keep their own checks).
* Milestone reports: a milestone may carry ``due_height`` (inside the anchored digest). The
  fund pins the recipient's report with ``AQ1|slug|RPT|P<id>|M<n>|<sha256 of the report>``.
  A spend for M(k+1) mined before a block with the report of Mk (when Mk has a due height) is
  ``paid_without_report`` (not counted); an approved proposal whose milestone has no report by
  its due height is flagged ``milestone_overdue`` (under ZIP 1016 that is the signal to hold a
  new vote: here a new proposal).

Optional, against self-dealing and large holders: the rule :class:`VoteRule` per campaign (passed to
:func:`tally_all` as ``vote_rules={slug: rule}``). A proposal may list ``recipient_codes``: donor codes
the recipient controls, declared by the recipient and pinned inside the anchored digest. Votes from those
codes carry ``self_vote`` and are summed separately in the tally (``self_votes``) in every case; with
``exclude_self_votes`` they get the status ``self_vote`` and do not count. ``weight_cap_zat`` caps the
weight of one donor code (the vote row keeps ``capped_from_zat``). Without a rule and without
``recipient_codes`` the tally and its JSON are exactly as before. Limits: a code the recipient did not
declare cannot be told apart (codes are pseudonymous), and a cap limits one code, not one person:
splitting donations across codes gets around it.

Conflict of interest: a proposal may list ``conflicted_codes``, codes of committee members or voters with a
declared conflict on it, pinned inside the anchored digest like ``recipient_codes``. Their votes carry
``conflict`` and are summed apart (``conflicts``); with ``VoteRule(exclude_conflicted=True)`` they get the
status ``conflict``, do not count, and their weight leaves the eligible weight.

Three-way votes (for / against / abstain, as ZCG votes): ``yes`` is "for" and ``no`` is "against" (readers
also take the words ``for`` and ``against``). ``VoteRule(abstain=True)`` makes an ``abstain`` vote a vote: it
counts as ``abstain_zat`` / ``abstain_voters`` and never toward the majority (approved = for > against);
the quorum is for + against, plus abstain with ``abstain_in_quorum=True``. Without it an abstain is no vote,
as before.

Delegation, one level, revocable (``VoteRule(delegation=True)``): a donor sends
``AQ1|slug|DELEG|<code>|<delegate code or none>|<level>.<key>``. It reveals a key of the code's chain like a
vote (so only the owner can delegate), and the key rules above apply to votes and DELEG memos together. For a
proposal, the code's last DELEG of the campaign mined at or below the deadline decides (``none`` revokes;
later ones change nothing). The delegator's weight joins the delegate's own counted vote on that proposal; a
counted vote of the delegator overrides its delegation; weight handed to a delegate never travels on to the
delegate's own delegate (no chains). ``Tally.delegation`` lists what each active delegation did. Without the
rule DELEG memos hand over nothing, but their keys still raise the code's level (a revealed key can never
be reused in a vote).

Paid only after a sealed report (optional campaign rule ``milestone_needs_seal``, passed to :func:`tally_all` as
``seal_rules={slug: check}``): a milestone payout counts only if its receipt names the Mör seal of the
milestone's report, ``MOR1:<seal txid>:<document commitment>`` (:func:`seal_reference`), and ``check`` (in
practice :class:`core.audit_seal.MorSeals`, offline, from Mör proof files and the sealer's exported seal
transactions) confirms it. Otherwise the spend is flagged ``paid_without_sealed_report`` and not counted, like a
spend after a veto; the entry carries ``seal`` with the reason. Without the rule nothing changes. Docs:
docs/SEALED_MILESTONES.md.

Disputes after a payout (optional campaign rule ``dispute_window``, :class:`DisputeRule`, passed to :func:`tally_all` as
``dispute_rules={slug: rule}``; logic in core/disputes.py, docs/DISPUTES.md): within ``blocks`` after a payout, the
campaign's donors may send ``AQ1|slug|DISPUTE|P<id>|<code>|<reason>|<level>.<key>`` (a key of their chain, like a vote).
Disputing weight that reaches the threshold marks the payout ``disputed``; the proposal's later payouts are held
(``paid_during_dispute``, not counted) until a committee member sends ``AQ1|slug|RESOLVE|P<id>|<code>|uphold|...``
naming a verified Mör seal of the written reasoning; after ``reverse`` they stay held (``paid_after_reverse``). The
approval and the votes are never changed: disputes and resolutions are added next to them. DISPUTE and RESOLVE memos
reveal keys, so they raise the code's key level for votes and delegations too (a copied key cannot become a vote).

Payouts cite the last seal (optional campaign rule ``payout_needs_period_seal``, :class:`PeriodSealRule`, passed to
:func:`tally_all` as ``period_seals={slug: check}``, in practice :class:`core.audit_seal.PeriodSeals`): once a
reporting period (block heights ``from``..``to``, as ``python -m tools quarterly --from --to``) has ended, every
payout mined above ``to`` must end its receipt with ``SEAL:<seal txid>:<manifest root>`` (core.memo.period_seal_word),
the Mör seal of that period's public outputs, mined before the payout. Otherwise the spend is flagged
``paid_without_period_seal`` and not counted; the entry carries ``period_seal`` with the reason. Docs: docs/SEALING.md.

Sealed votes (optional campaign rule ``secret_ballot``, :class:`SecretBallotRule`, passed to :func:`tally_all` as
``ballot_rules={slug: rule}``; memos and audit lines in core/ballot.py): donors commit ``VCOMMIT`` (sha256 of the
choice and a salt) until the deadline and open it with ``VREVEAL`` in the ``reveal_blocks`` after it; only opened
commitments count, plain votes are ``unsealed``, and the proposal stays open until the reveal window closes. Nobody
sees a choice or the running tally before the deadline. Without the rule nothing changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import votekey
from .ballot import REVEAL_FLAGS, REVEALED, SECRET_BALLOT, commitment as ballot_commitment, parse_commit_memo, \
    parse_reveal_memo
from .memo import (CHOICE_ALIASES, MemoError, anchor_memo, normalize_donor_code, parse_dispute_memo, parse_memo,
                   parse_period_seal, vote_memo)
from .models import Campaign, LedgerTx, Proposal, pool_is_transparent
from .zip321 import payment_uri

VOTE_AMOUNT_ZAT = 10_000  # 0.0001 ZEC: the vote is a real (tiny) donation, so its coins are counted as raised
FINALITY_DEPTH = 10  # same as core.sync.REORG_MARGIN: deeper reorgs are not expected
MAX_MILESTONES = 12
DISCLOSURE_MAX_CHARS = 600
_MILESTONE_RE = re.compile(r"^[Mm]([1-9][0-9]?)[ \t]*\|[ \t]*(.*)$", re.S)
ZIP1016_MAINNET_QUORUM_ZAT = 420_000 * 100_000_000  # ZIP 1016: 420,000 ZEC must take part on mainnet
# Statuses and flags that only a zip1016 rule produces. The app, the page and the bot do not pass a rule yet,
# so they never meet these values (the page's labels cover the default rules); once the app applies the rule,
# web/i18n.js needs a label for each (docs/GOVERNANCE_FIT.md, "ZIP 1016 in small").
VOTED_EARLY, ABSTAIN_IGNORED = "voted_before_review_end", "abstain_ignored"  # vote statuses
VETOED = "vetoed"  # proposal status and spend flag
PAID_WITHOUT_REPORT, MILESTONE_OVERDUE = "paid_without_report", "milestone_overdue"  # flags
ZIP1016_ONLY = (VOTED_EARLY, ABSTAIN_IGNORED, VETOED, PAID_WITHOUT_REPORT, MILESTONE_OVERDUE)
SEALED, NOT_REVEALED, UNSEALED = "sealed", "not_revealed", "unsealed"  # vote statuses under secret_ballot only
SELF_VOTE = "self_vote"  # vote status under VoteRule(exclude_self_votes=True), and the row flag of any self vote
CONFLICT = "conflict"  # vote status under VoteRule(exclude_conflicted=True), and the row flag of a conflicted voter
MAX_RECIPIENT_CODES = 50
MILESTONE_NEEDS_SEAL = "milestone_needs_seal"  # the campaign rule's name (fund file, CLI, docs)
PAID_WITHOUT_SEAL = "paid_without_sealed_report"  # spend flag under it
_SEAL_REF_RE = re.compile(r"(?:^|\s)MOR1:([0-9a-f]{64}):([0-9a-f]{64})(?=\s|$)")
DISPUTE_WINDOW = "dispute_window"  # the campaign rule's name (fund file, export, docs/DISPUTES.md)
DISPUTED = "disputed"  # proposal flag: a payout's disputing weight reached the threshold
PAID_DURING_DISPUTE = "paid_during_dispute"  # spend flag: paid while a dispute of an earlier payout was open
PAID_AFTER_REVERSE = "paid_after_reverse"  # spend flag: paid after the committee reversed an earlier payout
DISPUTE_MAX_BLOCKS = 100_000
PAYOUT_NEEDS_PERIOD_SEAL = "payout_needs_period_seal"  # the campaign rule's name (fund file, CLI, docs/SEALING.md)
PAID_WITHOUT_PERIOD_SEAL = "paid_without_period_seal"  # spend flag under it
_PERIOD_LABEL_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,31}$")


def seal_reference(note: str) -> tuple[str, str] | None:
    """``(seal txid, document commitment)`` named in a spend's receipt as ``MOR1:<txid>:<sha256>`` (lower-case hex,
    a word of its own); None when the receipt names no seal. The first such word counts."""
    m = _SEAL_REF_RE.search(note or "")
    return (m.group(1), m.group(2)) if m else None


def seal_receipt(txid: str, commitment: str, text: str = "") -> str:
    """A receipt text that names a seal, for ``core.memo.spend_memo(..., milestone=n)``."""
    ref = f"MOR1:{txid.strip().lower()}:{commitment.strip().lower()}"
    if not seal_reference(ref):
        raise ValueError("seal txid and commitment must be 64 hex characters each")
    return f"{ref} {text}".strip()


@dataclass(frozen=True)
class VoteRule:
    """A campaign rule against self-dealing and large holders, and for three-way votes (all off by default).

    ``exclude_self_votes``: votes from a proposal's declared ``recipient_codes`` do not count.
    ``weight_cap_zat``: the most weight one donor code can give (0: no cap). It caps a code, not a person.
    ``abstain``: an ``abstain`` vote is a vote (for / against / abstain, as ZCG votes): it is counted and shown
    as abstain, never toward the majority (approved = for weight > against weight).
    ``abstain_in_quorum``: abstain weight also counts toward the quorum (needs ``abstain``).
    ``exclude_conflicted``: votes from a proposal's declared ``conflicted_codes`` do not count.
    ``delegation``: DELEG memos of this campaign hand a code's weight to a delegate (one level, revocable).
    """

    exclude_self_votes: bool = False
    weight_cap_zat: int = 0
    abstain: bool = False
    abstain_in_quorum: bool = False
    exclude_conflicted: bool = False
    delegation: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.weight_cap_zat, bool) or not isinstance(self.weight_cap_zat, int) or self.weight_cap_zat < 0:
            raise ValueError("weight_cap_zat must be a non-negative integer")
        if self.abstain_in_quorum and not self.abstain:
            raise ValueError("abstain_in_quorum needs abstain=True")

    def cap(self, w: int) -> int:
        return min(w, self.weight_cap_zat) if self.weight_cap_zat else w

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"exclude_self_votes": self.exclude_self_votes, "weight_cap_zat": self.weight_cap_zat}
        for k in _RULE_OPTIONAL:  # the newer switches appear only when on, so older outputs stay byte-identical
            if getattr(self, k):
                d[k] = getattr(self, k)
        return d


_RULE_OPTIONAL = ("abstain", "abstain_in_quorum", "exclude_conflicted", "delegation")


@dataclass
class RecipientProposal(Proposal):
    """A proposal with declared codes, both part of the anchored digest: ``recipient_codes``, the donor codes
    its recipient controls, and ``conflicted_codes``, codes of committee members or voters who declared a
    conflict of interest on it (or were declared conflicted by the fund)."""

    recipient_codes: list[str] = field(default_factory=list)
    conflicted_codes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = super().to_dict()
        for k in ("recipient_codes", "conflicted_codes"):  # only when declared: older outputs stay byte-identical
            if not d.get(k):
                d.pop(k, None)
        return d


def recipient_codes(p: Proposal) -> frozenset[str]:
    return frozenset(getattr(p, "recipient_codes", None) or ())


def conflicted_codes(p: Proposal) -> frozenset[str]:
    return frozenset(getattr(p, "conflicted_codes", None) or ())


def check_recipient_codes(raw: Any, name: str = "recipient_codes") -> list[str]:
    """Validate a proposal's ``recipient_codes`` (or ``conflicted_codes``): donor codes, normalized, without
    repeats, sorted."""
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_RECIPIENT_CODES:
        raise ValueError(f"{name} must be a list of at most {MAX_RECIPIENT_CODES} donor codes")
    try:
        return sorted({normalize_donor_code(c) for c in raw})
    except MemoError:
        raise ValueError(f"{name} must hold donor codes (8 characters)") from None


@dataclass(frozen=True)
class Zip1016Rule:
    """A campaign rule after ZIP 1016: absolute quorum, simple majority, a public review window first.

    ``quorum_zat``: yes + no + abstain weight that must take part (absolute, not a share).
    ``review_until``: votes mined at or below this height are early (``voted_before_review_end``).
    ``abstain``: whether ``abstain`` votes count toward the quorum.
    """

    quorum_zat: int
    review_until: int
    abstain: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"name": "zip1016", "quorum_zat": self.quorum_zat, "review_until": self.review_until,
                "abstain": self.abstain}


@dataclass(frozen=True)
class DisputeRule:
    """Optional campaign rule ``dispute_window`` (off by default; docs/DISPUTES.md, logic core/disputes.py).

    ``blocks``: a payout can be disputed in the blocks after it, up to its height + ``blocks``.
    ``committee``: codes (donor-code format, each with its own vote-key chain) whose RESOLVE memos count.
    ``threshold_bps`` / ``threshold_zat``: disputing weight that marks the payout ``disputed``: at least
    ``threshold_zat`` and at least ``threshold_bps`` of the campaign's donated weight at the payout's height
    (each code capped by the campaign's ``VoteRule.weight_cap_zat`` when there is one). One of them must be set.
    """

    blocks: int
    committee: tuple[str, ...]
    threshold_bps: int = 0
    threshold_zat: int = 0

    def __post_init__(self) -> None:
        codes = check_recipient_codes(list(self.committee), "committee")
        if not codes:
            raise ValueError("committee must list at least one code")
        object.__setattr__(self, "committee", tuple(codes))
        for name, lo, hi in (("blocks", 1, DISPUTE_MAX_BLOCKS), ("threshold_bps", 0, 10_000),
                             ("threshold_zat", 0, 21_000_000 * 100_000_000)):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise ValueError(f"{name} must be an integer from {lo} to {hi}")
        if not (self.threshold_bps or self.threshold_zat):
            raise ValueError("set threshold_bps or threshold_zat (or both)")

    def threshold(self, eligible_zat: int) -> int:
        """Disputing weight needed for a payout when ``eligible_zat`` could dispute it (at least 1 zatoshi)."""
        return max(1, self.threshold_zat, -(-eligible_zat * self.threshold_bps // 10_000))

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"blocks": self.blocks, "committee": list(self.committee)}
        for k in ("threshold_bps", "threshold_zat"):
            if getattr(self, k):
                d[k] = getattr(self, k)
        return d

    @classmethod
    def from_dict(cls, raw: Any, where: str = DISPUTE_WINDOW) -> "DisputeRule":
        """From a fund file or an export: ``{"blocks": n, "committee": [...], "threshold_bps": b, "threshold_zat": z}``."""
        keys = {"blocks", "committee", "threshold_bps", "threshold_zat"}
        if not isinstance(raw, dict) or set(raw) - keys:
            raise ValueError(f"{where} must be an object with blocks, committee, threshold_bps and/or threshold_zat")
        if not isinstance(raw.get("committee"), list):
            raise ValueError(f"{where}.committee must be a list of codes")
        try:
            return cls(blocks=raw.get("blocks"), committee=tuple(raw["committee"]),
                       threshold_bps=raw.get("threshold_bps", 0), threshold_zat=raw.get("threshold_zat", 0))
        except (TypeError, ValueError) as e:
            raise ValueError(f"{where}: {e}") from None


@dataclass(frozen=True)
class PeriodSealRule:
    """Optional campaign rule ``payout_needs_period_seal`` (off by default; docs/SEALING.md, logic core/audit_seal.py).

    ``periods``: the reporting periods ``(label, from_height, to_height)``, boundaries inclusive as
    ``python -m tools quarterly --from H --to H`` takes them; ``label`` is the folder of the period's seal under
    ``docs/seals/`` (e.g. ``2026-Q4``). Periods do not overlap. A payout mined above a period's ``to`` must cite
    the seal of the last such period; the periods are declared here, not read from the seals, so a period the
    fund never sealed still counts as ended.
    """

    periods: tuple[tuple[str, int, int], ...]

    def __post_init__(self) -> None:
        out = []
        for p in self.periods:
            if not isinstance(p, (tuple, list)) or len(p) != 3:
                raise ValueError("a period is (label, from_height, to_height)")
            label, lo, hi = p
            if not isinstance(label, str) or not _PERIOD_LABEL_RE.match(label):
                raise ValueError(f"period label {label!r}: 1-32 characters of A-Z a-z 0-9 . _ -")
            if any(isinstance(v, bool) or not isinstance(v, int) for v in (lo, hi)) or not 0 <= lo <= hi:
                raise ValueError(f"period {label}: from and to must be block heights with from <= to")
            out.append((label, lo, hi))
        if not out:
            raise ValueError("periods must list at least one period")
        out.sort(key=lambda p: p[1])
        if len({p[0] for p in out}) != len(out):
            raise ValueError("two periods with the same label")
        for a, b in zip(out, out[1:]):
            if b[1] <= a[2]:
                raise ValueError(f"periods {a[0]} and {b[0]} overlap")
        object.__setattr__(self, "periods", tuple(out))

    def ended(self, height: int) -> list[tuple[str, int, int]]:
        """The periods that ended below ``height`` (their ``to`` < height), oldest first."""
        return [p for p in self.periods if p[2] < height]

    def to_dict(self) -> dict[str, Any]:
        return {"periods": [{"period": lb, "from": lo, "to": hi} for lb, lo, hi in self.periods]}

    @classmethod
    def from_dict(cls, raw: Any, where: str = PAYOUT_NEEDS_PERIOD_SEAL) -> "PeriodSealRule":
        """From a fund file: ``{"periods": [{"period": "2026-Q4", "from": H1, "to": H2}, ...]}``."""
        if not isinstance(raw, dict) or set(raw) != {"periods"} or not isinstance(raw["periods"], list):
            raise ValueError(f"{where} must be an object with a list periods")
        try:
            rows = []
            for p in raw["periods"]:
                if not isinstance(p, dict) or set(p) != {"period", "from", "to"}:
                    raise ValueError("each period is {period, from, to}")
                rows.append((p["period"], p["from"], p["to"]))
            return cls(periods=tuple(rows))
        except (TypeError, ValueError) as e:
            raise ValueError(f"{where}: {e}") from None


@dataclass(frozen=True)
class SecretBallotRule:
    """Optional campaign rule ``secret_ballot`` (off by default; core/ballot.py, docs/GOVERNANCE_FIT.md).

    ``reveal_blocks``: reveals count in blocks deadline+1 .. deadline+``reveal_blocks``; the proposal's result (and
    any payout) waits for the window to close.
    """

    reveal_blocks: int

    def __post_init__(self) -> None:
        v = self.reveal_blocks
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= DISPUTE_MAX_BLOCKS:
            raise ValueError(f"reveal_blocks must be an integer from 1 to {DISPUTE_MAX_BLOCKS}")

    def to_dict(self) -> dict[str, Any]:
        return {"reveal_blocks": self.reveal_blocks}

    @classmethod
    def from_dict(cls, raw: Any, where: str = SECRET_BALLOT) -> "SecretBallotRule":
        """From a fund file or an export: ``{"reveal_blocks": n}``."""
        if not isinstance(raw, dict) or set(raw) != {"reveal_blocks"}:
            raise ValueError(f"{where} must be an object with reveal_blocks")
        try:
            return cls(reveal_blocks=raw["reveal_blocks"])
        except (TypeError, ValueError) as e:
            raise ValueError(f"{where}: {e}") from None


REVIEW_DRAW = "review_draw"  # campaign rule name (fund file, export, docs/REVIEW_DRAW.md)
REVIEW_COMMIT_REVEAL = "review_commit_reveal"  # its optional sealed-opinion part
REVIEW_DRAW_MAX_K = 25


@dataclass(frozen=True)
class ReviewDrawRule:
    """Optional campaign rule ``review_draw``: who may review a proposal is drawn from a future block hash.

    ``committee``: the reviewers' codes (donor-code format; each reviewer authenticates with its vote-key chain).
    ``k``: how many are drawn per proposal. ``delay``: the draw uses the hash of block H + delay, H being the block
    of the proposal's first anchor (nobody knows that hash when the proposal is pinned). A code in the proposal's
    ``conflicted_codes`` or ``recipient_codes`` is never drawn.
    ``commit_blocks`` > 0 turns on ``review_commit_reveal``: reviewers first commit to sha256 of their opinion and a
    salt (blocks H+delay+1 .. H+delay+commit_blocks), then reveal within ``reveal_blocks`` after the commit phase.
    Logic and checks: core/draw.py; docs/REVIEW_DRAW.md.
    """

    committee: tuple[str, ...]
    k: int
    delay: int = 6
    commit_blocks: int = 0
    reveal_blocks: int = 0

    def __post_init__(self) -> None:
        codes = check_recipient_codes(list(self.committee), "committee")
        if not codes:
            raise ValueError("committee must list at least one code")
        object.__setattr__(self, "committee", tuple(codes))
        for name, lo in (("k", 1), ("delay", 1), ("commit_blocks", 0), ("reveal_blocks", 0)):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v < lo:
                raise ValueError(f"{name} must be an integer >= {lo}")
        if self.k > min(len(codes), REVIEW_DRAW_MAX_K):
            raise ValueError(f"k must be at most the committee size and {REVIEW_DRAW_MAX_K}")
        if bool(self.commit_blocks) != bool(self.reveal_blocks):
            raise ValueError("review_commit_reveal needs both commit_blocks and reveal_blocks")

    @property
    def commit_reveal(self) -> bool:
        return self.commit_blocks > 0

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"committee": list(self.committee), "k": self.k, "delay": self.delay}
        if self.commit_reveal:
            d[REVIEW_COMMIT_REVEAL] = {"commit_blocks": self.commit_blocks, "reveal_blocks": self.reveal_blocks}
        return d

    @classmethod
    def from_dict(cls, raw: Any, where: str = REVIEW_DRAW) -> "ReviewDrawRule":
        """From a fund file or an export: ``{"committee": [...], "k": n, "delay": d,
        "review_commit_reveal": {"commit_blocks": c, "reveal_blocks": r}}`` (the last key optional)."""
        if not isinstance(raw, dict) or set(raw) - {"committee", "k", "delay", REVIEW_COMMIT_REVEAL}:
            raise ValueError(f"{where} must be an object with committee, k, delay[, {REVIEW_COMMIT_REVEAL}]")
        cr = raw.get(REVIEW_COMMIT_REVEAL) or {}
        if not isinstance(cr, dict) or set(cr) - {"commit_blocks", "reveal_blocks"}:
            raise ValueError(f"{where}.{REVIEW_COMMIT_REVEAL} must hold commit_blocks and reveal_blocks")
        if not isinstance(raw.get("committee"), list):
            raise ValueError(f"{where}.committee must be a list of codes")
        try:
            return cls(committee=tuple(raw["committee"]), k=raw.get("k"), delay=raw.get("delay", 6),
                       commit_blocks=cr.get("commit_blocks", 0), reveal_blocks=cr.get("reveal_blocks", 0))
        except (TypeError, ValueError) as e:
            raise ValueError(f"{where}: {e}") from None


@dataclass
class VoteRow:
    txid: str
    donor_code: str
    choice: str
    level: int
    block_height: int | None
    weight_zat: int
    status: str  # counted | replaced | pending | late | stale_key | bad_key | no_weight | wrong_campaign | unknown_proposal
    proposal_id: int
    self_vote: bool = False  # the code is one of the proposal's declared recipient_codes
    capped_from_zat: int = 0  # the weight before VoteRule.weight_cap_zat, when the cap cut it
    conflict: bool = False  # the code is one of the proposal's declared conflicted_codes
    delegated_zat: int = 0  # part of weight_zat that delegators handed to this code (VoteRule.delegation)
    delegators: int = 0  # how many codes' weight that is
    ballot: bool = False  # a sealed vote (VCOMMIT) under the rule secret_ballot; choice "sealed" until opened

    def to_dict(self) -> dict[str, Any]:
        d = self.__dict__.copy()
        # the optional keys appear only when used, so older outputs stay byte-identical
        for k in ("self_vote", "capped_from_zat", "conflict", "delegated_zat", "delegators", "ballot"):
            if not d[k]:
                d.pop(k)
        return d


@dataclass
class Tally:
    proposal: Proposal
    tip_height: int
    status: str  # open | approved | rejected | no_votes | no_quorum | not_anchored
    blocks_left: int
    yes_zat: int = 0
    no_zat: int = 0
    yes_voters: int = 0
    no_voters: int = 0
    eligible_zat: int = 0  # weight of all codes that could vote now
    votes: list[VoteRow] = field(default_factory=list)
    spends: list[dict[str, Any]] = field(default_factory=list)
    spent_zat: int = 0
    flags: list[str] = field(default_factory=list)
    quorum_zat: int = 0  # weight that must take part (0: no quorum)
    anchor: dict[str, Any] | None = None  # first on-chain anchor of this proposal: it binds
    repins: list[dict[str, Any]] = field(default_factory=list)  # later anchors of the same id, ignored
    finalized: bool = False  # tip is FINALITY_DEPTH blocks past the deadline
    milestones: list[dict[str, Any]] = field(default_factory=list)  # each with n and spent_zat
    rule: Zip1016Rule | None = None  # the campaign's zip1016 rule, if any
    abstain_zat: int = 0
    abstain_voters: int = 0
    veto: dict[str, Any] | None = None  # first on-chain veto of this proposal
    vote_rule: VoteRule | None = None  # the campaign's VoteRule, if any
    self_votes: dict[str, Any] | None = None  # votes of the declared recipient codes, when the proposal has any
    conflicts: dict[str, Any] | None = None  # votes of the declared conflicted codes, when the proposal has any
    delegation: dict[str, Any] | None = None  # under VoteRule.delegation: what each active delegation did
    disputes: dict[str, Any] | None = None  # under the campaign rule dispute_window (core/disputes.py)
    ballot: dict[str, Any] | None = None  # under the campaign rule secret_ballot (core/ballot.py)

    def to_dict(self) -> dict[str, Any]:
        d = self._base_dict()
        if self.vote_rule is not None:
            d["vote_rule"] = self.vote_rule.to_dict()
        if self.self_votes is not None:
            d["self_votes"] = self.self_votes
        if self.conflicts is not None:
            d["conflicts"] = self.conflicts
        if self.delegation is not None:
            d["delegation"] = self.delegation
        # keys of the optional ZIP 1016 features appear only when used, so older outputs stay byte-identical
        if self.rule is not None:
            d.update(rule=self.rule.to_dict(), abstain_zat=self.abstain_zat, abstain_voters=self.abstain_voters)
        elif self.vote_rule is not None and self.vote_rule.abstain:
            d.update(abstain_zat=self.abstain_zat, abstain_voters=self.abstain_voters)
        if self.veto is not None:
            d["veto"] = self.veto
        if self.repins:
            d["repins"] = self.repins
        if self.disputes is not None:
            d["disputes"] = self.disputes
        if self.ballot is not None:
            d["ballot"] = self.ballot
        return d

    def _base_dict(self) -> dict[str, Any]:
        p = self.proposal.to_dict()
        p["digest"] = proposal_digest(self.proposal)
        return {
            "proposal": p,
            "tip_height": self.tip_height,
            "status": self.status,
            "blocks_left": self.blocks_left,
            "yes_zat": self.yes_zat,
            "no_zat": self.no_zat,
            "yes_voters": self.yes_voters,
            "no_voters": self.no_voters,
            "eligible_zat": self.eligible_zat,
            "quorum_zat": self.quorum_zat,
            "votes": [v.to_dict() for v in self.votes],
            "spends": self.spends,
            "spent_zat": self.spent_zat,
            "flags": self.flags,
            "anchor": self.anchor,
            # what the fund sends to its own address to pin this text on chain
            "anchor_memo": anchor_memo(self.proposal.campaign_slug, self.proposal.id, p["digest"]),
            "finalized": self.finalized,
            "milestones": self.milestones,
        }


def proposal_digest(p: Proposal) -> str:
    """sha256 of the proposal's canonical JSON, so copies of the text can be compared.

    ``quorum_bps``, ``disclosure_*``, ``milestones``, ``recipient_codes``, ``conflicted_codes`` and ``arguments`` enter the
    digest only when set, so digests of proposals published before they existed do not change.
    """
    doc = {k: v for k, v in p.to_dict().items() if k != "created_at"}
    for k in ("quorum_bps", "disclosure_kk", "disclosure_ru", "disclosure_en", "milestones", "recipient_codes",
              "conflicted_codes", "arguments"):
        if not doc.get(k):
            doc.pop(k, None)
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _order(t: LedgerTx) -> tuple[int, str]:
    return (t.block_height if t.block_height is not None else 1 << 62, t.txid)


def _confirmed(t: LedgerTx) -> bool:
    return t.block_height is not None and t.confirmations > 0


def unique_rows(ledger: Iterable[LedgerTx]) -> list[LedgerTx]:
    """The ledger with each (txid, direction) once (the first copy): a source that lists the same
    transaction twice (a rescan, a broken or hostile adapter) must not count its donation twice."""
    seen: set[tuple[str, str]] = set()
    out = []
    for t in ledger:
        if (t.txid, t.direction) not in seen:
            seen.add((t.txid, t.direction))
            out.append(t)
    return out


def weights(ledger: Iterable[LedgerTx], campaign_slug: str, max_height: int | None = None) -> dict[str, int]:
    """donor_code -> confirmed donations to ``campaign_slug`` at height <= max_height (each txid once)."""
    w: dict[str, int] = {}
    for t in unique_rows(ledger):
        if t.direction != "in" or not _confirmed(t) or pool_is_transparent(t.pool):
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind != "donation" or pm.campaign_slug != campaign_slug or pm.donor_code is None:
            continue
        if max_height is not None and t.block_height > max_height:
            continue
        w[pm.donor_code] = w.get(pm.donor_code, 0) + t.amount_zat
    return w


def _vote_txs(ledger: Iterable[LedgerTx]) -> list[tuple[LedgerTx, Any]]:
    """Incoming memos that reveal a vote key: votes, delegations, disputes, resolutions and sealed votes (VCOMMIT) (all
    raise the code's key level, so a key revealed in any of them can never be reused in another)."""
    out = []
    for t in ledger:
        if t.direction != "in" or pool_is_transparent(t.pool):  # no memo field on a transparent output
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind in ("vote", "deleg"):
            out.append((t, pm))
        elif pm.kind == "foreign" and pm.campaign_slug is not None:
            dm = parse_dispute_memo(t.memo_raw) or parse_commit_memo(t.memo_raw)
            if dm is not None:
                out.append((t, dm))
    out.sort(key=lambda x: _order(x[0]))
    return out


def _vote_rows(votes: list[tuple[LedgerTx, Any]], donors: set[str]) -> list[tuple[LedgerTx, Any, VoteRow]]:
    """Each vote with its key status, in chain order; status "" = passed the key rules, judge it further.

    The viewing key shows a vote's block height and txid, not its position inside the block, so a
    block is judged as a whole. Per donor code and block, only the highest verified level that is
    above every level of earlier blocks can count: anyone who reads a key can hash it down to every
    lower level, so a lower level in the same block proves nothing and is ``stale_key``. If that
    highest level appears in several transactions with different content (proposal, campaign or
    choice), it is a copy and none of them counts (all ``stale_key``); identical copies count once
    (the lowest txid). Every verified key, even one that does not count, raises the code's level.
    """
    rows = [(t, pm, VoteRow(t.txid, pm.donor_code, pm.choice, pm.vote_level, t.block_height, 0, "",
                            pm.proposal_id)) for t, pm in votes]
    blocks: dict[int, list[tuple[Any, VoteRow]]] = {}
    for t, pm, row in rows:
        if not _confirmed(t):
            row.status = "pending"
        elif pm.donor_code not in donors:
            row.status = "no_weight"  # never donated: cannot count, skip the slow PBKDF2 check
        elif not votekey.verify(pm.vote_key, pm.vote_level, pm.donor_code):
            row.status = "bad_key"
        else:
            blocks.setdefault(t.block_height, []).append((pm, row))
    top_level: dict[str, int] = {}
    for height in sorted(blocks):
        by_code: dict[str, list[tuple[Any, VoteRow]]] = {}
        for pm, row in blocks[height]:
            by_code.setdefault(pm.donor_code, []).append((pm, row))
        for code, items in by_code.items():
            best = max(pm.vote_level for pm, _ in items)
            if best <= top_level.get(code, -1):
                for _, row in items:
                    row.status = "stale_key"
                continue
            top_level[code] = best
            tops = [(pm, row) for pm, row in items if pm.vote_level == best]
            one = len({(pm.kind, pm.campaign_slug, pm.proposal_id, pm.choice, pm.delegate_code, pm.text)
                       for pm, _ in tops}) == 1
            for pm, row in items:
                if not (one and row is tops[0][1]):
                    row.status = "stale_key"
    return rows


def _donor_codes(ledger: Iterable[LedgerTx]) -> set[str]:
    """Codes that received at least one confirmed donation (any campaign, any height), plus the codes a
    confirmed DELEG memo of such a code names: a delegate may vote without donating (its own weight is 0)."""
    out: set[str] = set()
    named: set[tuple[str, str]] = set()
    for t in ledger:
        if t.direction == "in" and _confirmed(t):
            pm = parse_memo(t.memo_raw)
            if pm.kind == "donation" and pm.donor_code:
                out.add(pm.donor_code)
            elif pm.kind == "deleg" and pm.delegate_code:
                named.add((pm.donor_code, pm.delegate_code))
    return out | {to for frm, to in named if frm in out}


def key_levels(ledger: Iterable[LedgerTx], *, include_pending: bool = True) -> dict[str, int]:
    """donor_code -> highest verified key level seen on chain (pending votes too by default).

    A donor's next vote must use a higher level than this. Codes without any
    confirmed donation are skipped: they cannot vote, so their levels do not matter.
    """
    ledger = list(ledger)
    donors = _donor_codes(ledger)
    top: dict[str, int] = {}
    for t, pm in _vote_txs(ledger):
        if not include_pending and not _confirmed(t):
            continue
        if pm.donor_code in donors and votekey.verify(pm.vote_key, pm.vote_level, pm.donor_code):
            top[pm.donor_code] = max(top.get(pm.donor_code, -1), pm.vote_level)
    return top


def anchors(ledger: Iterable[LedgerTx]) -> dict[tuple[str, int], list[dict[str, Any]]]:
    """(campaign_slug, proposal_id) -> confirmed anchors sent by the fund, in chain order."""
    out: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for t in sorted(ledger, key=_order):
        if t.direction != "out" or not _confirmed(t):
            continue  # an "in" anchor could come from anyone; only the spending key can send "out"
        pm = parse_memo(t.memo_raw)
        if pm.kind == "anchor":
            out.setdefault((pm.campaign_slug, pm.proposal_id), []).append(
                {"txid": t.txid, "block_height": t.block_height, "digest": pm.text})
    return out


def _fund_notes(ledger: Iterable[LedgerTx], kind: str) -> dict[tuple, list[dict[str, Any]]]:
    """Confirmed outgoing memos of ``kind`` ("veto" | "report"), keyed by (slug, proposal[, milestone])."""
    out: dict[tuple, list[dict[str, Any]]] = {}
    for t in sorted(ledger, key=_order):
        if t.direction != "out" or not _confirmed(t):
            continue  # like anchors: only the spending key can send "out"
        pm = parse_memo(t.memo_raw)
        if pm.kind == kind:
            key = (pm.campaign_slug, pm.proposal_id) + ((pm.milestone,) if kind == "report" else ())
            out.setdefault(key, []).append({"txid": t.txid, "block_height": t.block_height, "digest": pm.text})
    return out


def vetoes(ledger: Iterable[LedgerTx]) -> dict[tuple[str, int], list[dict[str, Any]]]:
    """(campaign_slug, proposal_id) -> confirmed vetoes sent by the fund, in chain order."""
    return _fund_notes(ledger, "veto")


def reports(ledger: Iterable[LedgerTx]) -> dict[tuple[str, int, int], list[dict[str, Any]]]:
    """(campaign_slug, proposal_id, milestone) -> confirmed milestone reports pinned by the fund, in chain order."""
    return _fund_notes(ledger, "report")


def tally_all(
    proposals: Iterable[Proposal], ledger: Iterable[LedgerTx], tip_height: int, *, require_anchor: bool = False,
    rules: dict[str, Zip1016Rule] | None = None, vote_rules: dict[str, VoteRule] | None = None,
    seal_rules: dict[str, Any] | None = None, dispute_rules: dict[str, DisputeRule] | None = None,
    dispute_seal: Any = None, period_seals: dict[str, Any] | None = None,
    ballot_rules: dict[str, SecretBallotRule] | None = None,
) -> dict[int, Tally]:
    """Tally every proposal at once from the fund's ledger (all campaigns, all rows, each txid once).

    ``rules``: optional ``{campaign_slug: Zip1016Rule}``; campaigns without one keep the default rules.
    ``vote_rules``: optional ``{campaign_slug: VoteRule}`` (self votes excluded, weight cap per code).
    ``seal_rules``: optional ``{campaign_slug: check}``, the rule ``milestone_needs_seal``. ``check(proposal_id,
    milestone, ref, height)`` gets the receipt's :func:`seal_reference` (or None) and the spend's height and
    returns a dict with ``ok`` (bool) and ``why``; a milestone payout without ``ok`` is ``paid_without_sealed_report``.
    ``dispute_rules``: optional ``{campaign_slug: DisputeRule}`` (rule ``dispute_window``); ``dispute_seal`` checks the
    seal a resolution names (in practice :class:`core.audit_seal.MorSeals`: its ``verify(ref, height)``; or a callable
    with those arguments). Without it every resolution is unsealed.
    ``period_seals``: optional ``{campaign_slug: check}``, the rule ``payout_needs_period_seal``. ``check(ref, height)``
    gets the receipt's :func:`core.memo.parse_period_seal` (or None) and the spend's height; it returns None when no
    period has ended below that height, else a dict with ``ok`` and ``why``; without ``ok`` the payout is
    ``paid_without_period_seal``.
    ``ballot_rules``: optional ``{campaign_slug: SecretBallotRule}``, the rule ``secret_ballot`` (core/ballot.py): only
    commitments opened after the deadline count, and the proposal stays open until its reveal window closes.
    """
    ledger = unique_rows(ledger)
    ballot_rules = ballot_rules or {}
    rules = rules or {}
    vote_rules = vote_rules or {}
    seal_rules = seal_rules or {}
    period_seals = period_seals or {}
    props = {p.id: p for p in proposals}
    results: dict[int, Tally] = {}
    w_cache: dict[tuple[str, int], dict[str, int]] = {}
    donors = _donor_codes(ledger)
    anchored = anchors(ledger)
    vetoed = vetoes(ledger)
    reported = reports(ledger)

    def weight_map(p: Proposal) -> dict[str, int]:
        k = (p.campaign_slug, p.deadline_height)
        if k not in w_cache:
            w_cache[k] = weights(ledger, p.campaign_slug, p.deadline_height)
        return w_cache[k]

    def close_height(p: Proposal) -> int:
        """The block that closes the vote: the deadline, or the end of the reveal window under secret_ballot."""
        b = ballot_rules.get(p.campaign_slug)
        return p.deadline_height + (b.reveal_blocks if b is not None else 0)

    for p in props.values():
        close = close_height(p)
        open_ = tip_height < close
        eligible = weights(ledger, p.campaign_slug, min(tip_height, p.deadline_height))
        vr = vote_rules.get(p.campaign_slug)
        if vr is not None:  # the weight that can count under the rule: capped, without excluded self / conflicted votes
            own = (recipient_codes(p) if vr.exclude_self_votes else frozenset()) | (
                conflicted_codes(p) if vr.exclude_conflicted else frozenset())
            eligible = {c: vr.cap(w) for c, w in eligible.items() if c not in own}
        r = results[p.id] = Tally(
            proposal=p,
            tip_height=tip_height,
            status="open" if open_ else "no_votes",
            blocks_left=max(0, close - tip_height),
            eligible_zat=sum(eligible.values()),
            finalized=tip_height >= close + FINALITY_DEPTH,
            rule=rules.get(p.campaign_slug),
            vote_rule=vr,
        )
        if recipient_codes(p):
            r.self_votes = {"recipient_codes": len(recipient_codes(p)), "excluded": bool(vr and vr.exclude_self_votes),
                            "yes_zat": 0, "no_zat": 0, "abstain_zat": 0, "voters": 0}
        if p.campaign_slug in ballot_rules:
            r.ballot = {"rule": ballot_rules[p.campaign_slug].to_dict(), "reveal_until": close, "commits": [],
                        "reveals": []}
        if conflicted_codes(p):
            r.conflicts = {"conflicted_codes": len(conflicted_codes(p)),
                           "excluded": bool(vr and vr.exclude_conflicted),
                           "yes_zat": 0, "no_zat": 0, "abstain_zat": 0, "voters": 0}
        r.milestones = [dict(m, n=i + 1, spent_zat=0) for i, m in enumerate(p.milestones)]
        for m in r.milestones if r.rule is not None else ():
            found_r = reported.get((p.campaign_slug, p.id, m["n"]))
            if found_r:
                m["report"] = found_r[0]
        if r.rule is not None:
            r.quorum_zat = r.rule.quorum_zat  # absolute (ZIP 1016), not a share of the eligible weight
        elif p.quorum_bps:
            # quorum of the weight eligible at the deadline (so far, while voting is open); round up
            r.quorum_zat = -(-r.eligible_zat * p.quorum_bps // 10_000)
        digest = proposal_digest(p)
        found = anchored.get((p.campaign_slug, p.id), [])
        if not found:
            r.flags.append("not_anchored")
        else:
            # The first pin binds: donors voted on that text. A later anchor with the same id cannot
            # move the text or its deadline; it is listed as a re-pin (same_text says whether it differs).
            first, later = found[0], found[1:]
            r.anchor = dict(first, matches=first["digest"] == digest)
            r.repins = [dict(a, same_text=a["digest"] == first["digest"]) for a in later]
            if not r.anchor["matches"]:
                r.flags.append("anchor_mismatch")
            if first["block_height"] > p.deadline_height:
                r.flags.append("anchored_late")

    keyed = _vote_rows(_vote_txs(ledger), donors)
    # delegations that passed the key rules (a DELEG reveals a key like a vote), per proposal under the rule
    delegs = [(t, pm) for t, pm, row in keyed if pm.kind == "deleg" and not row.status]
    active: dict[int, dict[str, str]] = {}
    for p in props.values():
        vr = results[p.id].vote_rule
        if vr is not None and vr.delegation:
            active[p.id] = _active_delegations(delegs, p.campaign_slug, p.deadline_height)
    last: dict[tuple[int, str], VoteRow] = {}

    def judge(row: VoteRow, p: Proposal, code: str, choice: str) -> None:
        """A vote (or an opened sealed vote) that passed the key, proposal and deadline checks: weight and rules."""
        pid, rule = p.id, results[p.id].rule
        if choice == "abstain" and rule is not None and not rule.abstain:
            row.status = ABSTAIN_IGNORED
            return
        vr = results[pid].vote_rule
        row.weight_zat = weight_map(p).get(code, 0)
        if vr is not None and vr.cap(row.weight_zat) < row.weight_zat:
            row.capped_from_zat, row.weight_zat = row.weight_zat, vr.cap(row.weight_zat)
        if row.weight_zat <= 0 and code not in active.get(pid, {}).values():
            row.status = "no_weight"  # (a delegate with no weight of its own waits for its delegators)
        else:
            excluded = row.self_vote and vr is not None and vr.exclude_self_votes
            stepped_aside = row.conflict and vr is not None and vr.exclude_conflicted
            row.status = SELF_VOTE if excluded else CONFLICT if stepped_aside else "counted"
            prev = last.get((pid, code))
            if prev is not None:
                prev.status = "replaced"
            last[(pid, code)] = row

    sealed: dict[tuple[int, str], tuple[VoteRow, Any]] = {}  # (proposal, code) -> binding commit (secret_ballot)
    for t, pm, row in keyed:
        if pm.kind not in ("vote", "vcommit"):
            continue  # a DELEG, DISPUTE or RESOLVE key raised the code's level above; what it does is applied below
        pid, code = pm.proposal_id, pm.donor_code
        p = props.get(pid)
        if pm.kind == "vcommit":
            if p is None or p.campaign_slug not in ballot_rules:
                continue  # a sealed vote where the campaign has no secret ballot: its key raised the level, no more
            row.choice, row.ballot = "sealed", True
        elif p is not None and p.campaign_slug in ballot_rules and not row.status:
            row.status = UNSEALED  # a plain vote where the campaign asks for a sealed one: its choice is out, not counted
            row.self_vote, row.conflict = code in recipient_codes(p), code in conflicted_codes(p)
            results[pid].votes.append(row)
            continue
        rule = results[pid].rule if p is not None else None
        row.self_vote = p is not None and code in recipient_codes(p)
        row.conflict = p is not None and code in conflicted_codes(p)
        if (pm.kind == "vote" and pm.choice == "abstain" and rule is None
                and not (p is not None and _abstains(results[pid].vote_rule))):
            continue  # without a rule that counts abstain it is no vote (as before the rules existed); its key still counts
        if not row.status:  # the one vote of its code that the key rules let through in its block
            if p is None:
                row.status = "unknown_proposal"
            elif p.campaign_slug != pm.campaign_slug:
                row.status = "wrong_campaign"
            elif t.block_height > p.deadline_height:
                row.status = "late"
            elif rule is not None and t.block_height <= rule.review_until:
                row.status = VOTED_EARLY  # cast during the public review window
                if VOTED_EARLY not in results[pid].flags:
                    results[pid].flags.append(VOTED_EARLY)
            elif pm.kind == "vcommit":
                row.status = SEALED  # the choice is opened after the deadline (below); the last commit binds
                prev_c = sealed.get((pid, code))
                if prev_c is not None:
                    prev_c[0].status = "replaced"
                sealed[(pid, code)] = (row, pm)
            else:
                judge(row, p, code, pm.choice)
        if p is not None:
            results[pid].votes.append(row)
        if pm.kind == "vcommit" and p is not None:
            results[pid].ballot["commits"].append({"txid": t.txid, "code": code, "digest": pm.text})

    if ballot_rules:
        _open_ballots(results, ledger, ballot_rules, sealed, tip_height, judge)

    for pid, act in active.items():
        _apply_delegations(results[pid], act, last, weight_map(results[pid].proposal))

    for (pid, _code), row in last.items():
        r = results[pid]
        if row.self_vote and r.self_votes is not None:  # shown apart, whether it counts or not
            r.self_votes[f"{row.choice}_zat"] += row.weight_zat
            r.self_votes["voters"] += 1
        if row.conflict and r.conflicts is not None:  # shown apart, whether it counts or not
            r.conflicts[f"{row.choice}_zat"] += row.weight_zat
            r.conflicts["voters"] += 1
        if row.status in (SELF_VOTE, CONFLICT):
            continue  # excluded by the campaign's VoteRule
        # the weight shown while voting is open grows with later donations up to the deadline
        if row.choice == "yes":
            r.yes_zat += row.weight_zat
            r.yes_voters += 1
        elif row.choice == "abstain":  # only counted under a rule that says so: never the majority
            r.abstain_zat += row.weight_zat
            r.abstain_voters += 1
        else:
            r.no_zat += row.weight_zat
            r.no_voters += 1

    voted: dict[int, str] = {}  # status before a veto: spends made before it are judged on this
    for r in results.values():
        if r.status != "open":
            if r.yes_voters or r.no_voters or r.abstain_voters:
                r.status = "approved" if r.yes_zat > r.no_zat else "rejected"
                took = r.yes_zat + r.no_zat  # for + against; abstain only where the rule puts it in the quorum
                if r.rule is not None or (r.vote_rule is not None and r.vote_rule.abstain_in_quorum):
                    took += r.abstain_zat
                if took < r.quorum_zat:
                    r.status = "no_quorum"
            if require_anchor and r.status == "approved" and (r.anchor is None or "anchor_mismatch" in r.flags
                                                              or "anchored_late" in r.flags):
                r.status = "not_anchored"
        voted[r.proposal.id] = r.status
        found_v = vetoed.get((r.proposal.campaign_slug, r.proposal.id)) if r.rule is not None else None
        if found_v:
            r.veto = found_v[0]
            r.status = VETOED

    # spends that reference proposals
    for t in sorted(ledger, key=_order):
        if t.direction != "out":
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind != "spend" or pm.proposal_id is None:
            continue
        r = results.get(pm.proposal_id)
        if r is None:
            continue
        entry = {"txid": t.txid, "amount_zat": t.amount_zat, "block_height": t.block_height,
                 "confirmations": t.confirmations, "note": pm.text}
        ms = _MILESTONE_RE.match(pm.text)
        if ms:
            entry["milestone"] = int(ms.group(1))
            entry["note"] = ms.group(2).strip()
        # a pending spend can land no earlier than the next block
        h = t.block_height if _confirmed(t) else tip_height + 1
        dl = close_height(r.proposal)  # the deadline, or the end of the reveal window under secret_ballot
        if pm.campaign_slug != r.proposal.campaign_slug:
            entry["flag"] = "wrong_campaign"
        elif ms and entry["milestone"] > len(r.milestones):
            entry["flag"] = "unknown_milestone"  # names a tranche the anchored text does not have
        elif r.veto is not None and h > r.veto["block_height"]:
            entry["flag"] = VETOED  # paid after the fund vetoed the proposal
        elif voted[r.proposal.id] != "approved":
            entry["flag"] = "not_approved" if voted[r.proposal.id] != "open" else "before_deadline"
        elif h <= dl:
            entry["flag"] = "before_deadline"  # paid while the vote was still open
        elif h <= dl + FINALITY_DEPTH:
            entry["flag"] = "before_finality"  # paid before the result was final (a reorg could still flip it)
        elif ms and r.rule is not None and _missing_report(r.milestones, entry["milestone"], h):
            entry["flag"] = PAID_WITHOUT_REPORT  # the previous milestone's report was not pinned first
        seal_check = seal_rules.get(r.proposal.campaign_slug)
        if ms and seal_check is not None and "flag" not in entry:
            entry["seal"] = seal_check(r.proposal.id, entry["milestone"], seal_reference(entry["note"]), h)
            if not entry["seal"].get("ok"):
                entry["flag"] = PAID_WITHOUT_SEAL  # the milestone's report was not sealed (or the seal does not check)
        period_check = period_seals.get(r.proposal.campaign_slug)
        if period_check is not None and "flag" not in entry:
            res = period_check(parse_period_seal(pm.text), h)
            if res is not None:  # a reporting period ended below this payout
                entry["period_seal"] = res
                if not res.get("ok"):
                    entry["flag"] = PAID_WITHOUT_PERIOD_SEAL  # the last period's outputs were not sealed first
        r.spends.append(entry)
        if _confirmed(t) and "flag" not in entry:
            r.spent_zat += t.amount_zat
            if ms:
                r.milestones[entry["milestone"] - 1]["spent_zat"] += t.amount_zat
    if dispute_rules:
        from .disputes import apply_disputes

        apply_disputes(results, ledger, tip_height, dispute_rules, dispute_seal, vote_rules, donors)
    for r in results.values():
        for s in r.spends:
            if "flag" in s and s["flag"] not in r.flags:
                r.flags.append(s["flag"])
        if r.spent_zat > r.proposal.amount_zat:
            r.flags.append("over_amount")
        if any(m["spent_zat"] > m["amount_zat"] for m in r.milestones):
            r.flags.append("over_milestone")
        for m in r.milestones if r.rule is not None else ():
            if "due_height" in m:
                rep = m.get("report")
                m["overdue"] = (rep["block_height"] > m["due_height"]) if rep else tip_height > m["due_height"]
        if r.status == "approved" and any(m.get("overdue") for m in r.milestones):
            r.flags.append(MILESTONE_OVERDUE)  # ZIP 1016: a missed milestone can trigger a new vote
    return results


def _open_ballots(results: dict[int, Tally], ledger: list[LedgerTx], ballot_rules: dict[str, SecretBallotRule],
                  sealed: dict[tuple[int, str], tuple[VoteRow, Any]], tip_height: int, judge: Any) -> None:
    """Rule secret_ballot: judge each VREVEAL of a ballot proposal in chain order, then count the opened commitments.

    A reveal carries no key (only the salt's holder can open a commitment), so a reveal that does not count is listed
    with its reason and fails nothing. The binding commit of a code (its last valid one) is the only one it can open."""
    found: dict[tuple[str, int], list[tuple[LedgerTx, Any]]] = {}
    for t in sorted(ledger, key=_order):
        if t.direction == "in":
            rm = parse_reveal_memo(t.memo_raw)
            if rm is not None:
                found.setdefault((rm.campaign_slug, rm.proposal_id), []).append((t, rm))
    for pid, r in results.items():
        p = r.proposal
        if r.ballot is None:
            continue
        dl, until = p.deadline_height, r.ballot["reveal_until"]
        opened: dict[str, str] = {}
        for t, rm in found.get((p.campaign_slug, pid), []):
            code = rm.donor_code
            e = {"txid": t.txid, "block_height": t.block_height, "code": code, "choice": rm.choice, "salt": rm.text}
            c = sealed.get((pid, code))
            if not _confirmed(t):
                e["status"] = "pending"
            elif c is None:
                e["status"] = "reveal_without_commit"
            elif t.block_height <= dl:
                e["status"] = "reveal_early"  # made public while voting was open: does not count
            elif t.block_height > until:
                e["status"] = "reveal_late"
            elif ballot_commitment(p.campaign_slug, pid, code, rm.choice, rm.text) != c[1].text:
                e["status"] = "reveal_mismatch"
            elif code in opened:
                e["status"] = "duplicate"
            else:
                e["status"] = REVEALED
                opened[code] = rm.choice
            r.ballot["reveals"].append(e)
        for (spid, code), (row, _pm) in sealed.items():
            if spid != pid:
                continue
            if code in opened:
                row.choice = opened[code]
                if row.choice == "abstain" and r.rule is None and not _abstains(r.vote_rule):
                    row.status = ABSTAIN_IGNORED  # no rule that counts abstain: opened, but no vote
                else:
                    judge(row, p, code, row.choice)
            elif tip_height >= until:  # block `until` is mined: no reveal can still count
                row.status = NOT_REVEALED
        if tip_height >= until:
            r.ballot["not_revealed"] = sorted(c for (spid, c), (row, _) in sealed.items()
                                              if spid == pid and row.status == NOT_REVEALED)
        r.ballot["flags"] = sorted({e["status"] for e in r.ballot["reveals"] if e["status"] in REVEAL_FLAGS}
                                   | ({UNSEALED} if any(v.status == UNSEALED for v in r.votes) else set()))


def _active_delegations(delegs: list[tuple[LedgerTx, Any]], slug: str, deadline: int) -> dict[str, str]:
    """donor_code -> delegate code at the deadline: the code's last confirmed DELEG of this campaign mined at
    or below it (``none`` revokes). Later DELEG memos do not change a closed proposal."""
    out: dict[str, str] = {}
    for t, pm in sorted(delegs, key=lambda x: _order(x[0])):
        if pm.campaign_slug != slug or not _confirmed(t) or t.block_height > deadline:
            continue
        if pm.delegate_code is None:
            out.pop(pm.donor_code, None)
        else:
            out[pm.donor_code] = pm.delegate_code
    return out


def _apply_delegations(r: Tally, act: dict[str, str], last: dict[tuple[int, str], VoteRow],
                       wmap: dict[str, int]) -> None:
    """Add each delegator's weight to its delegate's own counted vote on this proposal, one level only.

    A delegator's own counted vote overrides its delegation (``voted_directly``). Delegated weight joins only
    a vote the delegate cast itself, never the delegate's own delegation, so it cannot travel further (no
    chains). A delegator excluded by the rule (self vote, conflict) hands nothing over (``excluded``). Each
    delegator's weight is capped like its own vote would be; the delegate's total is not capped.
    """
    pid, vr = r.proposal.id, r.vote_rule
    assert vr is not None
    excluded = (recipient_codes(r.proposal) if vr.exclude_self_votes else frozenset()) | (
        conflicted_codes(r.proposal) if vr.exclude_conflicted else frozenset())
    entries = []
    for frm in sorted(act):
        to, w = act[frm], vr.cap(wmap.get(frm, 0))
        if w <= 0:
            continue  # nothing to hand over
        own, dv = last.get((pid, frm)), last.get((pid, to))
        if frm in excluded:
            st = "excluded"
        elif own is not None:
            st = "voted_directly"
        elif dv is None:
            st = "delegate_did_not_vote"
        elif dv.status != "counted":
            st = "delegate_excluded"
        else:
            st = "used"
            dv.weight_zat += w
            dv.delegated_zat += w
            dv.delegators += 1
        entries.append({"from": frm, "to": to, "weight_zat": w, "status": st})
    for key, row in list(last.items()):
        if key[0] == pid and row.weight_zat <= 0:  # a delegate whose delegators all voted themselves
            row.status = "no_weight"
            del last[key]
    r.delegation = {"delegated_zat": sum(e["weight_zat"] for e in entries if e["status"] == "used"),
                    "entries": entries}


def _abstains(vr: VoteRule | None) -> bool:
    return vr is not None and vr.abstain


def _missing_report(milestones: list[dict[str, Any]], n: int, height: int) -> bool:
    """A spend for milestone ``n`` mined at ``height`` needs the report of milestone n-1 in an earlier
    block, when n-1 has a due height (the order inside one block is not visible with the viewing key)."""
    if n < 2 or n - 1 > len(milestones):
        return False
    prev = milestones[n - 2]
    if "due_height" not in prev:
        return False
    rep = prev.get("report")
    return rep is None or rep["block_height"] >= height


def check_milestones(raw: Any, amount_zat: int) -> list[dict[str, Any]]:
    """Validate a proposal's milestones; ValueError names the first problem.

    Each is ``{title_kk, title_ru, title_en, amount_zat}`` (titles 1..200 chars,
    amount > 0), optionally with ``due_height`` (the report is due by then); at most MAX_MILESTONES, and together they add up to the proposal's
    amount exactly, so every zatoshi of it belongs to one tranche.
    """
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_MILESTONES:
        raise ValueError(f"milestones must be a list of at most {MAX_MILESTONES}")
    out = []
    for i, m in enumerate(raw, 1):
        if not isinstance(m, dict):
            raise ValueError(f"milestone M{i} must be an object")
        item: dict[str, Any] = {}
        for k in ("title_kk", "title_ru", "title_en"):
            v = m.get(k)
            if not isinstance(v, str) or not v.strip() or len(v) > 200:
                raise ValueError(f"milestone M{i}: {k} must be a non-empty string of at most 200 characters")
            item[k] = v
        a = m.get("amount_zat")
        if isinstance(a, bool) or not isinstance(a, int) or a <= 0:
            raise ValueError(f"milestone M{i}: amount_zat must be a positive integer")
        item["amount_zat"] = a
        if m.get("due_height") is not None:  # optional: the report of this milestone is due by this height
            d = m["due_height"]
            if isinstance(d, bool) or not isinstance(d, int) or d <= 0:
                raise ValueError(f"milestone M{i}: due_height must be a positive integer")
            item["due_height"] = d
        out.append(item)
    if sum(m["amount_zat"] for m in out) != amount_zat:
        raise ValueError("milestones must add up to the proposal's amount_zat")
    return out


def check_disclosure(raw: Any) -> str:
    """A conflict-of-interest disclosure: a string of at most DISCLOSURE_MAX_CHARS (may be empty)."""
    if raw is None:
        return ""
    if not isinstance(raw, str) or len(raw) > DISCLOSURE_MAX_CHARS:
        raise ValueError(f"disclosure must be a string of at most {DISCLOSURE_MAX_CHARS} characters")
    return raw.strip()


ARGUMENT_KINDS = ("for", "against", "if_approved", "if_rejected")


def check_arguments(raw: Any) -> dict[str, dict[str, str]]:
    """Arguments for and against a proposal and the consequence of either result (optional): ``{kind: {kk, ru, en}}``
    with kinds from ARGUMENT_KINDS, each text a string of at most DISCLOSURE_MAX_CHARS; empty texts and kinds drop out."""
    if raw is None or raw == {}:
        return {}
    if not isinstance(raw, dict) or set(raw) - set(ARGUMENT_KINDS):
        raise ValueError(f"arguments must be an object with keys among {', '.join(ARGUMENT_KINDS)}")
    out: dict[str, dict[str, str]] = {}
    for kind in ARGUMENT_KINDS:
        v = raw.get(kind)
        if v is None:
            continue
        if not isinstance(v, dict) or set(v) - {"kk", "ru", "en"}:
            raise ValueError(f"arguments.{kind} must be an object with keys kk, ru, en")
        texts = {}
        for lang in ("kk", "ru", "en"):
            s = v.get(lang)
            if s is None:
                continue
            if not isinstance(s, str) or len(s) > DISCLOSURE_MAX_CHARS:
                raise ValueError(f"arguments.{kind}.{lang} must be a string of at most {DISCLOSURE_MAX_CHARS} characters")
            if s.strip():
                texts[lang] = s.strip()
        if texts:
            out[kind] = texts
    return out


def tally(proposal: Proposal, ledger: Iterable[LedgerTx], tip_height: int) -> Tally:
    return tally_all([proposal], ledger, tip_height)[proposal.id]


# --- "check my vote": what one donor code's donations and votes did ---------------

# why a vote of this code did not count, or counted with less weight (keys of web/i18n.js "mv_why_*")
WHY_NOT = {
    "replaced": "a later vote of the same code replaced it",
    "pending": "not mined yet",
    "late": "mined after the deadline",
    "stale_key": "its key level was not above the code's earlier keys (a copy or a reused key)",
    "bad_key": "the vote key does not belong to this donor code",
    "no_weight": "no confirmed donation of this code to the campaign by the deadline",
    "wrong_campaign": "the vote names another campaign",
    "unknown_proposal": "no such proposal",
    VOTED_EARLY: "cast during the public review window, before voting opened",
    ABSTAIN_IGNORED: "abstain votes do not count in this campaign",
    SELF_VOTE: "the code is one of the recipient's declared codes, and this campaign excludes self votes",
    CONFLICT: "the code is declared conflicted on this proposal, and this campaign excludes such votes",
    "capped": "counted, but the campaign caps one code's weight",
}

# what an active delegation did on one proposal (VoteRule.delegation; tools/myvote.py prints these)
DELEGATION_STATUS = {
    "used": "the delegate voted, and this code's weight counted with that vote",
    "voted_directly": "this code voted itself, which overrides its delegation for this proposal",
    "delegate_did_not_vote": "the delegate did not vote on this proposal, so this weight did not count",
    "delegate_excluded": "the delegate's own vote did not count (self vote or conflict), so neither did this weight",
    "excluded": "this code's votes are excluded on this proposal (self vote or conflict), delegated or not",
}


def my_vote(
    proposals: Iterable[Proposal], ledger: Iterable[LedgerTx], tip_height: int, donor_code: str,
    campaign_slug: str | None = None, *, rules: dict[str, Zip1016Rule] | None = None,
    vote_rules: dict[str, VoteRule] | None = None, require_anchor: bool = False,
) -> dict[str, Any]:
    """One donor code's donations and votes, and for each vote whether it counted and why not.

    Takes only the donor code, which is public in every memo of that code; never the vote-key seed.
    VoteError("bad_code") for anything that is not a donor code (a vote key included).
    """
    code = check_code(donor_code)
    ledger = unique_rows(ledger)
    props = [p for p in proposals if campaign_slug is None or p.campaign_slug == campaign_slug]
    donations = []
    for t in sorted(ledger, key=_order):
        if t.direction != "in":
            continue
        pm = parse_memo(t.memo_raw)
        if pm.kind != "donation" or pm.donor_code != code or (campaign_slug and pm.campaign_slug != campaign_slug):
            continue
        donations.append({"txid": t.txid, "campaign": pm.campaign_slug, "amount_zat": t.amount_zat,
                          "block_height": t.block_height, "confirmed": _confirmed(t)})
    res = tally_all(props, ledger, tip_height, require_anchor=require_anchor, rules=rules, vote_rules=vote_rules)
    votes = []
    for pid in sorted(res):
        r = res[pid]
        for v in r.votes:
            if v.donor_code != code:
                continue
            why = v.status if v.status != "counted" else ("capped" if v.capped_from_zat else None)
            votes.append({
                "proposal_id": pid, "campaign": r.proposal.campaign_slug,
                "title": {lang: r.proposal.title(lang) for lang in ("kk", "ru", "en")},
                "proposal_status": r.status, "txid": v.txid, "block_height": v.block_height, "choice": v.choice,
                "level": v.level, "status": v.status, "counted": v.status == "counted", "weight_zat": v.weight_zat,
                "capped_from_zat": v.capped_from_zat, "self_vote": v.self_vote, "conflict": v.conflict,
                "delegated_zat": v.delegated_zat, "delegators": v.delegators,
                "why": why, "why_text": WHY_NOT.get(why or "", ""),
            })
    # what this code's delegations did, and the weight others handed to it (VoteRule.delegation only)
    delegated = [dict(e, proposal_id=pid) for pid in sorted(res) for e in (res[pid].delegation or {}).get("entries", [])
                 if code in (e["from"], e["to"])]
    own = [(t, pm) for t, pm in _vote_txs(ledger) if pm.donor_code == code]  # key rules are per code: exact
    deleg_memos = [{"txid": t.txid, "campaign": pm.campaign_slug, "block_height": t.block_height,
                    "delegate_code": pm.delegate_code, "status": row.status or "ok"}
                   for t, pm, row in _vote_rows(own, _donor_codes(ledger))
                   if pm.kind == "deleg" and (campaign_slug is None or pm.campaign_slug == campaign_slug)]
    out = {
        "donor_code": code, "campaign": campaign_slug, "tip_height": tip_height,
        "donations": donations,
        "confirmed_zat": sum(d["amount_zat"] for d in donations if d["confirmed"]),
        "votes": votes,
        "next_level": key_levels(ledger).get(code, -1) + 1,
    }
    if deleg_memos or delegated:  # only when the code has delegated or was delegated to: older outputs unchanged
        out.update(deleg_memos=deleg_memos, delegations=delegated)
    return out


# --- building a vote ---------------------------------------------------------


class VoteError(ValueError):
    pass


@dataclass
class VoteRequest:
    proposal_id: int
    campaign_slug: str
    address: str
    amount_zat: int
    donor_code: str
    choice: str
    level: int
    memo: str
    uri: str
    weight_zat: int

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def next_level(ledger: Iterable[LedgerTx], donor_code: str) -> int:
    return key_levels(ledger).get(donor_code, -1) + 1


def build_vote(
    proposal: Proposal,
    campaign: Campaign,
    ledger: Iterable[LedgerTx],
    tip_height: int,
    choice: str,
    *,
    vote_key: str,
    level: int,
    lang: str = "kk",
) -> VoteRequest:
    """Check a revealed key and build the ZIP-321 link for a vote transaction.

    The caller derives ``vote_key`` = ``votekey.key_at(seed, level)`` (the web
    page does it in the browser, so the seed never reaches the server).
    """
    ledger = list(ledger)
    if tip_height >= proposal.deadline_height:
        raise VoteError("voting_closed")
    choice = str(choice).strip().lower()
    choice = CHOICE_ALIASES.get(choice, choice)  # for / against
    if choice not in ("yes", "no"):
        raise VoteError("bad_choice")
    if not 0 <= level <= votekey.CHAIN_LEN:
        raise VoteError("vote_keys_used_up" if level > votekey.CHAIN_LEN else "bad_level")
    try:
        base = votekey.step_n(votekey.normalize_vote_key(vote_key), level)
    except MemoError:
        raise VoteError("bad_key") from None
    code = votekey.code_of_base(base)
    w = weights(ledger, proposal.campaign_slug, tip_height).get(code, 0)
    if w <= 0:
        raise VoteError("no_weight")
    if level < next_level(ledger, code):
        raise VoteError("stale_level")
    memo = vote_memo(proposal.campaign_slug, proposal.id, code, choice, level, vote_key)
    uri = payment_uri(campaign.address, VOTE_AMOUNT_ZAT, memo, label=f"P{proposal.id}: {proposal.title(lang)}")
    return VoteRequest(proposal.id, proposal.campaign_slug, campaign.address, VOTE_AMOUNT_ZAT, code,
                       choice, level, memo, uri, w)


def build_vote_from_seed(
    proposal: Proposal, campaign: Campaign, ledger: Iterable[LedgerTx], tip_height: int, choice: str, seed: str,
    *, lang: str = "kk",
) -> VoteRequest:
    """Server-side helper (bot): derive the next key from the seed and build the vote."""
    ledger = list(ledger)
    try:
        code = votekey.donor_code_for_seed(seed)
    except MemoError:
        raise VoteError("bad_key") from None
    lvl = next_level(ledger, code)
    if lvl > votekey.CHAIN_LEN:
        raise VoteError("vote_keys_used_up")
    return build_vote(proposal, campaign, ledger, tip_height, choice,
                      vote_key=votekey.key_at(seed, lvl), level=lvl, lang=lang)


# --- recompute from your own watch-only wallet -------------------------------


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m core.governance",
        description="Recompute proposal tallies from a watch-only zecd wallet (your own import of the fund's UFVK).",
    )
    ap.add_argument("proposals", help="proposals JSON (GET /api/proposals or infra/proposals.json)")
    ap.add_argument("--mock", action="store_true", help="use the built-in MockChain instead of zecd")
    ap.add_argument("--require-anchor", action="store_true",
                    help="a proposal whose text is not anchored on chain (AQ1|slug|PROP|...) cannot pass")
    a = ap.parse_args(argv)
    with open(a.proposals, encoding="utf-8") as fh:
        raw = json.load(fh)
    items = raw.get("proposals", raw) if isinstance(raw, dict) else raw
    props = [load_proposal(x.get("proposal", x)) for x in items]
    if a.mock:
        from .chain_mock import MockChain
        chain: Any = MockChain()
    else:
        from .chain_zecd import ZecdChain
        chain = ZecdChain.from_env()
    tip = chain.tip_height()
    results = tally_all(props, chain.list_transactions(), tip, require_anchor=a.require_anchor)
    for pid in sorted(results):
        r = results[pid]
        print(f"P{pid} {r.proposal.campaign_slug} [{r.status}] yes {r.yes_zat} zat ({r.yes_voters}) "
              f"no {r.no_zat} zat ({r.no_voters}) spent {r.spent_zat} zat"
              + (f" flags {','.join(r.flags)}" if r.flags else ""))
        for m in r.milestones:
            print(f"  M{m['n']} {m['title_en']}: spent {m['spent_zat']} of {m['amount_zat']} zat")
    return 0


def load_proposal(d: dict[str, Any]) -> Proposal:
    fields = Proposal.__dataclass_fields__
    base = {k: d[k] for k in fields if k in d} | ({"created_at": d.get("created_at", "")})
    if "arguments" in base:
        base["arguments"] = check_arguments(base["arguments"])
    codes = check_recipient_codes(d.get("recipient_codes"))
    conflicted = check_recipient_codes(d.get("conflicted_codes"), "conflicted_codes")
    if codes or conflicted:
        return RecipientProposal(**base, recipient_codes=codes, conflicted_codes=conflicted)
    return Proposal(**base)


def check_code(code: str) -> str:
    try:
        return normalize_donor_code(code)
    except MemoError:
        raise VoteError("bad_code") from None


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_main())
