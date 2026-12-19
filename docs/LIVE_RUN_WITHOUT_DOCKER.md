# Live run without Docker Desktop (WSL2)

Use this when Docker Desktop will not start. The three zecd testnet wallets of
`infra/docker-compose.yml` (watch 18252, fund 18232, donor 18242) run as plain processes inside a
WSL2 distro. WSL2 forwards their ports to `127.0.0.1`, so `python infra/live.py` works unchanged.

## Commands (checked on Windows 11, Ubuntu 24.04 WSL2, no sudo needed)

    python infra/wsl_wallets.py install     # official zecrocks/zecd v0.11.0-rc1 release, sha256 checked
    python infra/wsl_wallets.py init        # creates infra/.env if missing
    python infra/wsl_wallets.py up
    python infra/live.py status             # all three wallets: synced, same height as the chain tip

- The binary is the same release as the compose image tag (`0.11.0-rc1`), downloaded from
  github.com/zecrocks/zecd and compared with the published sha256
  `ec47faf897bc0a0319e21d823424e368c3a3a4f1fa345ba6cde7a33cc1c348d9`.
- `init` builds the watch-only wallet from `infra/fund.ufvk.txt` and restores fund and donor from
  the mnemonics in `infra/secrets/{fund,donor}.init.txt` (the same files `setup_wallets.py` writes).
  Mnemonics go to zecd over stdin; they are never printed or copied into WSL files by this script.
- Datadirs are in `~/zecd/data/<name>` inside WSL (not Docker volumes); logs in `~/zecd/data/<name>.log`.
- Stop: `python infra/wsl_wallets.py down` (`status` shows what runs). `--only watch|fund|donor`
  and `--distro NAME` are available.

For the fresh fund of run 2 (`fund2` 18262, `watch2` 18272) add `--set run2` to `init`, `up`, `down` and `status`;
see [LIVE_RUN_2_PLAN.md](LIVE_RUN_2_PLAN.md).

## What was verified (2026-12-19)

- The three wallets start, connect to testnet.zec.rocks, sync to the chain tip (height 4760528,
  progress 1.0) and answer the RPC calls `live.py status` uses (chain info, balances, tx count).
- Fund and donor restored from the mnemonic show the same balances as the watch wallet built from
  the UFVK for the fund (0.04 TAZ), so the restore matches the published fund.
- The live run itself, the faucet and `infra/fund.json` were not touched.

## What does not work or differs

- Wallet state of the old Docker volumes is not reachable while Docker is down; the restore
  rescans from `infra/fund.birthday.txt`, which takes a few minutes.
- `live.py` finds the RPC password in the infra/.env file; the Docker fallback (`docker inspect`) is not used.
- If the distro is shut down (`wsl --shutdown`, reboot) run `up` again.
