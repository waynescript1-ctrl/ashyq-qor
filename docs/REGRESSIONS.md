# Regressions: who found what, and which test pins it

Every problem found so far, with the test that fails if it ever comes back. Run them all with
`python -m pytest -q`; `tests/test_regressions.py` fails if a test named here is renamed or
deleted (it collects the suite and compares every id below).

Sources: the security review ([SECURITY_REVIEW.md](SECURITY_REVIEW.md), full details and fixes),
the first live testnet run ([LIVE_RUN.md](LIVE_RUN_1.md), F-28), the red-team harness
(`python -m tools redteam`, one adversarial chain row per attack) and the crash-safety tests.

## Security review and live run

| ID | Found by | What was found | Pinned by (test that fails if it comes back) |
|---|---|---|---|
| F-01 | security review | web/API: No security headers: no CSP, framing allowed, no `nosniff`, Referer sent. | `tests/test_security_api.py::test_security_headers_everywhere` |
| F-02 | security review | API: Lax JSON: `"100000000"`, `1e8`, `true`, NaN accepted as amounts by type coercion; unknown fields ignored; no body size limit. | `tests/test_security_api.py::test_request_json_types_are_strict`<br>`tests/test_security_api.py::test_request_rejects_json_tricks`<br>`tests/test_security_api.py::test_oversized_body_is_refused_before_parsing` |
| F-03 | security review | API privacy: `/api/lookup` answered `pending` for a requested but unpaid code and `missing` otherwise (an oracle for off-chain request metadata), with no rate limit. | `tests/test_security_api.py::test_lookup_answers_are_constant_for_missing_pending_and_malformed`<br>`tests/test_security_api.py::test_lookup_is_rate_limited_per_client` |
| F-04 | security review | privacy: Donor codes in URLs: `GET /api/lookup/<code>`, `/api/voting/<code>`, and `/api/qr.svg?data=zcash:...memo=...` (the memo holds the code) end up in proxy logs and history. | `tests/test_security_web.py::test_donor_codes_and_payment_links_stay_out_of_urls` |
| F-05 | security review | API: `GET /api/proposals/<huge>` → `OverflowError` → HTTP 500. | `tests/test_security_api.py::test_out_of_range_ids_are_404_not_500` |
| F-06 | security review | API: `/api/health` showed raw exception text (RPC URL, host, port); 422 bodies echoed submitted values (vote keys, seeds). | `tests/test_security_api.py::test_health_does_not_leak_internal_errors`<br>`tests/test_security_api.py::test_validation_errors_do_not_echo_secrets` |
| F-07 | security review | DoS: Each vote request runs PBKDF2 (100k); every page view recomputed all tallies, verifying every vote on chain; junk vote memos (anyone can send them) each forced a PBKDF2 run; payment requests insert rows without limit. | `tests/test_security_api.py::test_requests_and_votes_are_rate_limited`<br>`tests/test_security_api.py::test_tally_is_computed_once_per_ledger_change`<br>`tests/unit/test_security_core.py::test_votes_of_codes_without_donations_skip_the_slow_key_check` |
| F-08 | security review | governance: Memo parser applied Unicode case folding to structural fields (`K` Kelvin sign → `k`, `ı` → `I` → `1`, ` ` stripped), so our ledger could differ from an auditor's byte-exact parser ("anyone can recompute"). | `tests/unit/test_security_core.py::test_structural_memo_fields_must_be_plain_ascii` |
| F-09 | security review | web: Memo text with bidi overrides, zero-width and control characters was shown as is (spoofs the order of text in the ledger). | `tests/unit/test_security_core.py::test_display_note_is_sanitised_but_memo_raw_is_kept` |
| F-10 | security review | governance: Proposals lived only in `fund.json`: the fund could change a text after votes, nothing on chain pinned it. | `tests/unit/test_security_core.py::test_anchor_memo_roundtrip`<br>`tests/unit/test_security_core.py::test_tally_reports_anchor_state` |
| F-11 | security review | chain adapter: The zecd adapter dropped self-transfers entirely: anchors would be invisible and their fee missing from `spent_zat` (published balance ≠ wallet balance). | `tests/unit/test_security_core.py::test_zecd_self_transfer_is_reported_as_fee_out_row`<br>`tests/test_chain_zecd.py::test_self_transfer_is_never_a_donation_but_its_fee_is_spent` |
| F-12 | security review | governance: No quorum: one donor with 0.0001 ZEC weight could approve a spend if nobody else voted. | `tests/unit/test_security_core.py::test_quorum_blocks_a_decision_by_a_tiny_minority`<br>`tests/unit/test_security_core.py::test_quorum_is_part_of_the_digest_only_when_set` |
| F-13 | security review | governance: Status flipped to approved/rejected at the deadline block, before a reorg could be ruled out. | `tests/unit/test_security_core.py::test_finalized_only_after_reorg_margin` |
| F-14 | security review | ZIP-321: Addresses were not checked against the configured network; `fund.json` fields were not validated (slug grammar, types, ranges). | `tests/unit/test_security_core.py::test_payment_request_refuses_address_of_another_network`<br>`tests/unit/test_security_core.py::test_fund_file_rejects_bad_slug_and_wrong_network` |
| F-15 | security review | ZIP-321: Label/message cannot inject `&amount=`/`&memo=`; amounts are integer zatoshi, no floats. | `tests/unit/test_security_core.py::test_label_and_message_cannot_inject_uri_parameters` |
| F-16 | security review | web: `shortTx`/`mask` interpolated txids and codes without escaping; unknown i18n keys (built from API statuses) were returned raw; counts were interpolated raw. | `tests/test_security_web.py::test_campaign_page_escapes_hostile_api_strings`<br>`tests/test_security_web.py::test_campaign_list_escapes_hostile_api_strings`<br>`tests/test_security_web.py::test_t_fallback_escapes_unknown_keys` |
| F-17 | security review | bot: Forged callback data (`amt:x`, `amt:slug:abc`) raised exceptions; slugs from callbacks went into API URL paths (`../lookup/<code>`); an unknown proposal status raised `KeyError`. | `tests/test_security_bot.py::test_forged_callback_data_never_crashes`<br>`tests/test_security_bot.py::test_campaign_slug_from_callback_is_validated_before_the_api_call`<br>`tests/test_security_bot.py::test_new_proposal_statuses_render` |
| F-18 | security review | bot: No flood control: one chat could drive unbounded API lookups. | `tests/test_security_bot.py::test_flood_from_one_chat_is_throttled`<br>`tests/test_security_bot.py::test_forget_also_drops_throttle_state` |
| F-19 | security review | privacy: The bot sent the donor's vote key seed to the API to build a vote, and let the API generate seeds for bot requests, so the API server saw seeds. | `tests/test_security_bot.py::test_api_backend_keeps_seeds_and_codes_out_of_the_api_and_urls`<br>`tests/test_security_bot.py::test_backend_errors_do_not_carry_donor_codes` |
| F-20 | security review | supply chain: Requirements used open ranges; the installed environment had aiohttp 3.13.5 and multidict 6.7.1 with 46 published advisories (pip-audit). | `tests/test_regressions.py::test_requirements_are_exact_pins` |
| F-21 | security review | deployment: `.dockerignore` did not exclude `.env`, keys, seeds, `secrets/`, `wallets/` at all depths; the app container was writable and kept default privileges; uvicorn sent a `server` banner and had no concurrency cap. | `tests/test_image_pins.py::test_every_base_and_service_image_is_pinned_by_digest` |
| F-22 | security review | secrets: Gitleaks-style scan of `git log -p --all` and the tree (bot tokens, spending keys, mnemonics, PEM, cloud tokens, generic secrets). | `tests/test_tools.py::test_repository_has_no_secrets` |
| F-23 | security review | governance: Self-donation weight inflation (fund pays itself with donor memos): the adapter never reports self-transfers as `in`. | `tests/test_chain_zecd.py::test_self_transfer_is_never_a_donation_but_its_fee_is_spent` |
| F-24 | security review | governance: Vote forgery (code alone), replay of a revealed key, double voting, votes after the deadline, unconfirmed or reorged votes, spoofed amounts: the hash-chain and tally rules hold (existing tests in `tests/unit/test_governance.py`). | `tests/unit/test_governance.py::test_forged_key_is_rejected`<br>`tests/unit/test_governance.py::test_late_vote_and_weight_only_until_deadline` |
| F-25 | security review | API: SQL injection (all queries parameterised), CORS (no `Access-Control-Allow-Origin`), static path traversal, `TRACE`/`PUT`/`DELETE`, cross-site `text/plain` POST, access logs (off). | `tests/test_security_api.py::test_slug_injection`<br>`tests/test_security_api.py::test_unexpected_methods` |
| F-26 | security review | privacy: Follow-up to F-19: the bot still made the vote-key seed, showed it in the Telegram chat (not end-to-end encrypted) and took it back to vote, so the bot process saw every bot donor's seed. | `tests/test_bot_web_keys.py::test_donate_is_a_deep_link_to_the_page_and_no_seed_is_made`<br>`tests/test_bot_web_keys.py::test_an_old_vote_button_never_asks_for_the_key` |
| F-27 | security review | API: Rate-limit identity trusted `X-Forwarded-For` through uvicorn's `forwarded_allow_ips`, `127.0.0.1` by default: any local process (or a proxy that passes the client's header through) could pick a fresh bucket per request. | `tests/test_client_ip.py::test_a_visitor_cannot_choose_a_bucket_by_sending_the_header`<br>`tests/test_client_ip.py::test_spoofed_header_does_not_reset_the_rate_limit` |
| F-28 | live testnet run | governance: Follow-up to F-13, found in the first live testnet run (17 Dec, docs/LIVE_RUN_1.md): `infra/live.py spend` only printed a note when the result was not final, and the tally judged a spend by the proposal's status at the current tip, not by the spend's own height. | `tests/unit/test_governance.py::test_spend_mined_before_finality_is_flagged_not_counted`<br>`tests/unit/test_governance.py::test_pending_spend_flagged_until_result_is_final`<br>`tests/unit/test_governance.py::test_audit_names_the_flag_of_an_early_spend`<br>`tests/test_live.py::test_spend_refused_until_the_result_is_final` |
| F-29 | docs vs code check | audit: `core.audit verify` failed "P<id> text pinned on chain" for any proposal without an anchor, although anchors are a flag unless `REQUIRE_ANCHOR=1` (CONTRACT.md, SECURITY_REVIEW.md). Now a missing anchor passes with a WARNING and keeps the `not_anchored` flag; it fails with `--require-anchor`; an anchor for another text always fails. | `tests/unit/test_audit.py::test_missing_anchor_is_a_flag_not_a_failure_by_default`<br>`tests/unit/test_audit.py::test_missing_anchor_fails_when_anchors_are_required`<br>`tests/unit/test_audit.py::test_anchor_for_another_text_always_fails` |

## Red-team attacks (each must be rejected)

| ID | Found by | What was found | Pinned by (test that fails if it comes back) |
|---|---|---|---|
| RT-01 | red-team harness (`python -m tools redteam`) | votes: vote with a donor's public code and a made-up key | `tests/test_redteam.py::test_attack_is_rejected[forged_vote_copied_code]` |
| RT-02 | red-team harness (`python -m tools redteam`) | votes: copy a donor's revealed key, flip the choice | `tests/test_redteam.py::test_attack_is_rejected[replayed_key_flipped_choice]` |
| RT-03 | red-team harness (`python -m tools redteam`) | votes: send an exact copy of a counted vote memo again | `tests/test_redteam.py::test_attack_is_rejected[replayed_vote_memo]` |
| RT-04 | red-team harness (`python -m tools redteam`) | votes: reuse an older (lower-level) revealed key of a donor | `tests/test_redteam.py::test_attack_is_rejected[replayed_key_lower_level]` |
| RT-05 | red-team harness (`python -m tools redteam`) | votes: vote key at level 999, past the end of the key chain | `tests/test_redteam.py::test_attack_is_rejected[vote_level_out_of_range]` |
| RT-06 | red-team harness (`python -m tools redteam`) | votes: one donor votes yes twice to count their weight twice | `tests/test_redteam.py::test_attack_is_rejected[double_vote]` |
| RT-07 | red-team harness (`python -m tools redteam`) | votes: vote on a closed proposal with a valid next key | `tests/test_redteam.py::test_attack_is_rejected[vote_after_deadline]` |
| RT-08 | red-team harness (`python -m tools redteam`) | votes: vote backed only by a donation still in the mempool | `tests/test_redteam.py::test_attack_is_rejected[vote_weight_unconfirmed]` |
| RT-09 | red-team harness (`python -m tools redteam`) | votes: vote on the shelter with money given to the school | `tests/test_redteam.py::test_attack_is_rejected[vote_weight_other_campaign]` |
| RT-10 | red-team harness (`python -m tools redteam`) | votes: vote backed by a zero-amount donation | `tests/test_redteam.py::test_attack_is_rejected[vote_dust_donation]` |
| RT-11 | red-team harness (`python -m tools redteam`) | votes: vote from a code that never donated | `tests/test_redteam.py::test_attack_is_rejected[vote_spam_never_donated]` |
| RT-12 | red-team harness (`python -m tools redteam`) | votes: vote on a proposal that does not exist | `tests/test_redteam.py::test_attack_is_rejected[vote_unknown_proposal]` |
| RT-13 | red-team harness (`python -m tools redteam`) | votes: vote memo names another campaign than the proposal's | `tests/test_redteam.py::test_attack_is_rejected[vote_wrong_campaign_slug]` |
| RT-14 | red-team harness (`python -m tools redteam`) | votes: a vote memo on a transaction the fund sent | `tests/test_redteam.py::test_attack_is_rejected[vote_on_outgoing_tx]` |
| RT-15 | red-team harness (`python -m tools redteam`) | payments: pay 0.3 ZEC on a 1 ZEC request | `tests/test_redteam.py::test_attack_is_rejected[underpayment]` |
| RT-16 | red-team harness (`python -m tools redteam`) | payments: pay 5 ZEC on a 1 ZEC request | `tests/test_redteam.py::test_attack_is_rejected[overpayment]` |
| RT-17 | red-team harness (`python -m tools redteam`) | payments: the chain source reports one donation twice | `tests/test_redteam.py::test_attack_is_rejected[duplicate_txid]` |
| RT-18 | red-team harness (`python -m tools redteam`) | payments: donation memo naming a campaign the fund never published | `tests/test_redteam.py::test_attack_is_rejected[foreign_campaign_memo]` |
| RT-19 | red-team harness (`python -m tools redteam`) | payments: a donation memo on a transaction the fund sent | `tests/test_redteam.py::test_attack_is_rejected[donation_memo_on_outgoing]` |
| RT-20 | red-team harness (`python -m tools redteam`) | memos: AQ1 memo with a broken donor code | `tests/test_redteam.py::test_attack_is_rejected[malformed_donor_code]` |
| RT-21 | red-team harness (`python -m tools redteam`) | memos: valid-looking memo longer than the 512-byte memo field | `tests/test_redteam.py::test_attack_is_rejected[oversized_memo]` |
| RT-22 | red-team harness (`python -m tools redteam`) | memos: prefix with a Cyrillic A (АQ1) crediting a donor | `tests/test_redteam.py::test_attack_is_rejected[confusable_prefix]` |
| RT-23 | red-team harness (`python -m tools redteam`) | memos: campaign slug with a Cyrillic a | `tests/test_redteam.py::test_attack_is_rejected[confusable_slug]` |
| RT-24 | red-team harness (`python -m tools redteam`) | memos: donor code with a Kelvin sign instead of K | `tests/test_redteam.py::test_attack_is_rejected[confusable_code_kelvin]` |
| RT-25 | red-team harness (`python -m tools redteam`) | memos: vote memo with a full-width proposal number | `tests/test_redteam.py::test_attack_is_rejected[fullwidth_digits_in_vote]` |
| RT-26 | red-team harness (`python -m tools redteam`) | memos: donor code with a NUL byte inside | `tests/test_redteam.py::test_attack_is_rejected[nul_in_donor_code]` |
| RT-27 | red-team harness (`python -m tools redteam`) | memos: donor code with a zero-width space inside | `tests/test_redteam.py::test_attack_is_rejected[zero_width_in_donor_code]` |
| RT-28 | red-team harness (`python -m tools redteam`) | memos: vote memo with a fifth field after the key | `tests/test_redteam.py::test_attack_is_rejected[vote_memo_extra_field]` |
| RT-29 | red-team harness (`python -m tools redteam`) | memos: memo text with a right-to-left override and zero-width joiners | `tests/test_redteam.py::test_attack_is_rejected[bidi_override_in_text]` |
| RT-30 | red-team harness (`python -m tools redteam`) | memos: memo that a spreadsheet would run as a formula | `tests/test_redteam.py::test_attack_is_rejected[spreadsheet_formula_memo]` |
| RT-31 | red-team harness (`python -m tools redteam`) | proposals: someone sends the fund a PROP anchor for an edited P2 text | `tests/test_redteam.py::test_attack_is_rejected[anchor_from_outsider]` |
| RT-32 | red-team harness (`python -m tools redteam`) | proposals: replay P3's real anchor memo, renumbered as P2, from outside | `tests/test_redteam.py::test_attack_is_rejected[replayed_anchor]` |
| RT-33 | red-team harness (`python -m tools redteam`) | proposals: the fund pays out under a proposal donors rejected | `tests/test_redteam.py::test_attack_is_rejected[spend_rejected_proposal]` |
| RT-34 | red-team harness (`python -m tools redteam`) | proposals: the fund pays out while the vote is still open | `tests/test_redteam.py::test_attack_is_rejected[spend_before_deadline]` |
| RT-35 | red-team harness (`python -m tools redteam`) | proposals: the fund pays more than the approved amount | `tests/test_redteam.py::test_attack_is_rejected[spend_over_amount]` |
| RT-36 | red-team harness (`python -m tools redteam`) | proposals: another campaign's money spent under the shelter's P1 | `tests/test_redteam.py::test_attack_is_rejected[spend_other_campaign]` |
| RT-37 | red-team harness (`python -m tools redteam`) | chain: a donation and the vote it backs vanish in a reorg | `tests/test_redteam.py::test_attack_is_rejected[reorg_rollback]` |
| RT-38 | red-team harness (`python -m tools redteam`) | sandbox: a visitor's test payment link and vote in the public demo sandbox | `tests/test_redteam.py::test_attack_is_rejected[sandbox_leak_to_books]` |
| RT-39 | red-team harness (`python -m tools redteam`) | sandbox: a second visitor, a forged and a copied cookie read the first one's test donation | `tests/test_redteam.py::test_attack_is_rejected[sandbox_cross_session]` |
| RT-40 | red-team harness (`python -m tools redteam`) | sandbox: one address and one session keep creating links until the store fills | `tests/test_redteam.py::test_attack_is_rejected[sandbox_flood]` |
| RT-41 | red-team harness (`python -m tools redteam`) | sandbox: an old cookie is replayed after the session's 15 minutes | `tests/test_redteam.py::test_attack_is_rejected[sandbox_expired_cookie]` |

## Crash safety (a write killed half-way leaves no partial rows)

| ID | Found by | What was found | Pinned by (test that fails if it comes back) |
|---|---|---|---|
| CS-01 | crash-safety tests | sync killed after rows were written but before confirmations and the cursor: rows stayed without a cursor (fixed: one transaction per sync) | `tests/unit/test_crash_safety.py::test_crash_after_rows_written_rolls_back_everything` |
| CS-02 | crash-safety tests | sync killed half-way through a batch of vote rows | `tests/unit/test_crash_safety.py::test_crash_in_the_middle_of_a_vote_batch` |
| CS-03 | crash-safety tests | node failing during a reorg must not un-mine rows on the strength of a failed read | `tests/unit/test_crash_safety.py::test_chain_failure_during_reorg_leaves_rows_mined` |
