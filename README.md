<div align="center">

# Ashyq Qor
**Ашық қор: the open fund**

A charity fund on Zcash where the giver stays hidden and every coin's path is public.

*«Оң қолың бергенді сол қолың білмесін»*<br>
Let not your left hand know what your right hand gives.

<sub><i>«Адамның баласы — бауырың.»<br>A human being's child is your brother. (Abai, Qara sözder, Word 37; translation ours)</i></sub>

<table>
<tr>
<td align="center"><img src="docs/img/hero-dark.png" width="420" alt="Home page, dark theme"><br><sub>Dark theme</sub></td>
<td align="center"><img src="docs/img/hero-light.png" width="420" alt="Home page, light theme"><br><sub>Light theme (the page follows your system, and has a switch)</sub></td>
</tr>
</table>

[![CI](https://github.com/waynescript1-ctrl/ashyq-qor/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![tests: 1190 passed](https://img.shields.io/badge/tests-1190%20passed-2ea44f)
![own red team: 0 of 41 attacks accepted](https://img.shields.io/badge/own%20red%20team-0%20of%2041%20accepted-2ea44f)
![network: Zcash testnet](https://img.shields.io/badge/network-Zcash%20testnet-f4b728)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

## At a glance

| Question | Short answer | Where |
|---|---|---|
| Does the main feature work end to end? | Yes, on public Zcash testnet: two donations, an anchored proposal, two weighted votes, a spend after the result was final, then <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n--> from a watch-only wallet | [The proof](#the-proof) |
| How is Zcash used? | Shielded payments, encrypted memos (donor code, vote, receipt, proposal anchor), one published unified full viewing key (ZIP-316), ZIP-321 payment links, optional Zcash names | [3. Zcash Integration](#3-zcash-integration) |
| Who benefits, what is new? | Small funds and volunteer collections, their donors and anyone who checks them. New: hidden givers, open books and donor voting at once | [2. Project Description](#2-project-description) |
| What stays private, how? | Who gave and voted (a random donor code, no name or address), the donor's wallet, and the spending key (never on the server). Amounts, votes and spends are public by choice | [What information remains private](#what-information-remains-private) |
| Can I run and test it from this page? | Yes: offline demo in about five minutes, <!--n:tests_passed-->1190<!--/n--> tests, a static replay of run 2 | [4. Installation](#4-installation), [6. Testing](#6-testing) |

Most of the project was built before the event, which the rules allow; [what was built when](#work-before-the-event-and-during-it).

## Contents

[At a glance](#at-a-glance) · [1. Team](#1-team) · [2. Project Description](#2-project-description) · [The proof](#the-proof) · [Three ways to see it](#three-ways-to-see-it) · [3. Zcash Integration](#3-zcash-integration) · [4. Installation](#4-installation) · [5. Running the Project](#5-running-the-project) · [6. Testing](#6-testing) · [7. Project Limitations](#7-project-limitations) · [8. Demo](#8-demo) · [Before and during the event](#work-before-the-event-and-during-it) · [AI tools](#use-of-ai-tools) · [Licenses](#third-party-code-and-licenses) · [30-second tour](#30-second-tour) · [Live testnet run](#live-testnet-run) · [Beyond the basics](#beyond-the-basics) · [What's next](#whats-next) · [All docs](docs/README.md)

## 1. Team

- Name: Begzat Amangeldi
  - Role: sole author: product, Zcash integration (zecd watch-only wallet, regtest and testnet stack), backend, governance, web page, Telegram bot, documentation, the Unstoppable fork

The project is built by one person. Commits signed "Wayne (laptop)" come from a second computer of the same author, not from another person; pull requests #5 to #11 were merged on GitHub by the account waynescript2-ctrl.

## 2. Project Description

### What problem does your project solve?

Charity collections (medical treatment, animal shelters, village schools) attract fraud because donors cannot see where the money goes. A bank transfer to a personal card shows the organiser the donor's full name and still proves nothing about spending. Even an honest organiser decides alone what to spend on.

Donors want three things that normally conflict: the fund's books are public, the donor stays private, and donors have a say in spending.

### Who is it for?

- Small foundations, volunteer groups and community collections that want to prove they spend honestly.
- Donors who want to check that their payment arrived and vote on spending without publishing their name or wallet.
- Journalists, other donors and auditors who want to verify a fund's books and a vote's result without trusting its operator.

### How does it work?

1. **Request.** The donor opens a campaign (web page or Telegram bot). The browser makes a random 16-character vote key and derives an 8-character donor code from it (PBKDF2, `core/votekey.py`, `web/votekey.js`). The page shows a ZIP-321 link and QR with the fund's address, the amount and the memo `AQ1|<campaign>|<donor_code>`. The server never sees the vote key.
2. **Pay.** The donor scans the QR in a Zcash wallet and sends a shielded payment. Only the amount and the memo reach the fund.
3. **Detect.** A watch-only zecd wallet, created from the fund's viewing key (UFVK), sees the incoming note and its memo. The API polls it and stores rows in SQLite (idempotent, reorg-safe).
4. **Publish.** The page lists raised, spent and balance, every donation (amount, time, masked donor code) and every spend with its receipt memo.
5. **Decide.** The fund publishes a spend proposal (title, amount, recipient, deadline block) and pins its sha256 on chain in a self-transfer memo. A donor votes with a 0.0001 ZEC payment whose memo names the proposal, the donor code, yes or no, and the next key of the vote-key chain. Weight is that code's confirmed donations before the deadline; the last valid vote of a code counts.
6. **Spend.** The fund spends from its own wallet, not our server, with a memo that names the proposal and gives a receipt. The page links the spend to the proposal and flags a spend that was not approved, came before the result was final, or exceeds the approved amount.
7. **Verify.** The donor finds their donation by code. Anyone imports the published UFVK with its birthday height into their own wallet and gets the same list and the same tally (`python -m core.governance proposals.json`).

**Why a vote key.** Donor codes are visible to everyone who holds the viewing key, so a code alone cannot authorise a vote. Each vote reveals the next key of a hash chain derived from the secret vote key. A revealed key cannot be reused or extended by anyone else, so copied votes are ignored (`stale_key`), and the donor can change their vote. Memo formats and details: [CONTRACT.md](CONTRACT.md#vote-keys-corevotekeypy). Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Threat model: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md). Related projects and how this differs: [docs/PRIOR_ART.md](docs/PRIOR_ART.md).

### What is new

The giver is never named (a donor code, not a person), yet the books are open and donors vote, weighted by what they gave. Each donation is a thread in a felt carpet (*текемет*): the threads are visible, the weavers are not, and you find your own thread by your code.

How this differs from existing approaches ([docs/PRIOR_ART.md](docs/PRIOR_ART.md)):

- **ECC's viewing-key essay** suggests that a charity may publish its viewing key; we add the donor flow, spends with receipts, donor voting and a recompute tool.
- **Monero General Fund** publishes a view key so incoming funds can be checked; here every spend also carries a memo saying what it was for, under a proposal donors voted on.
- **zecdonations** (ZecHub Hackathon 2025) has campaign pages with a shielded address and a goal, but no published key, donor codes, spend accounting or voting.

### The proof

Real run on public Zcash testnet, 19 Dec 2026, on a fresh fund ([record and txids](docs/LIVE_RUN.md)):

- **Audit:** <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n--> from a throwaway watch-only wallet, with zero flagged spends.
- **Spend after finality:** the spend was mined at block 4,761,184, after the vote result became final (block 4,761,181). The rules would flag it otherwise.
- **The wallet's own list agrees:** `python -m tools crosscheck` matched 6 of 6 transactions (direction, amount, height, memo start) between our audit and the watch-only wallet's own transaction list ([MATCH 6/6](docs/INDEPENDENT_VERIFICATION.md)). Both come from the same wallet, so this checks our parsing, not a second node; a check with another wallet is still to do.
- **Run 1 (17 Dec 2026) found a mistake:** its spend was paid before the result was final and its audit still passed. The rules now flag such a spend and the script refuses to send it ([LIVE_RUN_1.md](docs/LIVE_RUN_1.md), [details below](#live-testnet-run)).

Offline: <!--n:tests_passed-->1190<!--/n--> tests pass; the authors' red team tries <!--n:redteam_total-->41<!--/n--> attacks and <!--n:redteam_accepted-->0<!--/n--> are accepted; the recount on the demo chain ends <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->. The red team and the audit script are written by the authors: this is self-review.

### Three ways to see it

1. **Open the replay (about a minute).** A static copy of run 2 that opens from a file, no server, no network:

   ```bash
   pip install -r requirements-dev.txt          # inside the venv from the Quick start below
   python -m tools snapshot --chain replay      # writes dist/snapshot-live2/
   ```

   Open `dist/snapshot-live2/index.html`. The page shows run 2's books with a link to each transaction and the banner "replay, not live". Its `#/verify` page recomputes the auditor pack's hashes in your browser. Details: [docs/PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md#replay-of-the-second-live-run).
2. **Run the offline demo (five minutes).** `python -m tools quickstart` (one command from a fresh clone) or `python -m tools demo`, then open http://127.0.0.1:8000: donate, vote and read the audit on a built-in demo chain ([Quick start](#quick-start), [two-minute walkthrough](docs/TRY_IT.md)).
3. **Check it yourself.** Import the fund's public viewing key (`infra/fund2.ufvk.txt`, start block `infra/fund2.birthday.txt`) into your own watch-only wallet and compare. Steps: [docs/INDEPENDENT_VERIFICATION.md](docs/INDEPENDENT_VERIFICATION.md). For reviewers there is a five-minute path: [docs/FOR_REVIEWERS.md](docs/FOR_REVIEWERS.md).

## 3. Zcash Integration

### How does your project use or contribute to Zcash?

Zcash is the product, not a payment add-on. Public books and private donors at the same time need shielded notes plus viewing keys:

- **Shielded payments** hide the donor's address, balance and other activity.
- **Encrypted memos** carry the donor code (incoming), the receipt (outgoing), the vote and the proposal anchor, so the ledger describes itself and needs no off-chain database to be trusted.
- **A full viewing key (UFVK), watch-only.** It contains the outgoing viewing key, so spends and their memos are visible too. An incoming-only key would hide the spending side.
- **ZIP-321 payment links** put address, amount and memo into one QR, so donors cannot mistype the memo. The amount counted is the one on the chain, not the one in the link.

### Why Zcash

Only here do donor privacy and an open treasury hold together by mathematics instead of a promise: shielded notes hide the giver, and a viewing key decrypts one account's notes in both directions, with memos. A transparent chain would expose donors; a privacy coin without full viewing keys could not show the spending side. Sapling (2018) brought the incoming and outgoing viewing key design; NU5 (2022) brought Orchard on Halo 2 and unified viewing keys (ZIP-316), which this project publishes. On today's testnet (NU8) payments to Orchard receivers land in the Ironwood pool introduced in 2026 ([report](https://www.theblock.co/news/ecosystems/2026-07-28-zcash-ironwood-upgrade-launching-new-shielded-pool-after-orchard-vulnerability-409934)).

### Which Zcash tools, libraries or protocols does it use?

| Item | Use |
|---|---|
| ZIP-321 (payment request URIs) | `zcash:` links with `amount` and base64url `memo`; always single-recipient, never `address.1` / `amount.1`, because some wallets pay only the first recipient (`core/zip321.py`, `core/requests.py`) |
| Zcash names (ZNS) | optional `zns_name` per campaign in `infra/fund.json`: the audit resolves it on the testnet resolver and checks that it points to the published address, is not expired and the resolver uses the pinned `zns_registry_key`; `name_payment_uri` builds the payment link for a name (`core/zns.py`) |
| ZIP-316 (unified addresses, UFVK) | One diversified address per campaign; the published viewing key |
| Shielded memos (512 bytes) | `AQ1\|...` donation, spend, vote and anchor formats, see [CONTRACT.md](CONTRACT.md) |
| zecd 0.11.0-rc1 | Watch-only wallet from the UFVK, lists both directions with memos (`core/chain_zecd.py`, `infra/`); also the fund and donor wallets in the demo and regtest |
| testnet.zec.rocks (lightwalletd) | Chain data source on testnet |
| zebra 8.0.0 | Private regtest chain for the end-to-end run (`infra/regtest/run_regtest.py`) |

### What Zcash gives this fund

| What Zcash gives a fund that a transparent chain cannot | What is still public |
|---|---|
| A donor is not linkable to the fund's address or to their other gifts | That the fund received some amount in some block. A donor who reuses a code or writes identifying text links their own gifts; with few donors, timing alone can point to someone |
| Amounts and memos are readable only by the fund and by anyone it shows its viewing key to | Everything, to whoever holds the key. This fund publishes it, so donations, votes, spends and receipts are public by choice |
| The fund proves its books without exposing donors: totals, votes and spends are recomputed from the key | The fund's whole account history, forever: a published key cannot be revoked. Receipt texts stay the fund's own words |
| Selective publication: the same key can be published to everyone or shown to one auditor | Which of the two the fund chose is itself visible: a fund that publishes nothing cannot be checked |

### What information remains private?

- **Who donated or voted.** No name, phone, account or wallet address is stored with a donation. The donor code comes from a random vote key that stays with the donor.
- **The donor's wallet.** The fund's viewing key reveals nothing about the donor's other transactions or balance.
- **The fund's spending key.** It never touches the server; the watch-only wallet refuses to send (`-4 Private keys are disabled`).

### Who can access this information?

- **Everyone with the viewing key or the page:** every donation's amount, block and memo (donor code, optional short text); every vote (code, choice, weight); every spend's amount, receipt memo and block; the balance.
- **The donor only:** the link between their donor code and themselves, and their vote key.
- **The operator of the web server and bot:** request timing and IP addresses at the moment of a request. The bot also keeps `chat ↔ donor code` until it has sent the "received" message, and `chat ↔ campaign` for chats that asked for vote reminders. No access logs are written. See [PRIVACY.md](PRIVACY.md) and [docs/DATA.md](docs/DATA.md).

### What the network enforces, what you trust us for, and what it costs

The network enforces: donors' addresses and balances stay hidden; only the spending key moves the money, and the server has none; a mined donation, vote or spend cannot be changed; everyone with the UFVK decrypts the same rows, so the tally is a pure function of them; only the fund can send an anchor, so a proposal's text is pinned before voting; a vote needs the next key of the donor's chain, so a copy in a later block is ignored and a copy in the same block counts for no one (a copy mined in an earlier block can win once, until the donor votes again: [THREAT_MODEL.md](docs/THREAT_MODEL.md) G3).

You trust the operator that: the published key belongs to the account the QR codes pay into (check by importing it and finding your own donation); receipt texts are true (the chain proves a spend and its memo, not what was bought); the fund follows the vote (a spend that ignores it is flagged, not blocked, as there is no multisig yet); and the page shows the chain faithfully (recompute with your own wallet).

The price of openness: **a published UFVK is permanent and cannot be revoked.** Everyone sees all past and future transactions of that account. Use a dedicated account per fund, never a personal wallet. The full table, with the light-server trust and the wallet data directory, is in [docs/TRUST.md](docs/TRUST.md).

### Contributing back to the ecosystem

- [docs/ECOSYSTEM_FINDINGS.md](docs/ECOSYSTEM_FINDINGS.md): 10 findings from building on Zcash (a wallet that drops ZIP-321 memos, parsers that disagree, a faucet on a fork, viewing-key guidance for public funds), each with evidence, impact, what we fixed here and what is still open.
- [docs/UNSTOPPABLE_FIXES.md](docs/UNSTOPPABLE_FIXES.md): four patches for the memo bug in Unstoppable Wallet, with before and after screenshots (written and tested, not yet submitted).
- [docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md): the memo format, vote keys and tally rules as a ZIP-style draft (not submitted) with 54 test vectors that `tests/test_zip_draft_vectors.py` keeps in step with the code.

## 4. Installation

### Quick start

Offline, no Docker, no keys. One command, with the Python you already have (3.12+; on Ubuntu it is `python3`, on Windows `python`):

```bash
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor
cd ashyq-qor
python3 -m tools quickstart       # Windows: python -m tools quickstart
```

It makes `.venv`, installs `requirements-dev.txt`, walks the main feature on a fresh demo chain (create a campaign, donate, vote, spend after the result is final, recount: PASS or FAIL per number), checks the run-2 evidence (crosscheck MATCH 6 of 6, the static replay in `dist/snapshot-live2/`), runs a quick subset of the tests, then starts the demo on the first free port from 8000 and prints its URL. About a minute on a laptop; `--no-serve` stops before the server. Ctrl+C stops the demo.

The same by hand:

```bash
python3 -m venv .venv             # Windows: python -m venv .venv
. .venv/bin/activate              # Git Bash: . .venv/Scripts/activate   PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m tools demo              # then open http://127.0.0.1:8000
```

If `python3 -m venv` fails on Debian or Ubuntu, run `sudo apt install python3-venv` first. If port 8000 is taken, `python -m tools demo` says so: add `--port 8001`. A two-minute walkthrough of the page: [docs/TRY_IT.md](docs/TRY_IT.md). Running a fund of your own: open `#/start` on the page.

**Earlier checks.** The whole flow (two donations, a proposal, two weighted votes, a replayed vote key that is ignored, a spend naming the proposal) passes end to end on a private regtest chain with real zecd wallets and zebra 8.0.0 ([log](infra/README.md#works)). A recount from only the published viewing key and its start block (a throwaway watch-only wallet, independent of our server; the script is ours, not a third-party audit) passes on public testnet (13/13 at block 4,754,128). Category: Governance & Coordination. Network: Zcash testnet only.

### Step by step

- Prerequisites:
  - Python 3.12+ and Git
  - Node.js 18+ (optional: only for the page-rendering and in-browser verify tests, skipped without it)
  - Docker (only for the live testnet stack and the regtest run)
  - For a live testnet payment: a Zcash testnet wallet (zecd, Zingo, Zodl) with test coins (TAZ)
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

- Configuration requirements: none for the offline demo (`CHAIN=mock` is the default). The variables are listed in [CONTRACT.md](CONTRACT.md#api-api-json). `.env` files are git-ignored; no secret is needed to run the public page.
- Commands to run the project:

```bash
python -m tools quickstart                         # from a fresh clone: .venv, the main feature end to end, quick tests, demo on a free port
python -m tools doctor                             # is this machine ready (Python, deps, Docker, zecd, port, keys)
python -m tools demo                               # offline demo with DEMO DATA, payments complete by themselves
python -m api                                      # the same chain without autopay: http://127.0.0.1:8000
python -m bot --dry-run                            # the Telegram bot in the console, demo data
docker compose up --build                          # live testnet: watch-only zecd + the app, then open http://127.0.0.1:8000
```

Every `python -m tools <command>` has a `make <command>` twin (`make help` lists them); the Python form works the same on Windows, Linux and macOS. On Windows PowerShell set variables with `$env:MOCK_AUTOPAY=10; python -m api`. The ledger is kept in `data/ashyq.sqlite`; delete `data/` for a fresh demo.

On testnet the watch-only wallet is created on first start from the public UFVK and its birthday (`infra/fund.birthday.txt`) and syncs through testnet.zec.rocks in about a minute. Campaigns and proposals come from `infra/fund.json`. The fund's spending wallet and a donor wallet are separate containers ([infra/README.md](infra/README.md)).

## 6. Testing

- Steps to test the project:

```bash
python -m pytest -q                      # offline, 1.5 to 2.5 min (ends with "N passed, 1 skipped")
python -m tools check                    # doctor, i18n, a11y, secret scan, independent audit, red team, tests: one PASS/FAIL
python -m tools pipeline                 # all of that plus coverage, bench, history scan, pip-audit, screenshots: docs/pipeline/REPORT.html
python infra/regtest/run_regtest.py      # private regtest chain in Docker, about 3 min
python infra/regtest/run_live_regtest.py # the infra/live.py scenario on regtest, about 3 min
```

- Expected results: <!--n:tests_passed-->1190<!--/n--> passed, <!--n:tests_skipped-->1<!--/n--> skipped (an optional QR decode test that needs `pyzbar`) when the browser extra is installed (`pip install playwright` and `python -m playwright install chromium`). A plain install from `requirements-dev.txt` skips those six browser tests too (and one more without `ffmpeg`), so it shows six or seven fewer passed and as many more skipped. A newcomer's measured run on Windows and Ubuntu: [docs/REVIEWER_RUN.md](docs/REVIEWER_RUN.md). The regtest run ends with `REGTEST E2E OK` after checking the API's tally and totals against the chain and both wallets' balances ([sample output](infra/README.md#works)); the live regtest run ends with `AUDIT PASS` and `LIVE REGTEST OK`. On the demo chain `python -m core.audit verify --mock` ends with <!--n:audit_mock-->PASS: 40/40 checks<!--/n-->.

Speed on one laptop core (<!--n:bench_os-->Windows 11<!--/n-->, Python <!--n:bench_python-->3.13<!--/n-->, `python -m tools bench`): syncing <!--n:bench_rows-->20,000<!--/n--> chain rows takes <!--n:bench_sync_s-->0.24<!--/n--> s. The page is <!--n:page_files-->10<!--/n--> files, <!--n:page_kb-->440<!--/n--> KB, with <!--n:page_third_party-->0<!--/n--> third-party requests. Every number in this README is regenerated by `python -m tools numbers`, and a test fails when one drifts. The full benchmark, the audit commands and a command per claim: [docs/VERIFY.md](docs/VERIFY.md).

## 7. Project Limitations

### Status: works today, not yet

| Works today | Not yet |
|---|---|
| Donation page, vote and audit page in kk / ru / en, light and dark | A hosted demo link (the replay and the demo run from your machine) |
| Two live runs on public testnet; run 2 passes the audit with a spend after finality and matches the watch-only wallet's own transaction list | Review by anyone outside the authors |
| Replay of run 2 as a static snapshot; `#/verify` page; offline demo on a built-in chain; a hardened public mode with a per-visitor sandbox ([docs/PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md)) | Main net (testnet only) |
| Detect, tally, flag and recount from the viewing key alone | Threshold (multisig) custody: a spend against a vote is flagged, not blocked |
| Telegram bot: follow, ask, donate | A video |

- Incomplete features:
  - Two live testnet runs so far. Run 1 (six transactions, [docs/LIVE_RUN_1.md](docs/LIVE_RUN_1.md)): its spend was mined before the vote result was final, which the current rules flag. Run 2 (six transactions, [docs/LIVE_RUN.md](docs/LIVE_RUN.md)) was made under the finality rule and cross-checked against the watch-only wallet's own transaction list ([docs/INDEPENDENT_VERIFICATION.md](docs/INDEPENDENT_VERIFICATION.md)). Main net is not supported.
  - Proposals are published by the fund in `infra/fund.json`. The on-chain anchor is checked and flagged, but blocks approval only with `REQUIRE_ANCHOR=1`; the fund has to send each anchor itself.
  - Quorum is opt-in per proposal (`quorum_bps`). Without it a proposal passes with more yes than no weight among those who voted.
  - A vote is a public mandate, not a multisig: the chain cannot stop the fund from spending against it; the page flags such spends. Threshold (FROST) custody is future work ([design note](docs/FUTURE_FROST.md)).
  - The check that an address belongs to the key needs the auditor's own zecd (`--ufvk` starts one in Docker). The page shows the key's fingerprint but cannot run the check in the browser.
- Known issues and trust limits (details in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)):
  - **Network upgrades ([docs/NETWORK_UPGRADES.md](docs/NETWORK_UPGRADES.md)).** We run on testnet, which is on NU8. zecd 0.11.0-rc1 is a pre-release whose release notes do not mention NU8 or Ironwood; that it works with them is verified only by our own live run on 2026-12-17. Main net was not tested. ZIP 318 (Orchard to Ironwood migration) and ZIP 326 (wallet changes) are drafts. The fund uses Orchard-only Unified Addresses; after NU6.3 payments to their Orchard receiver land in the Ironwood pool, and the ledger and the report count both pools. Donor wallets must support NU6.3 and NU8; Sapling-only and transparent addresses are not used by the fund.
  - **Testnet only, no third-party audit.** Internal review and residual risks: [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md). Reporting: [SECURITY.md](SECURITY.md). Data and deletion: [PRIVACY.md](PRIVACY.md) (kk/ru/en).
  - **The UFVK is permanent and all-or-nothing.**
  - **Spend receipts are self-reported.**
  - **Votes cost 0.0001 ZEC plus the network fee**, and the vote coins stay in the fund.
  - **Vote keys are bearer secrets.** Whoever holds the 16-character key can vote for those donations; losing it loses the vote, not the donation. Votes are public to key holders (code, choice, weight).
  - **Linkability.** A donor who reuses a code or writes identifying text in the memo links their donations to each other, publicly. With few donors, timing alone can identify someone.
  - **The bot operator sees metadata** (chat ↔ donor code while waiting to notify, request timing). With `PUBLIC_URL` set the bot never sees a vote key; without a page (or with `BOT_VOTE_KEYS=bot`) it makes and takes the seed.
  - Detection depends on block confirmation and the polling interval (20 s by default).
  - **Viewing key birthday.** An auditor must import the UFVK with its birthday height; a wallet that starts scanning later shows nothing.

## 8. Demo

- Link to your video presentation: will be added with the submission (script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md))
- Link to your application (if available): not hosted; it runs locally in one command (offline demo above, or `docker compose up --build` on testnet)

## Work before the event and during it

Starting before the event was allowed if disclosed, so here it is plainly: **most of this project was built before Zcash Build Weekend** (from 16 Dec 2026). The last commit before the start (19 Dec 2026 11:00, UTC+5) is `fb6da7d`; that includes both live testnet runs, the crosscheck evidence and the replay of run 2. During the event: the narrated video, the inference adapter (with Overpay as one backend), this README to the event's template, and the build log. Summary, third-party code and AI use: [docs/BUILD_LOG.md](docs/BUILD_LOG.md). The full list below is generated from `git log` and checked by a test.

<!--timeline:begin-->
Generated by `python -m tools timeline` from `git log --no-merges` through commit `fa100302ead10b068aba12d3dd08bdfd5a32a66c`. The event started 2026-12-19 11:00 (UTC+5); each commit is placed by its commit time.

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

**During the event:** 12 commits, 2026-12-19 11:15 to 2026-12-19 11:52.

<details><summary>During the event: all 12 commits</summary>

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

</details>
<!--timeline:end-->

## Use of AI tools

The code, tests and documentation in this repository were written with an AI coding assistant (Claude Code, Anthropic) working under the author's direction; this covers most of the code. The author chose the problem, the design and the Zcash features, ran every check described here (tests, regtest run, testnet sync), reviewed the results and asked for changes. Generated code was kept only after it passed the tests and the end-to-end runs.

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

Project license: MIT, see [LICENSE](LICENSE).

---

# More detail

The sections below go past the template: a picture tour, the live run in full, and every extra with the command that proves it.

## 30-second tour

The screenshots show the offline demo (a built-in demo chain, marked DEMO DATA on the page).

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
<td colspan="2"><b>4. Check it yourself.</b> The audit page gives the month's report (CSV, JSON) with SHA-256 hashes that the page re-computes in your browser, and the steps to import the viewing key into your own wallet.</td>
</tr>
</table>

**5. Audit verdict.** One command recomputes every total and vote from chain rows only and compares each number with what the app shows:

```text
$ python -m core.audit verify --mock
  PASS  rows are unique (txid, direction): 37 rows
  PASS  fund raised = campaigns + unassigned: 1242475678 = 1242475678 zat
  ...
PASS: 39/39 checks
```

A wrong number turns its line into FAIL and the command exits non-zero; the live run below shows a real one. Your own donation receipt: `python -m core.audit receipt --mock EM0XNZNH`.

Do not want to trust our script? [Check with your own wallet and `python -m tools crosscheck`](docs/INDEPENDENT_VERIFICATION.md).

## Live testnet run

On 17 Dec 2026 (run 1, fund 1, key `infra/fund.ufvk.txt`) the whole scenario ran on public testnet with `infra/live.py`: six transactions, recorded with heights and memos in [docs/LIVE_RUN_1.md](docs/LIVE_RUN_1.md). On 19 Dec 2026 run 2 repeated it on a fresh fund (fund 2, key `infra/fund2.ufvk.txt`) under the finality rule: [docs/LIVE_RUN.md](docs/LIVE_RUN.md).

| step | transaction |
|---|---|
| donation 0.06 ZEC | [2d1815b9…](https://testnet.cipherscan.app/tx/2d1815b963b03af3251beba075cd4afdd162329f2817b51a73fa4f3993fa5ae7) |
| donation 0.03 ZEC | [66576fd9…](https://testnet.cipherscan.app/tx/66576fd94f8fe5385ea29ab0a10760448bf0b64308924a92e1ba5721e7bbe25d) |
| anchor of P1's text | [44d409c6…](https://testnet.cipherscan.app/tx/44d409c6196ce7736af1c1a0aec0299ee82b42886a22b633844bc5fa6cda6b4d) |
| vote yes | [e518f53b…](https://testnet.cipherscan.app/tx/e518f53b3bd5f91ad1589fa3411110b540b8804dd00e86157d259c482e0488e0) |
| vote no | [eaab1ae4…](https://testnet.cipherscan.app/tx/eaab1ae4f4d21b4ba0b62f9679ef5b5681a25e1033ad651092c2c051ddcda5bd) |
| spend 0.05 ZEC under P1 | [93ab1049…](https://testnet.cipherscan.app/tx/93ab1049b22a2d333e3a6fe555d54f0c58bbcb55ae6018ee2d800792eb75d3e0) |

`python infra/live.py audit` ended with **AUDIT PASS**: the app's totals and P1's tally matched a recount from the watch-only wallet. P1 was approved (yes 0.06, no 0.03 ZEC).

**One mistake in that run.** The spend was mined at height 4,755,292, three blocks after P1's deadline (4,755,289) and before the result was final (deadline + 10 = 4,755,299). `live.py spend` only printed a note and sent it, and the audit passed because it checks that the app and the recount agree, not when the fund paid.

**What changed.** `live.py spend` now refuses (exit 2) until the result is final. The tally flags a spend mined at or before deadline + 10 as `before_finality` and leaves it out of `spent_zat` ([SECURITY_REVIEW F-28](docs/SECURITY_REVIEW.md)). The rows above are left as recorded. Recounted under the current rules, P1 is still approved, the spend `93ab1049…` carries `before_finality`, and `python -m core.audit verify` reports "P1 spends backed by the vote" as FAIL for it. We checked this on the recorded rows, not yet against the live wallet.

**Second run.** <!--n:live2_status-->AUDIT PASS 8/8 on a fresh fund (19 Dec 2026)<!--/n-->. Record: [docs/LIVE_RUN.md](docs/LIVE_RUN.md); how to repeat it: [docs/LIVE_RUN_HOWTO.md](docs/LIVE_RUN_HOWTO.md).

## Beyond the basics

<details><summary>Show all extras and the command that proves each</summary>

Everything below goes past the template's requirements. Each row names the command or file that shows it.

| What | Proof |
|---|---|
| **Viewing-key audit.** Starts from only the public UFVK and its birthday, runs a throwaway watch-only wallet, recomputes every total and vote from chain rows, prints PASS or FAIL per number. PASS 13/13 on public testnet, <!--n:audit_mock-->PASS: 40/40 checks<!--/n--> on the demo chain | `python -m core.audit verify --mock`; `make verify-testnet` |
| **Red team.** <!--n:redteam_accepted-->0<!--/n--> of <!--n:redteam_total-->41<!--/n--> attacks accepted (the attack set was written by the authors; add yours in `tools/redteam.py`): forged, replayed and double votes, late votes, votes on unconfirmed or foreign weight, under and overpayment, confusable and oversized memos, outside anchors, spends nobody approved, a reorg. Each goes through sync, tally and the audit | `python -m tools redteam` |
| **Finality rule.** A spend mined before the vote result is final (deadline + 10 blocks) is flagged `before_finality` and not counted; the live script refuses to send one. Born from a real mistake in our testnet run | `pytest tests/unit/test_governance.py -k finality`; [docs/LIVE_RUN_1.md](docs/LIVE_RUN_1.md) |
| **Hashed monthly reports.** `report.csv`, `report.json` and `SHA256SUMS`; the same chain rows give the same bytes, so the page and the command print the same hash. Cells that start with `=`, `+`, `-` or `@` are quoted | `python -m core.audit report --mock --month 2026-12 --out reports`; `pytest tests/test_report_api.py` |
| **Offline audit.** `export` writes rows, campaigns, proposals and the app's answers into one hashed file; `verify --from-export` recomputes everything later with no network; an edited file is refused | `python -m core.audit export --mock --out snap.json`, then `python -m core.audit verify --from-export snap.json` |
| **Follow notifications in the Telegram bot.** `/follow <campaign>` tells a chat about confirmed donations (amount, block, the 8-character donor code), recorded spends (receipt, a note if paid before the deadline or before finality), proposals and their tallies, and a changed audit result; `/mycode <code>` pings a donor when their donation is confirmed and when it counts in a decision. Each event is sent once (key `type:txid`, kept across restarts), at most 20 messages an hour per chat then a digest, a blocked bot drops everything, `/unfollow` deletes it all. Chat id and language only, never an address | `pytest tests/test_bot_follow.py`; [bot/README.md](bot/README.md); [PRIVACY.md](PRIVACY.md) |
| **Draft ZIP for public-fund memos.** Memo grammar, vote keys, tally rules and 54 test vectors that the code is tested against | [docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md); `pytest tests/test_zip_draft_vectors.py` |
| **Auditor pack.** One campaign's books for an accountant: `ledger.csv` (every donation, vote, anchor, spend with txid, height, time, zat and ZEC, donor as 8-character code, spend receipt text), `proposals.csv` (tally, quorum, finality, flags), `balance_check.json`, `manifest.json` with sha256 and the audit result, `README.txt` in kk, ru, en. The zip is deterministic; the verifier recomputes hashes and totals and refuses an edited file | `python -m tools export baspana-almaty --format zip`, then `python -m tools export --verify FILE.zip`; `GET /api/campaigns/baspana-almaty/export?format=zip`; `pytest tests/test_auditpack.py` |
| **Check the pack in the browser.** Page `#/verify` recomputes the pack's SHA-256 hashes and totals on your device (Web Crypto, no upload, works from a file and in the static snapshot), with a sample pack and a tampered one that fails | `pytest tests/test_verify_in_browser.py`; [docs/VERIFY_IN_BROWSER.md](docs/VERIFY_IN_BROWSER.md) |
| **Replay of the second live run.** `CHAIN=replay` serves the committed files of the 19 Dec 2026 testnet run (donations, anchor, votes, spend, tally, audit, CipherScan links) read-only with a "replay, not live" banner; `python -m tools snapshot --chain replay` writes a static folder that opens from a file | [docs/PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md#replay-of-the-second-live-run); `pytest tests/test_replay.py` |
| **Forum post draft.** Our memo format proposed to the Zcash community as a ZIP or an informational document; not posted, waiting for the owner | [docs/FORUM_POST_ZIP_DRAFT.md](docs/FORUM_POST_ZIP_DRAFT.md) |
| **The audit in plain words** (kk, ru, en). 4 to 6 sentences a donor can read. Numbers and verdicts come only from `core.audit`; an optional local model may reword them and its text is dropped unless every number survives | `python -m tools explain baspana-almaty --lang kk` |
| **Ecosystem findings.** 10 things we hit on Zcash, each with evidence, impact and status | [docs/ECOSYSTEM_FINDINGS.md](docs/ECOSYSTEM_FINDINGS.md) |
| **Unstoppable Wallet fixes.** Four patches so a ZIP-321 link keeps its memo and refuses unknown `req-` parameters, with before and after screenshots (not yet submitted) | [docs/UNSTOPPABLE_FIXES.md](docs/UNSTOPPABLE_FIXES.md), `docs/img/unstoppable-*.png` |
| **Regression table.** Every problem found (security review, live run, red team, crash tests) mapped to the test that pins it; a test fails if a named test is renamed or deleted | [docs/REGRESSIONS.md](docs/REGRESSIONS.md); `pytest tests/test_regressions.py` |
| **Data and privacy.** What is stored where, for how long, how to delete it; PRIVACY.md in kk, ru and en | [docs/DATA.md](docs/DATA.md), [PRIVACY.md](PRIVACY.md); `pytest tests/test_privacy_doc.py` |
| **Docs checked by tests.** Every command, path, link and anchor in the docs exists, numbers are generated, and no overclaims ("untraceable", "guaranteed") | `python -m tools docs`; `python -m tools promises`; `python -m tools numbers --check` |
| **Build timeline.** The "before and during the event" section above is generated from `git log`, and a test keeps it equal | `python -m tools timeline --check` |
| **Pre-submission gate.** Clean tree, `main` pushed, README sections against the event template, relative links, demo video length, secret scan, tests | `python -m tools submitcheck` |
| **One pipeline, one verdict.** Doctor, tests with coverage, red team, audit, bench, i18n, a11y, secret scan of every commit, pip-audit, screenshots; writes a self-contained HTML report | `python -m tools pipeline`; [docs/pipeline/REPORT.md](docs/pipeline/REPORT.md) |
| **Bot secret guard.** A pasted seed phrase, spending key, private viewing key or bot token is deleted from the chat and never stored or logged | `pytest tests/test_bot_guard.py` |
| **The bot never holds a vote key.** With a public page, Donate and Vote in Telegram are deep links; the key is made and used in the donor's browser | `pytest tests/test_bot_web_keys.py` |
| **Vote-deadline reminders.** Opt-in per campaign, about a day and an hour before the deadline, then the result; `/forget` deletes it | `pytest tests/test_bot_reminders.py` |
| **Sync health banner.** The page warns when the node stops answering or the chain tip stops moving; `/api/health` says why and since when | `pytest tests/test_health_api.py` |
| **Explorer link for every txid** and an `explorer` column in `report.csv` (none on the demo chain, whose txids exist nowhere) | `pytest tests/test_explorer_timeline_export.py -k explorer` |
| **Campaign timeline.** Donations, proposals, votes with weight, decisions and spends in one block-ordered list | open `#/c/baspana-almaty/timeline` |
| **Printable A4 poster** per campaign: Kazakh and Russian title, a QR, three steps, how to check the books | `python -m tools poster baspana-almaty --url https://your.fund` |
| **Rate limits that a forged `X-Forwarded-For` cannot dodge**; every container image pinned by digest | `pytest tests/test_client_ip.py tests/test_image_pins.py` |
| **Three languages, accessible.** kk, ru, en checked for missing keys; contrast 4.5:1, labelled fields, skip link | `python -m tools i18n`; `python -m tools a11y` |
| **Threshold custody design** (2 of 3 with re-randomized FROST). Not implemented | [docs/FUTURE_FROST.md](docs/FUTURE_FROST.md) |
| **CI** on Ubuntu and Windows: tests, audit, pip-audit, gitleaks | [.github/workflows/ci.yml](.github/workflows/ci.yml) |

</details>

## One pipeline: wallet, fund, audit

Three parts of one idea, built around the same memo format and the same public viewing key: a donor wallet, a public fund and an auditor who needs no trust.

```mermaid
flowchart LR
  W["Donor wallet<br/>Kazakh, tenge, payment request with memo"] -->|"shielded payment with an AQ1 memo"| Z[("Zcash testnet")]
  Z -->|"public viewing key, read-only"| A["Ashyq Qor audit<br/>raised, votes, spends, final"]
  Z -->|"same key"| J["Wallet memo journal<br/>watch-only"]
  N["Zcash names (ZNS)"] -.->|"a name instead of an address"| W
  N -.-> A
```

> «Адамшылықтың алды — махаббат, ғадаләт, сезім.»
> The beginning of being human is love, justice, feeling. (Abai, Qara sözder, Word 45; translation ours)

## What's next

- A crosscheck with a second, independent wallet (run 2 was checked against the same watch-only wallet); then a dedicated main-net account per fund.
- Threshold (FROST) custody so the fund's spends need several keyholders, closer to binding the vote ([design note](docs/FUTURE_FROST.md)).
- The same audit in the browser (WebAssembly light client), so an auditor needs no Docker.
- Receipt hashes in spend memos (hash of the invoice document), and disclosure of a single donation instead of the whole account key.

No passwords, keys, seed phrases or tokens are stored in this repository. The only keys here are the viewing keys of the two testnet funds (`infra/fund.ufvk.txt` = fund 1, run 1; `infra/fund2.ufvk.txt` = fund 2, run 2), which are public by design.
