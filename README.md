<div align="center">

# Ashyq Qor
**Ашық қор: the open fund**

A charity fund on Zcash where the giver stays hidden and every coin's path is public.

*«Оң қолың бергенді сол қолың білмесін»*<br>
Let not your left hand know what your right hand gives.

<table>
<tr>
<td align="center"><img src="docs/img/hero-dark.png" width="420" alt="Home page, dark theme"><br><sub>Dark theme</sub></td>
<td align="center"><img src="docs/img/hero-light.png" width="420" alt="Home page, light theme"><br><sub>Light theme (the page follows your system, and has a switch)</sub></td>
</tr>
</table>

[![CI](https://github.com/waynescript1-ctrl/ashyq-qor/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![tests: 749 passed](https://img.shields.io/badge/tests-749%20passed-2ea44f)
![red team: 0 of 37 attacks accepted](https://img.shields.io/badge/red%20team-0%20of%2037%20accepted-2ea44f)
![network: Zcash testnet](https://img.shields.io/badge/network-Zcash%20testnet-f4b728)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

- **What it is.** A donation page and a Telegram bot for small funds (an animal shelter, a village school). Donors pay from their own Zcash wallet; the fund spends only on what donors voted for, with a receipt in every spend.
- **Why it cannot be faked.** The fund publishes its viewing key. Anyone can import it into a read-only wallet, see every donation and spend with its memo, and recompute the totals and votes. `python -m core.audit verify` does this from the key and a start block alone and prints PASS or FAIL per number. The server holds no spending key.
- **What is different.** The giver is never named (a donor code, not a person), yet the books are open and donors vote, weighted by what they gave. Each donation is a thread in a felt carpet (*текемет*): the threads are visible, the weavers are not, and you find your own thread by your code.

## Contents

[30-second tour](#30-second-tour) · [Quick start](#quick-start) · [Live testnet run](#live-testnet-run) · [Beyond the basics](#beyond-the-basics) · [1. Team](#1-team) · [2. Project Description](#2-project-description) · [3. Zcash Integration](#3-zcash-integration) · [4. Installation](#4-installation) · [5. Running the Project](#5-running-the-project) · [6. Testing](#6-testing) · [7. Project Limitations](#7-project-limitations) · [8. Demo](#8-demo) · [Built before the event vs during](#built-before-the-event-vs-during-the-event) · [AI tools](#use-of-ai-tools) · [Licenses](#third-party-code-and-licenses) · [What's next](#whats-next) · [All docs](docs/README.md)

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

## Quick start

Offline, no Docker, no keys, about five minutes:

```bash
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor && cd ashyq-qor
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m tools demo                                # then open http://127.0.0.1:8000
```

Windows PowerShell 5.1 has no `&&`: run the `git clone` and `cd` as two lines, and activate with `.venv\Scripts\Activate.ps1`. A two-minute walkthrough of the page: [docs/TRY_IT.md](docs/TRY_IT.md). Running a fund of your own: open `#/start` on the page.

**Status.** The whole flow (two donations, a proposal, two weighted votes, a replayed vote key that is ignored, a spend naming the proposal) passes end to end on a private regtest chain with real zecd wallets and zebra 8.0.0 ([log](infra/README.md#works)). An independent audit from only the published viewing key and its start block passes on public testnet (13/13 at block 4,754,128). Category: Governance & Coordination. Network: Zcash testnet only.

## Live testnet run

On 17 Dec 2026 the whole scenario ran on public testnet with `infra/live.py`: six transactions, recorded with heights and memos in [docs/LIVE_RUN.md](docs/LIVE_RUN.md).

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

## 1. Team

- Name: Begzat <!-- full name as registered -->
  - Role: author: product, Zcash integration (zecd watch-only wallet, regtest and testnet stack), backend, governance, web page, Telegram bot, documentation
- Name: (second member, if any)
  - Role: —

## 2. Project Description

### What problem does your project solve?

Charity collections (medical treatment, animal shelters, village schools) are a common target for fraud because donors cannot see where the money goes. The usual alternative, a bank transfer to a personal card, shows the organiser the donor's full name and still proves nothing about spending. And even an honest fund decides alone what to spend on.

Donors want things that normally conflict: **the fund's books must be public, the donor must stay private, and donors should have a say in spending.**

### Who is it for?

- Small foundations, volunteer groups and community collections that want to prove they spend honestly.
- Donors who want to check that their payment arrived and vote on spending without publishing their name or wallet.
- Anyone (journalists, other donors, auditors) who wants to verify a fund's books and a vote's result without trusting its operator.

### How does it work?

1. **Request.** The donor opens a campaign (web page or Telegram bot) and asks to donate. The browser makes a random 16-character **vote key**; the 8-character **donor code** is derived from it (PBKDF2, `core/votekey.py`, `web/votekey.js`). The service returns a ZIP-321 link / QR with the fund's address, the amount and the memo `AQ1|<campaign>|<donor_code>`. The server never sees the vote key.
2. **Pay.** The donor scans the QR in a Zcash wallet and sends a shielded payment. Only the amount and the memo reach the fund.
3. **Detect.** A watch-only zecd wallet, created from the fund's UFVK, sees the incoming note and its memo. The API polls it and stores rows in SQLite (idempotent, reorg-safe).
4. **Publish.** The page shows raised / spent / balance, every donation (amount, time, masked donor code) and every spend with its receipt memo `AQ1|<campaign>|OUT|<receipt>`.
5. **Decide.** The fund publishes a spend proposal (title, amount, recipient, deadline block) and pins its sha256 on chain with a self-transfer memo `AQ1|<campaign>|PROP|P<id>|<sha256>`. A donor votes with a 0.0001 ZEC payment whose memo is `AQ1|<campaign>|VOTE|P<id>|<donor_code>|<yes|no>|<level>.<key>`. Weight = that code's confirmed donations to the campaign before the deadline; the last valid vote of a code counts.
6. **Spend.** The fund spends from its own wallet (not our server) with memo `AQ1|<campaign>|OUT|P<id>|<receipt>`. The page links the spend to the proposal and flags a spend that was not approved, came before the deadline, or exceeds the approved amount.
7. **Verify.** The donor finds their own donation by code. Anyone imports the published UFVK (with its birthday height) into their own wallet and reproduces the same list and the same tally: `python -m core.governance proposals.json`.

**Why a vote key.** Donor codes are visible to everyone with the viewing key, so a code alone cannot authorise a vote. Each vote reveals the next key of a hash chain derived from the secret vote key; a revealed key cannot be reused or extended by anyone else, so copied votes are ignored (`stale_key`) and the donor can change their vote. Details: [CONTRACT.md](CONTRACT.md#vote-keys-corevotekeypy).

Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Threat model: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

### Prior art and how this differs

The idea that a charity can publish its viewing key is not new; we build the working product around it.

| Prior work | What it does | Difference |
|---|---|---|
| ECC, "Viewing keys: selective disclosure" ([blog](https://electriccoin.co/blog/viewing-keys-selective-disclosure)) | Suggests that a charity may publish its viewing key | Same principle; we add the donor flow (ZIP-321 + donor code), spends with receipts, donor voting and a recompute tool |
| zecdonations, ZecHub Hackathon 2025 ([code](https://github.com/ZecHub/zechub/tree/main/Hackathon/2025/zecdonations)) | Campaign pages with a shielded address and a goal | No published key, no donor codes, no spend accounting or voting |
| Monero General Fund ([transparency report](https://web.getmonero.org/2020/06/30/gf-transparency-report.html)) | Publishes a view key so incoming funds can be checked | Every spend here carries a memo saying what it was for, under a proposal donors voted on |
| ZecLedger (ZecHub 2026) | Private bookkeeping from a viewing key, reconciled with ZIP-321 | Private books for the owner; ours are public books for everyone |
| Steward (ZecHub 2026) | Threshold (FROST) treasury for a DAO | Keyholders decide; here donors vote by weight. Threshold spending is on our roadmap |
| zec-watch ([code](https://github.com/ahmedkadd/zec-watch)) | Memo scanning with a viewing key | A utility; we build the fund, the donor flow and governance on top |

## 3. Zcash Integration

### How does your project use or contribute to Zcash?

Zcash is the product, not a payment add-on. Public books and private donors at the same time need shielded notes plus viewing keys:

- **Shielded payments** hide the donor's address, balance and other activity.
- **Encrypted memos** carry the donor code (incoming), the receipt (outgoing), the vote and the proposal anchor, so the ledger describes itself and needs no trusted off-chain database.
- **UFVK, watch-only.** The full viewing key contains the outgoing viewing key, so spends and their memos are visible too, not only donations (an incoming-only key would hide the spending side).
- **ZIP-321 payment links** put address, amount and memo into one QR, so donors cannot mistype the memo. The amount actually received is taken from the chain, not from the link.

### Why Zcash

Zcash started as the Zerocash paper (IEEE S&P 2014, [paper](http://zerocash-project.org/paper)) and launched in October 2016 with the Sprout shielded pool. Sapling (October 2018) made shielded payments practical on ordinary devices and brought the incoming/outgoing viewing key design used today; NU5 (May 2022) brought Orchard on Halo 2 without a trusted setup, together with unified addresses and unified viewing keys (ZIP-316) that this project publishes ([network upgrades](https://zechub.wiki/start-here/network-upgrades)). In 2026 the Ironwood upgrade (NU6.3) introduced a new shielded pool after an Orchard issue was found and fixed ([report](https://www.theblock.co/news/ecosystems/2026-07-28-zcash-ironwood-upgrade-launching-new-shielded-pool-after-orchard-vulnerability-409934)); our payments to Orchard receivers land in Ironwood on today's testnet (NU8). Viewing keys that decrypt one account's notes, in both directions, with memos, are what let a fund open its books while its donors stay shielded. A transparent chain would expose donors; a privacy coin without full viewing keys could not show the spending side.

### Which Zcash tools, libraries or protocols does it use?

| Item | Use |
|---|---|
| ZIP-321 (payment request URIs) | `zcash:` links with `amount` and base64url `memo`; payment requests are single-recipient, never `address.1` / `amount.1`, because some wallets pay only the first recipient (`core/zip321.py`, `core/requests.py`) |
| ZIP-316 (unified addresses, UFVK) | Fund addresses (diversified, one per campaign) and the published viewing key |
| Shielded memos (512 bytes) | `AQ1\|...` donation, spend, vote and anchor formats, see [CONTRACT.md](CONTRACT.md) |
| zecd 0.11.0-rc1 | Watch-only wallet from the UFVK; lists both directions with memos (`core/chain_zecd.py`, `infra/`); fund and donor spending wallets in the demo and regtest |
| testnet.zec.rocks (lightwalletd) | Chain data source on testnet |
| zebra 8.0.0 | Private regtest chain for the end-to-end run (`infra/regtest/run_regtest.py`) |

### What information remains private?

- **Who donated or voted.** No name, phone, account or wallet address is stored with a donation. The donor code is derived from a random per-request vote key that stays with the donor.
- **The donor's wallet.** The fund's viewing key reveals nothing about the donor's other transactions or balance.
- **The fund's spending key.** It never touches the server; the watch-only wallet refuses to send (`-4 Private keys are disabled`).

### Who can access this information?

- **Everyone with the viewing key or the page:** every donation's amount, block and memo (donor code, optional short text); every vote (code, choice, weight); every spend's amount, receipt memo and block; the balance.
- **The donor only:** the link between their donor code and themselves, and their vote key.
- **The operator of the bot/web server:** request timing and IP addresses at the moment of a request; the Telegram bot additionally keeps `chat ↔ donor code` until it has sent the "received" message, and `chat ↔ campaign` for chats that asked for vote reminders (`bot/README.md`, [PRIVACY.md](PRIVACY.md)). No access logs are written.

### What the network enforces and what you trust the operator for

| Enforced by Zcash (no trust in us) | Trusted to the operator / app |
|---|---|
| Donors' addresses, balances and other transactions stay hidden | The published UFVK is the key of the account the QR codes pay into (check: import the key and find your own donation) |
| Only the spending key can move the fund's money; the server cannot | Receipt texts are true (the chain proves the spend and its memo, not what was bought) |
| A mined donation, vote or spend cannot be changed or deleted | The fund follows the vote: a spend that ignores it is **flagged**, not blocked (no multisig yet) |
| Anyone with the UFVK decrypts the same rows; the tally is a pure function of them | The page shows the chain faithfully (check: recompute with your own wallet) |
| Only the fund can send an anchor memo, so a proposal's text is pinned before voting | testnet.zec.rocks serves complete, current blocks (it cannot forge notes; your own node removes this trust) |
| A vote needs the next key of the donor's hash chain; copies are ignored | The bot does not keep `chat ↔ code` longer than it says |

### The cost of transparency

- **A published UFVK is permanent and cannot be revoked.** Everyone sees all past and future transactions of that account, forever. The only way to stop future visibility is to move the money to a new account. This goes against the usual advice to keep viewing keys secret, on purpose: here openness is the product.
- **Use a dedicated account** that has never been used for anything else, ideally one per fund or campaign. Never publish the key of a personal wallet.
- **The watch-only wallet's data directory holds the decrypted history.** For a public fund that is public anyway, but it is a reason not to reuse that machine's wallet for anything private.
- **Trust in the light server.** On testnet the app syncs through testnet.zec.rocks (the only testnet light server that worked for us). It learns the watch-only wallet's IP and timing; it cannot spend or forge notes, but it could withhold blocks. Point `ZECD_SERVER` at your own node to remove this.

### Contributing back to the ecosystem

- [docs/ECOSYSTEM_FINDINGS.md](docs/ECOSYSTEM_FINDINGS.md): what we ran into while building on Zcash (a wallet that drops ZIP-321 memos, parsers that disagree, a faucet on a fork, viewing-key guidance for public funds), with evidence, impact on users, what we fixed here and what is still open.
- [docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](docs/ZIP_DRAFT_PUBLIC_FUND_MEMOS.md): the memo format, vote keys and tally rules written up as a ZIP-style draft (not submitted), so other funds, wallets and explorers can read the same books the same way. Its test vectors come from `core/` and `pytest tests/test_zip_draft_vectors.py` keeps the draft and the code in step.
- [docs/DATA.md](docs/DATA.md): what is stored, where, for how long and how to delete it (server and bot SQLite, logs); what is on chain stays there forever.
- [docs/REGRESSIONS.md](docs/REGRESSIONS.md): every problem found so far (security review, live run, red team, crash tests) and the test that pins it; `python -m tools docs` and `python -m tools promises` keep the docs true and free of overclaims.

## 4. Installation

- Prerequisites:
  - Python 3.12+ and Git
  - Node.js (optional: only for the page-rendering security tests; they are skipped without it)
  - Docker (only for the live testnet stack and the regtest end-to-end run)
  - For a live testnet payment: a Zcash testnet wallet (zecd, Zingo, Zodl) with test coins (TAZ)
- Dependencies: `requirements.txt` (FastAPI, uvicorn, pydantic, qrcode[pil], aiogram, aiohttp, multidict; exact pins), `requirements-dev.txt` adds pytest and httpx.
- Installation steps:

```bash
git clone https://github.com/waynescript1-ctrl/ashyq-qor.git ashyq-qor
cd ashyq-qor
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

## 5. Running the Project

- Configuration requirements: none for the offline demo; everything has defaults (`CHAIN=mock`). The variables are listed in [CONTRACT.md](CONTRACT.md#api-api-json); `.env` files are git-ignored and no secret is needed to run the public page.
- Commands to run the project:

```bash
python -m tools doctor                             # is this machine ready (Python, deps, Docker, zecd, port, keys)
python -m tools demo                               # offline demo with DEMO DATA, payments complete by themselves
python -m api                                      # offline demo on the MockChain: http://127.0.0.1:8000
MOCK_AUTOPAY=10 SYNC_INTERVAL=3 python -m api      # requests and votes are "paid" 10 s later, so flows complete
python -m bot --dry-run                            # the Telegram bot in the console, demo data
python -c "from core.chain_mock import DEMO_VOTERS; print(DEMO_VOTERS)"   # demo vote keys (public fixtures)
```

Every `python -m tools <command>` has a `make <command>` twin (`make help` lists them); the Python form works the same on Windows, Linux and macOS. On Windows PowerShell set variables first: `$env:MOCK_AUTOPAY=10; $env:SYNC_INTERVAL=3; python -m api`. The ledger is kept in `data/ashyq.sqlite` (`ASHYQ_DB`); delete `data/` for a fresh demo.

Live testnet, one command (zecd watch-only wallet from `infra/fund.ufvk.txt` + the app):

```bash
docker compose up --build                          # then open http://127.0.0.1:8000
```

The watch-only wallet is created on first start from the public UFVK and its birthday (`infra/fund.birthday.txt`) and syncs through testnet.zec.rocks in about a minute. Campaigns and proposals come from `infra/fund.json`. The fund's spending wallet and a donor wallet are separate containers (`infra/README.md`).

## 6. Testing

- Steps to test the project:

```bash
python -m tools check                    # doctor, i18n, a11y, secret scan, independent audit, red team, tests: one PASS/FAIL
python -m tools pipeline                 # all of that plus coverage, bench, history scan, pip-audit, screenshots: docs/pipeline/REPORT.html
pytest                                   # offline, about 30 s
python infra/regtest/run_regtest.py      # private regtest chain in Docker, about 3 min
python infra/regtest/run_live_regtest.py # the infra/live.py scenario commands on regtest, about 3 min
```

- Expected results: <!--n:tests_passed-->749<!--/n--> passed, <!--n:tests_skipped-->1<!--/n--> skipped (the skip is an optional QR decode test that needs `pyzbar`); the regtest run ends with `REGTEST E2E OK` after checking the API's tally and totals against the chain and both wallets' balances (sample output in [infra/README.md](infra/README.md#works)); the live regtest run ends with `AUDIT PASS` and `LIVE REGTEST OK`.

Recompute the tally without the server (offline):

```bash
python -m api &                                                # or run it in another terminal
curl -s http://127.0.0.1:8000/api/proposals -o proposals.json  # the published proposals
python -m core.governance --mock proposals.json
# P1 baspana-almaty [approved] yes 195000000 zat (3) no 15000000 zat (1) spent 90000000 zat
# P2 baspana-almaty [open] yes 75000000 zat (2) no 100000000 zat (1) spent 0 zat
# P3 baspana-almaty [rejected] yes 35000000 zat (1) no 160000000 zat (2) spent 0 zat
```

Plain `python -m api` keeps the demo chain at its starting tip, so this matches its page exactly. With autopay on (`python -m tools demo` or `MOCK_AUTOPAY`) the first sync mines bolat's P2 vote from the mempool, so the page shows P2 yes 110000000 zat from 3 donors, plus any payments you made; `python -m core.audit verify --mock` compares the app and the chain at the same tip. On Windows PowerShell write `curl.exe` (plain `curl` is a different command there) and run the server in a second window instead of `&`. On testnet drop `--mock` and point `ZECD_URL` / `ZECD_RPC_PASSWORD` at your own watch-only zecd built from the published UFVK.

Independent audit (`core/audit.py`): it reads only chain rows (txid, direction, amount, height, memo), recomputes every total and tally, checks invariants and compares each number with the app.

```bash
python -m core.audit verify --mock                     # demo chain vs an in-process app
python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday 4752783 --api http://127.0.0.1:8000
                                                       # throwaway watch-only zecd from the public key; PASS 13/13 on testnet
python -m core.audit report --mock --month 2026-12 --out reports   # report.csv, report.json, SHA256SUMS
python -m core.audit receipt --mock EM0XNZNH           # what a donor code proves (demo voter "dana")
python -m core.audit export --mock --out snap.json      # rows + campaigns + proposals + the app's answers, one file
python -m core.audit verify --from-export snap.json     # the same audit later, on any machine, with no network
```

On the demo chain `verify --mock` ends with <!--n:audit_mock-->PASS: 39/39 checks<!--/n-->.

The report files are deterministic: the same chain rows and heights give the same bytes, so the SHA-256 printed by the CLI equals the one on the audit page (`tests/test_report_api.py` checks this byte for byte). A memo that starts with `=`, `+`, `-` or `@` is quoted so a spreadsheet never runs it.

Benchmark (`python -m tools bench`, <!--n:bench_os-->Windows 11<!--/n-->, Python <!--n:bench_python-->3.13<!--/n-->, one laptop core; every number in this README is regenerated by `python -m tools numbers`, and a test fails when one drifts):

| What | Result |
|---|---|
| Sync <!--n:bench_rows-->20,000<!--/n--> chain rows into SQLite | <!--n:bench_sync_s-->0.24<!--/n--> s (<!--n:bench_rows_per_s-->83,000<!--/n--> rows/s); a rescan of the same rows <!--n:bench_rescan_s-->0.21<!--/n--> s, nothing changed |
| Independent audit of <!--n:bench_rows-->20,000<!--/n--> rows | <!--n:bench_audit_s-->0.31<!--/n--> s |
| Tally of <!--n:bench_votes-->10,000<!--/n--> vote memos from <!--n:bench_donors-->250<!--/n--> donors | <!--n:bench_tally_cold_s-->8.5<!--/n--> s cold (PBKDF2 for each new key, ~<!--n:bench_pbkdf2_ms-->31<!--/n--> ms), <!--n:bench_tally_warm_s-->0.9<!--/n--> s warm |
| <!--n:bench_spam_votes-->10,000<!--/n--> spam votes from codes that never donated | <!--n:bench_spam_s-->0.15<!--/n--> s, all rejected as `no_weight` |
| Page weight | <!--n:page_files-->9<!--/n--> files, <!--n:page_kb-->482<!--/n--> KB (<!--n:page_gzip_kb-->350<!--/n--> KB gzip, fonts included), <!--n:page_third_party-->0<!--/n--> third-party requests; campaign JSON <!--n:campaign_json_kb-->16<!--/n--> KB |

Live check on testnet: open a campaign, request a payment link, save the vote key, pay the QR from a testnet wallet, wait one or two blocks (about 25 s each), find the donation by its code, vote on the open proposal, and import the published UFVK with its birthday into an independent wallet to compare.

### Where to verify each claim

| Claim | Where in code | Command to verify |
|---|---|---|
| Payment link follows ZIP-321 (address, amount, base64url memo) | `core/zip321.py`, `core/requests.py` | `pytest -k zip321` |
| Memo formats (donation, spend, spend under proposal, vote, anchor) | `core/memo.py` | `pytest tests/unit/test_memo.py tests/unit/test_governance.py -k memo` |
| Donor code derived from a secret vote key; same vector in browser and Python | `core/votekey.py`, `web/votekey.js` | `pytest -k votekey` |
| Tally: weight = confirmed donations before deadline, last vote wins, copied keys ignored | `core/governance.py` | `pytest tests/unit/test_governance.py` |
| Tally recomputable from raw chain rows only | `core/governance.py` | `pytest -k reproducible`; `python -m core.governance --mock proposals.json` |
| Amount comes from the chain; under/overpayment, repeated code, foreign memo, reorg | `core/reconcile.py`, `core/sync.py` | `pytest tests/unit/test_reconcile.py` |
| Ledger is idempotent (same txid twice is stored once) | `core/store.py` | `pytest -k idempot` |
| Server holds no spending key, only a viewing key | `infra/watch/`, `docker-compose.yml` | regtest step "watch-only send refused" |
| API tally and totals match real wallets | `infra/regtest/run_regtest.py` | `python infra/regtest/run_regtest.py` |
| No CDN, no analytics, no access logs; API strings escaped on the page | `web/`, `api/__main__.py` | `pytest -k static_page`; `pytest tests/test_security_web.py` |
| Totals and tally recomputed from chain rows match the app | `core/audit.py` | `python -m core.audit verify --mock` |
| Campaign addresses belong to the published key | `core/audit.py` (`address_checks`), `core/auditor.py` | `python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday 4752783 --api <app>` |
| Report files are reproducible, page and CLI give the same SHA-256 | `core/audit.py`, `api/main.py` | `pytest tests/test_report_api.py` |
| kk / ru / en complete in the page and the bot | `web/i18n.js`, `bot/texts.py` | `python -m tools i18n` |
| Contrast 4.5:1, labelled fields, skip link, zoom allowed | `web/style.css`, `web/index.html` | `python -m tools a11y` |
| No secrets in the repository | `tools/secrets_scan.py`, `.gitleaks.toml` | `python -m tools secrets`; gitleaks in CI |

### Beyond the basics

| Item | Prove it |
|---|---|
| Independent auditor: only the UFVK and birthday, a throwaway watch-only wallet, PASS/FAIL per number | `make verify-testnet` or the `--ufvk` command above |
| Red-team trap suite: <!--n:redteam_accepted-->0<!--/n--> of <!--n:redteam_total-->37<!--/n--> attacks accepted (forged, replayed and double votes, late votes, votes on unconfirmed or foreign weight, under/overpayment, foreign and confusable memos, oversized memos, outside anchors, spends nobody approved, a reorg); each goes through sync, tally and the independent audit, and the app must still agree with the audit | `python -m tools redteam` |
| Audit page with downloadable, hashed monthly reports (CSV, JSON, SHA256SUMS) | open `#/audit`; `make report` gives the same hashes |
| Donor receipt by code (code in the request body, never in a URL) | `python -m core.audit receipt --mock EM0XNZNH`; "My donation receipt" on `#/audit` |
| Bot secret guard: a pasted seed phrase, spending key, private viewing key or bot token is deleted from the chat, never stored or logged, and the donor is warned in kk/ru/en | `pytest tests/test_bot_guard.py`; `python -m bot --dry-run`, then paste `abandon ×11 about` |
| Sync health monitor: the page shows a banner when the node stops answering or the chain tip stops moving, `/api/health` says why (`down`, `stale_tip`) and since when; the state survives a restart | `pytest tests/test_health_api.py tests/unit/test_health.py`; screenshots `web/shots/*-health-*.png` |
| Vote-deadline reminders in the bot: opt-in per campaign ("Remind me before voting closes"), about a day and an hour before the deadline and the result after it; the bot stores chat ↔ campaign, never a donor code; `/forget` deletes it | `pytest tests/test_bot_reminders.py`; `/remind` in `python -m bot --dry-run` |
| Printable A4 poster per campaign: Kazakh and Russian title, a QR to the campaign page, three steps, and how to check the books without trusting the fund (SHA-256 fingerprint of the viewing key, birthday, audit command); one SVG with the font inside, nothing fetched; the demo sheet says DEMO | `python -m tools poster baspana-almaty --url https://your.fund`; `pytest tests/test_poster.py`; `web/shots/poster-baspana-almaty.png` |
| The audit in plain words: 4-6 sentences in kk/ru/en (raised, donations, spends with receipts, vote outcomes and finality, balance vs the watch-only wallet or the failed check, how to check yourself). Numbers and verdicts come only from `core.audit`; an optional local model (`--llm`) may reword the text, and its output is dropped unless every number survives verbatim and none is added ([how](docs/ARCHITECTURE.md#plain-language-explainer)) | `python -m tools explain baspana-almaty --lang ru`; `GET /api/campaigns/baspana-almaty/explain?lang=ru`; `/explain baspana-almaty` in the bot; `pytest tests/test_explain.py` |
| Full pipeline, one verdict: doctor, tests with coverage, red team, independent audit (demo chain; testnet when a zecd answers), bench, i18n, a11y, secret scan of the tree and every commit, pip-audit, screenshots at 1440/390 px, README numbers; writes `docs/pipeline/REPORT.md` and a self-contained `REPORT.html` with PASS/FAIL/SKIP, time and key numbers per stage (every SKIP says why); CI runs it and uploads the report | `python -m tools pipeline` (or `make pipeline`); [docs/pipeline/REPORT.md](docs/pipeline/REPORT.md); `pytest tests/test_pipeline.py` |
| The bot never holds a vote key: with a public page, Donate and Vote in Telegram are deep links (`#/c/<slug>/donate`, `#/c/<slug>/vote/<pid>`) and the key is made and used in the donor's browser; old or forged buttons never ask for a key | `pytest tests/test_bot_web_keys.py`; `docs/pipeline/shots/desktop-vote-link.png` |
| Rate limits cannot be dodged with a forged `X-Forwarded-For`: it is read only from proxies listed in `TRUSTED_PROXIES` (empty by default, `*` refused), rightmost untrusted hop | `pytest tests/test_client_ip.py` |
| Every container image pinned by digest (app base, watch wallet, zecd, zebra, gitleaks in CI) | `pytest tests/test_image_pins.py` |
| Explorer link for every txid: ledger rows, spends, anchors and receipts on the page link to CipherScan (testnet), and `report.csv` has an `explorer` column (`report.json` the URL template); none on the demo chain, whose txids exist nowhere; `EXPLORER_TX_URL` overrides or turns it off | `pytest tests/test_explorer_timeline_export.py -k explorer`; `pytest tests/unit/test_audit.py -k explorer` |
| Offline audit: `export` writes chain rows, campaigns, proposals and the app's answers into one hashed file; `verify --from-export` recomputes everything with no network (also `receipt`, `report`); an edited file is refused | `python -m core.audit export --mock --out snap.json && python -m core.audit verify --from-export snap.json`; `pytest tests/test_explorer_timeline_export.py -k export` |
| Campaign timeline: donations, proposals (when pinned on chain), votes with weight and status, decisions at the deadline and spends in one block-ordered list, kk/ru/en | open `#/c/baspana-almaty/timeline`; `docs/pipeline/shots/desktop-timeline.png`; `pytest tests/test_explorer_timeline_export.py -k timeline` |
| Threshold custody design (future work, not implemented): how 2 of 3 custodians would sign spends with re-randomized FROST, each refusing anything the vote did not approve | [docs/FUTURE_FROST.md](docs/FUTURE_FROST.md) |
| One-command tools on any OS: doctor, demo, verify, bench | `python -m tools check` |
| Measured performance | `python -m tools bench` |
| Accessibility pass: keyboard focus, contrast, screen-reader labels | `python -m tools a11y` |
| Three languages, checked for missing keys and placeholders | `python -m tools i18n` |
| CI on Ubuntu and Windows: tests, audit, pip-audit, gitleaks | `.github/workflows/ci.yml` |
| Pre-submission gate: clean tree, `main` pushed to `origin`, the full commit hash, README sections against the event template, relative links, demo video at most 3:00 (ffprobe), secret scan, tests; the "built before / during" section below is generated from `git log` and a test keeps it equal | `python -m tools submitcheck --video demo.mp4`; `python -m tools timeline --check`; `pytest tests/test_submitcheck.py` |

## 7. Project Limitations

- Incomplete features:
  - One live testnet run so far (six transactions, [docs/LIVE_RUN.md](docs/LIVE_RUN.md)); its spend was mined before the vote result was final, which the current rules flag (see "Live testnet run"). Main net is not supported yet.
  - Proposals are published by the fund in `infra/fund.json`. The on-chain anchor is checked and flagged, but blocks approval only with `REQUIRE_ANCHOR=1`; the fund has to send each anchor itself.
  - Quorum is opt-in per proposal (`quorum_bps`); without it a proposal passes with more yes weight than no weight among those who voted.
  - A vote is a public mandate, not a multisig: the chain cannot stop the fund from spending against it; the page flags such spends. Threshold (FROST) custody is future work ([design note](docs/FUTURE_FROST.md)).
  - The address-belongs-to-key check needs the auditor's own zecd (`--ufvk` starts one in Docker); the page itself shows the key's fingerprint but cannot run the check in the browser.
- Known issues and trust limits (details in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)):
  - **Testnet only**, not audited by a third party (internal review and residual risks: [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md); reporting: [SECURITY.md](SECURITY.md); what data exists where and how to delete it: [PRIVACY.md](PRIVACY.md), kk/ru/en).
  - **The UFVK is permanent and all-or-nothing** (see "The cost of transparency").
  - **Spend receipts are self-reported.**
  - **Votes cost 0.0001 ZEC plus the network fee**, and the vote coins stay in the fund.
  - **Vote keys are bearer secrets.** Whoever holds the 16-character key can vote for those donations; losing it loses the vote, not the donation. Votes are public to key holders (code, choice, weight).
  - **Linkability.** A donor who reuses a code or writes identifying text in the memo links their donations to each other, publicly. With few donors, timing alone can identify someone.
  - **The bot operator sees metadata** (chat ↔ donor code while waiting to notify, request timing). With `PUBLIC_URL` set the bot never sees a vote key; without a page (or with `BOT_VOTE_KEYS=bot`) it makes and takes the seed as before.
  - Detection depends on block confirmation and the polling interval (20 s by default).
  - **Viewing key birthday.** An auditor must import the UFVK with its birthday height (shown next to the key); a wallet that starts scanning later shows nothing.

## 8. Demo

- Link to your video presentation: will be added with the submission (script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md))
- Link to your application (if available): not hosted; it runs locally in one command (offline demo above, or `docker compose up --build` on testnet)

---

## Built before the event vs during the event

Starting before the event was allowed by the rules, provided it is disclosed. The project was started on 16 December 2026; the lists below are generated from the commit history, so anyone can check them with `git log`.

<!--timeline:begin-->
Generated by `python -m tools timeline` from `git log --no-merges` through commit `3e6091e4126d7260559cf6934c91fbe842d14a5c`. The event started 2026-12-19 11:00 (UTC+5); each commit is placed by its commit time.

**Before the event:** 40 commits, 2026-12-16 23:19 to 2026-12-17 19:02.

<details><summary>Before the event: all 40 commits</summary>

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

</details>

**During the event:** no commits yet.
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

## What's next

- A second live testnet run under the current finality rule; then a dedicated main-net account per fund.
- Threshold (FROST) custody so the fund's spends need several keyholders, closer to binding the vote ([design note](docs/FUTURE_FROST.md)).
- The same audit in the browser (WebAssembly light client), so an auditor needs no Docker.
- Receipt hashes in spend memos (hash of the invoice document), and disclosure of a single donation instead of the whole account key.

No passwords, keys, seed phrases or tokens are stored in this repository. The only key here is the fund's viewing key (`infra/fund.ufvk.txt`), which is public by design.
