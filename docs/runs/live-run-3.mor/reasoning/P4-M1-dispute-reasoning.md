# Committee reasoning: dispute of P4 M1, campaign kitaphana-r3

Live run 3 on Zcash testnet (docs/LIVE_RUN_3.md). All wallets belong to the project; the supplier, the invoice and the delivery are scenario text of a test run, not a real purchase.

- Proposal: P4 "30 books, in two milestones", pinned by tx 42b6f41a530ccfb0b67cec350ac2b6192886f49fac07e271f37292ad85d3f32a at block 4763107.
- Disputed payout: M1, tx 60fe26605802d357b926671abf563715dede6a60718fdafcfddef73eeaf42257, block 4763159, receipt "invoice 31: first 15 books".
- Dispute: donor 8STSY1ME, reason not_delivered, tx c6b82f79c3d9e9c10c9677964a9720c33f7c0291d652697d9c898a711352714c, block 4763164; weight 200000 zat against a threshold of 120000 zat, so the payout is disputed from block 4763164 and M2 is held.

## What the committee checked

1. Invoice 31 names 15 books, the amount of M1 matches it (0.0012 TAZ paid, the milestone allows 0.0015).
2. The library's delivery note for the first 15 books is dated before the dispute; the donor's objection was that the books were not on the shelf yet. They were in cataloguing, which the delivery note says.
3. Nothing in the dispute shows the payment went to another recipient or that the amount was wrong.

## Decision

Uphold. The M1 payout stands; the hold on P4 lifts for payments in blocks after this resolution. The donor's dispute stays on chain next to the payout, and anyone can read this reasoning against its seal.

Committee member sending the resolution: GW11N613 (not one of the two reviewers drawn for P4).
