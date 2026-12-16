# Ashyq Qor (Ашық қор, "Open Fund")

A public donation fund on Zcash where anyone can audit every coin that comes in and goes out, no donor is ever named, and **donors decide what the money is spent on**.

Donors pay with a shielded Zcash transaction from their own wallet using a ZIP-321 payment link or QR code. The memo carries a donor code. The fund publishes its viewing key, so anyone can check incoming donations and outgoing spends (each spend carries a receipt memo) independently of us. The fund publishes spend proposals; donors vote on them with tiny shielded memo transactions, each vote weighted by what that donor gave, and the tally is computed only from chain data visible with the viewing key, so anyone can recompute it. The server only watches: it holds a viewing key, never a spending key.

Category: **Governance & Coordination** (shared treasury tool). Network: **Zcash testnet**.

> TODO: one-line status badge or summary of what was verified on testnet (txids), filled in after the end-to-end run.

## 1. Team

- Name: TODO
  - Role: TODO (lead, integration, Zcash node and watch-only wallet)
- Name: TODO
  - Role: TODO
- Name: TODO
  - Role: TODO

## 2. Project Description

### What problem does your project solve?

Charity collections (for medical treatment, animal shelters, local causes) are a common target for fraud because donors cannot see where the money goes. The usual alternative, a bank transfer to a personal card, shows the organiser the donor's full name, and still proves nothing about spending.

Donors want two things that normally conflict: **the fund must be transparent, the donor must stay private.**

### Who is it for?

- Small foundations, volunteer groups and community collections that want to prove they spend honestly.
- Donors who want to check that their payment arrived without publishing their name or wallet.
- Anyone (journalists, other donors, auditors) who wants to verify a fund's books without trusting its operator.

### How does it work?

1. **Request.** The donor opens a campaign (Telegram bot or web page) and asks to donate. The service generates a random 8-character donor code and a ZIP-321 link / QR code with the fund's address, the amount and the memo `AQ1|<campaign>|<donor_code>`.
2. **Pay.** The donor scans the QR in a Zcash wallet and sends a shielded payment. Nothing about the donor leaves their wallet except the amount and the memo they chose to send.
3. **Detect.** A watch-only wallet, loaded with the fund's viewing key, sees the incoming note and memo. A poller stores it in SQLite.
4. **Publish.** The public page shows raised / spent / balance, every incoming donation (amount, time, donor code) and every outgoing spend with its receipt memo `AQ1|<campaign>|OUT|<receipt text>`.
5. **Verify.** The donor types their code and sees their own donation. Anyone can copy the published viewing key into an independent wallet or tool and reproduce the same list without trusting our server.

6. **Decide.** The fund publishes a spend proposal (title, amount, recipient, deadline block). A donor votes from their wallet with a 0.0001 ZEC payment whose memo is `AQ1|<campaign>|VOTE|P<id>|<donor_code>|<yes|no>|<level>.<vote_key>`. Weight = the donor's confirmed donations to that campaign before the deadline; the last vote of a code wins. The fund's spend memo names the proposal (`AQ1|<campaign>|OUT|P<id>|<receipt>`), so the page shows which spend executed which decision and flags spends without approval or over the amount.

Why a vote key: donor codes are public to anyone with the viewing key, so a code alone cannot authorise a vote. The donor code is derived (PBKDF2) from a secret 16-character vote key that only the donor keeps (the web page generates it in the browser). Each vote reveals the next key of a hash chain; nobody can derive a fresh key from a revealed one, so copied votes are ignored and the donor can change their vote. Details: [CONTRACT.md](CONTRACT.md#vote-keys-corevotekeypy).

Core flow in three steps:

1. Ask for a payment link → get QR + donor code.
2. Pay from a Zcash testnet wallet.
3. See the donation on the public page and find it by your code; see the fund's spends with receipts.
4. Vote on the fund's open proposal with your vote key; watch the tally bars move when your vote is mined.

Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Threat model: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## 3. Zcash Integration

### How does your project use or contribute to Zcash?

Zcash is the product, not a payment add-on. Without shielded notes and viewing keys the two goals (public books, private donors) cannot be met at the same time:

- **Shielded payments** hide the donor's address and other activity.
- **Encrypted memos** carry the donor code (incoming) and the receipt text (outgoing), so the ledger is self-describing and needs no off-chain database to be meaningful.
- **Viewing key (watch-only)** lets the server and the public read the fund's transactions while the spending key stays with the fund, offline from our service.
- **ZIP-321 payment links** put address, amount and memo into one QR code, so donors cannot mistype the memo.

### Which Zcash tools, libraries or protocols does it use?

| Item | Use |
|---|---|
| ZIP-321 (payment request URIs) | Building `zcash:` links with `amount` and base64url `memo` |
| ZIP-316 (Unified addresses / Unified viewing keys) | Fund address and published viewing key |
| Shielded memos (512 bytes) | `AQ1\|...` donation and receipt format, see [CONTRACT.md](CONTRACT.md) |
| zecd 0.11.0-rc1 | Watch-only wallet built from the UFVK; lists both directions with memos (`core/chain_zecd.py`, `infra/`) |
| testnet.zec.rocks (lightwalletd) | Chain data source on testnet (zebra 8.0.0 for the private regtest end-to-end run) |
| zecd spending wallets | Fund and donor wallets in the demo and in `infra/regtest/run_regtest.py` |
| Shielded memos as ballots | `AQ1\|...\|VOTE\|...` votes and `OUT\|P<id>` spends, tallied by `core/governance.py` |

### What information remains private?

- **Who donated.** No name, phone, wallet address or account is stored with a donation. The donor code is random and generated per request.
- **The donor's other transactions and balance.** The donor pays from their own shielded wallet; the fund's viewing key does not reveal anything about the donor's wallet.
- **The fund's spending key.** It never touches the server.

### What is public, and who can access it?

- **Public (anyone with the viewing key or the web page):** every donation's amount, time/block height, memo (donor code and optional short text); every spend's amount, recipient-side receipt memo, time; the balance.
- **The donor only:** the link between their donor code and themselves (unless they share it).
- **The operator of the bot:** the mapping between a Telegram chat and the donor codes requested in it, request timing and network metadata. See [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) for the full list of what must be trusted.

## 4. Installation

- Prerequisites:
  - Python 3.12+
  - Git
  - Docker (only for the live testnet stack and the regtest end-to-end run)
  - For the live demo only: a Zcash testnet wallet with test coins (TAZ)
- Dependencies: `requirements.txt` (FastAPI, uvicorn, pydantic, qrcode[pil], aiogram, aiohttp); tests add `requirements-dev.txt` (pytest, httpx).
- Installation steps:

```bash
git clone TODO-repo-url ashyq-qor
cd ashyq-qor
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
```

## 5. Running the Project

- Configuration: everything has defaults; nothing secret is needed to run the public page. See the
  "Config" line in [CONTRACT.md](CONTRACT.md#api-api-json). `.env` files are git-ignored.
- **Offline demo (no Docker, no network, no keys)** on the deterministic MockChain with demo
  campaigns, three proposals (approved and spent, open, rejected) and votes:

```bash
CHAIN=mock python -m api                 # http://127.0.0.1:8000  (Windows: set CHAIN=mock)
CHAIN=mock MOCK_AUTOPAY=10 python -m api # requests and votes are "paid" 10 s later, so the UI flows complete
python -m bot --dry-run                  # Telegram bot in the console, demo backend
```

  Demo vote keys (public fixtures, never use for real money):
  `python -c "from core.chain_mock import DEMO_VOTERS; print(DEMO_VOTERS)"`.

- **Live testnet, one command:**

```bash
docker compose up --build                # zecd watch-only wallet (from infra/fund.ufvk.txt) + app
```

  Then open `http://127.0.0.1:8000`. The watch-only wallet is created on first start from the
  public UFVK and its birthday (`infra/fund.birthday.txt`) and syncs through testnet.zec.rocks.
  Campaigns and proposals come from `infra/fund.json`. The fund's own spending wallet and a donor
  wallet are separate (`infra/README.md`).

## 6. Testing

```bash
pip install -r requirements-dev.txt
pytest                                   # 283 tests, offline, about 10 s
python infra/regtest/run_regtest.py      # private regtest chain in Docker, about 3 min
```

`run_regtest.py` drives real zecd wallets on a zebra regtest chain: two donations with seed-derived
donor codes, proposal P1 published through the API, two votes built by the API and paid from the
donor wallet, a replay of a revealed vote key, a fund spend naming P1, and then checks the API's
tally and totals against the chain and both wallets' balances (output in `infra/README.md`).

Live check (testnet): open a campaign, request a payment link, save the vote key, pay the QR from a
testnet wallet, wait for one block (~75 s), find the donation by its code, vote on the open proposal,
and import the published viewing key (with its birthday) into an independent wallet to compare.

### Where to verify each claim

| Claim | Where in code | Command to verify |
|---|---|---|
| Payment link follows ZIP-321 (address, amount, base64url memo) | `core/zip321.py`, `core/requests.py` | `pytest -k zip321` |
| Memo formats (donation, spend, spend under proposal, vote) | `core/memo.py` | `pytest tests/unit/test_memo.py tests/unit/test_governance.py -k memo` |
| Donor code derived from a secret vote key; same vector in browser and Python | `core/votekey.py`, `web/votekey.js` | `pytest -k votekey` |
| Tally: weight = confirmed donations before deadline, last vote wins, copied keys ignored | `core/governance.py` | `pytest tests/unit/test_governance.py` |
| Tally recomputable from raw chain rows only | `core/governance.py` | `pytest -k reproducible`; `python -m core.governance proposals.json` |
| Amount comes from the chain; under/overpayment, repeated code, foreign memo, reorg | `core/reconcile.py`, `core/sync.py` | `pytest tests/unit/test_reconcile.py` |
| Ledger is idempotent (same txid twice is stored once) | `core/store.py` | `pytest -k idempot` |
| Server holds no spending key, only a viewing key | `infra/watch/`, `docker-compose.yml` | regtest step "watch-only send refused" |
| API tally and totals match real wallets | `infra/regtest/run_regtest.py` | `python infra/regtest/run_regtest.py` |
| No CDN, no analytics, no access logs | `web/`, `api/__main__.py` | `pytest -k static_page` |

## 7. Project Limitations

- Incomplete features:
  - Proposals are published by the fund in `infra/fund.json`; the on-chain anchor
    (`AQ1|slug|PROP|P<id>|<sha256>`, a self-transfer) is checked and flagged, but blocks approval
    only with `REQUIRE_ANCHOR=1`. The fund must send each anchor itself.
  - Quorum is opt-in per proposal (`quorum_bps`); without it a proposal passes with more yes weight
    than no weight among those who voted.
  - Votes cost a real 0.0001 ZEC plus the network fee; the vote coins stay in the fund.
- Known issues and trust limits (details in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)):
  - **Testnet only.** Not tested with real funds; not audited by a third party (internal review and
    residual risks: [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md), reporting: [SECURITY.md](SECURITY.md)).
  - **The viewing key is permanent and all-or-nothing.** Once published, anyone can see all past and future transactions of the fund's account. It cannot be revoked; the only way to stop future visibility is to move funds to a new account.
  - **Spend receipts are self-reported.** The chain proves that a spend happened and what memo the fund attached; it does not prove the memo text is true (that the money really bought what it says).
  - **The operator chooses which key to publish.** A dishonest operator could publish the key of a different account. Mitigation: the key fingerprint is shown on the page and in the campaign memo, so independent copies can be compared; donors should check that the address in their QR belongs to that key.
  - **Donor codes are linkable inside one request.** If a donor reuses one code or adds identifying text to the memo, their donations become linkable to each other and visible to everyone with the key.
  - **The bot operator sees metadata:** Telegram chat ↔ donor code mapping, request timing, IP addresses of web visitors.
  - **Vote keys are bearer secrets.** Whoever holds the 16-character vote key can vote for that
    donation; losing it means losing the vote (not the donation). Votes are public with the key.
  - Detection depends on block confirmation and the polling interval (20 s by default).
  - **Viewing key birthday.** An auditor must import the UFVK with its birthday height (shown next to
    the key); a wallet that starts scanning later shows nothing.

## 8. Demo

- Link to your video presentation: TODO
- Link to your application (if available): TODO

---

## Built before the event vs during the event

- **Before the event (up to 19.12):** idea, reading of the Zcash documentation and rules, tool installation and checks (wallet, testnet coins), plan of the architecture. No project code was written before the start.
- **During the event (19.12–20.12):** all code in this repository, the module contract, tests, documentation and the demo video. The commit history is public and starts at the event.

TODO: confirm, and list anything else prepared beforehand.

## Use of AI tools

AI coding assistants were used during the event:

- TODO: which parts were generated by AI (for example: documentation drafts, test skeletons, boilerplate of API/bot), and which were written or rewritten by the team.
- Every generated part was reviewed, run and tested by the team; the team can explain all code in this repository.

## Third-party code and licenses

| Component | License | Use |
|---|---|---|
| TODO (e.g. FastAPI) | MIT | API |
| TODO (e.g. aiogram) | MIT | Telegram bot |
| TODO (e.g. qrcode) | BSD | QR codes |
| TODO (Zcash wallet / node tooling) | TODO | Watch-only wallet |

Project license: TODO (e.g. MIT, see `LICENSE`).

## What's next

- Main-net deployment with a dedicated account per campaign and a published key fingerprint per campaign.
- Signed spend receipts linked to invoices (hash of the receipt document in the memo).
- Sharing a single donation by note disclosure instead of a whole-account key.
- Multi-signature or threshold control of the fund's spending key when the tooling is production-ready.

No passwords, keys, seed phrases or tokens are stored in this repository.
