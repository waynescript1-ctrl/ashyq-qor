# Rules map: rule, attack, test, testnet

One row per rule the core enforces: every status, flag and audit line that `core/governance.py`, `core/ballot.py`,
`core/disputes.py`, `core/draw.py` and `core/audit.py` can emit to stop something. Each row names the attack the
rule stops, the test that runs that attack against the code, and a testnet run where the rule fired on real chain
rows. "offline only" means no live run so far gave the rule anything to catch; the live audits still run every
line that applies to their campaigns.

`tests/test_rules_map.py` keeps this table honest: it reads the rule names out of the code and fails when one has no
row (or a row has no rule left), and it fails when a named test does not exist.

Ids: `vote:` a vote row's status, `ballot:` a sealed vote (rule `secret_ballot`), `proposal:` a proposal's status
or flag, `spend:` a payout's flag (a flagged payout is not counted), `dispute:` a DISPUTE or RESOLVE memo (rule
`dispute_window`), `review:` a reviewer's opinion (rule `review_draw`), `audit:` a line of `python -m core.audit
verify`. Txids are shortened; the run documents link each one to an explorer.

## Votes

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `vote:pending` | Only mined rows count; a vote in the mempool or undone by a reorg waits | Counting a vote that may never be mined, or that a reorg removes | `tests/unit/test_governance.py::test_reorg_moves_vote_back_to_pending` | offline only |
| `vote:no_weight` | A code counts only with a confirmed donation to the campaign by the deadline | Votes from codes that never gave (free memos anyone can send) | `tests/test_security_claims.py::test_vote_from_a_code_that_never_donated_has_no_weight` | [LIVE_RUN_5.md](LIVE_RUN_5.md) row 9: VOTE of a code that never donated `d54632f5…`, block 4763610, not counted |
| `vote:bad_key` | The vote key must hash down to the donor code | Voting with someone else's public donor code | `tests/unit/test_governance.py::test_forged_key_is_rejected` | [LIVE_RUN_5.md](LIVE_RUN_5.md) row 10: VOTE with C's code and another chain's key `ef482521…`, block 4763613, not counted |
| `vote:stale_key` | A key level must be above every earlier level of the code; a copy in the same block cancels | Replaying a vote memo seen on chain or in the mempool, or flipping its choice | `tests/test_security_claims.py::test_replayed_vote_memo_in_a_new_tx_is_stale`, `tests/test_security_claims.py::test_mempool_copy_in_the_same_block_counts_for_no_one_and_the_donor_recovers` | [LIVE_RUN_5.md](LIVE_RUN_5.md) row 8: A's vote memo copied into a new tx `bdfb6104…`, block 4763607, not counted; the original counts |
| `vote:replaced` | One code, one vote per proposal: the last counted vote wins | Voting twice with the same donation | `tests/test_security_claims.py::test_second_vote_of_the_same_code_replaces_the_first` | [LIVE_RUN_5.md](LIVE_RUN_5.md) rows 6 and 7: B's yes `6b0a16a5…` (block 4763600) replaced by B's no `6255ab78…` (block 4763603) |
| `vote:late` | A vote mined after the deadline does not count | Changing the result once the outcome is known | `tests/test_security_claims.py::test_vote_after_the_deadline_is_late_and_late_donations_give_no_weight` | [LIVE_RUN_5.md](LIVE_RUN_5.md) row 13: VOTE `0aa6e793…`, block 4763696, after the deadline 4763692, not counted |
| `vote:wrong_campaign` | A vote counts only in the campaign its memo names | Spending weight from one fund on another fund's proposal | `tests/unit/test_governance.py::test_vote_for_proposal_of_other_campaign_is_ignored` | [LIVE_RUN_5.md](LIVE_RUN_5.md) row 12: VOTE on P6 naming kitaphana-r3 `d0646a4d…`, block 4763616, not counted |
| `vote:unknown_proposal` | A vote for a proposal that does not exist counts nowhere, and its key level is used up | Pre-voting an unpublished proposal number, hoping it binds later | `tests/test_rules_map.py::test_vote_for_a_proposal_that_does_not_exist_counts_nowhere_and_burns_its_key` | [LIVE_RUN_5.md](LIVE_RUN_5.md) row 11: VOTE on P99 `33b6292b…`, block 4763614, counted nowhere, key level 0 used up |
| `vote:voted_before_review_end` | Under `zip1016`, votes inside the public review window do not count | Rushing a vote before others have read the proposal | `tests/test_zip1016_rules.py::test_votes_in_the_review_window_do_not_count` | [LIVE_ROUND.md](LIVE_ROUND.md) step 5: D's vote `36eba404…`, block 4762195, not counted |
| `vote:abstain_ignored` | Under `zip1016` with abstain off, an abstain is no vote | Padding the quorum with abstentions the rule does not allow | `tests/test_zip1016_rules.py::test_absolute_quorum_and_simple_majority` | offline only |
| `vote:self_vote` | A recipient's declared codes are shown apart, and excluded under `exclude_self_votes` | The recipient voting money to itself | `tests/test_selfvote.py::test_exclude_self_votes_keeps_the_recipient_out_of_the_result` | offline only |
| `vote:conflict` | A declared conflicted code is shown apart, and excluded under `exclude_conflicted` | A committee member with a stake deciding the vote | `tests/test_governance_conflict.py::test_exclude_conflicted_keeps_the_conflicted_vote_out` | offline only |
| `vote:capped` | Under `weight_cap_zat` one code's weight is capped | One large holder deciding alone | `tests/test_weightcap.py::test_one_large_holder_decides_without_a_cap_and_not_with_one` | offline only |

## Sealed votes (`secret_ballot`)

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `ballot:sealed` | Until the deadline a vote is a commitment: no choice and no running tally is readable | Herding voters with a visible running tally, or buying votes on sight | `tests/test_secret_ballot.py::test_before_the_deadline_nobody_reads_a_choice_or_a_running_tally` | [LIVE_RUN_4.md](LIVE_RUN_4.md) rows 5 and 6: VCOMMIT `d277fcea…` and `327bde26…`, choices hidden until the reveal |
| `ballot:unsealed` | A plain vote under the rule is flagged and not counted | Publishing a choice early to steer others | `tests/test_secret_ballot.py::test_attack_plain_vote_under_the_rule_is_unsealed_and_not_counted` | [LIVE_RUN_4.md](LIVE_RUN_4.md) row 7: plain VOTE `975826ac…`, block 4763351, not counted |
| `ballot:not_revealed` | A commitment never opened in the reveal window counts for nothing | Claiming a vote whose choice was never shown | `tests/test_secret_ballot.py::test_a_voter_who_never_reveals_keeps_the_choice_hidden_and_is_not_counted` | offline only |
| `ballot:reveal_early` | A reveal at or before the deadline does not count | Opening a choice while voting is still open | `tests/test_secret_ballot.py::test_attack_reveal_before_the_deadline_does_not_count_then_a_proper_reveal_does` | offline only |
| `ballot:reveal_late` | A reveal after the reveal window does not count | Waiting to see the others' choices before opening | `tests/test_secret_ballot.py::test_attack_late_reveal_and_duplicate_reveal` | offline only |
| `ballot:reveal_mismatch` | A reveal must re-hash to the code's binding commitment | Someone else sending a reveal that turns a no into a yes | `tests/test_secret_ballot.py::test_attack_wrong_salt_or_flipped_choice_is_a_mismatch` | [LIVE_RUN_4.md](LIVE_RUN_4.md) row 8: VREVEAL `54b7961c…`, block 4763386, opened nothing |
| `ballot:reveal_without_commit` | A reveal with no binding commitment counts for nothing | Voting by reveal alone after the deadline | `tests/test_secret_ballot.py::test_reveal_without_commit_and_commit_after_the_deadline` | offline only |
| `ballot:duplicate` | A commitment opens once | Counting one sealed vote twice | `tests/test_secret_ballot.py::test_attack_late_reveal_and_duplicate_reveal` | offline only |

## Proposals

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `proposal:approved` | Approved only when yes weight is above no weight after the deadline; a tie is rejected | A minority result reported as a decision | `tests/test_governance_choices.py::test_a_tie_of_for_and_against_is_rejected_whatever_abstains` | [LIVE_RUN.md](LIVE_RUN.md): P1 approved, yes 0.03 against no 0.02 ZEC |
| `proposal:no_quorum` | With a quorum, too little weight taking part means no decision | A tiny minority deciding for everyone | `tests/unit/test_security_core.py::test_quorum_blocks_a_decision_by_a_tiny_minority` | [LIVE_RUN_5.md](LIVE_RUN_5.md): P6 yes 0.002 against no 0.001, but 0.003 of 0.004 eligible is below the 80 % quorum: no_quorum, payout refused |
| `proposal:not_anchored` | A proposal without its text pinned on chain is flagged; with anchors required it cannot pass | Publishing a proposal text the fund can later deny | `tests/test_security_claims.py::test_spend_without_an_anchored_proposal` | offline only |
| `proposal:anchor_mismatch` | The text must hash to the first anchor | Editing the amount, recipient or deadline after people voted | `tests/test_security_claims.py::test_tampered_proposal_text_does_not_match_the_anchored_hash` | offline only |
| `proposal:anchored_late` | An anchor after the deadline is flagged | Pinning a text only once the result is known | `tests/test_anchor_first_pin.py::test_late_is_judged_on_the_first_pin` | offline only |
| `proposal:vetoed` | Under `zip1016`, a VETO the fund sends ends the proposal; later payouts are flagged | Paying out a proposal the key holders stopped | `tests/test_zip1016_rules.py::test_veto_from_the_fund_blocks_the_proposal_and_later_spends` | [LIVE_ROUND.md](LIVE_ROUND.md) step 9: VETO of P3 `6725d535…`, block 4762206 |
| `proposal:milestone_overdue` | Under `zip1016`, an approved proposal whose milestone report is missing by its due height is flagged | A grant that stops reporting and keeps its approval quietly | `tests/test_zip1016_rules.py::test_missing_report_after_the_due_height_is_overdue` | offline only |
| `proposal:over_amount` | Counted spends above the proposal's amount are flagged | Paying more than donors approved | `tests/unit/test_governance.py::test_spend_flags` | offline only |
| `proposal:over_milestone` | A tranche paid past its own amount is flagged | Pulling later tranches forward into the first | `tests/unit/test_governance_milestones.py::test_over_milestone_and_unknown_milestone` | offline only |
| `proposal:disputed` | Under `dispute_window`, disputing weight at the threshold marks the payout disputed | A payout for work donors say was not done passing unnoticed | `tests/test_disputes.py::test_disputes_reaching_the_threshold_mark_the_payout_and_keep_the_original_decision` | [LIVE_RUN_3.md](LIVE_RUN_3.md) row 11: DISPUTE `c6b82f79…`, block 4763164 |

## Payouts

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `spend:not_approved` | A payout under a proposal that was not approved is flagged, not counted | Spending under a rejected proposal | `tests/unit/test_governance.py::test_spend_flags` | offline only |
| `spend:before_deadline` | A payout while the vote is still open is flagged | Paying before donors finished voting | `tests/test_security_claims.py::test_spend_before_deadline_plus_finality_is_flagged_and_not_counted` | offline only |
| `spend:before_finality` | A payout at or below deadline + 10 blocks is flagged | Paying on a result a reorg can still flip | `tests/unit/test_governance.py::test_spend_mined_before_finality_is_flagged_not_counted` | [LIVE_RUN_1.md](LIVE_RUN_1.md): spend `93ab1049…`, block 4755292, 3 blocks after the deadline, flagged on recount |
| `spend:wrong_campaign` | A receipt naming another campaign under this proposal's number is flagged | Borrowing one fund's approval for another fund's payout | `tests/test_rules_map.py::test_spend_receipt_naming_another_campaign_is_flagged_not_counted` | offline only |
| `spend:unknown_milestone` | A receipt naming a tranche the anchored text lacks is flagged | Inventing an extra tranche | `tests/test_security_claims.py::test_spend_naming_a_milestone_the_anchored_text_lacks_is_flagged` | offline only |
| `spend:vetoed` | A payout after the fund's veto is flagged | Paying out a vetoed proposal | `tests/test_zip1016_rules.py::test_veto_from_the_fund_blocks_the_proposal_and_later_spends` | offline only; live the payout was refused before sending ([LIVE_ROUND.md](LIVE_ROUND.md) step 10) |
| `spend:paid_without_report` | Under `zip1016`, tranche k+1 needs the pinned report of tranche k first | Paying the next tranche with no report on the last | `tests/test_zip1016_rules.py::test_payment_before_the_report_is_flagged` | offline only |
| `spend:paid_without_sealed_report` | Under `milestone_needs_seal`, a tranche counts only after a verified Mör seal of its report | Paying against a report that can be edited later | `tests/test_sealed_milestones.py::test_missing_seal_reference_is_flagged_and_not_counted` | offline only |
| `spend:paid_without_period_seal` | Under `payout_needs_period_seal`, a payout after a period ended must cite that period's seal | Paying on while the last period's books stay unsealed | `tests/test_period_seal.py::test_payout_after_the_period_end_without_the_seal_word_is_flagged` | offline only |
| `spend:paid_during_dispute` | While a payout is disputed, the proposal's later payouts are held | Paying the rest before the dispute is resolved | `tests/test_disputes.py::test_next_milestone_paid_during_an_open_dispute_is_flagged` | [LIVE_RUN_3.md](LIVE_RUN_3.md): M2 payout `149999e3…` is flagged when the audit runs without the resolution's seal evidence (FAIL 10/13) |
| `spend:paid_after_reverse` | After the committee reverses a payout, later payouts stay held | Paying on after the work was judged not done | `tests/test_disputes.py::test_sealed_reverse_keeps_later_payouts_held` | offline only |

## Disputes (`dispute_window`)

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `dispute:no_rule` | Without the rule a DISPUTE memo has no effect, and says so | Holding payouts of a fund that never agreed to disputes | `tests/test_disputes.py::test_myvote_shows_own_disputes` | offline only |
| `dispute:unknown_proposal` | A dispute of a proposal that does not exist holds nothing | Disputing a made-up proposal id | `tests/test_disputes.py::test_dispute_of_a_proposal_that_does_not_exist_holds_nothing` | offline only |
| `dispute:wrong_campaign` | A dispute counts only in the campaign its memo names | Donors of another fund holding this fund's payouts | `tests/test_disputes.py::test_dispute_naming_another_campaign_is_ignored` | offline only |
| `dispute:not_donor` | Only codes that gave to the campaign by the payout's block can dispute | Outsiders holding payouts with free memos | `tests/test_disputes.py::test_non_donor_dispute_is_ignored` | offline only |
| `dispute:duplicate` | One code disputes one payout once | Adding the same weight twice | `tests/test_disputes.py::test_double_dispute_counts_once` | offline only |
| `dispute:late` | A dispute after the payout's window is ignored | Reopening a payout long after it settled | `tests/test_disputes.py::test_late_dispute_is_ignored` | offline only |
| `dispute:no_payout` | A dispute before any counted payout disputes nothing | Pre-emptive holds | `tests/test_disputes.py::test_late_dispute_is_ignored` | offline only |
| `dispute:not_committee` | Only committee codes can resolve | Anyone lifting a hold | `tests/test_disputes.py::test_resolution_by_a_non_committee_code_is_ignored` | offline only |
| `dispute:no_open_dispute` | A resolution with no open dispute before it closes nothing | Pre-signing an uphold for a future dispute | `tests/test_disputes.py::test_resolution_before_any_dispute_closes_nothing` | offline only |
| `dispute:unsealed` | A resolution counts only with a verified Mör seal of its reasoning | Lifting a hold with no written, fixed reasoning | `tests/test_disputes.py::test_resolution_without_a_seal_is_flagged` | [LIVE_RUN_3.md](LIVE_RUN_3.md): RESOLVE `ac36c9bd…` is `unsealed: no_evidence` when the audit runs without the seal files |
| `dispute:conflicted` | A conflicted committee member's resolution is flagged | Judging one's own case | `tests/test_disputes.py::test_resolution_by_a_conflicted_committee_member_is_flagged` | offline only |

## Reviewer draw (`review_draw`)

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `review:not_drawn` | Only reviewers drawn from a future block hash may give an opinion | A friendly reviewer picking the proposal | `tests/test_review_draw.py::test_attack_reviewer_not_drawn_is_flagged` | offline only |
| `review:conflicted` | A conflicted code or the recipient is never drawn, and its opinion is flagged | Reviewing one's own proposal | `tests/test_review_draw.py::test_attack_conflicted_reviewer_acting_is_flagged` | offline only |
| `review:before_draw` | An opinion at or before the draw block is flagged | Acting before the reviewers are known | `tests/test_review_draw.py::test_opinion_before_the_draw_block_is_flagged` | offline only |
| `review:not_pinned` | An unpinned proposal has no draw | Drawing on a text that can still change | `tests/test_review_draw.py::test_unpinned_proposal_has_no_draw` | offline only |
| `review:late` | An opinion after the deadline is flagged | Reviewing once the result is known | `tests/test_review_draw.py::test_opinion_after_the_deadline_is_late` | offline only |
| `review:unsealed` | Under `review_commit_reveal`, an open opinion does not count | Reviewers copying the first published opinion | `tests/test_commit_reveal.py::test_open_opinion_does_not_count_under_commit_reveal` | offline only |
| `review:commit_late` | A commitment after the commit phase is flagged | Committing after seeing the others' reveals | `tests/test_commit_reveal.py::test_commit_after_the_window_and_reveal_without_commit` | offline only |
| `review:reveal_early` | A reveal before the commit phase ends is flagged | Showing an opinion while others can still commit | `tests/test_commit_reveal.py::test_attack_reveal_before_the_commit_phase_ended` | offline only |
| `review:reveal_late` | A reveal after its window is flagged | Waiting to see the others first | `tests/test_commit_reveal.py::test_reveal_after_the_window_is_late` | offline only |
| `review:reveal_mismatch` | A reveal must re-hash to the reviewer's commitment | Changing the opinion after committing | `tests/test_commit_reveal.py::test_attack_reveal_mismatch` | offline only |
| `review:reveal_without_commit` | A reveal with no commitment does not count | Skipping the commit phase | `tests/test_commit_reveal.py::test_commit_after_the_window_and_reveal_without_commit` | offline only |

## FROST payout authorization (a fund file's `frost` record)

When a fund file's FROST record covers a campaign, `infra/live.py spend` sends a payout only with a 2-of-3 authorization
of exactly that payout (`core/frost_auth.py`, [FROST.md](FROST.md)); `--force` does not override it, and `python -m core.audit
verify --frost` checks every payout of those campaigns the same way. The on-chain spend is still signed by the fund's one
wallet key: FROST gates the payout in this software, the chain does not enforce it.

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `frost:no_authorization` | No authorization, no payout | One person with the wallet key paying alone | `tests/test_live_run6.py::test_payout_needs_two_of_three_and_refusals_send_nothing` | [LIVE_RUN_6.md](LIVE_RUN_6.md): `spend` of P7 without an authorization, also with `--force`, refused at tip 4764090; nothing sent |
| `frost:below_threshold` | At least 2 of the 3 named treasurers must sign | One treasurer authorizing a payout alone | `tests/test_frost_auth.py::test_one_signer_is_refused_even_if_it_claims_two` | [LIVE_RUN_6.md](LIVE_RUN_6.md): treasurer 1 alone: the signer refused; what one share signs alone (`FROST:352f9a57…`) refused by `spend`; nothing sent |
| `frost:bad_signature` | The signature must verify under the group key re-randomized by the published randomizer | A signature from one share, or a changed signature, passed off as the group's | `tests/test_frost_auth.py::test_one_signer_is_refused_even_if_it_claims_two` | [LIVE_RUN_6.md](LIVE_RUN_6.md): treasurer 1 alone: the signer refused; what one share signs alone (`FROST:352f9a57…`) refused by `spend`; nothing sent |
| `frost:other_spend` | The signed message names network, campaign, proposal, milestone, amount, recipient and the decision digest; all must match the payout | Reusing an authorization for another amount, proposal or recipient | `tests/test_frost_auth.py::test_any_other_spend_is_refused` | [LIVE_RUN_6.md](LIVE_RUN_6.md): P7's authorization `FROST:b46da344…` for 0.0015 refused for 0.0014 and for P8; nothing sent |
| `frost:other_group` | Signed under the group key the fund file publishes | Treasurers swapped for another key group | `tests/test_frost_auth.py::test_other_group_key_and_reuse_are_refused` | offline only |
| `frost:reused` | An authorization pays one payout | Paying the same authorization twice | `tests/test_frost_auth.py::test_other_group_key_and_reuse_are_refused` | [LIVE_RUN_6.md](LIVE_RUN_6.md): `FROST:b46da344…` paid payout `1aca7bf3…` (block 4764092) once; a second spend with it refused |
| `frost:not_approved` | Treasurers sign, and the check passes, only an approved proposal | Paying a rejected or still open proposal | `tests/test_frost_auth.py::test_gate_refuses_a_proposal_that_did_not_pass` | [LIVE_RUN_6.md](LIVE_RUN_6.md): `frost-sign` of P9 (rejected, 1 member for, 3 against) refused |
| `frost:not_final` | ... and only once the result is final (deadline + 10 blocks) | Paying on a result a reorg can still flip | `tests/test_frost_auth.py::test_gate_refuses_a_proposal_that_did_not_pass` | [LIVE_RUN_6.md](LIVE_RUN_6.md): `frost-sign` of P7 at tip 4764073, after its deadline 4764072, before the result was final, refused |
| `frost:unpublished` | The audit fails a payout whose receipt names an authorization the fund did not publish | A made-up `FROST:<id>` in a receipt | `tests/test_live_run6.py::test_payout_needs_two_of_three_and_refusals_send_nothing` | offline only |

## Audit lines (`python -m core.audit verify`)

| Id | Rule | Attack it stops | Test | Live testnet |
|---|---|---|---|---|
| `audit:rows are unique (txid, direction)` | Each chain row is read once | Listing one donation twice so the fund looks bigger | `tests/test_rules_map.py::test_the_same_row_read_twice_fails_the_audit` | offline only |
| `audit:fund raised = campaigns + unassigned` | The fund total equals its parts | A total that does not come from the rows | `tests/test_rules_map.py::test_a_tampered_tally_or_total_fails_the_audit_self_checks` | offline only |
| `audit:balance = raised - spent` | The balance follows from the rows | A balance that hides a spend | `tests/test_rules_map.py::test_a_tampered_tally_or_total_fails_the_audit_self_checks` | offline only |
| `audit:tally = sum of counted votes` | Yes and no weight equal the sum of the counted votes | Weight added to a tally without a vote behind it | `tests/test_rules_map.py::test_a_tampered_tally_or_total_fails_the_audit_self_checks` | offline only |
| `audit:one counted vote per donor code` | No code is counted twice | A counter that counts one donation twice | `tests/test_rules_map.py::test_a_tampered_tally_or_total_fails_the_audit_self_checks` | offline only |
| `audit:spends backed by the vote` | Any flagged payout fails the audit | A payout the rules reject passing as clean | `tests/unit/test_governance.py::test_audit_names_the_flag_of_an_early_spend` | offline only |
| `audit:text pinned on chain` | The published text matches its first anchor (required anchors: present and on time) | A proposal text swapped after the vote | `tests/unit/test_audit.py::test_anchor_for_another_text_always_fails` | offline only |
| `audit:pinned once` | A re-pin with a different text fails; the first pin binds | Re-anchoring a proposal id to move its text or deadline | `tests/test_anchor_first_pin.py::test_first_anchor_wins_and_a_different_repin_is_flagged_and_ignored` | [LIVE_RUN.md](LIVE_RUN.md): re-pin of P1 `4881dd5f61bb…`, block 4762011, FAIL, ignored |
| `audit:quorum applied` | Under a vote rule with abstain, the status follows the quorum | A status that ignores the quorum the rule sets | `tests/test_governance_choices.py::test_quarterly_report_shows_for_against_abstain_and_checks_the_quorum` | offline only |
| `audit:incoming pools are counted, none dropped` | Every incoming pool is counted, an unknown pool name is a warning | Hiding donations that arrive in a pool the reader does not name | `tests/unit/test_pools.py::test_audit_counts_every_pool_never_fails_and_reports_them` | offline only |
