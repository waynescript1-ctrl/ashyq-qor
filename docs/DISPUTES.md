# Disputes after a payout, resolved with a sealed reasoning

An appeal that keeps the original decision: donors can object to a payment after it is made, the next payment of that grant waits, and the committee closes the dispute with a written reasoning whose hash is sealed on chain. The approval, the votes and the payout that was disputed are never rewritten; the dispute and its resolution are added next to them.

Code: [core/disputes.py](../core/disputes.py) (the rule itself: `DisputeRule` in [core/governance.py](../core/governance.py); memos: `dispute_memo`, `resolve_memo`, `parse_dispute_memo` in [core/memo.py](../core/memo.py)). Tests: [tests/test_disputes.py](../tests/test_disputes.py). Memo grammar and test vectors: [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) (`memo-dispute*`).

Off by default. Without the rule nothing changes: the run-2 audit gives `PASS: 8/8 checks`, `python -m tools club ccf --lang en` gives `AUDIT PASS 24/24`, and exports without the rule keep their bytes. Dispute memos sent to a campaign without the rule are `foreign` rows: no weight, no vote.

## The rule

```json
{"slug": "grants-q1", "dispute_window": {"blocks": 720, "committee": ["05VA0QHP", "QKY61CPF"], "threshold_bps": 1000}}
```

- `blocks`: how long after a payout it can be disputed (720 blocks is about 15 hours at 75 seconds a block).
- `committee`: the codes whose resolutions count, each with its own vote-key chain ([core/votekey.py](../core/votekey.py)).
- `threshold_bps` and/or `threshold_zat`: the disputing weight that marks a payout `disputed`, as a share of the weight that could dispute it, or in zatoshi, or both (the larger wins).

## 1. A donor disputes

A payout is a spend under a proposal that the tally counted (`AQ1|slug|OUT|P<id>|...`, no flag), mined at height h. Within h+1 .. h+`blocks`, a donor of the campaign sends to the fund:

```
AQ1|grants-q1|DISPUTE|P3|05VA0QHP|not_delivered|2.DHC64W3JGR7VMFZA
```

The reason is one word: `not_delivered`, `poor_quality`, `over_paid`, `wrong_recipient`, `false_report`, `conflict` or `other` (the long text goes elsewhere). The last field is a key of the donor's chain, exactly as in a vote, so only the owner of the code can dispute with its weight, and the key rules are the vote's: votes, delegations, disputes and resolutions of one code share one chain, the level must rise, and a copy in the same block cancels.

- **Weight**: the code's confirmed donations to the campaign mined at or below h (donating after the payout gives no dispute weight), capped by the campaign's `vote_rule.weight_cap_zat` if there is one.
- **One per donor per payout**: the first counted dispute of a code counts; a second one is `duplicate`.
- A dispute belongs to the proposal's latest payout whose window holds its block. Outside every window it is `late` (or `no_payout` before the first payout).

## 2. Disputed: the next payment is held

When the counted weight reaches the threshold (of the campaign's capped donated weight at h), the payout is `disputed` from that block, and the proposal gets the flag `disputed`. Any later payout of the same proposal (the next milestone, or anything else under it) mined in a later block, while the dispute is open, is `paid_during_dispute`: not counted in `spent_zat`, and the audit fails. Order inside one block is not visible with a viewing key, so an event counts only for payments in later blocks.

## 3. The committee resolves, with a sealed reasoning

The committee writes its reasoning, seals the document with Mör (the same seals as [SEALED_MILESTONES.md](SEALED_MILESTONES.md)), and one member sends:

```
AQ1|grants-q1|RESOLVE|P3|QKY61CPF|uphold|MOR1:<seal txid>:<sha256 of the reasoning>|3.FYR0W4W7TF23B8NG
```

It closes the proposal's earliest open dispute if:

- the code is on the committee (anyone else: `not_committee`, ignored), its key passes, and it is not in the proposal's `conflicted_codes` or `recipient_codes` (else `conflicted`, flagged);
- it is mined after the block where the payout became disputed (else `no_open_dispute`, ignored);
- the seal checks, offline, like a milestone seal: the Mör proof rebuilds the root from the reasoning's commitment, that root is in the seal transaction's memo, and the seal was mined below the resolution (else `unsealed`, flagged; `none` in the seal field is always `unsealed`).

`uphold`: the payout stands and the hold lifts for payments in later blocks. `reverse`: the donors were right; the proposal's later payouts stay held (`paid_after_reverse`), so the remaining money can only move under a new proposal and a new vote.

## The audit and the report

`python -m core.audit verify` (fund file `dispute_window`, or the export's `dispute_rules`; the seals from `--mor-proof DIR --mor-seals FILE`) and `python -m tools quarterly` add two lines per proposal of the campaign:

- **payouts held while disputed**: fails when a payment was made during an open dispute or after a reverse. Its detail lists each disputed payout (block, donors, weight against the threshold) and says `WARNING open, no sealed resolution yet` while the committee has not resolved it.
- **dispute resolutions sealed**: fails for an `unsealed` or `conflicted` resolution. Memos anyone can send never fail it (`not_committee`, `no_open_dispute`, `bad_key`, `stale_key`, `pending`); they are counted as ignored.

The quarterly report has a section "Disputes" (payout, when it became disputed, donors, weight, status, resolution block, seal) and CSV rows `dispute`. A donor sees their own disputes and what each did with `python -m tools myvote CODE --from-export snap.json` (`counted`, `duplicate`, `late`, ...; `no_rule` where the campaign has no `dispute_window`).

```bash
python -m core.audit verify --from-export snap.json --mor-proof proofs/ --mor-seals seals.json
python -m tools quarterly --from-export snap.json --mor-proof proofs/ --mor-seals seals.json
```

## What it does not do

- It does not stop a payment. One spending key signs; a payment during a hold is flagged and not counted, not refused (as for a veto). Binding custody is the FROST plan ([FUTURE_FROST.md](FUTURE_FROST.md)).
- It does not force the committee to act. An open dispute stays open, and visible, in every audit until someone resolves it ([THREAT_MODEL.md](THREAT_MODEL.md), G17).
- The seal proves that the reasoning existed unchanged before the resolution, not that it is fair.
- Donors holding the threshold can hold a payment in bad faith; the committee's sealed `uphold` is the answer (G16).
- Not in the app, the page or the bot yet: the rule is read by the audit and the quarterly report.
