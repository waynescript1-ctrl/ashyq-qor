# A newcomer's run of the README

19 Dec 2026. A fresh `git clone` into a folder whose path has spaces and Cyrillic letters (`новичок клон`), no venv, then the README's commands copied as written. Two machines: Windows 11 (Git Bash and PowerShell 5.1, Python 3.13.5, Node 20) and Ubuntu 24.04 in WSL (Python 3.12.3, Node 18, no Docker). Times are wall clock on one laptop, the two runs partly overlapping.

## 20 Dec: the README quick start, copied as written

A fresh `git clone` in Ubuntu 24.04 under WSL (Python 3.12.3, Node 18, no Playwright, no `ffmpeg`, no `pyzbar`, Docker only as the Windows stub, `zip321-kit` and `mor` not next to the clone, pip cache warm), then the Ubuntu block of [Quick start](../README.md#quick-start) and the commands after it in one shell.

| Step | Command | Time | Result |
|---|---|---|---|
| Clone | `git clone ...` (from a local path on the Windows drive) | 13.1 s | ok |
| Virtual environment | `python3 -m venv .venv` then `. .venv/bin/activate` | 1.9 s | ok |
| One command | `python -m tools quickstart --no-serve` | 14.2 s | PASS: walkthrough, crosscheck, replay, tests (26 passed) |
| The demo server | `python -m tools quickstart --skip-tests` | 7.3 s to the printed URL | `open http://127.0.0.1:8000 (Ctrl+C to stop)`, `/api/health` 200, stopped with Ctrl+C |
| Club vote | `python -m tools club demo --lang en` | 0.7 s | AUDIT PASS 16/16 |
| Participatory budget | `python -m tools club budget --lang en` | 0.9 s | AUDIT PASS 32/32 |
| Paid report | `python -m tools paidreport demo` | 0.2 s | template report, books printed |
| Crosscheck run 2 | `python -m tools crosscheck ...` | 0.07 s | MATCH 6 of 6 |
| Path of one donation | `python -m tools path` | 0.15 s | PATH PASS: 2 PASS, 1 SKIP (step 1 needs `zip321-kit` next to the clone), 2 separate submissions |
| Recount | `python -m core.audit verify --mock` | 0.6 s | PASS 40/40 |
| Full suite | `python -m pytest -q` | 3 min 34 s | 2163 passed, 18 skipped, 0 failed |

The 18 skip lines: the browser tests (8 lines for 11 tests, one module counts once), `ffmpeg` 1, `pyzbar` 1, the opt-in packaging test 1, the Docker compose test 1 (the WSL stub prints "could not be found" on stdout; the test now reads stdout and stderr and skips), and 6 tests that need `zip321-kit` or `mor` next to the clone. With those in place and the browser extra installed, the README's count is what passes. Nothing was left behind in `git status` but the run's own log files.

Fixed from the 20 Dec newcomer report: `docs/COMPARE_VOTEZ.md` carried a stale test count (three failures; `python -m tools numbers` rewrites it), the Docker compose test failed on the WSL stub, the commands after the quick start ran outside the venv (`python: command not found` or `No module named 'fastapi'`), the README said the quick start "opens" the demo, the opt-in packaging test was counted as passing, and the suite time and skip list were out of date.

## After the fixes

| Step | Command | Windows 11 | Ubuntu 24.04 |
|---|---|---|---|
| Clone | `git clone ...` | 2.6 s, ok | 7.0 s, ok |
| One command | `python -m tools quickstart --no-serve` (`python3` on Ubuntu) | 34 s, PASS: walkthrough, crosscheck, replay, tests | 17 s, PASS |
| Replay of run 2 | `python -m tools snapshot --chain replay` | 1.0 s, `dist/snapshot-live2/index.html` | 0.4 s, same |
| Crosscheck run 2 | `python -m tools crosscheck docs/runs/live-run-2.audit.json docs/runs/live-run-2.wallet-export.json` | 0.3 s, MATCH 6 of 6 | 0.1 s, MATCH 6 of 6 |
| Machine check | `python -m tools doctor` | 2.3 s, 14 PASS, 1 WARN (Docker daemon off) | 0.3 s, 14 PASS, 1 WARN (no Docker) |
| Recount | `python -m core.audit verify --mock` | 1.0 s, PASS 40/40 | 0.6 s, PASS 40/40 |
| Demo | Windows: `python -m tools quickstart`; Ubuntu: `python -m tools demo` | port 8000 was busy: started on 8001, `/api/health` 200 | port 8000 free, `/api/health` 200 |
| Full suite | `python -m pytest -q` | 145 s, 1068 passed, 4 skipped | 81 s, 1067 passed, 5 skipped |

The quickstart's walkthrough on a fresh demo chain: a campaign and proposal from a fund file, its text pinned on chain, a 0.5 ZEC donation, a yes vote with that weight, the deadline and finality passed, a spend naming the proposal (no flags), then the recount against the app: 16/16 checks.

The skipped tests are the browser ones (Playwright is not in `requirements-dev.txt`), the optional `pyzbar` QR decode, and on Ubuntu one more that needs `ffmpeg`.

## What a newcomer hit before the fixes

| Problem | Where | Fix |
|---|---|---|
| `python: command not found` | Ubuntu, README's `python -m venv` | README uses `python3` before the venv; quickstart works with either |
| `. .venv/bin/activate` does not exist | Windows Git Bash | README names `.venv/Scripts/activate` and `Activate.ps1` |
| `pytest -q` printed no "N passed" line | both: `-q` in `addopts` plus `-q` on the command line | `addopts` no longer adds `-q` |
| README said the suite takes about 30 s | both: measured 81 to 145 s | README gives 1.5 to 2.5 min |
| README promised 1074 passed, 1 skipped | a plain install skips six browser tests (seven without `ffmpeg`) | README says what a plain install shows |
| `crypto is not defined`, one test failed | Ubuntu, Node 18 from apt | the test takes WebCrypto from `require("crypto")` on Node 18 |
| Starlette's "install httpx2" warning on every snapshot, audit and test run | both | filtered (the pinned, audited httpx works) |
| Doctor WARN "README placeholders: (... if any)" on a clean clone | both | a commit subject in the generated timeline is no longer read as a slot |
| Cyrillic folder names printed as mojibake | Windows Git Bash | tools write UTF-8 there |
| Five separate steps to see the main feature, demo fails if port 8000 is taken | both | `python -m tools quickstart`: venv, walkthrough, run-2 evidence, quick tests, demo on the first free port |

Not changed: the doctor's Docker warning is correct (Docker is needed only for the live testnet stack and the regtest run).
