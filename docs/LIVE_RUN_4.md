# Live run 4: sealed donor votes (`secret_ballot`) on testnet

The campaign rule `secret_ballot` ([core/ballot.py](../core/ballot.py), compared with a zero-knowledge voting project in [COMPARE_VOTEZ.md](COMPARE_VOTEZ.md)), until now tested on synthetic rows, runs once on Zcash testnet with the project's own wallets: the fund `fund2` (its watch-only twin `watch2`, viewing key `infra/fund2.ufvk.txt`) and the shared donor wallet. 20 Dec 2026, blocks 4763333 to 4763412. Amounts in TAZ (testnet ZEC).

## The campaign and its rule

A new campaign, `oqu-zaly-r4`, in a copy of the fund file: [runs/live-run-4.fund.json](runs/live-run-4.fund.json) (no keys). It declares one rule:

```json
"secret_ballot": {"reveal_blocks": 30}
```

Donors vote in two memos. Until the deadline, `VCOMMIT` carries only `sha256("AQ1-VC|<slug>|P<id>|<code>|<choice>|<salt>")` and a key of the donor's vote-key chain; after it, `VREVEAL` carries the choice and the salt, and counts in blocks deadline+1 .. deadline+30. Proposal P5, "4 desk lamps for the reading room", 0.002 TAZ, deadline 4763370, reveals 4763371..4763400, result final at 4763410.

Three donors: A (`M01JTASW`) 0.003, B (`2DE133GQ`) 0.002, C (`AXDTGYWD`) 0.001. A commits yes, B commits no. C sends a plain vote, the hostile case of the voting phase. After the deadline a reveal of B's code that opens nothing is sent first, the hostile case of the reveal phase; then A and B open their commitments.

## Transactions

| # | step | txid | block | TAZ | memo |
|---|---|---|---|---|---|
| 1 | donation A | [`4fdb0dbd40e5dc8a…`](https://testnet.cipherscan.app/tx/4fdb0dbd40e5dc8a0cdffcaac96229c4787300f9c7b1c05514e2edfb54b6e56e) | 4763333 | 0.003 | `AQ1\|oqu-zaly-r4\|M01JTASW\|run 4: lamps` |
| 2 | donation B | [`5f58d6615b75f41f…`](https://testnet.cipherscan.app/tx/5f58d6615b75f41f7d8bdd55ecc43daed4787ba16878b30d6fe5695bbea3c615) | 4763336 | 0.002 | `AQ1\|oqu-zaly-r4\|2DE133GQ\|` |
| 3 | donation C | [`2751c6eece2f341c…`](https://testnet.cipherscan.app/tx/2751c6eece2f341c12394cde6ee3f52b88f9fdc3c06f8e6986d075b2c5b9c785) | 4763340 | 0.001 | `AQ1\|oqu-zaly-r4\|AXDTGYWD\|` |
| 4 | anchor P5 | [`1dc6d74849ca555d…`](https://testnet.cipherscan.app/tx/1dc6d74849ca555df3933d1b1973fbb23afdfa8e14b87db5c87ca224572d0e89) | 4763342 | fee only | `AQ1\|oqu-zaly-r4\|PROP\|P5\|7bc58063…dbdbe41` |
| 5 | VCOMMIT A | [`d277fceae94c523b…`](https://testnet.cipherscan.app/tx/d277fceae94c523b48a75a7f29694b11e19b32a21bebfcf7fb510baa8e7ca4bf) | 4763344 | 0.0001 | `AQ1\|oqu-zaly-r4\|VCOMMIT\|P5\|M01JTASW\|86c92a39…dfc22a16\|0.6FAF49DBBJPRX97F` |
| 6 | VCOMMIT B | [`327bde2652aee973…`](https://testnet.cipherscan.app/tx/327bde2652aee973e9a4df10227c0d1b580b14ad96ff3b4ab3eeb380e4f0eca8) | 4763347 | 0.0001 | `AQ1\|oqu-zaly-r4\|VCOMMIT\|P5\|2DE133GQ\|4c255c97…1cd14ae2\|0.0ATE1T6J8MA6NKM0` |
| 7 | plain VOTE C (hostile) | [`975826ac788a398a…`](https://testnet.cipherscan.app/tx/975826ac788a398a583b859876807af89d372faa30178bcdfd33134941425d29) | 4763351 | 0.0001 | `AQ1\|oqu-zaly-r4\|VOTE\|P5\|AXDTGYWD\|yes\|0.84VGW7VRHA3V16N0` |
| 8 | VREVEAL of B's code, opens nothing (hostile) | [`54b7961c7101d29e…`](https://testnet.cipherscan.app/tx/54b7961c7101d29e38af686c54053daae6b90e5f1b33d993f5b85024845144e9) | 4763386 | 0.0001 | `AQ1\|oqu-zaly-r4\|VREVEAL\|P5\|2DE133GQ\|yes\|oDiB8i6rEM9BedooC8tgu3myrYVQE3IK` |
| 9 | VREVEAL A | [`4baf391deb945a24…`](https://testnet.cipherscan.app/tx/4baf391deb945a24050031de0557c3be945b761278275bea70cfb4a98b6190f6) | 4763389 | 0.0001 | `AQ1\|oqu-zaly-r4\|VREVEAL\|P5\|M01JTASW\|yes\|6rNV7TC4Kcg0T218tWge43Ztm7SDtw16` |
| 10 | VREVEAL B | [`24aaa817b6c5577c…`](https://testnet.cipherscan.app/tx/24aaa817b6c5577c392f6cd5803ec0c6054ceeb46bac7b0658133989a5e9ff12) | 4763393 | 0.0001 | `AQ1\|oqu-zaly-r4\|VREVEAL\|P5\|2DE133GQ\|no\|U0xuwLJRkoeqNRYnooFVY2aAfmJTgt1B` |
| 11 | payout | [`9901037c7dd8021c…`](https://testnet.cipherscan.app/tx/9901037c7dd8021c921790b672d1767dedeaff9ca95a74e688af2e68b34dbe79) | 4763412 | 0.0015 | `AQ1\|oqu-zaly-r4\|OUT\|P5\|invoice 41: 4 desk lamps` |

Full memos are in the export [runs/live-run-4.export.json](runs/live-run-4.export.json) (`python -m core.audit export`, 55 rows at block 4763414, rows sha256 `5756d942…b173ea39`, with the campaign's `ballot_rules`). Rows 1 to 3 and 5 to 10 were sent from the donor wallet, rows 4 and 11 from the fund. The salts in rows 8 to 10 are public by design once revealed; before the deadline they were only in the run's gitignored state file, in the secrets folder under infra.

## a) Before the deadline nobody reads a choice

The audit from the watch-only wallet at block 4763352, voting open, both commitments and C's plain vote mined:

```
  P5 [open] yes 0.00000000 (0) no 0.00000000 (0) spent 0.00000000
  PASS  P5 sealed ballots: no choice public before the deadline: 2 sealed so far, reveals from block 4763371;
        WARNING 1 voters made their choice public early (unsealed): not counted
```

The fund's viewing key shows that A and B voted, when and with what weight, not how. Only C's choice (yes) is readable, because C sent it in the clear.

## b) After the deadline: openings re-hashed, the hostile cases listed and not counted

Anyone recomputes each counted commitment from the reveal memo:

```
>>> from core.ballot import commitment
>>> commitment("oqu-zaly-r4", 5, "M01JTASW", "yes", "6rNV7TC4Kcg0T218tWge43Ztm7SDtw16")
'86c92a393c30ce899ff7731b8af4bd7d99c77bbe3ec0d287312ab886dfc22a16'      # = VCOMMIT A
>>> commitment("oqu-zaly-r4", 5, "2DE133GQ", "no", "U0xuwLJRkoeqNRYnooFVY2aAfmJTgt1B")
'4c255c971dd1239313b1551e547f469bf66801beca2e09d476a49d601cd14ae2'      # = VCOMMIT B
>>> commitment("oqu-zaly-r4", 5, "2DE133GQ", "yes", "oDiB8i6rEM9BedooC8tgu3myrYVQE3IK")
'3e51ae0ed9311e9d8c7bb8e7480a27d8d0cf4869d54cf1c5f421d83591bc342a'      # row 8: matches no commitment
```

- **Row 8, `reveal_mismatch`.** A reveal carries no key: only the salt opens a commitment, so anyone may send one. Row 8 names B's code with choice yes and a fresh random salt, as someone trying to turn B's no into a yes would. Its hash opens nothing, so it is listed under "ignored reveals" and counts for nothing; B's own reveal (row 10) opens the commitment and counts no. `live.py vreveal` refused this reveal (`this choice and salt do not open the stored commitment: reveal_mismatch`); it went on chain only with `--force`.
- **Row 7, `unsealed`.** C voted yes with a plain VOTE memo. Under `secret_ballot` that is a choice made public while voting was open, so it is flagged and not counted: C's 0.001 is in neither yes nor no. `live.py vote` refused it under the rule and sent it only with `--force`.
- Result: yes 0.003 (A) against no 0.002 (B), approved. The proposal stayed `open` until the reveal window closed at 4763400; a payout before 4763410 would be `before_deadline` or `before_finality`. `live.py spend` refused at 4763393 (`status is open (7 blocks until the vote closes)`) and paid at 4763412.

## Audit output

Full outputs, in order (voting open, reveal window, the refused and the made payout, after the payout from the watch-only wallet, offline from the export): [runs/live-run-4.audit.txt](runs/live-run-4.audit.txt). The final audit from the export:

```
$ python -m core.audit verify --from-export docs/runs/live-run-4.export.json --require-anchor
Ashyq Qor audit, testnet, as of block 4763414: 55 rows from the viewing key
  fund: raised 0.09324373 ZEC, spent 0.04035000 ZEC, balance 0.05289373 ZEC, 33 donations
  auyl-mektep: raised 0.01640000, spent 0.00540000, balance 0.01100000
  baspana-almaty: raised 0.05020000, spent 0.03030000, balance 0.01990000
  kitaphana-r3: raised 0.00680000, spent 0.00275000, balance 0.00405000
  oqu-zaly-r4: raised 0.00660000, spent 0.00170000, balance 0.00490000
  P5 [approved] yes 0.00300000 (1) no 0.00200000 (1) spent 0.00160000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 55 rows
  PASS  fund raised = campaigns + unassigned: 9324373 = 9324373 zat
  PASS  balance = raised - spent: 9324373 - 4035000 = 5289373 zat
  PASS  P5 tally = sum of counted votes: yes 300000 no 200000 zat
  PASS  P5 one counted vote per donor code: 2 counted
  PASS  P5 spends backed by the vote: none flagged
  PASS  P5 text pinned on chain: anchor at 4763342
  PASS  P5 sealed ballots: no choice public before the deadline: 2 sealed, 2 revealed in blocks 4763371..4763400, 0 not revealed; WARNING 1 voters made their choice public early (unsealed): not counted
  PASS  P5 counted ballots open their commitments: 2 counted, each re-hashed to its commitment; ignored reveals: reveal_mismatch 1
  PASS  incoming pools are counted, none dropped: ironwood 9324373 zat
offline: export of testnet at block 4763414, rows sha256 5756d9422813cdbf62d4db70dd50b40982dbfcf13db2aafec7703548b173ea39

the export holds no app answers: only the invariants were checked

PASS: 10/10 checks
```

The same command against the watch-only wallet (`--zecd`) gives the same 10/10. The two hostile rows do not fail the audit: they are listed (the WARNING and "ignored reveals") and kept out of the tally, which is what the rule promises. A tally that counted either would fail the line "counted ballots open their commitments" (tested in tests/test_secret_ballot.py).

## Notes

- `oqu-zaly-r4` raised 0.0066: the three donations (0.006) and six 0.0001 memo payments; it spent 0.0017: the anchor's 0.0001 and the payout's 0.0016 (0.0015 plus the fee, as the wallet lists it).
- The fund also holds rows of other campaigns of the same wallet, among them four `dukeni-almaty` payments since run 3, two of them mined during this run (blocks 4763356 and 4763366, not part of it). They appear only in the fund totals; `kitaphana-r3` and its P4 are audited with their own rules in [LIVE_RUN_3.md](LIVE_RUN_3.md).
- The supplier and invoice in the memos are scenario text of a test run; all wallets are the project's own.

## Cost

About 0.0011 TAZ in fees for 11 transactions (donor 9, fund 2). The rest moved between the project's own wallets: 0.0067 from the donor wallet into the fund, 0.0015 paid back to a donor-wallet address. The donor wallet went from 0.0966 to 0.0906 TAZ.

## Commands

The new commands of [infra/live.py](../infra/live.py) (`vcommit`, `vreveal`; `vote` refuses a plain vote under the rule; `spend` and `status` tally with it), tested on fake wallets in [tests/test_live_run4.py](../tests/test_live_run4.py):

```
L="python infra/live.py --wallet-set run2 --api none --fund-file docs/runs/live-run-4.fund.json --state infra/secrets/live-run-4-testnet.json"
$L donate --donor A --amount 0.003 --slug oqu-zaly-r4 --note "run 4: lamps"
$L donate --donor B --amount 0.002 --slug oqu-zaly-r4; $L donate --donor C --amount 0.001 --slug oqu-zaly-r4
$L propose --draft 5 --blocks 30
$L vcommit --donor A --proposal 5 --choice yes; $L vcommit --donor B --proposal 5 --choice no
$L vote --donor C --proposal 5 --choice yes            # REFUSED under secret_ballot
$L vote --donor C --proposal 5 --choice yes --force    # hostile case: unsealed
$L vreveal --donor B --proposal 5 --choice yes --salt new           # REFUSED: reveal_mismatch
$L vreveal --donor B --proposal 5 --choice yes --salt new --force   # hostile case: opens nothing
$L vreveal --donor A --proposal 5; $L vreveal --donor B --proposal 5
$L spend --proposal 5 --receipt "invoice 41: 4 desk lamps" --amount-zat 150000   # REFUSED in the window, paid after 4763410
python -m core.audit export --zecd --fund docs/runs/live-run-4.fund.json --out docs/runs/live-run-4.export.json
python -m core.audit verify --from-export docs/runs/live-run-4.export.json --require-anchor
```
