<div align="center">

# Ashyq Qor
**Ашық қор: the open fund**

A public fund on Zcash: donors stay private, and anyone can check where the money went.

**Accountable privacy:** people stay private; what must be accountable can be proven ([the idea behind this fund and its sister tools](docs/ACCOUNTABLE_PRIVACY.md)).

*«Оң қолың бергенді сол қолың білмесін»*<br>
Let not your left hand know what your right hand gives.

<sub><i>«Адамның баласы — бауырың.»<br>A human being's child is your brother. (Abai, Qara sözder, Word 37; translation ours)</i></sub>

</div>

## Quickstart (under a minute)

1. **Open [ashyq-qor.pages.dev/#/path](https://ashyq-qor.pages.dev/#/path).** One real testnet donation, followed through five steps, each with its txid, what it proves and what it does not.
2. **Open [ashyq-qor.pages.dev/#/books](https://ashyq-qor.pages.dev/#/books).** The public books of the paid AI service: every paid order with its txid and the cents of AI it cost, and the first mainnet sale.
3. **Run `python -m tools quickstart`** in a fresh clone (`python3` on Ubuntu; offline, no keys). It builds `.venv`, walks donate, vote, spend and recount on a demo chain (PASS or FAIL per number), checks the run-2 evidence and opens the demo ([Quick start](#quick-start)). `python -m tools path` repeats step 1 offline from committed records ([PATH.md](docs/PATH.md)).

The site is a static replay of recorded testnet data, marked as a replay: no live wallet behind it.

![Ashyq Qor poster: a public fund on Zcash where donors stay private and anyone can check the money; the five-step path of one donation; first mainnet sale, quarterly audit PASS 14/14 on testnet, 40 Zcash Community Grants read by the same rules; ashyq-qor.pages.dev](docs/ashyq-poster.svg)

## Two entries in one repository

**Category IV, Governance & Coordination.** Money leaves the fund as donors voted, and anyone recounts it from one published viewing key.

- **A live quarterly round on public testnet:** two proposals anchored on chain, four donor votes (one cast inside the review window and correctly not counted), a veto that blocked one proposal, a milestone payout after finality: 11 transactions with txids, quarterly audit `AUDIT PASS 14/14` ([LIVE_ROUND.md](docs/LIVE_ROUND.md); our own wallets, review window shortened to 8 blocks).
- **Committee rules, as optional campaign rules:** votes for / against / abstain, declared conflicts of interest (flagged or excluded), revocable delegation, and a milestone payout that counts only if its report was sealed first with our sister tool Mör (`milestone_needs_seal`, checked offline against real Mör testnet proofs) ([GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md), [SEALED_MILESTONES.md](docs/SEALED_MILESTONES.md)). Tested offline; not yet buttons on the page.
- **Zcash's own grants, read by these rules:** 40 real Zcash Community Grants from the public tracker and forum, every value linked to its source; the output is questions a reader can check, not findings about any grantee ([zcg_replay/REPORT.md](docs/zcg_replay/REPORT.md), [#/zcg](https://ashyq-qor.pages.dev/#/zcg)).

**Overpay challenge: ZEC in, inference out.** Pay 0.001 ZEC with the memo `AQ1 RPT <campaign> <lang> <nonce>`; the service sees the payment through a watch-only wallet, orders the plain-words report from Overpay's inference API and delivers it.

- **First mainnet sale, 19 Dec 2026:** tx [`5161a2d6…7a2a`](https://cipherscan.app/tx/5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a), block 3,693,463; the receive-only service delivered the report 15 seconds later on its own, for 0.4466 cents of AI.
- **Every number checked:** a fact guard keeps the model's wording only if it keeps every number, txid and verdict of the audit; otherwise the template text goes out ([OVERPAY.md](docs/OVERPAY.md)).
- **Public books:** [#/books](https://ashyq-qor.pages.dev/#/books) compares ZEC in with cents of AI out, per order and per day; a report pays for its AI above about $5.60 per ZEC, the worst measured campaign report ([ADOPTER_VALUE.md](docs/ADOPTER_VALUE.md)).

> **What is proven, and what is not.**
> *Proven:* on public testnet, a fresh fund's books recount from its viewing key (<!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n-->, [LIVE_RUN.md](docs/LIVE_RUN.md)) and a quarterly round passes 14/14; on mainnet, one paid report was sold and delivered by the server on its own.
> *Not proven:* testnet coins have no market value, so testnet "self-funding" is arithmetic; mainnet so far is one sale, and moving earned ZEC into Overpay credits is a manual step. Votes are pseudonymous, not secret. No real fund has adopted this yet: every live donor and vote came from our own wallets. Steps 2 and 3 of the path (Unstoppable KZ, Zingo × ZNS) are separate submissions, not claimed here.

**Five tools, one path:** [ashyq-qor.pages.dev/#/ecosystem](https://ashyq-qor.pages.dev/#/ecosystem) shows zip321-kit, Unstoppable KZ, Zingo × ZNS, Ashyq Qor and Mör in path order, with what each proves and which are separate submissions; every shared memo and file format with its spec and test vectors: [ECOSYSTEM.md](docs/ECOSYSTEM.md).

### The path of one donation

![Path of one donation: payment link checked (zip321-kit), paid from a wallet in tenge terms (Unstoppable KZ), recipient name verified (Zingo × ZNS), fund books, votes, audit and paid AI report (Ashyq Qor), documents sealed with a proof (Mör)](docs/path-of-money.svg)

<div align="center">

[![CI](https://github.com/waynescript1-ctrl/ashyq-qor/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![tests: 1996 passed](https://img.shields.io/badge/tests-1996%20passed-2ea44f)
![own red team: 0 of 41 attacks accepted](https://img.shields.io/badge/own%20red%20team-0%20of%2041%20accepted-2ea44f)
![network: Zcash testnet](https://img.shields.io/badge/network-Zcash%20testnet-f4b728)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

The future this builds toward, step by step: [FUTURE.md](docs/FUTURE.md); what an adopter gets, pays and earns: [ADOPTER_VALUE.md](docs/ADOPTER_VALUE.md).

## At a glance

| Area | Short answer | Evidence |
|---|---|---|
| Functionality | Donate, vote, spend and recount work on public testnet (run 2) and offline; paid reports were paid and delivered live; a club vote and a participatory budget run on demo data | [LIVE_RUN.md](docs/LIVE_RUN.md), [OVERPAY.md](docs/OVERPAY.md), [CLUB_VOTING.md](docs/CLUB_VOTING.md), `python -m tools quickstart` |
| Use of Zcash | Shielded payments, encrypted memos (donor code, vote, receipt, proposal anchor, report order), a published unified full viewing key (ZIP-316), ZIP-321 links, optional Zcash names; ZEC pays for inference | [3. Zcash Integration](#3-zcash-integration), [CONTRACT.md](CONTRACT.md) |
| Usefulness and creativity | Hidden givers, open books and donor voting at once; proposals with conflict-of-interest disclosure and milestones; a Compare page; a service that pays its own AI bill in ZEC | [2. Project Description](#2-project-description), [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
| Privacy and security | Who sees what, per party; every claim with the test that breaks if it stops being true; the server holds no spending key; votes are pseudonymous, not secret | [THREAT_MODEL.md](docs/THREAT_MODEL.md#who-sees-what), [claims and tests](docs/THREAT_MODEL.md#claims-and-proofs) |
| Code and docs | <!--n:tests_passed-->1996<!--/n--> tests, CI on Ubuntu and Windows, every README number generated, a newcomer's timed run | [6. Testing](#6-testing), [REVIEWER_RUN.md](docs/REVIEWER_RUN.md), [FOR_REVIEWERS.md](docs/FOR_REVIEWERS.md) |

Most of the project was built before the event, which the rules allow; [what was built when](#work-before-the-event-and-during-it).

## Contents

[Quickstart](#quickstart-under-a-minute) · [Two entries](#two-entries-in-one-repository) · [At a glance](#at-a-glance) · [1. Team](#1-team) · [2. Project Description](#2-project-description) · [The proof](#the-proof) · [3. Zcash Integration](#3-zcash-integration) · [4. Installation](#4-installation) · [5. Running the Project](#5-running-the-project) · [6. Testing](#6-testing) · [7. Project Limitations](#7-project-limitations) · [8. Demo](#8-demo) · [Before and during the event](#work-before-the-event-and-during-it) · [AI tools](#use-of-ai-tools) · [Licenses](#third-party-code-and-licenses) · [30-second tour](#30-second-tour) · [Live testnet run](#live-testnet-run) · [Beyond the basics](#beyond-the-basics) · [What's next](#whats-next) · [All docs](docs/README.md)

## 1. Team

- Name: Begzat Amangeldi
  - Role: sole author: product, Zcash integration (zecd watch-only wallet, regtest and testnet stack), backend, governance, web page, Telegram bot, paid reports, documentation, the Unstoppable patches

The project is built by one person. Commits signed "Wayne (laptop)" come from a second computer of the same author, not from another person; pull requests #5 to #11 were merged on GitHub by the account waynescript2-ctrl.

## 2. Project Description

### What problem does your project solve?

Zcash already spends community money by vote, and the hard part is proving that what was paid is what was voted. Since NU6 a share of every block goes into a protocol lockbox that, in [ZIP 2001](https://zips.z.cash/zip-2001)'s words, has "no way to withdraw"; [ZIP 271](https://zips.z.cash/zip-0271) then moved 78,750 ZEC to a 2-of-3 transparent multisig whose keyholders pay the grants coinholders approve each quarter ([ZIP 1016](https://zips.z.cash/zip-1016)). The ballots are counted outside the main chain, and nothing on chain ties a payout to its vote or to a delivered milestone. Voters say they lack time to review every proposal; in the first quarterly round some proposals drew only a few ballots ([forum](https://forum.zcashcommunity.com/t/polling-closed-coinholder-directed-retroactive-grants-program-q4-round/53110)). We read those ZIPs and the poll threads from 2020 to 2026 ([ZCASH_GOVERNANCE_CASE.md](docs/ZCASH_GOVERNANCE_CASE.md)) and built the same loop at the size of one fund: proposal hash pinned on chain, votes in shielded memos, spends that name the proposal and milestone, and a recount anyone can run with the viewing key. Our own testnet runs found two real counting bugs (a duplicated row doubled a vote; a same-block copy could take a vote), both fixed with tests.

The same gap hurts small collections at home. Charity collections (medical treatment, animal shelters, village schools) attract fraud because donors cannot see where the money goes. A bank transfer to a personal card shows the organiser the donor's full name and still proves nothing about spending. Even an honest organiser decides alone what to spend on.

Donors want three things that normally conflict: the fund's books are public, the donor stays private, and donors have a say in spending.

**Zcash's governance pain points, and what this repository does about each** (sources in [ZCASH_GOVERNANCE_CASE.md](docs/ZCASH_GOVERNANCE_CASE.md)):

| Pain point | Here | Check it |
|---|---|---|
| Nothing on chain ties a payout to its vote | Solved at fund scale: pinned proposal hash, spend memo names proposal and milestone, flags; run live in a quarterly round, and applied to 40 real ZCG grants from public data | [LIVE_ROUND.md](docs/LIVE_ROUND.md), [zcg_replay/REPORT.md](docs/zcg_replay/REPORT.md) |
| Milestones and reports have no format | Solved: milestones in the pinned hash, report memos, `paid_without_report`, `milestone_overdue` | [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
| Voters lack time to review | Solved: paid proposal brief, facts computed, run live on testnet | [OVERPAY.md](docs/OVERPAY.md) |
| Trust in whoever counts | Solved: anyone recounts with the viewing key | `python -m tools quarterly --mock` |
| Voting needs a separate app | Solved: a vote is a ZIP-321 payment from any wallet with memos | [Contributing back](#contributing-back-to-the-ecosystem) |
| Self-dealing hidden by privacy | Mostly: a proposal pins its recipient's codes; their votes are flagged `self_vote` and summed apart, and the `exclude_self_votes` rule stops them counting. A recipient with an undeclared code is not caught | `python -m tools myvote CODE`, [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
| Results are not binding | Partly: a spend against the result is public evidence, and the live round's script refused the vetoed proposal's spend; the network itself does not block it | [LIVE_ROUND.md](docs/LIVE_ROUND.md) |
| Large holders dominate | Partly: weight is money, named as such; the optional `weight_cap_zat` caps what one donor code can give, but one person can hold many codes | [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
| Committee votes need more than yes | Solved as optional campaign rules: votes for / against / abstain, declared conflicts of interest (flagged or excluded), one-level revocable delegation (`DELEG` memos); the default count is unchanged. Not yet wired into the API, bot or page buttons | [GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
| Ballot secrecy vs. verifiability | Not solved: votes are pseudonymous, not secret | [THREAT_MODEL.md](docs/THREAT_MODEL.md) |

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

### What is new

The giver is never named (a donor code, not a person), yet the books are open and donors vote, weighted by what they gave. Each donation is a thread in a felt carpet (*текемет*): the threads are visible, the weavers are not, and you find your own thread by your code. ECC's viewing-key essay suggests a charity may publish its key; Monero's General Fund shows incoming funds; zecdonations has campaign pages. None has donor codes, spend receipts tied to voted proposals and a recount tool ([PRIOR_ART.md](docs/PRIOR_ART.md)).

### The proof

Real run on public Zcash testnet, 19 Dec 2026, on a fresh fund ([record and txids](docs/LIVE_RUN.md)):

- **Audit:** <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n--> from a throwaway watch-only wallet, with zero flagged spends.
- **Spend after finality:** mined at block 4,761,184, after the vote result became final (block 4,761,181).
- **The wallet's own list agrees:** `python -m tools crosscheck` matched 6 of 6 transactions between our audit and the watch-only wallet's own transaction list ([MATCH 6/6](docs/INDEPENDENT_VERIFICATION.md)). Both come from the same wallet, so this checks our parsing, not a second node.
- **A quarterly round under ZIP 1016-style rules, live:** two proposals anchored, four donor votes (one cast inside the review window and correctly not counted), a veto that blocked one proposal, a spend for the approved milestone and its milestone report memo: 11 transactions, quarterly audit PASS 14/14 ([LIVE_ROUND.md](docs/LIVE_ROUND.md); review window shortened to 8 blocks and a small quorum so it fits in an hour, our own wallets).
- **Zcash's own grant money, read by our tool.** `python -m tools zcg-replay` takes 40 grants that Zcash Community Grants approved in 2024–2026, as published in ZCG's public grant tracker (milestones, amounts, payout dates, decision dates) and the grants' forum threads, and runs them through the same milestone rules this fund applies to its own spends, with no chain access ([docs/zcg_replay/REPORT.md](docs/zcg_replay/REPORT.md), data with a source link per value in [grants.json](docs/zcg_replay/grants.json)). Public data as of 2026-12-19: $8.39M approved across 313 milestones, 231 paid ($7.04M, 85,522 ZEC). Our rules would show 18 unpaid milestones in 10 open grants past the tracker's estimated date, and 31 of 164 checkable payout days in 10 grants with no report post in the grant's thread since the previous payout; 34 of 40 decisions came within 30 days of submission, the review period ZIP 1016 sets for coinholder votes. These are the outputs of a model, not ZCG's process: the tracker's estimates are not agreed deadlines, a report may live outside the thread we read, and nothing here judges whether the work was done. A missing forum post is not a missing report: it may be in another thread, on GitHub or in a call. These are questions a reader can check, not findings about any grantee. On the public page: [ashyq-qor.pages.dev/#/zcg](https://ashyq-qor.pages.dev/#/zcg), sortable, in kk / ru / en.
- **Reviewer draw (optional):** a proposal's reviewers are drawn from the hash of a block mined after it was pinned, conflicted codes never drawn, opinions sealed by commit then reveal; the audit recomputes the draw and flags anyone not drawn ([REVIEW_DRAW.md](docs/REVIEW_DRAW.md)).
- **Sealed outputs:** the fund seals its own public outputs (quarterly report, books, delivered paid reports, ZCG replay) in one Mör batch per period: `python -m tools seal`, checked offline with `python -m tools seal --verify` — 2026-Q4: 7 files, testnet tx 85baacf9…f89d, block 4762782 ([docs/SEALING.md](docs/SEALING.md)).
- **Disputes after a payout (optional rule dispute_window):** donors dispute a payout with their own vote key, enough weight holds the grant's next payout, and only a committee resolution that names a Mör seal of its written reasoning releases it; the approval and votes stay unchanged ([DISPUTES.md](docs/DISPUTES.md)).
- **Paid only after a sealed report:** optional campaign rule `milestone_needs_seal`: a milestone payout counts only if its receipt names the Mör seal of the report (`MOR1:<seal txid>:<commitment>`), checked offline from the proof file, otherwise `paid_without_sealed_report` ([SEALED_MILESTONES.md](docs/SEALED_MILESTONES.md)).
- **Paid ZCG review:** memo `AQ1 ZCG <lang> <nonce>`, 0.001 ZEC, a second product of the paid service: facts from the grants replay, the model only phrases them under the same fact guard; bought live on testnet ([OVERPAY.md](docs/OVERPAY.md#review-of-the-public-zcg-grants-replay)).
- **Paid reports:** three 0.001 TAZ payments into the report service's watch-only wallet, each delivered with Overpay inference: [d545601f…](https://testnet.cipherscan.app/tx/d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2), [616df6ee…](https://testnet.cipherscan.app/tx/616df6ee3ff3932a86700bb6646906c71bf4132a521e93e7022c1df7f4b7d2ed), [49354f1e…](https://testnet.cipherscan.app/tx/49354f1e336c2571755a37576fc3d92117a3ca4b8f358190f5d7b3ef5aee3a66) (the last one delivered by the server on its own); the fact guard passed on the two recorded in full; Overpay charged 0.28 to 0.81 cents per order so far ([OVERPAY.md](docs/OVERPAY.md#live-record-19-dec-2026-public-testnet)). The page `#/ai` (or `python -m tools paidreport`) sells the same report.
- **First mainnet sale, 19 Dec 2026:** a buyer paid 0.001 ZEC (tx `5161a2d6…7a2a`, block 3,693,463) and the receive-only service delivered the report 15 seconds later on its own, for 0.4466 cents of AI; public books at `#/books` ([OVERPAY.md](docs/OVERPAY.md#public-books-books)).
- **Run 1 (17 Dec 2026) found a mistake:** its spend was paid before the result was final and its audit still passed. The rules now flag such a spend and the script refuses to send it ([LIVE_RUN_1.md](docs/LIVE_RUN_1.md)).

Offline: <!--n:tests_passed-->1996<!--/n--> tests pass; the authors' red team tries <!--n:redteam_total-->41<!--/n--> attacks and <!--n:redteam_accepted-->0<!--/n--> are accepted; the recount on the demo chain ends <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->. The red team and the audit script are written by the authors: this is self-review.

Three ways to see it: the static replay of run 2 (online at [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev/), or build it: `python -m tools snapshot --chain replay`, then open `dist/snapshot-live2/index.html`, [PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md#replay-of-the-second-live-run)); the offline demo (`python -m tools quickstart`); or your own wallet with the fund's key `infra/fund2.ufvk.txt` and start block `infra/fund2.birthday.txt` ([INDEPENDENT_VERIFICATION.md](docs/INDEPENDENT_VERIFICATION.md)). A five-minute path: [FOR_REVIEWERS.md](docs/FOR_REVIEWERS.md).

## 3. Zcash Integration

### How does your project use or contribute to Zcash?

Zcash is the product, not a payment add-on. Public books and private donors at the same time need shielded notes plus viewing keys:

- **Shielded payments** hide the donor's address, balance and other activity.
- **Encrypted memos** carry the donor code (incoming), the receipt (outgoing), the vote, the proposal anchor and the paid-report order, so the ledger describes itself and needs no off-chain database to be trusted.
- **A full viewing key (UFVK), watch-only.** It contains the outgoing viewing key, so spends and their memos are visible too. An incoming-only key would hide the spending side.
- **ZIP-321 payment links** put address, amount and memo into one QR, so donors cannot mistype the memo. The amount counted is the one on the chain, not the one in the link.
- **ZEC as revenue.** The paid report turns a ZEC payment into an Overpay inference order and keeps books of both ([OVERPAY.md](docs/OVERPAY.md)).
- **Every cent visible.** `#/books` shows for every paid order what Overpay held, charged and released and the margin against the ZEC paid, with a total row per day; `#/ai` shows the exact prompt a paid report sends to the model, built offline by the same code, with no donor data, addresses or keys in it (`python -m tools paidreport prompt`).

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

### What Zcash gives this fund

| What Zcash gives a fund that a transparent chain cannot | What is still public |
|---|---|
| A donor is not linkable to the fund's address or to their other gifts | That the fund received some amount in some block. A donor who reuses a code or writes identifying text links their own gifts; with few donors, timing alone can point to someone |
| Amounts and memos are readable only by the fund and by anyone it shows its viewing key to | Everything, to whoever holds the key. This fund publishes it, so donations, votes, spends and receipts are public by choice |
| The fund proves its books without exposing donors | The fund's whole account history, forever: a published key cannot be revoked |

### What information remains private?

- **Who donated or voted.** No name, phone, account or wallet address is stored with a donation. The donor code comes from a random vote key that stays with the donor.
- **The donor's wallet.** The fund's viewing key reveals nothing about the donor's other transactions or balance.
- **The fund's spending key.** It never touches the server; the watch-only wallet refuses to send (`-4 Private keys are disabled`).
- **What Overpay gets.** Only the public template text of one campaign: no donor codes, txids, vote keys, viewing key or report code ([THREAT_MODEL.md](docs/THREAT_MODEL.md#what-we-do-not-protect-against)).

### Who can access this information?

- **Everyone with the viewing key or the page:** every donation's amount, block and memo (donor code, optional short text); every vote (code, choice, weight); every spend's amount, receipt memo and block; the balance.
- **The donor only:** the link between their donor code and themselves, and their vote key.
- **The operator of the web server and bot:** request timing and IP addresses at the moment of a request; the bot keeps `chat ↔ donor code` until it has sent the "received" message. No access logs are written. Per party and per data item: [THREAT_MODEL.md](docs/THREAT_MODEL.md#who-sees-what), [PRIVACY.md](PRIVACY.md), [docs/DATA.md](docs/DATA.md).

### What the network enforces, what you trust us for, and what it costs

The network enforces: donors' addresses and balances stay hidden; only the spending key moves the money, and the server has none; a mined donation, vote or spend cannot be changed; everyone with the UFVK decrypts the same rows, so the tally is a pure function of them; only the fund can send an anchor; a vote needs the next key of the donor's chain, so a copy in a later block is ignored and a copy in the same block counts for no one (a copy mined in an earlier block can win once, until the donor votes again: [THREAT_MODEL.md](docs/THREAT_MODEL.md) G3).

You trust the operator that: the published key belongs to the account the QR codes pay into (check by importing it and finding your own donation); receipt texts are true; the fund follows the vote (a spend that ignores it is flagged, not blocked: no multisig yet); and the page shows the chain faithfully (recompute with your own wallet).

The price of openness: **a published UFVK is permanent and cannot be revoked.** Use a dedicated account per fund, never a personal wallet. Full table: [docs/TRUST.md](docs/TRUST.md).

### Contributing back to the ecosystem

- **Upstream pull requests** to Unstoppable Wallet: [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) reads the ZIP-321 memo, label and message from `zcash:` links; [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081) removes an unused memo decoder. Both open, not merged. Background and screenshots: [docs/UNSTOPPABLE_FIXES.md](docs/UNSTOPPABLE_FIXES.md).
- **ZIP 321 erratum, proposed upstream:** [zcash/zips#1604](https://github.com/zcash/zips/pull/1604) fixes the second `req-asset` value in the multi-asset example (99 characters instead of 100, decoding to 198 800 units instead of 250 000).
- **Built to be adopted, not only shown:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (components, trust boundaries, stable interfaces) and [docs/INTEGRATE.md](docs/INTEGRATE.md) (three paths: a wallet, a grant program run under ZIP 1016 rules, a charity or club), with an installable package and a Docker setup.
- [docs/ECOSYSTEM_FINDINGS.md](docs/ECOSYSTEM_FINDINGS.md): 10 findings from building on Zcash, each with evidence, impact and status.
- [docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md): the memo format, vote keys and tally rules as a ZIP-style draft (not submitted) with 54 test vectors that `tests/test_zip_draft_vectors.py` keeps in step with the code.

## 4. Installation

### Quick start

Offline, no Docker, no keys. One command, with the Python you already have (3.12+; on Ubuntu it is `python3`, on Windows `python`):

```bash
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor
cd ashyq-qor
python3 -m tools quickstart       # Windows: python -m tools quickstart
```

It makes `.venv`, installs `requirements-dev.txt`, walks the main feature on a fresh demo chain (create a campaign, donate, vote, spend after the result is final, recount: PASS or FAIL per number), checks the run-2 evidence (crosscheck MATCH 6 of 6, the static replay in `dist/snapshot-live2/`), runs a quick subset of the tests, then starts the demo on the first free port from 8000 and prints its URL. About a minute on a laptop; `--no-serve` stops before the server. Then try:

```bash
python -m tools club demo --lang en      # a student club vote on DEMO DATA, ends AUDIT PASS 16/16
python -m tools club budget --lang en    # participatory budget: three proposals, one budget
python -m tools paidreport demo          # the paid report on the demo chain (no model: the template text)
python -m tools crosscheck docs/runs/live-run-2.audit.json docs/runs/live-run-2.wallet-export.json   # run 2 against the wallet's own list: MATCH 6 of 6
```

If `python3 -m venv` fails on Debian or Ubuntu, run `sudo apt install python3-venv` first. A two-minute walkthrough of the page: [docs/TRY_IT.md](docs/TRY_IT.md). Running a fund of your own: open `#/start` on the page.

**Earlier checks.** The whole flow passes end to end on a private regtest chain with real zecd wallets and zebra 8.0.0 ([log](infra/README.md#works)), and a recount from only the published viewing key passed on public testnet (13/13 at block 4,754,128). Category: Governance & Coordination. Network: Zcash testnet only.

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

- Steps to test the project:

```bash
python -m pytest -q                      # offline, 1.5 to 2.5 min (ends with "N passed, 1 skipped")
python -m tools check                    # doctor, i18n, a11y, secret scan, independent audit, red team, tests: one PASS/FAIL
python -m tools pipeline                 # all of that plus coverage, bench, history scan, pip-audit, screenshots: docs/pipeline/REPORT.html
python infra/regtest/run_regtest.py      # private regtest chain in Docker, about 3 min
```

- Expected results: <!--n:tests_passed-->1996<!--/n--> passed, <!--n:tests_skipped-->1<!--/n--> skipped (an optional QR decode test that needs `pyzbar`) when the browser extra is installed (`pip install playwright` and `python -m playwright install chromium`). A plain install from `requirements-dev.txt` skips those six browser tests too (and one more without `ffmpeg`), so it shows six or seven fewer passed and as many more skipped. A newcomer's measured run on Windows and Ubuntu: [docs/REVIEWER_RUN.md](docs/REVIEWER_RUN.md). The regtest run ends with `REGTEST E2E OK`. On the demo chain `python -m core.audit verify --mock` ends with <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->. Every privacy and security claim has a test that breaks if it stops being true: `tests/test_security_claims.py`, listed in [THREAT_MODEL.md](docs/THREAT_MODEL.md#claims-and-proofs).

Speed on one laptop core (<!--n:bench_os-->Windows 11<!--/n-->, Python <!--n:bench_python-->3.13<!--/n-->, `python -m tools bench`): syncing <!--n:bench_rows-->20,000<!--/n--> chain rows takes <!--n:bench_sync_s-->0.24<!--/n--> s. The page is <!--n:page_files-->10<!--/n--> files, <!--n:page_kb-->615<!--/n--> KB, with <!--n:page_third_party-->0<!--/n--> third-party requests. Every number in this README is regenerated by `python -m tools numbers`, and a test fails when one drifts. A command per claim: [docs/VERIFY.md](docs/VERIFY.md).

## 7. Project Limitations

### Status: works today, not yet

| Works today | Not yet |
|---|---|
| Donation, vote, Compare, audit and AI report pages in kk / ru / en, light and dark; a hosted static copy with frozen testnet data at [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev) (path, books, ZCG replay) | A hosted live app with a wallet behind it (the full app and the demo run from your machine) |
| Two live runs on public testnet; run 2 passes the audit with a spend after finality | Review by anyone outside the authors |
| Paid AI reports: three live testnet payments delivered with Overpay inference, one by the server on its own; the first mainnet sale (19 Dec 2026, tx `5161a2d6…7a2a`), delivered by the receive-only service in 15 s ([MAINNET.md](docs/MAINNET.md)) | A paid report bought through the page against the live wallet (the page is tested on a fake wallet); more than one mainnet buyer; turning earned ZEC into Overpay credits (a manual step) |
| Club voting and a participatory budget round | Both on DEMO DATA only; the budget split is computed, not enforced on chain |
| Detect, tally, flag and recount from the viewing key alone | A fund on main net (only the paid-report service runs there, receive-only); threshold (multisig) custody: a spend against a vote is flagged, not blocked |

- Incomplete features:
  - Two live testnet runs so far. Run 1 ([docs/LIVE_RUN_1.md](docs/LIVE_RUN_1.md)): its spend was mined before the vote result was final, which the current rules flag. Run 2 ([docs/LIVE_RUN.md](docs/LIVE_RUN.md)) was made under the finality rule and cross-checked against the same watch-only wallet's own list, not a second wallet.
  - Paid reports on testnet earn TAZ, which has no market value: "self-funding: yes" is computed at an assumed ZEC price. Refunds are out of scope; nothing is sent back.
  - Proposals are published by the fund in `infra/fund.json`. The on-chain anchor blocks approval only with `REQUIRE_ANCHOR=1`. Quorum is opt-in per proposal (`quorum_bps`). `infra/live.py spend` does not take a milestone yet.
  - A vote is a public mandate, not a multisig. Threshold (FROST) custody is future work ([design note](docs/FUTURE_FROST.md)).
  - The check that an address belongs to the key needs the auditor's own zecd.
- Known issues and trust limits (details in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)):
  - **Network upgrades ([docs/NETWORK_UPGRADES.md](docs/NETWORK_UPGRADES.md)).** Testnet is on NU8; zecd 0.11.0-rc1 is a pre-release, and that it works with NU8 and Ironwood is verified only by our own live runs. No fund has run on main net; there, only the receive-only paid-report service has run, with one sale so far ([MAINNET.md](docs/MAINNET.md)).
  - **The fund runs on testnet only; no third-party audit.** Internal review: [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md). Reporting: [SECURITY.md](SECURITY.md).
  - **The UFVK is permanent and all-or-nothing. Spend receipts are self-reported.**
  - **Votes are pseudonymous, not secret**, cost 0.0001 ZEC plus the fee, and a donor can prove their vote to a buyer. Vote keys are bearer secrets: losing one loses the vote, not the donation.
  - **Linkability.** A donor who reuses a code or writes identifying text links their own donations. With few donors, timing alone can identify someone.
  - **The fact guard compares sets of numbers**: a model answer that swaps two numbers already in the text passes; the template and the audit are published with every report.
  - **Viewing key birthday.** An auditor must import the UFVK with its birthday height; a wallet that starts scanning later shows nothing.

## 8. Demo

- Link to your video presentation: will be added with the submission (script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md))
- Link to your application (if available): a static copy of the page with frozen testnet data, [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev) (read-only: no wallet, no payments, no live AI); the full app runs locally in one command (`python -m tools quickstart`, or `docker compose up --build` on testnet)

## Existing work and AI assistance

Two parts below: what existed before the event and what was built during it ([Work before the event and during it](#work-before-the-event-and-during-it)), and how AI tools were used ([Use of AI tools](#use-of-ai-tools)).

## Work before the event and during it

Starting before the event was allowed if disclosed, so here it is plainly: **most of this project was built before Zcash Build Weekend** (from 16 Dec 2026). The last commit before the start (19 Dec 2026 11:00, UTC+5) is `fb6da7d`; that includes both live testnet runs, the crosscheck evidence and the replay of run 2. During the event: the paid AI report over Overpay (CLI, page, hands-off server, three live payments), club voting and the participatory budget, the Compare page, conflict-of-interest disclosure and milestones, claim-by-claim security tests, the same-block vote rule, the one-command quick start, the two upstream pull requests, the narrated video and this README. Summary: [docs/BUILD_LOG.md](docs/BUILD_LOG.md). The full list below is generated from `git log` and checked by a test.

<!--timeline:begin-->
Generated by `python -m tools timeline` from `git log --no-merges` through commit `a213ddbac6a6a7940a8b7503318ee68c78b348bc`. The event started 2026-12-19 11:00 (UTC+5); each commit is placed by its commit time.

**Before the event:** 159 commits, 2026-12-16 23:19 to 2026-12-19 10:58.

<details><summary>Before the event: all 159 commits</summary>

| Commit | Time (UTC+5) | Subject |
|---|---|---|
| `8acb9c3` | 2026-12-16 23:19 | Initial structure and module contract |
| `78a2599` | 2026-12-16 23:23 | Add README, threat model, architecture, demo script, CI and e2e test skeleton |
| `8aa052e` | 2026-12-16 23:27 | Add Telegram bot: campaigns, ZIP-321 donation QR, donor-code lookup, notifications |
| `d9b3b16` | 2026-12-16 23:29 | Core: ZIP 321 URIs, address checks, AQ1 memos, QR, SQLite store, mock chain and sync |
| `748ac47` | 2026-12-16 23:29 | Bot demo campaigns: add created_at required by core model |
| `4b68502` | 2026-12-16 23:31 | Add public API and campaign page |
| `57e3334` | 2026-12-16 23:38 | e2e: derive campaign from memo when checking totals |
| `a02c18a` | 2026-12-16 23:48 | Chain layer: zecd testnet stack, watch-only ZecdChain adapter, regtest end-to-end |
| `ae00253` | 2026-12-17 00:10 | Governance core: vote keys, proposals, tally, reconciliation; API on core |
| `0132cd6` | 2026-12-17 00:23 | Donors decide: proposals and votes end to end; one-command run; regtest e2e with governance |
| `d43bc3d` | 2026-12-17 00:23 | Keep shell scripts LF; test count in README |
| `15a110d` | 2026-12-17 03:07 | Security review: headers and strict API, POST-only donor codes, rate limits, proposal anchors, quorum, bot hardening, pinned deps |
| `e9b5bf1` | 2026-12-17 05:51 | README to the submission template; honest status, history, prior art, trust table |
| `3abdeb3` | 2026-12-17 07:01 | infra/live.py: live scenario commands, generated proposal deadlines, wallet-safe ZIP-321 links |
| `bb2074d` | 2026-12-17 07:43 | Independent audit: totals, tally, reports and receipts from chain rows only |
| `f721979` | 2026-12-17 07:48 | One-command tools on any OS: doctor, demo, verify, bench, i18n, secrets; CI on Linux and Windows |
| `0959cfc` | 2026-12-17 07:57 | Audit page: report files with SHA-256, donor receipts, demo banner, accessibility pass |
| `648c056` | 2026-12-17 08:04 | Auditor checks that each campaign address belongs to the viewing key; key fingerprint on the page |
| `7184c1a` | 2026-12-17 08:05 | README: one-command tools, independent audit with testnet result, benchmark, proofs for each extra |
| `a4e6841` | 2026-12-17 08:13 | Red-team trap suite: 37 adversarial chain rows through sync, tally and audit, none accepted |
| `018fbd3` | 2026-12-17 08:19 | Bot secret guard: pasted seed phrases, spending keys, private viewing keys and bot tokens are deleted and never kept |
| `1eda440` | 2026-12-17 08:22 | README numbers are generated and checked: python -m tools numbers |
| `7ab8495` | 2026-12-17 08:29 | Sync health monitor on the page and /api/health; opt-in vote-deadline reminders in the bot |
| `5b418e2` | 2026-12-17 08:32 | Printable A4 campaign poster: python -m tools poster &lt;slug> |
| `2a154ba` | 2026-12-17 08:35 | PRIVACY.md in Kazakh, Russian and English |
| `4e5770e` | 2026-12-17 08:37 | bench: measure text assets with LF endings so Windows and CI agree |
| `99a9c72` | 2026-12-17 08:51 | Full pipeline with one verdict: python -m tools pipeline |
| `cc929c4` | 2026-12-17 08:57 | Close residual risks: bot relays deep links, images pinned by digest, explicit proxy trust |
| `7e051af` | 2026-12-17 09:06 | Explorer links, offline audit from an export, campaign timeline, FROST design note |
| `d218a22` | 2026-12-17 11:49 | Plain words on the page: first screen says what, how and why; donate, vote and check flows explain themselves |
| `5ed3657` | 2026-12-17 11:51 | Bot speaks like a person: plain words, buttons instead of commands |
| `5d0930b` | 2026-12-17 11:56 | README first screen, CONTRIBUTING, usability notes and before/after screenshots |
| `ab51035` | 2026-12-17 11:58 | Pipeline report and screenshots after the plain-words pass |
| `ae64e80` | 2026-12-17 13:58 | Fresh-clone pass: pipeline keeps screenshots, docs match the page |
| `76b29c7` | 2026-12-17 15:29 | Ecosystem findings and a draft ZIP for public fund memos |
| `c97e704` | 2026-12-17 15:55 | First live testnet run: donations, anchored proposal, votes, spend, audit pass |
| `d2784b4` | 2026-12-17 16:49 | Refuse and flag spends made before a proposal result is final |
| `65d6615` | 2026-12-17 18:12 | Atomic sync, data doc, regression table, docs and promise checks |
| `1c610a9` | 2026-12-17 18:46 | Explain a campaign's audit in plain words, offline |
| `3e6091e` | 2026-12-17 19:02 | Pre-submission gate and a README timeline generated from git history |
| `0406e90` | 2026-12-17 19:02 | README timeline through the pre-submission gate commit |
| `e5c308a` | 2026-12-17 21:11 | Home page in the black room: proverb, live instrument panel, donor code lights its pulse; on-chain memo warning on donate |
| `0a6d72b` | 2026-12-17 21:13 | One sans display voice and tabular numbers on every page |
| `219b921` | 2026-12-17 21:55 | Resolve a fund's Zcash name and compare it with its published address |
| `ed1172c` | 2026-12-17 23:13 | Every page in the black room: campaign, donate, vote, audit, receipt, timeline share one dark token set |
| `51b8c50` | 2026-12-17 23:40 | Light theme and a theme switch: the black room in daylight, same design, remembered per visitor |
| `1ff72e4` | 2026-12-18 00:01 | Header on one line on phones, home hero clear of the knot, calmer page and lookup motion, fresh shots of every page in both themes |
| `5f11705` | 2026-12-18 00:03 | Keep the testnet label visible in the phone header |
| `659eca6` | 2026-12-18 00:41 | Reference pages in docs/: claim-by-claim checks, trust and cost of transparency, prior art, two-minute walkthrough, Unstoppable fixes with screenshots, docs index |
| `6649e1f` | 2026-12-18 00:41 | README first screen: the proverb, dark and light shots, badges, three bullets, a 30-second tour, contents and the live testnet run with its finality note |
| `4a5c74e` | 2026-12-18 00:45 | README: shorter, plainer answers for every template section; claim table, benchmark, trust table and prior art live in docs/ |
| `ce2d8dc` | 2026-12-18 00:46 | README: a table of everything built beyond the basics, each with the command or file that proves it |
| `7e81a44` | 2026-12-18 00:48 | Repo files: issue and pull request templates, line-ending rules, contributing guide with first tasks and the docs checks |
| `abb0a52` | 2026-12-18 00:48 | README: build timeline regenerated from the history |
| `9a8b622` | 2026-12-18 00:54 | ZNS: a name only counts while it is unexpired and the resolver uses the pinned registry key |
| `190faec` | 2026-12-18 00:57 | Audit and payment links: check a campaign's Zcash name against its published address |
| `513600a` | 2026-12-18 01:07 | Auditor pack: export a campaign's books as a deterministic zip with a verifier |
| `09f8608` | 2026-12-18 01:07 | Draft forum post proposing the AQ1 memo format for public funds |
| `538acfb` | 2026-12-18 01:07 | README: auditor pack and forum post rows; refresh project numbers |
| `69e0d5d` | 2026-12-18 01:21 | Faster first load: heading font narrowed to the weights in use and to Latin and Cyrillic (245 KB to 133 KB); page weight 482 to 373 KB |
| `48c3d6b` | 2026-12-18 01:36 | Add a sourced Q&A base about Zcash and the fund in kk, ru, en |
| `0e9cec8` | 2026-12-18 01:36 | Add an offline helper: retrieval, CLI and evaluation |
| `067d42f` | 2026-12-18 01:36 | Add GET /api/ask and the /ask bot command |
| `392fdf0` | 2026-12-18 01:36 | Export chat-format training data and test the helper |
| `f728f14` | 2026-12-18 01:36 | Document the helper, its method and measured accuracy |
| `91bdac7` | 2026-12-18 01:41 | Add a third held-out question set for the helper (41 in-scope, 12 out-of-scope) |
| `06d81dd` | 2026-12-18 01:49 | Improve helper retrieval: transliteration table, light stemmer, stemmed word channel, 3+4-gram features, recalibrated threshold |
| `875cf64` | 2026-12-18 01:53 | Add an Ask page: offline helper in the web UI with examples, sources and an honest unknown state |
| `beaf318` | 2026-12-18 01:53 | Document the retrieval changes, the third held-out set and the Ask page; refresh numbers |
| `d576ca6` | 2026-12-18 02:01 | Treat Orchard and Ironwood as equal incoming pools; flag unknown pool names |
| `dec8451` | 2026-12-18 02:04 | Warn donors that Sapling-only and transparent addresses are not used by the fund |
| `8d45053` | 2026-12-18 02:06 | Document network upgrades: testnet NU8, zecd pre-release, Orchard and Ironwood pools |
| `789ecaa` | 2026-12-18 02:22 | README tests badge now follows the real test count and is checked with the other numbers |
| `c40fcbf` | 2026-12-18 03:29 | Donation page: focus the new panel, describe QR and copy buttons, accept a pasted vote key in the lookup box |
| `4f34d13` | 2026-12-18 03:29 | Add a prioritized UX backlog from a full walk of the demo |
| `dc6ed5d` | 2026-12-18 03:29 | Refresh project numbers after the new test |
| `9a2f233` | 2026-12-18 03:32 | Donation wait, missing pages, offline and copy failures: say what is really happening |
| `dd42422` | 2026-12-18 03:40 | Phone header: 44 px controls, one folded language button, Ask next to Audit |
| `197fd3a` | 2026-12-18 03:40 | Test the Ask floor on gibberish, copy failure, missing pages and offline wording |
| `d3814de` | 2026-12-18 03:40 | Update the UX backlog, project numbers and screenshots |
| `caa8606` | 2026-12-18 03:45 | Add a quiet epigraph from Abai to the README |
| `52c6d10` | 2026-12-18 03:45 | Close the page with a line from Abai, in Kazakh with ru and en |
| `be2757f` | 2026-12-18 03:45 | Explain why the project carries words from Abai |
| `3bdf9a7` | 2026-12-18 03:45 | Fail the i18n check when the closing quote lacks a translation |
| `b8461b6` | 2026-12-18 03:47 | Refresh generated project numbers after the footer quote |
| `fe3bc41` | 2026-12-18 03:57 | Read a fund's books as a list of events with stable keys |
| `2257ce0` | 2026-12-18 03:57 | Store follows, own codes and delivered keys in the bot database |
| `f9725b3` | 2026-12-18 03:57 | Add /follow, /unfollow, /following and /mycode notifications |
| `1158777` | 2026-12-18 03:57 | Document follow notifications and what they store |
| `75d2b8f` | 2026-12-18 04:14 | Demo: a labelled mock moment with spends the rules flag (before_finality, not_approved) |
| `f3fb13d` | 2026-12-18 04:17 | Keep demo test isolated from the flagged-spends switch; refresh test count |
| `3b0295a` | 2026-12-18 04:17 | Doctor: flag leftover HTML comments and '(... if any)' slots in the README |
| `8a62e70` | 2026-12-18 04:19 | Add a crowd estimate counted from the public ledger |
| `1b137e9` | 2026-12-18 04:21 | Return the crowd estimate with the campaign summary and payment request |
| `fc73de1` | 2026-12-18 04:21 | Bot: say what the audit-change notice compares (a recount from the viewing key) |
| `373e6dc` | 2026-12-18 04:21 | UX backlog: keep only open items |
| `1762cca` | 2026-12-18 04:21 | README: say exactly what is verifiable, add a Zcash-vs-transparent table, fold the reference sections |
| `50b1a10` | 2026-12-18 04:24 | Show a calm crowd tip under the payment link with a new-donor-code button |
| `38663ab` | 2026-12-18 04:24 | Explain the crowd estimate and its limits in the privacy page |
| `52a47e2` | 2026-12-18 05:21 | Live run: resumable two-phase flow with a spend height and a dry run |
| `9d033c7` | 2026-12-18 05:28 | Test the two-phase live run on fake wallets |
| `304191a` | 2026-12-18 05:28 | Keep the first live run as LIVE_RUN_1 and open the second record |
| `193a1a7` | 2026-12-18 05:28 | Add the live-run how-to and a README mark for the second run |
| `5bca182` | 2026-12-18 05:32 | Live run: claim from the organizers' faucet, scaled to one claim |
| `de32158` | 2026-12-18 07:21 | Add a read-only public demo mode with strict limits, a /healthz and a demo banner |
| `a79a202` | 2026-12-18 07:24 | Add python -m tools share and snapshot, a demo compose file, a health check and the public demo guide |
| `c978e12` | 2026-12-18 07:27 | Refresh the counted numbers after the new tests |
| `55ecc7a` | 2026-12-18 07:42 | README: build timeline regenerated from the history |
| `bb697ab` | 2026-12-18 08:24 | Let a public-demo visitor try the donor path in a private in-memory sandbox |
| `3881135` | 2026-12-18 08:28 | Pin the sandbox attacks in the red-team set, document the sandbox and refresh the counted numbers |
| `d716a7a` | 2026-12-18 09:20 | demo: say so when the port is busy, before wiping the database |
| `31090e2` | 2026-12-18 09:29 | Clean install: tests pass without Playwright, no httpx deprecation warning |
| `73b42f2` | 2026-12-18 09:31 | Keep the well-known httpx test client pinned as before |
| `ccce40e` | 2026-12-18 12:23 | Add live-run preflight: read-only readiness check with the next command |
| `4835fe7` | 2026-12-18 13:18 | Preflight: say what is missing when the watch wallet is not configured |
| `67b1d0a` | 2026-12-18 14:18 | Preflight test reads the committed fund.json, not the working copy |
| `eeafdca` | 2026-12-18 15:04 | README: team section filled in for a sole author |
| `b095b87` | 2026-12-18 20:52 | Audit: a missing proposal anchor is a flag unless anchors are required |
| `bfbe272` | 2026-12-18 20:55 | Explain: say the balance is recounted from the wallet's rows, not that it matches the wallet |
| `ef9bb5a` | 2026-12-18 20:57 | App image: copy tools/ and the Ask data the API uses at run time |
| `2968fe9` | 2026-12-18 21:00 | Bot: one chat that cannot be reached no longer stops notices for the others |
| `c08cd2f` | 2026-12-18 21:05 | API: the vote endpoint no longer takes a vote key seed |
| `570aec1` | 2026-12-18 21:08 | Test the donor path end to end: donate, confirm, vote, be counted, change the vote |
| `fbbb646` | 2026-12-18 21:35 | Map of where help comes from, by region, opt-in |
| `c8544a0` | 2026-12-18 21:38 | Region map: small yellow lights in both themes, softer glow |
| `6038b72` | 2026-12-18 21:43 | Region map: one plain yellow dot per region |
| `cf7935e` | 2026-12-18 21:50 | Payment request: atomic code check and insert, a race answers 409 |
| `5b4fd8f` | 2026-12-18 21:52 | Bot: a blocked or missing chat is forgotten whole |
| `4250183` | 2026-12-18 21:53 | Bot /ask: show the answer's caution note and match, as the page does |
| `7795c62` | 2026-12-18 21:56 | Delete unpaid payment requests after 90 days |
| `7193d56` | 2026-12-18 21:57 | Numbers: test count after the four fixes |
| `4cd5eed` | 2026-12-18 22:02 | Sync: a donation that vanished in a reorg stops counting even when the tip goes up |
| `0de7449` | 2026-12-18 22:41 | README: one-pipeline diagram (wallet, fund, audit) |
| `ba04c89` | 2026-12-19 01:54 | Contract and threat model: reorg with a rising tip, atomic code check, 90-day cleanup |
| `634d529` | 2026-12-19 01:54 | README: key numbers and a works-today / not-yet table on the first screen |
| `48c3fd5` | 2026-12-19 03:06 | demo-capture: headless clips of the web beats of the walkthrough (mock chain, dark and light) |
| `b781367` | 2026-12-19 03:23 | video-assets: en/kk/ru subtitles with timing rules, voice check and ffmpeg drafts of both videos |
| `895743e` | 2026-12-19 03:23 | Subtitle files, video assets guide and refreshed numbers |
| `e626903` | 2026-12-19 03:35 | Independent verification: crosscheck of the audit against your own wallet |
| `b618403` | 2026-12-19 03:42 | Add a five-minute reviewer guide: commands, code map, what is real, FAQ |
| `cf622a9` | 2026-12-19 03:44 | README: say plainly what exists for the public demo and what is still missing |
| `7802cec` | 2026-12-19 03:55 | Check an auditor pack in the browser: #/verify recomputes hashes and totals offline, with a sample and a tampered sample |
| `1c783ae` | 2026-12-19 04:07 | Show a readable label for spends paid before the result was final |
| `de7574d` | 2026-12-19 04:08 | Treat a non-JSON 200 answer as a failed load instead of a half-drawn page |
| `c2bf223` | 2026-12-19 04:13 | Compress and cache the static page; record first-load numbers |
| `8742924` | 2026-12-19 04:20 | Keep the offline snapshot working with deferred page scripts |
| `88c72cb` | 2026-12-19 04:20 | Test the refusals, fund-file readers and failure answers the coverage run showed untested; refresh numbers |
| `d2e1fb8` | 2026-12-19 04:36 | Run the testnet wallets in WSL2 without Docker Desktop (infra/wsl_wallets.py, docs) |
| `6532240` | 2026-12-19 04:36 | Refresh numbers after new tests |
| `e117dec` | 2026-12-19 04:43 | Docs: do not point a docs check at the untracked infra .env file |
| `465c37e` | 2026-12-19 06:58 | infra: wallet set run2 (fresh fund2 + watch2) for live.py, wsl_wallets.py and preflight |
| `e946f12` | 2026-12-19 07:05 | Fresh fund2: public viewing key and birthday, run 2 plan, numbers |
| `c060b81` | 2026-12-19 09:27 | Record the second live run: AUDIT PASS on a fresh fund, with the aborted first attempt explained |
| `fa3983f` | 2026-12-19 10:27 | Run 2 evidence: wallet export, audit snapshot and a test that the files agree |
| `819dc4c` | 2026-12-19 10:27 | Docs: two funds labelled (fund 1 = run 1, fund 2 = run 2), crosscheck MATCH 6 of 6 with explorer links |
| `0f14183` | 2026-12-19 10:30 | Docs: keep the second-run plan checkable on a clean clone |
| `032853d` | 2026-12-19 10:58 | Replay the second live testnet run as a read-only data source (CHAIN=replay) |
| `2907d70` | 2026-12-19 10:58 | Snapshot and share: --chain replay for the recorded run |
| `fb6da7d` | 2026-12-19 10:58 | Test and document the replay of live run 2 |

</details>

**During the event:** 59 commits, 2026-12-19 11:15 to 2026-12-19 14:04.

<details><summary>During the event: all 59 commits</summary>

| Commit | Time (UTC+5) | Subject |
|---|---|---|
| `68a70ec` | 2026-12-19 11:15 | Video capture: run-2 explorer pages, terminal replays of the committed audit and crosscheck, the #/verify beat |
| `c883483` | 2026-12-19 11:17 | Main video tells run 2: voiced per beat (en, kk, ru), pictures fitted to the voice, captions burnt in, output check |
| `ad697c0` | 2026-12-19 11:23 | README first screen: problem, run 2 proof, three ways to see it, honest status |
| `e1cb46b` | 2026-12-19 11:23 | Reviewer path starts with the replay snapshot, then crosscheck |
| `8fd095c` | 2026-12-19 11:27 | Inference backends for the explainer with a strict fact guard |
| `a2d1361` | 2026-12-19 11:27 | explain: --backend and --cost (helper's model calls vs the fund balance) |
| `56cffdb` | 2026-12-19 11:27 | Draft proposal: donors vote on paying the helper's inference in ZEC |
| `f86682b` | 2026-12-19 11:27 | Tests: guard, fallbacks, key hygiene, stub order flow, draft validation |
| `8d161b2` | 2026-12-19 11:27 | docs: AI helper, what leaves the machine and who pays |
| `7d8f5b6` | 2026-12-19 11:27 | Numbers: test count after the video tests |
| `b3debe5` | 2026-12-19 11:32 | Numbers: test count with the inference tests |
| `fa10030` | 2026-12-19 11:52 | Build log (before and during the event) and submission form text |
| `441304f` | 2026-12-19 12:01 | Proposals: conflict-of-interest disclosure and milestones |
| `a9e4c64` | 2026-12-19 12:02 | Docs: how the governance ideas map onto the repository, and what votes do and do not hide |
| `26816e7` | 2026-12-19 12:03 | Numbers: test count and page size with disclosures and milestones |
| `920e265` | 2026-12-19 12:03 | README in the template's order: at a glance, sections 1 to 8, before and during the event, then the extras |
| `3b486ce` | 2026-12-19 12:10 | Numbers after the governance and README merges |
| `7c3fbd8` | 2026-12-19 12:21 | Overpay charges are fractional cents: read captured_cents as a decimal, not int |
| `ad71fdb` | 2026-12-19 12:26 | Paid AI report: pay 0.001 ZEC with a memo, get a campaign's audit in plain words |
| `c32aaa7` | 2026-12-19 12:27 | In-browser verify test runs on Node 18 (Ubuntu's apt package): WebCrypto from require("crypto") |
| `59328b0` | 2026-12-19 12:27 | Silence Starlette's httpx2 deprecation notice in snapshot, audit and test output |
| `575d9f0` | 2026-12-19 12:27 | Doctor: commit subjects in the generated timeline are not README placeholders |
| `a3de148` | 2026-12-19 12:27 | python -m tools quickstart: venv, the main feature end to end on a fresh demo chain, run-2 evidence, quick tests, demo on a free port |
| `7cb725e` | 2026-12-19 12:27 | README install: one-command quick start, python3 on Ubuntu, Git Bash and PowerShell activation, python3-venv and port hints |
| `d5b99b7` | 2026-12-19 12:30 | Docs: the paid AI report, the live command sequence and the measured inference cost |
| `68d1ddf` | 2026-12-19 12:36 | Numbers after the paid report merge |
| `7e3cdaa` | 2026-12-19 12:37 | pytest -q prints its summary again: no -q in addopts (twice hid the passed/skipped line) |
| `a1a0836` | 2026-12-19 12:37 | Tools print UTF-8 under Git Bash, so Cyrillic paths are readable |
| `ffd4d0b` | 2026-12-19 12:37 | README testing: measured suite time on Windows and Ubuntu |
| `7294a85` | 2026-12-19 12:42 | README testing: what a plain install without the browser extra shows |
| `6f7fed1` | 2026-12-19 12:47 | Record two live paid reports on testnet: payment seen, Overpay inference, fact guard passed |
| `9c50347` | 2026-12-19 12:49 | docs/REVIEWER_RUN.md: a newcomer's timed run on Windows and Ubuntu, before and after |
| `2b3a673` | 2026-12-19 12:53 | Tally reads each transaction once: a duplicated donation row no longer doubles a vote weight |
| `86ee416` | 2026-12-19 13:00 | python -m tools club: student club voting on demo data, and a budget round |
| `22173e3` | 2026-12-19 13:05 | Compare page: proposals side by side and spending over time |
| `dc82f7e` | 2026-12-19 13:05 | Tests for the Compare page and kk / ru labels of the voting screens |
| `32c226e` | 2026-12-19 13:05 | Attack tests for every privacy and security claim |
| `eac3d34` | 2026-12-19 13:05 | Threat model: who sees what, what is not protected, every claim with its test |
| `2a90982` | 2026-12-19 13:06 | Numbers after the security claims tests |
| `89aa19c` | 2026-12-19 13:06 | docs/CLUB_VOTING.md: the four starter steps on demo data and on the page |
| `21653da` | 2026-12-19 13:10 | Numbers: test count and page weight after the club tool and Compare page |
| `7ec907e` | 2026-12-19 13:10 | Keep the local paid report book out of git |
| `3d48f52` | 2026-12-19 13:21 | Count votes block by block: a same-block copy counts for no one (subject reworded) |
| `d47bf23` | 2026-12-19 13:21 | Docs and page: say what a same-block or earlier-block vote copy can do |
| `6fc187f` | 2026-12-19 13:26 | Numbers: test count after the block-by-block vote rule |
| `00f9f6b` | 2026-12-19 13:30 | Club voting doc: same-block votes follow the block rule |
| `988fe5a` | 2026-12-19 13:30 | Paid reports: daily AI spend cap, report maker and day totals in core |
| `eb6f280` | 2026-12-19 13:31 | API: sell paid AI reports and deliver them from a background watcher (PAID_REPORTS=1) |
| `39c1262` | 2026-12-19 13:31 | Page: AI report flow with QR, memo, live status, report and books in kk/ru/en |
| `e9ee98b` | 2026-12-19 13:31 | Tests: paid reports on the page, in the API, on fake zecd and with the cap |
| `2c1a56a` | 2026-12-19 13:31 | docs/OVERPAY.md: the page flow and the hands-off mode |
| `ee7d79b` | 2026-12-19 13:38 | API: paid report POST routes exist only when the server sells reports |
| `9558579` | 2026-12-19 13:43 | Numbers: test count and page weight after the AI report page |
| `68c56fe` | 2026-12-19 13:50 | Record the hands-off paid report: quote over the API, paid on testnet, delivered by the server |
| `7cc37fb` | 2026-12-19 13:59 | Reviewer path: quickstart, club demo, the AI report page and the live paid reports |
| `aa73fad` | 2026-12-19 13:59 | Build log: commits made during the event, grouped, and the upstream pull requests |
| `9ef2ff3` | 2026-12-19 13:59 | Submission text: Category IV and the Overpay challenge, with the new parts |
| `9cae452` | 2026-12-19 13:59 | Docs index: paid reports, governance fit, reviewer run and the other unlisted pages |
| `a213ddb` | 2026-12-19 14:04 | README: one-screen summary with the run-2 proof and the live paid reports, evidence per area, upstream pull requests |

</details>
<!--timeline:end-->

## Use of AI tools

The code, tests and documentation in this repository were written with an AI coding assistant (Claude Code, Anthropic) working under the author's direction; this covers most of the code. The author chose the problem, the design and the Zcash features, ran every check described here (tests, regtest run, testnet runs, live paid reports), reviewed the results and asked for changes. Generated code was kept only after it passed the tests and the end-to-end runs. At run time the optional AI rewording uses a model through Overpay; its output is dropped unless it keeps every number of the audit.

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

Project license: MIT, see [LICENSE](LICENSE).

---

# More detail

The sections below go past the template: a picture tour, the live run in full, and every extra with the command that proves it.

## 30-second tour

The screenshots show the offline demo (a built-in demo chain, marked DEMO DATA on the page).

<table>
<tr>
<td align="center"><img src="docs/img/hero-dark.png" width="420" alt="Home page, dark theme"><br><sub>Dark theme</sub></td>
<td align="center"><img src="docs/img/hero-light.png" width="420" alt="Home page, light theme"><br><sub>Light theme (the page follows your system, and has a switch)</sub></td>
</tr>
</table>

<table>
<tr>
<td width="34%"><img src="docs/img/tour-donate.png" alt="Donate: donor code and secret vote key, then a QR to pay"></td>
<td width="66%"><img src="docs/img/tour-thread.png" alt="Timeline: every donation, proposal, vote and spend in block order"></td>
</tr>
<tr>
<td><b>1. Donate.</b> Your browser makes a donor code and a secret vote key (save them), then shows the QR. Scan it in a Zcash wallet; address, amount and memo are filled in.</td>
<td><b>2. Find your thread.</b> Type your donor code: your donation lights up in the list and on the timeline. Nobody else can tell which one is yours.</td>
</tr>
<tr>
<td colspan="2"><img src="docs/img/tour-vote.png" alt="A spend proposal with yes and no bars and a field for the secret vote key"></td>
</tr>
<tr>
<td colspan="2"><b>3. Vote.</b> Before the fund spends, it proposes the spend. You paste your vote key and choose yes or no; the vote is a 0.0001 ZEC shielded payment, weighted by what that code gave.</td>
</tr>
<tr>
<td colspan="2"><img src="docs/img/tour-audit.png" alt="Audit page: check the fund in three steps, report files with SHA-256, donation receipt"></td>
</tr>
<tr>
<td colspan="2"><b>4. Check it yourself.</b> The audit page gives the month's report (CSV, JSON) with SHA-256 hashes that the page re-computes in your browser, and the steps to import the viewing key into your own wallet. <code>python -m core.audit verify --mock</code> prints PASS or FAIL per number; a wrong number exits non-zero.</td>
</tr>
</table>

## Live testnet run

On 17 Dec 2026 (run 1, fund 1, key `infra/fund.ufvk.txt`) the whole scenario ran on public testnet with `infra/live.py`: six transactions in [docs/LIVE_RUN_1.md](docs/LIVE_RUN_1.md). Its audit passed, but the spend was mined at height 4,755,292, before the result was final (deadline + 10 = 4,755,299). Now `live.py spend` refuses (exit 2) until the result is final, and the tally flags such a spend as `before_finality` and leaves it out of `spent_zat` ([SECURITY_REVIEW F-28](docs/SECURITY_REVIEW.md)). Recounted under the current rules, run 1's spend `93ab1049…` carries that flag.

On 19 Dec 2026 run 2 repeated it on a fresh fund (fund 2, key `infra/fund2.ufvk.txt`) under the finality rule: <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n-->. Record and txids: [docs/LIVE_RUN.md](docs/LIVE_RUN.md); how to repeat it: [docs/LIVE_RUN_HOWTO.md](docs/LIVE_RUN_HOWTO.md).

## Beyond the basics

<details><summary>Show all extras and the command that proves each</summary>

| What | Proof |
|---|---|
| **Paid AI report.** 0.001 ZEC with a memo buys a campaign's audit in plain words; no model call before a confirmation, a txid read once, a daily AI spend cap, books of ZEC in vs Overpay cents out | `python -m tools paidreport demo`; `pytest tests/test_paid_report.py tests/test_paid_report_web.py`; [docs/OVERPAY.md](docs/OVERPAY.md) |
| **Club voting and a participatory budget** on demo data, driving the app's own API and audit | `python -m tools club demo`; `python -m tools club budget`; [docs/CLUB_VOTING.md](docs/CLUB_VOTING.md) |
| **Compare page.** Proposals side by side and spending over time, also in the run-2 replay | open `#/compare`; `pytest tests/test_compare_page.py` |
| **Disclosure and milestones.** A proposal's conflict-of-interest text is part of its anchored digest; spends count per milestone | `pytest tests/unit/test_governance_milestones.py`; [docs/GOVERNANCE_FIT.md](docs/GOVERNANCE_FIT.md) |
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
| **Regression table**, data and privacy page, printable poster, sync health banner, explorer links, public demo with a per-visitor sandbox | [docs/REGRESSIONS.md](docs/REGRESSIONS.md), [docs/DATA.md](docs/DATA.md), `python -m tools poster baspana-almaty --url https://your.fund`, [docs/PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md) |
| **CI** on Ubuntu and Windows: tests, audit, pip-audit, gitleaks | [.github/workflows/ci.yml](.github/workflows/ci.yml) |

</details>

## What's next

- A crosscheck with a second, independent wallet; then a dedicated main-net account per fund, and paid reports that load real Overpay credits.
- Threshold (FROST) custody so the fund's spends need several keyholders, closer to binding the vote ([design note](docs/FUTURE_FROST.md)).
- The same audit in the browser (WebAssembly light client), so an auditor needs no Docker.
- Receipt hashes in spend memos, and disclosure of a single donation instead of the whole account key.

> «Адамшылықтың алды — махаббат, ғадаләт, сезім.»
> The beginning of being human is love, justice, feeling. (Abai, Qara sözder, Word 45; translation ours)

No passwords, keys, seed phrases or tokens are stored in this repository. The only keys here are the viewing keys of the two testnet funds (`infra/fund.ufvk.txt` = fund 1, run 1; `infra/fund2.ufvk.txt` = fund 2, run 2), which are public by design.
