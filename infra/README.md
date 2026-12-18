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
python infra/regtest/run_regtest.py        # private regtest chain, no faucet needed (~3 min)
python infra/regtest/run_live_regtest.py   # the infra/live.py commands on regtest (~3 min)
pytest -q tests/test_chain_zecd.py         # offline adapter tests
```

`run_regtest.py` runs zebra 8.0.0 in regtest mode with the same zecd build and the same three
wallets, mines Orchard coinbase to the donor, sends two donations whose donor codes come from vote
key seeds, runs the API in-process with `CHAIN=zecd` over the **watch-only** wallet, publishes
proposal P1, pays the two vote links the API builds plus a replay of a revealed key, spends from the
fund with an `AQ1|test|OUT|P1|...` memo after the deadline, and checks the API's tally (approved,
weights, replay ignored, spend under P1) and totals against the chain and both wallets' balances.

## Live scenario: `infra/live.py`

One command per step of the scenario, against the three testnet wallets (`--net regtest` for the
private chain). Every memo comes from `core.memo` and is parsed back with `core.memo.parse_memo`
before anything is sent; donations and votes are built by the running app (`--api`, default
`http://127.0.0.1:8000`, or locally with `--api none`) and paid exactly as their ZIP 321 link says
(parsed with `core.zip321.parse_uri` and checked with `wallet_compat_issues`). Vote keys follow
`core.votekey`: the donor code comes from a seed, each vote reveals the next level.

| Command | What it does |
|---|---|
| `status` | tip, headers, sync state, block time measured from the last 200 block headers, balances of fund/donor/watch, published proposals and their tally, app health |
| `donate --donor A --amount 0.2 [--slug S] [--note T]` | asks the app for a payment request (fresh vote key seed + donor code), donor wallet pays it, waits until the watch-only wallet shows it |
| `propose --draft 1 [--hours 2 \| --blocks N] [--dry-run]` | publishes draft P1 from `fund.json` with `deadline_height = tip + blocks` (default: 2 h at the measured block time), sends the anchor `AQ1\|slug\|PROP\|P1\|<sha256>` from the fund to itself, rewrites `fund.json` in place; the app reloads it on its next sync. An anchored proposal cannot be re-published |
| `vote --donor A --proposal 1 --choice yes` | takes the next key level from the app (`/api/voting`), derives the key from the seed locally, asks the app for the vote link (`vote_key` + `level`, never the seed), verifies the memo with `votekey.verify`, pays 0.0001 ZEC |
| `spend --proposal 1 --receipt "invoice 12" [--to ADDR] [--amount-zat N] [--force]` | recomputes the tally from the watch-only wallet; refuses (exit 2) unless the proposal is `approved` and final (tip >= deadline + 10), the quorum is met, the app agrees and amount + fee stay within the approved amount; then fund -> recipient with `AQ1\|slug\|OUT\|P1\|receipt` |
| `audit` | recounts, from the watch-only wallet, every campaign's raised/spent/balance and every proposal's tally at the app's tip, checks the proposal digests against `fund.json` and the ledger against the wallet balance; prints `PASS`/`FAIL` per check and `AUDIT PASS` (exit 0) or `AUDIT FAIL` (exit 1) |
| `record [--note T]` | appends the run's txids with explorer links (testnet.cipherscan.app), heights, amounts, memos and the tally to `docs/LIVE_RUN.md` |
| `mine N` | regtest only |

The donors' vote key seeds and the txids of the run are kept in `infra/secrets/live-<net>.json`
(gitignored). The RPC password is read from `ZECD_RPC_PASSWORD`, `infra/.env` or the running
container's environment, and never printed. Exit codes: 0 ok, 1 failure, 2 refused.

`infra/fund.json` carries `drafts` (no deadline); `proposals` stays empty until `propose`
publishes one, so no proposal has a hard-coded deadline height. The repository's
`docker-compose.yml` mounts that file into the app, so a published proposal shows up without a
rebuild.

### Saturday: the full scenario on testnet

```bash
docker compose -f infra/docker-compose.yml --profile wallets up -d   # fund, donor, watch (already running)
docker compose up -d --build                                         # the app on :8000
python infra/live.py status                                          # donor balance > 0?
python infra/live.py donate --donor A --amount 0.2 --note "for the shelter"
python infra/live.py donate --donor B --amount 0.05
python infra/live.py status          # wait until the fund's "confirmed" column shows 0.25 (~10 blocks)
python infra/live.py propose --draft 1                               # deadline ~2 h ahead
python infra/live.py vote --donor A --proposal 1 --choice yes
python infra/live.py vote --donor B --proposal 1 --choice no
python infra/live.py status          # after the deadline: P1 approved (finalized 10 blocks later;
                                     #   spend refuses with exit 2 until then)
python infra/live.py spend --proposal 1 --receipt "invoice 12, 120 kg dry food"
python infra/live.py audit                                           # AUDIT PASS
python infra/live.py record --note "first live run"                  # txids -> docs/LIVE_RUN.md
```

If a send says `Insufficient funds`, the coins are not spendable yet: zecd needs a few
confirmations on fresh notes (change included); wait 3-10 blocks and repeat the command.
`propose --dry-run` shows the deadline, digest and anchor memo without sending anything.

### Regtest run of the same commands

`python infra/regtest/run_live_regtest.py` brings up the regtest stack, starts the app as a real
HTTP server over the watch-only wallet and runs the commands above with `--net regtest`
(2026-12-17, about 3 min):

```
$ live.py donate --donor A --amount 0.25 --note hello   -> exit 0
    donor A: 0.25000000 ZEC to test, memo 'AQ1|test|21BFBNPA|hello'
      watch-only wallet: in 5ca1e04d086ec12b.. mined at 13, 25000000 zat, memo 'AQ1|test|21BFBNPA|hello'
$ live.py donate --donor B --amount 0.05   -> exit 0
$ live.py mine 10   -> exit 0
$ live.py propose --draft 1 --blocks 30   -> exit 0
      tip 22, deadline 52: 30 blocks (given)
      anchor memo 'AQ1|test|PROP|P1|49a5e3d4527fa8ca51d4ce398a779f13594362dd28019a34632aa1a4d163a946'
      watch-only wallet: out 67fbd4e32f2d388a.. mined at 25, 15000 zat, memo 'AQ1|test|PROP|P1|49a5e3d4...'
$ live.py vote --donor A --proposal 1 --choice yes   -> exit 0
    donor A (21BFBNPA) votes yes on P1 with key level 0, weight 25000000 zat
$ live.py vote --donor B --proposal 1 --choice no   -> exit 0
$ live.py spend --proposal 1 --receipt too early   -> exit 2
    REFUSED spend refused: status is open (25 blocks to the deadline) (--force overrides)
$ live.py spend --proposal 1 --receipt receipt 12, dog food 10 kg   -> exit 0
    P1 at tip 62: approved, yes 25000000 no 5000000, quorum 0 (met), finalized True, anchor matches
      watch-only wallet: out c88b79da3e9759a9.. mined at 64, 10060000 zat, memo 'AQ1|test|OUT|P1|receipt 12, dog food 10 kg'
$ live.py audit   -> exit 0
      PASS test: raised/spent/balance: watch (30020000, 10075000, 19945000) app (30020000, 10075000, 19945000)
      PASS P1: text = fund.json: 49a5e3d4527fa8ca
      PASS P1: tally: approved yes 25000000 no 5000000 spent 10060000 flags []
      PASS fund balance = watch-only wallet: ledger 19945000 wallet 19945000
    AUDIT PASS
$ live.py record --note regtest run   -> exit 0
LIVE REGTEST OK
```

(The anchor costs a 15 000 zat fee, the spend 10 000: ZIP 317, 5 000 per logical action.)
`tests/test_live.py` runs the same flow offline against a fake zecd RPC (`tests/fake_zecd.py`),
through the real API and without it, plus the refusals (before the deadline, rejected,
`no_votes`, quorum not met, `--force`) and an audit that must fail when the app's numbers differ.

### Dry run on testnet (read-only, 2026-12-17)

`python infra/live.py status` against the running `infra-zecd-*` containers, app not started:

```
net testnet, fund file fund.json
chain test: tip 4753972, headers 4753972, initial download False, progress 1.0000, consensus 42e13092
block time 22.7 s (last 200 blocks) -> 2 h = 317 blocks
wallet   height spend keys  confirmed ZEC  incl. pending  notes
fund    4753972       True     0.00000000     0.00000000  synced, txcount 0
donor   4753972       True     0.00000000     0.00000000  synced, txcount 0
watch   4753972      False     0.00000000     0.00000000  synced, txcount 0
no published proposals; drafts [1, 2]
API: not reachable at http://127.0.0.1:8000 (start the app: docker compose up -d in the repository root)
```

The measured testnet block time is ~23 s (the 75 s target is not what testnet does now), so
`propose` with the default 2 h sets the deadline about 310-320 blocks ahead.

## Wallet QR compatibility (ZIP 321)

Our links are `zcash:<address>?amount=<ZEC>&memo=<base64url>&label=<text>[&message=<text>]`
with one recipient. Checked against the spec and the parsers the wallets use (sources read
2026-12-17; not yet scanned on a phone):

| Point | ZIP 321 | librustzcash `zip321` (Zodl, zingolib) | Zodl (Zashi) Android / iOS | Zingo mobile / PC | Ours |
|---|---|---|---|---|---|
| amount | `1*DIGIT ["." 1*8DIGIT]`; `1.`, `.5`, >8 decimals invalid | same, rejects them | Kotlin pre-check is lenient, Rust step rejects | mobile strict regex; PC `parseFloat` | integer zat -> `0.0001`, no trailing zeros, never `1.` |
| memo | base64url **without** `=`; `+ / =` MUST NOT be accepted; <= 512 bytes | `BASE64_URL_SAFE_NO_PAD`, `=` rejected | prefilled on the send screen | js-base64 (lenient) | no padding, 512-byte check, UTF-8 |
| memo to transparent/TEX | URI invalid | rejected | rejected | not checked | refused when building |
| recipients | many (`address.N`) | many | **one only** (3.22.0 / 3.7.2) | mobile: one only | one (`payment_uri`) |
| parameter names | `ALPHA *(ALPHA/DIGIT/+/-)` | exact lower case; `Amount=` silently ignored | known: address, amount, memo, label, message | the same five, any case; anything else (incl. `req-`) refuses the URI | lower case, only those five |
| empty `label=` / `message=` | allowed by the grammar | allowed | Kotlin parser refuses | allowed | **fixed**: empty values are left out |
| address | after `zcash:` or `address=` | both | both | both | after `zcash:` |
| prefixes | any ZIP 316 | `utest`, and since zcash_address 0.14 also `zutest`/`tutest` | Kotlin/Swift pre-checks know `utest`, `ztestsapling`, `tm`, `t2`, `textest` only | own parser | `utest1...` from zecd `getnewaddress "" orchard` |

Findings:

* Our generator already met the spec and the strict parsers (no padding, canonical amount, one
  recipient, shielded-only memo). One fix: an empty `label`/`message` used to be emitted as
  `label=`, which Zodl's Kotlin parser refuses; it is now left out (`core/zip321.py`, test
  `test_empty_label_and_message_are_left_out`).
* `core.zip321.wallet_compat_issues(uri)` lists what a wallet would refuse (several recipients,
  `address=` form, upper-case or unknown parameters, empty values, a `zutest`/`tutest` prefix,
  zero amount). `infra/live.py` refuses to pay a testnet link with any issue; on regtest it
  only notes the `uregtest` prefix. Tests: `tests/unit/test_zip321.py::test_wallet_compat_issues_flag_what_wallets_refuse`,
  `::test_our_links_suit_the_wallets`.
* Addresses: after NU8, Zodl hands out Orchard-only addresses (funds land in the Ironwood pool),
  so it pays them without trouble; our fund addresses are Orchard-only `utest1...` UAs from the
  watch-only wallet. Do not switch to the ZIP 316 revision 2 `zutest1...` encoding yet: Zodl's
  URI pre-checks do not know that prefix.
* Sources: https://zips.z.cash/zip-0321; librustzcash `components/zip321/src/lib.rs`
  (parameter matching, `BASE64_URL_SAFE_NO_PAD`, amount grammar); zodl-android
  `Zip321ParseUriValidationUseCase.kt` and org.zecdev.zip321 `Param.kt`, `ParserContext.kt`;
  zodl-ios `RequestPaymentParser.swift`; zingo-mobile `app/uris/parseZcashURI.ts`; zingo-pc
  `src/utils/uris.ts`.

## One command for the whole app (testnet)

`docker compose up --build` in the repository root starts `zecd-watch` (built from
`infra/watch/`: the same zecd binary plus a tiny entrypoint that creates the watch-only wallet from
`fund.ufvk.txt` and `fund.birthday.txt` on first start) and the app (`CHAIN=zecd`,
`FUND_FILE=infra/fund.json`, bind-mounted read-only from the host so a proposal published with `live.py propose` reaches the app without a rebuild). Checked on 2026-12-16: the wallet synced to testnet tip 4,753,017 in
about a minute, `/api/health` reported it with no error, and campaigns got fresh diversified
addresses from the watch-only wallet.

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
* Regtest end-to-end output (donations, governance vote through the API, replay, spend under P1):
  ```
  [5] two donations with codes derived from vote key seeds (0.25 and 0.05 ZEC)
      OK watch-only sees IN  14e5e7521f8c3bec.. 25000000 zat h=13 memo='AQ1|test|4CDCF23E|hello'
  [6] the API (CHAIN=zecd over the watch-only wallet) publishes proposal P1; donors vote
      vote A: AQ1|test|VOTE|P1|4CDCF23E|yes|0.TG3F8E3TM9W92EJ2... weight 25000000 zat
      vote B: AQ1|test|VOTE|P1|AZB97PGD|no|0.M56P54XJ7P9MP2WV... weight 5000000 zat
      replay of A's revealed key sent (must be ignored)
  [7] past the deadline; fund -> supplier 0.1 ZEC with memo naming P1
      OK watch-only sees OUT 9745226661bf616f.. 10010000 zat (incl. fee) h=51 memo='AQ1|test|OUT|P1|receipt 12, dog food 10 kg'
  [8] API tally and totals vs the wallets
      P1 status=approved yes=25000000 (1) no=5000000 (1) spent=10010000 flags=[] votes=['counted', 'counted', 'stale_key']
      API raised 30030000 spent 10010000 balance 20020000 (votes 30000); chain raised 30030000 spent 10010000; watch-only balance 20020000, fund wallet balance 20020000
      OK   approved
      OK   yes weight = donation A
      OK   no weight = donation B
      OK   replay ignored
      OK   spend under P1
      OK   API totals = chain
      OK   balance = both wallets
      OK   raised = donations + votes
      OK   lookup by code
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

For the live run, `infra/live.py run` uses the organizers' faucet (https://faucet.testnet.valargroup.dev, 0.125 TAZ, one claim per address and IP per 24 h) or a manually funded donor wallet; fauzec.com is not used again because of the fork above.
