# Ashyq Qor in detail

The long parts of the [README](../README.md), kept here so the README stays short: the governance pain points, the full list of proof, what the network enforces, the status table, a picture tour, the live testnet runs and every extra with the command that proves it.

## Zcash's governance pain points

**Zcash's governance pain points, and what this repository does about each** (sources in [ZCASH_GOVERNANCE_CASE.md](ZCASH_GOVERNANCE_CASE.md)):

| Pain point | Here | Check it |
|---|---|---|
| Nothing on chain ties a payout to its vote | Solved at fund scale: pinned proposal hash, spend memo names proposal and milestone, flags; run live in a quarterly round, and applied to 40 real ZCG grants from public data | [LIVE_ROUND.md](LIVE_ROUND.md), [zcg_replay/REPORT.md](zcg_replay/REPORT.md) |
| Milestones and reports have no format | Solved: milestones in the pinned hash, report memos, `paid_without_report`, `milestone_overdue` | [GOVERNANCE_FIT.md](GOVERNANCE_FIT.md) |
| Voters lack time to review | Solved: paid proposal brief, facts computed, run live on testnet | [OVERPAY.md](OVERPAY.md) |
| Trust in whoever counts | Solved: anyone recounts with the viewing key | `python -m tools quarterly --mock` |
| Voting needs a separate app | Solved: a vote is a ZIP-321 payment from any wallet with memos | [Contributing back](../README.md#contributing-back-to-the-ecosystem) |
| Self-dealing hidden by privacy | Mostly: a proposal pins its recipient's codes; their votes are flagged `self_vote` and summed apart, and the `exclude_self_votes` rule stops them counting. A recipient with an undeclared code is not caught | `python -m tools myvote CODE`, [GOVERNANCE_FIT.md](GOVERNANCE_FIT.md) |
| Results are not binding | Partly: a spend against the result is public evidence, and the live round's script refused the vetoed proposal's spend; the network itself does not block it | [LIVE_ROUND.md](LIVE_ROUND.md) |
| Large holders dominate | Partly: weight is money, named as such; the optional `weight_cap_zat` caps what one donor code can give, but one person can hold many codes | [GOVERNANCE_FIT.md](GOVERNANCE_FIT.md) |
| Committee votes need more than yes | Solved as optional campaign rules: votes for / against / abstain, declared conflicts of interest (flagged or excluded), one-level revocable delegation (`DELEG` memos); the default count is unchanged. Not yet wired into the API, bot or page buttons | [GOVERNANCE_FIT.md](GOVERNANCE_FIT.md) |
| Ballot secrecy vs. verifiability | Partly: in the default mode votes are pseudonymous (each visible with its donor code); the club's anonymous mode (RSA blind signatures, RFC 9474, live on testnet with a separate recount) puts no code on the ballot, but the running count is public, there is no receipt-freeness, and the issuer can sign unlogged tokens up to the members who did not vote | [THREAT_MODEL.md](THREAT_MODEL.md), [ANON_VOTE.md](ANON_VOTE.md#what-is-not-solved) |

## The proof in full

Real run on public Zcash testnet, 19 Dec 2026, on a fresh fund ([record and txids](LIVE_RUN.md)):

- **Audit:** <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n--> from a throwaway watch-only wallet, with zero flagged spends.
- **Spend after finality:** mined at block 4,761,184, after the vote result became final (block 4,761,181).
- **The wallet's own list agrees:** `python -m tools crosscheck` matched 6 of 6 transactions between our audit and the watch-only wallet's own transaction list ([MATCH 6/6](INDEPENDENT_VERIFICATION.md)). Both come from the same wallet, so this checks our parsing, not a second node.
- **A quarterly round under ZIP 1016-style rules, live:** two proposals anchored, four donor votes (one cast inside the review window and correctly not counted), a veto that blocked one proposal, a spend for the approved milestone and its milestone report memo: 11 transactions, quarterly audit PASS 14/14 ([LIVE_ROUND.md](LIVE_ROUND.md); review window shortened to 8 blocks and a small quorum so it fits in an hour, our own wallets).
- **Zcash's own grant money, read by our tool.** `python -m tools zcg-replay` takes 40 grants that Zcash Community Grants approved in 2024–2026, as published in ZCG's public grant tracker (milestones, amounts, payout dates, decision dates) and the grants' forum threads, and runs them through the same milestone rules this fund applies to its own spends, with no chain access ([docs/zcg_replay/REPORT.md](zcg_replay/REPORT.md), data with a source link per value in [grants.json](zcg_replay/grants.json)). Public data as of 2026-12-19: $8.39M approved across 313 milestones, 231 paid ($7.04M, 85,522 ZEC). Our rules would show 18 unpaid milestones in 10 open grants past the tracker's estimated date, and 31 of 164 checkable payout days in 10 grants with no report post in the grant's thread since the previous payout; 34 of 40 decisions came within 30 days of submission, the review period ZIP 1016 sets for coinholder votes. These are the outputs of a model, not ZCG's process: the tracker's estimates are not agreed deadlines, a report may live outside the thread we read, and nothing here judges whether the work was done. A missing forum post is not a missing report: it may be in another thread, on GitHub or in a call. These are questions a reader can check, not findings about any grantee. On the public page: [ashyq-qor.pages.dev/#/zcg](https://ashyq-qor.pages.dev/#/zcg), sortable, in kk / ru / en.
- **Reviewer draw (optional):** a proposal's reviewers are drawn from the hash of a block mined after it was pinned, conflicted codes never drawn, opinions sealed by commit then reveal; the audit recomputes the draw and flags anyone not drawn ([REVIEW_DRAW.md](REVIEW_DRAW.md)).
- **Sealed outputs:** the fund seals its own public outputs (quarterly report, books, delivered paid reports, ZCG replay) in one Mör batch per period: `python -m tools seal`, checked offline with `python -m tools seal --verify` — 2026-Q4: 7 files, testnet tx 85baacf9…f89d, block 4762782 ([docs/SEALING.md](SEALING.md)).
- **Disputes after a payout (optional rule dispute_window):** donors dispute a payout with their own vote key, enough weight holds the grant's next payout, and only a committee resolution that names a Mör seal of its written reasoning releases it; the approval and votes stay unchanged ([DISPUTES.md](DISPUTES.md)).
- **Payouts cite the last seal:** optional campaign rule `payout_needs_period_seal`: after a reporting period ends, every payout must end its memo with `SEAL:<seal txid>:<manifest root>` of that period's Mör seal, mined before the payout; otherwise `paid_without_period_seal` ([SEALING.md](SEALING.md#payouts-cite-the-last-seal)).
- **Paid only after a sealed report:** optional campaign rule `milestone_needs_seal`: a milestone payout counts only if its receipt names the Mör seal of the report (`MOR1:<seal txid>:<commitment>`), checked offline from the proof file, otherwise `paid_without_sealed_report` ([SEALED_MILESTONES.md](SEALED_MILESTONES.md)).
- **Paid ZCG review:** memo `AQ1 ZCG <lang> <nonce>`, 0.001 ZEC, a second product of the paid service: facts from the grants replay, the model only phrases them under the same fact guard; bought live on testnet ([OVERPAY.md](OVERPAY.md#review-of-the-public-zcg-grants-replay)).
- **Paid reports:** three 0.001 TAZ payments into the report service's watch-only wallet, each delivered with Overpay inference: [d545601f…](https://testnet.cipherscan.app/tx/d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2), [616df6ee…](https://testnet.cipherscan.app/tx/616df6ee3ff3932a86700bb6646906c71bf4132a521e93e7022c1df7f4b7d2ed), [49354f1e…](https://testnet.cipherscan.app/tx/49354f1e336c2571755a37576fc3d92117a3ca4b8f358190f5d7b3ef5aee3a66) (the last one delivered by the server on its own); the fact guard passed on the two recorded in full; Overpay charged 0.28 to 0.81 cents per order so far ([OVERPAY.md](OVERPAY.md#live-record-19-dec-2026-public-testnet)). The page `#/ai` (or `python -m tools paidreport`) sells the same report.
- **First mainnet sale, 19 Dec 2026:** a buyer paid 0.001 ZEC (tx `5161a2d6…7a2a`, block 3,693,463) and the receive-only service delivered the report 15 seconds later on its own, for 0.4466 cents of AI; public books at `#/books` ([OVERPAY.md](OVERPAY.md#public-books-books)).
- **Run 1 (17 Dec 2026) found a mistake:** its spend was paid before the result was final and its audit still passed. The rules now flag such a spend and the script refuses to send it ([LIVE_RUN_1.md](LIVE_RUN_1.md)).

## What Zcash gives this fund

| What Zcash gives a fund that a transparent chain cannot | What is still public |
|---|---|
| A donor is not linkable to the fund's address or to their other gifts | That the fund received some amount in some block. A donor who reuses a code or writes identifying text links their own gifts; with few donors, timing alone can point to someone |
| Amounts and memos are readable only by the fund and by anyone it shows its viewing key to | Everything, to whoever holds the key. This fund publishes it, so donations, votes, spends and receipts are public by choice |
| The fund proves its books without exposing donors | The fund's whole account history, forever: a published key cannot be revoked |

## What the network enforces, what you trust us for, and what it costs

The network enforces: donors' addresses and balances stay hidden; only the spending key moves the money, and the server has none; a mined donation, vote or spend cannot be changed; everyone with the UFVK decrypts the same rows, so the tally is a pure function of them; only the fund can send an anchor; a vote needs the next key of the donor's chain, so a copy in a later block is ignored and a copy in the same block counts for no one (a copy mined in an earlier block can win once, until the donor votes again: [THREAT_MODEL.md](THREAT_MODEL.md) G3).

You trust the operator that: the published key belongs to the account the QR codes pay into (check by importing it and finding your own donation); receipt texts are true; the fund follows the vote (a spend that ignores it is flagged, not blocked: no multisig yet); and the page shows the chain faithfully (recompute with your own wallet).

The price of openness: **a published UFVK is permanent and cannot be revoked.** Use a dedicated account per fund, never a personal wallet. Full table: [docs/TRUST.md](TRUST.md).

## Status: works today, not yet

| Works today | Not yet |
|---|---|
| Donation, vote, Compare, audit and AI report pages in kk / ru / en, light and dark; a hosted static copy with frozen testnet data at [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev) (path, books, ZCG replay) | A hosted live app with a wallet behind it (the full app and the demo run from your machine) |
| Six live runs on public testnet and a live quarterly round; run 2 passes the audit with a spend after finality; runs 4 to 6: sealed votes, votes that must not count, a club budget with a FROST-gated payout ([LIVE_RUN_4.md](LIVE_RUN_4.md), [LIVE_RUN_5.md](LIVE_RUN_5.md), [LIVE_RUN_6.md](LIVE_RUN_6.md)) | Review by anyone outside the authors |
| Paid AI reports: three live testnet payments delivered with Overpay inference, one by the server on its own; a fourth bought by a script buyer over HTTP 402 that checked the address and cap first, paid and verified the receipt (template text: Overpay rejected the order, 0 cents; [runs/buyer-agent-testnet.txt](runs/buyer-agent-testnet.txt)); four mainnet sales, delivered by the receive-only service on its own: 19 Dec 2026, tx `5161a2d6…7a2a`, in 15 s; 20 Dec 2026, tx `1bbac18f…9620`, the checked template while Overpay was down, 0 cents; 20 Dec 2026, txs `c9ec1c0e…e8f4` and `7d34a476…7682`, model via Overpay, bought by the project owner ([MAINNET.md](MAINNET.md)) | A paid report bought through the page against the live wallet (the page is tested on a fake wallet); more than one mainnet buyer; an automatic mainnet signature for the Overpay reload (`python -m tools autoreload` creates the order and the link; a person signs) |
| Club voting and a participatory budget round: once live on testnet in run 6 (four members, all paid from one wallet), and on DEMO DATA | The budget split is computed, not enforced on chain |
| Detect, tally, flag and recount from the viewing key alone | A fund on main net (only the paid-report service runs there, receive-only); threshold (multisig) custody: a spend against a vote is flagged, not blocked |

## 30-second tour

The screenshots show the offline demo (a built-in demo chain, marked DEMO DATA on the page).

<table>
<tr>
<td align="center"><img src="img/hero-dark.png" width="420" alt="Home page, dark theme"><br><sub>Dark theme</sub></td>
<td align="center"><img src="img/hero-light.png" width="420" alt="Home page, light theme"><br><sub>Light theme (the page follows your system, and has a switch)</sub></td>
</tr>
</table>

<table>
<tr>
<td width="34%"><img src="img/tour-donate.png" alt="Donate: donor code and secret vote key, then a QR to pay"></td>
<td width="66%"><img src="img/tour-thread.png" alt="Timeline: every donation, proposal, vote and spend in block order"></td>
</tr>
<tr>
<td><b>1. Donate.</b> Your browser makes a donor code and a secret vote key (save them), then shows the QR. Scan it in a Zcash wallet; address, amount and memo are filled in.</td>
<td><b>2. Find your thread.</b> Type your donor code: your donation lights up in the list and on the timeline. Nobody else can tell which one is yours.</td>
</tr>
<tr>
<td colspan="2"><img src="img/tour-vote.png" alt="A spend proposal with yes and no bars and a field for the secret vote key"></td>
</tr>
<tr>
<td colspan="2"><b>3. Vote.</b> Before the fund spends, it proposes the spend. You paste your vote key and choose yes or no; the vote is a 0.0001 ZEC shielded payment, weighted by what that code gave.</td>
</tr>
<tr>
<td colspan="2"><img src="img/tour-audit.png" alt="Audit page: check the fund in three steps, report files with SHA-256, donation receipt"></td>
</tr>
<tr>
<td colspan="2"><b>4. Check it yourself.</b> The audit page gives the month's report (CSV, JSON) with SHA-256 hashes that the page re-computes in your browser, and the steps to import the viewing key into your own wallet. <code>python -m core.audit verify --mock</code> prints PASS or FAIL per number; a wrong number exits non-zero.</td>
</tr>
</table>

## Live testnet run

On 17 Dec 2026 (run 1, fund 1, key `infra/fund.ufvk.txt`) the whole scenario ran on public testnet with `infra/live.py`: six transactions in [docs/LIVE_RUN_1.md](LIVE_RUN_1.md). Its audit passed, but the spend was mined at height 4,755,292, before the result was final (deadline + 10 = 4,755,299). Now `live.py spend` refuses (exit 2) until the result is final, and the tally flags such a spend as `before_finality` and leaves it out of `spent_zat` ([SECURITY_REVIEW F-28](SECURITY_REVIEW.md)). Recounted under the current rules, run 1's spend `93ab1049…` carries that flag.

On 19 Dec 2026 run 2 repeated it on a fresh fund (fund 2, key `infra/fund2.ufvk.txt`) under the finality rule: <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n-->. Record and txids: [docs/LIVE_RUN.md](LIVE_RUN.md); how to repeat it: [docs/LIVE_RUN_HOWTO.md](LIVE_RUN_HOWTO.md).

## Beyond the basics

<details><summary>Show all extras and the command that proves each</summary>

| What | Proof |
|---|---|
| **Paid AI report.** 0.001 ZEC with a memo buys a campaign's audit in plain words; no model call before a confirmation, a txid read once, a daily AI spend cap, books of ZEC in vs Overpay cents out | `python -m tools paidreport demo`; `pytest tests/test_paid_report.py tests/test_paid_report_web.py`; [docs/OVERPAY.md](OVERPAY.md) |
| **Club voting and a participatory budget** on demo data, driving the app's own API and audit | `python -m tools club demo`; `python -m tools club budget`; [docs/CLUB_VOTING.md](CLUB_VOTING.md) |
| **Compare page.** Proposals side by side and spending over time, also in the run-2 replay | open `#/compare`; `pytest tests/test_compare_page.py` |
| **Disclosure and milestones.** A proposal's conflict-of-interest text is part of its anchored digest; spends count per milestone | `pytest tests/unit/test_governance_milestones.py`; [docs/GOVERNANCE_FIT.md](GOVERNANCE_FIT.md) |
| **Viewing-key audit.** From only the public UFVK and its birthday, recomputes every total and vote; PASS 13/13 on public testnet, <!--n:audit_mock-->PASS: 40/40 checks<!--/n--> on the demo chain | `python -m core.audit verify --mock`; `make verify-testnet` |
| **Red team.** <!--n:redteam_accepted-->0<!--/n--> of <!--n:redteam_total-->41<!--/n--> attacks accepted (written by the authors): forged, replayed and double votes, late votes, foreign weight, bad memos, outside anchors, unapproved spends, a reorg | `python -m tools redteam` |
| **Finality rule.** A spend mined before deadline + 10 blocks is flagged `before_finality`; born from a real mistake in run 1 | `pytest tests/unit/test_governance.py -k finality` |
| **Auditor pack**, checked offline or in the browser (`#/verify` recomputes hashes and totals, a tampered sample fails) | `python -m tools export baspana-almaty --format zip`; `pytest tests/test_auditpack.py tests/test_verify_in_browser.py` |
| **Replay of run 2.** `CHAIN=replay` serves the committed files read-only with a "replay, not live" banner; a static snapshot opens from a file | `python -m tools snapshot --chain replay`; `pytest tests/test_replay.py` |
| **The audit in plain words** (kk, ru, en), with a strict fact guard for any model rewording | `python -m tools explain baspana-almaty --lang kk` |
| **Telegram bot.** Follow a fund, `/mycode` notices, vote reminders, a guard that deletes pasted seeds and keys, never holds a vote key with a public page | `pytest tests/test_bot_follow.py tests/test_bot_guard.py tests/test_bot_web_keys.py` |
| **Docs checked by tests.** Every command, path and link exists, numbers are generated, no overclaims; the build timeline equals `git log` | `python -m tools docs`; `python -m tools promises`; `python -m tools timeline --check` |
| **Pre-submission gate** and **one pipeline** with one verdict and an HTML report | `python -m tools submitcheck`; `python -m tools pipeline` |
| **Three languages, accessible.** kk, ru, en checked for missing keys; contrast 4.5:1, labelled fields, skip link | `python -m tools i18n`; `python -m tools a11y` |
| **Regression table**, data and privacy page, printable poster, sync health banner, explorer links, public demo with a per-visitor sandbox | [docs/REGRESSIONS.md](REGRESSIONS.md), [docs/DATA.md](DATA.md), `python -m tools poster baspana-almaty --url https://your.fund`, [docs/PUBLIC_DEMO.md](PUBLIC_DEMO.md) |
| **CI** on Ubuntu, Windows and macOS: tests, audit, pip-audit, gitleaks | [.github/workflows/ci.yml](../.github/workflows/ci.yml) |

</details>

## Third-party code and licenses

| Component | License | Use |
|---|---|---|
| FastAPI, Starlette | MIT, BSD-3-Clause | API |
| uvicorn | BSD-3-Clause | HTTP server |
| pydantic | MIT | Request validation |
| qrcode, Pillow | BSD, MIT-CMU (HPND) | QR codes |
| aiogram | MIT | Telegram bot |
| aiohttp, multidict | Apache-2.0 | HTTP client |
| pytest, httpx | MIT, BSD-3-Clause | Tests |
| BIP-39 English word list (`bot/bip39_english.txt`, from bitcoin/bips, sha256 `2f5eed53…`) | as published in the BIP | Bot secret guard: recognising pasted seed phrases |
| Golos Text, Literata fonts | SIL OFL 1.1 (`web/fonts/OFL-*.txt`) | Page typography, served locally |
| zecd (container image, not vendored) | see upstream (zecrocks) | Watch-only and demo wallets |
| zebra (container image, not vendored) | MIT / Apache-2.0 | Regtest chain |
| Overpay inference API (a service, no code) | Overpay's terms | Optional rewording and paid reports |

Project license: MIT, see [LICENSE](../LICENSE).
