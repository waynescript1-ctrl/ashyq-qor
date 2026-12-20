# Where to grow: the project and Zcash

A plan in four stages, starting from what already runs and from what real funds told us
([FEEDBACK.md](FEEDBACK.md)): none of the funds that answered wants to receive ZEC, and under our reading of the
law of Kazakhstan a fund should not. So the main path for a fund in Kazakhstan is **tenge in the bank, the
spending report sealed on Zcash**. ZEC donations stay for funds and clubs where they are allowed, and for donors
abroad through a licensed provider.

Every "done" below has a command or a file; every target is a number we can miss.

## 1. Now: what works, and how to check it

| What | Check |
|---|---|
| One testnet donor through five projects: a link checked by zip321-kit, donation, vote, a payout authorized 2 of 3 with FROST, the Mör seal of its spend record | `python -m tools path --full`: 5 PASS, 1 FAIL (Overpay's upstream was down), 2 NOT CHECKED ([PATH.md](PATH.md#the-full-path-one-donor-five-projects-20-dec-2026)) |
| The project's recorded claims: txids, club audit, live run 6, the path, the buyer guard, a separate recount | `python -m tools verify-all --offline`: VERIFY-ALL PASS 6/6 |
| Books that recount from one published viewing key; a quarterly round | [LIVE_RUN.md](LIVE_RUN.md), [LIVE_ROUND.md](LIVE_ROUND.md) (AUDIT PASS 14/14) |
| Club voting, one member one vote; participatory budget | [CLUB_VOTING.md](CLUB_VOTING.md), [LIVE_RUN_6.md](LIVE_RUN_6.md) |
| Anonymous club vote with blind-signed tokens (RFC 9474), two rounds on testnet | ANON_VOTE.md (merged separately into main) |
| Sealing a fund's public files, and milestones paid only after a sealed report | [SEALING.md](SEALING.md), [SEALED_MILESTONES.md](SEALED_MILESTONES.md) |
| A paid AI report, ZEC in, inference out; four mainnet sales | [OVERPAY.md](OVERPAY.md), [MAINNET.md](MAINNET.md) |
| The whole test suite | `python -m pytest -q` (<!--n:tests_passed-->2563<!--/n--> passed at the last count) |

What is not done, plainly: no real fund uses it; the fund runs on testnet; the on-chain spend is signed by one
wallet key (FROST gates it in our software); no review by anyone outside the authors.

## 2. In 1 to 3 months: tenge in the bank, the seal on Zcash

The mode for funds in Kazakhstan. The fund changes nothing about how it receives and spends money.

1. **Statement in.** Once a month the fund exports its bank statement (CSV, the format its bank gives) and the
   receipts it already publishes.
2. **One record per spend.** For each outgoing payment: amount in tenge, budget line, date, sha256 of the receipt
   or statement line. This is Mör's spend record (`mor grant-spend` with the currency set to KZT), the same
   record step 5 of the path sealed on testnet.
3. **Seal.** All records of the month in one Mör batch: one Zcash transaction from a sealer wallet, memo
   `MOR1|<root>|B<n>`. The fund holds no ZEC.
4. **Donor checks.** The fund page shows the month's spending with a "check" button per line; the check runs in
   the browser against the published proof, and anyone can confirm the seal on chain with the sealer's viewing
   key (`mor verify --ufvk-file`), without trusting us or the fund.
5. **Report mode by default, wishes instead of votes.** The fund decides; donors may leave a wish (a category),
   shown next to actual spending. In work as a separate change.
6. **Kazakh first** for the new statement and check pages (the existing pages are already kk / ru / en).

Pilot: one fund, on testnet, with its real published statements (no money moves on chain). Nobody has agreed
yet; we will ask the funds that answered only if they say they want to hear more.

Targets: 3 monthly statements sealed for the pilot; every line checkable by `python -m tools path`-style
offline verification; a fund's monthly work under 15 minutes (measured on the pilot, not assumed).

## 3. In 3 to 6 months: the regulated path for ZEC

Only if a lawyer confirms each step.

- **AIFC.** In Kazakhstan unsecured digital assets are traded through platforms licensed in the Astana
  International Financial Centre. We would look for one that lists ZEC and ask about its regulatory sandbox for a
  donation flow.
- **ZEC only on the donor's side.** A donor abroad pays in ZEC to a licensed provider; the provider converts and
  pays the fund in tenge to its bank account, with the donor's memo (donor code) carried into the payment
  reference. The fund never holds ZEC; its books stay in tenge; the provider does the checks the law asks of it.
- **What Zcash still adds:** the donor's privacy towards the public, the provider's published viewing key for
  the donation inflow, and the seal of the fund's spending from stage 2.

Targets: one written legal opinion on the tenge mode and on the provider flow; one licensed provider that
answers in writing (yes or no).

## 4. In 6 to 12 months: what the Zcash ecosystem gets

The parts that are useful beyond one fund, as libraries with their own tests:

| Library | From | What another project gets |
|---|---|---|
| ZIP 321 link checking | zip321-kit (147 vectors) | a wallet-side guard: allowlisted payee, amount cap, memo shown before paying |
| Report sealing | Mör | seal, spend record and grant check for any organization's documents |
| FROST payout authorization | `core/frost_auth.py` ([FROST.md](FROST.md)) | 2-of-3 approval of exactly one payout, checkable by anyone |
| Anonymous vote | RFC 9474 blind signatures (ANON_VOTE.md) | one-member-one-vote ballots in shielded memos |
| Fund memo format | [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) | one grammar for donations, votes, proposals and spends, with test vectors |

Proposals to wallets and ZIPs (Zashi, Zodl, Zingo and others):

1. **A "fund report" view.** Import a published viewing key read-only and show a fund's incoming and outgoing
   payments with their memos and a balance: what our audit page does, inside the wallet people already use.
2. **Show the memo of a ZIP 321 link before paying, and keep it.** We found a wallet dropping it (finding U5 in
   [FINDINGS.md](FINDINGS.md)); a conformance suite for ZIP 321 exists (zip321-kit).
3. **Recognise seal memos.** A memo starting `MOR1|` is a seal; a wallet could show "document seal" and offer
   to check a file against it, instead of raw text.
4. **Open the fund memo draft for discussion** on the Zcash forum, then submit it as a ZIP if anyone outside
   the authors finds it useful; its nine open questions are listed in the draft.
5. **FROST on chain.** When wallets support FROST-signed Orchard spends, our authorization check becomes the
   chain's rule instead of software's.

Targets by month 12: the 2 open upstream pull requests answered (merged or closed with a reason); the memo
draft posted with at least 1 review from outside the authors; at least 1 project outside ours using one of the
libraries above; at least 1 wallet issue or pull request for the "fund report" view.

## Metrics, all stages

| Metric | Now | Target | When |
|---|---|---|---|
| Funds using the tenge-and-seal mode (testnet pilot) | 0 | 1 | 3 months |
| Monthly statements sealed for a fund | 0 | 3 | 3 months |
| Path steps PASS in `python -m tools path --full` | 5 of 8 | 7 of 8 | 3 months |
| Written legal opinion on the tenge mode | none | 1 | 6 months |
| Projects outside ours using one of our libraries | 0 | 1 | 12 months |
| Upstream pull requests answered | 0 of 2 | 2 of 2 | 12 months |

## Risks and what is not solved

- **No demand yet.** None of the funds that answered wants ZEC, and none has asked for the seal either. The
  tenge mode is our answer to their objections, not something they asked for.
- **The law.** Our reading may be wrong in either direction; nothing reaches a real fund before a lawyer reads
  it.
- **Who pays the seal.** A seal costs a Zcash fee; someone must hold a little ZEC for the sealer wallet. If that
  is the fund, the ZEC question comes back in a small form.
- **A seal is not an audit.** It proves a file existed unchanged by a block, not that a receipt is genuine.
- **One wallet key.** Until FROST spends exist on chain, a fund's spending key is one key.
- **Viewing keys are permanent.** A published viewing key shows every later payment of that account; a fund
  must use a separate account for what it publishes.
- **Dependencies.** Overpay's upstream was unavailable on 20 Dec; a provider for the ZEC flow may not exist.
- **Size of the team.** Students; every stage above is sized for that, and stage 3 depends on people outside
  the team.
