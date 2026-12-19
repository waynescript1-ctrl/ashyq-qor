"""Check my vote: python -m tools myvote CODE [--campaign SLUG] [source] [rule]

A donor types their donor code (8 characters, public: it is in every memo of that code) and sees
their donations, each vote's proposal, key level, whether it counted and, if not, why. Never type the
vote-key seed here or anywhere else: it is refused.

Sources (all read only what a viewing key shows):
  (default) --mock        the app's demo chain (DEMO DATA)
  --from-export FILE      an export of ``python -m core.audit export`` (e.g. docs/runs/live-run-2.audit.json)
  --proposals FILE        proposals JSON to use instead of the source's (e.g. with ``recipient_codes``)

Optional campaign rule (core.governance.VoteRule), applied to the chosen campaign or to all:
  --exclude-self-votes    votes from a proposal's declared recipient codes do not count
  --weight-cap-zat N      one code gives at most N zatoshi of weight
  --abstain               abstain is a vote (shown, never the majority)
  --exclude-conflicted    votes of a proposal's declared conflicted codes do not count
  --delegation            DELEG memos hand a code's weight to its delegate (one level, revocable)

Docs: docs/GOVERNANCE_FIT.md ("Self-dealing, large holders, check my vote").
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from core.governance import DELEGATION_STATUS, VoteError, VoteRule, my_vote
from core.disputes import own_disputes
from core.memo import MemoError, normalize_vote_key


def _zec(zat: int) -> str:
    whole, frac = divmod(zat, 100_000_000)
    return f"{whole}.{frac:08d}"


def _source(a: argparse.Namespace) -> tuple[list[Any], list[Any], int, list[str]]:
    """(proposals, chain rows as the audit sees them, tip, campaign slugs)."""
    from core.audit import audit, load_export, load_proposals_file
    from core.governance import load_proposal

    if a.from_export:
        chain: Any = load_export(a.from_export)
        slugs, props = list(chain.doc["slugs"]), [load_proposal(p) for p in chain.doc["proposals"]]
        a.dispute_rules = chain.dispute_rules()  # rule dispute_window, when the export has it
    else:
        from core.chain_mock import DEMO_CAMPAIGNS, MockChain

        chain = MockChain()
        slugs, props = [c.slug for c in DEMO_CAMPAIGNS], list(chain.proposals)
    if a.proposals:
        props = load_proposals_file(a.proposals)
    au = audit(chain.list_transactions(), slugs, props, chain.tip_height())  # confirmations from the tip
    return props, au.rows, au.as_of, slugs


CHOICE_WORD = {"yes": "for", "no": "against", "abstain": "abstain"}  # yes = for, no = against


def render(doc: dict[str, Any]) -> str:
    lines = [f"Donor code {doc['donor_code']}" + (f", campaign {doc['campaign']}" if doc["campaign"] else "")
             + f", as of block {doc['tip_height']}"]
    gifts = doc["donations"]
    lines.append(f"Donations: {len(gifts)}, confirmed {_zec(doc['confirmed_zat'])} ZEC")
    for d in gifts:
        state = f"block {d['block_height']}" if d["confirmed"] else "not mined yet"
        lines.append(f"  {_zec(d['amount_zat'])} ZEC to {d['campaign']}, {state}, tx {d['txid'][:16]}")
    if not gifts:
        lines.append("  none: a code without a confirmed donation to the campaign has no weight")
    lines.append(f"Votes: {len(doc['votes'])}")
    for v in doc["votes"]:
        verdict = "COUNTED" if v["counted"] else "NOT COUNTED"
        w = f", weight {_zec(v['weight_zat'])} ZEC" if v["weight_zat"] else ""
        if v.get("delegated_zat"):
            w += f" (of it {_zec(v['delegated_zat'])} delegated by {v['delegators']})"
        if v["capped_from_zat"]:
            w += f" (capped from {_zec(v['capped_from_zat'])})"
        lines.append(f"  P{v['proposal_id']} {v['title']['en']} [{v['proposal_status']}]: {CHOICE_WORD.get(v['choice'], v['choice'])}, "
                     f"key level {v['level']}, {verdict}{w}" + (", self vote" if v["self_vote"] else "")
                     + (", conflict of interest declared" if v.get("conflict") else ""))
        if v["why"]:
            lines.append(f"    why: {v['why']}: {v['why_text']}")
    if not doc["votes"]:
        lines.append("  none")
    for m in doc.get("deleg_memos", []):
        to = m["delegate_code"] or "none (revoked)"
        lines.append(f"Delegation in {m['campaign']} to {to}, block {m['block_height']}, key {m['status']}")
    for e in doc.get("delegations", []):
        if e["from"] == doc["donor_code"]:
            lines.append(f"  P{e['proposal_id']}: {_zec(e['weight_zat'])} ZEC delegated to {e['to']}: {e['status']}: "
                         f"{DELEGATION_STATUS[e['status']]}")
        else:
            lines.append(f"  P{e['proposal_id']}: {_zec(e['weight_zat'])} ZEC delegated to you by {e['from']}: "
                         f"{e['status']}")
    for m in doc.get("disputes", []):
        lines.append(f"Dispute of P{m['proposal_id']} in {m['campaign']} ({m['reason']}), block {m['block_height']}: "
                     f"{m['status']}" + (f", weight {_zec(m['weight_zat'])} ZEC" if m.get("weight_zat") else "")
                     + (f": {m['why']}" if m.get("why") else ""))
    lines.append(f"Your next vote must use key level {doc['next_level']} or higher.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools myvote", description=__doc__.split("\n\n")[0])
    ap.add_argument("code", help="your donor code (8 characters); never the vote-key seed")
    ap.add_argument("--campaign", help="campaign slug (default: all campaigns)")
    ap.add_argument("--mock", action="store_true", help="the demo chain (the default source)")
    ap.add_argument("--from-export", help="an audit export JSON")
    ap.add_argument("--proposals", help="proposals JSON instead of the source's")
    ap.add_argument("--exclude-self-votes", action="store_true")
    ap.add_argument("--weight-cap-zat", type=int, default=0)
    ap.add_argument("--abstain", action="store_true", help="abstain is a vote in this campaign")
    ap.add_argument("--exclude-conflicted", action="store_true")
    ap.add_argument("--delegation", action="store_true", help="DELEG memos count in this campaign")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args(argv)
    try:
        normalize_vote_key(a.code)
    except MemoError:
        pass
    else:  # 16 characters: that is a vote key, a secret; the check needs only the public donor code
        print("This looks like a vote key, which is secret. Do not type it anywhere; enter your 8-character donor "
              "code instead (it is printed next to the key and in your donation's memo).", file=sys.stderr)
        return 2
    props, rows, tip, slugs = _source(a)
    if a.campaign and a.campaign not in slugs:
        print(f"unknown campaign {a.campaign!r}; known: {', '.join(slugs)}", file=sys.stderr)
        return 2
    vote_rules = None
    if a.exclude_self_votes or a.weight_cap_zat or a.abstain or a.exclude_conflicted or a.delegation:
        try:
            rule = VoteRule(exclude_self_votes=a.exclude_self_votes, weight_cap_zat=a.weight_cap_zat,
                            abstain=a.abstain, exclude_conflicted=a.exclude_conflicted,
                            delegation=a.delegation)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
        vote_rules = {s: rule for s in ([a.campaign] if a.campaign else slugs)}
    try:
        doc = my_vote(props, rows, tip, a.code, a.campaign, vote_rules=vote_rules)
    except VoteError:
        print("not a donor code: 8 characters such as A1B2C3D4", file=sys.stderr)
        return 2
    mine = own_disputes(props, rows, tip, doc["donor_code"], a.campaign, getattr(a, "dispute_rules", None) or {})
    if mine:  # only when the code disputed a payout: older outputs unchanged
        doc["disputes"] = mine
    print(json.dumps(doc, ensure_ascii=False, indent=2) if a.json else render(doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
