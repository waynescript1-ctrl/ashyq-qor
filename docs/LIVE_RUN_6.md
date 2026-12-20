# Live run 6: a club round on testnet, and a payout that needs 2 of 3 treasurers

Two things that until now ran only on DEMO DATA ran once on Zcash testnet with the project's own wallets (the fund `fund2`, its watch-only twin `watch2`, viewing key `infra/fund2.ufvk.txt`, and the shared donor wallet), 20 Dec 2026, blocks 4763995 to 4764092, audited at 4764102. Amounts in TAZ (testnet ZEC).

1. **A student club votes one member one vote on a budget.** Four members pay equal dues, vote on three budget lines, and `python -m tools club live` splits the budget from the chain rows. The page `#/club` now shows this round, labelled LIVE DATA, with the demo one click away.
2. **A payout needs a 2-of-3 FROST authorization.** `infra/live.py spend` sent the funded line's payout only with two treasurers' FROST signature over exactly that payout, and refused it without one, with one treasurer's signature and for another amount; nothing was sent for those. The audit shows the authorization next to the payout's txid.

**What FROST does here, and what it does not.** The authorization gates the payout in our software: the spend command and the audit check it. The on-chain transaction is still signed by the fund's one wallet key, so someone holding that key and bypassing the software could still pay; the audit would then show a payout without a valid authorization. Spends whose signature itself is FROST-made came later, from a separate 2-of-3 testnet account, not from this fund wallet ([FROST.md](FROST.md#on-chain-spend-2-of-3-frost-signs-the-transaction)).

## The club and the budget lines

A new campaign, `klub-r6` "Student robotics club (run 6)", in a copy of the fund file: [runs/live-run-6.fund.json](runs/live-run-6.fund.json) (no keys). Its key `club` names the campaign, the budget share (75 % of the dues) and the member labels; its key `frost` holds the treasurers' public group key and the authorization of the payout.

Members A (`TKZQ5YYG`), B (`M72ZQCFN`), C (`8H6ZKVNB`), D (`JFCWQ5GZ`): four donor codes, each with its own vote-key chain, each paying 0.001 TAZ dues. All four payments were sent from the one donor wallet: separate codes, not separate people or wallets. Equal dues give equal weight, so the fund's count by weight and the count of one member one vote are the same ballots counted the same way.

| Line | Amount | Recipient (as the proposal names it) | Deadline |
|---|---|---|---|
| P7 Robot kit | 0.002 | «Робот» дүкені | 4764072 |
| P8 Trip to a hackathon | 0.0015 | «Жол» турагенттігі | 4764075 |
| P9 Club T-shirts | 0.001 | «Тігін» ательесі | 4764078 |

Each member voted once on each line, one vote per block per member (a member's votes share one key chain: [CLUB_VOTING.md](CLUB_VOTING.md#one-thing-we-found)).

## Transactions

| # | step | txid | block | TAZ | memo |
|---|---|---|---|---|---|
| 1 | dues A | [`e323882c6afca992…`](https://testnet.cipherscan.app/tx/e323882c6afca99282151818fe6e6b370dbde6a9e2ce196a7637fa12e7d83689) | 4763995 | 0.001 | `AQ1\|klub-r6\|TKZQ5YYG\|run 6: club dues` |
| 2 | dues B | [`9e44dca6d45815f4…`](https://testnet.cipherscan.app/tx/9e44dca6d45815f4e70163e8a60fec95149560aa31387ec293bc19488b8c8948) | 4763996 | 0.001 | `AQ1\|klub-r6\|M72ZQCFN\|run 6: club dues` |
| 3 | dues C | [`991019e53be466ed…`](https://testnet.cipherscan.app/tx/991019e53be466edd0d28807a4c14405cdb4134565bcbf9c6baccc7761202c9e) | 4763998 | 0.001 | `AQ1\|klub-r6\|8H6ZKVNB\|run 6: club dues` |
| 4 | dues D | [`c5218bc35cd3c697…`](https://testnet.cipherscan.app/tx/c5218bc35cd3c69744365cbec9db85eeca39bf673f074de44c1f48cce768c920) | 4764000 | 0.001 | `AQ1\|klub-r6\|JFCWQ5GZ\|run 6: club dues` |
| 5 | anchor P7 | [`a73e5c45e51bedf0…`](https://testnet.cipherscan.app/tx/a73e5c45e51bedf02a890e1dea289727ddfc431cdd41c11b8e62663341fc0b74) | 4764005 | fee only | `AQ1\|klub-r6\|PROP\|P7\|5776d04441931a745d85…28dcc5b9` |
| 6 | anchor P8 | [`420676925b9279a2…`](https://testnet.cipherscan.app/tx/420676925b9279a27b32ec29fdc46838b5fd8dca1343b12b570ddf0b1395fe66) | 4764008 | fee only | `AQ1\|klub-r6\|PROP\|P8\|e6b0bd3063ae0e01bdb2…76c2ab8f` |
| 7 | anchor P9 | [`ff9212dae8b070d3…`](https://testnet.cipherscan.app/tx/ff9212dae8b070d345c9eaa8fdd1198033eee52891cade032307d5469f34d6e0) | 4764010 | fee only | `AQ1\|klub-r6\|PROP\|P9\|3a1dc432dd0bcbf4816d…bc5c7f9b` |
| 8 | vote A yes on P7 | [`bf3dd9bc4dc086eb…`](https://testnet.cipherscan.app/tx/bf3dd9bc4dc086eb2d0a69e49fd2d601a6468300f46bba3d3d2c1d288c0fc3ff) | 4764015 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P7\|TKZQ5YYG\|yes\|0.0YK41S0X3FKFSKCH` |
| 9 | vote B yes on P7 | [`e4055780cdb396a3…`](https://testnet.cipherscan.app/tx/e4055780cdb396a339a1aefc2041e3fd8b37df3563d186791226682521163a66) | 4764017 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P7\|M72ZQCFN\|yes\|0.JYTK05NPFGBHRR18` |
| 10 | vote C yes on P7 | [`69974a4d1fd58ca1…`](https://testnet.cipherscan.app/tx/69974a4d1fd58ca144e3ef1433e9c150ed031765c852e495fc39bf93c217c3fe) | 4764018 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P7\|8H6ZKVNB\|yes\|0.YTHS753FQ5T0KY86` |
| 11 | vote D yes on P7 | [`3394b60f4e46d6fc…`](https://testnet.cipherscan.app/tx/3394b60f4e46d6fceee4fcf4c75ee5e956958f3530b8ffc373e086addff9c014) | 4764020 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P7\|JFCWQ5GZ\|yes\|0.PYXKZCKQM5H5BRGD` |
| 12 | vote A yes on P8 | [`c7dead5b0f75bc13…`](https://testnet.cipherscan.app/tx/c7dead5b0f75bc1332ba2ae0be46beb04bd33f34d95233f47711ee982c9ab2a6) | 4764021 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P8\|TKZQ5YYG\|yes\|1.SBZRSFST41K8XWSM` |
| 13 | vote B yes on P8 | [`6d0e91a2856a226c…`](https://testnet.cipherscan.app/tx/6d0e91a2856a226c51039a4e568b92949b3837722dc91be126c17895fd3d34da) | 4764022 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P8\|M72ZQCFN\|yes\|1.YXYB0KBFKMCYYQRF` |
| 14 | vote C yes on P8 | [`daf461a045736a6d…`](https://testnet.cipherscan.app/tx/daf461a045736a6de4b85a2e4afce5586e934ee875cc75073387becfb7de8bb1) | 4764025 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P8\|8H6ZKVNB\|yes\|1.TH47C02E4PMX2AC6` |
| 15 | vote D no on P8 | [`66cfe27cbc6c0293…`](https://testnet.cipherscan.app/tx/66cfe27cbc6c0293f4d55d061277febd4562ff38b4a3c4cc744b9ebdf15bc63e) | 4764031 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P8\|JFCWQ5GZ\|no\|1.VSKX0DFJNGJJJCJJ` |
| 16 | vote A yes on P9 | [`a779c55c52fd9f09…`](https://testnet.cipherscan.app/tx/a779c55c52fd9f097b7e26bd53d6e9373d00db8a5719b230e047b5f10179ad96) | 4764032 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P9\|TKZQ5YYG\|yes\|2.W0039Z49G3CS3QE0` |
| 17 | vote B no on P9 | [`f10a3cd01f6c8981…`](https://testnet.cipherscan.app/tx/f10a3cd01f6c8981425a79b573ca12db3c7ec26ea9943c535418d947007ce44b) | 4764034 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P9\|M72ZQCFN\|no\|2.2FXW6PYPXA9D6WYW` |
| 18 | vote C no on P9 | [`18bf7c47ac2dedda…`](https://testnet.cipherscan.app/tx/18bf7c47ac2deddaf736d732782953b54e4228582a8c4c7b8fd26384f3091ca2) | 4764037 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P9\|8H6ZKVNB\|no\|2.QQ5YMDCPZ8VS2MM3` |
| 19 | vote D no on P9 | [`34f5492070ad1d36…`](https://testnet.cipherscan.app/tx/34f5492070ad1d369687291d31d02aabe657df9df76d9385bedeec1f9f9e346e) | 4764040 | 0.0001 | `AQ1\|klub-r6\|VOTE\|P9\|JFCWQ5GZ\|no\|2.17EZS56KZ1AM7Z9G` |
| 20 | payout P7, FROST 1+2 | [`1aca7bf3ca5cd67c…`](https://testnet.cipherscan.app/tx/1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518) | 4764092 | 0.0015 + fee 0.0001 | `AQ1\|klub-r6\|OUT\|P7\|invoice 61: robot kit FROST:b46da344a32cfc7e` |

Rows 1 to 4 and 8 to 19 were sent from the donor wallet, rows 5 to 7 and 20 from the fund. Row 20's chain row is 0.0016: the payment of 0.0015 plus the network fee, as a viewing key shows a payout. Full memos: [runs/live-run-6.export.json](runs/live-run-6.export.json) (`python -m core.audit export`, 88 rows at block 4764102, rows sha256 `38a61f84…2c73692738`). Every command and its output in order: [runs/live-run-6.audit.txt](runs/live-run-6.audit.txt).

## The vote and the budget split

From `python -m tools club live` (the same numbers are in [club/live.json](club/live.json), which the page reads):

```
1. Members pay their dues
  A        code TKZQ5YYG: paid 0.001 ZEC dues
  B        code M72ZQCFN: paid 0.001 ZEC dues
  C        code 8H6ZKVNB: paid 0.001 ZEC dues
  D        code JFCWQ5GZ: paid 0.001 ZEC dues
  In the club's fund: 0.004 ZEC
  Budget: 0.003 ZEC

5. Tally
  P7: approved. Yes 0.004 ZEC (4 voters), no 0 ZEC (0 voters)
  P7: one member one vote: yes 4, no 0 members: approved
  P8: approved. Yes 0.003 ZEC (3 voters), no 0.001 ZEC (1 voters)
  P8: one member one vote: yes 3, no 1 members: approved
  P9: rejected. Yes 0.001 ZEC (1 voters), no 0.003 ZEC (3 voters)
  P9: one member one vote: yes 1, no 3 members: rejected

6. Splitting the budget: approved ones, from the top by yes weight
  P7 0.002 ZEC, yes 4 members: funded
  P8 0.0015 ZEC, yes 3 members: does not fit what is left
  P9 0.001 ZEC, yes 1 members: not approved
  Budget left: 0.001 ZEC
  Payout P7 0.0015 ZEC, tx 1aca7bf3ca5cd67c…: FROST: signed by 2 of 3 treasurers (1, 2)

AUDIT PASS 21/21: totals, votes and spends agree
```

The rule is `allocate()` in `tools/club.py` ([CLUB_VOTING.md](CLUB_VOTING.md#participatory-budgeting)). P8 is approved but does not fit the 0.001 left after P7. The budget is the share of the dues only: the 0.0001 vote payments also land in the campaign (the audit's "raised 0.0052"), but they are not dues. The split is computed by the tool; the chain and the API do not enforce it, and a FROST authorization for P8 would pass the check (each payout is checked against its own proposal, not against the budget).

## The payout: refused three ways, then sent with 2 of 3

Once, before the run's payouts: `frost-keygen` ran the distributed key generation (2 of 3, `tools/frost`, frost-core `keys::dkg`) and wrote each treasurer's share to its own file in the gitignored secrets folder; only the public group key `1fe63e36452a8329…acdfe2a` went into the fund file. The three treasurers' shares sit on one computer here: this shows the check, not three people on three devices.

| When | Command | Result | Sent |
|---|---|---|---|
| tip 4764044, P7 open | `frost-sign --proposal 7 --signers 1,2` | REFUSED: treasurers sign only an approved, final proposal: P7 is open | nothing |
| tip 4764073, after P7's deadline | `frost-sign --proposal 7 --signers 1,2` | REFUSED: P7 is approved at tip 4764073, final False | nothing |
| tip 4764090 | `frost-sign --proposal 9 --signers 1,2` | REFUSED: P9 is rejected | nothing |
| tip 4764090 | `spend --proposal 7` (also with `--force`) | REFUSED: no FROST authorization | nothing |
| tip 4764090 | `frost-sign --proposal 7 --signers 1` | REFUSED by the signer: 1 signer(s), the group needs 2 | nothing |
| tip 4764090 | `frost-sign ... --signers 1 --lone`, then `spend --frost lone.json` | what one share signs alone; spend REFUSED: signed by 1 of 3 treasurers, 2 needed; the signature does not verify under the group key | nothing |
| tip 4764090 | `frost-sign --proposal 7 --signers 1,2` | `FROST:b46da344a32cfc7e` over P7, 150000 zat, «Робот» дүкені and the decision digest `d47ee624…` | |
| tip 4764090 | `spend --proposal 7 --amount-zat 140000 --frost p7-12.json` | REFUSED: the authorization is for another spend (amount_zat 150000 != 140000) | nothing |
| tip 4764090 | `spend --proposal 8 --amount-zat 100000 --frost p7-12.json` | REFUSED: proposal P7 != P8, amount, recipient and decision differ | nothing |
| tip 4764090 | `spend --proposal 7 --frost p7-12.json` | sent: row 20, memo `AQ1\|klub-r6\|OUT\|P7\|invoice 61: robot kit FROST:b46da344a32cfc7e` | 0.0015 |
| tip 4764092 | `spend --proposal 7 --amount-zat 30000 --force --frost p7-12.json` | REFUSED: another amount, and authorization b46da344a32cfc7e already paid a payout | nothing |

The message the two treasurers signed (`frost-sign` prints it before signing; each line is checked again by `spend` and by the audit):

```
ashyq-qor payout authorization v1
network: testnet
fund: klub-r6
proposal: P7
milestone: -
amount_zat: 150000
recipient: «Робот» дүкені
decision: d47ee624e60f9e6f109e80324d766b49ee6a3a6147ef0f7526f2d6fe17e4fa9e
```

The decision digest covers P7's anchored text, its anchor txid, the final status and the yes / no weight, so the authorization stops matching if the vote result were different. The recipient is the name the proposal gives; a shielded payout's address is not in the memo or the viewing key's row, so the address is not part of what is checked.

## Audit output

```
$ python -m core.audit verify --from-export docs/runs/live-run-6.export.json --require-anchor --frost docs/runs/live-run-6.fund.json
Ashyq Qor audit, testnet, as of block 4764102: 88 rows from the viewing key
  fund: raised 0.10334373 ZEC, spent 0.04235000 ZEC, balance 0.06099373 ZEC, 40 donations
  ...
  klub-r6: raised 0.00520000, spent 0.00190000, balance 0.00330000
  P7 [approved] yes 0.00400000 (4) no 0.00000000 (0) spent 0.00160000
  P8 [approved] yes 0.00300000 (3) no 0.00100000 (1) spent 0.00000000
  P9 [rejected] yes 0.00100000 (1) no 0.00300000 (3) spent 0.00000000

Invariants (chain rows only):
  PASS  rows are unique (txid, direction): 88 rows
  PASS  fund raised = campaigns + unassigned: 10334373 = 10334373 zat
  PASS  balance = raised - spent: 10334373 - 4235000 = 6099373 zat
  ...
  PASS  P7 tally = sum of counted votes: yes 400000 no 0 zat
  PASS  P7 one counted vote per donor code: 4 counted
  PASS  P7 spends backed by the vote: none flagged
  PASS  P7 text pinned on chain: anchor at 4764005
  ...
  PASS  incoming pools are counted, none dropped: ironwood 10334373 zat
offline: export of testnet at block 4764102, rows sha256 38a61f8496a26c2c4b20584e20ed3d2b2bf2d198845accf4feb8cc2c73692738

the export holds no app answers: only the invariants were checked

FROST: each payout of klub-r6 and its authorization (group key 1fe63e36452a8329…):
  PASS  P7 payout authorized by FROST 2 of 3: tx 1aca7bf3ca5cd67c44e5b1812caa5db7128714680b03b08b6c0f162da0267518 block 4764092 150000 zat + fee 10000, FROST:b46da344a32cfc7e by 2 of 3 treasurers (1, 2)

PASS: 21/21 checks
```

Full output (all 21 lines): [runs/live-run-6.audit.txt](runs/live-run-6.audit.txt). The same command against the watch-only wallet (`--zecd`) gave PASS 21/21 as well, just before the export. The FROST line recomputes the RedPallas verification in Python from the published authorization (randomizer, signature, message) and the fund's group key; it needs no Rust. A viewing key shows a payout as payment plus fee, so the line accepts up to 50 000 zat (the ZIP 317 headroom the spend command keeps) above the authorized amount and prints the difference as the fee.

## What this run did not show

- An on-chain FROST spend: the transaction was signed by the fund's one wallet key ([FROST.md](FROST.md)).
- Separate devices: the key generation ran the three parties in one process and the shares are three files on one computer.
- Separate people: the four members are four donor codes paid from one donor wallet.
- The budget split on chain: `allocate()` is a tool, not a rule of the chain or the API.

## Cost

0.0020 TAZ in fees for 20 transactions (donor 16, fund 4). The rest moved between the project's own wallets: 0.0052 from the donor wallet into the fund (dues 0.004 and twelve 0.0001 vote payments), 0.0015 back from the fund to a donor-wallet address as the payout. The donor wallet went from 0.0844 to 0.0791 TAZ (0.0053), the fund from 0.05769373 to 0.06099373; within the 0.01 set for the run.

## Commands

The new commands of [infra/live.py](../infra/live.py) (`frost-keygen`, `frost-sign`, `spend --frost`) and `python -m tools club live`, tested on fake wallets with a pure-Python stand-in for the signer in [tests/test_live_run6.py](../tests/test_live_run6.py); the real signer is tested in [tests/test_frost_auth.py](../tests/test_frost_auth.py).

```
L="python infra/live.py --wallet-set run2 --api none --fund-file docs/runs/live-run-6.fund.json --state infra/secrets/live-run-6-testnet.json"
for d in A B C D; do $L donate --donor $d --amount 0.001 --slug klub-r6 --note "run 6: club dues"; done
for p in 7 8 9; do $L propose --draft $p --blocks 70; done
$L vote --donor A --proposal 7 --choice yes   # each member once on P7, P8 and P9, choices as in the table
$L frost-keygen --dir infra/secrets/frost-run6 --campaign klub-r6
$L frost-sign --proposal 7 --signers 1,2 --dir infra/secrets/frost-run6 --out infra/secrets/run6-auth/p7-12.json
$L spend --proposal 7 --receipt "invoice 61: robot kit" --frost infra/secrets/run6-auth/p7-12.json
python -m core.audit export --zecd --fund docs/runs/live-run-6.fund.json --out docs/runs/live-run-6.export.json
python -m core.audit verify --from-export docs/runs/live-run-6.export.json --require-anchor --frost docs/runs/live-run-6.fund.json
python -m tools club live --lang kk          # or ru, en; writes docs/club/live.json
```
