# Check each claim yourself

Every claim the README makes, with the code behind it and a command that checks it. All offline unless it says otherwise.

## Where to verify each claim

| Claim | Where in code | Command to verify |
|---|---|---|
| Payment link follows ZIP-321 (address, amount, base64url memo) | `core/zip321.py`, `core/requests.py` | `pytest -k zip321` |
| Memo formats (donation, spend, spend under proposal, vote, anchor) | `core/memo.py` | `pytest tests/unit/test_memo.py tests/unit/test_governance.py -k memo` |
| Donor code derived from a secret vote key; same vector in browser and Python | `core/votekey.py`, `web/votekey.js` | `pytest -k votekey` |
| Tally: weight = confirmed donations before deadline, last vote wins, copied keys ignored | `core/governance.py` | `pytest tests/unit/test_governance.py` |
| Tally recomputable from raw chain rows only | `core/governance.py` | `pytest -k reproducible`; `python -m core.governance --mock proposals.json` |
| Amount comes from the chain; under/overpayment, repeated code, foreign memo, reorg | `core/reconcile.py`, `core/sync.py` | `pytest tests/unit/test_reconcile.py` |
| Ledger is idempotent (same txid twice is stored once) | `core/store.py` | `pytest -k idempot` |
| Server holds no spending key, only a viewing key | `infra/watch/`, `docker-compose.yml` | regtest step "watch-only send refused" |
| API tally and totals match real wallets | `infra/regtest/run_regtest.py` | `python infra/regtest/run_regtest.py` |
| No CDN, no analytics, no access logs; API strings escaped on the page | `web/`, `api/__main__.py` | `pytest -k static_page`; `pytest tests/test_security_web.py` |
| Totals and tally recomputed from chain rows match the app | `core/audit.py` | `python -m core.audit verify --mock` |
| Campaign addresses belong to the published key | `core/audit.py` (`address_checks`), `core/auditor.py` | `python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday 4752783 --api <app>` (fund 1; for fund 2 use `infra/fund2.ufvk.txt` and its birthday from `infra/fund2.birthday.txt`) |
| A campaign's Zcash name (ZNS) points to its published address | `core/zns.py`, `core/audit.py` (`zns_checks`); optional `zns_name` per campaign and `zns_registry_key` in the fund file. Name expired, other address or other registry key: FAIL. Resolver unreachable: WARN, never PASS. No `zns_name`: no line | `python -m core.audit verify --zecd --api <app>` (the line `<slug>: name resolves to the published fund address`) |
| Report files are reproducible, page and CLI give the same SHA-256 | `core/audit.py`, `api/main.py` | `pytest tests/test_report_api.py` |
| kk / ru / en complete in the page and the bot | `web/i18n.js`, `bot/texts.py` | `python -m tools i18n` |
| Contrast 4.5:1, labelled fields, skip link, zoom allowed | `web/style.css`, `web/index.html` | `python -m tools a11y` |
| No secrets in the repository | `tools/secrets_scan.py`, `.gitleaks.toml` | `python -m tools secrets`; gitleaks in CI |

## Recompute the tally without the server

```bash
python -m api &                                                # or run it in another terminal
curl -s http://127.0.0.1:8000/api/proposals -o proposals.json  # the published proposals
python -m core.governance --mock proposals.json
# P1 baspana-almaty [approved] yes 195000000 zat (3) no 15000000 zat (1) spent 90000000 zat
# P2 baspana-almaty [open] yes 75000000 zat (2) no 100000000 zat (1) spent 0 zat
# P3 baspana-almaty [rejected] yes 35000000 zat (1) no 160000000 zat (2) spent 0 zat
```

Plain `python -m api` keeps the demo chain at its starting tip, so this matches its page exactly. With autopay on (`python -m tools demo` or `MOCK_AUTOPAY`) the first sync mines bolat's P2 vote from the mempool, so the page shows P2 yes 110000000 zat from 3 donors, plus any payments you made; `python -m core.audit verify --mock` compares the app and the chain at the same tip. On Windows PowerShell write `curl.exe` (plain `curl` is a different command there) and run the server in a second window instead of `&`. On testnet drop `--mock` and point `ZECD_URL` / `ZECD_RPC_PASSWORD` at your own watch-only zecd built from the published UFVK.

## Independent audit

`core/audit.py`: it reads only chain rows (txid, direction, amount, height, memo), recomputes every total and tally, checks invariants and compares each number with the app.

```bash
python -m core.audit verify --mock                     # demo chain vs an in-process app
python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday 4752783 --api http://127.0.0.1:8000   # fund 1 (run 1); fund 2: infra/fund2.ufvk.txt, birthday 4760773
                                                       # throwaway watch-only zecd from the public key; PASS 13/13 on testnet
python -m core.audit report --mock --month 2026-12 --out reports   # report.csv, report.json, SHA256SUMS
python -m core.audit receipt --mock EM0XNZNH           # what a donor code proves (demo voter "dana")
python -m core.audit export --mock --out snap.json      # rows + campaigns + proposals + the app's answers, one file
python -m core.audit verify --from-export snap.json     # the same audit later, on any machine, with no network
```

On the demo chain `verify --mock` ends with <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->.

The report files are deterministic: the same chain rows and heights give the same bytes, so the SHA-256 printed by the CLI equals the one on the audit page (`tests/test_report_api.py` checks this byte for byte). A memo that starts with `=`, `+`, `-` or `@` is quoted so a spreadsheet never runs it.

## Benchmark

Benchmark (`python -m tools bench`, <!--n:bench_os-->Windows 11<!--/n-->, Python <!--n:bench_python-->3.13<!--/n-->, one laptop core; every number in this README is regenerated by `python -m tools numbers`, and a test fails when one drifts):

| What | Result |
|---|---|
| Sync <!--n:bench_rows-->20,000<!--/n--> chain rows into SQLite | <!--n:bench_sync_s-->0.24<!--/n--> s (<!--n:bench_rows_per_s-->83,000<!--/n--> rows/s); a rescan of the same rows <!--n:bench_rescan_s-->0.21<!--/n--> s, nothing changed |
| Independent audit of <!--n:bench_rows-->20,000<!--/n--> rows | <!--n:bench_audit_s-->0.31<!--/n--> s |
| Tally of <!--n:bench_votes-->10,000<!--/n--> vote memos from <!--n:bench_donors-->250<!--/n--> donors | <!--n:bench_tally_cold_s-->8.5<!--/n--> s cold (PBKDF2 for each new key, ~<!--n:bench_pbkdf2_ms-->31<!--/n--> ms), <!--n:bench_tally_warm_s-->0.9<!--/n--> s warm |
| <!--n:bench_spam_votes-->10,000<!--/n--> spam votes from codes that never donated | <!--n:bench_spam_s-->0.15<!--/n--> s, all rejected as `no_weight` |
| Page weight | <!--n:page_files-->14<!--/n--> files, <!--n:page_kb-->856<!--/n--> KB (<!--n:page_gzip_kb-->382<!--/n--> KB gzip, fonts included), <!--n:page_third_party-->0<!--/n--> third-party requests; campaign JSON <!--n:campaign_json_kb-->22<!--/n--> KB |

## Live check on testnet

Open a campaign, request a payment link, save the vote key, pay the QR from a testnet wallet, wait one or two blocks (about 25 s each), find the donation by its code, vote on the open proposal, and import the published UFVK with its birthday into an independent wallet to compare.
