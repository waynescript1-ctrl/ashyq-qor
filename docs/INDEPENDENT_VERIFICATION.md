# Verify without trusting our code

The fund's viewing key is public on purpose (`infra/fund.ufvk.txt`, start height `infra/fund.birthday.txt`). Three paths use it; the later ones need less of our code.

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

Explorer: CipherScan links for the transactions of the next live run: filled after the live run (`docs/LIVE_RUN.md` lists the txids once it exists). Today the audit's `report.csv` carries the link for every row it knows.

Proves: other people's code agrees with ours on the viewing-key rows. Cannot prove: anything about memo text from an explorer. Explorers show only public data: that a shielded transaction exists and at what height. Shielded amounts and memos are not visible to them; reading a memo needs the viewing key. A link is a convenience, not a proof.

## What none of this proves

The chain shows that a payment with a memo happened, when and for how much. It does not show that a receipt text is true or that the goods were bought. Publishing the key also lets everyone see every incoming payment ([TRUST.md](TRUST.md)).
