# Paid reports on Zcash mainnet, receive-only

**Status.** The code, the checks and the example configuration are ready, and a mainnet watch-only
wallet has been made and synced for the first sale (19 Dec 2026, birthday height 3,692,861); **the first mainnet
payment arrived on 19 Dec 2026**: 0.001 ZEC, tx `5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a`, block 3,693,463; the report was delivered 15 s later by the service on its own, AI cost 0.4466 cents ([OVERPAY.md](OVERPAY.md)).
By the evening of 20 Dec 2026 the service had sold **4 reports on mainnet**, 3 of them written by a model via Overpay
([Sales 3 and 4](#sales-3-and-4-20-dec-2026-model-via-overpay), [the books](#the-books-after-4-sales)).
This page is the operator's step list for the first real sale: one buyer pays 0.001 ZEC with a memo and gets
a campaign's audit in plain words.

**The first sale uses two chains: the report describes the public testnet fund; the payment is real mainnet
ZEC.** A mainnet fund made today has no campaigns, no donations and no votes, so its report would say only
that nothing happened. The fund with real activity is the public testnet fund (`infra/fund2.json`,
campaign `baspana-almaty`), so that is what the first buyer pays for; see
[Two chains](#two-chains-a-testnet-fund-report-paid-in-mainnet-zec) below. The delivered text says so in
its first line, in the buyer's language, and its amounts are testnet coins (TAZ), which have no market price.

**What "receive-only" means here.** The server holds a viewing key, never a spending key. Its wallet is a
zecd watch-only wallet made from the UFVK. On top of that, `core/paid_report.py` puts the wallet RPC behind
an allow list (`READ_RPCS`: block height, transaction list, fresh address, wallet info, balance); every other
method, `z_sendmany` and `sendtoaddress` included, is refused before it reaches the wallet
(`tests/test_mainnet_guard.py` runs a whole mainnet pass against a fake wallet that fails on any send).
On mainnet `python -m tools paidreport pay` is refused: the buyer pays from their own wallet.

## The one setting: `ZCASH_NETWORK`

`test` (the default) or `main` (`testnet` / `mainnet` are accepted too; `mainnet` also gives the page
its CipherScan transaction links). The paid report service refuses to start, or to quote, when anything
disagrees with it:

| Piece | Checked by | On disagreement |
|---|---|---|
| the UFVK (`VIEWING_KEY`) | `serve` at start, `preflight` | refuses to start |
| campaign addresses in `FUND_FILE` | the API's fund loader, `serve`, `preflight` | refuses the fund file / to start |
| the address in a quote | `core.paid_report.quote` (CLI and the page) | no quote |
| the wallet's own network (`getblockchaininfo`) | `serve` and `quote` at start | refuses |
| the wallet holds spending keys (`getwalletinfo`) | `serve` at start, mainnet only | refuses |
| the book (`PAID_REPORTS_FILE`) | every pass of `serve`; a book is marked with its network | refuses: a testnet book is never read on mainnet |
| a daily AI spend cap | `serve` on mainnet | refuses to start without one |

## Steps for the operator

1. **Make a fresh mainnet wallet** for the service, on your own machine, not on the server: a new
   seed, never the testnet seed, never a wallet with your savings. With zecd this is `zecd init` on
   network `main`, the same as `infra/setup_wallets.py` does on testnet. Write the seed down offline;
   it never goes into git, a chat, a log or the server. Note the mainnet block height at that moment:
   it is the wallet's birthday.
2. **Export the UFVK only** (`zecd export-ufvk`, a `uview1...` string). The UFVK lets anyone holding it
   see every payment and memo of this wallet, so publish it only if you want the books public (as the
   fund does); it can never spend.
3. **Start a watch-only wallet on the server** from the UFVK and the birthday:
   `infra/zecd/watch.mainnet.example.toml` is an example config (RPC bound to 127.0.0.1, port 18282).
   `zecd init --ufvk=... --birthday=...` creates it; it holds no seed. Let it sync to the tip.
4. **Fill in the environment.** `infra/mainnet.env.example` lists every variable; copy it outside the
   repository, fill the blanks, load it. In short: `ZCASH_NETWORK=mainnet`, `CHAIN=zecd`, `ZECD_URL`
   of the watch-only wallet, `ZECD_RPC_PASSWORD`, `VIEWING_KEY` (the UFVK), `VIEWING_KEY_BIRTHDAY`,
   `FUND_FILE` (start from `infra/fund.mainnet.example.json`), separate `ASHYQ_DB`, `PAID_REPORT_DB` and
   `PAID_REPORTS_FILE` (never the testnet ones), `INFERENCE_BACKEND=overpay` with `OVERPAY_API_KEY`,
   `PAID_REPORTS_DAILY_CAP_CENTS`.
5. **Check it without touching the network:**

        python -m tools paidreport preflight --network main

   It reads the environment and local files only, prints `ok`, `MISSING`, `WRONG` or `note` per setting,
   never prints a secret, and exits 1 while anything is missing.
6. **Start the watcher and make the quote:**

        python -m tools paidreport serve
        python -m tools paidreport quote example-campaign --lang ru

   `serve` prints the network and "receive-only" first, or "refused to start: ..." with the reason.
   The quote gives a fresh address of the watch-only wallet, the price, the memo
   `AQ1 RPT <campaign> <lang> <nonce>` and a ZIP 321 link for a QR. Send those to the buyer.
7. **The buyer pays** 0.001 ZEC with that memo from any shielded wallet. After one confirmation
   (`PAID_REPORTS_MIN_CONF`, about 75 seconds a block) `serve` orders the report and prints `delivered`;
   `python -m tools paidreport show <nonce>` prints it.

## Two chains: a testnet fund report paid in mainnet ZEC

Set `PAYMENT_NETWORK` and `PAYMENT_ZECD_URL` and the service reads payments from a wallet of their own,
while the report is still built from the fund's wallet (`ZECD_URL`, `FUND_FILE`, `VIEWING_KEY`) on
`ZCASH_NETWORK`. Without them nothing changes: payments and data are one chain, as above.

| Setting | First sale | What it is |
|---|---|---|
| `ZCASH_NETWORK` | `test` | the fund the reports describe |
| `ZECD_URL`, `ZECD_RPC_PASSWORD` | watch2, `127.0.0.1:18272` | the fund's testnet watch-only wallet |
| `FUND_FILE`, `VIEWING_KEY` | `infra/fund2.json`, `infra/fund2.ufvk.txt` | the testnet campaigns and their UFVK |
| `PAYMENT_NETWORK` | `main` | the network the price is paid on |
| `PAYMENT_ZECD_URL` | `127.0.0.1:18282` | the mainnet watch-only wallet money arrives at |
| `PAYMENT_ZECD_RPC_PASSWORD` | env or the git-ignored infra env file | that wallet's RPC password |
| `PAYMENT_VIEWING_KEY`, `PAYMENT_VIEWING_KEY_BIRTHDAY` | the mainnet UFVK, its birthday height | checked by `preflight` and at `serve` start |
| `PAID_REPORTS_FILE` | a book of its own | marked `main`: it holds mainnet payments |

What follows the payment network: the quote's address (a fresh address of the payment wallet), the
book's network mark, the price's coin name, the daily cap required on mainnet, the refusal of `pay` and
`buy`, and the watch-only check (`private_keys_enabled=false`), which is made on the payment wallet, the one
money arrives at. What follows `ZCASH_NETWORK`: the fund's viewing key, its campaign addresses and the fund
wallet's own network. Both wallets sit behind the receive-only RPC allow list. `serve` prints
`two chains: payments in ZEC on mainnet (PAYMENT_ZECD_URL); reports describe the testnet fund (ZECD_URL)`,
and every delivered report or brief starts with a line saying the same to the buyer (added after the fact
guard, never sent to a model). `tests/test_two_chains.py` runs the whole flow against two fake wallets and
every refusal (payment wallet on testnet or holding spending keys, fund wallet on mainnet, swapped viewing
keys, a different `PAYMENT_NETWORK` with no payment wallet).

Only `python -m tools paidreport` (`preflight`, `quote`, `serve`, `show`, `books`) knows about two chains;
`python -m api` does not: do not sell from the page in this mode.

## What stays private

| Private (never in git, a chat, a log, or on the server unless said) | Public or harmless |
|---|---|
| the wallet seed: only offline, never on the server | the UFVK, if you choose to publish the books |
| `ZECD_RPC_PASSWORD` (server only) | the price, the memo format, the campaign list |
| `OVERPAY_API_KEY` (server only) | the books' totals (`GET /api/paid-reports/books`) |
| each buyer's nonce: whoever holds it can read that report | txids (the explorer shows they exist, not amount or memo) |

`python -m tools secrets` fails on a committed seed, spending key or env file; `preflight` fails when a
spending key sits in the server's environment.

## Price and the daily AI cap

The price is 0.001 ZEC (`PRICE_ZAT` = 100,000 zatoshi). One report cost 0.33 to 0.56 US cents of
inference on testnet ([OVERPAY.md](OVERPAY.md#live-record-19-dec-2026-public-testnet)), so it pays for its
own AI at any ZEC price above about $8.53 ([ADOPTER_VALUE.md](ADOPTER_VALUE.md)). The Overpay key spends Overpay credits, which you load yourself
(mainnet ZEC, a separate wallet: the service never sends). Set `PAID_REPORTS_DAILY_CAP_CENTS` (50 = 50 US
cents a UTC day, about 100 reports): above it new quotes are refused and paid reports wait until the next
UTC day. On mainnet `serve` will not start without a cap.

## Checking a payment yourself, in any wallet

* **The buyer**: their wallet shows the outgoing transaction, its txid, the amount and the memo they wrote.
* **You**: import the UFVK into any wallet that accepts a viewing key (a second zecd with
  `zecd init --ufvk`, or a light wallet that imports UFVKs). The incoming 0.001 ZEC and its memo show
  there, independent of this service. `python -m tools crosscheck` compares the service's rows with a
  transaction list exported from your own wallet.
* **Anyone**: `https://cipherscan.app/tx/<txid>` shows the transaction exists at a height; it cannot show
  the amount or the memo of a shielded payment.

## What is not done yet

* Four mainnet sales so far; sales 3 and 4 were bought by the project owner. Four sales are not demand.
* The network start check and the receive-only wrapper run in `python -m tools paidreport serve` and
  `quote`. `python -m api` with `PAID_REPORTS=1` refuses addresses of the other network (fund file and
  quotes) but does not yet ask the wallet for its network or for spending keys, and does not mark its book.
  For the first sale use the CLI (`serve` and `quote`), and do not run both watchers on one book.
* The page still says "testnet" in its header and banners (`web/i18n.js`, `web/index.html`): it is not
  ready to face a mainnet buyer. Send the quote from the CLI instead.
* A mainnet fund starts empty: on one chain the report describes the mainnet campaign's own ledger, so a new
  campaign's report says that nothing was raised yet. The first sale therefore uses two chains (above): the
  report describes the public testnet fund, the payment is real mainnet ZEC, and the report says so.
* No refunds: an overpayment or a duplicate payment is kept and shown in the books, nothing is sent back.


## Second sale, 20 Dec 2026

0.001 ZEC, tx `1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620`, memo `AQ1 RPT baspana-almaty kk <order code>`. Overpay was down all day (`upstream_unavailable`), so the service delivered the checked template report with no AI cost. Log line: `delivered <order code> template via overpay, AI cost 0.0 cents`.


## Sales 3 and 4, 20 Dec 2026: model via Overpay

Two more campaign reports (RPT, en, testnet fund `baspana-almaty`), 0.001 ZEC each, memo
`AQ1 RPT baspana-almaty en <order code>`. Both were **bought by the project owner**. This time Overpay was up,
so a real model wrote both reports (`delivered <order code> model via overpay`), not the template.

| Sale | txid | Block (CipherScan) | Block time | Delivered | Text | AI cost |
|---|---|---|---|---|---|---|
| 3 | `c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4` | 3,697,228 | 16:11:32 UTC | 16:12:25 UTC | model via Overpay | 0.4852 cents |
| 4 | `7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682` | 3,697,231 | 16:12:36 UTC | 16:13:20 UTC | model via Overpay | 0.2887 cents |

Both txids are on the public mainnet explorer:
[c9ec1c0e…](https://cipherscan.app/tx/c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4),
[7d34a476…](https://cipherscan.app/tx/7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682)
(`api.mainnet.cipherscan.app/api/tx/<txid>` gives the heights above). The explorer cannot show the amount or
the memo of a shielded payment; those come from the service's book and the owner's wallet.

## The books after 4 sales

`python -m tools paidreport books` on the mainnet book, 20 Dec 2026:

    paid AI reports on mainnet: 4 (4 delivered), price 0.001 ZEC
      <order code> ru delivered received 0.001 ZEC, AI cost 0.4466 cents (model)
      <order code> kk delivered received 0.001 ZEC, AI cost 0 cents (template)
      <order code> en delivered received 0.001 ZEC, AI cost 0.4852 cents (model)
      <order code> en delivered received 0.001 ZEC, AI cost 0.2887 cents (model)
    revenue: 0.004 ZEC; AI cost: 1.2205 US cents

4 sales, 0.004 ZEC revenue, 1.22 US cents of AI. At 672.9 USD per ZEC (CoinGecko, read 20 Dec 2026 01:25 UTC,
[runs/zec-kzt.rate.json](runs/zec-kzt.rate.json)) the revenue is about 269 US cents, so it exceeds the AI cost by
about 220×. The AI cost is the only cost counted here: no hosting, no wallet fees, no labour. Sales 3 and 4
were bought by the project owner, so they show the service works end to end on mainnet with a real model, not
that anyone else wants it.
