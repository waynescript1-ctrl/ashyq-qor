# Live run 3: reviewer draw, sealed opinions, a dispute and its sealed resolution

The rules of [REVIEW_DRAW.md](REVIEW_DRAW.md) and [DISPUTES.md](DISPUTES.md), until now tested on synthetic rows, run once on Zcash testnet with the project's own wallets: the fund `fund2` (its watch-only twin `watch2`, viewing key `infra/fund2.ufvk.txt`), the shared donor wallet, and Mör's sealer wallet for one seal. 19 Dec 2026, 17:25 to 17:56 UTC, blocks 4763099 to 4763173. Amounts in TAZ (testnet ZEC).

## The campaign and its rules

A new campaign, `kitaphana-r3`, in a copy of the fund file: [runs/live-run-3.fund.json](runs/live-run-3.fund.json) (no keys; the committee codes are public, the seeds of their key chains stay in the gitignored secrets folder under infra). It declares both rules:

```json
"review_draw": {"committee": ["9BYZHHGV", "R7YB4W3J", "GW11N613"], "k": 2, "delay": 3,
                "review_commit_reveal": {"commit_blocks": 30, "reveal_blocks": 40}},
"dispute_window": {"blocks": 150, "committee": ["9BYZHHGV", "R7YB4W3J", "GW11N613"], "threshold_bps": 2000}
```

The three committee codes (R1 `9BYZHHGV`, R2 `R7YB4W3J`, R3 `GW11N613`) were made with `live.py member`; none of them donated or voted. Proposal P4, "30 books, in two milestones", 0.003 TAZ in two milestones of 0.0015.

## Transactions

| # | step | txid | block | TAZ | memo |
|---|---|---|---|---|---|
| 1 | donation A | [`53a2a88c699eb3a0…`](https://testnet.cipherscan.app/tx/53a2a88c699eb3a0c7e5c37ea3df88001e612d83978cb5dc9c9d700a49d2b9a8) | 4763099 | 0.004 | `AQ1\|kitaphana-r3\|9WAVAXBW\|run 3: books` |
| 2 | donation B | [`7853de8b58394a35…`](https://testnet.cipherscan.app/tx/7853de8b58394a35011a7ecfe7ca63c6aaa050abd6fe5be032dd1cd217227289) | 4763102 | 0.002 | `AQ1\|kitaphana-r3\|8STSY1ME\|` |
| 3 | anchor P4 (H) | [`42b6f41a530ccfb0…`](https://testnet.cipherscan.app/tx/42b6f41a530ccfb0b67cec350ac2b6192886f49fac07e271f37292ad85d3f32a) | 4763107 | fee only | `AQ1\|kitaphana-r3\|PROP\|P4\|6261354d…a74ae6` |
| 4 | vote A yes | [`3f818539d279974e…`](https://testnet.cipherscan.app/tx/3f818539d279974e69f41adfa2b6e59efb8583ae0145f2d87c4d02bf9703a427) | 4763112 | 0.0001 | `AQ1\|kitaphana-r3\|VOTE\|P4\|9WAVAXBW\|yes\|0.TJRQF9VHQGBJ14PR` |
| 5 | vote B no | [`d7f2cf82f4fa30cc…`](https://testnet.cipherscan.app/tx/d7f2cf82f4fa30ccaeba7f069ac8d3792dff76751293bf2a16091a73d21dfd20) | 4763116 | 0.0001 | `AQ1\|kitaphana-r3\|VOTE\|P4\|8STSY1ME\|no\|0.GH6CPNVRBQCA01Y3` |
| 6 | RCOMMIT R1 | [`ebea84bfd2e0ce67…`](https://testnet.cipherscan.app/tx/ebea84bfd2e0ce6731224c5ed9db606f691271ec5edec20d22b135e6fad32ffb) | 4763120 | 0.0001 | `AQ1\|kitaphana-r3\|RCOMMIT\|P4\|9BYZHHGV\|0aedf259…11909e\|0.2QSA6WGPFA8J4VA9` |
| 7 | RCOMMIT R2 | [`739e9a6c4c6c20ab…`](https://testnet.cipherscan.app/tx/739e9a6c4c6c20ab87ae34244e615a11ef692accdae1074fafd322e1be7b6ef7) | 4763124 | 0.0001 | `AQ1\|kitaphana-r3\|RCOMMIT\|P4\|R7YB4W3J\|589186b9…f3b8\|0.2EDYA9B4AXK48S20` |
| 8 | RREVEAL R1 | [`9ffee934b9ecf666…`](https://testnet.cipherscan.app/tx/9ffee934b9ecf6660dec22f64d8cedf01aac1562281423b32f205a2298a3445d) | 4763129 | 0.0001 | `AQ1\|kitaphana-r3\|RREVEAL\|P4\|9BYZHHGV\|approve\|7c6AxHuSYkejaFBuluNKj7bn8VTh5quo\|1.WJ0BJTB7HAYNHDCN` |
| 9 | RREVEAL R2 | [`83771e36eb257083…`](https://testnet.cipherscan.app/tx/83771e36eb2570837dcf9e1cbe74889a1b75d1bcad666a78ff0f81209829524f) | 4763134 | 0.0001 | `AQ1\|kitaphana-r3\|RREVEAL\|P4\|R7YB4W3J\|approve\|p4NzS2VH15P8GYwAg0wjgbmFfBcU4afo\|1.KFNJMT349BAKMK6S` |
| 10 | payout M1 | [`60fe26605802d357…`](https://testnet.cipherscan.app/tx/60fe26605802d357b926671abf563715dede6a60718fdafcfddef73eeaf42257) | 4763159 | 0.0012 | `AQ1\|kitaphana-r3\|OUT\|P4\|M1\|invoice 31: first 15 books` |
| 11 | DISPUTE B | [`c6b82f79c3d9e9c1…`](https://testnet.cipherscan.app/tx/c6b82f79c3d9e9c10c9677964a9720c33f7c0291d652697d9c898a711352714c) | 4763164 | 0.0001 | `AQ1\|kitaphana-r3\|DISPUTE\|P4\|8STSY1ME\|not_delivered\|1.XCJQ0Q8BD6848WBW` |
| 12 | Mör seal of the reasoning | [`f3fc827004a33d51…`](https://testnet.cipherscan.app/tx/f3fc827004a33d5175bfec89c2ddd4ee3fa3a3d42207398482c50f2932f26eb3) | 4763167 | fee only | `MOR1\|3f4971a093a55d59734a9a7b08ca274bb6e8830c4184fa3149ea37251798b6fa\|B1` (sealer wallet, not the fund) |
| 13 | RESOLVE R3 uphold | [`ac36c9bdfee2ae0f…`](https://testnet.cipherscan.app/tx/ac36c9bdfee2ae0f88aed23816d32792966fd6e0e5de8192aa4740c05d668bd4) | 4763171 | 0.0001 | `AQ1\|kitaphana-r3\|RESOLVE\|P4\|GW11N613\|uphold\|MOR1:f3fc8270…26eb3:136f7716…6d670b\|0.MAJFFDYP2YHCJ2NJ` |
| 14 | payout M2 | [`149999e3026b4130…`](https://testnet.cipherscan.app/tx/149999e3026b41300bb75924c0c42a4c595400ffc47927f4c9750c1df618c169) | 4763173 | 0.0010 | `AQ1\|kitaphana-r3\|OUT\|P4\|M2\|invoice 32: other 15 books` |

Full memos (untruncated) are in the export [runs/live-run-3.export.json](runs/live-run-3.export.json) (`python -m core.audit export`, 40 rows at block 4763173, rows sha256 `cda9b9b7…ba6c57`). Rows 1, 2, 4 to 9, 11 and 13 were sent from the donor wallet: a committee code's memo is authenticated by its key, not by the wallet that pays for it.

## a) Reviewers drawn from a later block

- P4 was pinned at H = 4763107. The draw uses block H + 3 = 4763110, mined after the pin; its hash is `000019678cfb51094e50ed7eabcf771e41b2fa98453bb0b32c5545c761f225ca`.
- Drawn: `R7YB4W3J` (R2) and `9BYZHHGV` (R1); `GW11N613` (R3) was not. Anyone recomputes it from the hash alone:

  ```
  >>> from core.draw import draw_reviewers
  >>> draw_reviewers("000019678cfb51094e50ed7eabcf771e41b2fa98453bb0b32c5545c761f225ca", "kitaphana-r3", 4,
  ...                ["9BYZHHGV", "R7YB4W3J", "GW11N613"], 2)
  ['R7YB4W3J', '9BYZHHGV']
  ```

- Both drawn reviewers committed inside blocks 4763111..4763140 (at 4763120 and 4763124), so the commit phase ended at 4763124, the block of the last commitment. Both revealed after it (4763129, 4763134), each opening its own commitment, with key level 1 above the commit's level 0. Result: 2 committed, 2 revealed, approve 2, veto 0.
- `live.py rcommit` refused R3 (not drawn) in the tests, and `live.py rreveal` refuses a reveal while the commit phase is on (`reveal_early`); neither refusal was needed live.

The export stores the draw block's hash (`block_hashes: {"4763110": ...}`), so the offline audit recomputes the draw; the audit line prints height and hash, so a changed hash in the file shows.

## b) A dispute after a payout, held, then released by a sealed resolution

1. P4 closed at 4763148 approved (yes 0.004 from A, no 0.002 from B); M1 was paid at 4763159, after finality (deadline + 10).
2. Donor B (`8STSY1ME`) disputed it 5 blocks later, reason `not_delivered`, key level 1 of its chain (level 0 was its vote). B's weight 200000 zat is above the threshold of 120000 zat (20 % of the 600000 zat donated by the payout's block), so the payout is `disputed` from block 4763164.
3. The audit right after (watch2, block 4763165) says `M1 payout 60fe26605802 disputed at block 4763164 by 1 donor(s), 200000 of threshold 120000 zat, WARNING open, no sealed resolution yet`, and `live.py spend` refused M2: `payout 60fe26605802 is disputed since block 4763164 and not resolved with a verified seal: the next payout would be paid_during_dispute`.
4. The committee's written reasoning, [runs/live-run-3.mor/reasoning/P4-M1-dispute-reasoning.md](runs/live-run-3.mor/reasoning/P4-M1-dispute-reasoning.md) (decision `uphold`), was sealed with Mör's `batch` command from Mör's own sealer wallet: one transaction, block 4763167. Proof: [runs/live-run-3.mor/proofs/](runs/live-run-3.mor/proofs/), the sealer's exported seal list: [runs/live-run-3.mor/seals.json](runs/live-run-3.mor/seals.json). `mor verify <reasoning> --proof <proof>` gives `IN BATCH`, leaf 1 of 1.
5. R3 (`GW11N613`, on the committee, not one of the drawn reviewers) sent `RESOLVE ... uphold` naming that seal at 4763171. `live.py resolve` checks the seal before sending (Merkle path, root in the seal's memo, seal mined below the next block) and that a dispute is open.
6. M2 was paid at 4763173, after the resolution's block, and counts.

## Audit output

Full outputs, in order (after the dispute, the refused M2, after M2 from the watch-only wallet, offline from the export, and offline without the seal evidence): [runs/live-run-3.audit.txt](runs/live-run-3.audit.txt). The final audit from the export:

```
$ python -m core.audit verify --from-export docs/runs/live-run-3.export.json --require-anchor \
      --mor-proof docs/runs/live-run-3.mor/proofs --mor-seals docs/runs/live-run-3.mor/seals.json
Ashyq Qor audit, testnet, as of block 4763173: 40 rows from the viewing key
  fund: raised 0.08326352 ZEC, spent 0.03865000 ZEC, balance 0.04461352 ZEC, 21 donations
  auyl-mektep: raised 0.01640000, spent 0.00540000, balance 0.01100000
  baspana-almaty: raised 0.05020000, spent 0.03030000, balance 0.01990000
  kitaphana-r3: raised 0.00680000, spent 0.00275000, balance 0.00405000
  P4 [approved] yes 0.00400000 (1) no 0.00200000 (1) spent 0.00265000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 40 rows
  PASS  fund raised = campaigns + unassigned: 8326352 = 8326352 zat
  PASS  balance = raised - spent: 8326352 - 3865000 = 4461352 zat
  PASS  P4 tally = sum of counted votes: yes 400000 no 200000 zat
  PASS  P4 one counted vote per donor code: 2 counted
  PASS  P4 spends backed by the vote: none flagged
  PASS  P4 text pinned on chain: anchor at 4763107
  PASS  P4 reviewers drawn from block hash: block 4763110 000019678cfb5109...: R7YB4W3J, 9BYZHHGV (2 of 3 eligible, 0 excluded)
  PASS  P4 review opinions only from drawn reviewers: approve 2 veto 0
  PASS  P4 sealed opinions revealed after the commit phase: 2 committed, 2 revealed, commit phase ended at 4763124
  PASS  P4 payouts held while disputed: M1 payout 60fe26605802 disputed at block 4763164 by 1 donor(s), 200000 of threshold 120000 zat, upheld at block 4763171
  PASS  P4 dispute resolutions sealed: 1 resolution(s), each with a verified seal
  PASS  incoming pools are counted, none dropped: ironwood 8326352 zat

PASS: 13/13 checks
```

The same command against the watch-only wallet (`--zecd`, block hash read from the node) gives the same 13/13.

## Flags on purpose

- **Without the seal evidence the audit fails, as it should.** Run without `--mor-proof`/`--mor-seals`, the resolution cannot be checked, so it is `unsealed: no_evidence`, the dispute stays open, and M2 is `paid_during_dispute`: `FAIL: 10/13 checks`. A resolution counts only with its sealed reasoning.
- **`--as-of 4763165` on the final export is not the snapshot after the dispute.** With `--as-of`, rows above that height are read as not mined yet, so M2 is a payment waiting during an open dispute and is flagged (`FAIL: 11/13`). The audit as it was at that block is the one taken live then (first block of [runs/live-run-3.audit.txt](runs/live-run-3.audit.txt)): PASS 13/13 with `WARNING open`.
- The other campaigns of the fund file (`baspana-almaty`, `auyl-mektep`) appear only in the totals: their proposals are not in this file. Their own audit, with the P1 re-pin FAIL, is in [LIVE_RUN.md](LIVE_RUN.md).
- The supplier, invoices and delivery in the memos and the reasoning are scenario text of a test run; all wallets are the project's own.

## Cost

About 0.0015 TAZ in fees for 14 transactions (fund 3, donor 10, sealer 1). The rest, about 0.009 TAZ, moved between the project's own wallets (donations into the fund, 0.0001 memo payments into the fund, payouts to a donor-wallet address).

## Commands

The new commands of [infra/live.py](../infra/live.py) (`member`, `draw`, `rcommit`, `rreveal`, `dispute`, `resolve`; `spend` refuses a payout the dispute rule would hold), tested on fake wallets in [tests/test_live_run3.py](../tests/test_live_run3.py):

```
L="python infra/live.py --wallet-set run2 --api none --fund-file docs/runs/live-run-3.fund.json --state infra/secrets/live-run-3-testnet.json"
$L member --label R1; $L member --label R2; $L member --label R3      # codes into the campaign's rules
$L donate --donor A --amount 0.004 --slug kitaphana-r3 --note "run 3: books"
$L donate --donor B --amount 0.002 --slug kitaphana-r3
$L propose --draft 4 --blocks 45
$L vote --donor A --proposal 4 --choice yes; $L vote --donor B --proposal 4 --choice no
$L draw --proposal 4
$L rcommit --member R1 --proposal 4 --opinion approve; $L rcommit --member R2 --proposal 4 --opinion approve
$L rreveal --member R1 --proposal 4; $L rreveal --member R2 --proposal 4
$L spend --proposal 4 --milestone 1 --amount-zat 120000 --receipt "invoice 31: first 15 books"
$L dispute --donor B --proposal 4 --reason not_delivered
$L spend --proposal 4 --milestone 2 --amount-zat 100000 --receipt "invoice 32: other 15 books"   # REFUSED: held
mor batch docs/runs/live-run-3.mor/reasoning --salt --proofs docs/runs/live-run-3.mor/proofs \
    --chain zecd --rpc http://127.0.0.1:18292/ --env-file infra/.env                          # Mör (run in its repository)
mor proofs <manifest> --out docs/runs/live-run-3.mor/proofs --ufvk-file proof/sealer.ufvk.txt ...
mor export --ufvk-file proof/sealer.ufvk.txt -o docs/runs/live-run-3.mor/seals.json ...
M="--mor-proof docs/runs/live-run-3.mor/proofs --mor-seals docs/runs/live-run-3.mor/seals.json"
$L resolve --member R3 --proposal 4 --decision uphold \
    --proof docs/runs/live-run-3.mor/proofs/P4-M1-dispute-reasoning.md.mor-proof.json $M
$L spend --proposal 4 --milestone 2 --amount-zat 100000 --receipt "invoice 32: other 15 books" $M
```
