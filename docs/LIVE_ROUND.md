# A ZIP 1016 round on public testnet, 19 Dec 2026

One grant round under the `zip1016` rule ([GOVERNANCE_FIT.md](GOVERNANCE_FIT.md#zip-1016-in-small)), run on
the public Zcash testnet with our own wallets: the fund2 wallet (spending key), its watch-only wallet watch2,
and the shared donor wallet. Every step below is a mined transaction; the recount is
`python -m tools quarterly` over an export of the watch-only wallet, and it ends `AUDIT PASS 14/14`.

The proposals, the veto reason and the milestone report are test texts written for this round: no books
or whiteboard changed hands. The two donors are labels of our own donor wallet, and the grant went to an
address of that same wallet. What the round shows is that the rules work on real chain rows, not that a
community used them.

## The rules of the round

Campaign `auyl-mektep`, rule `zip1016` (`Zip1016Rule(quorum_zat=500000, review_until=4762197)`):

| ZIP 1016 | This round |
|---|---|
| Proposals are public for 30 days before voting | Anchored at block 4762191; votes mined at or below block 4762197 do not count (`voted_before_review_end`). Eight blocks instead of 30 days, so the round fits in under an hour |
| Absolute quorum (420,000 ZEC on mainnet) | 0.005 ZEC of donor weight (yes + no + abstain) |
| Simple majority | Yes weight above no weight |
| Key-Holder Organizations can veto | The fund sends `AQ1\|slug\|VETO\|P<n>\|<sha256 of the reason>` from its spending key |
| Milestones; a missed one can trigger a new vote | P2 has two milestones; M1 has `due_height` 4762275 in the anchored text; the fund pins the report with `AQ1\|slug\|RPT\|P2\|M1\|<sha256>` |
| Finality | A spend is allowed only from deadline + 10 blocks (4762225) |
| ZIP 1014 quarterly report | `python -m tools quarterly` over the blocks of the round |

One deadline for both proposals: 4762215. The rule's two numbers were chosen before the anchors and
recorded with each anchor step by `infra/live.py propose --review-until --quorum-zat`; they are not inside the
anchored text (the proposal format has no field for a campaign rule), so they are published here.

## Steps and transactions

Links go to the testnet explorer. Heights are where the watch-only wallet saw each transaction mined.

| # | Step | Command | txid | Height | Memo |
|---|---|---|---|---|---|
| 1 | Donor C gives 0.01 TAZ | `live.py donate --donor C --amount 0.01 --slug auyl-mektep` | [252ad922…](https://testnet.cipherscan.app/tx/252ad922cffba4b9a71d9716abb3e26c4815c9b6f7cf9bfa821afb37a2805cc4) | 4762190 | `AQ1\|auyl-mektep\|77S25X98\|round Q4: school books` |
| 2 | Donor D gives 0.004 TAZ | `live.py donate --donor D --amount 0.004 --slug auyl-mektep` | [1c5042f1…](https://testnet.cipherscan.app/tx/1c5042f10a381e4c079f8a1b3528c922be2a27d8ef03b8884e05754814ec238e) | 4762190 | `AQ1\|auyl-mektep\|5C9FFBD9\|` |
| 3 | Anchor P2 "4 books with delivery", 0.012 ZEC, M1 + M2 | `live.py propose --draft 2 --deadline-height 4762215 --review-until 4762197 --quorum-zat 500000` | [cb7259d4…](https://testnet.cipherscan.app/tx/cb7259d4312dbfa51e10735d7d3ab6eafeadaf63ec28630abdace1897c147e4c) | 4762191 | `AQ1\|auyl-mektep\|PROP\|P2\|0a9ab84f…edb65c` |
| 4 | Anchor P3 "A whiteboard for the classroom", 0.008 ZEC | same with `--draft 3` | [f64f68f8…](https://testnet.cipherscan.app/tx/f64f68f81a43ae9d963a8ca87959049ecfcd77ecfd18092a7c64822d4b1e22fe) | 4762191 | `AQ1\|auyl-mektep\|PROP\|P3\|70eff649…1f06e4` |
| 5 | D votes yes on P2 inside the review window | `live.py vote --donor D --proposal 2 --choice yes` | [36eba404…](https://testnet.cipherscan.app/tx/36eba40447e1a363bebb77fdfdf4b16083a5fdfece979fa0c941aad316bbe130) | 4762195 | `…\|VOTE\|P2\|5C9FFBD9\|yes\|0.…` |
| 6 | C votes yes on P2 | `live.py vote --donor C --proposal 2 --choice yes` | [d39ca6eb…](https://testnet.cipherscan.app/tx/d39ca6eb89d3cd81f9f7e4fae0ecc21eb91821ff7e3e4ff79df2eb3b6037339e) | 4762202 | `…\|VOTE\|P2\|77S25X98\|yes\|0.…` |
| 7 | D votes no on P2 after the window | `live.py vote --donor D --proposal 2 --choice no` | [0c12573f…](https://testnet.cipherscan.app/tx/0c12573f6ebbd07be2c94ca42f67e47056775d47ad4305290c027ba13cc174dd) | 4762203 | `…\|VOTE\|P2\|5C9FFBD9\|no\|1.…` |
| 8 | C votes yes on P3 | `live.py vote --donor C --proposal 3 --choice yes` | [236f9e0c…](https://testnet.cipherscan.app/tx/236f9e0ca7f92fe9d247802a14fbad6111f53b6563061a53b3a5f35817ffc377) | 4762203 | `…\|VOTE\|P3\|77S25X98\|yes\|1.…` |
| 9 | The fund vetoes P3 | `live.py veto --proposal 3 --reason "…"` | [6725d535…](https://testnet.cipherscan.app/tx/6725d53544a9d15c503c8039ab250bb05849656dabb4a44aa1d6c507e0407ea0) | 4762206 | `AQ1\|auyl-mektep\|VETO\|P3\|0217fd75…07f4584` |
| 10 | Spend under P3 | `live.py spend --proposal 3 … --zip1016 500000:4762197` | refused, nothing sent (`status is vetoed`) | | |
| 11 | Grant P2 M1, 0.005 TAZ to the recipient | `live.py spend --proposal 2 --milestone 1 --amount-zat 500000 --zip1016 500000:4762197` | [f2c258be…](https://testnet.cipherscan.app/tx/f2c258be6e43920475ad4f39f5b7f05a56fffca407da894d4d70f070c9e106ca) | 4762234 | `AQ1\|auyl-mektep\|OUT\|P2\|M1\|invoice 7: first 2 books` |
| 12 | The fund pins the M1 report | `live.py report --proposal 2 --milestone 1 --report "…"` | [f0d23c28…](https://testnet.cipherscan.app/tx/f0d23c28b8387b72c64508c57c916a2334d58e4d6f06bedc9afd3a5084d294ea) | 4762235 | `AQ1\|auyl-mektep\|RPT\|P2\|M1\|ed10624d…424664` |

All `live.py` commands ran with `--net testnet --wallet-set run2 --api none`. Eleven transactions, from block
4762190 to 4762235, about 25 minutes of chain time.

The texts behind the hashes:

- Veto reason, sha256 `0217fd7571fc1fafedc4f1ffee86b4c0dc0c776fed6e1eb6aa52bd03f07f4584`:
  "P3 vetoed by the fund: the school already received a whiteboard as an in-kind gift on 18 Dec 2026, so the purchase would duplicate it."
- M1 report, sha256 `ed10624dce1519e7480aa8ac32835fe400203f08223ebbccb3512a2067424664`:
  "P2 M1 report (test round): the shop delivered the first 2 of 4 books against invoice 7; the school signed the delivery note."

Anyone can check them: `printf '%s' "<text>" | sha256sum`.

## Result

| Proposal | Yes | No | Quorum | Status | Why |
|---|---|---|---|---|---|
| P2 | 0.010 (C) | 0.004 (D) | 0.014 of 0.005 | approved | D's first vote (block 4762195) fell inside the review window and was not counted; D's later "no" was |
| P3 | 0.010 (C) | 0 | 0.010 of 0.005 | vetoed | It passed the vote, then the fund's veto at block 4762206 set it to `vetoed`; the spend was refused |

P2 carries the flag `voted_before_review_end`: the early vote is visible to everyone, it just does not count.
M1 paid 0.0052 TAZ as the wallet shows it (0.005 to the recipient plus the fee) of its 0.006; its report was
pinned at block 4762235, before the due height 4762275, so it is not overdue. M2 was not paid.

## Quarterly report and audit

The export of the watch-only wallet (all 22 rows of the fund2 viewing key, with the round's proposals) is in
[runs/live-round.audit.json](runs/live-round.audit.json); the report from it is
[runs/live-round/quarterly-4762185-4762252.md](runs/live-round/quarterly-4762185-4762252.md) (and `.csv`).

```
$ python -m core.audit export --zecd --fund <the round's campaigns and proposals> --network testnet --out docs/runs/live-round.audit.json
docs/runs/live-round.audit.json: 22 rows at block 4762252, rows sha256 2a01224a144d94dad8cd5461b2096915f2c25a534c88f7c006de01ec210647c5

$ python -m tools quarterly --from-export docs/runs/live-round.audit.json --zip1016 500000:4762197:auyl-mektep --from 4762185 --out docs/runs/live-round
docs/runs/live-round/quarterly-4762185-4762252.md
docs/runs/live-round/quarterly-4762185-4762252.csv
blocks 4762185..4762252: 2 decisions, 5 payouts, 1 flags; AUDIT PASS 14/14
  P2: voted_before_review_end

$ python -m core.audit verify --from-export docs/runs/live-round.audit.json --require-anchor
PASS: 12/12 checks
```

The `:auyl-mektep` suffix of `--zip1016` is new: the rule applies to that campaign only, so the older
proposal P1 of `baspana-almaty` in the same fund is not judged by a rule it was never run under. The
quarterly command reruns offline from the committed export and gives the same bytes.

## What was not done

- The review window is 8 blocks and the quorum 0.005 ZEC, chosen so the round fits in an hour; ZIP 1016 asks
  for 30 days and 420,000 ZEC.
- The rule's numbers are not on chain: they are recorded with the anchor steps and in this file.
- One spending key vetoes, not several Key-Holder Organizations ([FUTURE_FROST.md](FUTURE_FROST.md)).
- The app, the page and the bot still tally with the default rules, so they show P3 as approved, not
  vetoed; the rule is applied by `tools/quarterly.py` and by `live.py spend --zip1016`.
- Milestone M2 was not paid, and no missed milestone triggered a new vote.
- The quarter is the blocks of this round, not a calendar quarter.
- Both donors and the recipient are our own wallet; no outside donor took part.
