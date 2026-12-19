# Public demo

A visitor opens a URL, no install. The demo is **read-only** and runs on the Zcash testnet fund's
data or on the offline demo data; it is never connected to a wallet that can spend, to Telegram, or to mainnet.

## Three ways to host it

1. **This PC, for the weekend.** `python -m tools share` starts the demo on 127.0.0.1 and prints the
   tunnel command; `python -m tools share --yes-publish` also runs `cloudflared tunnel --url http://127.0.0.1:8787`
   and the https address appears in its output. Ctrl+C closes the tunnel and the server. The address works only while the PC
   is on. `--chain zecd` shows the watch-only testnet fund instead of the demo data (needs `docker compose up zecd-watch`).
2. **A free container host.** Build the repo's Dockerfile with `PUBLIC_DEMO=1 CHAIN=mock` (see
   `docker-compose.demo.yml`: read-only filesystem, no capabilities, non-root user 10002, health check on `/healthz`).
   Behind the host's proxy set `TRUSTED_PROXIES` to its range, or all visitors share one rate-limit bucket.
3. **Static snapshot, no server.** `python -m tools snapshot` writes `dist/snapshot/`: the real page plus a frozen JSON of the
   books (`snapshot-data.json`: campaigns with ledgers, proposals, the audit report files). Open `index.html` from a file or
   upload the folder to any static host. Routes are hash routes (`#/c/<slug>`), so no rewrite rule is needed.

## Replay of the second live run

`CHAIN=replay` (or `python -m tools share --chain replay`) serves the real run of 19 Dec 2026 from its committed files, with no
wallet, Docker or network: rows from [runs/live-run-2.audit.json](runs/live-run-2.audit.json) (checked against its `rows_sha256`),
campaigns and P1 from [runs/live-run-2.fund.json](runs/live-run-2.fund.json), fund 2's viewing key `infra/fund2.ufvk.txt`,
addresses from [runs/live-run-2.wallet-export.json](runs/live-run-2.wallet-export.json). The page shows the same numbers as
[LIVE_RUN.md](LIVE_RUN.md) (raised 0.0502, spent 0.0302, balance 0.02 ZEC; P1 approved 0.03 / 0.02; 8/8 audit checks), a CipherScan
link per txid, and the banner "Recorded from the public testnet run of 19 Dec 2026 — replay, not live" (kk/ru/en). It is a replay of a
real run, not a live chain: the tip stays at 4761185. It is always the read-only public mode in memory; the donor sandbox gets a
private copy of the run per visitor (its pretend payments have no txid, so no explorer link).
`python -m tools snapshot --chain replay` writes `dist/snapshot-live2/` (about 0.7 MB, opens from `file://`); its `#/verify` page
checks the auditor pack exported from the replay, and the tampered sample changes the first donation by one zat.
Tests: `tests/test_replay.py` (numbers equal the record and the audit snapshot, read-only, banner, no absolute paths in the folder).

## What stays open, and why (`PUBLIC_DEMO=1`)

| Open | Why |
|---|---|
| `GET` the page, `/api/campaigns`, `/api/proposals`, `/api/report*`, `/api/campaigns/<slug>/export`, `/api/meta`, `/api/health`, `/healthz` | public by design: the books anyone can recompute |
| `GET /api/ask`, `/api/campaigns/<slug>/explain` | offline helper, no model, nothing stored |
| `POST /api/lookup`, `/api/voting`, `/api/receipt`, `/api/qr.svg` | reads only; POST keeps a donor code out of URLs. Constant answer for an unknown code |

`POST .../request` and `POST .../vote` (the only routes that write a row) are the sandbox below on the demo data, and answer
403 `demo_read_only` when the demo shows the testnet fund (watch-only) or `DEMO_SANDBOX=0`. Every other method (PUT, DELETE, PATCH, OPTIONS, TRACE) answers 405; the old `GET /api/lookup/<code>` and `/api/voting/<code>`
answer 404; the API schema and docs are off. There is no Telegram code path in the web app, so a request cannot send a message.

## The sandbox: try the donor path (mock chain only)

On the demo data a visitor can create a payment link and a vote link. They are created in a **private, in-memory copy of the demo**
(`api/sandbox.py`), found by a random HttpOnly, SameSite=Lax cookie (`aq_sandbox`, 15 minutes; no cookie: one is made on the first
request). The mock chain "pays" the link after about 3 seconds, so the visitor sees the donor code, QR, waiting, the thank-you with the
donor code and vote key, the donation in "find my donation", and the sandbox view of the audit and report. The page says "your test
donation is visible only to you" next to the form and the result.

- Never written: the real ledger, database, `infra/fund.json`; never touched: zecd, Telegram. Other visitors never see a sandbox row.
- Bounds: 8 links per session, 12 per address hash and hour, 300 per hour overall, 64 live sessions (least recently used leaves
  first), 15 minutes of life, plus the per-address request budget.
- On the testnet fund (`--chain zecd`) the donate flow stays read-only and the page says so; `SANDBOX_URL` (https) may point to a
  mock-chain demo as a "try it" link. `DEMO_SANDBOX=0` turns the sandbox off.
- Tests: `tests/test_sandbox.py` (two sessions, caps, expiry, LRU, hash of the books before and after, no extra mutating route);
  four sandbox attacks in `python -m tools redteam`.

## Hardening list

- One per-address budget (240 per minute) on top of per-endpoint limits (`api/ratelimit.py`, `api/publicdemo.py`); always on in this mode.
- Bodies over 2 KB answer 413; paths over 200 and queries over 1600 characters answer 414.
- No CORS headers ever. CSP `default-src 'none'`, scripts, styles, fonts and images from `'self'` only (no third party), plus HSTS, nosniff,
  no-referrer, frame denial; no `server` header.
- Errors are `{"detail": ...}` only: no stack trace, path or submitted value; `/api/health` hides the last error text.
- The log keeps only a salted hash of an address (random salt per run, never saved) and only for refused requests; access logs are off.
- Container runs as a non-root user; the demo compose file mounts the filesystem read-only.
- Tests: `tests/test_public_demo.py` boots the app in this mode and attacks it (every write route, odd methods, CORS, oversize,
  spoofed `X-Forwarded-For`, forced crash, secret leak, log content); `tests/test_share_snapshot.py` covers the tools.

## Taking it down

`Ctrl+C` in the `share` window (tunnel and server stop together); or close the cloudflared window; on a host, stop the service.
A quick tunnel has no account: once it is closed the address is dead. Delete `dist/snapshot` from a static host the same way you put it there.

## What a visitor will see (honestly)

The real page with a banner "Demo on Zcash testnet: no real money" (kk/ru/en), live books and the audit they can download and recompute
(`python -m core.audit verify` on their own machine). On the demo data they can create a test payment link and vote in their own sandbox (see above); on the testnet fund they cannot:
that part is shown in the recorded walkthrough and in the local `python -m tools demo`. The demo data is labeled, not real; on a PC tunnel the page is down when the PC sleeps.
