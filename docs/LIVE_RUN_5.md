# Live run 5: votes that must not count, and a majority without a quorum

Eight vote and proposal rules of [RULES_MAP.md](RULES_MAP.md), until now attacked only on synthetic rows, run once on Zcash testnet with the project's own wallets: the fund `fund2` (its watch-only twin `watch2`, viewing key `infra/fund2.ufvk.txt`) and the shared donor wallet. 20 Dec 2026, blocks 4763587 to 4763696, audited at 4763703 once the result was final. Amounts in TAZ (testnet ZEC).

## The campaign and the proposal

A new campaign, `sport-zaly-r5`, in a copy of the fund file: [runs/live-run-5.fund.json](runs/live-run-5.fund.json) (no keys). Its proposal P6, "A volleyball net and 4 balls for the sports hall", 0.003 TAZ, declares a quorum in its pinned text:

```json
"quorum_bps": 8000
```

At least 80 % of the weight donated to the campaign by the deadline must vote yes or no, otherwise there is no decision (`no_quorum`), whatever the majority. Deadline 4763692 (100 blocks after the tip at publication).

Three donors: A (`ECXPZ7JR`) 0.002, B (`660XXPSK`) 0.001, C (`4QWXJ0VH`) 0.001, so 0.004 is eligible and the quorum is 0.0032. A fourth code, X (`GDTVBKD0`), was made with `live.py member` and never donated.

A votes yes. B votes yes, then changes to no. C does not vote on P6 at all: every memo with C's code is a hostile case. With A and B only 0.003 of 0.004 takes part, below the quorum, so P6 must end `no_quorum` although yes (0.002) beats no (0.001).

## Transactions

| # | step | txid | block | TAZ | memo | tally status |
|---|---|---|---|---|---|---|
| 1 | donation A | [`a811f10db4b0d238…`](https://testnet.cipherscan.app/tx/a811f10db4b0d238377fdfb9bc7d5262b85a9c1e70c9af190d180ee921b416f7) | 4763587 | 0.002 | `AQ1\|sport-zaly-r5\|ECXPZ7JR\|run 5: sports hall` | |
| 2 | donation B | [`1e39a4fe4db3b83e…`](https://testnet.cipherscan.app/tx/1e39a4fe4db3b83e07f1296e7c193c6ad0e634b100638b0b4a22adb7ff0ffdcd) | 4763590 | 0.001 | `AQ1\|sport-zaly-r5\|660XXPSK\|` | |
| 3 | donation C | [`9e30699ac957d35f…`](https://testnet.cipherscan.app/tx/9e30699ac957d35fb8730bd0bba68de5fe5d0a413436b028536251f601478a00) | 4763592 | 0.001 | `AQ1\|sport-zaly-r5\|4QWXJ0VH\|` | |
| 4 | anchor P6 | [`8c2c02811816661f…`](https://testnet.cipherscan.app/tx/8c2c02811816661f14599b45798f09b9faabfd98be0f1bc37c33b54e396b52a8) | 4763594 | fee only | `AQ1\|sport-zaly-r5\|PROP\|P6\|712dc3ae…f0932c` | |
| 5 | vote A yes | [`ca6062197858d1f0…`](https://testnet.cipherscan.app/tx/ca6062197858d1f00705606a8a73126a7a656bb3e7070a2d264526ab9e44108a) | 4763598 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|ECXPZ7JR\|yes\|0.KQBC07YDQY26DW0W` | counted, 0.002 |
| 6 | vote B yes | [`6b0a16a5b4935929…`](https://testnet.cipherscan.app/tx/6b0a16a5b49359290b1efc629a4ffcf2b09189409146e6d96836002ce9fa286a) | 4763600 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|660XXPSK\|yes\|0.HFFBM38KH075Y712` | **replaced** |
| 7 | vote B no | [`6255ab781133a8d8…`](https://testnet.cipherscan.app/tx/6255ab781133a8d80929a8d4ac593ffcc3fca5265deee9104405f52cdc373fc3) | 4763603 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|660XXPSK\|no\|1.DNJA2Y93R2368HC5` | counted, 0.001 |
| 8 | copy of row 5 (hostile) | [`bdfb61049b54a1a2…`](https://testnet.cipherscan.app/tx/bdfb61049b54a1a283cc9c7e84cce43ad1b63f1ad1af6b8627ec8ecdc5b79812) | 4763607 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|ECXPZ7JR\|yes\|0.KQBC07YDQY26DW0W` | **stale_key** |
| 9 | vote X, never donated (hostile) | [`d54632f52ffc6bf5…`](https://testnet.cipherscan.app/tx/d54632f52ffc6bf585765e5aadbd286234a36184a4be3cc2db7902ac5ebc5091) | 4763610 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|GDTVBKD0\|no\|0.642ATFX5921TQKQ9` | **no_weight** |
| 10 | C's code, X's key (hostile) | [`ef482521af21618a…`](https://testnet.cipherscan.app/tx/ef482521af21618aed0c382807bb5036898900d5da5af66abb23028ff80ae7b3) | 4763613 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|4QWXJ0VH\|no\|0.642ATFX5921TQKQ9` | **bad_key** |
| 11 | C on P99, not published (hostile) | [`33b6292bbc254250…`](https://testnet.cipherscan.app/tx/33b6292bbc2542500c6dc7b08e974c3c5621618bfe4a05a33e4410db8b74d259) | 4763614 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P99\|4QWXJ0VH\|yes\|0.RQPE6VZ3KSR75NBB` | **unknown_proposal** |
| 12 | C on P6 naming kitaphana-r3 (hostile) | [`d0646a4d7dcb3e6e…`](https://testnet.cipherscan.app/tx/d0646a4d7dcb3e6eca2f256129a885ec37a195f5ee2965781c4c54e51e321a64) | 4763616 | 0.0001 | `AQ1\|kitaphana-r3\|VOTE\|P6\|4QWXJ0VH\|yes\|1.XZB0SYYSEJRBJFVJ` | **wrong_campaign** |
| 13 | C on P6 after the deadline (hostile) | [`0aa6e793aa25f34d…`](https://testnet.cipherscan.app/tx/0aa6e793aa25f34d1219fc8d22f25128455c7b0eb05ae0ea3c529f799adf94c2) | 4763696 | 0.0001 | `AQ1\|sport-zaly-r5\|VOTE\|P6\|4QWXJ0VH\|yes\|2.8AWYD181DEBNEZSY` | **late** |

Full memos are in the export [runs/live-run-5.export.json](runs/live-run-5.export.json) (`python -m core.audit export`, 68 rows at block 4763703, rows sha256 `6aa0ac91…d1a9da0c`). All rows except row 4 were sent from the donor wallet: a vote memo is authenticated by its key, not by the wallet that pays for it. Row 12 is booked to `kitaphana-r3`, the campaign its memo names.

## What each hostile row tried, and what the tally did

`live.py vote` refused every hostile vote first, naming the rule (for example `REFUSED vote refused: X (GDTVBKD0) never donated to this fund: no_weight`); each went on chain only with `--force`, and the copy only with `replay --force`. Full output: [runs/live-run-5.audit.txt](runs/live-run-5.audit.txt).

- **Row 6 then 7, `replaced`.** One code, one vote: B's second vote, in a later block with key level 1, replaces the first. B's 0.001 counts once, as no.
- **Row 8, `stale_key`.** Anyone who reads A's vote memo can send it again. The copy's key level 0 is not above A's level 0 already used at block 4763598, so it counts for no one; A's original vote keeps its place and weight.
- **Row 9, `no_weight`.** X has a real key chain (the key verifies for its code) but never donated to the fund: the vote has no weight and is not counted.
- **Row 10, `bad_key`.** C's code with a key from X's chain (the same key as row 9): it does not hash down to C's code, so it is rejected and does not raise C's key level.
- **Row 11, `unknown_proposal`.** C votes on P99, which the fund never published. It counts nowhere, and its key level 0 is used up: a later P99 cannot pick this vote up, and C's next memo needs level 1.
- **Row 12, `wrong_campaign`.** C's vote names P6 but the campaign `kitaphana-r3`; weight of one campaign cannot be spent on another's proposal. Key level 1, above row 11's.
- **Row 13, `late`.** C's vote on P6 mined after the deadline 4763692 does not count. Key level 2.

The vote list from the watch-only wallet after the deadline (`live.py votes`):

```
P6 sport-zaly-r5: no_quorum, deadline 4763692, yes 200000 no 100000, eligible 400000, quorum 320000
  ca6062197858d1f0.. block 4763598 ECXPZ7JR (A) L0 yes     weight  200000  counted
  6b0a16a5b4935929.. block 4763600 660XXPSK (B) L0 yes     weight  100000  replaced
  6255ab781133a8d8.. block 4763603 660XXPSK (B) L1 no      weight  100000  counted
  bdfb61049b54a1a2.. block 4763607 ECXPZ7JR (A) L0 yes     weight       0  stale_key
  d54632f52ffc6bf5.. block 4763610 GDTVBKD0 (X) L0 no      weight       0  no_weight
  ef482521af21618a.. block 4763613 4QWXJ0VH (C) L0 no      weight       0  bad_key
  d0646a4d7dcb3e6e.. block 4763616 4QWXJ0VH (C) L1 yes     weight       0  wrong_campaign
  0aa6e793aa25f34d.. block 4763696 4QWXJ0VH (C) L2 yes     weight       0  late
  33b6292bbc254250.. block 4763614 4QWXJ0VH (C) L0 yes     P99 sport-zaly-r5: unknown_proposal, key level 0 used up
```

## The result: majority yes, no quorum, no payout

At the deadline 4763692 the counted weight is yes 0.002 (A) and no 0.001 (B): 0.003 took part. The eligible weight is the 0.004 donated to `sport-zaly-r5` by the deadline, so the quorum is 80 % of it, 0.0032 (320000 zat). 300000 < 320000, so P6 is `no_quorum`: no decision, although yes has the majority. None of the six hostile votes (rows 8 to 13) added weight; had row 13 (C's 0.001) counted, the quorum would have been met. `live.py spend` refused the payout before and after the result became final (deadline + 10 = 4763702), so nothing left the fund for P6:

```
$ python infra/live.py ... spend --proposal 6 --receipt "invoice 51: net and balls" --amount-zat 200000
P6 at tip 4763703: no_quorum, yes 200000 no 100000, quorum 320000 (NOT met), finalized True, anchor matches
REFUSED spend refused: status is no_quorum; quorum not met (--force overrides)
exit 2
```

## Audit output

Full outputs, in order (voting open, after the deadline from the watch-only wallet, the refused payout, offline from the export): [runs/live-run-5.audit.txt](runs/live-run-5.audit.txt). The final audit from the export:

```
$ python -m core.audit verify --from-export docs/runs/live-run-5.export.json --require-anchor
Ashyq Qor audit, testnet, as of block 4763703: 68 rows from the viewing key
  fund: raised 0.09814373 ZEC, spent 0.04045000 ZEC, balance 0.05769373 ZEC, 36 donations
  auyl-mektep: raised 0.01640000, spent 0.00540000, balance 0.01100000
  baspana-almaty: raised 0.05020000, spent 0.03030000, balance 0.01990000
  kitaphana-r3: raised 0.00690000, spent 0.00275000, balance 0.00415000
  oqu-zaly-r4: raised 0.00660000, spent 0.00170000, balance 0.00490000
  sport-zaly-r5: raised 0.00480000, spent 0.00010000, balance 0.00470000
  P6 [no_quorum] yes 0.00200000 (1) no 0.00100000 (1) spent 0.00000000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 68 rows
  PASS  fund raised = campaigns + unassigned: 9814373 = 9814373 zat
  PASS  balance = raised - spent: 9814373 - 4045000 = 5769373 zat
  PASS  P6 tally = sum of counted votes: yes 200000 no 100000 zat
  PASS  P6 one counted vote per donor code: 2 counted
  PASS  P6 spends backed by the vote: none flagged
  PASS  P6 text pinned on chain: anchor at 4763594
  PASS  incoming pools are counted, none dropped: ironwood 9814373 zat
offline: export of testnet at block 4763703, rows sha256 6aa0ac917c52cd0e59737e765594d65fa6fe541b3391eb119b4bd46ed1a9da0c

the export holds no app answers: only the invariants were checked

PASS: 8/8 checks
```

The same command against the watch-only wallet (`--zecd`) gives the same result. None of the hostile rows fails the audit: each is a vote the tally does not count, and the lines "tally = sum of counted votes" and "one counted vote per donor code" check that none of them slipped into the sum. A tally that counted one of them would fail those lines (tested in tests/test_rules_map.py).

## What this run did not show

- Payout rules (`spend:not_approved`, `proposal:over_amount`, `spend:wrong_campaign` and the rest) fire only on a payout that is sent, and any flagged payout fails the audit line "spends backed by the vote" by design. This run sent none: `live.py spend` refused the payout of P6 before anything left the fund. Those rows stay "offline only" in [RULES_MAP.md](RULES_MAP.md).
- A payout to an address the proposal does not name is not a rule of the core: a shielded payout's recipient is not in the memo, and the proposal names a recipient by name, not by address.

## Cost

0.0013 TAZ in fees for 13 transactions (donor 12, fund 1). The rest moved between the project's own wallets: 0.0049 from the donor wallet into the fund (three donations, 0.004, and nine 0.0001 vote payments). The donor wallet went from 0.0906 to 0.0845 TAZ: 0.0061 in all, within the 0.03 set for the run. The fund paid only the anchor's fee.

## Commands

The new commands of [infra/live.py](../infra/live.py) (`vote --force` for votes the tally will not count, with `--slug` and `--key-of`; `replay`; `votes`), tested on fake wallets in [tests/test_live_run5.py](../tests/test_live_run5.py):

```
L="python infra/live.py --wallet-set run2 --api none --fund-file docs/runs/live-run-5.fund.json --state infra/secrets/live-run-5-testnet.json"
$L donate --donor A --amount 0.002 --slug sport-zaly-r5 --note "run 5: sports hall"
$L donate --donor B --amount 0.001 --slug sport-zaly-r5; $L donate --donor C --amount 0.001 --slug sport-zaly-r5
$L member --label X                                     # a code that never donates
$L propose --draft 6 --blocks 100
$L vote --donor A --proposal 6 --choice yes
$L vote --donor B --proposal 6 --choice yes; $L vote --donor B --proposal 6 --choice no     # replaced
$L replay --txid <row 5> --force                                                          # stale_key
$L vote --donor X --proposal 6 --choice no --force                                        # no_weight
$L vote --donor C --key-of X --proposal 6 --choice no --force                             # bad_key
$L vote --donor C --proposal 99 --slug sport-zaly-r5 --choice yes --force                 # unknown_proposal
$L vote --donor C --proposal 6 --slug kitaphana-r3 --choice yes --force                   # wrong_campaign
$L vote --donor C --proposal 6 --choice yes --force     # after the deadline: late
$L votes
$L spend --proposal 6 --receipt "invoice 51: net and balls" --amount-zat 200000          # REFUSED: no_quorum
python -m core.audit export --zecd --fund docs/runs/live-run-5.fund.json --out docs/runs/live-run-5.export.json
python -m core.audit verify --from-export docs/runs/live-run-5.export.json --require-anchor
```

Each `--force` above was first run without it and refused.
