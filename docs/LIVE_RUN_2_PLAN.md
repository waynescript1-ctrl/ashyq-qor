# Live run 2: a clean run on a fresh fund

## What it is
The second live testnet run, made under the finality rule: the fund pays only after deadline + 10
blocks. It uses a new fund wallet (`fund2`) and a new watch-only wallet (`watch2`, built from the new
public viewing key `infra/fund2.ufvk.txt`). The donor wallet is the same as before.

## Why a fresh fund
A viewing key shows the whole history of its wallet. The old fund's key (`infra/fund.ufvk.txt`) holds
[run 1](LIVE_RUN_1.md): its spend `93ab1049…` was mined 3 blocks after the deadline, before finality, and a second
spend `eb1b36b1…` came from an aborted attempt that reused proposal id P1. The audit flags both
(`not_approved` / `before_finality`) for good, so "zero flagged spends" can never be reached on that
key. Nothing is deleted or rewritten: run 1 stays documented as a finding (the rule was added because
of it), and the old wallets stay as they are. The fresh fund starts empty, so P1 is free again.

## Files and ports
- `infra/fund2.json`: same campaigns and drafts as `infra/fund.json`, no proposals.
- `infra/fund2.ufvk.txt`, `infra/fund2.birthday.txt`: public. The seed is in the gitignored folder infra/secrets (`fund2.init.txt`).
- Run state: `live3-testnet.json` in that folder. Ports: fund2 18262, watch2 18272, donor 18242 (unchanged).

## Commands
    python infra/wsl_wallets.py --set run2 init     # once: new seed, UFVK, watch2 paired
    python infra/wsl_wallets.py --set run2 up
    python -m tools preflight --wallet-set run2
    python infra/live.py --wallet-set run2 run --phase 1
    python infra/live.py --wallet-set run2 run --phase 2 --wait

The local app must read the new fund: `CHAIN=zecd ZECD_URL=http://127.0.0.1:18272/ FUND_FILE=infra/fund2.json`
(plus `ZECD_RPC_PASSWORD` from the infra/.env file), then start the API as in the README.
Phase 2 writes `docs/LIVE_RUN.md` only on AUDIT PASS with zero flagged spends.
