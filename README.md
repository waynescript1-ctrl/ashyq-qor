# Ashyq Qor (Ашық қор, "Open Fund")

A public donation fund on Zcash where anyone can audit every coin that comes in and goes out, and no donor is ever named.

Donors pay with a shielded Zcash transaction from their own wallet using a ZIP-321 payment link or QR code. The memo carries a random donor code. The fund publishes its viewing key, so anyone can check incoming donations and outgoing spends (each spend carries a receipt memo) independently of us. The server only watches: it holds a viewing key, never a spending key.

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

Core flow in three steps:

1. Ask for a payment link → get QR + donor code.
2. Pay from a Zcash testnet wallet.
3. See the donation on the public page and find it by your code; see the fund's spends with receipts.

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
| TODO: zecd / zcash-devtool / lightwalletd | Watch-only wallet that imports the viewing key and lists transactions (`infra/`) |
| TODO: testnet lightwalletd server | Chain data source |
| TODO: donor and fund wallets (e.g. Zingo PC) | Paying and spending in the demo |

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
  - TODO: Docker (for the watch-only Zcash wallet in `infra/`), if used
  - For the live demo only: a Zcash testnet wallet with test coins (TAZ)
- Dependencies: TODO (list from `requirements.txt` / `pyproject.toml` once final)
- Installation steps:

```bash
git clone TODO-repo-url ashyq-qor
cd ashyq-qor
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt   # TODO: confirm file name
```

## 5. Running the Project

- Configuration requirements:
  - Copy `.env.example` to `.env` (TODO: confirm). `.env` is git-ignored and must never be committed.
  - Variables: TODO (e.g. viewing key of the fund, lightwalletd server URL, Telegram bot token, network = testnet).
  - Offline mode: TODO (MockChain, no network, no keys required).
- Commands to run the project:

```bash
# TODO: final commands from the lead
# Offline demo with deterministic mock chain:
#   TODO
# Live testnet:
#   docker compose up        # TODO: confirm
```

Then open TODO (e.g. `http://localhost:8000`).

## 6. Testing

- Steps to test the project:

```bash
pip install -r requirements.txt pytest
pytest -q
```

  Live check (testnet):
  1. Open a campaign, request a payment link, note the donor code.
  2. Pay the QR from a testnet wallet.
  3. Wait for the transaction to be mined (TODO: typical delay), refresh the campaign page, search the donor code.
  4. Import the published viewing key into an independent wallet and compare the transaction list.

- Expected results:
  - `pytest`: TODO (number of tests, all passing). The end-to-end scenario in `tests/e2e/` runs on the mock chain without network access.
  - Live: the donation appears with the correct amount and donor code; the code lookup returns exactly that transaction; the spend appears in "out" with its receipt memo; balance = raised − spent.

### Where to verify each claim

| Claim | Where in code | Command to verify |
|---|---|---|
| Payment link follows ZIP-321 (address, amount, base64url memo) | TODO (`core/links/` or similar) | `pytest -q -k uri` TODO |
| Memo format `AQ1\|slug\|code\|text` parsed for in and out | TODO (`core/` memo parser) | `pytest -q -k memo` TODO |
| Donor code is random 8-char Crockford base32, no personal data | TODO | `pytest -q -k donor_code` TODO |
| Ledger is idempotent (same txid twice is stored once) | `core/store.py` | `pytest -q -k idempot` TODO |
| Server holds no spending key, only a viewing key | `infra/` config, `.env.example` | `grep -ri "spend" infra/ .env.example` TODO |
| Raised / spent / balance computed from chain data | `api/` | `pytest -q tests/e2e` |
| Lookup by donor code returns the donation, unknown code returns 404 | `api/` | `pytest -q tests/e2e` |
| Works without network on deterministic fixtures | `core/chain_mock.py` | `pytest -q tests/e2e` |
| Live testnet transactions | TODO txids | TODO block explorer links |

## 7. Project Limitations

- Incomplete features:
  - TODO (filled in at feature freeze).
- Known issues and trust limits (details in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md)):
  - **Testnet only.** Not tested with real funds; not audited.
  - **The viewing key is permanent and all-or-nothing.** Once published, anyone can see all past and future transactions of the fund's account. It cannot be revoked; the only way to stop future visibility is to move funds to a new account.
  - **Spend receipts are self-reported.** The chain proves that a spend happened and what memo the fund attached; it does not prove the memo text is true (that the money really bought what it says).
  - **The operator chooses which key to publish.** A dishonest operator could publish the key of a different account. Mitigation: the key fingerprint is shown on the page and in the campaign memo, so independent copies can be compared; donors should check that the address in their QR belongs to that key.
  - **Donor codes are linkable inside one request.** If a donor reuses one code or adds identifying text to the memo, their donations become linkable to each other and visible to everyone with the key.
  - **The bot operator sees metadata:** Telegram chat ↔ donor code mapping, request timing, IP addresses of web visitors.
  - Detection depends on block confirmation and the polling interval (TODO: measured delay).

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
