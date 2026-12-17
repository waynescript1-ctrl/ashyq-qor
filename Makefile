# Same commands without make (Windows):  python -m tools <doctor|demo|verify|bench|redteam|i18n|a11y|secrets|check>
PY ?= $(shell command -v python3 >/dev/null 2>&1 && echo python3 || echo python)
UFVK ?= infra/fund.ufvk.txt
BIRTHDAY ?= $(shell cat infra/fund.birthday.txt 2>/dev/null)

.PHONY: help install doctor demo verify verify-testnet report bench redteam numbers i18n a11y secrets test check regtest up

help:            ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

install:         ## pinned dependencies (app, bot, tests)
	$(PY) -m pip install -r requirements-dev.txt

doctor:          ## is this machine ready: Python, deps, Docker, zecd, port, keys, secrets
	$(PY) -m tools doctor

demo:            ## offline demo with seeded DEMO DATA on http://127.0.0.1:8000
	$(PY) -m tools demo

verify:          ## independent audit: recompute totals and tally from chain rows, PASS/FAIL against the app
	$(PY) -m core.audit verify --mock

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

i18n:            ## kk / ru / en completeness of the page and the bot
	$(PY) -m tools i18n

a11y:            ## contrast, labels, alt text, skip link, zoom (static checks)
	$(PY) -m tools a11y

secrets:         ## secret scan of git-tracked files
	$(PY) -m tools secrets

test:            ## offline test suite
	$(PY) -m pytest -q

check:           ## everything above that runs offline, in one go
	$(PY) -m tools check

regtest:         ## private regtest chain in Docker, real zecd wallets, ~3 min
	$(PY) infra/regtest/run_regtest.py

up:              ## live testnet stack: watch-only zecd + app
	docker compose up --build
