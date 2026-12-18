# Security review (internal), December 2026

Scope: this repository at the commit that adds this file: `core/`, `api/`, `web/`, `bot/`, Docker
files, dependencies and git history. Method: code reading, a failing test for every finding before
the fix, and attacks against a local `CHAIN=mock python -m api` instance only (headers, oversized and
chunked bodies, path traversal, type confusion, lookup flooding, CORS, HTTP methods) plus the page
rendered in headless Chrome under the new CSP (no violations). No external system was tested.

This is a self-review, not an independent audit. Testnet only.

## Summary

| Severity | Count | Fixed | Mitigated / documented |
|---|---|---|---|
| Critical | 0 | – | – |
| High | 0 | – | – |
| Medium | 10 | 10 | – |
| Low | 13 | 13 | – |
| Info (checked, not vulnerable) | 5 | – | – |

## Findings

| ID | Severity | Area | Finding | Status | Test |
|---|---|---|---|---|---|
| F-01 | Medium | web/API | No security headers: no CSP, framing allowed, no `nosniff`, Referer sent. Any future escaping slip in a page that renders public memos would be exploitable. Swagger UI/ReDoc pulled scripts from a CDN. | Fixed: strict CSP without inline script/style (`style=""` removed from markup, widths set via CSSOM), DENY framing, `no-referrer`, Permissions-Policy, COOP/CORP, `no-store` on `/api`; docs UIs off | `test_security_api.py::test_security_headers_everywhere` |
| F-02 | Low | API | Lax JSON: `"100000000"`, `1e8`, `true`, NaN accepted as amounts by type coercion; unknown fields ignored; no body size limit. | Fixed: strict pydantic models, `extra="forbid"`, 8 KiB body cap (413; a streamed body over the cap is cut off with 400) | `::test_request_json_types_are_strict`, `::test_request_rejects_json_tricks`, `::test_oversized_body_is_refused_before_parsing` |
| F-03 | Medium | API privacy | `/api/lookup` answered `pending` for a requested but unpaid code and `missing` otherwise (an oracle for off-chain request metadata), with no rate limit. | Fixed: one constant `404 not_found`; per-client token buckets | `::test_lookup_answers_are_constant_for_missing_pending_and_malformed`, `::test_lookup_is_rate_limited_per_client` |
| F-04 | Medium | privacy | Donor codes in URLs: `GET /api/lookup/<code>`, `/api/voting/<code>`, and `/api/qr.svg?data=zcash:...memo=...` (the memo holds the code) end up in proxy logs and history. | Fixed: POST endpoints with JSON bodies; the page loads QR codes as `blob:` URLs; GET kept for old clients only | `test_security_web.py::test_donor_codes_and_payment_links_stay_out_of_urls` |
| F-05 | Low | API | `GET /api/proposals/<huge>` → `OverflowError` → HTTP 500. | Fixed: ids bounded in routes and in `Store.get_proposal` | `::test_out_of_range_ids_are_404_not_500` |
| F-06 | Low | API | `/api/health` showed raw exception text (RPC URL, host, port); 422 bodies echoed submitted values (vote keys, seeds). | Fixed: health shows the exception type only; validation errors list field names only | `::test_health_does_not_leak_internal_errors`, `::test_validation_errors_do_not_echo_secrets` |
| F-07 | Medium | DoS | Each vote request runs PBKDF2 (100k); every page view recomputed all tallies, verifying every vote on chain; junk vote memos (anyone can send them) each forced a PBKDF2 run; payment requests insert rows without limit. | Fixed: rate limits (request, vote, lookup, voting, QR); tallies/weights/key levels cached per store version; votes from codes without any confirmed donation are rejected without PBKDF2; PBKDF2 cache 4096 → 65536 | `::test_requests_and_votes_are_rate_limited`, `::test_tally_is_computed_once_per_ledger_change`, `test_security_core.py::test_votes_of_codes_without_donations_skip_the_slow_key_check` |
| F-08 | Low | governance | Memo parser applied Unicode case folding to structural fields (`K` Kelvin sign → `k`, `ı` → `I` → `1`, ` ` stripped), so our ledger could differ from an auditor's byte-exact parser ("anyone can recompute"). | Fixed: structural fields must be ASCII | `test_security_core.py::test_structural_memo_fields_must_be_plain_ascii` |
| F-09 | Low | web | Memo text with bidi overrides, zero-width and control characters was shown as is (spoofs the order of text in the ledger). | Fixed: `note` sanitised (`display_text`), `memo_raw` kept exact; `unicode-bidi: isolate` | `::test_display_note_is_sanitised_but_memo_raw_is_kept` |
| F-10 | Medium | governance | Proposals lived only in `fund.json`: the fund could change a text after votes, nothing on chain pinned it. | Fixed: anchor memo `AQ1\|slug\|PROP\|P<id>\|<sha256>` sent by the fund (only outgoing rows count: only the spending key can send); tally reports the anchor and flags `not_anchored`, `anchor_mismatch`, `anchored_late`; `REQUIRE_ANCHOR=1` blocks approval without a valid anchor; each tally returns the exact `anchor_memo` to send | `::test_anchor_memo_roundtrip`, `::test_tally_reports_anchor_state` |
| F-11 | Low | chain adapter | The zecd adapter dropped self-transfers entirely: anchors would be invisible and their fee missing from `spent_zat` (published balance ≠ wallet balance). | Fixed: a pure self-transfer is one `out` row of the fee with its memo; still never an `in` row | `::test_zecd_self_transfer_is_reported_as_fee_out_row`, `test_chain_zecd.py::test_self_transfer_is_never_a_donation_but_its_fee_is_spent` |
| F-12 | Medium | governance | No quorum: one donor with 0.0001 ZEC weight could approve a spend if nobody else voted. | Fixed: per-proposal `quorum_bps` of the weight eligible at the deadline, status `no_quorum`; enters the digest only when set (old digests unchanged) | `::test_quorum_blocks_a_decision_by_a_tiny_minority`, `::test_quorum_is_part_of_the_digest_only_when_set` |
| F-13 | Low | governance | Status flipped to approved/rejected at the deadline block, before a reorg could be ruled out. | Fixed: `finalized` once tip ≥ deadline + 10 | `::test_finalized_only_after_reorg_margin` |
| F-14 | Medium | ZIP-321 | Addresses were not checked against the configured network; `fund.json` fields were not validated (slug grammar, types, ranges). A main-net address on a testnet page would hand out real-money QR codes. | Fixed: `ZCASH_NETWORK` enforced on load and per request; full fund-file validation | `::test_payment_request_refuses_address_of_another_network`, `::test_fund_file_rejects_bad_slug_and_wrong_network` |
| F-16 | Low | web | `shortTx`/`mask` interpolated txids and codes without escaping; unknown i18n keys (built from API statuses) were returned raw; counts were interpolated raw. Exploitable only with a malicious API. | Fixed | `test_security_web.py::test_campaign_page_escapes_hostile_api_strings`, `::test_campaign_list_escapes_hostile_api_strings`, `::test_t_fallback_escapes_unknown_keys` |
| F-17 | Low | bot | Forged callback data (`amt:x`, `amt:slug:abc`) raised exceptions; slugs from callbacks went into API URL paths (`../lookup/<code>`); an unknown proposal status raised `KeyError`. | Fixed: slug and integer validation, statuses looked up safely | `test_security_bot.py::test_forged_callback_data_never_crashes`, `::test_campaign_slug_from_callback_is_validated_before_the_api_call`, `::test_new_proposal_statuses_render` |
| F-18 | Low | bot | No flood control: one chat could drive unbounded API lookups. | Fixed: 8 updates / 10 s per chat, one "slow down" notice; `/forget` drops the throttle state too | `::test_flood_from_one_chat_is_throttled`, `::test_forget_also_drops_throttle_state` |
| F-19 | Medium | privacy | The bot sent the donor's vote key seed to the API to build a vote, and let the API generate seeds for bot requests, so the API server saw seeds. Error messages carried donor codes in URLs. | Fixed: the bot derives the code and the one revealed key itself; the API receives only the donor code and the revealed key; lookups by POST body; errors carry no codes | `::test_api_backend_keeps_seeds_and_codes_out_of_the_api_and_urls`, `::test_backend_errors_do_not_carry_donor_codes` |
| F-20 | Medium | supply chain | Requirements used open ranges; the installed environment had aiohttp 3.13.5 and multidict 6.7.1 with 46 published advisories (pip-audit). | Fixed: exact pins (aiohttp 3.14.5, multidict 7.3.0, aiogram 3.34.0, fastapi 0.168.1, …); `pip-audit -r requirements-dev.txt`: no known vulnerabilities; full suite passes on the pinned set | `pip-audit` |
| F-21 | Low | deployment | `.dockerignore` did not exclude `.env`, keys, seeds, `secrets/`, `wallets/` at all depths; the app container was writable and kept default privileges; uvicorn sent a `server` banner and had no concurrency cap. | Fixed: ignore files extended; app container `read_only`, `cap_drop: ALL`, `no-new-privileges`; `server_header=False`, `limit_concurrency`. Follow-up (17 Dec): every base and service image is pinned by digest (`python:3.12-slim@sha256:…`, `busybox`, zecd, zebra, gitleaks in CI); overrides go through `ZECD_IMAGE` / `ZEBRA_IMAGE` | `docker compose config -q`; `test_image_pins.py` |
| F-26 | Medium | privacy | Follow-up to F-19: the bot still made the vote-key seed, showed it in the Telegram chat (not end-to-end encrypted) and took it back to vote, so the bot process saw every bot donor's seed. | Fixed: with `PUBLIC_URL` set the bot is a relay (`BOT_VOTE_KEYS=web`, the default then): "Donate" and "Vote" are deep links to the page (`#/c/<slug>/donate`, `#/c/<slug>/vote/<pid>`), where the seed is made and used in the browser; old or forged `amt:` / `vote:` buttons lead to the same links and never ask for a key. The old flow stays only when there is no page (console dry run) or with an explicit `BOT_VOTE_KEYS=bot` | `test_bot_web_keys.py` (spies on every seed function and backend call) |
| F-27 | Low | API | Rate-limit identity trusted `X-Forwarded-For` through uvicorn's `forwarded_allow_ips`, `127.0.0.1` by default: any local process (or a proxy that passes the client's header through) could pick a fresh bucket per request. | Fixed: uvicorn proxy headers off; `TRUSTED_PROXIES` is an explicit list of IPs/CIDRs (empty by default, `*` refused at start); from a listed proxy only the rightmost untrusted hop counts, malformed hops fall back to the proxy | `test_client_ip.py` |
| F-28 | Low | governance | Follow-up to F-13, found in the first live testnet run (17 Dec, docs/LIVE_RUN_1.md): `infra/live.py spend` only printed a note when the result was not final, and the tally judged a spend by the proposal's status at the current tip, not by the spend's own height. The run's spend was mined at 4755292, 3 blocks after the deadline 4755289 and before the result was final (4755299), and counted as an approved spend. A spend mined during voting was also unflagged once the proposal was later approved. | Fixed: a spend under an approved proposal mined at or below the deadline is `before_deadline`, at or below deadline + 10 `before_finality` (pending spends judged at tip + 1); flagged spends do not count toward `spent_zat`; `live.py spend` refuses (exit 2) until tip ≥ deadline + 10. The recorded run is not rewritten: recounted today its spend carries `before_finality` | `test_governance.py::test_spend_mined_before_finality_is_flagged_not_counted`, `::test_pending_spend_flagged_until_result_is_final`, `::test_audit_names_the_flag_of_an_early_spend`, `test_live.py::test_spend_refused_until_the_result_is_final` |
| F-15 | Info | ZIP-321 | Label/message cannot inject `&amount=`/`&memo=`; amounts are integer zatoshi, no floats. | Not vulnerable (regression tests added) | `::test_label_and_message_cannot_inject_uri_parameters` |
| F-22 | Info | secrets | Gitleaks-style scan of `git log -p --all` and the tree (bot tokens, spending keys, mnemonics, PEM, cloud tokens, generic secrets). Only hit: `infra/fund.ufvk.txt`, the public viewing key. | Clean | `SECURITY.md` command |
| F-23 | Info | governance | Self-donation weight inflation (fund pays itself with donor memos): the adapter never reports self-transfers as `in`. | Not vulnerable (test added) | `test_chain_zecd.py::test_self_transfer_is_never_a_donation_but_its_fee_is_spent` |
| F-24 | Info | governance | Vote forgery (code alone), replay of a revealed key, double voting, votes after the deadline, unconfirmed or reorged votes, spoofed amounts: the hash-chain and tally rules hold (existing tests in `tests/unit/test_governance.py`). | Not vulnerable | existing suite |
| F-25 | Info | API | SQL injection (all queries parameterised), CORS (no `Access-Control-Allow-Origin`), static path traversal, `TRACE`/`PUT`/`DELETE`, cross-site `text/plain` POST, access logs (off). | Not vulnerable | `test_security_api.py` |

F-21's residual (images pinned by tag) was closed on 17 Dec together with F-26 and F-27.

## Residual risks (honest list)

- **Rate limits are per client address and in memory.** Who the client is now comes only from the
  TCP peer or from a proxy named in `TRUSTED_PROXIES` (F-27, closed). Still open: behind a proxy that
  is not listed, all visitors share one bucket; a botnet can spread lookups or payment requests
  across many addresses; buckets reset on restart. The `requests` table no longer grows without
  end from spam: after each successful sync, requests older than 90 days whose code never reached
  the chain are deleted (`core/requests.py::purge_old_unpaid_requests`). Within those 90 days it
  still grows with every request, and requests whose code was paid are kept for good (each one cost
  the sender a fee). A donor who pays more than 90 days after asking is still counted; /lookup then
  shows `unrequested` instead of `paid`.
- **Vote front-running (G3)** stays: a copied vote mined first in the same block can win once.
- **Chain spam still costs CPU**: junk votes naming a *real* donor's code (codes are public) each
  need one PBKDF2 run, once per distinct key (cached). The attacker pays a fee per transaction.
- **Anchors are flags by default.** Without `REQUIRE_ANCHOR=1` an unanchored proposal can still be
  approved; donors must read the flag. Quorum is opt-in per proposal.
- **The bot and seeds (F-26, closed for deployments with a page).** With `PUBLIC_URL` the bot never
  makes, sees or asks for a vote key. Still open: a bot run without a page, or with
  `BOT_VOTE_KEYS=bot`, works as before (it makes the seed, it appears in the Telegram chat, the bot
  takes it back to vote, deletes the message and stores nothing). Telegram learns that a chat opened
  a link to the fund's page.
- **Timing correlation** between a payment request (web/bot) and a donation of the same amount stays
  possible for the server operator and network observers (T5).
- **Server trust for the page code**: the CSP stops injected script, but a compromised server can
  serve a different `app.js` (and so see seeds typed into the vote form). Since F-26 this also covers
  donors who come from the bot. Use the CLI to recompute.
- **Supply chain pins**: images are pinned by digest and Python packages by exact version, but
  GitHub Actions are pinned by tag (`actions/checkout@v4`), and pins only help if someone re-audits
  them (`python -m tools pipeline` runs pip-audit).
- **Not audited**, testnet only; dependency pins must be re-audited before every release.
