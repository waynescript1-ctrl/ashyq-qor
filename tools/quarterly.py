"""Quarterly transparency report: python -m tools quarterly --from H --to H [--out DIR] [source]

What came in, what was decided, what was paid and what was flagged between two block heights, as
Markdown and CSV. ZIP 1014 asks grant recipients to report every quarter; this is that report for a
fund whose books anyone can recount with its viewing key.

Sources (all read only what a viewing key shows):
  (default)               the quarterly round of ``python -m tools club ccf`` (DEMO DATA, rule zip1016)
  --mock                  the app's demo chain (DEMO DATA, default rules)
  --from-export FILE      an export of ``python -m core.audit export`` (e.g. docs/runs/live-run-2.audit.json)
  --zip1016 QUORUM_ZAT:REVIEW_UNTIL[:CAMPAIGN]   the zip1016 rule on every campaign of the source, or on one
  --abstain, --abstain-in-quorum   a VoteRule on every campaign: abstain is a vote (and counts for the quorum)
  --exclude-conflicted    a VoteRule on every campaign: votes of a proposal's declared conflicted_codes do not count
  --delegation            a VoteRule on every campaign: DELEG memos hand a code's weight to its delegate
  --milestone-needs-seal SLUG --mor-proof PATH --mor-seals FILE   milestone payouts count only after a Mör seal
  review_draw             taken from the export (``review_rules``, ``block_hashes``) or the --fund file: reviewers
                          drawn from a future block hash, sealed opinions (docs/REVIEW_DRAW.md)
  dispute_window          taken from the export (``dispute_rules``) or the --fund file: donors dispute a payout, the
                          next one is held until a sealed resolution (docs/DISPUTES.md; seals: --mor-proof, --mor-seals)

Same chain data and heights give byte-identical files. Docs: docs/GOVERNANCE_FIT.md ("ZIP 1016 in small").
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path
from typing import Any, Iterable

from core.audit import audit
from core.governance import DisputeRule, ReviewDrawRule, VoteRule, Zip1016Rule, tally_all
from core.memo import parse_memo
from core.models import LedgerTx, Proposal, ZAT_PER_ZEC

CSV_COLUMNS = ["section", "block_height", "txid", "campaign", "proposal", "milestone", "amount_zat", "status",
               "flag", "detail"]
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _zec(zat: int) -> str:
    whole, frac = divmod(zat, ZAT_PER_ZEC)
    return f"{whole}.{frac:08d}"


_CHOICE = {"yes": "for", "no": "against", "abstain": "abstain"}  # yes = for, no = against


def _safe(s: Any) -> str:
    s = str(s)
    return "'" + s if s.startswith(_FORMULA_START) else s


# --- the audit with a rule ------------------------------------------------------------


def rule_audit(txs: Iterable[LedgerTx], slugs: Iterable[str], proposals: Iterable[Proposal], as_of: int,
               rules: dict[str, Zip1016Rule] | None, vote_rules: dict[str, VoteRule] | None = None,
               seal_rules: dict[str, Any] | None = None, review_rules: dict[str, ReviewDrawRule] | None = None,
               block_hashes: dict[int, str] | None = None, dispute_rules: dict[str, DisputeRule] | None = None,
               dispute_seal: Any = None,
               ) -> tuple[dict[int, dict[str, Any]], list[tuple[str, bool, str]]]:
    """core.audit's invariants, with the per-proposal lines recomputed under ``rules``.

    The fund-wide lines (unique rows, raised, balance, pools) come from core.audit unchanged; the
    per-proposal lines (tally = counted votes, one vote per code, spends backed, text pinned) are the
    same checks over the rule-aware tally, so a vetoed or overdue proposal is judged by the rule.
    """
    props = list(proposals)
    a = audit(txs, slugs, props, as_of)
    res = tally_all(props, a.rows, as_of, rules=rules, vote_rules=vote_rules, seal_rules=seal_rules,
                    dispute_rules=dispute_rules or None, dispute_seal=dispute_seal)
    tallies = {pid: res[pid].to_dict() for pid in sorted(res)}
    reviews: dict[int, dict[str, Any]] = {}
    if review_rules:  # rule review_draw (core/draw.py): same lines as core.audit
        from core.draw import review_all

        reviews = review_all(props, a.rows, as_of, review_rules, block_hashes)
        for pid, rv in reviews.items():
            tallies[pid]["review"] = rv
    checks = [c for c in a.checks if not c[0].startswith("P")]
    for pid, t in tallies.items():
        counted = [v for v in t["votes"] if v["status"] == "counted"]
        sums = tuple(sum(v["weight_zat"] for v in counted if v["choice"] == c) for c in ("yes", "no", "abstain"))
        checks.append((f"P{pid} tally = sum of counted votes",
                       sums == (t["yes_zat"], t["no_zat"], t.get("abstain_zat", 0)),
                       f"yes {sums[0]} no {sums[1]} abstain {sums[2]} zat"))
        codes = [v["donor_code"] for v in counted]
        checks.append((f"P{pid} one counted vote per donor code", len(codes) == len(set(codes)), f"{len(codes)} counted"))
        bad = [f"{s['txid'][:12]} ({s['flag']})" for s in t["spends"] if s.get("flag")]
        checks.append((f"P{pid} spends backed by the vote", not bad, "none flagged" if not bad else "flagged " + ",".join(bad)))
        anchor = t.get("anchor")
        if anchor and anchor.get("matches") and "anchor_mismatch" not in t["flags"]:
            checks.append((f"P{pid} text pinned on chain", True, f"anchor at {anchor['block_height']}"))
        elif anchor or "anchor_mismatch" in t["flags"]:
            checks.append((f"P{pid} text pinned on chain", False, "anchor does not match the published text"))
        else:  # as core.audit without REQUIRE_ANCHOR: a flag on the proposal, not a failed invariant
            checks.append((f"P{pid} text pinned on chain", True, "WARNING no anchor (a flag; anchors are not required)"))
        vr = t.get("vote_rule") or {}
        if t.get("rule") or (vr.get("abstain") and t["quorum_zat"]):
            # zip1016: for + against + abstain; a VoteRule: abstain only with abstain_in_quorum
            took = t["yes_zat"] + t["no_zat"] + (t.get("abstain_zat", 0) if t.get("rule") or vr.get("abstain_in_quorum") else 0)
            if t["status"] in ("approved", "rejected"):
                ok_q = took >= t["quorum_zat"]
            elif t["status"] == "no_quorum":
                ok_q = took < t["quorum_zat"]
            else:
                ok_q = True
            checks.append((f"P{pid} {'zip1016 ' if t.get('rule') else ''}quorum applied", ok_q,
                           f"{t['status']}: took part {took} of quorum {t['quorum_zat']} zat"))
        if seal_rules and p_slug(t) in seal_rules:  # rule milestone_needs_seal (docs/SEALED_MILESTONES.md)
            from core.audit_seal import seal_check_line

            checks.append(seal_check_line(pid, t))
        if pid in reviews:
            from core.draw import check_lines

            checks += check_lines(pid, reviews[pid])
        if "disputes" in t:  # rule dispute_window (docs/DISPUTES.md): same lines as core.audit
            from core.disputes import check_lines as dispute_lines

            checks += dispute_lines(pid, t)
    return tallies, checks


def p_slug(t: dict[str, Any]) -> str:
    return t["proposal"]["campaign_slug"]


# --- the report -------------------------------------------------------------------------


def quarterly(txs: Iterable[LedgerTx], slugs: Iterable[str], proposals: Iterable[Proposal], tip: int,
              from_h: int, to_h: int, rules: dict[str, Zip1016Rule] | None = None,
              source: str = "", vote_rules: dict[str, VoteRule] | None = None,
              seal_rules: dict[str, Any] | None = None, review_rules: dict[str, ReviewDrawRule] | None = None,
              block_hashes: dict[int, str] | None = None, dispute_rules: dict[str, DisputeRule] | None = None,
              dispute_seal: Any = None) -> dict[str, Any]:
    """Incoming, decisions, payouts and flags of the heights ``from_h..to_h`` (state as of ``to_h``)."""
    as_of = min(to_h, tip)
    slugs = sorted(set(slugs))
    tallies, checks = rule_audit(txs, slugs, proposals, as_of, rules, vote_rules, seal_rules, review_rules,
                                 block_hashes, dispute_rules, dispute_seal)
    a = audit(txs, slugs, proposals, as_of)
    rows = [r for r in a.rows if r.block_height is not None and from_h <= r.block_height <= as_of]
    incoming: dict[str, dict[str, int]] = {}
    for r in rows:
        if r.direction != "in":
            continue
        c = incoming.setdefault(r.campaign_slug or "(unassigned)", {"donations": 0, "donations_zat": 0, "votes": 0,
                                                                     "votes_zat": 0})
        k = "votes" if r.kind == "vote" else "donations"
        c[k] += 1
        c[k + "_zat"] += r.amount_zat
    decisions, payouts, flags, notes, conflicts, delegations, reviews, disputes = [], [], [], [], [], [], [], []
    for pid, t in tallies.items():
        p = t["proposal"]
        dl = p["deadline_height"]
        veto = t.get("veto")
        if from_h <= dl <= as_of or (veto and from_h <= veto["block_height"] <= as_of):
            decisions.append({"proposal": pid, "campaign": p["campaign_slug"], "title_en": p["title_en"],
                              "deadline_height": dl, "status": t["status"], "yes_zat": t["yes_zat"],
                              "no_zat": t["no_zat"], "abstain_zat": t.get("abstain_zat", 0),
                              "quorum_zat": t["quorum_zat"], "finalized": t["finalized"],
                              "veto_height": veto["block_height"] if veto else None,
                              "veto_digest": veto["digest"] if veto else ""})
        for s in t["spends"]:
            if s["block_height"] is not None and from_h <= s["block_height"] <= as_of:
                payouts.append({"proposal": pid, "campaign": p["campaign_slug"], "block_height": s["block_height"],
                                "txid": s["txid"], "milestone": s.get("milestone"), "amount_zat": s["amount_zat"],
                                "flag": s.get("flag", ""), "counted": not s.get("flag"),
                                **({"seal": s["seal"]} if "seal" in s else {})})
        for v in t["votes"]:  # votes of codes declared conflicted on this proposal, counted or not
            if v.get("conflict") and v["block_height"] is not None and from_h <= v["block_height"] <= as_of:
                conflicts.append({"proposal": pid, "campaign": p["campaign_slug"], "block_height": v["block_height"],
                                  "txid": v["txid"], "donor_code": v["donor_code"], "choice": v["choice"],
                                  "weight_zat": v["weight_zat"], "status": v["status"]})
        if "review" in t:
            rv = t["review"]
            reviews.append({"proposal": pid, "campaign": p["campaign_slug"], "status": rv["status"],
                            "pinned_height": rv["pinned_height"], "draw_height": rv["draw_height"],
                            "block_hash": rv["block_hash"] or "", "drawn": rv["drawn"], "excluded": rv["excluded"],
                            "approve": rv["approve"], "veto": rv["veto"], "flags": rv["flags"],
                            "opinions": [o for o in rv["opinions"] if o["block_height"] is not None
                                         and from_h <= o["block_height"] <= as_of]})
        for pay in (t.get("disputes") or {}).get("payouts", []):  # payouts that reached the dispute threshold
            if pay["disputed_height"] is not None and from_h <= pay["disputed_height"] <= as_of:
                res = pay["resolution"] or {}
                disputes.append({"proposal": pid, "campaign": p["campaign_slug"], "txid": pay["txid"],
                                 "block_height": pay["block_height"], "milestone": pay["milestone"],
                                 "disputed_height": pay["disputed_height"], "disputers": pay["disputers"],
                                 "disputed_zat": pay["disputed_zat"], "threshold_zat": pay["threshold_zat"],
                                 "status": pay["status"], "resolution_height": res.get("block_height"),
                                 "resolution_txid": res.get("txid", ""), "seal_txid": res.get("seal_txid", ""),
                                 "commitment": res.get("commitment", "")})
        for e in (t.get("delegation") or {}).get("entries", []):
            delegations.append(dict(e, proposal=pid, campaign=p["campaign_slug"]))
        for f in t["flags"]:
            flags.append({"proposal": pid, "campaign": p["campaign_slug"], "flag": f})
        for m in t["milestones"]:
            if "due_height" in m or "report" in m:
                rep = m.get("report")
                notes.append({"proposal": pid, "milestone": m["n"], "due_height": m.get("due_height"),
                              "report_height": rep["block_height"] if rep else None,
                              "report_digest": rep["digest"] if rep else "", "overdue": bool(m.get("overdue")),
                              "spent_zat": m["spent_zat"], "amount_zat": m["amount_zat"]})
    for r in rows:  # payments out that name no proposal (fees of anchors, vetoes and reports included)
        pm = parse_memo(r.memo_raw)
        if r.direction == "out" and pm.proposal_id is None:
            payouts.append({"proposal": None, "campaign": r.campaign_slug, "block_height": r.block_height,
                            "txid": r.txid, "milestone": None, "amount_zat": r.amount_zat, "flag": "",
                            "counted": True, "kind": r.kind})
        elif r.direction == "out" and pm.kind in ("anchor", "veto", "report"):
            payouts.append({"proposal": pm.proposal_id, "campaign": pm.campaign_slug, "block_height": r.block_height,
                            "txid": r.txid, "milestone": pm.milestone, "amount_zat": r.amount_zat, "flag": "",
                            "counted": True, "kind": pm.kind})
    payouts.sort(key=lambda x: (x["block_height"], x["txid"]))
    return {"source": source, "from_height": from_h, "to_height": as_of, "campaigns": slugs,
            "rules": {s: r.to_dict() for s, r in sorted((rules or {}).items())},
            **({"vote_rules": {s: r.to_dict() for s, r in sorted(vote_rules.items())}} if vote_rules else {}),
            **({"seal_rules": sorted(seal_rules)} if seal_rules else {}),
            **({"review_rules": {s: r.to_dict() for s, r in sorted(review_rules.items())}} if review_rules else {}),
            "incoming": incoming, "decisions": decisions, "payouts": payouts, "flags": flags, "milestones": notes,
            **({"conflicts": conflicts} if conflicts else {}),
            **({"delegations": delegations} if delegations else {}),
            **({"reviews": reviews} if reviews else {}),
            **({"dispute_rules": {s: r.to_dict() for s, r in sorted(dispute_rules.items())}} if dispute_rules else {}),
            **({"disputes": disputes} if disputes else {}),
            "closing": {"raised_zat": a.fund.raised_zat, "spent_zat": a.fund.spent_zat,
                        "balance_zat": a.fund.balance_zat},
            "checks": checks, "ok": all(ok for _, ok, _ in checks)}


def to_markdown(q: dict[str, Any]) -> str:
    L = [f"# Quarterly transparency report, blocks {q['from_height']} to {q['to_height']}", ""]
    if q["source"]:
        L += [f"Source: {q['source']}.", ""]
    L += ["Every number here is recomputed from chain rows a viewing key shows (`python -m tools quarterly`). "
          "ZIP 1014 asks for a report every quarter; the same command over the same rows gives the same file.", ""]
    if q["rules"]:
        for s, r in q["rules"].items():
            L.append(f"Rule `zip1016` on `{s}`: quorum {_zec(r['quorum_zat'])} ZEC (absolute), simple majority, "
                     f"votes count after block {r['review_until']} (public review), abstain counts for quorum: "
                     f"{'yes' if r['abstain'] else 'no'}.")
        L.append("")
    for s, r in q.get("vote_rules", {}).items():
        on = [k for k in ("abstain", "abstain_in_quorum", "exclude_self_votes", "exclude_conflicted",
                               "delegation") if r.get(k)]
        L.append(f"Vote rule on `{s}`: " + (", ".join(on) if on else "none")
                 + (f", weight cap {_zec(r['weight_cap_zat'])} ZEC per code" if r.get("weight_cap_zat") else "") + ".")
    if q.get("vote_rules"):
        L.append("")
    for s in q.get("seal_rules", []):
        L += [f"Rule `milestone_needs_seal` on `{s}`: a milestone payout counts only after a Mör seal of its report "
              "(proof checked offline).", ""]
    for s, r in q.get("review_rules", {}).items():
        L += [f"Rule `review_draw` on `{s}`: {r['k']} of {len(r['committee'])} reviewers drawn from the hash of block "
              f"pin + {r['delay']}" + (f", opinions committed within {r['review_commit_reveal']['commit_blocks']} blocks "
                                       f"and revealed within {r['review_commit_reveal']['reveal_blocks']} after"
                                       if "review_commit_reveal" in r else "") + ".", ""]
    for s, r in q.get("dispute_rules", {}).items():
        need = " and ".join(x for x in (f"{r['threshold_bps'] / 100:g}% of the donated weight" if r.get("threshold_bps")
                                         else "", f"{_zec(r['threshold_zat'])} ZEC" if r.get("threshold_zat") else "") if x)
        L += [f"Rule `dispute_window` on `{s}`: donors may dispute a payout within {r['blocks']} blocks; at {need} of "
              f"disputing weight the payout is `disputed` and later payouts are held until one of "
              f"{len(r['committee'])} committee codes resolves it with a sealed reasoning.", ""]
    L += ["## Incoming", "", "| Campaign | Donations | ZEC | Votes | ZEC |", "|---|---|---|---|---|"]
    for s, c in sorted(q["incoming"].items()):
        L.append(f"| {s} | {c['donations']} | {_zec(c['donations_zat'])} | {c['votes']} | {_zec(c['votes_zat'])} |")
    L += ["", "## Decisions", "", "| Proposal | Title | Deadline | Status | Yes | No | Abstain | Quorum | Veto |",
          "|---|---|---|---|---|---|---|---|---|"]
    for d in q["decisions"]:
        veto = f"block {d['veto_height']}, reason sha256 {d['veto_digest'][:12]}..." if d["veto_height"] else ""
        L.append(f"| P{d['proposal']} | {d['title_en']} | {d['deadline_height']} | {d['status']} | {_zec(d['yes_zat'])} "
                 f"| {_zec(d['no_zat'])} | {_zec(d['abstain_zat'])} | {_zec(d['quorum_zat'])} | {veto} |")
    L += ["", "## Payouts", "", "| Block | Proposal | Milestone | ZEC | What | Flag |", "|---|---|---|---|---|---|"]
    for p in q["payouts"]:
        what = p.get("kind") or "grant"
        L.append(f"| {p['block_height']} | {'P' + str(p['proposal']) if p['proposal'] else ''} "
                 f"| {'M' + str(p['milestone']) if p['milestone'] else ''} | {_zec(p['amount_zat'])} | {what} "
                 f"| {p['flag']} |")
    sealed = [p for p in q["payouts"] if "seal" in p]
    if sealed:
        L += ["", "## Sealed milestone reports", "", "| Block | Proposal | Milestone | Seal tx | Seal block | Result |",
              "|---|---|---|---|---|---|"]
        for p in sealed:
            s = p["seal"]
            res = "sealed before payment" if s.get("ok") else f"paid without a sealed report ({s.get('why')})"
            L.append(f"| {p['block_height']} | P{p['proposal']} | M{p['milestone']} | {str(s.get('txid', ''))[:16]} "
                     f"| {s.get('seal_height', '')} | {res} |")
    if q["milestones"]:
        L += ["", "## Milestone reports", "", "| Proposal | Milestone | Due | Report | Overdue | Spent / amount ZEC |",
              "|---|---|---|---|---|---|"]
        for m in q["milestones"]:
            rep = f"block {m['report_height']}, sha256 {m['report_digest'][:12]}..." if m["report_height"] else "none"
            L.append(f"| P{m['proposal']} | M{m['milestone']} | {m['due_height'] or ''} | {rep} "
                     f"| {'yes' if m['overdue'] else 'no'} | {_zec(m['spent_zat'])} / {_zec(m['amount_zat'])} |")
    if q.get("conflicts"):
        L += ["", "## Conflicts of interest", "",
              "Votes of codes the proposal declares conflicted (pinned in its anchored text).", "",
              "| Block | Proposal | Code | Choice | ZEC | Status |", "|---|---|---|---|---|---|"]
        for c in q["conflicts"]:
            L.append(f"| {c['block_height']} | P{c['proposal']} | {c['donor_code']} | {_CHOICE[c['choice']]} "
                     f"| {_zec(c['weight_zat'])} | {c['status']} |")
    if q.get("delegations"):
        L += ["", "## Delegations", "",
              "State at each proposal's deadline; `used`: the weight counted with the delegate's own vote.", "",
              "| Proposal | From | To | ZEC | What happened |", "|---|---|---|---|---|"]
        for e in q["delegations"]:
            L.append(f"| P{e['proposal']} | {e['from']} | {e['to']} | {_zec(e['weight_zat'])} | {e['status']} |")
    if q.get("reviews"):
        L += ["", "## Reviewer draw", "",
              "Reviewers drawn from the hash of a block mined after the proposal was pinned (docs/REVIEW_DRAW.md).", "",
              "| Proposal | Pinned | Draw block | Block hash | Drawn | Approve | Veto | Flags |",
              "|---|---|---|---|---|---|---|---|"]
        for v in q["reviews"]:
            L.append(f"| P{v['proposal']} | {v['pinned_height'] or ''} | {v['draw_height'] or ''} "
                     f"| {v['block_hash'][:16] + '...' if v['block_hash'] else v['status']} | {', '.join(v['drawn'])} "
                     f"| {v['approve']} | {v['veto']} | {', '.join(v['flags'])} |")
    if q.get("disputes"):
        L += ["", "## Disputes", "",
              "Payouts whose disputing weight reached the threshold (docs/DISPUTES.md). The approval and the votes "
              "are unchanged; the dispute and its resolution are added next to them.", "",
              "| Proposal | Payout block | Milestone | Disputed at | Donors | Disputing ZEC / threshold | Status "
              "| Resolution | Seal |", "|---|---|---|---|---|---|---|---|---|"]
        for d in q["disputes"]:
            L.append(f"| P{d['proposal']} | {d['block_height']} | {'M' + str(d['milestone']) if d['milestone'] else ''} "
                     f"| {d['disputed_height']} | {d['disputers']} | {_zec(d['disputed_zat'])} / {_zec(d['threshold_zat'])} "
                     f"| {d['status']} | {d['resolution_height'] or 'none yet'} "
                     f"| {d['seal_txid'][:16] + '...' if d['seal_txid'] else ''} |")
    L += ["", "## Flags", ""]
    L += [f"- P{f['proposal']}: `{f['flag']}`" for f in q["flags"]] or ["- none"]
    c = q["closing"]
    L += ["", "## Closing balance (whole fund)", "",
          f"Raised {_zec(c['raised_zat'])} ZEC, spent {_zec(c['spent_zat'])} ZEC, balance {_zec(c['balance_zat'])} ZEC "
          f"at block {q['to_height']}.", "", "## Audit", ""]
    L += [f"- {'PASS' if ok else 'FAIL'} {name}: {detail}" for name, ok, detail in q["checks"]]
    k = sum(1 for _, ok, _ in q["checks"] if ok)
    L += ["", f"{'AUDIT PASS' if q['ok'] else 'AUDIT FAIL'} {k}/{len(q['checks'])}", ""]
    return "\n".join(L)


def to_csv(q: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for s, c in sorted(q["incoming"].items()):
        w.writerow(["incoming", "", "", s, "", "", c["donations_zat"], "", "", f"{c['donations']} donations"])
        w.writerow(["incoming", "", "", s, "", "", c["votes_zat"], "", "", f"{c['votes']} votes"])
    for d in q["decisions"]:
        w.writerow(["decision", d["deadline_height"], "", d["campaign"], f"P{d['proposal']}", "", d["yes_zat"],
                    d["status"], "", _safe(f"yes {d['yes_zat']} no {d['no_zat']} abstain {d['abstain_zat']} "
                                           f"quorum {d['quorum_zat']}" + (f" veto {d['veto_digest']}" if d["veto_height"] else ""))])
    for p in q["payouts"]:
        w.writerow(["payout", p["block_height"], p["txid"], p["campaign"] or "", f"P{p['proposal']}" if p["proposal"] else "",
                    f"M{p['milestone']}" if p["milestone"] else "", p["amount_zat"],
                    "counted" if p["counted"] else "not counted", p["flag"],
                    (p.get("kind") or "grant") + (f" seal {p['seal'].get('txid', '')}" if "seal" in p else "")])
    for m in q["milestones"]:
        w.writerow(["milestone", m["report_height"] or "", "", "", f"P{m['proposal']}", f"M{m['milestone']}",
                    m["spent_zat"], "overdue" if m["overdue"] else "ok", "milestone_overdue" if m["overdue"] else "",
                    f"due {m['due_height']} report {m['report_digest']}"])
    for c in q.get("conflicts", []):
        w.writerow(["conflict", c["block_height"], c["txid"], c["campaign"], f"P{c['proposal']}", "", c["weight_zat"],
                    c["status"], "conflict", f"{c['donor_code']} {_CHOICE[c['choice']]}"])
    for e in q.get("delegations", []):
        w.writerow(["delegation", "", "", e["campaign"], f"P{e['proposal']}", "", e["weight_zat"], e["status"], "",
                    f"{e['from']} to {e['to']}"])
    for v in q.get("reviews", []):
        for o in v["opinions"]:
            w.writerow(["review", o["block_height"], o["txid"], v["campaign"], f"P{v['proposal']}", "", "", o["status"],
                        o["status"] if o["status"] in _REVIEW_FLAGS else "",
                        f"{o['code']} {o['kind']} {o['opinion'] or ''}".strip()])
    for d in q.get("disputes", []):
        w.writerow(["dispute", d["disputed_height"], d["txid"], d["campaign"], f"P{d['proposal']}",
                    f"M{d['milestone']}" if d["milestone"] else "", d["disputed_zat"], d["status"], "disputed",
                    f"{d['disputers']} donors, threshold {d['threshold_zat']}"
                    + (f", resolved at {d['resolution_height']} seal {d['seal_txid']}:{d['commitment']}"
                       if d["resolution_height"] else "")])
    for f in q["flags"]:
        w.writerow(["flag", "", "", f["campaign"], f"P{f['proposal']}", "", "", "", f["flag"], ""])
    return buf.getvalue()


_REVIEW_FLAGS = ("not_drawn", "conflicted", "before_draw", "not_pinned", "late", "unsealed", "commit_late",
                 "reveal_early", "reveal_late", "reveal_mismatch", "reveal_without_commit")  # core.draw flags


def write(q: dict[str, Any], out: Path) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    stem = f"quarterly-{q['from_height']}-{q['to_height']}"
    md, cs = out / f"{stem}.md", out / f"{stem}.csv"
    md.write_bytes(to_markdown(q).encode("utf-8"))
    cs.write_bytes(to_csv(q).encode("utf-8"))
    return md, cs


# --- sources ----------------------------------------------------------------------------


def _source(a: argparse.Namespace) -> tuple[list[LedgerTx], list[str], list[Proposal], int, dict, str]:
    rules: dict[str, Zip1016Rule] = {}
    a.review_rules, a.block_hashes, a.dispute_rules = {}, {}, {}
    if a.from_export:
        from core.audit import load_export, load_fund
        from core.governance import load_proposal

        chain = load_export(a.from_export)
        slugs, props = list(chain.doc["slugs"]), [load_proposal(p) for p in chain.doc["proposals"]]
        a.review_rules, a.block_hashes = chain.review_rules(), chain.block_hashes()
        a.dispute_rules = chain.dispute_rules()
        if a.fund:
            from core.audit import load_dispute_rules, load_review_rules

            slugs, props = load_fund(a.fund)
            a.review_rules = {**a.review_rules, **load_review_rules(a.fund)}
            a.dispute_rules = {**a.dispute_rules, **load_dispute_rules(a.fund)}
        src = f"export {Path(a.from_export).name} ({chain.doc['network']})"
        txs, tip = chain.list_transactions(), chain.tip_height()
    elif a.mock:
        from core.chain_mock import DEMO_CAMPAIGNS, MockChain

        chain = MockChain()
        slugs, props = [c.slug for c in DEMO_CAMPAIGNS], list(chain.proposals)
        src = "the app's demo chain (DEMO DATA)"
        txs, tip = chain.list_transactions(), chain.tip_height()
    else:
        from .club import CCF_SLUG, CcfRound

        r = CcfRound("en")
        r.run()
        slugs, props, rules = [CCF_SLUG], r.proposals, {CCF_SLUG: r.rule}
        src = "the quarterly round of `python -m tools club ccf` (DEMO DATA, MockChain)"
        txs, tip = r.chain.list_transactions(), r.tip
    if a.zip1016:
        parts = a.zip1016.split(":")
        try:
            q, rv = int(parts[0]), int(parts[1])
            if len(parts) > 3:
                raise ValueError
        except (ValueError, IndexError):
            raise SystemExit("--zip1016 must be QUORUM_ZAT:REVIEW_UNTIL[:CAMPAIGN], e.g. 8000000:3150010") from None
        on = [parts[2]] if len(parts) == 3 else slugs
        if len(parts) == 3 and parts[2] not in slugs:
            raise SystemExit(f"--zip1016: campaign {parts[2]!r} is not in the source ({', '.join(slugs)})")
        rules = {s: Zip1016Rule(quorum_zat=q, review_until=rv) for s in on}
    return txs, slugs, props, tip, rules, src


def _vote_rules(a: argparse.Namespace, slugs: list[str]) -> dict[str, VoteRule] | None:
    if not (a.abstain or a.abstain_in_quorum or a.exclude_conflicted or a.delegation):
        return None
    rule = VoteRule(abstain=a.abstain or a.abstain_in_quorum, abstain_in_quorum=a.abstain_in_quorum,
                    exclude_conflicted=a.exclude_conflicted, delegation=a.delegation)
    return {s: rule for s in slugs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools quarterly", description=__doc__.split("\n\n")[0])
    ap.add_argument("--from", dest="from_h", type=int, help="first block height of the quarter (default: 0)")
    ap.add_argument("--to", dest="to_h", type=int, help="last block height (default: the tip)")
    ap.add_argument("--out", default="dist/quarterly", help="output directory (default dist/quarterly)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--mock", action="store_true", help="the app's demo chain (DEMO DATA)")
    src.add_argument("--from-export", metavar="FILE", help="an export file of python -m core.audit export")
    ap.add_argument("--fund", help="published campaigns and proposals for --from-export (default: those in the export)")
    ap.add_argument("--zip1016", metavar="QUORUM_ZAT:REVIEW_UNTIL[:CAMPAIGN]",
                    help="apply the zip1016 rule to every campaign, or only to CAMPAIGN")
    ap.add_argument("--abstain", action="store_true", help="abstain is a vote (shown, never the majority)")
    ap.add_argument("--abstain-in-quorum", action="store_true", help="abstain weight counts toward the quorum")
    ap.add_argument("--delegation", action="store_true", help="DELEG memos hand a code's weight to its delegate")
    ap.add_argument("--exclude-conflicted", action="store_true",
                    help="votes of a proposal's declared conflicted_codes do not count")
    ap.add_argument("--milestone-needs-seal", metavar="SLUG", action="append", default=[],
                    help="campaign rule: a milestone payout counts only after a Mör seal of its report")
    ap.add_argument("--mor-proof", metavar="PATH", action="append", default=[],
                    help="a Mör proof file or a directory of them (with --milestone-needs-seal)")
    ap.add_argument("--mor-seals", metavar="FILE", help="the sealer's seal transactions (mor-seals/1 or an export)")
    a = ap.parse_args(argv)
    from .report import safe_stdout

    safe_stdout()
    txs, slugs, props, tip, rules, source = _source(a)
    from_h = a.from_h if a.from_h is not None else 0
    to_h = a.to_h if a.to_h is not None else tip
    if from_h > to_h:
        ap.error("--from must not be above --to")
    vote_rules = _vote_rules(a, slugs)
    seal_rules = None
    if a.milestone_needs_seal:
        if not (a.mor_proof and a.mor_seals):
            ap.error("--milestone-needs-seal needs --mor-proof and --mor-seals")
        from core.audit_seal import load_mor

        ev = load_mor(a.mor_proof, a.mor_seals)
        seal_rules = {s: ev for s in a.milestone_needs_seal}
    dispute_seal = None
    if a.dispute_rules and a.mor_proof and a.mor_seals:  # the seals that resolutions name
        from core.audit_seal import load_mor

        dispute_seal = load_mor(a.mor_proof, a.mor_seals)
    q = quarterly(txs, slugs, props, tip, from_h, to_h, rules, source, vote_rules, seal_rules,
                  a.review_rules or None, a.block_hashes, a.dispute_rules or None, dispute_seal)
    md, cs = write(q, Path(a.out))
    k = sum(1 for _, ok, _ in q["checks"] if ok)
    print(f"{md}\n{cs}\nblocks {q['from_height']}..{q['to_height']}: {len(q['decisions'])} decisions, "
          f"{len(q['payouts'])} payouts, {len(q['flags'])} flags; "
          f"{'AUDIT PASS' if q['ok'] else 'AUDIT FAIL'} {k}/{len(q['checks'])}")
    for f in q["flags"]:
        print(f"  P{f['proposal']}: {f['flag']}")
    return 0 if q["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
