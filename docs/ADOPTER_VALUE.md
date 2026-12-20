# What an adopter gets, what it costs, what it earns

For each kind of adopter: what they get, what they must do, what it costs to run, what it can earn, and what
protects them. Costs are measured on our own runs; where a number depends on the ZEC price, the formula is
given. Steps are in [INTEGRATE.md](INTEGRATE.md); the architecture is in [ARCHITECTURE.md](ARCHITECTURE.md).

## At a glance

| Adopter | Gets | Their work | Running cost | Can earn |
|---|---|---|---|---|
| A charity, shelter or club | public books, donor votes, private donors, sealed reports, kk/ru/en pages | `python -m tools newfund`, publish one viewing key, put a QR on their page | a small server or a laptop running a watch-only wallet; no spending key on it | more and repeat donations from people who can check the books (not measured yet) |
| A grant program (ZIP 1016 style) | anchored proposals, review window, quorum, veto, milestone reports, a quarterly transparency report | `newfund --preset grants`, publish the rules file, post decisions as memos | same as above | less time spent answering "where did the money go": the report is generated, not written |
| A wallet (Zashi, Unstoppable, Zingo, ...) | show fund campaigns, votes and receipts from memos; strict ZIP 321 links | read one documented memo format with 54 test vectors; run 147 ZIP 321 vectors against its parser | none: formats and vectors, no service | features users ask for, without running a backend |
| Anyone who runs the paid report service | a service that takes ZEC and pays for its own AI | set the price, the daily AI cap and an Overpay key | AI cost per report, measured: 0.33 to 0.56 cents (live testnet runs, [OVERPAY.md](OVERPAY.md)) | price 0.001 ZEC per report |

## The paid report service in numbers

- Measured AI cost per delivered report: **0.33 to 0.56 cents** (two live testnet payments and three
  earlier orders read back from Overpay; [OVERPAY.md](OVERPAY.md#what-was-tested-and-what-it-cost)).
- Revenue per report: 0.001 ZEC. At P US dollars per ZEC that is P / 10 cents: at $40 per ZEC, 4 cents;
  at $400, 40 cents.
- Margin per report = 0.1 × P − 0.85 cents at the worst measured order (`python -m tools economics`: 0.50 cents
  on average, 0.85 at most). It is positive whenever ZEC is above $8.53.
- Spending is capped: `PAID_REPORTS_DAILY_CAP_CENTS` stops new AI orders for the day; on mainnet the
  service refuses to start without a cap.
- The books are public: `python -m tools paidreport books` prints reports sold, ZEC received, AI cost and
  "self-funding: yes/no".

What is barely measured yet: demand. The mainnet service is running receive-only and has had one buyer so far
(19 Dec 2026, 0.001 ZEC, tx `5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a`, AI cost 0.4466 cents); every other sale was in testnet coins.

## A fund in Kazakhstan: monthly cost in tenge

What the fund itself pays each month, from our own measured numbers only:

- **Network fees.** Our live testnet runs paid about 0.0001 per transaction (0.0015 for 14 transactions in
  [LIVE_RUN_3.md](LIVE_RUN_3.md), 0.0011 for 11 in [LIVE_RUN_4.md](LIVE_RUN_4.md), 0.0013 for 13 in
  [LIVE_RUN_5.md](LIVE_RUN_5.md)). The fund sends two per payout (the proposal anchor and the payout) and
  one per month for the Mör seal of its report. Donors and voters pay their own fees; donations cost the fund
  nothing.
- **AI reports**, if the fund also sells them: at most 0.56 cents of inference per report (the worst
  measured), while each report brings 0.001 ZEC.
- **The computer.** The watch-only wallet and the API run on a computer the fund already has (a laptop is
  enough: an audit of <!--n:bench_rows-->20,000<!--/n--> chain rows took <!--n:bench_audit_s-->0.31<!--/n--> s in our benchmark, [VERIFY.md](VERIFY.md)).
  A rented server costs whatever the provider charges; we have not measured or paid for one.

Formula: tenge per month = ((2 × payouts + 1) × 0.0001 × P + reports × 0.0056) × K, with P US dollars per
ZEC and K tenge per US dollar. The table uses P = 40 (the example rate used throughout these docs) and
K = 500, an assumed round rate for the example, not a dated market rate: multiply by today's rates.

| Fund | Payouts a month | Reports a month | Transactions | Fees | AI cost | Fund pays | Reports bring in |
|---|---|---|---|---|---|---|---|
| small shelter | 4 | 10 | 9 | 0.0009 ZEC, 18 ₸ | 28 ₸ | **46 ₸** | 200 ₸ |
| school or club fund | 10 | 30 | 21 | 0.0021 ZEC, 42 ₸ | 84 ₸ | **126 ₸** | 600 ₸ |
| city-wide fund | 40 | 100 | 81 | 0.0081 ZEC, 162 ₸ | 280 ₸ | **442 ₸** | 2,000 ₸ |

Not counted, because we have not measured it: the time of the people who run the fund, a rented server,
and converting ZEC to tenge (the fund's own exchange, at its own fee).

## Onboarding checklist for a fund in Kazakhstan

1. Two people agree who holds the spending wallet and who checks it; the checker never needs the seed.
2. Ask your accountant and lawyer how the fund records ZEC donations; this project gives no legal or tax
   advice and does not convert to tenge.
3. Create a fresh wallet offline (Zodl or Zashi on mainnet, or zecd) and write down the birthday height.
4. `python -m tools newfund`: name, slug, kk/ru titles, rules preset, network ([ADOPT.md](ADOPT.md)).
5. Publish the full viewing key and the birthday on the fund's page; anyone can then recompute the books.
6. Run the watch-only service ([MAINNET.md](MAINNET.md)); `python -m tools preflight` must pass and refuses
   a spending key on the server.
7. Make one small test donation from your own wallet and check it: `python -m core.audit verify` and the
   donor code under "Find my donation".
8. Print the kk/ru QR poster: `python -m tools poster <slug> --url <your page>`.
9. Tell donors how to check: their donor code on `#/mine`, the audit link, the quarterly report.
10. Each quarter: `python -m tools quarterly`, seal it (`python -m tools seal`), publish both.
11. Each payout: anchor the proposal, wait for the vote, pay with the `OUT|P<n>` memo, attach the receipt.

## Why it is safe to run

| Risk | What stops it | Where it is checked |
|---|---|---|
| The server is hacked and funds are stolen | the server holds a viewing key, never a spending key; spends are signed elsewhere | `preflight` refuses a spending key in the environment; `tests/test_mainnet_guard.py` |
| The service sends money by mistake | wallet calls go through an allow list of read-only methods; send methods are refused before they reach the wallet | `core/paid_report.py` `READ_RPCS`, tests |
| A donor is exposed | donors pay to shielded addresses; the published key shows the fund's incoming notes, not who sent them | [THREAT_MODEL.md](THREAT_MODEL.md) |
| The AI writes a wrong number | a fact guard compares every number in the text with the books; a refused text is retried once, then a template is used | `tests/test_fact_guard_adversarial.py` |
| A test or a demo mixes networks | every network setting must agree or the service refuses to start; a testnet book is never read on mainnet | [MAINNET.md](MAINNET.md) |
| The operator rewrites history | decisions, votes and reports are memos on chain; documents are sealed with Mör | `python -m tools verify`, `python -m tools crosscheck` |

## What it would take to go live

1. A fund creates a fresh mainnet wallet offline and publishes its viewing key (an hour, once).
2. It runs the watch-only service from [MAINNET.md](MAINNET.md) or the Docker setup in [INTEGRATE.md](INTEGRATE.md#deploy-with-docker).
3. It posts its QR codes. Nothing else changes in how it receives donations.

Not ready yet, and said so: an external security audit, spending by several keyholders (FROST), secret
ballots, and any run of a fund on mainnet ([FUTURE.md](FUTURE.md#what-is-still-a-plan)).
