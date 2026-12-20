# Same commands without make (Windows):  python -m tools <quickstart|doctor|demo|verify|verify-all|bench|redteam|docs|promises|i18n|a11y|secrets|shots|check|pipeline|timeline|submitcheck>
PY ?= $(shell command -v python3 >/dev/null 2>&1 && echo python3 || echo python)
UFVK ?= infra/fund.ufvk.txt
BIRTHDAY ?= $(shell cat infra/fund.birthday.txt 2>/dev/null)

.PHONY: help quickstart install doctor demo verify verify-all verify-testnet report bench redteam numbers docs promises i18n a11y secrets shots test check pipeline timeline submitcheck regtest up

help:            ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

quickstart:      ## from a fresh clone: .venv, the main feature end to end, quick tests, demo on a free port
	$(PY) -m tools quickstart

install:         ## pinned dependencies (app, bot, tests)
	$(PY) -m pip install -r requirements-dev.txt

doctor:          ## is this machine ready: Python, deps, Docker, zecd, port, keys, secrets
	$(PY) -m tools doctor

demo:            ## offline demo with seeded DEMO DATA on http://127.0.0.1:8000
	$(PY) -m tools demo

verify:          ## independent audit: recompute totals and tally from chain rows, PASS/FAIL against the app
	$(PY) -m core.audit verify --mock

verify-all:      ## claimed txids on chain, club ccf and live run 6 audits, path, buyer-guard record, separate recount: one PASS/FAIL
	$(PY) -m tools verify-all $(ARGS)

verify-testnet:  ## the same from nothing but the public UFVK + birthday (throwaway zecd in Docker); API=http://127.0.0.1:8000 to compare
	$(PY) -m core.audit verify --ufvk $(UFVK) --birthday $(BIRTHDAY) $(if $(API),--api $(API))

report:          ## report.csv + report.json + SHA256SUMS into reports/ (demo chain; add ARGS="--zecd")
	$(PY) -m core.audit report $(or $(ARGS),--mock) --out reports

bench:           ## sync speed, tally of 10,000 vote memos, page weight
	$(PY) -m tools bench

redteam:         ## adversarial chain rows through sync, tally and audit: "0 of N attacks accepted"
	$(PY) -m tools redteam

numbers:         ## regenerate every number the README states (docs/numbers.json); NUMBERS_ARGS=--check to only compare
	$(PY) -m tools numbers $(NUMBERS_ARGS)

docs:            ## every command, path, link and anchor in the docs exists; numbers match
	$(PY) -m tools docs

promises:        ## no overclaims ("fully anonymous", "guaranteed", ...) in docs, page and bot texts
	$(PY) -m tools promises

i18n:            ## kk / ru / en completeness of the page and the bot
	$(PY) -m tools i18n

a11y:            ## contrast, labels, alt text, skip link, zoom (static checks)
	$(PY) -m tools a11y

secrets:         ## secret scan of git-tracked files and of every commit
	$(PY) -m tools secrets --history

shots:           ## screenshots of the key pages at 1440 and 390 px (needs Playwright)
	$(PY) -m tools shots

test:            ## offline test suite
	$(PY) -m pytest -q

check:           ## everything above that runs offline, in one go
	$(PY) -m tools check

timeline:        ## README "built before / during the event" from git history
	$(PY) -m tools timeline

submitcheck:     ## pre-submission gate: clean pushed main, full hash, README template, links, video, secrets, tests; ARGS="--video demo.mp4"
	$(PY) -m tools submitcheck $(ARGS)

pipeline:        ## full pipeline, one verdict, docs/pipeline/REPORT.md + REPORT.html; ARGS="--venv --skip-bench"
	$(PY) -m tools pipeline $(ARGS)

regtest:         ## private regtest chain in Docker, real zecd wallets, ~3 min
	$(PY) infra/regtest/run_regtest.py

up:              ## live testnet stack: watch-only zecd + app
	docker compose up --build
