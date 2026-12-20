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
mainnet only). `python -m tools autoreload` watches the earnings and the balance and, when due, creates the
load order and its exact ZIP 321 link by itself; on mainnet a person still signs the payment, because the
service's wallet is receive-only ([Runs itself](#runs-itself)). TAZ buys no credits.

## Pre-vote brief of one proposal

Voters in grant rounds say they have no time to review every proposal and ask for short summaries. The
same payment buys one: the memo `AQ1 BRF <campaign>:P<id> <lang> <nonce>` (for example
`AQ1 BRF baspana-almaty:P2 ru 4YE739S9HN`) gets a brief of that proposal before the vote. Same price, same
book, same daily cap, same watcher; a report memo (`AQ1 RPT ...`) reads exactly as before.

What the brief says, all computed from the recomputed tally (`core/governance.py` through the API backend)
by `brief_parts` in `core/paid_report.py`:

* the amount against the campaign's confirmed balance (flag `amount_over_balance` when it is larger);
* the recipient, and the conflict-of-interest disclosure in the proposal's own words;
* the milestones with their amounts and what was spent on each;
* the deadline height, blocks left, the height where the result settles (deadline + 10), or the verdict;
* the tally so far: yes and no weight and voters, the weight that may vote, the quorum and the turnout;
* every tally flag (`not_anchored`, `before_deadline`, `over_amount`, ...) in plain words, and the anchor;
* what to check yourself: `python -m core.governance proposals.json` on your own watch-only wallet,
  `python -m core.audit verify ...`, and the anchor memo that must be in the fund's outgoing rows.

Only the summary sentences (numbers and verdicts) go to the model, and its wording is used only if the
same fact guard passes; otherwise the template sentences are published. The recipient, the disclosure,
the milestone titles, the flags and the commands are appended verbatim and never leave the machine.
A brief for a proposal that is not in that campaign is kept as `unknown_proposal`, with no model call.

    python -m tools paidreport quote baspana-almaty --proposal P2 --lang ru   # memo AQ1 BRF baspana-almaty:P2 ru ...
    python -m tools paidreport demo --proposal P2                             # the whole flow on the MockChain (DEMO DATA)
    python -m tools paidreport buy baspana-almaty --proposal P2 --lang ru --wallet-url http://127.0.0.1:18242/
    #   testnet only: quote (fresh address of the watch-only wallet), pay from the donor wallet, wait for the
    #   watcher (serve, or python -m api with PAID_REPORTS=1), print the brief

On the page (`#/ai`) the campaign list has a "Brief a proposal (before you vote)" group; the quote is
`POST /api/paid-reports/quote` with `{"campaign", "lang", "proposal"}`. The books count briefs with the
reports and add `briefs`. Tested offline (`tests/test_brief_paid.py`, `tests/test_brief_web.py`: MockChain,
a fake model, the page in Node); not yet run live.

## Review of the public ZCG grants replay

A second product for the same service, about data that is not ours: the memo `AQ1 ZCG <lang> <nonce>`
(for example `AQ1 ZCG ru 7ZE9C7GQ9F`) buys a plain-language review of the Zcash Community Grants replay
([zcg_replay/REPORT.md](zcg_replay/REPORT.md)). Same price (0.001), same book, same daily cap, same watcher,
same fact guard and retry; it needs no campaign of this fund (the book row has `kind: zcg`, campaign `zcg`).

* **Facts are computed, never written by the model.** `zcg_facts` in `core/paid_report.py` runs
  `tools/zcg_replay.py` (`replay`) on `docs/zcg_replay/grants.json` and sums its rows the way REPORT.md does:
  grants by status, milestones paid, USD and ZEC paid, forum threads read and report posts found, payout days
  with no report post found, overdue milestones, decisions under 30 days, the largest grant against the
  420,000 ZEC quorum, grants that do not fit our milestone model. Counts and sums only: no grant and no person
  is named. `tests/test_paid_report_zcg.py` checks each number against the replay's own REPORT text.
* **The model only phrases them.** The summary sentences go through `rephrase_result`: every number of the
  answer must be in the facts, nothing dropped, labels and verdict words kept; refused, it is asked once more
  with the reasons; refused again, the template sentences go out. A reworded summary that names a grant is
  also replaced by the template.
* **Caveats are verbatim, never sent to the model**: a report post our search did not find is not a missing
  report; tracker dates are estimates, not agreed deadlines; our rules are a model, not ZCG's process; these
  are questions about the process, not findings about any grantee. Then three questions to ask, the sources
  (the public tracker, the forum, `grants.json` with a link per value) and `python -m tools zcg-replay`.

Commands, kk/ru/en:

    python -m tools paidreport quote --zcg --lang ru     # memo AQ1 ZCG ru <nonce>, price, address, ZIP 321 link
    python -m tools paidreport demo --zcg --lang en      # the whole flow on the MockChain (DEMO DATA)
    python -m tools paidreport buy --zcg --lang ru --wallet-url http://127.0.0.1:18242/   # testnet only
    python -m tools paidreport books                     # per product: count, delivered, ZEC received, AI cost

`books` now also lists each product (campaign report, pre-vote brief, ZCG review) with its own revenue and
AI cost (`by_kind` in `GET /api/paid-reports/books`). The page (`#/ai`) does not quote this product yet: its
quote endpoint takes a campaign of the fund. A ZCG payment that reaches the page's watcher is still delivered
(with the model of `INFERENCE_BACKEND`).

Tested offline (`tests/test_paid_report_zcg.py`: memo vectors, facts against the replay, guard, retry,
name check, book, cap, CLI; MockChain and a fake model). Live on testnet, 19 Dec 2026: quote
`AQ1 ZCG ru 7ZE9C7GQ9F` from `paidreport buy --zcg` to a fresh address of the fund2 watch-only wallet, paid
0.001 TAZ from the donor wallet in txid [e0618eac62ed5e1efcd8c763a243d87b2f52992a2b5b3d763bea876513be94c5](https://testnet.cipherscan.app/tx/e0618eac62ed5e1efcd8c763a243d87b2f52992a2b5b3d763bea876513be94c5);
`paidreport serve` delivered it 25 s after it saw the payment with one confirmation: model text on the first try, guard
passed, Overpay charged 0.8139 cents (the summary is longer than a campaign report). The model kept every
number and added nothing; it changed little beyond line breaks and quote marks around two words.
A mistake on the way: the first serve was started with a fresh book file on a wallet that already held the
earlier report payments, so it ordered one old report again (0.8533 cents) before it was stopped. A fresh
book reads every payment of the wallet: start it with the old txids already in `payments`, or reuse the book.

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

## HTTP 402 Payment Required

The same sale for a program instead of a page: one request, one answer that says what to pay.

    curl -si -X POST http://127.0.0.1:8000/api/reports -H 'content-type: application/json' \
         -H 'Idempotency-Key: order-7f3a' -d '{"campaign": "auyl-mektep", "lang": "ru"}'
    # HTTP/1.1 402 Payment Required
    # Location: /api/reports/4YE739S9HN
    # {"status": "quoted", "nonce": "4YE739S9HN", "amount_zat": 100000, "amount_zec": "0.001",
    #  "address": "<fresh address of the watch-only wallet>", "memo": "AQ1 RPT auyl-mektep ru 4YE739S9HN",
    #  "zip321": "zcash:...?amount=0.001&memo=...", "expires_at": "2026-12-20T11:00:00Z", ...}

`GET /api/reports/new?campaign=&lang=[&proposal=]` gives the same for clients that can only GET. The quote is
the one `paidreport quote` and `POST /api/paid-reports/quote` make (same price, memo, a fresh address of the
watch-only wallet, the same expiry, pending limit and daily cap). Then poll `GET /api/reports/<nonce>`:

| Status | When | Body |
|---|---|---|
| 402 Payment Required | quoted, expired (a late payment with the memo is still delivered), underpaid | the payment info; underpaid: the missing amount with the same memo |
| 202 Accepted, `Retry-After: 15` | payment seen: waiting for a confirmation, paid, held by the daily cap | the status |
| 200 OK | delivered | the report, and a `receipt` (nonce, product, `paid_zat`, block, delivery time, `text_sha256` of the text; the same digest in the `X-Report-SHA256` header) |
| 409 Conflict | the nonce was paid for another product than quoted, paid twice for different products before delivery, or names no campaign or proposal of this fund (kept, no report) | the status |
| 404 | never quoted on this server and never paid | `not_found`, the same for a malformed nonce |

Rules: quote creation is rate-limited (`quote`: 10 a minute per client; 5 in the public demo) on top of the
3 pending quotes per client; 503 `daily_cap_reached` once the day's AI cap is spent. An `Idempotency-Key`
header (1 to 64 of `A-Z a-z 0-9 _ -`) returns the same quote for the same request from the same client,
without a second nonce or slot; the same key with another request is 409 `idempotency_key_reused`. No answer
carries a txid, the client's address, a viewing key or an API key. A server that sells nothing (the replay, the
public demo, the static snapshot, `PAID_REPORTS` off) answers 402 with a labelled sample: `sample: true`,
`payable: false`, no nonce, no address, no link. Code: `api/paidreports.py`; tests: `tests/test_http_402.py`.

## A buyer program (machine pays machine)

`python -m tools buyer` is the other side of the 402: a program that buys a report with nobody at the keyboard.

    python -m tools buyer --url http://127.0.0.1:8021 --campaign baspana-almaty --lang ru \
        --wallet-url http://127.0.0.1:18242/ [--cap-zat 100000] [--dry-run] [--json-out FILE]

It sends `POST /api/reports` with an `Idempotency-Key`, and pays only after this guard passes: the amount is
not above its spending cap (`--cap-zat`, default the list price); the ZIP 321 link holds exactly one payment
whose address, amount and memo are the quote's; the memo orders the product it asked for with the quoted
nonce; the address is a shielded testnet address; the same key sent again gives back the same quote; the poll
URL shows the same terms. An expired quote, one about to expire, or a 409 gets a new quote under a new key;
once a payment is sent, the program only polls (402 -> 202 -> 200, `Retry-After`) and never pays again. On 200
it checks sha256 of the text against the `receipt` and the `X-Report-SHA256` header, and the receipt's nonce,
product and `paid_zat` against its order. The payer is a spending zecd wallet on 127.0.0.1, testnet only
(port 18282, the mainnet watch-only wallet, is refused). Code: `tools/buyer.py`; tests with a fake server
(cap exceeded, another address, mainnet address, changed terms, 409 and expiry, a wrong hash, success):
`tests/test_buyer.py`.

**Live, 20 Dec 2026 (public testnet):** quote, guard, payment, 202 after one block, 200 with a verified
receipt 45 s after the payment; txid
[91132231…93ff](https://testnet.cipherscan.app/tx/91132231df275e12088b81ac406b4391cb3d42567185a3b602a2454b125c93ff)
(block 4764203), 0.0011 TAZ with the fee. The service tried the Overpay model and Overpay rejected the order
(0 cents charged), so the checked template text was delivered. Record:
[runs/buyer-agent-testnet.txt](runs/buyer-agent-testnet.txt), [.json](runs/buyer-agent-testnet.json).

**With the zip321-kit guard.** When [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) is importable
(`pip install -e ../zip321-kit`, `pip install "ashyq-qor[guard]"`, or a checkout next to this one), the buyer
also runs the kit's `guard` on the quoted ZIP 321 link before paying, after its own checks: a second, independent
parser and the kit's policy (this network, one recipient, `--cap-zat` per payment and per run, seed phrases, keys
and hidden text in the memo, allowed payees from `--payee`, else the quoted address). DENY: nothing is paid, the
kit's reasons are printed, exit 3. ALLOW: the kit's canonical link must name the same address, amount and memo as
the payment. The first line of output says which path ran; `--guard off` skips the kit, `--guard on` refuses to
run without it, `--guard-policy FILE` takes a full kit policy. Each quote is a fresh diversified address of the
service, so a fixed `--payee` allowlist fits a seller that quotes one address; for this service the kit pins the
quoted address and checks the rest. **Live, 20 Dec 2026 (testnet):** ALLOW, then tx
[4677ae4c…0b2a](https://testnet.cipherscan.app/tx/4677ae4c0742176cd2d75ac8eea28f8af516d003139a6c215bb0ecb9cfab0b2a),
report verified 60 s after the payment; with another `--payee`, DENY `NOT_ALLOWLISTED`, nothing paid. Record:
[runs/buyer-guard-2026-12-20.txt](runs/buyer-guard-2026-12-20.txt), [.json](runs/buyer-guard-2026-12-20.json);
tests: `tests/test_buyer_guard.py` (skipped when the kit is absent, except the fallback test).

## Same data, reused

A report says the same thing for every buyer as long as its input is the same. Each product's maker computes
a snapshot, sha256 of exactly what it would send to the model (campaign report: the audit's template
sentences; brief: the summary and the verbatim tail; ZCG review: the same of the replay). A paid order whose
product, campaign, language and snapshot match an order already delivered with the model's text gets that
text again: no model call, AI cost 0 (so the daily cap does not hold it), the note "same data, reused" on the
report and on its row in `#/books`, where its margin is the whole price. A new donation, block or vote changes
the input, so the next order is a new call. A template text is not reused (the next order gives the model
another chance). Which earlier order it came from is kept in the private book only. Tested in
`tests/test_payback_and_reuse.py`.

## Payback line

The front page and `#/books` show one line from the public books (`payback` in the export,
`GET /api/paid-reports/payback`): mainnet ZEC received (and its USD value at a price), testnet coins apart
and never valued, against every cent of AI paid to Overpay, testnet orders included (that money was real);
then "self-funding since <time>" (the order from which revenue has covered the AI cost), "not yet", or, when
mainnet ZEC came in but no dated price is stored, the ZEC price above which it pays for its AI; and the day of
the books with the last recorded payment time. No price is guessed: a price is used only from the record's
`usd_per_zec` (or `INFERENCE_USD_PER_ZEC` on a live server) or from a dated price file (`USD_RATE_FILE` in `tools/paidreport.py`) with the day
it was read; none is committed, so the committed record says: 0.004 ZEC against 4.2524 cents, it covers its AI
above $10.63 per ZEC. That is a running total (all mainnet ZEC so far against all AI so far, testnet orders
included), not the per-report break-even below.

## Public books (`#/books`)

The page `#/books` shows the service's own accounts so anyone can check whether it pays for its AI: per
product (campaign report RPT, pre-vote brief BRF, ZCG review), per UTC day and per order: paid orders, coins
received, AI cost in US cents as charged by Overpay, template fallbacks, net, the daily AI spending cap, and
each payment txid linked to the public explorer, with the network on every row; testnet and mainnet are
counted apart. It says first that testnet coins have no value (net in money = minus the AI cost) and what
the mainnet service has sold so far: four reports (below).

    python -m tools paidreport books --json --public --daily-cap-cents 50   # the same data from any book

The export keeps only product, network, txids, amount, payment time, day, AI cost, model calls, text source
and status: no nonce, campaign, language, text, order id or key. The committed record is
[runs/paid-report-books.public.json](runs/paid-report-books.public.json): the live testnet book of 19 Dec 2026
(4 paid orders), the two testnet orders above whose book file was not kept (the ZCG review, and the report
ordered again by mistake with no new payment) and the four mainnet sales, added with `--also`.
Testnet: 5 paid orders, 0.005 TAZ, 6 model orders, 3.0319 cents of AI, 1 template fallback. Mainnet: 4 paid
orders, 0.004 ZEC, 3 model orders, 1.2205 cents of AI, 1 template report. `python -m tools snapshot` freezes it into the static page, together
with the recorded paid reports for `#/ai` (read-only, txids, no buyer code; the full text where
[runs/paid-report-live.reports.txt](runs/paid-report-live.reports.txt) has it); `tests/test_books_page.py`
checks the export, the record against this file, both pages in kk/ru/en and hostile strings.

**Delivered reports are sealed in batches**: `python -m tools seal` puts the delivered report texts, their books and the public books export, with the period's other public outputs, into one Mör seal on Zcash, and `python -m tools seal --verify` checks each file offline ([SEALING.md](SEALING.md)).

**Break-even.** One number, from the formula in [ADOPTER_VALUE.md](ADOPTER_VALUE.md): margin per report =
0.1 × P − cost in cents, at P US dollars per ZEC. With the worst measured order (0.85 cents, `python -m tools economics`) it is
positive above **$8.53 per ZEC**. Other products cost more per order: the ZCG review (0.8139 cents) breaks even
above $8.14. The page also shows a third, different quantity: the break-even of all recorded orders taken together,
testnet coins counted as if they were ZEC (an average over the orders, `totals` in the export).

**First mainnet sale, 19 Dec 2026.** The receive-only mainnet service sold a campaign report (RPT, ru;
it describes the testnet fund baspana-almaty, as the report says in its first line): 0.001 ZEC paid in txid
5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a (block 3693463, 14:19 UTC), delivered
15 s later with model text from Overpay (openai/gpt-5-mini), AI cost 0.4466 cents. At that cost it covers its
AI above $4.47 per ZEC. One sale is not demand; the buyer is not named here.

**Second mainnet sale, 20 Dec 2026.** Another campaign report (RPT, kk, testnet fund baspana-almaty): 0.001 ZEC
in txid 1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620 (block 3696446, 11:00 UTC by block
time). Overpay answered `upstream_unavailable` all that day, so the service delivered the checked template
report on its own, AI cost 0 cents ([runs/overpay-outage-2026-12-20.txt](runs/overpay-outage-2026-12-20.txt)).
Both sales are in the public books (#/books).

**Sales 3 and 4, 20 Dec 2026: the first mainnet orders with Overpay up all the way.** Two campaign reports (RPT,
en, testnet fund baspana-almaty), 0.001 ZEC each, bought by the project owner: txid
c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4 (block 3697228, 16:11 UTC), delivered 53 s
after its block time, AI cost 0.4852 cents; txid 7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682
(block 3697231, 16:12 UTC), delivered 44 s after, AI cost 0.2887 cents. Both texts came from a model via Overpay
(`model via overpay` in the service log), not the template. Mainnet books after four sales: 0.004 ZEC received,
1.2205 cents of AI, 3 of 4 reports written by a model ([MAINNET.md](MAINNET.md#the-books-after-4-sales)); at
672.9 USD per ZEC (CoinGecko, 20 Dec 2026) that is about 269 cents in against 1.22 cents of AI, about 220×.
Sales 3 and 4 are in the committed public books export above.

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

Measured: one campaign report costs 0.28 to 0.56 US cents of inference (gpt-5-mini, about 2,000 tokens,
most of them reasoning): at 0.001 ZEC per report the service pays for its own inference at any ZEC price
above $8.53 (the break-even above, the worst order; 0.47 cents on average per `python -m tools economics`). The charge is read from `captured_cents` as a decimal (it used to be truncated to 0);
`python -m tools explain --cost --from-overpay` shows the account's own figures next to the local counter.

## Retry

Since the live brief below went out as the template (the model dropped the block height), the prompt lists
each required number with its label, and a refused answer is asked for once more with the guard's reasons;
if that fails too, the template still goes out. Both calls are paid, counted against the daily cap and kept
in the book (`attempts`, `source`: `model`, `model_retry` or `template`, `guard_reasons`); `paidreport books`
shows the share of model text and the average cost. Offline numbers and limits: [AI_HELPER.md](AI_HELPER.md#retry-after-a-refusal).

## Paid once

Each Overpay order carries an `Idempotency-Key` derived from the payment it is for, not a random one:
sha256 of `ashyq-qor|<network>|<first txid>|<nonce>|<call>` shaped as a UUID, where `<call>` is `first`
or `retry1` (the deliberate second call after the fact guard refused the first). The same paid call always
sends the same key, so if the connection drops after Overpay accepted the order, the order is resent at
once with that key; if the service stops before it saves the book, the next start finds the report still
`paid` and orders again with that key. Either way Overpay returns the order it already made: one order,
one charge. The retry is a separate key, so it is a separate, paid order on purpose. The order API as used
here has no client reference field and no lookup by key, so the key itself is the safeguard; we rely on
Overpay honouring it as the header promises. The key is written in the book with each call (`attempts`,
`idempotency_key`, also for a call that failed) to match it with the account's orders; it is not secret
and does not reveal the txid or the nonce. Tested against a fake order API (`tests/test_paid_once.py`).

## When a model's provider is down

An order Overpay cannot serve comes back `rejected` with `rejection.reason_code` (its message text is not
kept: it may echo the request). On `upstream_unavailable` (nothing charged) the next model of
`OVERPAY_MODELS` is ordered: by default `openai/gpt-5-mini`, `anthropic/claude-haiku-4.5`,
`deepseek/deepseek-chat`, `meta-llama/llama-3.3-70b-instruct`, `mistralai/mistral-large-2512`, five providers
whose `min_authorization_cents` fits the 5-cent cap. Each model is its own order with its own idempotency key
(`first@<model>`; the first model keeps the plain `first` key of earlier orders), so a restart resends the
same orders and nothing is paid twice. The first delivered answer is used; the call in the book carries
`model` and `rejections` (model, reason code, order id, key, cents), the usage counter `provider_rejected`
and `models`, `#/books` the model and the rejected ones (never an order id). Any other reason code stops the
chain. If every model is rejected, the fact-checked template goes out with the note "Overpay rejected:
upstream_unavailable on N models, 0 cents charged". On 20 Dec 2026 all 9 probe orders on 7 models were
rejected this way, 0 cents charged: [runs/overpay-upstream-2026-12-20.txt](runs/overpay-upstream-2026-12-20.txt).
Tests: `tests/test_overpay_fallback.py`.

## Per order: held, charged, released, margin; what is sent

`#/books` lists for every order what Overpay held for its model calls (`held_cents`, the book's
`authorized_cents`), what it charged, what it released (held minus charged: Overpay returns the unused part
of the hold; a live order read back showed 0.4761 charged of 5 held and 4.5239 released) and the margin
against what the buyer paid (testnet coins have no value, so minus the AI cost; mainnet ZEC needs a price,
else the ZEC price above which the order covers its AI). Each UTC day ends with a total row: orders, coins
received, AI spend, margin, template fallbacks. The export carries `held_cents` and each call (`attempts`:
fact-guard result, charge, idempotency key) only where the book recorded them; an older order says "not
recorded" and nothing is estimated. In the committed record the hold is known for the five orders whose book
was kept (5 cents each) and not for the two added by hand.

`#/ai` shows "What is sent to the AI": the instruction, the public input (the report's template sentences)
and the whole first prompt of a sample report (baspana-almaty on the recorded live run, kk/ru/en), built by
`prompt_preview` in `core/paid_report.py` through `report_input`, the function the paid call itself uses,
and `core.inference.build_prompt`; nothing is sent to build it (`python -m tools paidreport prompt`).
No donor code, vote key, address, viewing key, buyer code or donor's memo is in it; the one piece of memo text
is the receipt note the fund wrote on its own payment out, which the public audit already shows.
`tests/test_ai_prompt_view.py` scans the built prompt for each of these. The price is in ZEC, with tenge next to
it at the dated rate in `docs/runs/zec-kzt.rate.json` (`KZT_RATE_FILE` in `tools/paidreport.py`; read 20 Dec 2026
from CoinGecko), marked approximate with that date.

## Live record, 19 Dec 2026 (public testnet)

Two payments of 0.001 TAZ from the donor wallet to fresh addresses of the fund2 watch-only wallet, one
confirmation each, then the report delivered within about 15 seconds:

| Nonce | Campaign, language | Payment txid | Overpay charge |
|---|---|---|---|
| 4YE739S9HN | auyl-mektep, ru | d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2 | 0.332 cents |
| G56R5D61RF | baspana-almaty, kk | 616df6ee3ff3932a86700bb6646906c71bf4132a521e93e7022c1df7f4b7d2ed | 0.5622 cents |

Revenue 0.002 TAZ against 0.8942 cents of inference: these two reports alone would cover their AI above $4.47
per ZEC; the break-even used everywhere is the worst order, $8.53. TAZ has no market value, so "self-funding" here is arithmetic, not earned money.

Hands-off check, same day: `python -m api` with `PAID_REPORTS=1` against watch2, quote through
`POST /api/paid-reports/quote` (K61H86KKC9, baspana-almaty, en), paid 0.001 TAZ in txid
49354f1e336c2571755a37576fc3d92117a3ca4b8f358190f5d7b3ef5aee3a66; the server delivered the report by
itself (0.2793 cents); `GET /api/paid-reports/books`: 3 reports, 3 delivered, self-funding yes at $500/ZEC.

Proposal brief, live on testnet the same day: proposal P1 of baspana-almaty (120 kg of dry food, 0.2 ZEC) was
anchored in txid [4881dd5f61bb68e08ccb11710c02ae6f8e48cf12d59891c05aa8642e51786c6d](https://testnet.cipherscan.app/tx/4881dd5f61bb68e08ccb11710c02ae6f8e48cf12d59891c05aa8642e51786c6d); a brief was bought with
memo `AQ1 BRF baspana-almaty:P1 ru JGNWWJB83H`, paid in txid
250b124d9946bb4c2122232083407d3aadea4409846c9f80c7bc87573bccc4b8 and delivered by `paidreport serve` 9 s after one
confirmation (Overpay charged 0.1912 cents). The model's text dropped the block height, so the fact guard
rejected it and the brief went out as the template text: the guard did its job, and the model was paid anyway.
The brief also showed a real mistake of ours: run 2 had already anchored a P1 for this campaign, and the
fund file had been reset since, so the new anchor was ignored (first anchor wins) and the brief flagged
`anchor_mismatch`, `before_deadline` and `amount_over_balance`. The chain kept the first proposal, as
designed; `infra/live.py propose` now refuses an id already anchored on chain, whatever the fund file says.


## Credits from earned ZEC

The reports are paid in ZEC, the inference is paid from prepaid Overpay credits. `python -m tools treasury`
turns the first into the second without the server ever holding a spending key: it writes a reload
*request*, a person pays it.

**What Overpay offers (its OpenAPI file, `https://overpay.com/api/v1/docs`, read 19 Dec 2026).**

| Call | What it does | Used here |
|---|---|---|
| `GET /api/v1/merchant_credits` | credit rows; the row with `core: true` is what inference spends (`balance_cents`) | yes, read-only (`--live`) |
| `GET /api/v1/merchant_credits/allowance_address` | the account's standing ZEC address: `coin`, `address`, `payment_uri`, `required_confirmations`, `balance_cents`, `created_at`; whatever arrives there is credited | yes, read-only (`--live`) |
| `GET /api/v1/merchant_credits/transactions` | the ledger: `type` load, spend or refund, `amount_cents`, balance before and after | not yet |
| `POST /api/v1/merchant_credits/load/zcash` | `{amount_cents}` creates a load order with a fresh address, `amount_zec`, `expires_at` | no: it creates an order |

None of these takes a memo; Overpay credits what arrives (at least $1, after `required_confirmations`, 3 on
the live account). Credits cannot be withdrawn. Read live with the existing capped key on 19 Dec 2026:
core balance 4993.85 cents, allowance address present, 3 confirmations; nothing was paid or ordered.

**The policy** (`core/treasury.py`, every rule tested in `tests/test_treasury.py`):

* reload only below `--threshold-cents` (200); the balance is read live, or taken as the last live reading
  minus the AI charged since (a lower bound), or given with `--balance-cents`; unknown: no request;
* at most `--reload-zec` (0.05) per request, `--day-cap-zec` (0.1) and `--day-cap-count` (1) per UTC day;
* never more than earned: all requests, open and paid, stay within the ZEC the book received on that
  network; one open request at a time;
* idempotent: the request id is a hash of network, day, amount and address, so a second run the same day
  returns the same request and writes nothing;
* below Overpay's $1 minimum at `--usd-per-zec`, or on testnet (TAZ buys no credits): computed, not written.

The request is a ledger row `reload_requested` in `data/treasury.json` with a ZIP 321 link
(`zcash:<allowance address>?amount=...&memo=...`, memo `AQ1 RELOAD <id>`), built by zip321-kit when its
checkout sits next to this one and compared with `core/zip321.py` (a difference is an error).

    python -m tools treasury --live --usd-per-zec 40           # decide; writes the request if one is due
    python -m tools treasury --confirm <txid>                   # after the treasurer paid the link
    python -m tools treasury --public                           # the credits line of #/books

**Who pays.** The server has a viewing key only (docs/MAINNET.md); it can neither sign nor send. The
treasurer scans the link in their own wallet. If that wallet is the service's own (the one whose viewing
key the watcher holds), `--confirm` finds the outgoing tx and checks it: outgoing, confirmed, at least the
amount (the fee included), the request's memo; any mismatch is refused. If the treasurer paid from another
wallet, or no wallet is reachable (`--offline`), the payment is recorded as `verified: false` with the
reason, and the page says "not checked on chain". A txid confirms one request once; a txid that is an
incoming sale is refused.

**Threats and what stops them.**

* A stolen server: no spending key there, so no ZEC can leave; the attacker can at most write a request.
* A request to a swapped address: the address comes from Overpay over https with the key, or is given by
  hand; it must be a mainnet shielded address. The treasurer still sees the address in the wallet before
  paying; check it against overpay.com/credits/load.
* Draining earnings by repeated runs: the never-more-than-earned sum, one open request at a time and the
  daily caps.
* Counting one payment twice: the txid replay check.
* A false "paid": an unverified confirm still counts against the earnings (so it cannot unlock more
  requests), and is shown as not checked.
* Privacy: the memo names only the request id; the link and the address are not in the public line.
  Paying from the service's own wallet links the reload to the service's earnings on the fund's own books,
  which is the point; an outside observer sees shielded transactions only.

Not done yet: no reload has been requested or paid on mainnet; the mainnet book holds 0.004 ZEC (about $2.69 at
672.9 USD per ZEC), above the $1 minimum, but at the last dry run (below) the credits were far above the reload threshold. #/books shows the credits line only once the books export carries `credits`
(`core.treasury.public_credits`).

## Runs itself

`python -m tools autoreload` (`core/autoreload.py`) is the loop that turns earned ZEC into Overpay credits
without anyone typing a command. Each tick:

1. reads what the service earned from the paid-report book, which the watch-only wallet fills (no wallet
   call here), and subtracts what was already sent to Overpay or is held by an open order (this ledger plus
   the manual `treasury` ledger, so the two can never spend the same coins);
2. reads the core credits balance, `GET /api/v1/merchant_credits` (key from a file in the git-ignored
   folder infra/secrets, default `overpay2.key`; never printed, never in the ledger);
3. if the balance is below `--threshold-cents` (200), the ZEC price is known (`--usd-per-zec`) and the free
   earnings cover a `--reload-cents` load (500, Overpay's minimum is 100), creates the load order,
   `POST /api/v1/merchant_credits/load/zcash {amount_cents}` with an `Idempotency-Key` derived from network,
   day, order number and amount; checks Overpay's `amount_zec` against the free earnings and the daily cap
   (0.25 ZEC, 3 orders); writes `order_created` with the exact ZIP 321 link (zip321-kit, compared with
   `core/zip321.py`; no memo if the order address is transparent) and the reason;
4. hands the order to the signer, then waits: while a paid order is not credited, no new order; credited
   is seen as the balance rising above its value at order time; after 6 hours without that, it asks a person.

| Situation | What it does | Ledger row |
|---|---|---|
| credits at or above the threshold | nothing | none |
| earnings not reloaded yet below the load | waits for more sales | none |
| no ZEC price | waits | none |
| below threshold, earnings cover it | creates the order and its link | `order_created` (why: balance, threshold, amount, earnings) |
| an open order, run again | the same order and link, no POST | none |
| the ledger lost after the POST | the same Idempotency-Key, Overpay returns the same order | `order_created` once |
| the open order expired unpaid | closes it, its ZEC is free again; a new order if still due | `order_expired`, then `order_created` |
| Overpay asks more ZEC than earned or than the day's cap | not paid, left to expire | `order_refused` |
| the signer paid | waits for the credit | `order_paid` (txid, signer) |
| credits went up | done | `order_credited` |

    python -m tools autoreload --usd-per-zec 40               # DRY RUN, the default: decision, order, link; GET only
    python -m tools autoreload --live --usd-per-zec 40 --ticks 999999 --every 600   # create orders when due
    python -m tools autoreload --testnet --usd-per-zec 500 --reload-cents 100 --ticks 7 --every 60
    python -m tools autoreload --history                      # every reload with its reason

**The signer is pluggable** (`Signer` in `core/autoreload.py`: `name`, `automatic`, `pay(order) -> txid`).
`ManualSigner` (the default) signs nothing: the link waits for a person. `ZecdSigner` sends with
`z_sendmany` from a testnet spending wallet on 127.0.0.1; it refuses mainnet, any other host, and port
18282 (the mainnet watch-only wallet). On mainnet `tick` refuses every automatic signer.

**What is automatic and what is not.**

| Step | Mainnet today | Testnet (`--testnet`) |
|---|---|---|
| see the sales (watch-only wallet, book) | automatic | automatic |
| read the credits balance | automatic (GET, real Overpay) | automatic (fake endpoint) |
| decide, within caps and never more than earned | automatic | automatic |
| create the load order, build the ZIP 321 link | automatic with `--live` (real POST); the dry run only shows it | automatic (fake endpoint) |
| **sign and send the ZEC** | **a person**, from their own wallet: the service's wallet is receive-only and stays so | automatic (`ZecdSigner`, donor wallet) |
| notice the credit, stop | automatic | automatic |

So on mainnet one step needs a human: the signature. Making that automatic needs a separate small hot
wallet with its own spending key and a balance cap, behind the same `Signer` interface; it is not built,
and the receive-only service wallet will not become it.

**Run on mainnet, dry run, 19 Dec 2026, about 23:15 UTC** (GET only, nothing ordered): the mainnet book holds 0.001 ZEC
earned, Overpay reports 4993.85 cents of credits. At the default threshold: "credits 4993.85 cents, not
below the threshold 200: nothing to do". With `--threshold-cents 100000` to force the question: "earned
0.001 ZEC not reloaded yet; a $5 load needs about 0.125 ZEC at 40 USD/ZEC: waiting for more earnings".
That is the honest state: one sale does not pay for a load.

**Run on testnet, 19 Dec 2026, 23:20 UTC** against the FAKE Overpay endpoint (`tools/autoreload.py` `FakeOverpay`:
127.0.0.1, every answer carries `"fake": "FAKE OVERPAY ..."`; its credits are not real). Earnings: the
testnet book, 0.004 TAZ from four paid reports; price set to 500 USD/ZEC so that a $1 load (0.002 TAZ)
fits. Tick 1: credits 150 below 200, order fake-0001 for 0.002 TAZ to a fresh address of our donor wallet,
link `zcash:utest1mz3w...?amount=0.002&memo=QVExIFJFTE9BRCBmYWtlLTAwMDE`, signed and sent by the donor
wallet in txid [5a8b8518a74697050a15cd8f7de9eb99947d1d3d9494e5c1cc39310bf2cd32a9](https://testnet.cipherscan.app/tx/5a8b8518a74697050a15cd8f7de9eb99947d1d3d9494e5c1cc39310bf2cd32a9). Tick 2, a minute later:
the tx had a confirmation, the fake credited it, the balance read 250, `order_credited`, nothing more to do.
The payer and the "Overpay" wallet are both ours, so the TAZ never left our wallets; the fund2 wallets
were not used, because a reload out of the audited fund would show as a payout. Output and ledger:
[runs/autoreload-testnet.txt](runs/autoreload-testnet.txt), [runs/autoreload-testnet.json](runs/autoreload-testnet.json).

Tested against the fake endpoint, no network and no real order (`tests/test_autoreload.py`): below the
threshold an order; enough credits nothing; not enough earnings wait; expiry a new order; idempotent (same
order on a second run, same key after a lost ledger); an order asking more than earned left unpaid; paid,
waiting for the credit, then stop; dry run posts and writes nothing; mainnet refuses an automatic signer;
port 18282 and remote hosts refused as signers; the key read only from the git-ignored folder infra/secrets.

### The whole service, unattended

`python -m tools autopilot` (`tools/autopilot.py`) runs the service without a person: each cycle syncs the
testnet fund's watch-only wallet, delivers every fully paid report (Overpay with its model fallback, the
checked template when every model is refused), recomputes the audit, reads the Overpay credits and decides a
reload in dry run (no load order, nothing paid), and writes `data/autopilot.status.json`. A step that fails
is logged by its error type and the next step still runs. Mainnet and port 18282 are refused.

    python -m tools autopilot --once
    python -m tools autopilot --loop --cycles 8 --every 120 --usd-per-zec 672.9 --log docs/runs/autopilot-2026-12-20.txt

Live on testnet, 20 Dec 2026, 05:57 to 06:12 UTC: 8 cycles. Two buyers paid from our donor wallet during the
loop (tx `dadbabc1…` and `23b20439…`); the next cycle delivered each one with no one at the service. Overpay
refused all 5 models (`upstream_unavailable`, 0 cents charged), so the template went out. The audit
recount passed in every cycle. The Overpay credits read 4993.85 cents, so the reload decision was "nothing
to do". Log: [runs/autopilot-2026-12-20.txt](runs/autopilot-2026-12-20.txt); tests: `tests/test_autopilot.py`.
What it does not do: load credits. That needs mainnet ZEC signed by a person, as above.
