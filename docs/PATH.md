# The path of one donation, checked offline

    python -m tools path --full          # one donor, five projects, every step a testnet tx or a named check (below)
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

## The full path: one donor, five projects (20 Dec 2026)

    python -m tools path --full                                        # PASS / FAIL / NOT CHECKED per step, exit 1 on a FAIL
    python -m tools path --full --lang ru                              # the same; НЕ ПРОВЕРЕНО for what is not checked
    python -m tools path --full --check-log docs/runs/full-path-2026-12-20.txt   # the saved run against a fresh one

One donor (code `DGDVP62M`) went from a payment link to a sealed spend report in one sitting on Zcash testnet.
Every step that moved money or wrote a memo is a testnet transaction; the command checks each one on its own,
offline, from the files the record [runs/full-path-2026-12-20.json](runs/full-path-2026-12-20.json) names.
Saved output: [runs/full-path-2026-12-20.txt](runs/full-path-2026-12-20.txt). Every command and its output in
order: [runs/full-path-2026-12-20.audit.txt](runs/full-path-2026-12-20.audit.txt).

```mermaid
flowchart LR
    D([one donor<br/>code DGDVP62M]) --> L[zip321-kit<br/>guard: ALLOW the link]
    L -->|0.0005 TAZ, memo AQ1| F[Ashyq Qor<br/>donation 0bc3cfdc…]
    F --> V[Ashyq Qor<br/>P41 anchored 9a9bc898…<br/>vote yes c35d1f5d…]
    V -->|final after deadline + 10 blocks| P[Ashyq Qor + FROST 2 of 3<br/>payout c7ba0744…]
    P --> S[Mör<br/>seal a3f14616…<br/>of the spend record]
    P --> R[Overpay<br/>report for donors]
    D -.-> U[Unstoppable Wallet KZ<br/>ZIP-321 cashier]
    D -.-> Z[Zingo x ZNS<br/>the fund's name]
```

| # | Step | Project | Txid | Check | What it proves | What it does not |
|---|---|---|---|---|---|---|
| 1 | link | zip321-kit | none (a link) | PASS with zip321-kit next to this repository, else NOT CHECKED | Before paying, `infra/live.py donate --guard` ran zip321-kit's guard command (zip321 guard) on the fund's link under the donor's policy ([runs/full-path/donor-policy.json](runs/full-path/donor-policy.json): one allowlisted payee, at most 0.001 TAZ) and paid only on ALLOW; the verdict is saved. The check re-runs the guard and compares the link with the donation's chain row | That a person scanned it: the link was paid by `infra/live.py` from the shared donor wallet |
| 2 | donation | Ashyq Qor | [`0bc3cfdc…`](https://testnet.cipherscan.app/tx/0bc3cfdcfbf19ff1c8f231c36b010aa3a69a21c71e839ab46499da1da4cedd5b), block 4765133 | PASS | 50000 zat to `bir-jol` with memo `AQ1\|bir-jol\|DGDVP62M\|full path: one donor` is a row the fund's viewing key shows ([runs/full-path.export.json](runs/full-path.export.json), 139 rows at block 4765162, rows sha256 checked) | That the export is complete: rerun with the fund's key ([INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)) |
| 3 | vote | Ashyq Qor | anchor [`9a9bc898…`](https://testnet.cipherscan.app/tx/9a9bc898e9cce3d12840e3845acfbc8e0ee791871f84c985ae2e09f3aa07db16), vote [`c35d1f5d…`](https://testnet.cipherscan.app/tx/c35d1f5d840188f95ef79061888cddf733e0ca2201b6d1844b61735e814e715f), block 4765136 | PASS | P41 "Books for the school library" (0.0008 TAZ) was anchored before the vote; the donor's vote is counted with the weight of the donation; P41 approved, final from block 4765154 | Many voters: this round has one. The vote's fee was paid from another test wallet (the retired run-1 fund wallet); a vote counts by its key, not by the wallet that pays for it |
| 4 | payout | Ashyq Qor + FROST 2 of 3 | [`c7ba0744…`](https://testnet.cipherscan.app/tx/c7ba0744048d684483cb2d23066e6fa74bab0b5a326dccda74560d51f5397f4d), block 4765159 | PASS | 30000 zat paid after finality, memo naming `FROST:16c9993f151c9e8f`; that authorization is a RedPallas signature by treasurers 2 and 3 of 3, valid under the group key the fund file publishes, over exactly P41, this amount, this recipient and the decision digest | That the chain enforces FROST: the Orchard spend is signed by the fund's one wallet key ([FROST.md](FROST.md)). The recipient address is a test wallet standing in for the shop |
| 5 | seal | Mör | [`a3f14616…`](https://testnet.cipherscan.app/tx/a3f146160f7f26bdddcce2b97b91dddb087b49d298d50e42f796e15a9b3f66fb), block 4765291 | PASS | The spend record of the payout ([runs/full-path/mor/spends/payout-P41.txt.spend.json](runs/full-path/mor/spends/payout-P41.txt.spend.json): grant `ashyq-qor/bir-jol`, line P41, 0.0003, payout txid `c7ba0744…`, sha256 of the payout report) was sealed by Mör's sealer wallet 132 blocks after the payout. The check recomputes sha256(salt ‖ record) from the receipt ([…mor.json](runs/full-path/mor/spends/payout-P41.txt.spend.json.mor.json), salt published on purpose) = `e9b3c847…b46e`, the digest of memo `MOR1\|e9b3c847…\|S`; finds that memo in tx `a3f14616…` at block 4765291 in the seal list exported with the sealer's viewing key ([runs/full-path/mor/spend-seals.testnet.json](runs/full-path/mor/spend-seals.testnet.json)); checks that block is after the payout's and that a public explorer listed the tx in that block (Mör's `check-explorer`, [transcript](runs/full-path/mor/seal-run-2026-12-20.txt)); and, with the Mör repository next to this one, recomputes the same with Mör's own `commit_file` and `find` | That the invoice is genuine (on testnet the shop is a test wallet). Offline, the memo text comes from the sealer's seal list, not from the chain: the explorer shows the tx and block, the memo is encrypted; to read it, `mor verify --ufvk-file` with a synced wallet. Mör's stricter `grant-check` says MISMATCH for one reason: the record names the payment tx without a zreceipt disclosure; the payment is checked in step 4 from the fund's export |
| 6 | report | Overpay | none | FAIL | A donor report through Overpay AI Inference was ordered: all five models answered `upstream_unavailable`, 0 cents charged ([runs/full-path/overpay-status.json](runs/full-path/overpay-status.json)). Nothing was put in its place | — |
| 7 | cashier | Unstoppable Wallet KZ | none | NOT CHECKED | Named only: the Kazakhstan edition's ZIP-321 cashier (`waynescript1-ctrl/unstoppable-kazakhstan`, branch `kazakhstan-edition`, file docs/CASHIER.md there). Checked on a device for this donor: no | Anything about this donor |
| 8 | name | Zingo x ZNS | none | NOT CHECKED | Named only: a ZNS name for the fund registered from Receive (`waynescript1-ctrl/zingo-zns-profile`, branch `pc/name-register`, file docs/NAME_REGISTRATION.md there). The fund has no ZNS name on record, so this donor paid the address. Checked on a device: no | That the fund has a name |

Before the donor could pay, the shared donor wallet was empty, so the fund paid an already approved, final
proposal of live run 6 (P8, 0.001 TAZ, FROST treasurers 1 and 3) to that wallet:
[`9ec10beb…`](https://testnet.cipherscan.app/tx/9ec10beb981a506ff5b77c713359d8da71c41c1b585840ffe9fb9535838aca7e),
block 4765122. That coin paid the donation. It is in the export and in the transcript, not in the table.

**Not checked, plainly.** Step 5 was first left NOT CHECKED: Mör's sealer wallet (`morseal`, RPC 18292) had been stopped at 07:39 UTC by another process, so the spend record was only prepared with `mor grant-spend --dry-run`. The wallet was started again at 08:42 UTC and sealed exactly those 491 bytes (tx `a3f14616…`, block 4765291, 08:44:19 UTC; section 7 of the transcript). Step 6 is FAIL because Overpay's upstream was unavailable. Steps 7 and 8 have no transaction of this donor and were not run on a device. Result: 5 PASS, 1 FAIL, 2 NOT CHECKED.

`tests/test_path_full.py` (offline, socket guard): the committed record; a substituted txid in the
donation, vote, payout or seal step, another anchor, an export changed after export, a forged FROST
signature, a changed spend record or payout report, a link to another payee and a DENY verdict all FAIL; a
wallet step with a txid but no device check stays NOT CHECKED; for the seal, another salt, a seal list whose
digest or memo differs, a seal mined before the payout, a missing seal and an explorer log without the tx all FAIL,
and with Mör next to this repository its own code finds the seal; the saved log parses, matches a fresh run, and a
log with a substituted txid or with a FAIL turned into PASS is caught.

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
