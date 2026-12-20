# Grant escrow: a milestone held in a 2-of-3 FROST safe, an arbiter drawn by lot

**What it is:** the fund (payer), the grantee (payee) and an arbiter seat hold the three shares of one FROST
RedPallas key. The milestone money sits in that key's shielded address, the safe; no single key can spend it.

- **Release:** the fund and the grantee sign together (seats 1 and 2), and the milestone is paid.
- **Dispute:** one party opens a dispute with a memo that names a block height not mined yet. The arbiter is drawn
  by lot from a pool of reviewers with that block's hash. Only then does the drawn reviewer take seat 3 and sign,
  with one of the parties, the ruling: pay the grantee or refund the fund.

The idea comes from [ZBOND](https://github.com/c00lca75/zbond) (MIT / Apache-2.0): private escrow between strangers,
a 2-of-3 FROST safe made by buyer, seller and an arbiter seat, the arbiter drawn from a future Zcash block hash.
We read its README for the approach; no code is copied. Here it is the payout side of a fund: a grant milestone
instead of a purchase, the reviewers of the fund instead of a network of staked arbiters.

## On chain, 20 Dec 2026 (testnet)

Safe `grant-escrow-1`: a fresh 2-of-3 group (DKG, `tools/frost_spend keygen`), group key `ce12613e…c317`,
address `utest1v62evqkpv67qr55urrf5l23h64cqjt5luupmrtl5vn4ystm8tp4n76j7d34h92n9pxtkg9eg2x3n05hd344wjslsyxxv9q6pjglgczd8`.
Seats: 1 fund, 2 grantee, 3 arbiter. Two milestones of 20 000 zat.

| Step | txid | block | signed by |
|---|---|---|---|
| Fund the safe: 60 000 zat, memo with the terms | `760d9ec5c5ca067fb0af5682dfa9ab4702f50026f817074b0f2a87b7922af53b` | 4765938 | the donor wallet (zecd), standing in for the fund |
| M1 release: 20 000 zat to the grantee | `096d93d6b7dba2a45cf077ad892931561a171653818db664b37c4f26b0fb0f60` | 4765942 | FROST, seats 1 (fund) + 2 (grantee) |
| M2 dispute opened: memo `...|DISPUTE|M2|...|draw=4765944` | `1b4c6447df04c38cf65fc64982787f1bc13a67986d7b966568b9e58ec6045484` | 4765942 | the donor wallet; tip was 4765938 when the height was fixed |
| M2 dispute payout: 20 000 zat refunded to the fund | `a1ba5f2e37a365bb15cfc07648c64c0427d9e024f55e234156b585bddae51558` | 4765949 | FROST, seats 3 (drawn arbiter `R7YB4W3J`) + 1 (fund) |

Fees: 2 000 zat per FROST spend, 10 000 zat per donor send. 16 000 zat stay in the safe.

**The draw.** Pool: the three reviewer codes of [live run 3](LIVE_RUN_3.md) (`9BYZHHGV`, `R7YB4W3J`, `GW11N613`).
Draw block D = 4765944, named in the dispute memo mined at 4765942, so D was fixed before it existed. Hash of
block 4765944: `00000cb74bb48b97571870003c2daef1efe6abc3f2b67180e71b48525f22fa7a`. Same rule as the reviewer draw
of [REVIEW_DRAW.md](REVIEW_DRAW.md) (`core.draw.draw_reviewers`, k = 1, slug `grant-escrow-1`, proposal 2): each
code gets `sha256("ashyq-qor/review-draw/1|<hash>|grant-escrow-1|P2|<code>")`, the lowest is drawn.

```
python -m tools frost escrow draw --hash 00000cb74bb48b97571870003c2daef1efe6abc3f2b67180e71b48525f22fa7a
  DRAWN  R7YB4W3J  ... = 113e5eaa6d608bd65afc0e6339d2128bd699f75cc7a7066c57ea1f4c73ee03b1
         GW11N613  ... = 6e875d4ca7c55b31ea8d978c816da669d8cdb917437c289598b8bda8b89a89f5
         9BYZHHGV  ... = e7b2baaa5e5ae1639b63f8cb2babe5b242fa7aef88d5b1cc972531e7b61fdf24
arbiter for grant-escrow-1 M2: R7YB4W3J
```

## Check it

```
python -m tools frost escrow check            # offline: 12/12 checks on the record and both receipts
python -m tools frost escrow check --online   # also asks zecd for the hash of block 4765944: 13/13
python -m tools frost spend-check             # both escrow spends among the FROST spends: 4/4
python -m pytest -q tests/test_escrow.py
```

Record: [runs/frost-escrow-testnet.json](runs/frost-escrow-testnet.json). Spend receipts, with the sighash,
`alpha` and the FROST signature, and the mined bytes: [runs/frost-spend-testnet-escrow-1.json](runs/frost-spend-testnet-escrow-1.json),
[runs/frost-spend-testnet-escrow-2.json](runs/frost-spend-testnet-escrow-2.json) (`*.rawtx.hex` next to them).
`core/escrow.py` checks: each payout's `rk = ak + [alpha]G` and its signature are bytes of the mined transaction
and verify (pure Python, `core.frost_spend`); every receipt names the safe's group key; a release is signed by
seats 1 and 2, a dispute payout by seat 3 and one party; the dispute memo was mined below the draw height; the
arbiter recomputes from the hash; the dispute payout was mined after the draw block; payouts with fees do not
exceed what went into the safe. The tests change each of these and see the check fail.

Run it again with your own coins: `python -m tools frost escrow spend keygen | init | sync | send --to ADDR --zat N
--signers 1,2` (shares in `infra/secrets/frost_escrow`, gitignored).

## What is proven, what is not

Proven:

- The chain accepted two spends from the safe whose only authorization is a signature of the 2-of-3 group:
  one by fund + grantee, one by arbiter seat + fund. No single spending key exists for the address.
- The draw height was in a memo mined two blocks before that height; the arbiter follows from the block hash by a
  public rule anyone recomputes.

Not proven, or not done:

- **All three shares were on one machine.** The DKG ran its three parties in one process and the same computer
  signed for every seat. With real parties, each runs its part on its own device, and seat 3 is handed over only
  after the draw (ZBOND seals it to validators until then; we do not do that yet).
- The drawn code `R7YB4W3J` is a reviewer code from run 3; the reviewer did not sign from their own device and gave
  no written reasoning. The ruling (refund) was chosen for the demo.
- The memos are encrypted on chain; their text in the record is what we sent. Holders of the safe's or the donor's
  viewing key can read them; the public cannot. The draw height's "fixed in advance" rests on that memo.
- The offline check trusts the recorded block hash; `--online` compares it with a node, or use an explorer.
- The 1 000 zat note sent with the dispute memo is not counted by the safe's wallet (16 000 zat left, not 17 000);
  not investigated.
- The grantee and the fund's refund address are fresh addresses of our donor wallet, standing in for two wallets.
- Testnet only; no stake or fee for the arbiter, no appeal.

Compared with ZBOND: [COMPARE_ZBOND.md](COMPARE_ZBOND.md).
