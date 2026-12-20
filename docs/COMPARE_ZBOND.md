# Ashyq Qor's grant escrow and ZBOND, side by side

[ZBOND](https://github.com/c00lca75/zbond) (MIT / Apache-2.0) is escrow for deals between two strangers paid in ZEC.
Our [grant escrow](ESCROW.md) takes its idea, a 2-of-3 FROST safe with an arbiter drawn from a future block
hash, for a fund's milestone payouts. This compares them from ZBOND's README (20 Dec 2026) and our own code. We did
not run ZBOND.

| | ZBOND | Ashyq Qor grant escrow |
|---|---|---|
| **Who uses it** | two strangers, buyer and seller, in a live web app (zbond.cc, testnet) with accounts, passkeys and a desktop build. **Stronger than ours.** | a fund and a grantee; command line only (`python -m tools frost escrow`), no app |
| **Chat between the parties** | post-quantum encrypted chat (ML-KEM-1024 + X25519, signed envelopes). **Stronger than ours.** | none; terms and dispute are memos on chain |
| **Two-person UX** | buyer and seller each build and check the safe and the payout in their own app. **Stronger than ours.** | one operator ran all three seats on one machine |
| **Safe** | FROST (RedPallas) 2-of-3, shielded | the same idea: FROST RedPallas 2-of-3 from a DKG, `tools/frost_spend` |
| **Arbiter seat before a dispute** | sealed to the forum chain's validators; released only after the draw. **Stronger than ours.** | the share exists on the operator's machine from the DKG on |
| **Arbiter draw** | future Zcash block hash, from staked arbiters on its forum chain | future block hash, fixed in a dispute memo mined before it, from the fund's reviewer committee (`core.draw`, same rule as [REVIEW_DRAW.md](REVIEW_DRAW.md)) |
| **Stake, fee, appeal** | arbiter stake (P2SH + CLTV), fee, appeal by secret vote | none |
| **On chain** | five deals end to end on testnet | one escrow: funding, a release by fund + grantee, a dispute payout by the drawn arbiter + fund ([ESCROW.md](ESCROW.md)) |
| **Public check** | a Rust tool shows a payout is fully shielded | `escrow check` re-verifies each payout's FROST signature from the mined bytes, the signer seats, the draw and its timing, offline |
| **Fits into** | a marketplace between people | a fund whose donors vote on milestones; the audit and reviewer draw of the rest of Ashyq Qor |

What we add: an escrow tied to a fund's milestones and reviewers, with public receipts anyone re-checks. What ZBOND
has that we do not: an app two strangers can use today, private chat, the sealed arbiter seat, stakes and appeals.
