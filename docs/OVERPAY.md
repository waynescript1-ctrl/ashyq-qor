# Paid AI report: Zcash in, Overpay inference out

**What it does.** Anyone pays 0.001 ZEC (TAZ on testnet, `PRICE_ZAT` in `core/paid_report.py`) to the
service's shielded address with the memo `AQ1 RPT <campaign> <lang> <nonce>`. The service sees the
payment through its own watch-only wallet (the same reader as the fund, `core/chain_zecd.py`), waits for a
confirmation, orders the rewording of the campaign's recomputed audit from Overpay's inference API
(`core/inference.py`), runs the strict fact guard (same numbers, txids and verdicts, nothing added, key
numbers next to their own labels, no new unit, hedge or claim; else the template text; what it still misses
is listed in [AI_HELPER.md](AI_HELPER.md#how-strict-the-guard-is)) and publishes the report under the nonce: `GET /api/reports/<nonce>` or
`python -m tools paidreport show <nonce>`. The books (`python -m tools paidreport books`) list per report
the ZEC received, the cents Overpay charged and the margin, and say "self-funding: yes/no".

**Rules.** No model call before the payment has a confirmation (`--min-conf`). A txid is read once, so a
rescan cannot order twice. Underpaid: the nonce waits for a top-up with the same memo. Paid again after
delivery (`duplicate`) or with another campaign or language (`conflict`): kept as revenue, no second call.
Unknown campaign: kept, no call. Refunds are out of scope: nothing is sent back. The memo has no `|`, so
it never counts as a donation or a vote; on the fund2 wallet it shows in the audit as an incoming payment
with a foreign memo and no campaign.

**Credits.** Overpay gives an address to load credits in ZEC (`GET /api/v1/merchant_credits/allowance_address`,
mainnet only). Sending earned ZEC there is a manual step: this service moves no money; TAZ buys no credits.

## On the page, hands-off: one `python -m api`

    export PAID_REPORTS=1 PAID_REPORTS_DAILY_CAP_CENTS=50 INFERENCE_USD_PER_ZEC=40   # plus the chain and model env below
    python -m api          # the site, the quotes, and a background watcher that delivers paid reports

The "AI report" page (`#/ai`, `api/paidreports.py`): pick a campaign and kk/ru/en, get the price, a ZIP 321
QR and link (`zcash:ADDR?amount=0.001&memo=...`) and the plain memo; the page polls the status (waiting
for payment, seen N/1 confirmations, paid, delivered) and shows the report, the "checked against the audit"
line and the AI cost. A report is visible only to whoever holds its 10-character code (sent in POST bodies,
never in a URL); the Books panel shows totals only (reports, ZEC received, AI cost, self-funding), no codes.
Limits: at most `PAID_REPORTS_MAX_PENDING` (3) unpaid quotes per address, kept in memory only; quotes expire
after `PAID_REPORTS_QUOTE_TTL` (3600 s), which only frees the slot (a late payment with the memo is still
delivered); once Overpay charged `PAID_REPORTS_DAILY_CAP_CENTS` on a UTC day, new quotes are refused and
paid reports wait ("held") until the next day; `python -m tools paidreport serve --daily-cap-cents` does the same.
On `CHAIN=mock` everything is DEMO DATA in a separate book file, and only there a "Simulate payment" button
stands in for the wallet. Off in the public demo (read-only).

## Live run (needs the wallets running)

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
| Live testnet payment into watch2 | the commands above, 19 Dec 2026 | 2 paid, 2 delivered, guard passed; 0.332 and 0.5622 cents ([record](runs/paid-report-live.reports.txt), [books](runs/paid-report-live.books.txt)) |
| Page and hands-off watcher | `tests/test_paid_report_web.py`: MockChain, fake zecd watch-only wallet, stubbed Overpay, the page in Node | passes, no network; not yet run live through the page |

Measured: one report costs about 0.35 to 0.48 US cents of inference (gpt-5-mini, about 2,000 tokens,
most of them reasoning): at 0.001 ZEC per report the service pays for its own inference at any ZEC price
above about $5. The charge is read from `captured_cents` as a decimal (it used to be truncated to 0);
`python -m tools explain --cost --from-overpay` shows the account's own figures next to the local counter.

## Live record, 19 Dec 2026 (public testnet)

Two payments of 0.001 TAZ from the donor wallet to fresh addresses of the fund2 watch-only wallet, one
confirmation each, then the report delivered within about 15 seconds:

| Nonce | Campaign, language | Payment txid | Overpay charge |
|---|---|---|---|
| 4YE739S9HN | auyl-mektep, ru | d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2 | 0.332 cents |
| G56R5D61RF | baspana-almaty, kk | 616df6ee3ff3932a86700bb6646906c71bf4132a521e93e7022c1df7f4b7d2ed | 0.5622 cents |

Revenue 0.002 TAZ against 0.8942 cents of inference: at any ZEC price above about $4.50 the reports pay for
their own AI. TAZ has no market value, so "self-funding" here is arithmetic, not earned money.

Hands-off check, same day: `python -m api` with `PAID_REPORTS=1` against watch2, quote through
`POST /api/paid-reports/quote` (K61H86KKC9, baspana-almaty, en), paid 0.001 TAZ in txid
49354f1e336c2571755a37576fc3d92117a3ca4b8f358190f5d7b3ef5aee3a66; the server delivered the report by
itself (0.2793 cents); `GET /api/paid-reports/books`: 3 reports, 3 delivered, self-funding yes at $500/ZEC.
