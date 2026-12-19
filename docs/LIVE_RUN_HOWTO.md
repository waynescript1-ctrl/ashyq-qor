# Repeat the live testnet run (two phases)

The run is resumable: state (donor vote-key seeds, txids, heights) lives in the git-ignored folder infra/secrets (file live2-testnet.json). Never commit or paste it.

## Prerequisites

- Docker and the three zecd testnet wallets (fund, donor, watch-only) running and synced: `docker compose -f infra/docker-compose.yml up -d`, then `python infra/live.py status`.
- An infra/.env file (made by `infra/setup_wallets.py`) or `ZECD_RPC_PASSWORD` set. The watch wallet must hold no spending key.
- About 0.06 TAZ on the donor wallet. If it is short, phase 1 makes one claim at faucet.testnet.valargroup.dev (0.125 TAZ; the faucet allows one claim per address and per IP every 24 h). You can also fund the donor wallet by hand (`--no-faucet`). The fauzec.com faucet, used on 2026-12-16, paid out on a fork, so it is not used.
- Rehearsal with no network: `python infra/live.py run --dry-run`.

## Before you start: preflight

    python -m tools preflight

Read-only (no transaction, no faucet claim, no secret printed). It checks the secret files by name, the light server testnet.zec.rocks:443 and the tip, the faucet's `GET /api/status`, donor and fund balances against what the run needs, which proposals infra/fund.json holds (anchored or final), the time the finality height (deadline + 10 blocks) is expected, and the git state. It ends with `Next command:`. If P1 is already in fund.json but not anchored, the refusal message and the preflight both name the exact command (`--replace`, or the next free draft).

Fresh fund (run 2): add `--wallet-set run2` to `live.py` and `tools preflight`; see [LIVE_RUN_2_PLAN.md](LIVE_RUN_2_PLAN.md).

## Phase 1: fund, donate, anchor, vote

    python infra/live.py run --phase 1

It uses a working copy of the fund file, live2-testnet.fund.json in that folder; `infra/fund.json` is only read. It ends with "PHASE 1 DONE" and the exact height from which the spend is allowed (deadline + 10 blocks). Expect about 30 to 60 minutes of waiting for new coins to become spendable, then a voting window of 2 hours (about 300 blocks at ~23 s).

## Phase 2: spend, sync, audit, record

    python infra/live.py run --phase 2 --wait

Without `--wait` it prints the blocks and minutes left and exits with code 3. Once the height is reached it checks that every phase 1 transaction is still mined, spends with a memo receipt, waits for the watch wallet to sync, audits from the viewing key and runs `python -m tools verify --zecd`. Only on AUDIT PASS with zero flagged spends it writes `docs/LIVE_RUN.md` and the README block.

Then: `python -m tools promises`, `python -m tools docs`, `python -m tools numbers --check`, `python -m tools secrets`, `python -m pytest -q`, and commit `docs/` and `README.md`.

## Timing

Phase 1 itself takes about an hour (coins mature in ~10 blocks). Voting closes 2 hours (~300 blocks) after the anchor and the spend opens 10 blocks later, about 2 h 05 min after the anchor. Phase 2 then takes a few minutes.

## If something fails

- Faucet not ready, limit reached (429 says when to retry) or coins never arrive: send TAZ to the donor address printed, run phase 1 again; it skips what is done.
- "insufficient balance": wait about 10 blocks for change to mature, or add coins; run again.
- "reorg or lost transaction": nothing was spent; delete the state file and start a new run.
- Exit 3 in phase 2: the height is not reached; run again later.
- AUDIT FAIL: read the output; nothing is written. The spend stays recorded in the state; fix the cause and run phase 2 again.
