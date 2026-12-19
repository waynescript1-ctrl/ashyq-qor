# The fund seals its own public outputs

A public report can be edited quietly after it was published. `python -m tools seal` closes that gap for the fund's own outputs: once per period it seals every public document of the period with our sister project Mör (one Zcash transaction for all of them), and `python -m tools seal --verify` lets anyone check, offline, that each file is still the one that was sealed.

## What is sealed

The public outputs of the current period (the live round on testnet), byte for byte:

| Document | What it is |
|---|---|
| `quarterly-4762185-4762252.md`, `.csv` | the quarterly report ([LIVE_ROUND.md](LIVE_ROUND.md)) |
| `live-round.audit.json` | the public audit export the report is computed from |
| `paid-report-books.public.json` | the public books of the paid AI reports ([OVERPAY.md](OVERPAY.md#public-books-books)) |
| `paid-report-live.reports.txt`, `paid-report-live.books.txt` | the delivered paid report texts and their books |
| `REPORT.md` | the ZCG replay report ([zcg_replay/REPORT.md](zcg_replay/REPORT.md)) |

`--doc FILE` (repeat) seals another list. All of these documents are public, so the batch manifest with its per-file salts is published too.

## How it works

```
python -m tools seal --period 2026-Q4 --rpc http://127.0.0.1:18292/ --env-file infra/.env \
    --ufvk-file ../mor/proof/sealer.ufvk.txt --wait 1500
python -m tools seal --verify
```

1. The documents are copied into `docs/seals/<period>/documents/` (`.gitattributes` there keeps every byte).
2. Mör seals them as one batch: `mor batch documents --salt --proofs proofs` sends one shielded self-send with the memo `MOR1|<Merkle root>|B<n>` from Mör's dedicated sealer wallet and writes one proof per file. Mör is called as a library when `import mor` works, otherwise as a subprocess, Mör's own command line run from its repository: `--mor DIR`, `MOR_REPO`, or a folder `mor` next to this repository. If Mör is not found the command stops with an error and writes nothing; it never makes up a seal.
3. Once the seal is mined, `mor proofs --ufvk-file` records its txid and block in every proof and `mor export` writes the sealer's seal list (`seals.json`). Not mined within `--wait` seconds: run `python -m tools seal --anchor --period P ...` later.
4. `manifest.json` (`ashyq-qor-seals/1`) lists every file: `file`, `source` (its path in this repository), `sha256`, `commitment`, `leaf` of `leaves`, `root`, `txid`, `block`, and its `proof`.

`--verify` needs no network and no Mör. For each file it checks the sha256 against the manifest, recomputes the salted commitment, rebuilds the root from the proof's Merkle path (RFC 9162, [core/audit_seal.py](../core/audit_seal.py), the same code as [SEALED_MILESTONES.md](SEALED_MILESTONES.md)), and compares leaf, root and txid; then it checks that the seal list holds that txid, mined at that block, with the memo `MOR1|<root>|B<n>`. A changed file fails with its name: `FAIL  documents/quarterly-4762185-4762252.md: changed since it was sealed`. `--dry-run` computes the root and proofs and sends nothing; such a period never passes `--verify`.

## The sealed periods

| Period | Files | Root | Transaction | Block |
|---|---|---|---|---|
| [2026-Q4](seals/2026-Q4/manifest.json) | 7 | `48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662` | `85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d` | 4762782 (15:10:11 UTC, 19 Dec 2026) |

Zcash testnet, sealed by Mör's dedicated sealer wallet (not a fund or donor wallet; its public viewing key is Mör's `proof/sealer.ufvk.txt`). Each file can also be checked with Mör alone: `mor verify FILE --proof PROOF`, the file from `documents/` and its proof from `proofs/`.

## Payouts cite the last seal

A seal nobody depends on can be skipped. The optional campaign rule `payout_needs_period_seal` ties the fund's money to it: once a reporting period has ended, the fund cannot pay (without a flag) until that period's public outputs are sealed, and every payout says which seal it stands on.

- **Periods.** The fund declares them per campaign, with the block heights its quarterly report covers (`python -m tools quarterly --from H --to H`, which writes `quarterly-<from>-<to>.md`): `"payout_needs_period_seal": {"periods": [{"period": "2026-Q4", "from": 4762185, "to": 4762252}]}` in the fund file, or `--period 2026-Q4:4762185:4762252`. The label is the folder under `docs/seals/`. Periods are declared, not read from the seals, so a period that was never sealed still ends.
- **The memo.** Every spend of the campaign mined above a period's `to` ends its receipt with the seal of the last ended period, `SEAL:<seal txid>:<manifest root>` in lower-case hex, for example `AQ1|slug|OUT|P3|M1|invoice 7 SEAL:85baacf9...f89d:48a672f3...c662` (`core.memo.spend_memo(..., period_seal=(txid, root))`; grammar and vectors in [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md)). The word costs 135 of the memo's 512 bytes; when a receipt is cut to fit, the word is kept.
- **The check** (offline, `core.audit_seal.PeriodSeals`, the same file checks as `--verify`): the txid and root are those of the period's `manifest.json`; every file of the manifest matches its bytes and its Mör proof rebuilds the root, and `quarterly-<from>-<to>.md` is among them; the manifest's seal list holds the txid with the memo `MOR1|<root>|B<n>`, mined at the manifest's block, after the period ended; the seal was mined below the payout; and every earlier period is sealed the same way. A spend before the first period ends needs nothing.
- **Failing it** flags the payout `paid_without_period_seal`, with the reason: `no_reference`, `sealed_after_payment` (paid before the seal was mined), `other_period`, `wrong_seal`, `root_mismatch`, `file_changed` (a forged manifest or an edited file), `report_not_sealed`, `root_not_in_memo`, `seal_tx_unknown`, `no_manifest`, `earlier_period_unsealed`. A payout under a proposal is then not counted; every spend of the campaign, with or without a proposal, is listed on the audit line `<slug>: payouts cite the last period seal`.

```
python -m core.audit verify --from-export E.json --payout-needs-period-seal SLUG \
    --period 2026-Q4:4762185:4762252 [--seals-dir docs/seals]
```

Off by default: no campaign of this repository declares it yet, so every existing audit gives the same lines. Tests: [tests/test_period_seal.py](../tests/test_period_seal.py), the positive case on the real 2026-Q4 seal above; the attacks (no reference, seal mined after the payout, another period's seal, wrong root, a manifest with a changed file hash, an edited report, a period never sealed) on copies.

## What it shows and what it does not

- It shows that these exact files were committed under this root, and that the root sits in the sealer's exported seal list at that block, so they existed unchanged no later than that block.
- It does not show that the documents are true or complete: people still read them.
- The seal list is an export by the sealer. To trust nobody, confirm the txid and block with `mor verify FILE --proof PROOF --ufvk-file KEY --chain zecd` against your own watch-only wallet of the sealer's viewing key.
- A file edited after the seal fails, and so does a seal that was never sent. A later correction is a new period, not a change to a sealed one: the command refuses to seal a period twice.
