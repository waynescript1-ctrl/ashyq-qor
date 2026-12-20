# The path of one donation, checked offline

    python -m tools path                 # one line per step: PASS, FAIL, SKIP or separate submission
    python -m tools path --json          # the same, machine-readable
    python -m tools path --lang kk       # titles in kk / ru / en (evidence lines stay in English)
    python -m tools path --live docs/runs/path-live.json   # the live path: a donation paid by scanning the link (PATH_LIVE.md)

One command follows one real testnet donation through the five tools of [FUTURE.md](FUTURE.md) and
[ACCOUNTABLE_PRIVACY.md](ACCOUNTABLE_PRIVACY.md). It reads only records committed to this repository, opens
no network connection and needs no wallet. The exit code is 1 if any step FAILs. A step that cannot be
checked here is SKIP or "separate submission", never PASS.

The donation: donor C gave 0.01 TAZ to `auyl-mektep` in txid `252ad922cffba4b9a71d9716abb3e26c4815c9b6f7cf9bfa821afb37a2805cc4`,
block 4762190, memo `AQ1|auyl-mektep|77S25X98|round Q4: school books` (step 1 of [LIVE_ROUND.md](LIVE_ROUND.md)).

## The steps

| # | Step | Records | What it proves | What it does not prove |
|---|---|---|---|---|
| 1 | link | `docs/runs/live-run-2.wallet-export.json`, `docs/runs/live-round.audit.json` | The fund's ZIP-321 link for this donation (a receive address of the fund2 watch-only wallet, 0.01, the donation's memo) is valid by zip321-kit with `--network test`, and asks for exactly the amount and memo the donation's chain row carries | That donor C scanned this link: the live round paid from `live.py donate`, and the export of the round does not record which fund2 address received it, so the address is one the same wallet lists in run 2 |
| 2 | wallet | none here | Nothing in this repository. Separate submission `waynescript1-ctrl/unstoppable-kazakhstan`: Unstoppable Wallet with a Kazakh interface, tenge prices and a ZIP-321 payment request with an AQ1 memo | That the donation was paid from that wallet (it was paid from our zecd donor wallet) |
| 3 | name | none here | Nothing in this repository. Separate submission `waynescript1-ctrl/zingo-zns-profile`: Zingo shows a Zcash name's Zcash.me profile before paying (unit-tested, not run on a device) | That the fund has a Zcash name, or that this payment went through a name |
| 4 | fund | `docs/runs/live-round.audit.json`, `docs/runs/paid-report-live.reports.txt` | The export's rows match its `rows_sha256`; the donation is a row the fund's viewing key shows; C's vote on P2 (txid `d39ca6eb…`, block 4762202) is counted with weight 0.01, while D's vote inside the review window (block 4762195) is shown and not counted; the payout `f2c258be…` (block 4762234) is unflagged and after the deadline plus 10 blocks of finality; the quarterly report of blocks 4762185..4762252 ends `AUDIT PASS 14/14`; a paid AI report on the same campaign was bought in txid `d545601f…` and delivered | That the export is complete: it holds what the watch-only wallet showed at block 4762252; to check that against the chain, rerun with the fund's key ([INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)). The paid report (block 4761691) was bought before this donation, so it describes the campaign at 0 ZEC. The zip1016 numbers (quorum 0.005, review to 4762197) come from LIVE_ROUND.md, not from the chain |
| 5 | seal | `docs/path/mor/`, `docs/path/sealed/`, `docs/runs/` | Five public documents of the fund (the run-2 audit export, its quarterly report as md and csv, the paid report records and books, which hold report `4YE739S9HN` of step 4) are byte for byte the leaves of the Mör batch whose memo `MOR1\|a18fde35…\|B5` the proofs place in txid [`975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080`](https://testnet.cipherscan.app/tx/975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080), block 4762217. Each proof is recomputed by an RFC 9162 implementation in `tools/path.py`, and also by Mör's own `mor verify` (run as a Python module) when the Mör repository is next to this one | That the transaction carries that memo on chain: offline, the tx and height are what the proofs and the sealer's seal list say. To confirm on chain: `mor verify FILE --proof P --ufvk-file KEY --chain zecd` in the Mör repository with a synced watch-only wallet. A seal proves that a file existed unchanged at a time, not that its numbers are true. The live round's own report (step 4) is not in this batch: it was made after the seal |

## Where the sister tools come from

- **zip321-kit** (step 1): the installed library if `import zip321` works
  (`python -m pip install -e ../zip321-kit`), else its CLI `zip321 lint --json --network test` (run as a Python module) from a
  `zip321-kit` folder next to this checkout or one of its parents, or from `$ZIP321_KIT_DIR`. Neither: step 1 is
  SKIP with the reason, even though this repository's own parser agrees (that is not an independent check).
- **Mör** (step 5): its CLI `mor verify FILE --proof P` (offline mode, run as a Python module) from a `mor` folder found the same way,
  or `$MOR_DIR`. Without it the step still runs on the RFC 9162 code in `tools/path.py` and says so.
- Nothing is copied from either repository except Mör's public proof files and two sealed reports
  ([path/SOURCE.md](path/SOURCE.md)).

## Line endings

`paid-report-live.books.txt` and `paid-report-live.reports.txt` are stored with LF in git; a Windows checkout
with `core.autocrlf` turns them into CRLF. The seal step compares the bytes git stores and says
"(LF, as git stores it)" when it had to. The copies in `docs/path/` are kept exact by `docs/path/.gitattributes`.

## Tests

`tests/test_path.py`: each step on the committed records; a tampered export (rows changed after export, the
counted vote removed, the payout moved before finality), a missing delivery record, a changed document and a
changed proof all FAIL; a missing zip321-kit gives SKIP, not PASS; the RFC 9162 path code against a plain
tree for sizes 1 to 11; `--json`, `--lang` and the exit code.
