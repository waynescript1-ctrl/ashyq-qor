# Threat model

This document says which guarantees come from the Zcash protocol and which ones depend on our software, our server or the fund's operator. It is written for the current version: **testnet only, not audited.**

## Actors

| Actor | Holds | Goal |
|---|---|---|
| Donor | Own wallet and spending key; the donor code they received | Give money privately, check it arrived |
| Fund operator | Fund's spending key (in their own wallet, not on our server) | Collect and spend money, prove honest use |
| Ashyq Qor server | Fund's **viewing key**, SQLite ledger, bot token | Detect and publish transactions |
| Public / auditor | Published viewing key, web page | Check the books without trusting anyone |
| Network observer | Network traffic, public blockchain data | Learn who donated or how much |

## What Zcash enforces (no trust in us needed)

| Property | Why it holds |
|---|---|
| Donor's address, balance and other transactions are hidden | Shielded (Orchard/Sapling) notes are encrypted; the fund's viewing key decrypts only notes sent to or from the fund's account |
| Amounts and memos are hidden from people without the key | Note encryption; only holders of the fund's viewing key (or the parties) can decrypt |
| The fund cannot be spent by the server | Spending needs the spending key. The viewing key cannot authorise spends ("the derivation is possible in one direction only") |
| A donation, once mined, cannot be altered or deleted | Consensus; the memo is part of the encrypted note |
| Anyone with the viewing key sees the same incoming list | Trial decryption of the public chain is deterministic; an independent wallet reproduces the list |
| Spends of the fund are visible to key holders | The full viewing key includes the outgoing viewing key, so spends made by the fund's wallet with its OVK are decryptable (amount, recipient, memo) |

## What must be trusted (the app, the server, the operator)

| # | Trust assumption | Risk | Mitigation / status |
|---|---|---|---|
| T1 | **The published viewing key belongs to the account that actually receives the donations.** | The operator publishes the key of a "clean" decoy account while QR codes point to a different address. | The full key is on the page and in the repository (`infra/fund.ufvk.txt`, with its history in git), so a swap is visible. Campaign addresses are diversified addresses of that same key, issued by the watch-only wallet. The practical check is end to end: a donor who imports the published key into their own wallet sees their own donation there; if the QR pointed elsewhere, it would not appear. The page shows the key's SHA-256 fingerprint (under "For specialists"), and `python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday <height> --api <app>` checks from a throwaway watch-only wallet that every campaign address belongs to the published key. Not implemented: running that address check inside the browser. |
| T2 | **Spend receipts are true.** | The memo `OUT\|receipt` is self-reported text. The chain proves a spend happened, its amount and its memo, not that the money bought what the memo says. | Shown as "receipt (reported by the fund)". Future: put a hash of the invoice/receipt document in the memo so it can be checked against a published file. |
| T3 | **The server shows the chain faithfully.** | Our server could hide or invent rows on the web page. | Nobody needs to trust the page: import the published viewing key into an independent wallet/tool and compare. Server-invented rows would not exist on chain. |
| T4 | **The bot operator does not de-anonymise donors.** | The bot sees which Telegram chat requested which donor code and when. Combined with the public ledger this links a Telegram account to a donation amount. | The bot keeps the chat_id ↔ donor_code pair only while it waits to notify the donor (`bot/storage.py`, `watches`): the row is deleted on confirmation, after a TTL, or by `/forget`, which also drops the chat's language and flood-control state. The bot never sends the donor's seed to the API: it derives the donor code and the one revealed vote key itself, and the API receives only those. Donors who need stronger privacy can generate a request on the web page or simply pay to the published address with their own memo. |
| T5 | **The web server does not log visitors.** | The server sees request timing and IP addresses; a request immediately followed by a donation of the same amount is linkable. | No access log (uvicorn `access_log=False`; the app logs no IP and no code); rate-limit state holds client addresses in memory only, for about a minute. Donor codes travel in POST bodies, not URLs, so proxies and browser history do not record them; `Referrer-Policy: no-referrer`, no third-party requests (local fonts, no CDN). Lookups of unknown and unpaid codes look the same. Donors can use Tor/VPN; payment can be delayed. Timing correlation remains a residual risk. |
| T6 | **The fund wallet uses its OVK for spends.** | A wallet can send without an outgoing viewing key; such a spend would still reduce the balance but its recipient/memo would not be visible. | The balance shown by any key holder would drop without a matching "out" row, which is itself visible. Documented in limitations. |
| T7 | **The data source (lightwalletd / node) is honest and available.** | A malicious or stale server can omit blocks (it cannot forge decryptable notes). Downtime delays updates. | Server address is configurable (`ZECD_SERVER`). On testnet only testnet.zec.rocks worked when we checked (others are listed in `infra/README.md`), so the live demo trusts that one server for availability and completeness, and it sees the watch-only wallet's IP address and sync timing (not the key: light clients download compact blocks and decrypt locally), and possibly which transactions the wallet fetches in full to read memos. For a fund whose key is public this reveals nothing new. Running your own Zebra node removes that trust; the regtest run already uses a local zebra. Health endpoint shows tip height and last sync, so staleness is visible. |

## Governance (donors decide)

| # | Threat | What stops it |
|---|---|---|
| G1 | Anyone with the viewing key reads every donor code and votes in their name | A code is derived from a secret vote key (PBKDF2, 100 000 iterations). A vote must reveal a key of the code's hash chain; the code alone is useless. |
| G2 | Someone copies a revealed vote key into a new vote (other proposal or other choice) | Each vote of a code must use a higher chain level than all earlier verified votes; going up the chain needs a SHA-256 preimage. Copies are listed as `stale_key`. |
| G3 | Someone copies a vote seen in the mempool and gets it mined in the same block first | Order inside a block is by txid, so the copy may win once. The donor votes again with the next level and wins (the copier cannot produce it). Residual risk, documented. |
| G4 | Brute-forcing another key that maps to a 40-bit donor code | The slow PBKDF2 step: about 1.1e17 SHA-256 evaluations per code. Acceptable for testnet amounts; longer codes or Argon2 for main net. |
| G5 | The fund edits a proposal after votes | Every proposal has a published sha256 digest, and the fund anchors it on chain with a memo `AQ1\|slug\|PROP\|P<id>\|<sha256>` sent from the fund account (only the spending key can send it). The tally shows the anchor and flags `not_anchored`, `anchor_mismatch` or `anchored_late`; with `REQUIRE_ANCHOR=1` such a proposal cannot be approved. |
| G6 | The fund spends without approval or more than approved | The spend memo names the proposal; the tally flags `not_approved`, `before_deadline`, `before_finality` (paid before the result was final), `over_amount`. Spends without any proposal stay visible as plain spends. The chain cannot block a spend: votes are a public mandate, not a multisig. |
| G7 | The server counts votes wrongly | The tally is a pure function of chain rows (`core/governance.py`); `python -m core.governance proposals.json` recomputes it from the auditor's own watch-only wallet. |
| G8 | The web or bot server keeps vote keys | The web page derives everything in the browser and sends the server only the key being revealed. With `PUBLIC_URL` set, the bot's Donate and Vote buttons open the page, so the bot never sees a vote key; only without a page (or with `BOT_VOTE_KEYS=bot`) does it see the seed while building the vote, and it does not store it; donors who do not trust it use the web page or build the memo themselves. |
| G9 | A tiny minority decides because nobody else voted | Optional per-proposal `quorum_bps`: yes + no weight must reach that share of the weight eligible at the deadline, otherwise `no_quorum`. |
| G10 | A result is read before a reorg is ruled out | `finalized` turns true once the tip is 10 blocks past the deadline; only confirmed votes count, and a reorg rolls rows back before re-sync (also a shallow one that ends on a higher tip: a row in the rescan window that the chain no longer lists is unconfirmed again). A spend mined before that is flagged `before_finality` and not counted as approved spending; `infra/live.py spend` refuses until the result is final. The first live testnet run (docs/LIVE_RUN_1.md) spent 3 blocks after the deadline, inside the window; its spend now shows that flag. |
| G11 | Junk vote memos (cheap to send) burn server CPU | Votes from codes without a confirmed donation are rejected without the PBKDF2 check; key checks are cached; tallies are cached per ledger version. One PBKDF2 run per distinct junk key naming a real code remains (the sender pays a fee each time). |
| G12 | The fund gives itself vote weight by paying itself with donor memos | Payments from the fund to itself are never counted as donations (only as an `out` row of the fee). |

Votes are public to viewing-key holders (code, choice, weight). A vote links a donor code's donations to its choices, not to a person.

## Privacy limits that cannot be fixed by the app

- **The viewing key is permanent and all-or-nothing.** "A key that you give out stays valid." "The holder of a viewing key sees all the past and future payments of the account." Publishing it is a one-way decision. To stop future visibility, the fund must move its money to a new account; old transactions stay visible forever. This is acceptable for a public fund by design, but must not be done with an account that has any private history.
- **Everything sent to the fund is public.** Amount, time (block height) and memo of every donation are visible to the whole world. A donor who writes their name in the memo, or sends an unusual amount that they also mention publicly, de-anonymises themselves.
- **Donor code linkability.** A donor code is random and per request, so two donations are unlinkable by default. If a donor reuses a code (or shares it), all donations with that code are linked to each other and to whoever knows the code.
- **Small anonymity set on testnet / small funds.** With few donations, timing alone can identify a donor to someone who knows when they paid.
- **Verifier cannot prove who sent a payment.** Viewing keys show the receiver side; there is no proof of the sender. "I donated 1 ZEC" can only be shown by revealing the donor code (or note details), which anyone who learns the code could also claim. The donor code is a lookup handle, not a proof of identity.

## Secrets handling

| Secret | Where it lives | Not in |
|---|---|---|
| Fund spending key / seed | Fund operator's wallet only | Server, repository, video |
| Donor's seed | Donor's wallet only | Anywhere in this system |
| Viewing key | Server `.env` and published on the page (it is public by design) | — |
| Donor's vote key (seed) | Donor only (web: generated in the browser) | Server database, logs, repository |
| Telegram bot token | Server `.env` (git-ignored) | Repository, video, logs |

`.env`, `*.key`, `*.seed`, `wallets/` and `secrets/` are listed in `.gitignore`. `.dockerignore` also keeps them (and `infra/secrets/`) out of images. Before each release the tree and the full history are scanned for secrets and the pinned dependencies are audited; the commands are in [SECURITY.md](../SECURITY.md#supply-chain-and-secrets-checks-run-before-a-release). The last scan found only `infra/fund.ufvk.txt`, the public viewing key.

See also [SECURITY_REVIEW.md](SECURITY_REVIEW.md) for the findings of the internal review and the residual risks.

## Out of scope

- Main-net funds, legal compliance of donations, KYC of the fund.
- Compromise of the donor's or the fund's device.
- Attacks on the Zcash protocol itself.
