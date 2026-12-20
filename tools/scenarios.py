"""python -m tools scenarios [KEY ...] [--live] [--list] [--write | --check]: twenty questions a sceptical
reviewer asks, each answered by tests that run offline.

Every scenario names a command a person can run and the tests that break if the answer stops being true.
The runner starts pytest once on all named tests (offline, no keys) and prints one line per scenario:
PASS when every required test passed, FAIL otherwise; the last line is "SCENARIOS PASS n/n" or
"SCENARIOS FAIL k/n: keys". Optional tests (they need a sibling checkout such as zip321-kit or a Rust
toolchain) run when they can and never turn a PASS into a FAIL by skipping; a failing optional test fails.

  --live    also run each scenario's live command (public explorer, Overpay key): marked LIVE, network needed
  --list    the questions and their commands only, nothing run
  --write   regenerate docs/SCENARIOS.md from this list (--check: compare only, exit 1 on a difference)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "SCENARIOS.md"

SC = "tests/test_security_claims.py"
RT = "tests/test_redteam.py::test_attack_is_rejected"


@dataclass(frozen=True)
class Scenario:
    key: str
    question: str
    answer: str
    command: str
    tests: list[str]
    optional: list[str] = field(default_factory=list)
    live: str = ""


SCENARIOS: list[Scenario] = [
    Scenario(
        "double-vote", "I vote twice, or the same vote transaction is read twice. Does my weight count twice?",
        "No. Rows are unique by txid and direction, so a re-read row counts once (this was a real bug, fixed). "
        "A second vote of the same donor code replaces the first; a copied vote memo is `stale_key`. In the "
        "anonymous mode a token's nullifier counts once, a second ballot is `double_vote`.",
        "python -m tools redteam",
        [f"{SC}::test_same_txid_read_twice_counts_once", f"{SC}::test_second_vote_of_the_same_code_replaces_the_first",
         f"{SC}::test_replayed_vote_memo_in_a_new_tx_is_stale", "tests/test_anonvote.py::test_same_block_copies",
         f"{RT}[double_vote]", f"{RT}[duplicate_txid]"]),
    Scenario(
        "late-vote", "A vote mined after the deadline: does it count?",
        "No: `late`. A donation mined after the deadline gives no weight either. The same holds for a sealed "
        "(`secret_ballot`) reveal after its window and for an anonymous ballot after the round's window.",
        "python -m tools redteam",
        [f"{SC}::test_vote_after_the_deadline_is_late_and_late_donations_give_no_weight",
         "tests/test_commit_reveal.py::test_reveal_after_the_window_is_late",
         "tests/test_anonvote.py::test_full_round_every_status", f"{RT}[vote_after_deadline]"]),
    Scenario(
        "foreign-code", "Donor codes are public. I put someone else's code in a vote memo.",
        "A vote must reveal the next key of the code owner's hash chain. Any other key, a guessed one or the "
        "voter's own, is `bad_key` with no weight; a key copied from the owner's earlier vote is `stale_key`. "
        "The owner's own next vote still counts.",
        "python -m tools redteam",
        ["tests/test_scenarios.py::test_a_vote_under_another_members_code_with_ones_own_key_is_bad_key",
         f"{SC}::test_copied_key_with_flipped_choice_is_stale",
         "tests/test_retally.py::test_a_forged_vote_key_does_not_count", f"{RT}[forged_vote_copied_code]"]),
    Scenario(
        "forged-token", "Anonymous mode: I forge a token, or blind-sign one with my own RSA key.",
        "`bad_signature`: each ballot's token is checked with RSA-PSS (RFC 9474) under the round's issuer key. "
        "The RFC's own test vectors pass and tampered ones fail; the separate recount catches a changed result.",
        "python -m tools anonvote demo",
        ["tests/test_rfc9474_vectors.py::test_forged_and_tampered_signatures_fail",
         "tests/test_anonvote.py::test_full_round_every_status",
         "tests/test_anon_round.py::test_separate_recount_catches_a_changed_result"]),
    Scenario(
        "other-round-token", "Anonymous mode: a valid token from round 1 used in round 2.",
        "Refused: the round id is inside the signed message, so under round 2's key it is `bad_signature`. "
        "Round 2 on testnet refused a real round-1 token this way (docs/ANON_VOTE.md). A key level shown in "
        "one round's public log cannot get a token in the next round.",
        "python -m tools retally anon",
        ["tests/test_anonvote.py::test_a_token_of_another_round_does_not_verify",
         "tests/test_anonvote.py::test_a_key_shown_in_one_log_cannot_get_a_token_in_the_next_round",
         "tests/test_anon_round.py::test_separate_recount_agrees"]),
    Scenario(
        "memo-amount", "I send 0.001 ZEC with a memo that says \"100 ZEC\". What weight do I get?",
        "0.001 ZEC. The donation memo has no amount field; the note is text. Vote weight, the raised total, "
        "the audit and the wish summary all take the amount the chain carries.",
        "python -m tools redteam",
        ["tests/test_scenarios.py::test_an_amount_written_in_the_memo_moves_nothing",
         "tests/test_wishes.py::test_spoofing_does_not_move_wishes_or_spending",
         f"{RT}[underpayment]", f"{RT}[overpayment]"]),
    Scenario(
        "unconfirmed", "A donation still in the mempool, with no confirmations: is it counted?",
        "No. It is shown as pending, outside the raised total and the balance, and gives no vote weight. A "
        "reorg that drops a row rolls it back and the vote it backed becomes pending again.",
        "python -m tools redteam",
        ["tests/test_scenarios.py::test_an_unconfirmed_donation_is_pending_and_gives_no_weight",
         "tests/unit/test_governance.py::test_weight_counts_repeated_code_and_ignores_unconfirmed",
         f"{RT}[vote_weight_unconfirmed]", f"{RT}[reorg_rollback]"]),
    Scenario(
        "spend-unapproved", "The fund spends on a proposal donors rejected, or on no proposal at all.",
        "The spend is public to everyone with the viewing key, flagged `not_approved`, not counted as the "
        "proposal's spending, and the audit FAILs. The network does not block the payment: this is evidence, "
        "not prevention. With FROST 2-of-3 the payout gate refuses to authorize a proposal that did not pass.",
        "python -m tools redteam",
        ["tests/unit/test_governance.py::test_spend_flags", f"{SC}::test_spend_without_an_anchored_proposal",
         "tests/test_frost_auth.py::test_gate_refuses_a_proposal_that_did_not_pass", f"{RT}[spend_rejected_proposal]"],
        ["tests/test_frost_auth.py::test_audit_flags_a_payout_without_authorization"]),
    Scenario(
        "early-payout", "The fund pays out before the vote's deadline.",
        "Flagged `before_deadline` and not counted; a payout within 10 blocks after the deadline (reorg depth) "
        "is `before_finality`. The audit FAILs on both.",
        "python -m tools redteam",
        [f"{SC}::test_spend_before_deadline_plus_finality_is_flagged_and_not_counted", f"{RT}[spend_before_deadline]"]),
    Scenario(
        "frost-one-signature", "FROST 2-of-3: one treasurer signs alone and claims two signers.",
        "Refused: the signer list is a claim, the signature is the proof, and one share does not verify under "
        "the group key. Another group key, a reused authorization or any changed field (amount, recipient, "
        "proposal, milestone, network) is refused too. Limit: the 2-of-3 signs the payout's authorization "
        "message; a FROST-signed Orchard spend itself is not built (docs/FROST.md).",
        "python -m tools frost demo",
        ["tests/test_frost_auth.py::test_one_signer_is_refused_even_if_it_claims_two",
         "tests/test_frost_auth.py::test_other_group_key_and_reuse_are_refused",
         "tests/test_frost_auth.py::test_any_other_spend_is_refused"],
        ["tests/test_frost_auth.py::test_ccf_round_pays_only_with_two_of_three"]),
    Scenario(
        "seal-tamper", "Someone edits a report file after the fund sealed it with Mör.",
        "`seal --verify` FAILs and names the file; changing the file and the manifest together still fails on "
        "the Merkle proof against the root sealed on chain. The committed seals verify offline.",
        "python -m tools seal --verify",
        ["tests/test_seal_cmd.py::test_tampered_file_fails_and_is_named",
         "tests/test_seal_cmd.py::test_file_and_manifest_changed_together_still_fail_on_the_proof",
         "tests/test_seal_cmd.py::test_committed_seals_verify_offline",
         "tests/test_period_seal.py::test_forged_manifest_file_hash_is_flagged"]),
    Scenario(
        "txid-missing", "A txid in the README does not exist on chain.",
        "`txids` looks every claimed txid up on a public explorer: one not found is a FAIL, and an explorer "
        "that cannot be reached is a FAIL too, never a pass. Offline it checks format and explorer links.",
        "python -m tools txids --offline",
        ["tests/test_verify_all.py::test_txids_one_missing_is_a_fail",
         "tests/test_verify_all.py::test_txids_unreachable_explorer_is_a_fail",
         "tests/test_txids.py::test_lookup_not_found_and_unreachable",
         "tests/test_txids.py::test_repository_docs_offline_clean"],
        live="python -m tools txids"),
    Scenario(
        "report-replay", "Paid report: I replay the payment, or the service restarts mid-order. Two reports?",
        "One payment, one report. A re-read txid is ignored; a second payment with the same nonce is "
        "`duplicate` (kept and shown in the books, nothing ordered, no refund); the nonce reused for another "
        "report is `conflict`. A restart mid-order reuses the same idempotency key, so Overpay charges once.",
        "python -m tools paidreport demo",
        [f"{SC}::test_paid_report_replays_never_order_a_second_report",
         "tests/test_paid_once.py::test_a_restart_mid_order_does_not_pay_twice",
         "tests/test_payment_outcomes.py::test_a_restart_between_two_deliveries_orders_nothing_twice",
         "tests/test_payment_outcomes.py::test_committed_testnet_run_shows_every_outcome_and_no_redelivery"]),
    Scenario(
        "underpaid", "Paid report: I pay less than the price.",
        "Nothing is delivered; the order shows the missing amount and waits. A top-up with the same memo "
        "completes it and the report is delivered once. Over HTTP 402 the answer asks for the rest.",
        "python -m tools scenarios underpaid",
        [f"{SC}::test_paid_report_underpaid_waits_then_a_top_up_delivers_once",
         "tests/test_http_402.py::test_underpaid_asks_for_the_rest_and_conflicts_are_409",
         "tests/test_api.py::test_underpayment_reported_by_lookup"]),
    Scenario(
        "wrong-address", "A payment goes to another address than the quoted one.",
        "Only what the service's own viewing key sees can deliver, so a payment to another address delivers "
        "nothing (and we cannot refund what never reached us). Our buyer program refuses to pay a link whose "
        "address differs from the quote, a changed amount or a mainnet address; the service refuses to quote "
        "an address of the other network; outgoing rows never deliver.",
        "python -m tools scenarios wrong-address",
        ["tests/test_buyer.py::test_link_to_another_address_is_never_paid",
         "tests/test_buyer.py::test_mainnet_or_changed_terms_are_never_paid",
         "tests/test_mainnet_guard.py::test_quote_refuses_an_address_of_the_other_network",
         f"{SC}::test_paid_report_ignores_outgoing_and_unknown_campaigns"]),
    Scenario(
        "zip321-swap", "The ZIP 321 payment link is swapped on the way (another payee, a bigger amount).",
        "The buyer runs zip321-kit's guard on the link before paying: another payee, an amount over the cap, "
        "the other network or a seed phrase in the memo is DENY, and nothing is paid. The recorded testnet "
        "run (one DENY paid nothing, one ALLOW paid one txid) is re-checked by verify-all; the path check "
        "fails on a link to another address. Without the kit next to the checkout the buyer says so and "
        "keeps its own address and cap checks.",
        "python -m tools verify-all --offline",
        ["tests/test_verify_all.py::test_buyer_guard_record_holds",
         "tests/test_verify_all.py::test_buyer_guard_changed_record_fails",
         "tests/test_path_full.py::test_a_link_to_another_address_fails",
         "tests/test_buyer.py::test_amount_over_the_cap_is_never_paid"],
        ["tests/test_buyer_guard.py::test_guard_refuses",
         "tests/test_buyer_guard.py::test_agent_pays_after_allow_and_nothing_after_deny"]),
    Scenario(
        "hidden-spend", "The fund leaves a spend off its page.",
        "The audit is recomputed from what the published viewing key shows, not from the page: the audit "
        "fails when the app's numbers differ from the chain rows, and `crosscheck` against your own watch-only "
        "wallet marks a transaction the wallet sees but the audit lacks as MISMATCH. Limit: the key shows "
        "only this fund's address; money the organiser moves through another wallet is not seen.",
        "python -m core.audit verify --mock",
        ["tests/test_crosscheck.py::test_extra_wallet_tx", "tests/test_crosscheck.py::test_missing_tx",
         "tests/test_redteam.py::test_harness_notices_app_and_audit_disagreeing",
         "tests/test_rules_map.py::test_a_tampered_tally_or_total_fails_the_audit_self_checks"],
        live="python -m tools crosscheck AUDIT.json YOUR_WALLET.json"),
    Scenario(
        "homoglyph-wish", "A donor's wish uses a look-alike letter: \"#mеd\" with a Cyrillic е.",
        "It is counted as `unknown`, not as #med: full-width signs, Cyrillic letters and zero-width spaces "
        "never match a category. In memos, a look-alike prefix, slug or donor code credits nobody.",
        "python -m tools redteam",
        ["tests/test_wishes.py::test_look_alike_words_are_unknown_not_a_category",
         f"{RT}[confusable_prefix]", f"{RT}[confusable_slug]", f"{RT}[confusable_code_kelvin]",
         f"{RT}[zero_width_in_donor_code]"]),
    Scenario(
        "report-mode", "The fund runs in report mode. Can donors still vote?",
        "No. The API refuses votes and delegations with 409 `voting_off`; the page, the campaign list and "
        "`/api/proposals` show no proposals or tallies for it; and a fund file that sets report mode and publishes proposals refuses to load. Report "
        "mode is the default; voting is the fund's `\"mode\": \"vote\"`.",
        "python -m tools scenarios report-mode",
        ["tests/test_wishes.py::test_report_mode_hides_voting", "tests/test_wishes.py::test_categories_and_mode_are_checked",
         "tests/test_scenarios.py::test_report_mode_hides_proposals_from_the_proposal_endpoints_too"]),
    Scenario(
        "overpay-down", "What if Overpay is down?",
        "A paid order still gets its report: on `upstream_unavailable` the next model is tried, and when all "
        "refuse, the template built from the audit's numbers is published with an honest note, 0 cents "
        "charged. Without a confirmed payment nothing is delivered. The page shows the last real Overpay "
        "probe as it was (the committed one is a rejected probe). Refunds are not built: overpayments and "
        "duplicates are kept and shown in the books.",
        "python -m tools paidreport demo",
        ["tests/test_overpay_fallback.py::test_upstream_unavailable_moves_to_the_next_model",
         "tests/test_overpay_fallback.py::test_every_model_rejected_keeps_the_template_with_an_honest_note",
         f"{SC}::test_paid_report_unpaid_waits_and_orders_nothing",
         "tests/test_overpay_status.py::test_transport_error_keeps_only_the_type",
         "tests/test_overpay_status.py::test_committed_status_is_a_real_rejected_probe"],
        live="python -m tools overpay-status"),
]


def _matches(node: str, case: str) -> bool:
    """A named node matches itself and, without a [param], every parametrized case of it."""
    return case == node or ("[" not in node and case.startswith(node + "["))


def _outcomes(junit: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for tc in ET.parse(junit).getroot().iter("testcase"):
        file = tc.get("classname", "").replace(".", "/") + ".py"
        node = f"{file}::{tc.get('name')}"
        kinds = {c.tag for c in tc}
        out[node] = ("failed" if kinds & {"failure", "error"} else "skipped" if "skipped" in kinds else "passed")
    return out


def run_tests(nodes: list[str]) -> dict[str, str]:
    with tempfile.TemporaryDirectory() as d:
        junit = Path(d) / "scenarios.xml"
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "junit_family=xunit1",
               f"--junitxml={junit}", *nodes]
        subprocess.run(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return _outcomes(junit) if junit.is_file() else {}


def verdict(s: Scenario, outcomes: dict[str, str]) -> tuple[bool, str]:
    passed = failed = skipped = 0
    missing = []
    for node in s.tests + s.optional:
        cases = [o for c, o in outcomes.items() if _matches(node, c)]
        required = node in s.tests
        if not cases or (required and all(o == "skipped" for o in cases)):
            if required:
                missing.append(node.split("::")[-1])
            skipped += max(1, len(cases))
            continue
        failed += sum(o == "failed" for o in cases)
        passed += sum(o == "passed" for o in cases)
        skipped += sum(o == "skipped" for o in cases)
    ok = failed == 0 and not missing and passed > 0
    note = f"{passed} passed" + (f", {failed} failed" if failed else "") + (f", {skipped} skipped" if skipped else "")
    if missing:
        note += f"; did not run: {', '.join(missing)}"
    return ok, note


def by_hand(s: Scenario) -> bool:
    """A live command with placeholders (your own wallet's files) is printed, not run."""
    return "YOUR_" in s.live


def run_live(s: Scenario) -> tuple[bool, str]:
    r = subprocess.run(s.live.split(), cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = (r.stdout.strip().splitlines() or [""])[-1][:120]
    return r.returncode == 0, f"exit {r.returncode}: {tail}"


def render_doc() -> str:
    lines = [
        "# Twenty questions a sceptic asks",
        "",
        "Each question has a short answer, a command you can run, and the tests that break if the answer stops "
        "being true. All of them run offline in one command:",
        "",
        "```bash",
        "python -m tools scenarios            # one line per question, last line SCENARIOS PASS n/n",
        "python -m tools scenarios late-vote  # one question",
        "python -m tools scenarios --live     # also the live checks (public explorer, Overpay key): marked LIVE",
        "```",
        "",
        "Optional tests need a sibling checkout (zip321-kit) or a Rust toolchain; they run when they can, and "
        "a question passes only if every required test ran and passed and no optional test failed. Live checks need the network and are not part "
        "of the offline verdict. This file is generated from `tools/scenarios.py` (`python -m tools scenarios "
        "--write`); `tests/test_scenarios.py` keeps them equal.",
        "",
    ]
    for i, s in enumerate(SCENARIOS, 1):
        lines += [f"## {i}. {s.question}", "", s.answer, "", f"- Run: `{s.command}`",
                  f"- Just this question: `python -m tools scenarios {s.key}`"]
        if s.live:
            lines.append(f"- Live (network): `{s.live}`")
        lines.append("- Tests: " + ", ".join(f"`{t}`" for t in s.tests))
        if s.optional:
            lines.append("- Optional tests: " + ", ".join(f"`{t}`" for t in s.optional))
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools scenarios", description=__doc__.split("\n")[0])
    ap.add_argument("keys", nargs="*", help="run only these scenarios")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--list", action="store_true")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.write or a.check:
        new = render_doc()
        old = DOC.read_text(encoding="utf-8") if DOC.is_file() else ""
        if a.check:
            print("docs/SCENARIOS.md is current" if old == new else "docs/SCENARIOS.md differs: run --write")
            return 0 if old == new else 1
        DOC.write_bytes(new.encode("utf-8"))
        print(f"wrote {DOC.relative_to(ROOT)} ({len(SCENARIOS)} scenarios)")
        return 0
    known = {s.key for s in SCENARIOS}
    bad = [k for k in a.keys if k not in known]
    if bad:
        print(f"unknown scenario: {', '.join(bad)}; known: {', '.join(sorted(known))}")
        return 2
    chosen = [s for s in SCENARIOS if not a.keys or s.key in a.keys]
    if a.list:
        for i, s in enumerate(chosen, 1):
            print(f"{i:2}. {s.key:20} {s.question}\n    {s.command}")
        return 0
    nodes = sorted({n for s in chosen for n in s.tests + s.optional})
    print(f"running {len(nodes)} tests for {len(chosen)} scenarios offline ...", flush=True)
    outcomes = run_tests(nodes)
    failed = []
    for i, s in enumerate(chosen, 1):
        ok, note = verdict(s, outcomes)
        print(f"{'PASS' if ok else 'FAIL'}  {i:2}. {s.key:20} {note}")
        if not ok:
            failed.append(s.key)
    if a.live:
        print()
        for s in chosen:
            if s.live and by_hand(s):
                print(f"LIVE BY HAND  {s.key:20} {s.live}")
            elif s.live:
                ok, note = run_live(s)
                print(f"LIVE {'PASS' if ok else 'FAIL'}  {s.key:20} {s.live}  ({note})")
    n = len(chosen)
    print(f"\nSCENARIOS {'FAIL ' + str(n - len(failed)) + '/' + str(n) + ': ' + ', '.join(failed) if failed else f'PASS {n}/{n}'}"
          + " (offline)")
    return 1 if failed else 0


if __name__ == "__main__":
    os.chdir(ROOT)
    raise SystemExit(main())
