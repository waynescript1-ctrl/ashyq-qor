# infra: zecd chain stack

The app reads the chain through a **watch-only** zecd wallet built from the fund's public Unified
Full Viewing Key. It can list every donation and every spend with its memo, and it cannot spend.

| Service | Role | RPC (loopback only) |
|---|---|---|
| `zecd-watch` | watch-only wallet from `fund.ufvk.txt`; the only one the app talks to | 127.0.0.1:18252 |
| `zecd-fund` (profile `wallets`) | fund's spending wallet: publishes the UFVK, sends spends with receipt memos | 127.0.0.1:18232 |
| `zecd-donor` (profile `wallets`) | demo donor wallet | 127.0.0.1:18242 |

zecd refuses more than one spending wallet per daemon, so each wallet is its own container.
All three run zecd in light mode against the public lightwalletd `testnet.zec.rocks:443`; no full
node is needed.

## Start

```bash
cd infra
docker compose up -d                               # watch-only wallet only (what the app needs)
docker compose --profile wallets up -d             # + fund and donor wallets (demo payments)
python smoke.py                                    # health + ledger with parsed memos
```

First time on a new machine (creates `infra/.env`, the wallets, `fund.ufvk.txt`):

```bash
python infra/setup_wallets.py      # mnemonics go to infra/secrets/ (gitignored), never printed
```

`infra/fund.ufvk.txt` is the fund's viewing key. It is public on purpose: anyone can import it
into their own wallet (`zecd init --ufvk ...`, Zingo, YWallet) and audit the fund.
`infra/fund.birthday.txt` is the height to scan from.

## Use from Python

```python
from core.chain_zecd import ZecdChain
chain = ZecdChain.from_env()          # ZECD_URL / ZECD_RPC_PASSWORD, else infra/.env
chain.tip_height()
chain.list_transactions(since_height=4752783)   # -> [LedgerTx], memo_raw = memo text
```

`ZecdChain` implements the `ChainAdapter` protocol (`core/chain.py`), so `core.sync.sync(chain,
store)` works unchanged. Mapping: one LedgerTx per transaction and direction; a donation's amount
is what the fund received; a spend's amount is what left the fund including the fee, so
raised - spent equals the wallet balance. Self-transfers are not reported.

Env: `ZECD_URL` (default `http://127.0.0.1:18252/`), `ZECD_RPC_USER` (`zec`),
`ZECD_RPC_PASSWORD`, `ZECD_SERVER` (compose; default `zecrocks`).

## Smoke and end-to-end checks

```bash
python infra/smoke.py                      # read-only
python infra/smoke.py --donate --spend     # live testnet: needs TAZ in the donor wallet
python infra/regtest/run_regtest.py        # private regtest chain, no faucet needed (~2 min)
pytest -q tests/infra_chain_zecd_test.py   # offline adapter tests
```

`run_regtest.py` runs zebra 8.0.0 in regtest mode with the same zecd build and the same three
wallets, mines Orchard coinbase to the donor, sends a donation with an `AQ1|...` memo and a
fund spend with an `AQ1|...|OUT|...` memo, and checks that the **watch-only** wallet lists both
with their memos and that its balance equals raised - spent and the fund wallet's balance.

## Versions

| Component | Version |
|---|---|
| zecd | 0.11.0-rc1, `ghcr.io/zecrocks/zecd@sha256:37ad8a80db6e68931e172eb828066c8948c06404b081943955b00c9febf17e29` |
| testnet light server | testnet.zec.rocks:443, ECC LightWalletD v0.7.0 |
| zebra (regtest only) | 8.0.0, `zfnd/zebra@sha256:f067b780eb416e7cfd0b0e36f9c84a690e396e6c6a9959431a2f479ef4564571` |

Testnet runs NU8 (activation 4,726,000, branch id `0x42e13092`). zecd 0.10.x builds transactions
NU8 nodes reject, so 0.11.0-rc1 is the minimum.

## Findings

### Works

* Light mode on testnet: `zecd chain-info --testnet --server zecrocks` ->
  `OK: reachable, chain matches, consensus rules understood`, three wallets synced to the tip
  seconds after creation.
* The watch-only wallet reports `private_keys_enabled: false`, refuses sends
  (`-4 Private keys are disabled for this wallet`) and still issues new diversified fund
  addresses, so per-campaign addresses need no spending key.
* `z_listtransactions` returns `memoStr` (text) and `memo` (hex) on both `receive` and `send`
  entries, with `pool` (`ironwood` for payments to Orchard receivers after NU6.3), `feeZat`,
  `blockheight`, `confirmations`, `diversifier_index`. Outgoing memos are readable with the UFVK
  because it contains the outgoing viewing key.
* Regtest end-to-end output:
  ```
  [5] donor -> fund 0.25 ZEC with an AQ1 donation memo
      OK watch-only sees IN  41ec52f759cb9538.. 25000000 zat h=13 memo='AQ1|test|9JX26TN6|hello'
  [6] fund -> donor 0.1 ZEC with an AQ1 OUT receipt memo
      OK watch-only sees OUT 744c233512ff7678.. 10010000 zat (incl. fee) h=24 memo='AQ1|test|OUT|receipt 12, dog food 10 kg'
  [7] ledger raised-spent 14990000 zat, watch-only balance 14990000 zat, fund wallet balance 14990000 zat -> match
      watch-only send refused as expected: sendtoaddress: Error: Private keys are disabled for this wallet
  REGTEST E2E OK
  ```

### Testnet funds

The fauzec.com faucet API (`POST /api/v1/claim`, documented as not requiring the web check)
accepted a 1 TAZ claim to the donor address on 2026-12-16 (txid
`4406a48e321535f55dc56df1f7f9b401d88afdca1a1eb79715d63f076a47888b`, reported `confirmed` at height
4,745,194). That transaction is not on the chain testnet.zec.rocks and testnet.cipherscan.app
follow (tip 4,752,9xx there; their block 4,745,194 is two days old and holds only a coinbase), so
the faucet's node is on a fork and the coins never arrived. The faucet allows one claim per
address and per /24 subnet a day. TAZ has to come from another holder until the faucet is back
on the main chain.

Other testnet light servers tried: zaino.testnet.unsafe.zec.rocks:443 (gRPC 404),
lightwalletd.testnet.electriccoin.co:9067 (timeout), testnet.lightwalletd.com (unimplemented).
testnet.zec.rocks is the only working one, so the regtest stack is the fallback for a demo.

### Pitfalls

* Docker Desktop crashed on start with "initializing Inference manager ... dockerInference: The
  file cannot be accessed by the system": a stale socket file in `%LOCALAPPDATA%\Docker\run`.
  Fix: quit Docker Desktop, rename that `run` folder, create an empty one, start again.
* The zecd image is distroless (no shell): inspect it with `zecd config check`.
* `zecd init` fetches the tree state at the birthday height, so on regtest a wallet can only be
  created once block 2 exists; the script mines to a placeholder first, then restarts zebra with
  the donor as miner and runs `zecd rescan --yes` (zebra drops unfinalized blocks on restart).
* zebra 8 runs as uid 10001: mount its volume at `/home/zebra`, otherwise RocksDB fails with
  "Permission denied".
* A fresh donation is not spendable at once ("Insufficient funds: 0 zatoshis spendable") until it
  reaches zecd's confirmation policy; on testnet allow about 10 blocks (~4 min at the current
  ~21 s block interval) before a demo spend.
* Configs hand out Orchard-only unified addresses: with Sapling+Orchard UAs, history names only
  the receiver actually paid. Since NU8, a transaction with Sapling outputs spends only Sapling
  funds, another reason to stay on Orchard receivers (funds land in the Ironwood pool).

zcash-devtool, zingo-cli and lightwalletd gRPC were not needed: zecd 0.11 covers watch-only,
memos in both directions and NU8.
