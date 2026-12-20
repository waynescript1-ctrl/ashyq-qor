"""python -m tools resources: each Category IV resource, the question it raises, and the code that answers it.

For every resource (buildz.cash Category IV, the forum threads, the Governance Portal, Agora, Konclave, ...)
the table states the concrete requirement or question, our answer in one sentence, what we do NOT answer,
and the evidence: pytest node ids, committed live-run files and testnet txids. The command fails if any
evidence is missing: a test id whose file or function does not exist, a run file that is not committed, or a
txid that the dated on-chain lookup (docs/runs/txids-2026-12-20.json) did not find.

  python -m tools resources            check the mapping (offline, a second)
  python -m tools resources --run      also run every mapped test with pytest
  python -m tools resources --json     the mapping as JSON
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TXIDS_RECORD = ROOT / "docs" / "runs" / "txids-2026-12-20.json"

RESOURCES: list[dict[str, Any]] = [
    {"id": "portal", "name": "Zcash Governance Portal (Shielded Labs)", "url": "https://governance.shieldedlabs.net/",
     "asks": "a published poll result anyone can reproduce: what each voting stack makes public and how to recount it",
     "answer": "every fund result is recomputed from chain rows by one command (core.audit verify), and the "
               "Valar Shielded Vote tallies the portal links are cross-checked across vote servers by cvc-check",
     "not": "we do not run a coinholder poll ourselves; the portal's own turnout numbers are not re-read",
     "tests": ["tests/unit/test_audit.py::test_verify_cli_passes_on_demo",
               "tests/test_cvc_check.py::test_recorded_servers_agree_and_key_matches_attestation",
               "tests/test_cvc_check.py::test_one_server_with_a_different_tally_is_a_mismatch"],
     "runs": ["docs/runs/cvc-check-2026-12-19.txt", "docs/runs/live-run-6.audit.txt"], "txids": []},
    {"id": "cvc", "name": "Coinholder Voting Chain + tally auditor", "url": "https://tally.valargroup.org/",
     "asks": "re-run the tally check against independent servers and the ratified election key",
     "answer": "cvc-check reads every listed vote server and compares tallies and ea_pk with the attestation",
     "not": "no full node, so the decryption check itself is not redone",
     "tests": ["tests/test_cvc_check.py::test_key_not_matching_the_attestation_is_a_mismatch",
               "tests/test_cvc_check.py::test_fewer_than_three_servers_is_not_a_pass",
               "tests/test_cvc_check.py::test_dated_live_run_is_committed_and_still_passes"],
     "runs": ["docs/runs/cvc-check-2026-12-19.txt"], "txids": []},
    {"id": "agora", "name": "Zcash Agora (one vote, one person)", "url": "https://github.com/nikkolasg/zcash-agora",
     "asks": "count people next to coins; ballots sealed until the close; a public log anyone recounts",
     "answer": "the tally publishes every counted vote, so a head count per side sits next to the weight; "
               "secret_ballot seals choices until the deadline (commit-reveal); with equal dues a club is one "
               "member, one vote; anyone with the viewing key recounts",
     "not": "no personhood proof: one person with several donor codes counts as several voters",
     "tests": ["tests/test_representation.py::test_head_count_sits_next_to_the_coin_weight",
               "tests/test_secret_ballot.py::test_before_the_deadline_nobody_reads_a_choice_or_a_running_tally",
               "tests/test_secret_ballot.py::test_reveal_after_the_deadline_counts_with_the_weight_at_the_deadline",
               "tests/test_club.py::test_demo_runs_the_four_steps_and_the_audit_passes",
               "tests/test_representation.py::test_known_limit_one_person_with_two_codes_is_two_heads"],
     "runs": ["docs/runs/live-run-4.audit.txt"], "txids": []},
    {"id": "59256", "name": "Governance in a Shielded World (forum 59256)",
     "url": "https://forum.zcashcommunity.com/t/59256",
     "asks": "bound what a vote can decide: cap and time-limit the money, stage decisions, public rules, "
             "conflict-of-interest rules",
     "answer": "a vote decides only its own proposal's amount; spends above it or before the result is final "
               "are flagged and not counted; payouts go by milestone and are held by a dispute or a missing "
               "report; weight_cap_zat bounds one code; the proposal text is anchored; conflicts are declared",
     "not": "a declared conflict is only as good as the declaration; a stolen vote key votes like its owner",
     "tests": ["tests/unit/test_governance.py::test_spend_flags",
               "tests/unit/test_governance.py::test_spend_under_approved_proposal",
               "tests/unit/test_governance_milestones.py::test_spends_are_counted_per_milestone",
               "tests/test_disputes.py::test_next_milestone_paid_during_an_open_dispute_is_flagged",
               "tests/test_zip1016_rules.py::test_payment_before_the_report_is_flagged",
               "tests/unit/test_audit.py::test_anchor_for_another_text_always_fails",
               "tests/test_governance_conflict.py::test_exclude_conflicted_keeps_the_conflicted_vote_out",
               "tests/test_weightcap.py::test_one_large_holder_decides_without_a_cap_and_not_with_one"],
     "runs": ["docs/runs/live-run-6.audit.txt"], "txids": []},
    {"id": "59310", "name": "Are Zcash users represented in today's polling? (forum 59310)",
     "url": "https://forum.zcashcommunity.com/t/59310",
     "asks": "small holders cannot move a coin-weighted result; how many humans voted; quorum; "
             "Sybil resistance of one-vote-per-wallet",
     "answer": "the same ballots give a coin result and a head count; weight_cap_zat lets ten small donors "
               "outvote one large one; a quorum turns too little turnout into no_quorum; Check my vote "
               "tells each voter whether the vote counted and why",
     "not": "a cap limits a code, not a person: splitting money across codes gets around it (tested)",
     "tests": ["tests/test_representation.py::test_head_count_sits_next_to_the_coin_weight",
               "tests/test_representation.py::test_quorum_turns_low_turnout_into_no_quorum",
               "tests/test_weightcap.py::test_cap_applies_to_the_eligible_weight_and_quorum",
               "tests/test_weightcap.py::test_known_limit_splitting_donations_across_codes_bypasses_the_cap",
               "tests/test_zip1016_rules.py::test_absolute_quorum_and_simple_majority",
               "tests/test_myvote.py::test_donations_votes_levels_and_reasons"],
     "runs": ["docs/runs/live-run-6.audit.txt"], "txids": []},
    {"id": "tracker", "name": "Zcash Grant Health Tracker", "url": "https://github.com/oolu4236/zcash-grant-tracker",
     "asks": "which grants are stalled (no milestone paid for 60+ days)",
     "answer": "our 40 replayed ZCG grants are cross-checked against the tracker at a pinned commit, every "
               "difference listed",
     "not": "the tracker's weekly job is not re-run here",
     "tests": ["tests/test_zcg_crossref.py::test_every_grant_is_found_in_the_tracker_at_a_pinned_commit",
               "tests/test_zcg_crossref.py::test_differences_are_stated_not_hidden"],
     "runs": ["docs/zcg_replay/CROSSREF.md"], "txids": []},
    {"id": "zcg-github", "name": "Zcash Community Grants (GitHub)",
     "url": "https://github.com/ZcashCommunityGrants/zcashcommunitygrants",
     "asks": "tie each grant to its application and milestones",
     "answer": "the replay links grants to their GitHub issue and reads them by our milestone rules",
     "not": "only 35 of 40 grants have an issue we could match",
     "tests": ["tests/test_zcg_crossref.py::test_github_issue_links_and_duplicates"],
     "runs": ["docs/zcg_replay/REPORT.md"], "txids": []},
    {"id": "konclave", "name": "Konclave treasury proposal (ZCG grant application, issue #486)",
     "url": "https://forum.zcashcommunity.com/t/grant-application-konclave-taking-the-viewing-key-off-the-coordinator/58165",
     "asks": "t of n members approve each treasury payment; each signer checks the payment against what was "
             "approved; the coordinator must not be trusted",
     "answer": "a payout needs a FROST 2-of-3 authorization naming the approved proposal, milestone and amount; "
               "one signer, another spend or a failed vote is refused; the audit flags a payout without one",
     "not": "the chain does not enforce it: one wallet key still signs the testnet spend",
     "tests": ["tests/test_frost_auth.py::test_one_signer_is_refused_even_if_it_claims_two",
               "tests/test_frost_auth.py::test_any_other_spend_is_refused",
               "tests/test_frost_auth.py::test_gate_refuses_a_proposal_that_did_not_pass",
               "tests/test_live_run6.py::test_payout_needs_two_of_three_and_refusals_send_nothing"],
     "runs": ["docs/runs/live-run-6.audit.txt"],
     "txids": ["1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518"]},
    {"id": "frost", "name": "ZF FROST", "url": "https://frost.zfnd.org/",
     "asks": "threshold signatures from the ZF crates, verifiable outside the signer",
     "answer": "the Rust ZF frost crates sign, Python verifies the same signature",
     "not": "the Orchard spend key is not the FROST group key",
     "tests": ["tests/test_frost_auth.py::test_rust_frost_signature_verifies_in_python",
               "tests/test_frost_auth.py::test_cargo_lock_pins_the_zf_crates"],
     "runs": ["docs/runs/live-run-6.audit.txt"],
     "txids": ["1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518"]},
    {"id": "testnet", "name": "Zcash Testnet", "url": "https://testnet.cipherscan.app/",
     "asks": "everything claimed happened on a public chain",
     "answer": "every txid the docs claim is looked up on a public explorer; the autopilot ran unattended on it",
     "not": "testnet coins have no value",
     "tests": ["tests/test_txids.py::test_main_all_found_exit_0_and_unreachable_exit_2",
               "tests/test_autopilot.py::test_committed_run_shows_cycles_and_a_paid_order"],
     "runs": ["docs/runs/txids-2026-12-20.txt", "docs/runs/autopilot-2026-12-20.txt"],
     "txids": ["4677ae4c0742176cd2d75ac8eea28f8af516d003139a6c215bb0ecb9cfab0b2a"]},
]

_NODE = re.compile(r"^(tests/[\w/]+\.py)::(test_\w+)$")


def problems(resources: list[dict[str, Any]] | None = None, root: Path = ROOT,
             txids_record: Path | None = None) -> list[str]:
    """Every piece of evidence that does not exist; [] when the mapping holds."""
    resources = RESOURCES if resources is None else resources
    rec = txids_record or root / TXIDS_RECORD.relative_to(ROOT)
    try:
        found = {r["txid"] for r in json.loads(rec.read_text(encoding="utf-8"))["rows"] if r.get("found")}
    except (OSError, ValueError, KeyError, TypeError):
        found = set()
    out = []
    for r in resources:
        rid = r.get("id", "?")
        for k in ("asks", "answer", "not", "url"):
            if not str(r.get(k) or "").strip():
                out.append(f"{rid}: no {k}")
        if not r.get("tests"):
            out.append(f"{rid}: no test")
        for node in r.get("tests", []):
            m = _NODE.match(node)
            if not m:
                out.append(f"{rid}: not a test id: {node}")
                continue
            f = root / m.group(1)
            if not f.is_file():
                out.append(f"{rid}: missing file {m.group(1)}")
            elif not re.search(rf"^(?:async )?def {m.group(2)}\(", f.read_text(encoding="utf-8"), re.M):
                out.append(f"{rid}: missing test {node}")
        for run in r.get("runs", []):
            if not (root / run).is_file():
                out.append(f"{rid}: missing run {run}")
        for t in r.get("txids", []):
            if t not in found:
                out.append(f"{rid}: txid {t[:12]} not found on chain in {rec.name}")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools resources", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", action="store_true", help="also run every mapped test")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.json:
        print(json.dumps(RESOURCES, ensure_ascii=False, indent=1))
    else:
        for r in RESOURCES:
            print(f"{r['name']}  {r['url']}\n  asks:    {r['asks']}\n  answer:  {r['answer']}\n  not:     {r['not']}")
            print("  evidence: " + ", ".join([t.split("::")[1] for t in r["tests"]] + r["runs"]
                                            + [f"tx {t[:12]}" for t in r["txids"]]))
    bad = problems()
    n_tests = sorted({t for r in RESOURCES for t in r["tests"]})
    if bad:
        print("\nFAIL:\n  " + "\n  ".join(bad))
        return 1
    print(f"\nPASS: {len(RESOURCES)} resources, {len(n_tests)} tests, "
          f"{len({x for r in RESOURCES for x in r['runs']})} run files, "
          f"{len({x for r in RESOURCES for x in r['txids']})} txids found on chain")
    if a.run:
        return subprocess.call([sys.executable, "-m", "pytest", "-q", *n_tests], cwd=ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
