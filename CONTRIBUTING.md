# Contributing

Thanks for helping. This page gets you from a fresh clone to a green test run and explains the few
rules that keep the project honest and easy to use.

## Five minutes to a running demo

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m tools demo                                # http://127.0.0.1:8000, demo chain, payments complete by themselves
pytest                                              # offline, about 30 s
```

`python -m tools doctor` says what is missing on your machine. Node.js is optional (page-rendering
security tests are skipped without it); Docker is only needed for the testnet stack and the regtest run.

## Where things are

| Folder | What lives there |
|---|---|
| `core/` | The protocol, with no web or bot code: memo formats (`memo.py`), ZIP-321 links (`zip321.py`, `requests.py`), vote keys (`votekey.py`), the tally (`governance.py`), matching payments to requests (`reconcile.py`), the SQLite ledger and sync (`store.py`, `sync.py`), chain sources (`chain_mock.py` for the demo, `chain_zecd.py` for a watch-only zecd), the independent audit (`audit.py`, `auditor.py`) |
| `api/` | FastAPI app (`main.py`), its settings and polling loop (`backend.py`), rate limits, client IP rules. `python -m api` runs it |
| `web/` | The public page: plain HTML, CSS and JavaScript, no build step. `i18n.js` has every string in kk, ru and en; `votekey.js` mirrors `core/votekey.py`; `shots/` holds screenshots |
| `bot/` | Telegram bot (aiogram): `handlers.py` (flows and buttons), `texts.py` (every message in kk, ru, en), `guard.py` (deletes pasted secrets), `reminders.py`. `python -m bot --dry-run` runs it in the console |
| `tools/` | One-command helpers: `python -m tools <doctor, demo, check, pipeline, i18n, a11y, numbers, docs, promises, explain, shots, redteam, bench, poster, secrets, timeline, submitcheck>` (each has a `make` twin) |
| `infra/` | Testnet and regtest stacks: Docker files, the fund's public viewing key and birthday, `fund.json` (campaigns and proposals), `live.py` (propose, vote, spend, audit on a real chain) |
| `tests/` | `unit/` for `core`, top-level files for the API, bot, page and tools, `e2e/` for whole scenarios |
| `docs/` | Everything long: architecture, threat model, security review, claim-by-claim checks, the generated `numbers.json` and pipeline report. [docs/README.md](docs/README.md) is the index |

## Good first contributions

- A string in `web/i18n.js` or `bot/texts.py` that reads like a translation. Fix it in kk first.
- A new adversarial chain row for `python -m tools redteam` (see `tools/redteam.py`): the app must reject it and still agree with the audit.
- A wallet or explorer that does not read our memos: add it to [docs/ECOSYSTEM_FINDINGS.md](docs/ECOSYSTEM_FINDINGS.md) with evidence.

## Checks before you push

```bash
python -m tools check       # doctor, i18n, a11y, secret scan, independent audit, red team, tests: one PASS/FAIL
python -m tools pipeline    # all of that plus coverage, bench, history scan, pip-audit, screenshots; docs/pipeline/REPORT.html
python -m tools numbers     # regenerate every number the README states (a test fails when one drifts)
python -m tools docs        # every command, path, link and anchor in the docs exists
python -m tools promises    # no overclaims in docs, page and bot texts
```

Screenshots need `pip install playwright && python -m playwright install chromium`; without them
the pipeline reports SKIP and says why.

## Conventions

- **Plain words first.** The page and the bot talk to people who have never used crypto. Say "audit
  key", "start block", "note" and "vote key" in the interface, and put the technical name
  (viewing key, UFVK, birthday height, memo) behind a "What is this?" toggle or in a "For
  specialists" section. Every empty state suggests an action; every error says what happened and
  what to do next.
- **Three languages, every time.** A new string goes into `web/i18n.js` (one line per key, the same
  `{placeholders}` in kk, ru and en) or `bot/texts.py`. Kazakh is the default language: write it as
  a person would say it, short and simple, not word for word from Russian. `python -m tools i18n`
  checks keys, placeholders and tags.
- **The page is strict.** No inline `style` attributes or scripts (the Content Security Policy forbids
  them; widths are set through the CSSOM, see `applyWidths`). Every value from the API goes through
  `esc()`. Donor codes and keys travel in request bodies, never in URLs. Controls are at least 44 px
  and text at least 13.5 px; `python -m tools a11y` checks contrast, labels and focus.
- **Numbers come from the chain.** Totals, tallies and reports are pure functions of chain rows, so
  the independent audit can recompute them. Do not add a number the audit cannot check.
- **README numbers are generated.** Values between `<!--n:key-->` markers are written by
  `python -m tools numbers`; do not edit them by hand.
- **Tests with the change.** A fix comes with a test that fails without it. Keep the suite offline
  and fast.
- **Commits.** One logical change per commit, a short summary line, a blank line, then what changed
  and why.

## Reporting security problems

Please do not open a public issue; see [SECURITY.md](SECURITY.md).
