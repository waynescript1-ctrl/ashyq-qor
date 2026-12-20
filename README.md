<div align="center">

# Ashyq Qor

<img src="docs/img/preview.gif" width="800" alt="The front page story: you gave a fund 5,000 ₸; follow it into the books, the vote, a 2-of-3 FROST payout and a recount">

**Ashyq Qor** (Kazakh «Ашық қор», "open fund"): the open fund governed by its donors

<sub>Not to be confused with other projects named Ashyq: this is the fund governance one (donor vote, 2-of-3 FROST-signed spends on testnet, recount by anyone).</sub>

A public fund on Zcash: donors stay private, and anyone can check where the money went.

**One donor, five projects, one command:** `python -m tools path --full` checks one testnet donor's path offline, from committed records.

- **Steps:** a link allowed by zip321-kit, the donation, the vote, a payout authorized 2 of 3 with FROST, a Mör seal of the payout's spend record (each a txid), then Overpay, Unstoppable KZ and Zingo x ZNS.
- **What to expect:** 5 PASS, 2 NOT CHECKED (the two wallet apps need a device), and the Overpay step held up by a recorded upstream outage (the run was recorded while Overpay answered `upstream_unavailable`, 0 cents charged; that outage lasted most of 20 Dec, and Overpay was back by 15:36 UTC, before mainnet sales 3 and 4 at 16:11 UTC were written by the model). The last line reads `FULL PATH PASS except a recorded upstream outage ...` and the exit code is 0; any other failure exits 1.
- **FROST, plainly:** that payout's on-chain spend is signed by the fund's one wallet key; four other testnet spends are signed on chain with 2-of-3 FROST: two by pairs of treasurers and two by a separate escrow group (fund, grantee, arbiter) ([docs/FROST.md](docs/FROST.md#on-chain-spend-2-of-3-frost-signs-the-transaction), [docs/ESCROW.md](docs/ESCROW.md)).
- **Clone layout:** those counts are with [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) and [mor](https://github.com/waynescript1-ctrl/mor) cloned next to this repository; in a lone clone step 1 is NOT CHECKED too, so 4 PASS, 3 NOT CHECKED and the outage ([the two sibling repositories](#the-two-sibling-repositories), [docs/PATH.md](docs/PATH.md#the-full-path-one-donor-five-projects-20-dec-2026)).

**Accountable privacy:** people stay private; what must be accountable can be proven ([the idea behind this fund and its sister tools](docs/ACCOUNTABLE_PRIVACY.md)).

*«Оң қолың бергенді сол қолың білмесін»*<br>
Let not your left hand know what your right hand gives.

<sub><i>«Адамның баласы — бауырың.»<br>A human being's child is your brother. (Abai, Qara sözder, Word 37; translation ours)</i></sub>

</div>

## Found in Zcash, and fixed

Our five tools made <!--n:findings_total-->37<!--/n--> findings in <!--n:findings_projects-->8<!--/n--> Zcash projects; <!--n:findings_fixed-->19<!--/n--> are fixed in our forks or have their fix in an open upstream pull request (<!--n:findings_prs-->2<!--/n--> pull requests, none merged yet). The strongest:

| # | Where | Before → after | Evidence |
|---|---|---|---|
| U1 | Unstoppable Wallet | `amount=1%30` prefilled **10 ZEC** → refused | [PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) (open) |
| U10 | Unstoppable Wallet | **17** ZIP 321 MUST violations (147 vectors, fork before the fix) → **0** after it | [CONFORMANCE.md](https://github.com/waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md#unstoppable-wallet-addressuriparser-100147-before-the-fix), fork `Zip321ConformanceTest` |
| S1 | ZIP 321 text | multi-asset example decodes to 198 800 units, not 250 000 → corrected value | [zcash/zips#1604](https://github.com/zcash/zips/pull/1604) (open) |
| Z8 | Zingo Mobile | a ZNS answer with a testnet address replaced the recipient → refused | [upstream code](https://github.com/zingolabs/zingo-mobile/blob/93dc58abb778860cd6a7ed445042fa42e44ad86f/app/uris/resolveZnsName.ts#L104), fork commit `1f8d646` |
| U5 | Unstoppable Wallet | the ZIP 321 memo of a link was dropped → filled and checked | [PR #10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) (screenshots) |

All of them with severity, status and evidence: [docs/FINDINGS.md](docs/FINDINGS.md) and [#/findings](https://ashyq-qor.pages.dev/#/findings). <!--n:findings_observed-->2<!--/n--> rows seen during the live payments of 19 Dec stay "observed" until recorded.

## Quickstart (about 1 to 1.5 minutes)

1. **Open [ashyq-qor.pages.dev/#/path](https://ashyq-qor.pages.dev/#/path).** One real testnet donation, followed through five steps, each with its txid, what it proves and what it does not.
2. **Open [ashyq-qor.pages.dev/#/books](https://ashyq-qor.pages.dev/#/books).** The public books of the paid AI service: every paid order with its txid and the cents of AI it cost, and the mainnet sales.
3. **Run `python -m tools quickstart`** in a fresh clone (`python3` on Ubuntu; offline, no keys). It builds `.venv`, walks donate, vote, spend and recount on a demo chain (PASS or FAIL per number), checks the run-2 evidence, then starts the demo server and prints its URL: open it in a browser, Ctrl+C stops the server ([Quick start](#quick-start)). `python -m tools path` replays steps 1, 4 and 5 of that path offline from committed records; steps 2 and 3 are separate submissions, and step 1 shows SKIP unless [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) is cloned next to this repository ([PATH.md](docs/PATH.md), [the two sibling repositories](#the-two-sibling-repositories)).

The site is a static replay of recorded testnet data, marked as a replay: no live wallet behind it. To run the live paid-report service yourself in about two minutes: `python -m tools trylive` (simulated chain, labelled DEMO DATA) or `python -m tools trylive --testnet` (your testnet watch-only wallet); there is no always-on public instance ([TRY_IT.md](docs/TRY_IT.md#run-the-paid-report-service-yourself)).

![Ashyq Qor poster: one gold thread woven through five projects, and three numbers to check: txids on chain, mainnet sales, FROST spends](docs/ashyq-poster.svg)

## Two entries in one repository

**Category IV, Governance & Coordination.** Money leaves the fund as donors voted, and anyone recounts it from one published viewing key.

- **A live quarterly round on public testnet:** two proposals anchored on chain, four donor votes (one cast inside the review window and correctly not counted), a veto that blocked one proposal, a milestone payout after finality: 11 transactions with txids, quarterly audit `AUDIT PASS 14/14` ([LIVE_ROUND.md](docs/LIVE_ROUND.md); our own wallets, review window shortened to 8 blocks).
- **Committee rules, as optional campaign rules:** votes for / against / abstain, declared conflicts of interest (flagged or excluded), revocable delegation, and a milestone payout that counts only if its report was sealed first with our sister tool Mör (`milestone_needs_seal`, checked offline against real Mör testnet proofs) ([GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md), [SEALED_MILESTONES.md](docs/SEALED_MILESTONES.md)). Tested offline; not yet buttons on the page.
- **Each donor checks their own money, privately:** [#/mine](https://ashyq-qor.pages.dev/#/mine) takes a donor code (or a txid) and shows that code's donations, its votes and whether each counted, and a proportional estimate of its share of every later spend with the spend txids, all computed in the browser from the public ledgers; the code is not sent anywhere ([THREAT_MODEL.md](docs/THREAT_MODEL.md#who-sees-what)).
- **Sealed votes, optional rule `secret_ballot`:** donors commit to sha256 of choice and salt until the deadline and reveal after it, so nobody sees a choice or a running tally while voting is open; ran live on testnet with a plain vote and a forged reveal on chain, both flagged and not counted, audit PASS 10/10 ([LIVE_RUN_4.md](docs/LIVE_RUN_4.md)). Next to a zero-knowledge voting project: [COMPARE_VOTEZ.md](docs/COMPARE_VOTEZ.md). Next to thirteen similar public projects, where we lead and where we trail: [NEXT_TO_OTHERS.md](docs/NEXT_TO_OTHERS.md).
- **Zcash's own grants, read by these rules:** 40 real Zcash Community Grants from the public tracker and forum, every value linked to its source; the output is questions a reader can check, not findings about any grantee ([zcg_replay/REPORT.md](docs/zcg_replay/REPORT.md), [#/zcg](https://ashyq-qor.pages.dev/#/zcg)); row by row next to the Zcash Grant Health Tracker and each grant's GitHub issue ([CROSSREF.md](docs/zcg_replay/CROSSREF.md)).
- **Zcash's coinholder tallies, cross-checked:** `python -m tools cvc-check` reads the Coinholder Voting Chain's published tallies from all 14 vote servers in its wallet configuration and checks them against each other and the ratified round key, as the tally auditor guide (tally.valargroup.org) describes; run of 19 Dec 2026: 3 of 3 finalized rounds PASS, 14 of 14 servers agree ([runs/cvc-check-2026-12-19.txt](docs/runs/cvc-check-2026-12-19.txt)). Governance Portal, Zcash Agora, two forum threads on representation and Konclave, each with what we answer and what not: [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md#other-zcash-voting-work).
- **Each resource mapped to running code:** `python -m tools resources` gives the Governance Portal, Agora, forum threads 59256 and 59310, Konclave and five more the question each raises, our answer, what we do not answer, and the tests, run files and txids behind it; it fails if any is missing. Thread 59310's questions (head count next to coin weight, quorum, one person with two codes) are in [tests/test_representation.py](tests/test_representation.py).

**Overpay challenge: ZEC in, inference out.** Pay 0.001 ZEC with the memo `AQ1 RPT <campaign> <lang> <nonce>`; the service sees the payment through a watch-only wallet, orders the plain-words report from Overpay's inference API and delivers it.

- **First mainnet sale, 19 Dec 2026:** tx [`5161a2d6…7a2a`](https://cipherscan.app/tx/5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a), block 3,693,463; the receive-only service delivered the report 15 seconds later on its own, for 0.4466 cents of AI.
- **Second mainnet sale, 20 Dec 2026, during the Overpay outage:** tx [`1bbac18f…9620`](https://cipherscan.app/tx/1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620), 0.001 ZEC with the order code in the memo; the receive-only service saw it, waited for one confirmation and delivered the checked template report on its own (AI cost 0.0 cents, because Overpay answered `upstream_unavailable`). A paid order is never left without a report.
- **Third and fourth mainnet sales, 20 Dec 2026, with Overpay up:** tx [`c9ec1c0e…e8f4`](https://cipherscan.app/tx/c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4) (block 3,697,228) and tx [`7d34a476…7682`](https://cipherscan.app/tx/7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682) (block 3,697,231), bought by the project owner; a real model wrote both reports via Overpay, for 0.4852 and 0.2887 cents of AI. Mainnet books: 4 sales, 0.004 ZEC in, 1.22 cents of AI, 3 of 4 written by a model ([MAINNET.md](docs/MAINNET.md#the-books-after-4-sales)).
- **Every number checked:** a fact guard keeps the model's wording only if it keeps every number, txid and verdict of the audit; otherwise the template text goes out ([OVERPAY.md](docs/OVERPAY.md)).
- **Public books:** [#/books](https://ashyq-qor.pages.dev/#/books) compares ZEC in with cents of AI out, per order and per day. **Per report** (0.001 ZEC), one report pays for its AI above $8.53 per ZEC, the worst measured order (`python -m tools economics`: 0.47 cents on average, 0.85 at most over the 9 orders that called a model) ([ADOPTER_VALUE.md](docs/ADOPTER_VALUE.md)). The site shows two other, different quantities: the home page's **running total** (all mainnet ZEC received so far against all AI paid so far, testnet orders included) and the books' **all orders together** line (testnet coins counted as if they were ZEC); both are computed from [the public books](docs/runs/paid-report-books.public.json) ([OVERPAY.md](docs/OVERPAY.md#payback-line)).
- **Runs itself, up to the signature:** `python -m tools autoreload` reloads Overpay credits from earned ZEC (order + ZIP 321 link automatic; a person signs on mainnet); a fund's monthly cost in tenge and an onboarding checklist: [ADOPTER_VALUE.md](docs/ADOPTER_VALUE.md#a-fund-in-kazakhstan-monthly-cost-in-tenge).
- **Unattended on testnet:** `python -m tools autopilot --loop` syncs the fund, delivers paid reports (Overpay first, the checked template if it refuses), recounts the audit, reads the Overpay credits and decides a reload (dry run), and writes a status file. On 20.12 it ran 8 cycles with no one at the service and delivered two buyers' reports (tx `dadbabc1…` and `23b20439…`) after Overpay refused all 5 models ([runs/autopilot-2026-12-20.txt](docs/runs/autopilot-2026-12-20.txt)).
- **Every payment outcome, unattended:** 92 testnet payments in 15 transactions, handled by the autopilot alone: 88 orders paid (80 of them at 0.0001 TAZ, 16 per transaction), 86 reports delivered as the checked template (Overpay refused every model, upstream_unavailable) ([runs/autopilot-x10-2026-12-20.txt](docs/runs/autopilot-x10-2026-12-20.txt)).
  Outcomes: exact → delivered · underpaid → waits · topped up → delivered · overpaid → delivered, surplus recorded · paid twice → no second report · unknown campaign, bad memo, no memo, quote expired → kept, no report · several in one block or one transaction → each read · stop and restart → nothing delivered twice · new book → older orders not delivered again (tests/test_payment_outcomes.py).
- **Per report, in tenge:** `python -m tools economics`: at the 20.12 rate, 0.001 ZEC is 313 ₸ and the AI costs 2.31 ₸ on average (3.97 ₸ at most). A 5,000 ₸ monthly cost would need 17 reports; so far the buyers are four mainnet sales (two of them by the project owner) and our own testnet orders ([runs/unit-economics-2026-12-20.txt](docs/runs/unit-economics-2026-12-20.txt)).
- **HTTP 402 for machines:** `POST /api/reports` answers 402 Payment Required with nonce, amount, a fresh address, memo, ZIP 321 link and expiry; the same URL per nonce turns 200 with the report once paid, and a second order of identical data reuses the text at AI cost 0 ([OVERPAY.md](docs/OVERPAY.md#http-402-payment-required)).
- **Machine pays machine:** `python -m tools buyer` gets the 402, refuses a price above its cap or a link to an address not in the quote, pays from a testnet wallet, polls 202 to 200 and checks the report's sha256 against the receipt; live on testnet, verified 45 s after tx [`91132231…93ff`](https://testnet.cipherscan.app/tx/91132231df275e12088b81ac406b4391cb3d42567185a3b602a2454b125c93ff) ([OVERPAY.md](docs/OVERPAY.md#a-buyer-program-machine-pays-machine)).
- **Checked by zip321-kit before paying:** with `--guard` the buyer imports the guard from our [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) (not copied). Live on testnet 20.12: the kit said ALLOW on the quoted link, the buyer paid tx `4677ae4c…0b2a` and verified the report 60 s later; with another `--payee` the kit said DENY NOT_ALLOWLISTED and nothing was paid ([docs/runs/buyer-guard-2026-12-20.txt](docs/runs/buyer-guard-2026-12-20.txt)). Over-cap and mainnet-address refusals are caught by our own check first; the kit's refusal of those is covered by tests.
- **An AI agent (MCP) can buy the report through the existing 402 flow:** HTTP 402 + shielded payment with the order code in the memo + MCP tools. `python -m tools.mcp_agent` gives Claude or any MCP client `request_report`, `pay_order` and `fetch_report` on top of the buyer above; `python -m tools agent-buy --sim` (offline) or `--url ... --wallet-url ...` (testnet) adds what an unattended agent needs: it pays only the pinned address in [agent-pins.json](docs/agent-pins.json), within a cap, and a ledger never pays one order twice. Live on testnet: tx `c21c12e0…782d`, 402 to 200 in 60 s ([AGENT_402.md](docs/AGENT_402.md)).
- **When a model provider is down:** if Overpay answers `upstream_unavailable`, the service orders the same report from the next of 4 more models, each with its own idempotency key, and records every refusal. The default chain is 5 models (`OVERPAY_MODELS` in core/inference.py). On 20.12 Overpay refused all 9 test orders, on 7 different models from 6 providers (the record lists them), with `upstream_unavailable`, 0 cents charged ([docs/runs/overpay-upstream-2026-12-20.txt](docs/runs/overpay-upstream-2026-12-20.txt)).
- **A fund does not need to understand crypto:** [`#/no-crypto`](https://ashyq-qor.pages.dev/#/no-crypto) explains what the fund and the donor do, in kk / ru / en; every ZEC amount on a fund page shows tenge at a dated rate.

> **Overpay outage, 20 Dec 2026, now over.** Every Overpay inference order we placed was rejected with `upstream_unavailable`, on every model we tried, from our first recorded order at 01:06 UTC to the probe at 10:22 UTC. During the outage our service delivered no AI-written report and spent no Overpay credit (0 cents in every order); a paid order got the fact-checked template text of the same audit instead, with the rejection noted. Overpay was back by 15:36 UTC; mainnet sales 3 and 4 at 16:11 UTC got model text, and the probe at 17:15 UTC delivered on openai/gpt-5-mini for 0.5176 cents. Probe history: [docs/runs/overpay-outage-2026-12-20.txt](docs/runs/overpay-outage-2026-12-20.txt); probe again with `python -m tools overpay-status` (needs a key, never printed) or read the last probe offline with `python -m tools overpay-status --check`.

### Test the Overpay integration yourself

Never paste a key into a file or an issue: set it in your shell only. No output below prints it.

**(a) Offline, no key, free.** The whole order loop on a simulated chain, and the Overpay client against a stubbed Overpay server (order, poll, idempotency key, next model on `upstream_unavailable`, the fact guard, the spend caps):

```bash
python -m tools paidreport demo --backend overpay      # no OVERPAY_API_KEY: says so, delivers the template, 0 cents
python -m pytest -q tests/test_paid_report.py tests/test_overpay_fallback.py tests/test_demo_budget.py
python -m tools paidreport prompt --lang en            # the exact text a paid report sends to the model
```

```text
model: overpay (overpay backend not configured: set OVERPAY_API_KEY); session AI budget 5 US cents, each Overpay call holds at most 5 cents
  delivered        F7P5FPHNZK  template via overpay, AI cost 0.0 cents
  duplicate        F7P5FPHNZK b4b099bf182f already delivered; kept, no refund
27 passed in 7.60s
```

It proves the flow (payment with the memo, one confirmation, one order per payment, a second payment orders nothing) and the client's protocol; it does not prove Overpay answers today.

**(b) With your own Overpay key and a spend limit.** The same demo orders one real report from Overpay (simulated chain, no ZEC):

```bash
export OVERPAY_API_KEY=...                                       # yours; PowerShell: $env:OVERPAY_API_KEY="..."
python -m tools paidreport demo --backend overpay --max-spend-cents 5
```

`--max-spend-cents` (default 5) is the budget of the session: each Overpay order holds at most that many cents (`OVERPAY_MAX_CENTS` lowered to it), and no further model call is made once the charges reach it, so the session can pass it by one call at most. Expected: `delivered ... model via overpay, AI cost ... cents` (0.47 cents on average, 0.85 at most, per `python -m tools economics`; the 5-cent hold is released), then the reworded report and `books ... AI cost ... cents`. Optional: `OVERPAY_MODEL`, `OVERPAY_MODELS`, `OVERPAY_LISTING_ID`, `OVERPAY_BASE_URL`. One real probe of five models with nothing else: `python -m tools overpay-status` (0 cents when rejected). The long-running service has its own cap per UTC day, required on mainnet: `python -m tools paidreport serve --daily-cap-cents 50` (or `PAID_REPORTS_DAILY_CAP_CENTS`). $5 of Overpay credit covers roughly 590 to 1,000 reports at these prices.

**(c) Pay 0.001 ZEC to our mainnet service.** It runs receive-only on the author's computer; there is no public address to copy and no self-serve quote. Open an issue asking for a mainnet quote: the author runs `python -m tools paidreport quote <campaign> --lang en` (for example `auyl-mektep` or `baspana-almaty`) and sends you a fresh address, the memo `AQ1 RPT <campaign> <lang> <your order code>` with a new 10-character code made for you, and a ZIP 321 link. Pay from any shielded wallet; after one confirmation the service delivers on its own, and the txid joins the public books ([#/books](https://ashyq-qor.pages.dev/#/books)). Never reuse an order code you see anywhere: a code that was already delivered is kept as `duplicate`, with no new report and no refund. What a quote looks like (simulated chain, DEMO address, never pay it):

```bash
python -m tools paidreport quote auyl-mektep --lang en
```

```text
nonce:   BPKQ2M91V4
amount:  0.001 TAZ
address: utest1tqc8zc37s3ukc0d802…
memo:    AQ1 RPT auyl-mektep en BPKQ2M91V4
link:    zcash:utest1tqc8zc37…?amount=0.001&memo=QVExIFJQVCBhdXlsLW1la3RlcCBlbiBCUEtRMk05MVY0
```

**(d) When Overpay is down.** A paid order still gets its report: on `upstream_unavailable` the next of 4 more models (5 in all) is tried, and when all refuse the fact-checked template of the same audit is delivered with the rejection noted, 0 cents charged. That is how the second mainnet sale (20 Dec 2026, tx `1bbac18f…9620`) was delivered. Offline: `python -m tools scenarios overpay-down` (`SCENARIOS PASS 1/1`); the last real probe: `python -m tools overpay-status --check` (it exits 1 when the last probe was rejected, 0 when it delivered; the probes until 10:22 UTC said `rejected ... upstream_unavailable ... 0 cents` on 5 models, the one at 17:15 UTC `delivered on openai/gpt-5-mini`, 0.5176 cents); the day's record: [docs/runs/overpay-outage-2026-12-20.txt](docs/runs/overpay-outage-2026-12-20.txt).

**Next to SauronAI** ("agentic commerce on Zcash and Overpay": a shop, product search by a phrase, wallet top-up). We compare with their public post only: we did not find their repository, so we could not run their code.

| | Ashyq Qor (this repository) | SauronAI (from their post) |
|---|---|---|
| What is sold | one paid report: a fund's audit in plain words | goods from a shop, found by a phrase |
| Paid orders handled with no person | 88 testnet orders by the autopilot ([run](docs/runs/autopilot-x10-2026-12-20.txt)) | not stated |
| Mainnet | four sales, three written by a model via Overpay: 19 Dec 2026, tx [`5161a2d6…7a2a`](https://cipherscan.app/tx/5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a), delivered in 15 s; 20 Dec 2026, tx [`1bbac18f…9620`](https://cipherscan.app/tx/1bbac18f95c936e0869995f0db4c66aac55b49c9471c527e8c60e5ee1ccf9620), template report during the Overpay outage; 20 Dec 2026, txs [`c9ec1c0e…e8f4`](https://cipherscan.app/tx/c9ec1c0ed871300e9a76a8de12054dd0f3b5a9bd9549ab945ef72371821de8f4) and [`7d34a476…7682`](https://cipherscan.app/tx/7d34a476ca78139e7a3810b643d7a10917b6f43fcea774baf423eccaea2f7682), model via Overpay | not stated |
| Payment outcomes | 13 outcomes, each with a test (`tests/test_payment_outcomes.py`) | not stated |
| Spending limit for the AI | daily AI spend cap in cents, required on mainnet | not stated |
| Wallet top-up | Overpay credits reloaded from earned ZEC up to the signature (`python -m tools autoreload`) | top-up is part of their flow |
| Where they are stronger | | a shop for an end buyer, with product search; we sell one product to one kind of buyer |

> **What is proven, and what is not.**
> *Proven:* on public testnet, a fresh fund's books recount from its viewing key (<!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n-->, [LIVE_RUN.md](docs/LIVE_RUN.md)) and a quarterly round passes 14/14; on mainnet, four paid reports were sold and delivered by the server on its own, three of them written by a model via Overpay.
> *Not proven:* testnet coins have no market value, so testnet "self-funding" is arithmetic; mainnet so far is four sales (two bought by the project owner), and the reload of Overpay credits from earned ZEC runs by itself up to the signature: on mainnet a person still signs it, because the service's wallet is receive-only. In the default (pseudonymous) mode a vote is public with its donor code; the club's anonymous mode (blind signatures, RFC 9474) hides who cast a ballot, but the running count stays public, the issuer can sign unlogged tokens up to the members who did not vote, and its live rounds used one test wallet ([ANON_VOTE.md](docs/ANON_VOTE.md#what-is-not-solved)). No real fund has adopted this yet: every live donor and vote came from our own wallets. Steps 2 and 3 of the path (Unstoppable KZ, Zingo × ZNS) are separate submissions, not claimed here.

**Five tools, one path:** [ashyq-qor.pages.dev/#/ecosystem](https://ashyq-qor.pages.dev/#/ecosystem) shows zip321-kit, Unstoppable KZ, Zingo × ZNS, Ashyq Qor and Mör in path order, with what each proves and which are separate submissions; every shared memo and file format with its spec and test vectors: [ECOSYSTEM.md](docs/ECOSYSTEM.md).

### The path of one donation

![The path of one donation as a gold thread: zip321-kit, Unstoppable KZ, Zingo × ZNS, Ashyq Qor, Mör](docs/path-of-money.svg)

**Live, on testnet:** a donation paid by scanning the fund's ZIP-321 link in Unstoppable KZ (tx 37dad241…, block 4763020), checked first in Zingo × ZNS, seen by the fund's viewing key and sealed by Mör (tx 664ba365…, block 4763093): `python -m tools path --live docs/runs/path-live.json` ([docs/PATH_LIVE.md](docs/PATH_LIVE.md)).

<div align="center">

[![CI](https://github.com/waynescript1-ctrl/ashyq-qor/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml) ![tests: 2599 passed](https://img.shields.io/badge/tests-2599%20passed-2ea44f) ![own red team: 0 of 41 attacks accepted](https://img.shields.io/badge/own%20red%20team-0%20of%2041%20accepted-2ea44f) ![network: Zcash testnet](https://img.shields.io/badge/network-Zcash%20testnet-f4b728) ![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab) [![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

The future this builds toward, step by step: [FUTURE.md](docs/FUTURE.md); what an adopter gets, pays and earns: [ADOPTER_VALUE.md](docs/ADOPTER_VALUE.md).
Compared row by row with six projects of the same week, and where they are stronger: [PRIOR_ART.md](docs/PRIOR_ART.md#projects-of-the-same-week-read-20-dec-2026); who it fits in Kazakhstan: [WHO_IT_IS_FOR.md](docs/WHO_IT_IS_FOR.md).

## At a glance

| Area | Short answer | Evidence |
|---|---|---|
| Functionality | Donate, vote, spend and recount work on public testnet (run 2) and offline; paid reports were paid and delivered live; a club vote and a participatory budget ran live on testnet in run 6 (four members, one member one vote) and show on the page `#/club` (one member one vote next to the weighted count) | [LIVE_RUN.md](docs/LIVE_RUN.md), [OVERPAY.md](docs/OVERPAY.md), [CLUB_VOTING.md](docs/CLUB_VOTING.md), `python -m tools quickstart` |
| Use of Zcash | Shielded payments, encrypted memos (donor code, vote, receipt, proposal anchor, report order), a published unified full viewing key (ZIP-316), ZIP-321 links, optional Zcash names; ZEC pays for inference | [3. Zcash Integration](#3-zcash-integration), [CONTRACT.md](CONTRACT.md) |
| Usefulness and creativity | Hidden givers, open books and donor voting at once; proposals with conflict-of-interest disclosure, milestones, arguments for and against and what follows either way; a Compare page; Zcash's coinholder tallies cross-checked across 14 vote servers; a service that pays its own AI bill in ZEC | [2. Project Description](#2-project-description), [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
| Privacy and security | Who sees what, per party; every claim with the test that breaks if it stops being true; the server holds no spending key; pseudonymous mode: each vote visible with its donor code; anonymous club mode (RFC 9474 blind signatures): no code on the ballot, limits listed | [THREAT_MODEL.md](docs/THREAT_MODEL.md#who-sees-what), [claims and tests](docs/THREAT_MODEL.md#claims-and-proofs), [ANON_VOTE.md](docs/ANON_VOTE.md#what-is-not-solved) |
| Governance rules | Every rule the core enforces, the attack it stops, the test that proves it and the testnet tx where it fired (or "offline only") | [RULES_MAP.md](docs/RULES_MAP.md) |
| Code and docs | <!--n:tests_passed-->2599<!--/n--> tests, CI on Ubuntu and Windows, every README number generated, a newcomer's timed run | [6. Testing](#6-testing), [REVIEWER_RUN.md](docs/REVIEWER_RUN.md), [FOR_REVIEWERS.md](docs/FOR_REVIEWERS.md) |

Most of the project was built before the event, which the rules allow; [what was built when](#work-before-the-event-and-during-it).

## Contents

[Quickstart](#quickstart-about-1-to-15-minutes) · [Two entries](#two-entries-in-one-repository) · [At a glance](#at-a-glance) · [1. Team](#1-team) · [2. Project Description](#2-project-description) · [3. Zcash Integration](#3-zcash-integration) · [4. Installation](#4-installation) · [5. Running the Project](#5-running-the-project) · [6. Testing](#6-testing) · [Check it yourself](#check-it-yourself) · [7. Project Limitations](#7-project-limitations) · [8. Demo](#8-demo) · [Before and during the event](#work-before-the-event-and-during-it) · [AI tools](#use-of-ai-tools) · [Licenses](#third-party-code-and-licenses) · [In detail](docs/DETAILS.md) · [All docs](docs/README.md)

## 1. Team

- Name: Begzat Amangeldi
  - Role: sole author: product, Zcash integration (zecd watch-only wallet, regtest and testnet stack), backend, governance, web page, Telegram bot, paid reports, documentation, the Unstoppable patches

The project is built by one person. Commits signed "Wayne (laptop)" come from a second computer of the same author, not from another person; pull requests #5 to #11 were merged on GitHub by the account waynescript2-ctrl.

## 2. Project Description

### What problem does your project solve?

Zcash already spends community money by vote, and the hard part is proving that what was paid is what was voted. Since NU6 a share of every block goes into a protocol lockbox that, in [ZIP 2001](https://zips.z.cash/zip-2001)'s words, has "no way to withdraw"; [ZIP 271](https://zips.z.cash/zip-0271) then moved 78,750 ZEC to a 2-of-3 transparent multisig whose keyholders pay the grants coinholders approve each quarter ([ZIP 1016](https://zips.z.cash/zip-1016)). The ballots are counted outside the main chain, and nothing on chain ties a payout to its vote or to a delivered milestone. Voters say they lack time to review every proposal; in the first quarterly round some proposals drew only a few ballots ([forum](https://forum.zcashcommunity.com/t/polling-closed-coinholder-directed-retroactive-grants-program-q4-round/53110)). We read those ZIPs and the poll threads from 2020 to 2026 ([ZCASH_GOVERNANCE_CASE.md](docs/ZCASH_GOVERNANCE_CASE.md)) and built the same loop at the size of one fund: proposal hash pinned on chain, votes in shielded memos, spends that name the proposal and milestone, and a recount anyone can run with the viewing key. Our own testnet runs found two real counting bugs (a duplicated row doubled a vote; a same-block copy could take a vote), both fixed with tests.

The same gap hurts small collections at home. Charity collections (medical treatment, animal shelters, village schools) attract fraud because donors cannot see where the money goes. A bank transfer to a personal card shows the organiser the donor's full name and still proves nothing about spending. Even an honest organiser decides alone what to spend on.

Donors want three things that normally conflict: the fund's books are public, the donor stays private, and donors have a say in spending.

**Zcash's governance pain points:** a payout tied to its vote and milestones with a format are solved at fund scale; recounting without trusting the counter and voting from any wallet are solved by the viewing key and ZIP-321 memos; self-dealing is mostly caught, binding results and large holders only partly; ballot secrecy is partly solved: in the default mode votes are pseudonymous (visible with the donor code); the club's anonymous mode unlinks a ballot from its member with RSA blind signatures (RFC 9474, live on testnet), but it does not hide the running count, has no receipt-freeness and trusts the issuer not to stuff up to the unused tokens ([ANON_VOTE.md](docs/ANON_VOTE.md#what-is-not-solved)). Each row with how to check it: [DETAILS.md](docs/DETAILS.md#zcashs-governance-pain-points).

### Who is it for?

- Small foundations, volunteer groups, community collections and student clubs that want to prove they spend honestly.
- Donors who want to check that their payment arrived and vote on spending without publishing their name or wallet.
- Journalists, other donors and auditors who want to verify a fund's books and a vote's result without trusting its operator.

### How does it work?

1. **Request.** The donor opens a campaign (web page or Telegram bot). The browser makes a random 16-character vote key and derives an 8-character donor code from it (PBKDF2, `core/votekey.py`, `web/votekey.js`). The page shows a ZIP-321 link and QR with the fund's address, the amount and the memo `AQ1|<campaign>|<donor_code>`. The server never sees the vote key.
2. **Pay.** The donor scans the QR in a Zcash wallet and sends a shielded payment. Only the amount and the memo reach the fund.
3. **Detect.** A watch-only zecd wallet, created from the fund's viewing key (UFVK), sees the incoming note and its memo. The API polls it and stores rows in SQLite (idempotent, reorg-safe).
4. **Publish.** The page lists raised, spent and balance, every donation (amount, time, masked donor code) and every spend with its receipt memo.
5. **Decide.** The fund publishes a spend proposal (title, amount, recipient, deadline block, optional conflict-of-interest disclosure and milestones) and pins its sha256 on chain in a self-transfer memo. A donor votes with a 0.0001 ZEC payment whose memo names the proposal, the donor code, yes or no, and the next key of the vote-key chain. Weight is that code's confirmed donations before the deadline; the last valid vote of a code counts. `#/c/<slug>/compare` sets proposals side by side with spending over time.
6. **Spend.** The fund spends from its own wallet, not our server, with a memo that names the proposal (and milestone) and gives a receipt. The page flags a spend that was not approved, came before the result was final, or exceeds the approved amount.
7. **Verify.** The donor finds their donation by code. Anyone imports the published UFVK with its birthday height into their own wallet and gets the same list and the same tally (`python -m core.governance proposals.json`). For a plain-words summary, anyone can buy a paid AI report (`#/ai`) in ZEC.

**Why a vote key.** Donor codes are visible to everyone who holds the viewing key, so a code alone cannot authorise a vote. Each vote reveals the next key of a hash chain derived from the secret vote key. A revealed key cannot be reused or extended by anyone else, so copied votes are ignored (`stale_key`), and the donor can change their vote. Memo formats: [CONTRACT.md](CONTRACT.md#vote-keys-corevotekeypy). Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Related projects: [docs/PRIOR_ART.md](docs/PRIOR_ART.md).

**Vote attacks, run against the counting code.** `python -m tools vote-attacks` runs <!--n:vote_attacks_total-->23<!--/n--> named attacks on donor voting (ballot stuffing, double vote, a vote heavier than the donation, ballots replayed across proposals and rounds, a forged blind signature, ballots before and after the window, a vote memo on a transparent receive, a tampered published tally, a payout against the vote, an edited proposal text) and catches <!--n:vote_attacks_caught-->23<!--/n-->, each with the check that caught it; <!--n:vote_attacks_honest-->5<!--/n--> honest cases still count. Building it found two gaps, now fixed with tests ([VOTE_ATTACKS.md](docs/VOTE_ATTACKS.md)).

### What is new

The giver is never named (a donor code, not a person), yet the books are open and donors vote, weighted by what they gave. Each donation is a thread in a felt carpet (*текемет*): the threads are visible, the weavers are not, and you find your own thread by your code. ECC's viewing-key essay suggests a charity may publish its key; Monero's General Fund shows incoming funds; zecdonations has campaign pages. None has donor codes, spend receipts tied to voted proposals and a recount tool ([PRIOR_ART.md](docs/PRIOR_ART.md)).

### The proof

Real runs on public Zcash testnet and four sales on mainnet, 19 and 20 Dec 2026 (full list with every txid: [DETAILS.md](docs/DETAILS.md#the-proof-in-full)):

- **Audit:** <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n--> from a throwaway watch-only wallet, with zero flagged spends.
- **A quarterly round under ZIP 1016-style rules, live:** 11 transactions, quarterly audit PASS 14/14 ([LIVE_ROUND.md](docs/LIVE_ROUND.md); review window shortened to 8 blocks, our own wallets).
- **Zcash's own grants:** 40 Zcash Community Grants from public data, read by the same milestone rules; the output is questions a reader can check, not findings about any grantee ([zcg_replay/REPORT.md](docs/zcg_replay/REPORT.md)).
- **Paid reports:** three 0.001 TAZ payments delivered with Overpay inference on testnet, and four mainnet sales delivered by the receive-only service on its own: tx `5161a2d6…7a2a` (block 3,693,463) in 15 seconds with model text, tx `1bbac18f…9620` (block 3,696,446) with the checked template while Overpay was down, and txs `c9ec1c0e…e8f4` (block 3,697,228) and `7d34a476…7682` (block 3,697,231) with model text via Overpay ([OVERPAY.md](docs/OVERPAY.md)).
- **Sealed outputs:** the fund seals its quarterly report, books and delivered reports in one Mör batch per period ([SEALING.md](docs/SEALING.md)).
- **Payouts cite the last seal:** optional campaign rule `payout_needs_period_seal`: after a reporting period ends, every payout must end its memo with `SEAL:<seal txid>:<manifest root>` of that period's Mör seal, mined before the payout; otherwise `paid_without_period_seal` ([SEALING.md](docs/SEALING.md#payouts-cite-the-last-seal)).
- **Donor wishes, report by default:** fund directors told us donor voting on spending is not for them, so a fund now runs as a report by default (voting is an option it turns on); a donor may add a wish `#med` to the donation memo, and the page shows what donors wished for next to what was spent. Live on testnet: 5 donations and 1 spend, summary recomputed with `python -m tools wishes` ([WISHES.md](docs/WISHES.md)).
- **Live run 3, testnet:** reviewers drawn from a block hash, sealed opinions revealed, a payout disputed and held, released only by a committee resolution sealed with Mör; audit PASS 13/13 ([docs/LIVE_RUN_3.md](docs/LIVE_RUN_3.md)).
- **Live run 4, testnet:** sealed donor votes (`secret_ballot`): two commitments opened after the deadline and counted, a plain vote and a forged reveal flagged and not counted, one payout after the reveal window; audit PASS 10/10 ([docs/LIVE_RUN_4.md](docs/LIVE_RUN_4.md)).
- **Live run 5, testnet:** seven votes the tally must not count, sent on purpose (a replaced vote, a copied memo, a code that never donated, a wrong key, an unpublished proposal, another campaign, after the deadline), and a majority yes that misses the 80 % quorum, so no decision and no payout; audit PASS 8/8 ([docs/LIVE_RUN_5.md](docs/LIVE_RUN_5.md)).
- **Live run 6, testnet:** a student club of four equal members votes one member one vote on three budget lines and `python -m tools club live` splits the budget from the chain (shown on `#/club`, demo kept); the funded line is paid only with a 2-of-3 FROST authorization of exactly that payout, after refusals with no authorization, one signer and a wrong amount sent nothing; audit PASS 21/21 lists the authorization next to the payout txid. The on-chain spend is still signed by one wallet key ([docs/LIVE_RUN_6.md](docs/LIVE_RUN_6.md)).
- **Grant escrow, testnet:** a milestone held in a 2-of-3 FROST safe of fund, grantee and an arbiter seat: M1 released by fund + grantee (tx `096d93d6…0f60`, block 4765942), M2 disputed, the arbiter drawn by lot from the hash of block 4765944 named in advance, refund signed by that arbiter seat + fund (tx `a1ba5f2e…1558`, block 4765949); all shares on one machine; idea from ZBOND (`python -m tools frost escrow check`, [docs/ESCROW.md](docs/ESCROW.md)).
- **Run 1 (17 Dec 2026) found a mistake:** its spend was paid before the result was final and its audit still passed. The rules now flag such a spend ([LIVE_RUN_1.md](docs/LIVE_RUN_1.md)).

Offline: <!--n:tests_passed-->2599<!--/n--> tests pass; the authors' red team tries <!--n:redteam_total-->41<!--/n--> attacks and <!--n:redteam_accepted-->0<!--/n--> are accepted; the recount on the demo chain ends <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->. The red team and the audit script are written by the authors: this is self-review.

Three ways to see it: the static replay of run 2 (online at [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev/), or build it: `python -m tools snapshot --chain replay`, then open `dist/snapshot-live2/index.html`, [PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md#replay-of-the-second-live-run)); the offline demo (`python -m tools quickstart`); or your own wallet with the fund's key `infra/fund2.ufvk.txt` and start block `infra/fund2.birthday.txt` ([INDEPENDENT_VERIFICATION.md](docs/INDEPENDENT_VERIFICATION.md)). A five-minute path: [FOR_REVIEWERS.md](docs/FOR_REVIEWERS.md).

All claimed transactions in one step: `python -m tools txids` finds every txid named in the README and docs and looks each up on CipherScan's public API, with no key and no wallet: **<!--n:txids_onchain-->184 of 184 found on chain (180 testnet, 4 mainnet)<!--/n-->** on 20 Dec 2026 (record [docs/runs/txids-2026-12-20.json](docs/runs/txids-2026-12-20.json); the command writes its result to the system temp folder, so the working copy stays clean, and `--record` rewrites the dated record, [how](docs/INDEPENDENT_VERIFICATION.md#d-every-claimed-transaction-in-one-step)).

## 3. Zcash Integration

### How does your project use or contribute to Zcash?

Zcash is the product, not a payment add-on. Public books and private donors at the same time need shielded notes plus viewing keys:

- **Shielded payments** hide the donor's address, balance and other activity.
- **Encrypted memos** carry the donor code (incoming), the receipt (outgoing), the vote, the proposal anchor and the paid-report order, so the ledger describes itself and needs no off-chain database to be trusted.
- **A full viewing key (UFVK), watch-only.** It contains the outgoing viewing key, so spends and their memos are visible too. An incoming-only key would hide the spending side.
- **ZIP-321 payment links** put address, amount and memo into one QR, so donors cannot mistype the memo. The amount counted is the one on the chain, not the one in the link.
- **ZEC as revenue.** The paid report turns a ZEC payment into an Overpay inference order and keeps books of both ([OVERPAY.md](docs/OVERPAY.md)).
- **Every cent visible.** `#/books` shows for every paid order what Overpay held, charged and released and the margin against the ZEC paid, with a total row per day; `#/ai` shows the exact prompt a paid report sends to the model, built offline by the same code, with no donor data, addresses or keys in it (`python -m tools paidreport prompt`).
- **Credits from earned ZEC.** `python -m tools treasury` writes a capped, idempotent Overpay reload request (ZIP-321 link, never more than earned) that the treasurer pays from their own wallet; the server holds no spending key, and `--confirm <txid>` checks the payment on chain or marks it unverified ([docs/OVERPAY.md](docs/OVERPAY.md#credits-from-earned-zec)).

### Why Zcash

Only here do donor privacy and an open treasury hold together by mathematics instead of a promise: shielded notes hide the giver, and a viewing key decrypts one account's notes in both directions, with memos. A transparent chain would expose donors; a privacy coin without full viewing keys could not show the spending side. NU5 (2022) brought Orchard and unified viewing keys (ZIP-316), which this project publishes. On today's testnet (NU8) payments to Orchard receivers land in the Ironwood pool introduced in 2026 ([report](https://www.theblock.co/news/ecosystems/2026-07-28-zcash-ironwood-upgrade-launching-new-shielded-pool-after-orchard-vulnerability-409934)).

### Which Zcash tools, libraries or protocols does it use?

| Item | Use |
|---|---|
| ZIP-321 (payment request URIs) | `zcash:` links with `amount` and base64url `memo`; always single-recipient, because some wallets pay only the first recipient (`core/zip321.py`, `core/requests.py`) |
| Zcash names (ZNS) | optional `zns_name` per campaign: the audit checks that it points to the published address, is not expired and the resolver uses the pinned registry key (`core/zns.py`) |
| ZIP-316 (unified addresses, UFVK) | One diversified address per campaign; the published viewing key |
| Shielded memos (512 bytes) | `AQ1\|...` donation, spend, vote and anchor formats and `AQ1 RPT` report orders, see [CONTRACT.md](CONTRACT.md) |
| zecd 0.11.0-rc1 | Watch-only wallet from the UFVK, lists both directions with memos (`core/chain_zecd.py`, `infra/`); also the fund and donor wallets in the demo and regtest |
| testnet.zec.rocks (lightwalletd) | Chain data source on testnet |
| zebra 8.0.0 | Private regtest chain for the end-to-end run (`infra/regtest/run_regtest.py`) |

### What information remains private?

- **Who donated or voted.** No name, phone, account or wallet address is stored with a donation. The donor code comes from a random vote key that stays with the donor.
- **The donor's wallet.** The fund's viewing key reveals nothing about the donor's other transactions or balance.
- **The fund's spending key.** It never touches the server; the watch-only wallet refuses to send (`-4 Private keys are disabled`).
- **What Overpay gets.** Only the public template text of one campaign: no donor codes, txids, vote keys, viewing key or report code ([THREAT_MODEL.md](docs/THREAT_MODEL.md#what-we-do-not-protect-against)).

### Who can access this information?

- **Everyone with the viewing key or the page:** every donation's amount, block and memo (donor code, optional short text); every vote (code, choice, weight; in the club's anonymous mode only the choice and a blind-signed token, no code: [docs/ANON_VOTE.md](docs/ANON_VOTE.md)); every spend's amount, receipt memo and block; the balance.
- **The donor only:** the link between their donor code and themselves, and their vote key.
- **The operator of the web server and bot:** request timing and IP addresses at the moment of a request; the bot keeps `chat ↔ donor code` until it has sent the "received" message. No access logs are written. Per party and per data item: [THREAT_MODEL.md](docs/THREAT_MODEL.md#who-sees-what), [PRIVACY.md](PRIVACY.md), [docs/DATA.md](docs/DATA.md).
- **What the network enforces and what you trust the operator for**, and the price of a published key (it is permanent and cannot be revoked): [DETAILS.md](docs/DETAILS.md#what-the-network-enforces-what-you-trust-us-for-and-what-it-costs), [TRUST.md](docs/TRUST.md).

### Contributing back to the ecosystem

- **Upstream pull requests** to Unstoppable Wallet: [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) reads the ZIP-321 memo, label and message from `zcash:` links; [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081) removes an unused memo decoder. Both open, not merged. Background and screenshots: [docs/UNSTOPPABLE_FIXES.md](docs/UNSTOPPABLE_FIXES.md).
- **ZIP 321 erratum, proposed upstream:** [zcash/zips#1604](https://github.com/zcash/zips/pull/1604) fixes the second `req-asset` value in the multi-asset example (99 characters instead of 100, decoding to 198 800 units instead of 250 000).
- **Built to be adopted:** [ARCHITECTURE.md](docs/ARCHITECTURE.md) and [INTEGRATE.md](docs/INTEGRATE.md) (a wallet, a grant program under ZIP 1016 rules, a charity or club); 10 findings from building on Zcash in [ECOSYSTEM_FINDINGS.md](docs/ECOSYSTEM_FINDINGS.md); the memo format, vote keys and tally rules as a ZIP-style draft (not submitted) with test vectors that `tests/test_zip_draft_vectors.py` keeps in step with the code ([ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md)).

## 4. Installation

### Quick start

Offline, no Docker, no keys. Python 3.12+ and Git. Make a virtual environment and step into it first, so that every command below runs as written in the same shell:

```bash
# Ubuntu / Debian / macOS
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor
cd ashyq-qor
python3 -m venv .venv
. .venv/bin/activate
python -m tools quickstart
```

```powershell
# Windows (PowerShell; in Git Bash activate with  . .venv/Scripts/activate)
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor
cd ashyq-qor
python -m venv .venv
.venv\Scripts\Activate.ps1          # if scripts are disabled: Set-ExecutionPolicy -Scope Process Bypass
python -m tools quickstart
```

After activation `python` is the venv's Python on every OS. `quickstart` installs `requirements-dev.txt` into it, walks the main feature on a fresh demo chain (create a campaign, donate, vote, spend after the result is final, recount: PASS or FAIL per number), checks the run-2 evidence (crosscheck MATCH 6 of 6, the static replay in `dist/snapshot-live2/`) and runs a quick subset of the tests: about 1 to 1.5 minutes on a laptop, first install included (68 s and 86 s in two runs on 20 Dec 2026). Then it **starts a local server and prints its URL** (the first free port from 8000): open that URL in a browser; the terminal stays busy until you press Ctrl+C. `python -m tools quickstart --no-serve` stops before the server. Run outside a venv, it makes `.venv` itself and tells you to activate it before the next commands. Then try:

```bash
python -m tools club demo --lang en      # a student club vote on DEMO DATA, ends AUDIT PASS 16/16
python -m tools club budget --lang en    # participatory budget: three proposals, one budget
python -m tools paidreport demo          # the paid report on the demo chain (no model: the template text)
python -m tools crosscheck docs/runs/live-run-2.audit.json docs/runs/live-run-2.wallet-export.json   # run 2 against the wallet's own list: MATCH 6 of 6
```

On a phone or without Python: open the page and install it as an app (Android, iOS, Windows, macOS, Linux; the last public numbers stay readable offline): [docs/DEVICES.md](docs/DEVICES.md).

If `python3 -m venv` fails on Debian or Ubuntu, run `sudo apt install python3-venv` first. A two-minute walkthrough of the page: [docs/TRY_IT.md](docs/TRY_IT.md). Running a fund of your own: open `#/start` on the page.

**Earlier checks.** The whole flow passes end to end on a private regtest chain with real zecd wallets and zebra 8.0.0 ([log](infra/README.md#works)), and a recount from only the published viewing key passed on public testnet (13/13 at block 4,754,128). Category: Governance & Coordination. Network: the fund runs on Zcash testnet; the receive-only paid-report service also ran on mainnet (four sales).

### Step by step

- Prerequisites:
  - Python 3.12+ and Git
  - Node.js 18+ (optional: only for the page-rendering and in-browser verify tests, skipped without it)
  - Docker (only for the live testnet stack and the regtest run)
  - For a live testnet payment: a Zcash testnet wallet (zecd, Zingo, Zodl) with test coins (TAZ)
  - For live paid reports: an Overpay API key (`OVERPAY_API_KEY`)
- Dependencies: `requirements.txt` (FastAPI, uvicorn, pydantic, qrcode[pil], aiogram, aiohttp, multidict; exact pins); `requirements-dev.txt` adds pytest and httpx.
- Installation steps:

```bash
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor
cd ashyq-qor
python3 -m venv .venv             # Windows: python -m venv .venv
. .venv/bin/activate              # Git Bash: . .venv/Scripts/activate   PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

After activation `python` is the venv's Python on every OS; the commands below use it.

## 5. Running the Project

- Configuration requirements: none for the offline demo (`CHAIN=mock` is the default). The variables are listed in [CONTRACT.md](CONTRACT.md#api-api-json); paid reports add `PAID_REPORTS=1` and the Overpay variables in [docs/OVERPAY.md](docs/OVERPAY.md). `.env` files are git-ignored; no secret is needed to run the public page.
- Commands to run the project:

```bash
python -m tools quickstart                         # from a fresh clone: .venv, the main feature end to end, quick tests, demo on a free port
python -m tools doctor                             # is this machine ready (Python, deps, Docker, zecd, port, keys)
python -m tools demo                               # offline demo with DEMO DATA, payments complete by themselves
python -m api                                      # the same chain without autopay: http://127.0.0.1:8000
python -m bot --dry-run                            # the Telegram bot in the console, demo data
docker compose up --build                          # live testnet: watch-only zecd + the app, then open http://127.0.0.1:8000
```

Every `python -m tools <command>` has a `make <command>` twin (`make help` lists them). On Windows PowerShell set variables with `$env:MOCK_AUTOPAY=10; python -m api`. The ledger is kept in `data/ashyq.sqlite`; delete `data/` for a fresh demo. If port 8000 is taken, add `--port 8001`.

On testnet the watch-only wallet is created on first start from the public UFVK and its birthday and syncs through testnet.zec.rocks in about a minute. Campaigns and proposals come from `infra/fund.json`. The fund's spending wallet and a donor wallet are separate containers ([infra/README.md](infra/README.md)). The live paid-report commands: [docs/OVERPAY.md](docs/OVERPAY.md#live-run-needs-the-wallets-running).

## 6. Testing

### Check it yourself

Twenty questions a sceptical reviewer asks (a double vote, a vote after the deadline, a vote under someone else's code, a forged or other-round anonymous token, an amount written in a memo, an unconfirmed donation, a spend without approval or before the deadline, one FROST signature instead of two, a report file changed after its seal, a txid that does not exist, a replayed or underpaid report order, a payment to another address, a swapped ZIP 321 link, a hidden spend, a look-alike wish, voting in report mode, Overpay down), each with its answer, a command and the tests that break if the answer stops being true: [docs/SCENARIOS.md](docs/SCENARIOS.md).

```bash
python -m tools scenarios                # all twenty offline, one line each: SCENARIOS PASS 20/20
python -m tools verify-all               # the claimed txids on chain, both audits, path, buyer-guard record, separate recounts: VERIFY-ALL PASS
python -m tools report-check docs/examples/treasurer-report-padded.csv   # a treasurer's written report vs every outgoing payment: 1 inflated, 1 invented, 1 hidden caught (docs/REPORT_CHECK.md)
```

`python -m tools scenarios --live` adds the network checks (every claimed txid on a public explorer, a real Overpay probe); they are marked LIVE and are not part of the offline verdict.

- Steps to test the project:

```bash
python -m pytest -q                      # offline, about 12 min on one laptop core (ends with "N passed, M skipped")
python -m tools check                    # doctor, i18n, a11y, secret scan, independent audit, red team, tests: one PASS/FAIL
python -m tools verify-all               # every claimed txid on chain, both audits (24/24, 21/21), path, buyer-guard record, separate recounts (club, anonymous rounds): one PASS/FAIL, exit 1 on any FAIL
python -m tools verify-all --offline     # the same without network (txid format and links, not looked up): VERIFY-ALL PASS 7/7 in about 5 s
python -m tools retally                  # the club vote of live run 6 counted again by code that shares nothing with the app's tally
python -m tools retally anon             # the anonymous club round (blind-signed tokens, RFC 9474) counted again by separate code: RETALLY ANON PASS
python -m tools anonvote demo            # the anonymous mode offline on DEMO DATA: tokens, ballots, five rejected attacks
python -m tools overpay-status           # one real Overpay inference probe -> docs/runs/overpay-status.json, shown on #/ai (the key is never printed)
python -m tools pipeline                 # all of that plus coverage, bench, history scan, pip-audit, screenshots: docs/pipeline/REPORT.html
python infra/regtest/run_regtest.py      # private regtest chain in Docker, about 3 min
```

- Expected results: <!--n:tests_passed-->2599<!--/n--> passed, <!--n:tests_skipped-->2<!--/n--> skipped (an optional QR decode test that needs `pyzbar`, and the packaging test that installs into a fresh venv from the network, opt-in with `ASHYQ_PACKAGING_VENV=1`) when the browser extra is installed (`pip install playwright` and `python -m playwright install chromium`). A plain install from `requirements-dev.txt` also skips the <!--n:tests_browser-->14<!--/n--> browser tests, one more without `ffmpeg`, the Docker compose test without a working Docker CLI and seven tests that need [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) and [mor](https://github.com/waynescript1-ctrl/mor) cloned next to this repository, so it shows that many fewer passed (the skip count is lower than the sum: a skipped browser module is one line). A newcomer's measured run on Windows and Ubuntu: [docs/REVIEWER_RUN.md](docs/REVIEWER_RUN.md). The regtest run ends with `REGTEST E2E OK`. On the demo chain `python -m core.audit verify --mock` ends with <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->. Every privacy and security claim has a test that breaks if it stops being true: `tests/test_security_claims.py`, listed in [THREAT_MODEL.md](docs/THREAT_MODEL.md#claims-and-proofs).

Speed on one laptop core (<!--n:bench_os-->Windows 11<!--/n-->, Python <!--n:bench_python-->3.13<!--/n-->, `python -m tools bench`): syncing <!--n:bench_rows-->20,000<!--/n--> chain rows takes <!--n:bench_sync_s-->0.24<!--/n--> s. The page is <!--n:page_files-->14<!--/n--> files, <!--n:page_kb-->858<!--/n--> KB, with <!--n:page_third_party-->0<!--/n--> third-party requests. Every number in this README is regenerated by `python -m tools numbers`, and a test fails when one drifts. A command per claim: [docs/VERIFY.md](docs/VERIFY.md).

### The two sibling repositories

`python -m tools path` and `path --full` check step 1 (the ZIP 321 link) with [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit)'s own code and step 5 (the Mör seal) with [mor](https://github.com/waynescript1-ctrl/mor)'s verifier, and only when those repositories are found. Without zip321-kit, step 1 is SKIP (`path`) or NOT CHECKED (`path --full`: 4 PASS, 1 FAIL, 3 NOT CHECKED instead of 5 PASS, 1 FAIL, 2 NOT CHECKED); without mor, step 5 is checked by this repository's own RFC 9162 code and says so ("Mor repository not found"). Put them next to this clone:

```bash
cd ..
git clone https://github.com/waynescript1-ctrl/zip321-kit.git zip321-kit
git clone https://github.com/waynescript1-ctrl/mor.git mor
cd ashyq-qor
python -m tools path --full
```

or point to them with `ZIP321_KIT_DIR=<path>` and `MOR_DIR=<path>`. The search also looks next to every parent folder, so on a machine where the three repositories sit together higher up, a lone clone still finds them.

## 7. Project Limitations

**Works today:** the donation, vote, Compare, audit and AI report pages in kk / ru / en; six live testnet runs and a live quarterly round; paid AI reports on testnet (one bought by a script buyer over HTTP 402, [docs/runs/buyer-agent-testnet.txt](docs/runs/buyer-agent-testnet.txt)) and four mainnet sales; club voting and a participatory budget live on testnet (run 6, [docs/LIVE_RUN_6.md](docs/LIVE_RUN_6.md)), demo data as a fallback; detect, tally, flag and recount from the viewing key alone. **Not yet:** a hosted live app with a wallet behind it, review by anyone outside the authors, a fund on mainnet, threshold custody of the fund on chain (FROST gates the fund's payouts in our software and the fund wallet signs with one key; a separate 2-of-3 testnet account has two FROST-signed spends), an automatic mainnet signature for the Overpay reload (order and ZIP 321 link are automatic: `python -m tools autoreload`). The table: [DETAILS.md](docs/DETAILS.md#status-works-today-not-yet).

- Incomplete features:
  - Live testnet runs: run 1, run 2, the path of one donation ([docs/PATH_LIVE.md](docs/PATH_LIVE.md)), run 3 with a reviewer draw and a dispute ([docs/LIVE_RUN_3.md](docs/LIVE_RUN_3.md)), run 4 with sealed donor votes ([docs/LIVE_RUN_4.md](docs/LIVE_RUN_4.md)), run 5 with votes that must not count and a missed quorum ([docs/LIVE_RUN_5.md](docs/LIVE_RUN_5.md)) and run 6 with a club budget and a FROST-gated payout ([docs/LIVE_RUN_6.md](docs/LIVE_RUN_6.md)). Run 1 ([docs/LIVE_RUN_1.md](docs/LIVE_RUN_1.md)): its spend was mined before the vote result was final, which the current rules flag. Run 2 ([docs/LIVE_RUN.md](docs/LIVE_RUN.md)) was made under the finality rule and cross-checked against the same watch-only wallet's own list, not a second wallet.
  - Paid reports on testnet earn TAZ, which has no market value: "self-funding: yes" is computed at an assumed ZEC price. Refunds are out of scope; nothing is sent back.
  - Proposals are published by the fund in `infra/fund.json`. The on-chain anchor blocks approval only with `REQUIRE_ANCHOR=1`. Quorum is opt-in per proposal (`quorum_bps`). `infra/live.py spend` does not take a milestone yet.
  - A vote is a public mandate, not a multisig. A payout needs 2 of 3 treasurers' FROST signature over exactly that payout, on DEMO DATA (`python -m tools frost demo`, about 50 s, [docs/FROST.md](docs/FROST.md)) and once on testnet ([docs/LIVE_RUN_6.md](docs/LIVE_RUN_6.md)), where the fund wallet still signed the spend with one key. Separately, two testnet transactions from a 2-of-3 FROST account are signed on chain by the treasurers' shares, no single key exists for it (`python -m tools frost spend-check`, [docs/FROST.md](docs/FROST.md#on-chain-spend-2-of-3-frost-signs-the-transaction)); the fund itself has not moved there.
  - The check that an address belongs to the key needs the auditor's own zecd.
- Known issues and trust limits (details in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)):
  - **Network upgrades ([docs/NETWORK_UPGRADES.md](docs/NETWORK_UPGRADES.md)).** Testnet is on NU8; zecd 0.11.0-rc1 is a pre-release, and that it works with NU8 and Ironwood is verified only by our own live runs. No fund has run on main net; there, only the receive-only paid-report service has run, with four sales so far ([MAINNET.md](docs/MAINNET.md)).
  - **The fund runs on testnet; only the receive-only paid-report service ran on mainnet (four sales). No third-party audit.** Internal review: [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md). Reporting: [SECURITY.md](SECURITY.md). Spend receipts are self-reported.
  - **Votes are pseudonymous by default** (`secret_ballot` hides choices only until the deadline), cost 0.0001 ZEC plus the fee, and a donor can prove their vote to a buyer. The club's **anonymous mode** ([docs/ANON_VOTE.md](docs/ANON_VOTE.md)) hides which member cast a ballot, the issuer included (RSA blind signatures, RFC 9474, live on testnet with a separate recount); it does not hide the running count, and the issuer can sign unlogged tokens up to the number of members who did not vote. Vote keys are bearer secrets: losing one loses the vote, not the donation.
  - **Linkability.** A donor who reuses a code or writes identifying text links their own donations. With few donors, timing alone can identify someone.
  - **The fact guard compares sets of numbers**: a model answer that swaps two numbers already in the text passes; the template and the audit are published with every report.
  - **The UFVK is permanent and all-or-nothing, and has a birthday.** An auditor must import the UFVK with its birthday height; a wallet that starts scanning later shows nothing.

## 8. Demo

- Link to your video presentation: [2-minute demo](https://t.me/zcashkz/595/1744) (script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md))
- Link to your application (if available): a static copy of the page with frozen testnet data, [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev) (read-only: no wallet, no payments, no live AI); the full app runs locally in one command (`python -m tools quickstart`, or `docker compose up --build` on testnet)

## Existing work and AI assistance

Two parts below: what existed before the event and what was built during it ([Work before the event and during it](#work-before-the-event-and-during-it)), and how AI tools were used ([Use of AI tools](#use-of-ai-tools)).

## Work before the event and during it

Starting before the event was allowed if disclosed, so here it is plainly: **most of this project was built before Zcash Build Weekend** (from 16 Dec 2026). The last commit before the start (19 Dec 2026 11:00, UTC+5) is `fb6da7d`; that includes both live testnet runs, the crosscheck evidence and the replay of run 2. During the event: the paid AI report over Overpay (CLI, page, hands-off server, live payments and the first mainnet sale), club voting and the participatory budget, the Compare page, conflict-of-interest disclosure and milestones, claim-by-claim security tests, the same-block vote rule, the one-command quick start, the two upstream pull requests (opened on 19 Dec 2026, during the event) and this README. Summary: [docs/BUILD_LOG.md](docs/BUILD_LOG.md).

The full list, generated from `git log` and checked by a test (`python -m tools timeline --check`): [docs/TIMELINE.md](docs/TIMELINE.md).

## Use of AI tools

The code, tests and documentation in this repository were written with an AI coding assistant (Claude Code, Anthropic) working under the author's direction; this covers most of the code. The author chose the problem, the design and the Zcash features, ran every check described here (tests, regtest run, testnet runs, live paid reports), reviewed the results and asked for changes. Generated code was kept only after it passed the tests and the end-to-end runs. At run time the optional AI rewording uses a model through Overpay; its output is dropped unless it keeps every number of the audit.

## Third-party code and licenses

Runtime: FastAPI and Starlette (MIT, BSD-3-Clause), uvicorn (BSD-3-Clause), pydantic (MIT), qrcode and Pillow (BSD, MIT-CMU), aiogram (MIT), aiohttp and multidict (Apache-2.0); tests: pytest and httpx (MIT, BSD-3-Clause). The BIP-39 English word list (`bot/bip39_english.txt`, from bitcoin/bips) is used only to recognise pasted seed phrases. Fonts Golos Text and Literata: SIL OFL 1.1 (`web/fonts/OFL-*.txt`). zecd (zecrocks) and zebra (MIT / Apache-2.0) run as container images, not vendored. Overpay's inference API is a service under its own terms, no code. Full table: [DETAILS.md](docs/DETAILS.md#third-party-code-and-licenses).

Project license: MIT, see [LICENSE](LICENSE).

## What real funds told us

On 20 Dec 2026 we wrote to about 40 working charitable funds and shelters in Kazakhstan, saying plainly that this
is a learning project on testnet. Four answered; **none wants to accept ZEC**, and most declined. The reasons:
the law of Kazakhstan on digital assets and the risk to a fund's bank accounts; the fund, not donors, decides
what money is spent on; they already publish receipts and bank statements. Funds are not named and not quoted.

What we changed: for Kazakhstan the main path is now **tenge in the bank, Zcash only for the seal of the spending
report** (the seal of a spend record is step 5 of the full path, tx `a3f14616…`, block 4765291); report mode by
default with voting as a fund's option, and donor wishes instead of votes (in work as a separate change). Our
reading of the law, each objection with our answer and where to check it: [docs/FEEDBACK.md](docs/FEEDBACK.md).

## Where to grow: the project and Zcash

1. **Now:** `python -m tools path --full` (5 PASS, 1 FAIL that is Overpay's recorded upstream outage so the exit code is 0, 2 NOT CHECKED with zip321-kit and mor next to this repository; 4 PASS, 1 FAIL, 3 NOT CHECKED without them, see [the two sibling repositories](#the-two-sibling-repositories)) and `python -m tools verify-all --offline` check what is claimed.
2. **1 to 3 months:** tenge and seal for funds in Kazakhstan: bank statement, one spend record per payment, one Mör seal per month, a check button per line for donors; a testnet pilot with one fund (none has agreed yet).
3. **3 to 6 months:** the regulated path: a platform licensed in the AIFC, ZEC only on the side of donors abroad, the fund paid in tenge; only after a written legal opinion.
4. **6 to 12 months:** for Zcash: ZIP 321 checking, report sealing, FROST payout authorization and the anonymous vote as libraries; a read-only "fund report" view in wallets from a published viewing key; seal memos recognised by wallets; the fund memo draft opened on the forum.

Metrics with numbers, and the risks we have not solved (no demand yet, the law, who pays the seal's fee): [docs/ROADMAP.md](docs/ROADMAP.md).

## What's next

A crosscheck with a second, independent wallet; a dedicated mainnet account per fund; paid reports that load real Overpay credits; moving the fund itself to its FROST account ([docs/FROST.md](docs/FROST.md)); the audit in the browser. More: [FUTURE.md](docs/FUTURE.md). A picture tour, the live runs in full and every extra with its command: [docs/DETAILS.md](docs/DETAILS.md).

> «Адамшылықтың алды — махаббат, ғадаләт, сезім.»
> The beginning of being human is love, justice, feeling. (Abai, Qara sözder, Word 45; translation ours)

No passwords, keys, seed phrases or tokens are stored in this repository. The only keys here are the viewing keys of the two testnet funds (`infra/fund.ufvk.txt` = fund 1, run 1; `infra/fund2.ufvk.txt` = fund 2, run 2), which are public by design.
