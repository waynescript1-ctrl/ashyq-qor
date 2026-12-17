# Pipeline report

**PASS**: 11 passed, 0 failed, 2 skipped in 88 s.

- Command: `python -m tools pipeline`
- Started: 2026-12-17T06:56:30+00:00 (UTC), commit 5d0930b (with local changes)
- Machine: Windows 11, Python 3.13.5
- HTML version: [REPORT.html](REPORT.html)

| # | Stage | Result | Time | Key numbers | Artifacts |
|---|---|---|---|---|---|
| 1 | Fresh virtual environment (`venv`) | **SKIP** | 0.0 s | uses the current interpreter; --venv builds a fresh .venv-pipeline first |  |
| 2 | Doctor (`doctor`) | **PASS** | 1.6 s | 13 pass, 2 warn, 0 fail; checks 16, warnings 2 | [doctor.txt](logs/doctor.txt) |
| 3 | Tests and coverage (`tests`) | **PASS** | 45.9 s | 617 passed, 1 skipped, 110 warnings; line coverage 85% (core, api, bot, tools); passed 617, skipped 1, coverage 85% | [tests.txt](logs/tests.txt) |
| 4 | Red team (`redteam`) | **PASS** | 1.3 s | 0 of 37 attacks accepted; attacks 37, accepted 0 | [redteam.txt](logs/redteam.txt) |
| 5 | Independent audit, demo chain (`audit-demo`) | **PASS** | 1.0 s | demo chain vs the app: PASS 39/39 checks; checks 39, passed 39 | [audit-demo.txt](logs/audit-demo.txt) |
| 6 | Independent audit, testnet (read-only) (`audit-testnet`) | **SKIP** | 0.1 s | no watch-only zecd answers (ZecdError: ZECD_RPC_PASSWORD is not set (env or infra/.env)); set ZECD_URL and ZECD_RPC_PASSWORD |  |
| 7 | Benchmark (`bench`) | **PASS** | 2.7 s | 2,000 rows synced in 0.03 s, 1,000 votes tallied in 0.69 s cold (quick sizes; --full-bench for the README sizes); rows 2,000, sync_s 0.03, rows_per_s 78,118, audit_s 0.03, votes 1,000, tally_cold_s 0.69, tally_warm_s 0.10, page_kb 460, third_party 0 | [bench.txt](logs/bench.txt) |
| 8 | kk / ru / en (`i18n`) | **PASS** | 0.1 s | 14 passed, 0 warnings, 0 failed; passed 14, failed 0 | [i18n.txt](logs/i18n.txt) |
| 9 | Accessibility (`a11y`) | **PASS** | 0.1 s | 26 passed, 0 warnings, 0 failed; passed 26, failed 0 | [a11y.txt](logs/a11y.txt) |
| 10 | Secret scan, tree and history (`secrets`) | **PASS** | 0.7 s | 5 passed, 0 warnings, 0 failed; working tree and 36 commits; gitleaks not on PATH (CI runs it); passed 5, failed 0, commits 36 | [secrets.txt](logs/secrets.txt) |
| 11 | Dependency vulnerabilities (`pip-audit`) | **PASS** | 20.4 s | no known vulnerabilities in requirements-dev.txt; vulnerabilities 0 | [pip-audit.txt](logs/pip-audit.txt) |
| 12 | Screenshots 1440 / 390 (`screenshots`) | **PASS** | 7.2 s | 10 screenshots (1440 and 390 px); files 10 | [screenshots.txt](logs/screenshots.txt) [desktop-audit.png](shots/desktop-audit.png) [desktop-campaign.png](shots/desktop-campaign.png) [desktop-list.png](shots/desktop-list.png) +7 |
| 13 | README numbers (`numbers`) | **PASS** | 7.0 s | every README number matches the repository; drifted 0 | [numbers.txt](logs/numbers.txt) |

## Screenshots

- [desktop-audit.png](shots/desktop-audit.png)
- [desktop-campaign.png](shots/desktop-campaign.png)
- [desktop-list.png](shots/desktop-list.png)
- [desktop-timeline.png](shots/desktop-timeline.png)
- [desktop-vote-link.png](shots/desktop-vote-link.png)
- [mobile-audit.png](shots/mobile-audit.png)
- [mobile-campaign.png](shots/mobile-campaign.png)
- [mobile-list.png](shots/mobile-list.png)
- [mobile-timeline.png](shots/mobile-timeline.png)
- [mobile-vote-link.png](shots/mobile-vote-link.png)

Each stage's full output is in `logs/`. SKIP never fails the run; every SKIP says why.
