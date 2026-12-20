# Verify without trusting our code

The viewing keys are public on purpose. There are two testnet funds: **fund 1** (run 1, `infra/fund.ufvk.txt`, start height `infra/fund.birthday.txt` = 4752783) and **fund 2** (run 2, `infra/fund2.ufvk.txt`, start height `infra/fund2.birthday.txt` = 4760773). The commands below use fund 1; for the current evidence (run 2) swap in the fund 2 files. Three paths use a key; the later ones need less of our code.

## a. Our audit command (our code, your machine)

```
python -m core.audit verify --ufvk infra/fund.ufvk.txt --birthday 4752783 --api http://127.0.0.1:8000
python -m core.audit export --zecd --api http://127.0.0.1:8000 --out snap.json
```

Proves: from the key alone, the totals, votes and balance the app shows are what the chain rows give. Cannot prove: that the audit script is right. The authors wrote it. Paths b and c exist for that.

## b. Your own watch-only wallet, compared by `crosscheck`

1. Start a fresh watch-only zecd from the same key (see [infra/README.md](../infra/README.md)): `docker compose up -d` in `infra/`. It runs `zecd init --ufvk ... --birthday ...` on first start and holds no seed. Wait until `getblockcount` reaches the chain tip.
2. Export its transactions, with the RPC password you set for it (`ZECD_RPC_PASSWORD`):

```
curl -s -u zec:$ZECD_RPC_PASSWORD --data-binary '{"jsonrpc":"1.0","id":1,"method":"z_listtransactions","params":[500,0,false]}' http://127.0.0.1:18252/ > wallet.json
python -m tools crosscheck snap.json wallet.json
```

`crosscheck` prints MATCH or MISMATCH per txid: direction, amount in zat, block height and the first 16 characters of the memo. Exit code 0 means all rows agree, 1 means a mismatch, 2 means an unreadable input. A transaction the audit lists but the wallet does not (for example dropped by a reorg) is a MISMATCH, as is one the wallet has and the audit lacks. The export holds at most 500 entries per call: raise the first number or page with the second.

Proves: a wallet that is not our server, running its own sync, sees the same transactions, amounts, heights and memo starts. Cannot prove: that zecd is right. Its code is open and shared with other wallets, but it is a third party's code, not ours. `crosscheck` reuses our row grouping of zecd entries (`core/chain_zecd.py`), so it checks the data, not our reading of it.

## c. A third-party wallet or an explorer

Wallet: import the UFVK as a watch-only wallet in Zingo, or in the Unstoppable fork (Zcash testnet debug build, see its README). The fork's Memo journal screen exports a CSV (`txid,date,direction,amount_zec,type,campaign,donor_code,memo`):

```
python -m tools crosscheck snap.json journal.csv
```

That CSV has no block height, so the height is not compared; memos of one transaction are joined, so the memo start is searched in the text.

Explorer: CipherScan links for every transaction of run 2 are in the table below and in [LIVE_RUN.md](LIVE_RUN.md). The audit's `report.csv` carries the link for every row it knows.

Proves: other people's code agrees with ours on the viewing-key rows. Cannot prove: anything about memo text from an explorer. Explorers show only public data: that a shielded transaction exists and at what height. Shielded amounts and memos are not visible to them; reading a memo needs the viewing key. A link is a convenience, not a proof.

## d. Every claimed transaction in one step

```
python -m tools txids
```

Finds every full txid the README, `docs/**/*.md` and the records in `docs/runs/` name (explorer links, `txid ...` in text, JSON fields `txid` / `txids`, CSV column `txid`; sha256 digests and block hashes are skipped), dedupes them and asks CipherScan's public API for each (`https://api.testnet.cipherscan.app/api/tx/<txid>`, mainnet: `api.mainnet.cipherscan.app`, read-only, no key). It prints the short txid, network, where it is claimed (file:line), found or not, block height and confirmations, ends with "N of M claimed transactions found on chain" and saves the result in the system temp folder (`ashyq-qor-txids-<date>.json`), so the working copy stays clean; `--record` saves it as the tracked `docs/runs/txids-<date>.json` instead. Exit code 0: all found; 1: some not found; 2: the explorer could not be asked. `--offline` needs no network: it checks the format and that every txid named in a `.md` file has an explorer link (this also runs in the tests).

Result on 20 Dec 2026: **<!--n:txids_onchain-->177 of 177 found on chain (175 testnet, 2 mainnet)<!--/n-->** (testnet: live runs 1 to 6, the live round, the paid reports, the buyer runs, the autopilot run, the FROST payout, the reload loop, the club, the Mör seals; mainnet: the paid-report sale `5161a2d6…`). Record: [runs/txids-2026-12-20.json](runs/txids-2026-12-20.json), console: [runs/txids-2026-12-20.txt](runs/txids-2026-12-20.txt).

Proves: every transaction we claim exists on chain at the stated network and height, checked by someone else's node. Cannot prove: amounts or memos (shielded; paths a to c with the viewing key do that), and it trusts CipherScan's answer; the same txids can be looked up in any other explorer or a full node's `getrawtransaction`.

## Result for run 2 (fund 2, 19 Dec 2026)

Path b, done for real, with one limit: the audit also reads from `watch2`, so this compares our parsing with zecd's own list, not two independent nodes. The wallet is `watch2` (watch-only zecd from `infra/fund2.ufvk.txt`, its own sync, RPC 127.0.0.1:18272). Its `z_listtransactions` answer is saved as [runs/live-run-2.wallet-export.json](runs/live-run-2.wallet-export.json) (public data only: the fund's viewing key shows donations, memos and heights, nothing that spends). The audit snapshot made with `python -m core.audit export --zecd --fund docs/runs/live-run-2.fund.json --require-anchor --as-of 4761185` is [runs/live-run-2.audit.json](runs/live-run-2.audit.json) (rows sha256 `c5dddfed70dbee9e5fe16c5f9563a1680c5f47bc48472c19fe57ce3e1d91686f`). Both come from the same wallet, so this proves that our row reading agrees with zecd's own listing field by field, not that two separate nodes agree; a third party can repeat path b with the key.

```
$ python -m tools crosscheck docs/runs/live-run-2.audit.json docs/runs/live-run-2.wallet-export.json
MATCH     8ddf71a246737af7 in: 3000000 zat at 4760892
MATCH     3b228a1bb30487a8 in: 2000000 zat at 4760894
MATCH     1c397ef9f40e202e out: 10000 zat at 4760906
MATCH     105bdc835cc49952 in: 10000 zat at 4760907
MATCH     1056017de2bd397f in: 10000 zat at 4760908
MATCH     f9a88a82f5b94184 out: 3010000 zat at 4761184

MATCH: 6 of 6 transactions agree
```

Offline, from the snapshot alone: `python -m core.audit verify --from-export docs/runs/live-run-2.audit.json --fund docs/runs/live-run-2.fund.json --require-anchor` gives `PASS: 8/8 checks`.

| txid | step | CipherScan |
|---|---|---|
| `8ddf71a246737af7…` | donation | [open](https://testnet.cipherscan.app/tx/8ddf71a246737af74581a2527fc017c0ecf022a9c3dc479fb1dfc65c8646a991) |
| `3b228a1bb30487a8…` | donation | [open](https://testnet.cipherscan.app/tx/3b228a1bb30487a80db58395d675ee4b8f98165ae94efe1e841b2004def80ce1) |
| `1c397ef9f40e202e…` | anchor | [open](https://testnet.cipherscan.app/tx/1c397ef9f40e202eb242600bbe1e325dc4ed31e0c6a3bd990b36f2ae076d766d) |
| `105bdc835cc49952…` | vote | [open](https://testnet.cipherscan.app/tx/105bdc835cc499525a60f5601733447e5a1c66d266ce871008ce804e729f615e) |
| `1056017de2bd397f…` | vote | [open](https://testnet.cipherscan.app/tx/1056017de2bd397f17ca6eda6d01cc6b1edc1dd805e531a2ebeac22f667e0693) |
| `f9a88a82f5b94184…` | spend | [open](https://testnet.cipherscan.app/tx/f9a88a82f5b941848f844fbb0e7063976889e974ea8494a018d5613a142b7c48) |

Run 1 (fund 1) has no such export: it was made before this check existed.

## What none of this proves

The chain shows that a payment with a memo happened, when and for how much. It does not show that a receipt text is true or that the goods were bought. Publishing the key also lets everyone see every incoming payment ([TRUST.md](TRUST.md)).
