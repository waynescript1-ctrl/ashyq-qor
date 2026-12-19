# Live run (second run, finality rule applied)

Transactions of the live scenario (`infra/live.py run`), testnet, as the fund's watch-only wallet sees them. Amounts in ZEC; memos are what the fund's viewing key decrypts. The first run is kept in [LIVE_RUN_1.md](LIVE_RUN_1.md).

Started 2026-12-19T02:08:54+00:00, phase 1 finished 2026-12-19T02:17:43+00:00, spend and audit 2026-12-19T04:19:54+00:00 (UTC).

| step | sent (UTC) | txid | height | ZEC | memo |
|---|---|---|---|---|---|
| donation | 2026-12-19T02:08:55+00:00 | [`8ddf71a246737af7…`](https://testnet.cipherscan.app/tx/8ddf71a246737af74581a2527fc017c0ecf022a9c3dc479fb1dfc65c8646a991) | 4760892 | 0.03000000 | `AQ1\|baspana-almaty\|80BZDDPG\|for the shelter` |
| donation | 2026-12-19T02:09:11+00:00 | [`3b228a1bb30487a8…`](https://testnet.cipherscan.app/tx/3b228a1bb30487a80db58395d675ee4b8f98165ae94efe1e841b2004def80ce1) | 4760894 | 0.02000000 | `AQ1\|baspana-almaty\|39T5HNA3\|` |
| anchor | 2026-12-19T02:15:57+00:00 | [`1c397ef9f40e202e…`](https://testnet.cipherscan.app/tx/1c397ef9f40e202eb242600bbe1e325dc4ed31e0c6a3bd990b36f2ae076d766d) | 4760906 | fee only | `AQ1\|baspana-almaty\|PROP\|P1\|370c33877b7f62777300ee09e8cbba4d15b22a2ad1824f36e6da8203034ce4e2` |
| vote | 2026-12-19T02:16:28+00:00 | [`105bdc835cc49952…`](https://testnet.cipherscan.app/tx/105bdc835cc499525a60f5601733447e5a1c66d266ce871008ce804e729f615e) | 4760907 | 0.00010000 | `AQ1\|baspana-almaty\|VOTE\|P1\|80BZDDPG\|yes\|0.FKJDMDTAYDTNG2PQ` |
| vote | 2026-12-19T02:17:13+00:00 | [`1056017de2bd397f…`](https://testnet.cipherscan.app/tx/1056017de2bd397f17ca6eda6d01cc6b1edc1dd805e531a2ebeac22f667e0693) | 4760908 | 0.00010000 | `AQ1\|baspana-almaty\|VOTE\|P1\|39T5HNA3\|no\|0.W7TBBGCNK6XTE6Z1` |
| spend | 2026-12-19T04:18:53+00:00 | [`f9a88a82f5b94184…`](https://testnet.cipherscan.app/tx/f9a88a82f5b941848f844fbb0e7063976889e974ea8494a018d5613a142b7c48) | 4761184 | 0.03000000 | `AQ1\|baspana-almaty\|OUT\|P1\|run 2: 30 kg dry food, invoice 12` |

Tally at height 4761185: P1 `baspana-almaty` **approved**, yes 0.03000000 / no 0.02000000 ZEC, spent 0.03010000 of 0.20000000, deadline 4761171, flags: none.

## What happened before this run

This run uses a **fresh fund** (new wallet, viewing key in `infra/fund2.ufvk.txt`). An earlier attempt the same morning ran on the first fund's viewing key and reused the proposal number P1 that run 1 had already used; its audit failed (FAIL, 6 of 8 checks) because the key also shows run 1's spend made before finality. That spend of the aborted attempt (`eb1b36b1fc0428d4…`, 0.03 ZEC, height 4760869) stays on the first fund's key and is not part of this record. Run 1 stays documented in [LIVE_RUN_1.md](LIVE_RUN_1.md).

## Rules applied

- Finality: a spend is allowed only when the result is final, i.e. the chain height is at least deadline + 10 = 4761181 (deadline 4761171). The script waited for that height; the spend was mined at 4761184, after it.
- The spend carries a memo receipt (`OUT`) under the approved proposal P1 and is counted: no `before_deadline`, `before_finality`, `not_approved` or other flag.
- The proposal text is pinned by its anchor transaction; the audit ran with the anchor required.
- Every transaction of phase 1 was checked to be still mined before the spend (no reorg).
- The audit below runs from the watch-only wallet of the fund's viewing key; it passed only with zero flagged spends.

The fund file as it was during the run, with proposal P1 published: [runs/live-run-2.fund.json](runs/live-run-2.fund.json).

## Commands

```
python infra/live.py run --phase 1
python infra/live.py run --phase 2 --wait
```

Steps are in [LIVE_RUN_HOWTO.md](LIVE_RUN_HOWTO.md).

## Audit output

```
Ashyq Qor audit, testnet, as of block 4761185: 6 rows from the viewing key
  fund: raised 0.05020000 ZEC, spent 0.03020000 ZEC, balance 0.02000000 ZEC, 2 donations
  auyl-mektep: raised 0.00000000, spent 0.00000000, balance 0.00000000
  baspana-almaty: raised 0.05020000, spent 0.03020000, balance 0.02000000
  P1 [approved] yes 0.03000000 (1) no 0.02000000 (1) spent 0.03010000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 6 rows
  PASS  fund raised = campaigns + unassigned: 5020000 = 5020000 zat
  PASS  balance = raised - spent: 5020000 - 3020000 = 2000000 zat
  PASS  P1 tally = sum of counted votes: yes 3000000 no 2000000 zat
  PASS  P1 one counted vote per donor code: 2 counted
  PASS  P1 spends backed by the vote: none flagged
  PASS  P1 text pinned on chain: anchor at 4760906
  PASS  incoming pools are counted, none dropped: ironwood 5020000 zat

flagged spends: 0; counted spends: 1

$ python -m tools verify --zecd --fund <fund file>
Ashyq Qor audit, testnet, as of block 4761185: 6 rows from the viewing key
  fund: raised 0.05020000 ZEC, spent 0.03020000 ZEC, balance 0.02000000 ZEC, 2 donations
  auyl-mektep: raised 0.00000000, spent 0.00000000, balance 0.00000000
  baspana-almaty: raised 0.05020000, spent 0.03020000, balance 0.02000000
  P1 [approved] yes 0.03000000 (1) no 0.02000000 (1) spent 0.03010000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 6 rows
  PASS  fund raised = campaigns + unassigned: 5020000 = 5020000 zat
  PASS  balance = raised - spent: 5020000 - 3020000 = 2000000 zat
  PASS  P1 tally = sum of counted votes: yes 3000000 no 2000000 zat
  PASS  P1 one counted vote per donor code: 2 counted
  PASS  P1 spends backed by the vote: none flagged
  PASS  P1 text pinned on chain: anchor at 4760906
  PASS  incoming pools are counted, none dropped: ironwood 5020000 zat

PASS: 8/8 checks
AUDIT PASS
```

## The same wallet today: one re-pin flag

The fund2 wallet was reused after this run: a later attempt re-proposed P1 for `baspana-almaty` with a later deadline and sent a second anchor for it, `AQ1|baspana-almaty|PROP|P1|602a6f34…` (tx `4881dd5f61bb…`, block 4762011), then ran a round on `auyl-mektep` (P2, P3). The rule is that the **first** anchor of a proposal id binds its text and the deadline inside it (`370c3387…` at 4760906, the text above); a later anchor with the same id is a re-pin, ignored and reported on its own line. So an audit of the live wallet today, with the run-2 text of P1 and the later P2 and P3, shows one FAIL, the re-pin, and nothing else. A fund file that publishes the re-pinned P1 text instead also fails "P1 text pinned on chain" (it is not the text donors voted on) and flags the run-2 spend as `before_deadline` against the re-pinned deadline: the audit does not accept the later text.

```
$ python -m tools verify --zecd --fund <run-2 P1 text + P2, P3 of the later round>
Ashyq Qor audit, testnet, as of block 4762899: 23 rows from the viewing key
  fund: raised 0.06960000 ZEC, spent 0.03590000 ZEC, balance 0.03370000 ZEC, 9 donations
  auyl-mektep: raised 0.01440000, spent 0.00540000, balance 0.00900000
  baspana-almaty: raised 0.05020000, spent 0.03030000, balance 0.01990000
  P1 [approved] yes 0.03000000 (1) no 0.02000000 (1) spent 0.03010000
  P2 [approved] yes 0.01000000 (1) no 0.00400000 (1) spent 0.00520000
  P3 [approved] yes 0.01000000 (1) no 0.00000000 (0) spent 0.00000000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 23 rows
  PASS  fund raised = campaigns + unassigned: 6960000 = 6960000 zat
  PASS  balance = raised - spent: 6960000 - 3590000 = 3370000 zat
  PASS  P1 tally = sum of counted votes: yes 3000000 no 2000000 zat
  PASS  P1 one counted vote per donor code: 2 counted
  PASS  P1 spends backed by the vote: none flagged
  PASS  P1 text pinned on chain: anchor at 4760906
  FAIL  P1 pinned once: P1 re-pinned with different text at block 4762011 (4881dd5f61bb): ignored, the first pin binds
  PASS  P2 tally = sum of counted votes: yes 1000000 no 400000 zat
  PASS  P2 one counted vote per donor code: 2 counted
  PASS  P2 spends backed by the vote: none flagged
  PASS  P2 text pinned on chain: anchor at 4762191
  PASS  P3 tally = sum of counted votes: yes 1000000 no 0 zat
  PASS  P3 one counted vote per donor code: 1 counted
  PASS  P3 spends backed by the vote: none flagged
  PASS  P3 text pinned on chain: anchor at 4762191
  PASS  incoming pools are counted, none dropped: ironwood 6960000 zat

FAIL: 16/17 checks
```
