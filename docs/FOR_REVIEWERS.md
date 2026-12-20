# For reviewers: five minutes

## 1. The project in three sentences

Ashyq Qor is a charity fund on Zcash: donors pay from their own wallet to a shielded address, and the fund publishes its viewing key, so anyone can see every donation and spend with its memo without learning who the donors are. Donors vote on proposed spends with a secret vote key and weight by what they gave; the fund's spends carry a receipt in the memo. Anyone recounts the books from the key alone, or buys a plain-words AI report for 0.001 ZEC whose inference the service pays to Overpay from that revenue; the server holds no spending key.

## 2. A five-minute path

Python 3.12+, no Docker, no keys. In a fresh clone (`python3` on Ubuntu):

```bash
python -m tools quickstart --no-serve     # .venv, the flow on a demo chain, run-2 evidence, quick tests: ends "PASS: walkthrough, crosscheck, replay, tests"
```

It also writes the replay of run 2 (`dist/snapshot-live2/`). Activate `.venv` for the commands below (`. .venv/bin/activate`; Git Bash `. .venv/Scripts/activate`; PowerShell `.venv\Scripts\Activate.ps1`).

1. **Replay of the real run (1 minute).** Open `dist/snapshot-live2/index.html` from disk. It shows the second live testnet run of 19 Dec 2026: six transactions with CipherScan links, the audit (8/8) and a spend after finality with no flag. The banner says "replay, not live". Open `#/verify`: it recomputes the auditor pack's hashes in your browser, and the tampered sample fails ([PUBLIC_DEMO.md](PUBLIC_DEMO.md#replay-of-the-second-live-run)).
2. **Crosscheck (2 minutes).** `python -m tools crosscheck docs/runs/live-run-2.audit.json docs/runs/live-run-2.wallet-export.json` compares the audit's rows with a transaction list exported from the watch-only wallet itself (zecd's own list, so it checks our parsing, not a second node), per txid. Expect `MATCH: 6 of 6 transactions agree` ([INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)).
3. **Club vote (30 seconds).** `python -m tools club demo --lang en` runs the four starter steps (proposal with disclosure and milestones, eligibility, votes, tally, spend after finality) on DEMO DATA through the app's own API and ends `AUDIT PASS 16/16`; `python -m tools club budget --lang en` splits one budget across three proposals ([CLUB_VOTING.md](CLUB_VOTING.md)).
4. **Offline demo with the AI report page (the rest).** On a built-in chain, to click through the donor path and the paid report:

```bash
PAID_REPORTS=1 python -m tools demo      # PowerShell: $env:PAID_REPORTS=1; python -m tools demo   then http://127.0.0.1:8000
python -m tools check                    # doctor, i18n, a11y, secret scan, independent audit, red team, tests
```

What to look at in the demo:

- **Home (`#/`)**: two campaigns, raised and spent, and the DEMO DATA banner. The numbers are not typed in; they come from chain rows.
- **A campaign (`#/c/baspana-almaty`)**: the timeline lists every donation, proposal, vote and spend in block order. Find the spends with a flag (`before_finality`, `not_approved`): the rules mark them, they do not hide them.
- **Donate (`#/c/baspana-almaty/donate`)**: your browser makes a donor code and a vote key, then a QR. The demo chain "pays" it after a few seconds; type the code into "find my donation".
- **Vote (`#/c/baspana-almaty/vote/1`)**: paste the vote key, choose yes or no. A copied key is listed as `stale_key` and not counted.
- **Audit (`#/audit`)**: the viewing key, the report files with SHA-256 that your browser recomputes, and the steps to import the key into your own wallet.
- **Compare (`#/compare`)**: proposals side by side (disclosure, milestones, yes and no weight) and spending over time.
- **AI report (`#/ai`)**: pick a campaign and a language, get the price, a ZIP-321 QR and the memo `AQ1 RPT ...`; on the demo chain "Simulate payment" stands in for the wallet, then the status goes waiting, paid, delivered and the report appears with "checked against the audit" and the Books panel (reports, ZEC received, AI cost, self-funding). Without an Overpay key the report is the template text. The live version, paid from a real testnet wallet with real Overpay inference, is recorded in [OVERPAY.md](OVERPAY.md#live-record-19-dec-2026-public-testnet) (three txids).

Public demo mode (read-only, what a visitor to a hosted copy sees):

```bash
python -m tools share          # read-only server on http://127.0.0.1:8787, prints the tunnel command
```

In that mode the donor path still works, but inside a private in-memory copy for 15 minutes (the sandbox, `api/sandbox.py`); nothing shared changes. Details: [PUBLIC_DEMO.md](PUBLIC_DEMO.md).

To run the crosscheck on your own wallet instead of the committed export, follow the steps in [INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md). `python -m tools demo-capture` records the video clips and is not needed for review.

## 3. Where is what

| Path | What it is |
|---|---|
| `core/` | The rules, with no web code. `memo.py` parses the `AQ1\|...` memo format; `governance.py` is the tally, a pure function of chain rows; `audit.py` recounts everything from the viewing key; `chain_mock.py` and `chain_zecd.py` are the two chain sources; `paid_report.py` and `inference.py` are the paid report and the fact guard; `store.py` and `sync.py` keep the ledger |
| `api/` | FastAPI server: JSON routes, rate limits, the public-demo mode, the sandbox and the paid reports (`paidreports.py`) |
| `web/` | The page: plain HTML, CSS and JS, no framework, no third-party requests; kk, ru, en |
| `bot/` | Telegram bot: follow a fund, ask, donate, get reminders; it talks to `api/` |
| `infra/` | Docker stacks for testnet and regtest, the live-run script `live.py`, the fund's public key `fund.ufvk.txt` |
| `tools/` | `python -m tools <command>`: quickstart, demo, club, paidreport, check, redteam, docs, numbers, crosscheck, export, pipeline |
| `tests/` | Unit, API, bot, security and docs tests; `tests/test_redteam.py` runs the attack set; `tests/unit/test_governance.py` is the voting rules |

```mermaid
flowchart LR
    DW["Donor wallet<br/>(own spending key)"] -.->|shielded tx, memo AQ1| NET[("Zcash chain")]
    FW["Fund wallet<br/>(spending key, operator only)"] -.->|spend + receipt memo| NET
    NET -->|compact blocks| WO["watch-only wallet<br/>infra/ (viewing key)"]
    WO --> CH["core/chain_zecd.py<br/>core/chain_mock.py (demo)"]
    CH --> SY["core/sync.py + memo.py"]
    SY --> LG[("ledger<br/>core/store.py")]
    LG --> GV["core/governance.py<br/>core/audit.py"]
    GV --> API["api/"]
    API --> WEB["web/"]
    API --> BOT["bot/"]
    ZNS["core/zns.py<br/>name check"] -.-> API
    NET -->|same chain| AUD["Auditor<br/>any wallet + viewing key"]
    API -->|publishes viewing key| AUD
```

The dotted arrows are outside the server: the wallets hold spending keys, and the name lookup (ZNS) is a third-party service that is only compared with the fund's published address.

## 4. What is real today, and what is not

- **Real:** live runs on public Zcash testnet; the first two in detail here, runs 3 to 6 and the quarterly round in the [README](../README.md#7-project-limitations). Run 1 (17 Dec 2026, fund 1): six transactions, `AUDIT PASS`, its spend was too early and the rules now flag it, txids in [LIVE_RUN_1.md](LIVE_RUN_1.md). Run 2 (19 Dec 2026, fund 2, fresh key): six transactions, `AUDIT PASS` 8/8 with zero flagged spends, txids in [LIVE_RUN.md](LIVE_RUN.md), cross-checked against the watch-only wallet's own transaction list in [INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md). Paid reports: three 0.001 TAZ payments on public testnet, each delivered with Overpay inference, the third by `python -m api` on its own ([OVERPAY.md](OVERPAY.md)); a fourth paid by a script buyer over HTTP 402 and delivered with the template text, Overpay having rejected the order ([runs/buyer-agent-testnet.txt](runs/buyer-agent-testnet.txt)). The full flow also passes on a private regtest chain with real zecd wallets ([infra/README.md](../infra/README.md#works)).
- **A mistake in run 1:** the spend was paid before the result was final. The rules now flag it (`before_finality`) and `live.py spend` refuses to send early. Run 2 was made under that rule: its spend was mined at block 4,761,184, after finality at 4,761,181 ([LIVE_RUN.md](LIVE_RUN.md)).
- **Not yet:** a hosted live app (the static replay is at [ashyq-qor.pages.dev](https://ashyq-qor.pages.dev)), review by anyone outside the authors, a fund on main net, threshold custody on chain (FROST gates a payout only in our software, run 6), a paid report bought through the page against the live wallet, real Overpay credits bought with earned ZEC (testnet TAZ has no value, so "self-funding" is arithmetic). Club voting and the budget round ran live once on testnet in run 6 ([LIVE_RUN_6.md](LIVE_RUN_6.md)), with DEMO DATA as the fallback.
- **Upstream:** two pull requests to Unstoppable Wallet, [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) and [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081), open.
- **Not real:** the demo's chain is a mock and its addresses have no keys. Testnet only, no main net. Self-reviewed: the red team and the audit script are written by the authors ([SECURITY_REVIEW.md](SECURITY_REVIEW.md)). A vote is a public mandate, not a multisig: a spend that ignores it is flagged, not blocked.
- Current numbers (tests, attacks, benchmark) are generated: [numbers.json](numbers.json).

## 5. Questions you will have

**Why not a database or a block explorer?** A database is the operator's word; an explorer cannot read shielded notes. Here the books are rows decrypted from the chain with a key you can import yourself, and the totals are recomputed from them. See [TRUST.md](TRUST.md) and `tests/unit/test_audit.py`.

**Why Zcash and not a transparent chain?** On a transparent chain every donor's address and history is public. Zcash hides the donor and still lets the fund prove its books by publishing one key. What stays public is listed in [THREAT_MODEL.md](THREAT_MODEL.md#what-zcash-enforces-no-trust-in-us-needed).

**What does the viewing key reveal, and what not?** It shows every donation, vote and spend of the fund's account, with amounts and memos, forever; it cannot spend and cannot be revoked. It does not show who the donor is or their other payments. See [TRUST.md](TRUST.md#the-cost-of-transparency) and `tests/unit/test_audit.py::test_read_ufvk_refuses_non_viewing_keys`.

**Can the fund operator steal?** Yes: the operator holds the spending key, and a spend that ignores a vote is only flagged. The flag, the amount and the memo are public, so it is caught, not prevented. On demo data a payout needs 2 of 3 treasurers' FROST authorization, but the on-chain spend is still one key ([FROST.md](FROST.md)). See `tests/unit/test_governance.py::test_spend_flags`.

**What stops a fake donor or a double vote?** Weight counts only confirmed donations. A vote must reveal the next key of the donor's hash chain, so a copied or forged key is ignored. The reasoning is in [THREAT_MODEL.md](THREAT_MODEL.md#governance-donors-decide) (G1 to G4). Tests: `tests/unit/test_governance.py::test_copied_key_is_ignored`, `::test_forged_key_is_rejected`, `::test_weight_counts_repeated_code_and_ignores_unconfirmed`.

**What if a key is lost?** A lost vote key loses that vote, not the donation, and it cannot be rebuilt by us. The fund's viewing key is public, so it is recoverable. A lost spending key would strand the fund's money: that is the operator's backup to keep, and this repository has no recovery for it. See [README limits](../README.md#7-project-limitations).

**Why testnet?** The code has not had a third-party audit, and the faucet money is worth nothing. The main-net checklist is at the end of [NETWORK_UPGRADES.md](NETWORK_UPGRADES.md#before-main-net).

**What is Ironwood, and does it break this?** Ironwood is the pool that Orchard payments land in after a network upgrade (NU6.3); the old addresses and keys keep working. Our run saw zecd list incoming payments with `pool: ironwood`, and both pool names are counted as donations. We have not tested main net. See [NETWORK_UPGRADES.md](NETWORK_UPGRADES.md#orchard-and-ironwood-pools) and `tests/unit/test_pools.py::test_zecd_incoming_in_either_pool_is_a_donation`.

More: [SECURITY.md](../SECURITY.md) lists every threat with its test; [docs/README.md](README.md) is the index.
