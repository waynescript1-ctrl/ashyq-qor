# Independent checks with zcash-devtool

[zcash-devtool](https://github.com/zcash/zcash-devtool) is the developer CLI of
the Zcash core team (Rust, librustzcash). Everything below was re-checked with
it on 2026-12-19, using only public data: txids, and the two viewing keys that
are already published ([`infra/fund2.ufvk.txt`](../../infra/fund2.ufvk.txt) here,
`mor/proof/sealer.ufvk.txt` in the Mör repository). No seed, no spending key, no running wallet or
node of ours was used; devtool talked to the public lightwalletd servers
`zec.rocks:443` (mainnet) and `testnet.zec.rocks:443` (its default, `-s zecrocks`).

- devtool commit: `8bb1378341765f2f0c88499a0b35581f24c905c1` (17 Dec 2026, "Merge pull request #287 from zcash/nu8_testing")
- build: WSL Ubuntu, rustc 1.100.1, `git clone https://github.com/zcash/zcash-devtool && cd zcash-devtool && cargo build --release --locked`
- crates inside: zip321 0.11.0, zcash_address 0.15.1, zcash_protocol 0.12.1, zcash_primitives 0.32.1, orchard 0.17.0
- the transcripts below are the commands as run and their output (home folder shortened to `~`)

| # | artifact | devtool command | result | transcript |
|---|---|---|---|---|
| 1 | zip321-kit, 147 conformance vectors | `python tools/devtool_compare.py` (calls `zcash-devtool inspect "<uri>"` per vector) | **PASS as a cross-check**: 132/147, exactly the same 15 vectors as our `zip321` crate 0.11.0 column; all 15 are already explained in zip321-kit `docs/CONFORMANCE.md` | [zip321-kit-conformance.txt](zip321-kit-conformance.txt) |
| 2 | mainnet sale `5161a2d6…7a2a` | `zcash-devtool inspect --lookup --network main 5161a2d699a5d9675fe9c0009a7040bcb2d60164bd5b2909ca93032aa58e7a2a` | **PASS (exists, block 3693463, V6/NU8)**. Outputs and amount: **not supported** (see below); no mainnet viewing key is published, so the 0.001 ZEC and the memo were not decrypted | [mainnet-sale-5161a2d6.txt](mainnet-sale-5161a2d6.txt) |
| 3 | Mör seal `dacf40f5…73b4` | `inspect --lookup --network test <txid>`, then view-only wallet of the sealer UFVK: `wallet init-fvk`, `sync`, `enhance`, `list-tx` | **PASS**: block 4762100, memo `MOR1\|1ae63081…0e4d` = `seals.testnet.json` | [mor-seals.txt](mor-seals.txt) |
| 4 | Mör batch seal `975cd7e7…c080` | same | **PASS**: block 4762217, memo `MOR1\|a18fde35…9f84\|B5` = root in `documents.mor-batch.json` | [mor-seals.txt](mor-seals.txt) |
| 5 | Mör seal of Ashyq Qor 2026-Q4 `85baacf9…f89d` | same | **PASS**: block 4762782, memo `MOR1\|48a672f3…c662\|B7` = `docs/seals/2026-Q4/manifest.json` and `docs/SEALING.md` | [mor-seals.txt](mor-seals.txt) |
| 6 | Ashyq Qor fund2 (live run 2, ZIP 1016 round, paid reports) | view-only wallet of the fund2 UFVK, birthday 4760773: `init-fvk`, `sync`, `enhance`, `list-tx`; plus `inspect --lookup` of the P1 anchor and the P1 spend | **PASS**: every fund2 txid in our run records ([LIVE_RUN.md](../LIVE_RUN.md), [LIVE_ROUND.md](../LIVE_ROUND.md)) is there with the recorded block and amount, and devtool decrypts every AQ1 memo (donations, PROP, VOTE, VETO, OUT, RPT, paid-report orders) | [ashyq-qor-fund2.txt](ashyq-qor-fund2.txt) |
| 7 | zip321-kit live payment `9f76e7ed…3817` (bonus, in the Mör wallet) | `list-tx` of the sealer view-only wallet | **PASS**: 0.001 TAZ to `utest179hy…`, block 4762687, memo `zip321-kit live test 2026-12-19: …` as in zip321-kit `docs/LIVE_PAYMENT.md` | [mor-seals.txt](mor-seals.txt) |

Build details and crate versions: [build.txt](build.txt).

## What devtool cannot do here

- **`inspect` does not print the Ironwood pool.** Every transaction we made is
  V6 with an Ironwood bundle (NU8). `inspect` prints transparent, Sprout, Sapling
  and Orchard bundles, but has no code for `ironwood_bundle()`, so a lookup
  shows only id, block, version and branch. Pools, outputs and memos come from
  the view-only wallet (`list-tx` prints `Output N (Ironwood)` with value and memo).
- **`inspect` cannot take a viewing key** to decrypt a single transaction; the
  only way is a view-only wallet (`wallet init-fvk --fvk <UFVK>` + `sync` + `enhance`).
  Without `enhance`, `list-tx` shows "0 memos" (compact blocks carry no memo).
- **No reason for a rejected ZIP 321 URI**: when `TransactionRequest::from_uri`
  fails, `inspect` tries other formats and ends with "String does not match
  known Zcash data formats." (exit 2).
- **"Future" memos are shown only by their first byte** (`Memo::Future(fb)`), so
  2 of the 147 vectors are compared on that byte only (it matches).
- `list-tx` marks the 0.0001 anchor/seal outputs that go to the wallet's own
  address as "(Change)" and counts "Sent 0 notes". That is the wallet's view of
  a self-send, not a difference in data.

## Where devtool disagrees with us

**Nowhere on data.** Every block height, amount, txid and memo devtool shows
matches our records. The 15 ZIP 321 vectors it fails are the ones the `zip321`
crate fails (devtool uses that crate); our docs already list each one with the
ZIP text it rests on (3 MUST breaks in the crate: `zcash:` with nothing after
it, `%ZZ` and `ab%4` in a label).

One thing devtool makes visible that is worth a look in Ashyq Qor: fund2 holds
**two `PROP|P1` anchors for baspana-almaty**, `1c397ef9…766d` (block 4760906,
hash `370c3387…ce4e2`, live run 2) and `4881dd5f…6c6d` (block 4762011, hash
`602a6f34…27b7`, the 120 kg proposal). Live run 2 attempt A failed its audit
for a reused P1 on the old fund. **Fixed since:** the first anchor of a proposal
binds and a later one is a re-pin, reported as its own FAIL line (commit `eed5c46`,
[tests/test_anchor_first_pin.py](../../tests/test_anchor_first_pin.py),
[LIVE_RUN.md](../LIVE_RUN.md#the-same-wallet-today-one-re-pin-flag)).

These devtool limits are rows D1 to D3 of [FINDINGS.md](../FINDINGS.md).
