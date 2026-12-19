# Paid AI report: Zcash in, Overpay inference out

**What it does.** Anyone pays 0.001 ZEC (TAZ on testnet, `PRICE_ZAT` in `core/paid_report.py`) to the
service's shielded address with the memo `AQ1 RPT <campaign> <lang> <nonce>`. The service sees the
payment through its own watch-only wallet (the same reader as the fund, `core/chain_zecd.py`), waits for a
confirmation, orders the rewording of the campaign's recomputed audit from Overpay's inference API
(`core/inference.py`), runs the strict fact guard (same numbers, txids and verdicts, nothing added; else
the template text) and publishes the report under the nonce: `GET /api/reports/<nonce>` or
`python -m tools paidreport show <nonce>`. The books (`python -m tools paidreport books`) list per report
the ZEC received, the cents Overpay charged and the margin, and say "self-funding: yes/no".

**Rules.** No model call before the payment has a confirmation (`--min-conf`). A txid is read once, so a
rescan cannot order twice. Underpaid: the nonce waits for a top-up with the same memo. Paid again after
delivery (`duplicate`) or with another campaign or language (`conflict`): kept as revenue, no second call.
Unknown campaign: kept, no call. Refunds are out of scope: nothing is sent back. The memo has no `|`, so
it never counts as a donation or a vote; on the fund2 wallet it shows in the audit as an incoming payment
with a foreign memo and no campaign.

**Credits.** Overpay's docs give the address to load credits in ZEC (`GET /api/v1/merchant_credits/allowance_address`,
or `POST /api/v1/merchant_credits/load/zcash` for one load, mainnet only). Sending earned ZEC there from a
spending wallet is a manual step; this service does not move money, and testnet TAZ cannot buy credits.

## Live run (needs the wallets running; not run yet)

    python infra/wsl_wallets.py --set run2 up
    export CHAIN=zecd ZECD_URL=http://127.0.0.1:18272/ FUND_FILE=infra/fund2.json   # RPC password as for the API
    export INFERENCE_BACKEND=overpay INFERENCE_TIMEOUT=90 OVERPAY_API_KEY="$(cat infra/secrets/overpay2.key)"
    python -m tools paidreport quote auyl-mektep --lang ru        # nonce, memo, fresh address of watch2
    python -m tools paidreport serve                              # leave running (second terminal, same env)
    python -m tools paidreport pay --wallet-url http://127.0.0.1:18242/ --to ADDRESS --memo "AQ1 RPT auyl-mektep ru NONCE"
    #   serve prints: waiting 0/1 -> paid -> delivered (model via overpay, AI cost ... cents)
    python -m tools paidreport show NONCE                          # or GET /api/reports/NONCE with python -m api running
    python -m tools paidreport books --usd-per-zec 40 --from-overpay   # revenue vs AI cost, self-funding yes/no

The donor wallet (18242) pays; watch2 (18272) only reads. Use the market ZEC price for `--usd-per-zec`:
testnet TAZ has no price, the rate values it as if it were ZEC.

## What was tested, and what it cost

| | How | Result |
|---|---|---|
| Whole flow, all rules | MockChain + a stubbed Overpay order API (`tests/test_paid_report.py`) | passes, no network |
| Report path with real inference | `python -m tools paidreport demo --backend overpay`: MockChain payment (DEMO DATA), real Overpay order | delivered, guard passed, 0.3986 cents |
| Overpay charge reading | 3 earlier live orders read back (GET only) | captured 0.4761, 0.3458, 0.46 cents of 5 authorized |
| Live testnet payment into watch2 | the commands above | not run yet |

Measured: one report costs about 0.35 to 0.48 US cents of inference (gpt-5-mini, about 2,000 tokens,
most of them reasoning). At 0.001 ZEC per report the service pays for its own inference at any ZEC price
above about $5. Before 2026-12-19 `explain --cost` showed "charged 0": the charge is a fraction of a cent
and was truncated to an integer. It is now read from `captured_cents` as a decimal;
`python -m tools explain --cost --from-overpay` shows the account's own figures next to the local counter.
