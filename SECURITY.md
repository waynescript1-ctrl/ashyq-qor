# Security

Ashyq Qor runs on **Zcash testnet** and has **not had an external audit**. The internal review
(findings, severity, status, residual risks) is in [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md);
the trust model is in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md); what data is kept where, who sees it
and how to delete it is in [PRIVACY.md](PRIVACY.md).
Every privacy and security claim of the project, the code that enforces it and the test that proves it
are listed in one table: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md#claims-and-proofs).

## Reporting a vulnerability

Please report privately, not in a public issue: open a GitHub security advisory on this repository
("Security" → "Report a vulnerability"), or contact the maintainers listed in the README. Include
steps to reproduce against a local `CHAIN=mock python -m api` instance. We aim to acknowledge within
3 days and to fix or document within 30 days, and we credit reporters who want to be credited.

Please do not test against someone else's deployment, do not send real funds, and do not try to
de-anonymise real donors. Test only on your own local instance (MockChain or regtest).

## Threats, mitigations, tests

| Threat | Mitigation | Test |
|---|---|---|
| Stored XSS / HTML injection through memo text, receipts, campaign and proposal texts (memos are written by anyone who pays and are public) | Every API string is escaped before it reaches `innerHTML`; unknown i18n keys are escaped; strict CSP (`script-src 'self'`, no inline script or style, `frame-ancestors 'none'`); notes are stripped of control / bidi / zero-width characters (`core.memo.display_text`); `unicode-bidi: isolate` on user text | `tests/test_security_web.py` (renders `web/app.js` in Node with hostile API data), `tests/unit/test_security_core.py::test_display_note_is_sanitised_but_memo_raw_is_kept` |
| HTML injection in Telegram messages | `html.escape` on every API string, statuses looked up, ids cast to `int` | `tests/test_security_bot.py::test_hostile_proposal_and_campaign_texts_are_escaped`, `::test_new_proposal_statuses_render` |
| Clickjacking, MIME sniffing, Referer leaks, third-party requests | `X-Frame-Options: DENY`, CSP, `nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, COOP/CORP; Swagger UI and ReDoc (CDN scripts) are off; fonts are local | `tests/test_security_api.py::test_security_headers_everywhere`, `::test_swagger_ui_pulling_cdn_scripts_is_off`, `tests/test_api.py::test_static_page_local_assets_no_cors` |
| Donor codes in URLs (proxy logs, history, Referer) | `POST /api/lookup`, `POST /api/voting`, `POST /api/qr.svg` (QR shown from a `blob:` URL); the page never puts a code or payment link in a URL; GET forms kept only for old clients | `tests/test_security_web.py::test_donor_codes_and_payment_links_stay_out_of_urls`, `tests/test_security_bot.py::test_api_backend_keeps_seeds_and_codes_out_of_the_api_and_urls` |
| Donor code enumeration, probing whether a code was requested | Unknown, unpaid and malformed codes get the same `404 {"detail":"not_found"}`; per-client rate limits (`api/ratelimit.py`) | `tests/test_security_api.py::test_lookup_answers_are_constant_for_missing_pending_and_malformed`, `::test_lookup_is_rate_limited_per_client` |
| Receipts as a code oracle; formulas in downloaded reports | `POST /api/receipt` shares the lookup rate limit and the same `404 not_found`; report files are served only by fixed name (`Literal`), month is a strict `YYYY-MM`; a memo cell starting with `= + - @`, tab or CR is quoted with `'` in `report.csv` | `tests/test_report_api.py`, `tests/unit/test_audit.py::test_report_neutralises_spreadsheet_formulas` |
| Storage / CPU exhaustion (payment requests, PBKDF2 on every vote, tallies per page view, chain spam with junk votes) | Rate limits on request / vote / lookup / voting / QR; 8 KiB body cap; tallies and key levels cached per store version; votes from codes that never donated are rejected without PBKDF2; larger PBKDF2 cache | `tests/test_security_api.py::test_requests_and_votes_are_rate_limited`, `::test_oversized_body_is_refused_before_parsing`, `::test_tally_is_computed_once_per_ledger_change`, `tests/unit/test_security_core.py::test_votes_of_codes_without_donations_skip_the_slow_key_check` |
| JSON type confusion, unknown fields, NaN / 1e8 / `"100"` / `true` amounts, huge ids (500 on SQLite overflow), slug injection, path traversal | Strict pydantic models (`strict=True`, `extra="forbid"`); ids bounded (`1..10^9`) and checked in the store; slugs matched against the memo grammar before any query; Starlette static files; all SQL parameterised | `tests/test_security_api.py::test_request_json_types_are_strict`, `::test_request_rejects_json_tricks`, `::test_out_of_range_ids_are_404_not_500`, `::test_slug_injection`, `::test_static_files_do_not_escape_web_dir` |
| Error messages leaking internals or echoing secrets | Validation errors list field names only (never the submitted value, which may be a vote key); `/api/health` shows the exception type, details go to the server log | `tests/test_security_api.py::test_validation_errors_do_not_echo_secrets`, `::test_health_does_not_leak_internal_errors` |
| Memo parsing ambiguity (Unicode case folding, NUL, non-ASCII separators) making our tally differ from an auditor's | Structural memo fields must be plain ASCII | `tests/unit/test_security_core.py::test_structural_memo_fields_must_be_plain_ascii` |
| Fund edits a proposal after votes | Proposal anchors `AQ1|slug|PROP|P<id>|<sha256>` sent by the fund (outgoing only); flags `not_anchored`, `anchor_mismatch`, `anchored_late`; optional `REQUIRE_ANCHOR=1` | `tests/unit/test_security_core.py::test_tally_reports_anchor_state`, `::test_zecd_self_transfer_is_reported_as_fee_out_row` |
| Tiny minority decides | Per-proposal `quorum_bps` (share of eligible weight), status `no_quorum` | `tests/unit/test_security_core.py::test_quorum_blocks_a_decision_by_a_tiny_minority` |
| Fund gives itself vote weight by paying itself | Self-transfers are never "in" rows | `tests/test_chain_zecd.py::test_self_transfer_is_never_a_donation_but_its_fee_is_spent` |
| Result read before reorg depth | `finalized` once tip ≥ deadline + 10 | `tests/unit/test_security_core.py::test_finalized_only_after_reorg_margin` |
| Main-net QR on a testnet page (or the reverse) | Campaign addresses checked against `ZCASH_NETWORK` when loading the fund file and on every request | `tests/unit/test_security_core.py::test_payment_request_refuses_address_of_another_network`, `::test_fund_file_rejects_bad_slug_and_wrong_network` |
| ZIP-321 parameter injection via label / message | Values percent-encoded as `qchar`; amounts are integers, never floats | `tests/unit/test_security_core.py::test_label_and_message_cannot_inject_uri_parameters`, `::test_payment_uri_amount_rejects_non_integer_and_out_of_range` |
| Bot: forged callback data, flooding, seeds sent onward | Callback data validated (slug grammar, bounded integers); 8 updates / 10 s per chat; the bot derives codes and revealed keys itself and never sends a seed to the API; `/forget` also drops throttle state | `tests/test_security_bot.py` |
| Bot: a donor pastes a seed phrase, spending key, own viewing key or bot token into the chat | `bot/guard.py` runs before every handler (messages and edits): the message is deleted, the dialog state cleared, a kk/ru/en warning sent; the text is never stored and logs name only the kind; the fund's published UFVK passes | `tests/test_bot_guard.py` |
| Hostile or broken chain data (forged, replayed, late or double votes, confusable memos, oversized memos, outside anchors, unapproved spends, reorgs) | Memo grammar is ASCII-only and bounded to the 512-byte field; vote key chains; tally and audit from the same rows | `python -m tools redteam` (0 of N accepted), `tests/test_redteam.py` |
| Vulnerable dependencies | Exact pins in `requirements*.txt`; `pip-audit` clean at commit time (older aiohttp / multidict had 40+ advisories) | `pip-audit -r requirements-dev.txt` |
| Secrets in the repository or images | `.gitignore` / `.dockerignore` cover `.env`, keys, seeds, `secrets/`, `wallets/`; history scanned; image runs as non-root, read-only, no new privileges; ports bound to 127.0.0.1 | see "Supply chain" below |

## Supply chain and secrets checks (run before a release)

```bash
pip install pip-audit && pip-audit -r requirements-dev.txt   # expect: No known vulnerabilities found
git log -p --all | grep -nE "uviewtest1|secret-extended-key|zxsk|BEGIN .*PRIVATE KEY|[0-9]{8,10}:[A-Za-z0-9_-]{35}"
#   only infra/fund.ufvk.txt may match (the viewing key is public by design)
docker compose config -q
```

## Operator notes

- Run behind HTTPS (reverse proxy) and set `TRUSTED_PROXIES` to the proxy's address, otherwise all
  visitors share one rate-limit bucket. `X-Forwarded-For` is ignored unless the TCP peer is listed
  there, and then only its rightmost untrusted entry counts (`api/clientip.py`). Add HSTS at the proxy.
- Run the Telegram bot with `PUBLIC_URL` set: it then hands out links to the page, where the vote key
  is made and used in the donor's browser; the bot never sees it (`BOT_VOTE_KEYS=web`).
- `RATE_LIMIT=0` only for private test setups.
- Never publish a viewing key of an account with private history; never put a spending key on the server.
