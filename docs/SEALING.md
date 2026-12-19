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
2. Mör seals them as one batch: `mor batch documents --salt --proofs proofs` sends one shielded self-send with the memo `MOR1|<Merkle root>|B<n>` from Mör's dedicated sealer wallet and writes one proof per file. Mör is called as a library when `import mor` works, otherwise as `python -m mor` from its repository: `--mor DIR`, `MOR_REPO`, or a folder `mor` next to this repository. If Mör is not found the command stops with an error and writes nothing; it never makes up a seal.
3. Once the seal is mined, `mor proofs --ufvk-file` records its txid and block in every proof and `mor export` writes the sealer's seal list (`seals.json`). Not mined within `--wait` seconds: run `python -m tools seal --anchor --period P ...` later.
4. `manifest.json` (`ashyq-qor-seals/1`) lists every file: `file`, `source` (its path in this repository), `sha256`, `commitment`, `leaf` of `leaves`, `root`, `txid`, `block`, and its `proof`.

`--verify` needs no network and no Mör. For each file it checks the sha256 against the manifest, recomputes the salted commitment, rebuilds the root from the proof's Merkle path (RFC 9162, [core/audit_seal.py](../core/audit_seal.py), the same code as [SEALED_MILESTONES.md](SEALED_MILESTONES.md)), and compares leaf, root and txid; then it checks that the seal list holds that txid, mined at that block, with the memo `MOR1|<root>|B<n>`. A changed file fails with its name: `FAIL  documents/quarterly-4762185-4762252.md: changed since it was sealed`. `--dry-run` computes the root and proofs and sends nothing; such a period never passes `--verify`.

## The sealed periods

| Period | Files | Root | Transaction | Block |
|---|---|---|---|---|
| [2026-Q4](seals/2026-Q4/manifest.json) | 7 | `48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662` | `85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d` | 4762782 (15:10:11 UTC, 19 Dec 2026) |

Zcash testnet, sealed by Mör's dedicated sealer wallet (not a fund or donor wallet; its public viewing key is Mör's `proof/sealer.ufvk.txt`). Each file can also be checked with Mör alone: `python -m mor verify docs/seals/2026-Q4/documents/REPORT.md --proof docs/seals/2026-Q4/proofs/REPORT.md.mor-proof.json`.

## What it shows and what it does not

- It shows that these exact files were committed under this root, and that the root sits in the sealer's exported seal list at that block, so they existed unchanged no later than that block.
- It does not show that the documents are true or complete: people still read them.
- The seal list is an export by the sealer. To trust nobody, confirm the txid and block with `mor verify FILE --proof PROOF --ufvk-file KEY --chain zecd` against your own watch-only wallet of the sealer's viewing key.
- A file edited after the seal fails, and so does a seal that was never sent. A later correction is a new period, not a change to a sealed one: the command refuses to seal a period twice.
