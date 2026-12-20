# What real funds told us, and what we changed

On 20 Dec 2026 we wrote to about 40 working charitable funds and shelters in Kazakhstan (WhatsApp, one
short message each) and asked for their opinion. We said plainly that this is a learning project on Zcash
testnet: no real money, nothing to connect.

No fund is named here, and no answer is quoted: one fund asked us not to use it as an example in any form, so
the answers below are a summary, without cities or details by which a fund could be recognised.

## What they answered

| | Count |
|---|---|
| Funds and shelters written to | about 40 |
| Answered by the evening of 20 Dec | 4 |
| Wanted to accept ZEC | **0** |
| Number from an old directory, the fund closed about four years ago | 1 |
| No answer yet | the rest |

Most of the funds that answered declined. The main reasons:

1. **The law of Kazakhstan on digital assets**, and the risk to the fund's bank accounts.
2. **The fund decides what money is spent on.** Donors voting on spending is not wanted.
3. **They already publish receipts and bank statements.** Transparency is not missing for them; a new channel
   of money would add work and risk.
4. **No reason given.** A plain "no" is a fair answer.

Nobody owes us a reason, and we did not argue with any answer.

## Our own reading of the law (not legal advice)

We read the rules ourselves. This is our reading, to be checked by a lawyer before
anything touches a real fund:

- **Digital assets.** The Law of the Republic of Kazakhstan "On digital assets" (2023) separates secured from
  unsecured digital assets; trading unsecured ones (ZEC is one) is allowed through platforms licensed in the
  Astana International Financial Centre (AIFC) and under the National Bank's rules, and the Code of
  Administrative Offences sets fines for dealing with them outside those rules. A fund taking ZEC directly
  from donors would be outside them.
- **Non-profit accounting.** The Law "On charity" and the tax rules for non-profits expect income and spending
  in tenge, with documents showing that money went to the stated purpose.
- **Bank accounts and financial monitoring.** A fund's bank and the Agency for Financial Monitoring look at
  where money comes from; coins received privately are what they are least able to trace, so a fund risks its
  bank account for a small gain.

Our conclusion: **a fund in Kazakhstan should not receive ZEC today.** The money stays in tenge, in the bank;
Zcash can still do one useful thing that needs no ZEC in the fund's hands: seal the fund's spending report so
nobody, the fund included, can change it unnoticed afterwards.

## What we changed

| What we heard | Our answer | Where to check |
|---|---|---|
| A fund may not accept digital assets | The main path for Kazakhstan becomes **tenge through the bank, Zcash only for the seal of the spending report**. The fund never holds ZEC; a sealer wallet writes one memo with the report's hash | the seal of a spend record, done on testnet: step 5 of [PATH.md](PATH.md#the-full-path-one-donor-five-projects-20-dec-2026) (tx `a3f14616…`, block 4765291); the plan: [ROADMAP.md](ROADMAP.md#2-in-1-to-3-months-tenge-in-the-bank-the-seal-on-zcash) |
| Accounting must be in tenge, with proof of purpose | The sealed record names an amount, a currency, a budget line and the sha256 of the receipt or bank statement line; it does not replace the accounts, it pins them | Mör's spend record format, checked by `python -m tools path --full` (step 5) |
| Banks and financial monitoring react to privacy coins | In the tenge mode no donor money passes through Zcash at all; the only Zcash transaction is the seal, paid by the sealer wallet | [ROADMAP.md](ROADMAP.md#risks-and-what-is-not-solved) (who pays the seal's fee is an open question) |
| Donor voting on spending is not needed: the fund decides | **Report mode by default**: donors see what came in and what it was spent on, the fund decides; voting becomes an option a fund turns on. Donors may add a **wish** (a category such as food or medicine), and the page shows wishes next to actual spending; the fund is not bound by them | in work as a separate change (WISHES.md, not yet in this branch); voting stays as it is for funds and clubs that want it ([CLUB_VOTING.md](CLUB_VOTING.md)) |
| We already publish receipts and statements | Then the seal is the only addition: the files a fund already publishes become checkable for later edits, with nothing else to learn | [SEALING.md](SEALING.md), [SEALED_MILESTONES.md](SEALED_MILESTONES.md) |
| The law was the first objection | We had not read it closely before writing; we should have. The section above is the result, and the roadmap starts from it | this page |

## What we do not claim

- That any fund is interested in Zcash: of those that answered, none is.
- That the tenge mode is legal for a fund: it is our reading, not a lawyer's opinion.
- That a seal proves a receipt is genuine: it proves the file existed unchanged by a block.
- That 4 answers out of about 40 represent funds in Kazakhstan.
