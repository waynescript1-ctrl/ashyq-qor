# Quarterly transparency report, blocks 0 to 4761185

Source: export live-run-2.audit.json (testnet).

Every number here is recomputed from chain rows a viewing key shows (`python -m tools quarterly`). ZIP 1014 asks for a report every quarter; the same command over the same rows gives the same file.

## Incoming

| Campaign | Donations | ZEC | Votes | ZEC |
|---|---|---|---|---|
| baspana-almaty | 2 | 0.05000000 | 2 | 0.00020000 |

## Decisions

| Proposal | Title | Deadline | Status | Yes | No | Abstain | Quorum | Veto |
|---|---|---|---|---|---|---|---|---|
| P1 | 120 kg of dry food from the supplier | 4761171 | approved | 0.03000000 | 0.02000000 | 0.00000000 | 0.00000000 |  |

## Payouts

| Block | Proposal | Milestone | ZEC | What | Flag |
|---|---|---|---|---|---|
| 4760906 | P1 |  | 0.00010000 | anchor |  |
| 4761184 | P1 |  | 0.03010000 | grant |  |

## Flags

- none

## Closing balance (whole fund)

Raised 0.05020000 ZEC, spent 0.03020000 ZEC, balance 0.02000000 ZEC at block 4761185.

## Audit

- PASS rows are unique (txid, direction): 6 rows
- PASS fund raised = campaigns + unassigned: 5020000 = 5020000 zat
- PASS balance = raised - spent: 5020000 - 3020000 = 2000000 zat
- PASS incoming pools are counted, none dropped: ironwood 5020000 zat
- PASS P1 tally = sum of counted votes: yes 3000000 no 2000000 abstain 0 zat
- PASS P1 one counted vote per donor code: 2 counted
- PASS P1 spends backed by the vote: none flagged
- PASS P1 text pinned on chain: anchor at 4760906

AUDIT PASS 8/8
