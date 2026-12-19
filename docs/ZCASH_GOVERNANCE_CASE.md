# Zcash's own governance problem, and where this project fits

We built Ashyq Qor after reading how Zcash funds itself. This page lists the sources we used and maps each pain point to what this repository does, and does not, solve.

## Timeline (sources)

| When | What happened | Source |
|---|---|---|
| 2016 | Launch with the Founders' Reward: 20% of the block reward for four years | [ECC](https://electriccoin.co/blog/founders-reward-transfers) |
| Jan 2020 | Dev fund sentiment poll of the Zcash Community Advisory Panel via Helios; the result was advisory | [forum](https://forum.zcashcommunity.com/t/community-sentiment-polling-results-nu4-and-draft-zip-1014/35560) |
| Nov 2020 | Dev Fund under ZIP 1014: 20% for four years; recipients owe quarterly reports and conflict-of-interest disclosure | [ZIP 1014](https://zips.z.cash/zip-1014) |
| Jun 2024 | First coin-weighted poll; voting with notes needed a registration window | [forum](https://forum.zcashcommunity.com/t/coin-weighted-poll/47964) |
| 2024 | ZIP 2001: the lockbox is a value pool with "no way to withdraw" | [ZIP 2001](https://zips.z.cash/zip-2001) |
| Nov 2024, NU6 | ZIP 1015: 12% to the lockbox, 8% to Zcash Community Grants; "No disbursement mechanism is currently defined" | [ZIP 1015](https://zips.z.cash/zip-1015) |
| 2025 | ZIP 1016: coinholder-controlled fund, quarterly votes, review period, quorum, keyholder veto, milestones | [ZIP 1016](https://zips.z.cash/zip-1016) |
| 2025 | ZIP 271: the lockbox balance (78,750 ZEC) moves to a 2-of-3 transparent multisig | [ZIP 271](https://zips.z.cash/zip-0271) |
| Sep 2025 | Forum thread: can coinholder voting enable self-dealing when privacy hides who votes | [forum](https://forum.zcashcommunity.com/t/does-coinholder-voting-enable-self-dealing/52091) |
| Oct 2025 | Voting authorities for the separate voting chain request funding; their trust model is discussed | [forum](https://forum.zcashcommunity.com/t/zcash-community-voting-authorities/52323) |
| Nov 2025 | First quarterly coinholder round; low ballot counts on some proposals, voters ask for summaries | [forum](https://forum.zcashcommunity.com/t/polling-closed-coinholder-directed-retroactive-grants-program-q4-round/53110) |

## Pain point → this project

| Pain point | What this repository does | What it does not do |
|---|---|---|
| Nothing on chain ties a payout to its vote | Proposal hash pinned on chain; a spend's memo names the proposal; spends before the deadline, over the amount or without approval are flagged ([THREAT_MODEL.md](THREAT_MODEL.md)) | The network does not block a bad spend; the flag is public evidence |
| Milestones and reports have no format | Milestones inside the pinned proposal hash; spend memos name the milestone ([GOVERNANCE_FIT.md](GOVERNANCE_FIT.md)) | Recipient reports are not yet pinned |
| Self-dealing hidden by privacy | Conflict-of-interest disclosure is part of the pinned hash | A recipient can still vote with their own donor codes |
| Voters lack time to review | A paid AI report, checked against computed facts, explains the books ([OVERPAY.md](OVERPAY.md)) | A paid brief of one proposal before the vote (`python -m tools paidreport buy <campaign> --proposal P1`), facts computed, the model only phrases them | Run live on testnet: a brief was paid and delivered (as the template text, the model having dropped a number; the retry since lifts model text from 77 % to 94 % offline) ([OVERPAY.md](OVERPAY.md)) |
| Trust in the count | Anyone recounts with the viewing key in their own wallet ([INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)) | Votes are pseudonymous, not secret |

Scale, honestly: this is one fund whose donors vote with their donations as weight. It is not chain-wide coinholder voting, it does not give ballot secrecy, and it runs on testnet.
