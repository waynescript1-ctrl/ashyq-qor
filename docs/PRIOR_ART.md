# Prior art and how this differs

The idea that a charity can publish its viewing key is not new; we build the working product around it.

| Prior work | What it does | Difference |
|---|---|---|
| ECC, "Viewing keys: selective disclosure" ([blog](https://electriccoin.co/blog/viewing-keys-selective-disclosure)) | Suggests that a charity may publish its viewing key | Same principle; we add the donor flow (ZIP-321 + donor code), spends with receipts, donor voting and a recompute tool |
| zecdonations, ZecHub Hackathon 2025 ([code](https://github.com/ZecHub/zechub/tree/main/Hackathon/2025/zecdonations)) | Campaign pages with a shielded address and a goal | No published key, no donor codes, no spend accounting or voting |
| Monero General Fund ([transparency report](https://web.getmonero.org/2020/06/30/gf-transparency-report.html)) | Publishes a view key so incoming funds can be checked | Every spend here carries a memo saying what it was for, under a proposal donors voted on |
| ZecLedger (ZecHub 2026) | Private bookkeeping from a viewing key, reconciled with ZIP-321 | Private books for the owner; ours are public books for everyone |
| Steward (ZecHub 2026) | Threshold (FROST) treasury for a DAO | Keyholders decide; here donors vote by weight. Threshold spending is on our roadmap |
| zec-watch ([code](https://github.com/ahmedkadd/zec-watch)) | Memo scanning with a viewing key | A utility; we build the fund, the donor flow and governance on top |

## Projects of the same week (read 20 Dec 2026)

Zcash projects built for the same weekend, compared on the properties that matter to a public fund. Each of
their cells comes from the project's public README or code at the commit named (read with `gh api`, data
only, nothing run). Each of our cells names a file, a test or a txid. The same table, in kk / ru / en, is on
the Compare page (`#/compare`, `web/compare.js`, `tests/test_compare_projects.py`).

| Property | Ashyq Qor (this repo) | [VoteZ](https://github.com/EpocliptiX1/Zcash-Vote) @ `06af495` | [VEILCARE](https://github.com/zhanpi1991-hub/VELICARE) @ `6c48f61` | [ZecWaiter](https://github.com/adilbayevmiras/zecwaiter) @ `26f18ae` | [ZecDesk](https://github.com/duesenbek/zecdesk) @ `7b52a3f` | [SealScore](https://github.com/mansurkenma54/sealscore) @ `e5da0fd` | [Zcash Trust](https://github.com/mshaim001-hue/zcash) @ `f646902` |
|---|---|---|---|---|---|---|---|
| Who confirms a donation | anyone with the published viewing key: `python -m core.audit verify` | not donations; voter weights read by a registrar with viewing keys (path A) or proven in ZK with no registrar (path B) | the operator: `POST /api/operator/donations/{id}/confirm` with a token and the txid (research/ZCASH_INTEGRATION.md) | the café's watch-only server (UFVK), matched by memo | the operator's zecd wallet, or a txid checked by hand | not donations; anyone with the viewing key published at the end checks the records (`deploy/check.sh`) | not donations; a reviewer checks a signed bundle of note proofs (ZAIR, Halo2) |
| Money after a vote | the spend memo names proposal and milestone; a payout before the result is final is flagged (`core/governance.py`) | tally only, no payout tied to the vote | no voting | no voting | no voting; earned ZEC pays for AI | no payments | no payments |
| Payouts, disputes, seals | milestone payouts; a disputed payout held until a sealed resolution (`tests/test_disputes.py`, [LIVE_RUN_3.md](LIVE_RUN_3.md)); Mör seals ([SEALING.md](SEALING.md)) | none | hash-chained audit log; no payouts on chain | underpayment flagged | invoice expiry, duplicate-txid guard, daily caps | appeals go to a judge drawn by a block; the old score is kept | none |
| Ballot privacy | pseudonymous donor code; votes readable with the key, **not secret** | **zero-knowledge ballots**: Groth16 in the browser; Halo2 with a 3-of-5 threshold key | no voting | no voting | no voting | scores sealed until every judge seals; judges see codes, the server knows names | no voting; wallet and balance stay hidden |
| Live txids | testnet `37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019` ([PATH_LIVE.md](PATH_LIVE.md)), runs 2 and 3; mainnet `5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a` | testnet runs in `examples/`; no txid in the README | none in the README; demo campaigns simulated | testnet `cb94a99cf07cfaebd70194e0b87e954a0436544b0a995bebb83df54de1b7cbc0`, block 4,762,850 | an Overpay order id; no Zcash txid listed | testnet, listed in their PROOF.md | local regtest only |
| Mainnet | paid-report service only: one sale, 19 Dec 2026 ([MAINNET.md](MAINNET.md)); the fund itself on testnet | no, testnet only | no, mainnet disabled in code | no, testnet only | not stated; QR invoices on testnet | no ("nobody has paid real fees") | no |
| Tests | over 2,000 offline (`pytest -q`) | 24 (`npm test`) | 16 backend (pytest) + Vitest | `npm test`, count not stated | 6 (pytest) | 86 (`npm test`) | HTTP smoke suite (`gate3/smoke.py`) |
| AI paid in ZEC | yes: reports paid in ZEC; Overpay credits reloaded by hand (`python -m tools treasury`) | no | no | AI paid from Overpay credits; ZEC into credits is a next step | **yes, automatically**: TreasuryManager sends ZEC to Overpay with caps | no | no |
| Where it is stronger | we are weaker on: secret ballots, a fund on mainnet | secret ballots with ZK proofs | SD-JWT donor ID with selective disclosure; a sourced directory of real charities | a complete shop flow (chat, tenge price, kitchen screen) | automatic ZEC reload of AI credits; an HTTP 402 API for agents | a complete olympiad flow with appeals and a live public testnet site | ZK proof of unspent notes without showing the wallet |

Not found and not compared: a project called "Prepaid" (no public repository found by name on 20 Dec 2026).
None of the six READMEs claims a mainnet run, so the mainnet row is from their own words.
