# Vote attack lab

```bash
python -m tools vote-attacks          # CAUGHT / MISSED per attack, PASS / FAIL per honest case; exit 1 if anything is missed
python -m tools vote-attacks --json
```

Each attack is built against the code that really counts votes, not a model of it:

- **pseudonymous votes** (`AQ1|slug|VOTE|P<id>|<code>|<choice>|<level>.<key>`): the attack writes rows to a demo fund's MockChain (the same world as `python -m tools redteam`), the fund syncs them, and the result is read from `core.governance.tally_all` and the independent `core.audit.audit`;
- **anonymous ballots** (`AQ1|slug|AVOTE|R<id>|P<pid>|<choice>|<token>|<sig>`, [ANON_VOTE.md](ANON_VOTE.md)): a club of ten members, two rounds (round 1 with proposals P10 and P11, round 2 with P12), tokens blind-signed with a 2048-bit RSABSSA key (RFC 9474) made for the run, counted by `core.anonvote.tally`;
- **published tallies**: a copy of the committed page data (`docs/club/live.json`, `docs/club/anon.json`) is changed in memory and recounted by `tools/retally.py`, which imports nothing from the project. Nothing on disk is written.

An attack is CAUGHT only when the named check fired **and** the result did not move. Last run: [runs/vote-attacks-2026-12-20.txt](runs/vote-attacks-2026-12-20.txt), 23 of 23 attacks caught, 5 of 5 honest cases pass. Tests: `tests/test_vote_attacks.py`.

## Attacks

| # | Attack | Mode | Check that catches it | Result |
|---|---|---|---|---|
| 1 | Ballot stuffing: a code that never donated votes yes | pseudonymous | `core.governance._vote_rows`: not a confirmed donor | `no_weight`, tally +0 |
| 2 | Double vote: one donor votes yes twice with the next key level | pseudonymous | `tally_all`: one vote per code and proposal, the later replaces | first `replaced`, weight counted once |
| 3 | Vote heavier than the donation: donate 0.1 ZEC, attach 10 ZEC to the vote memo | pseudonymous | `core.governance.weights`: weight is confirmed donation memos only | counted with 0.1 ZEC |
| 4 | Vote after the deadline block | pseudonymous | `tally_all`: mined above `deadline_height` | `late` |
| 5 | Reused vote key: copy a donor's revealed key from the chain, flip the choice | pseudonymous | `_vote_rows`: level not above the code's highest revealed level | `stale_key` |
| 6 | Vote memo on a transparent receive | pseudonymous | `_vote_txs` and `weights`: a transparent-only row carries no vote and no weight | not a vote (**fixed here**) |
| 7 | Treasurer spends under a proposal donors rejected | pseudonymous | `core.audit`: "P3 spends backed by the vote" | audit FAIL, flag `not_approved` |
| 8 | Proposal text changed after the vote (amount x10) | pseudonymous | `core.audit`: "P1 text pinned on chain" (anchor sha256 vs text) | audit FAIL |
| 9 | A non-member asks for a voting token | anonymous | `core.anonvote.issue`: no dues before issuance closed | refused `no_dues` |
| 10 | Double vote: one token twice on one proposal | anonymous | `tally`: nullifier counted in an earlier block | `double_vote` |
| 11 | More tokens than dues allow (member asks again; issuer pads the log) | anonymous | `issue`: `already_issued`; `check_issued`: tokens above dues | refused; log flagged |
| 12 | Replay from another proposal: a counted P10 ballot's token cast on P11 of the same round | anonymous | `tally`: token already on chain in an earlier block of the round | `token_reused` (**fixed here**) |
| 13 | Replay to a proposal of another round (P10 ballot renumbered P12) | anonymous | `tally`: proposal not in the ballot's round | `wrong_proposal` |
| 14 | Replay from another round: a round-1 token as a round-2 ballot, same key | anonymous | RSASSA-PSS over `AQ1-anon-token\|slug\|R2\|token` | `bad_signature` |
| 15 | Forged blind signature: own RSA key, random signature bytes | anonymous | RSASSA-PSS under the round's pinned key | `bad_signature` x2 |
| 16 | Ballot after the deadline block | anonymous | `tally`: block > `deadline_height` | `late` |
| 17 | Ballot while tokens are still issued (links ballot to issuance by time) | anonymous | `tally`: block <= `votes_from` | `too_early` |
| 18 | Reused nullifier: a copied token in the owner's block, other choice | anonymous | `tally`: same nullifier, two choices, one block | `conflict`, neither counts |
| 19 | Ballot memo on a transparent receive | anonymous | `tally`: a transparent-only row carries no ballot | not a ballot (**fixed here**) |
| 20 | Proposal text edited to drop the round's key and window | anonymous | `tally(anchors, digests)`: pin vs text, key and window in the text | `not_anchored` |
| 21 | Issuer votes tokens it signed off the log, with full turnout | anonymous | `tally`: counted ballots > logged tokens | `more_ballots_than_tokens`, approval `flagged` |
| 22 | Tampered published tally: club yes weight +1 zat | published tally | `compare` in `tools/retally.py` | FAIL `P7 yes_zat` |
| 23 | Tampered published tally: anonymous round one more yes | published tally | `anon_compare` in `tools/retally.py` | FAIL `P10 yes` |

## Honest cases

| # | Case | Must |
|---|---|---|
| H1 | A donor gives 2 ZEC and votes yes | counted with 2 ZEC; app numbers = audit numbers |
| H2 | The demo's approved, paid P1 | "spends backed by the vote" and "text pinned on chain" PASS |
| H3 | Nine members vote once each in the window | 9 counted, no flags |
| H4 | A member votes on both proposals of a round in one block | both counted |
| H5 | The committed club and anonymous pages | separate recount PASS on every line |

## What the lab found, and the fixes

Two attacks were **not** caught by the code before this lab. Both are fixed, with tests in `tests/test_vote_attacks.py`:

1. **A token copied to another proposal of its round.** The token signature covers the round, not the proposal, and the nullifier is per proposal, so one token votes once on each proposal of a round. Once its first ballot is on chain the token is public, and anyone reading the fund's rows could cast it on a proposal its owner had not voted on yet; that ballot counted. Now, in `core.anonvote.tally` (and the same rule in `tools/retally.py`), a token's ballot on another proposal counts only in the block of its first counted ballot; later it is `token_reused`. A member votes on all proposals of a round in one block. The live rounds had one proposal each, so no live result changes (`python -m tools retally anon`: PASS 21/21).
2. **A vote memo on a transparent receive.** A transparent output has no memo field on chain, so such a row can only come from a broken or hostile source. It counted as a vote and gave weight. Now `core.governance` (votes, weights), `core.anonvote` (ballots, dues) and `tools/retally.py` skip rows whose pool is only `transparent` (`core.models.pool_is_transparent`). A row paid to several pools (`orchard+transparent`) still counts: the memo came from the shielded output.

## Limits that stay

- **Same-block race on a token.** Rule 1 closes the copy after the owner's block. A viewing-key holder who sees the owner's ballot in the mempool can still send a copy that lands in the same block; on the same proposal with another choice that is a `conflict` (neither counts), on another proposal it counts. Per-proposal tokens would close it; not built.
- **Issuer stuffing below full turnout.** Attack 21 is caught only when counted ballots exceed logged tokens ([ANON_VOTE.md](ANON_VOTE.md#what-is-not-solved)).
- **Anonymous results and payouts.** The spend audit reads the pseudonymous tally only (attack 7 is pseudonymous).
- The attacks and the checks are written by the authors: this is self-review.
