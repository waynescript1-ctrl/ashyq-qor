# Paid only after a sealed report

A grant paid in milestones has a weak point: the recipient's report for a milestone is a file somewhere, and a report can be edited after the money left. The optional campaign rule `milestone_needs_seal` closes that gap with our sister project Mör, which seals documents on Zcash: a milestone payout counts only if the milestone's report was sealed before the payment, and anyone can check that offline.

## How it works

1. The recipient sends the milestone report. Someone (the fund, the recipient, a committee) seals it with Mör's `batch` command (run in the Mör repository), which puts `MOR1|<Merkle root>|B<n>` in a memo of a sealer wallet and gives each document a proof file (`*.mor-proof.json`: the document's commitment, its Merkle path, the root, the seal txid and height).
2. The fund pays the milestone with a receipt that names the seal:
   `AQ1|<slug>|OUT|P<id>|M<n>|MOR1:<seal txid>:<document commitment> <note>`
   (`core.governance.seal_receipt(txid, commitment, note)` builds the receipt text; `core.memo.spend_memo(..., milestone=n)` the memo; 134 of the memo's 512 bytes).
3. The audit, under the rule, takes the proof files and the sealer's exported seal transactions and checks, with no network ([core/audit_seal.py](../core/audit_seal.py)):
   - a proof holds that commitment and its Merkle path rebuilds its root (RFC 9162, the same tree as Mör);
   - the proof names the same seal txid as the receipt;
   - that transaction's memo is `MOR1|<that root>|B<size>`;
   - the seal was mined below the payout's block;
   - no other milestone was paid earlier against the same sealed document.

   If any check fails the payout is flagged `paid_without_sealed_report` and not counted, the same way a payout after a veto is flagged `vetoed`: the line "spends backed by the vote" fails, and a line "milestone reports sealed" says which payout and why (`no_reference`, `no_proof`, `bad_path`, `other_txid`, `seal_tx_unknown`, `root_not_in_memo`, `seal_not_mined`, `sealed_after_payment`, `seal_reused`).

Without the rule nothing changes: a `MOR1:...` word is ordinary receipt text, the run-2 audit gives `PASS: 8/8 checks` and `python -m tools club ccf --lang en` gives `AUDIT PASS 24/24`, as before.

## Try it

An example export (synthetic fund rows, DEMO DATA: one proposal, two milestones) whose payouts name two documents of the real Mör batch on Zcash testnet (tx `975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080`, block 4762217, 5 Ashyq Qor documents: the quarterly report `.md` and `.csv`, the run-2 audit export, the paid AI reports and their books):

```
python -m core.audit verify --from-export tests/fixtures/sealed-milestones.export.json \
    --milestone-needs-seal sealed-test \
    --mor-proof tests/fixtures/mor-ashyq-qor-q4/proofs \
    --mor-seals tests/fixtures/mor-ashyq-qor-q4/seals.testnet.json
```

It ends with `PASS  P1 milestone reports sealed: 2 milestone payout(s), each after a verified seal` and `PASS: 9/9 checks`. The same flags work in `python -m tools quarterly`, which adds a table "Sealed milestone reports". The proof files and the seal list are copied unchanged from Mör (`tests/fixtures/mor-ashyq-qor-q4/SOURCE.txt`). The negative cases (missing reference, wrong hash, tampered proof, wrong root, another txid, seal after the payout, one seal reused for two milestones) are in [tests/test_sealed_milestones.py](../tests/test_sealed_milestones.py).

`--mor-seals` takes Mör's `mor-seals/1` list or an `ashyq-qor-export/1` file of the sealer's wallet (`python -m core.audit export` run on that wallet; only its outgoing rows count as seals).

## What it shows and what it does not

- It shows that the report with this commitment existed, unchanged, no later than the seal's block, and that the fund paid after that block. Anyone with the report file and its salt can also recompute the commitment (`mor verify FILE --proof PROOF`).
- It does not show that the report is true, complete or good enough: people still read it.
- The seal list is an export by the sealer, not read from the chain by this audit. To trust nobody, confirm the seal txid and height with `mor verify ... --ufvk-file` against your own watch-only wallet of the sealer's viewing key.
- The rule is per campaign and off by default. It is passed on the command line (`--milestone-needs-seal SLUG`) or as `tally_all(..., seal_rules={slug: MorSeals(...)})`; the app, the page and the bot do not apply it yet, and the export file does not carry it.
- The proposal's anchored milestones are not changed: the seal is named in the payout memo, because the report exists only after the work, long after the proposal text was pinned.
