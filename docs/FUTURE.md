# The future we are building toward

This page describes where Zcash can be in a few years if privacy becomes accountable, and which working
pieces of that future exist today in our five projects. What is a plan is marked as a plan.

## One day in that future

Aigerim in Pavlodar sees that the animal shelter needs feed. She scans a QR on the shelter's page.

1. **The link is checked before she pays.** Her wallet reads a `zcash:` payment link whose amount, memo and
   label mean exactly what the shelter intended; a malformed or misleading link is refused with a plain
   explanation. *Today:* zip321-kit, 147 conformance vectors, an error in the ZIP 321 example itself found
   and fixed upstream ([zcash/zips#1604](https://github.com/zcash/zips/pull/1604)); Unstoppable pull requests
   [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080) and
   [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081).
2. **She pays in tenge terms, the shop or fund sees "paid" only after a block.** *Today:* Unstoppable
   Kazakhstan edition (KZT prices, paid-after-block), built for the Unstoppable challenge.
3. **She knows she pays the real shelter, not an impostor.** The shelter's human-readable name resolves to its
   address, and a changed address is flagged before paying. *Today:* Zingo × ZNS name check, built for the
   Zingo × ZNS challenge.
4. **Her gift is private, the fund is public.** No one learns that Aigerim gave, or how much; everyone can see
   every coin that came into the fund and every coin that left it, and recompute the totals from a published
   viewing key. With her private code she can check that her own gift and vote were counted. *Today:* Ashyq Qor
   on testnet, a live run with txids, `python -m tools myvote`.
5. **Donors decide together, under written rules.** Proposals are anchored on chain with a hash; donors vote
   with memos; review windows, quorum, veto and milestone reports follow ZIP 1016-style rules; self-votes and
   large holders are flagged. *Today:* Ashyq Qor governance engine, audited block by block.
6. **Every report and receipt is sealed.** The fund seals its quarterly report and receipts in one
   transaction; anyone holding one document can prove it was in the batch without seeing the others.
   *Today:* Mör, five Ashyq Qor documents sealed on testnet in one batch.
7. **Anyone can ask "is this fund honest?" and pay a few cents in ZEC for the answer.** An AI service reads
   the public books, writes a plain-language audit, and pays for its own model out of what it earns; its own
   books are public too. *Today:* paid reports, delivered hands-off on testnet; a receive-only mainnet service
   is running and waiting for its first buyer.

## What changes for Zcash

| Today | In that future |
|---|---|
| "Private money" sounds like "something to hide" | Private money is the money you can trust: givers protected, books provable |
| Grant and dev-fund decisions are hard to follow | Every decision, vote and payout has an on-chain anchor anyone can check |
| Charities and public bodies avoid shielded coins | They use Zcash because it is the only network that protects donors and proves the books |
| Each wallet invents its own memo and link handling | Shared, tested formats: ZIP 321 vectors, a public-fund memo standard any wallet can adopt |
| AI agents need credit cards | AI agents earn and spend ZEC, with books anyone can read |

## What is still a plan

- Mainnet funds: every fund run so far is on testnet; only the paid-report service listens on mainnet.
- Spending by several keyholders (FROST) and secret ballots: designed, not built.
- An external security audit.
- The public-fund memo format as a submitted ZIP: a draft with test vectors exists
  ([ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md)), not yet submitted.

The idea behind all of it: [ACCOUNTABLE_PRIVACY.md](ACCOUNTABLE_PRIVACY.md). How to adopt the pieces today:
[INTEGRATE.md](INTEGRATE.md).
