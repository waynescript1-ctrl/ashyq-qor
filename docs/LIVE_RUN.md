# Live run

Transactions of the live scenario (`infra/live.py`), as the fund's watch-only wallet sees them. Amounts in ZEC; memos are what the fund's viewing key decrypts.

## testnet, recorded 2026-12-17T10:55:30+00:00

first live testnet run, 17 Dec 2026

| step | txid | height | ZEC | memo |
|---|---|---|---|---|
| donation | [`2d1815b963b03af3…`](https://testnet.cipherscan.app/tx/2d1815b963b03af3251beba075cd4afdd162329f2817b51a73fa4f3993fa5ae7) | 4755126 | 0.06000000 | `AQ1\|baspana-almaty\|QMG4K8YH\|for the shelter` |
| donation | [`66576fd94f8fe538…`](https://testnet.cipherscan.app/tx/66576fd94f8fe5385ea29ab0a10760448bf0b64308924a92e1ba5721e7bbe25d) | 4755131 | 0.03000000 | `AQ1\|baspana-almaty\|13H42PX3\|` |
| anchor | [`44d409c6196ce773…`](https://testnet.cipherscan.app/tx/44d409c6196ce7736af1c1a0aec0299ee82b42886a22b633844bc5fa6cda6b4d) | 4755138 | fee only | `AQ1\|baspana-almaty\|PROP\|P1\|a76fb4c96cbea960b1148f31fb561c4dfcf3b95940555c3b02991506e5d498ed` |
| vote | [`e518f53b3bd5f91a…`](https://testnet.cipherscan.app/tx/e518f53b3bd5f91ad1589fa3411110b540b8804dd00e86157d259c482e0488e0) | 4755141 | 0.00010000 | `AQ1\|baspana-almaty\|VOTE\|P1\|QMG4K8YH\|yes\|0.RC0TFK1BN1CNDK4G` |
| vote | [`eaab1ae4f4d21b4b…`](https://testnet.cipherscan.app/tx/eaab1ae4f4d21b4ba0b62f9679ef5b5681a25e1033ad651092c2c051ddcda5bd) | 4755146 | 0.00010000 | `AQ1\|baspana-almaty\|VOTE\|P1\|13H42PX3\|no\|0.V1T9QMMHSSZ1CHWK` |
| spend | [`93ab1049b22a2d33…`](https://testnet.cipherscan.app/tx/93ab1049b22a2d333e3a6fe555d54f0c58bbcb55ae6018ee2d800792eb75d3e0) | 4755292 | 0.05000000 | `AQ1\|baspana-almaty\|OUT\|P1\|invoice 12, 30 kg dry food` |

Tally at height 4755296:

- P1 `baspana-almaty`: **approved**, yes 0.06000000 / no 0.03000000 ZEC, spent 0.05010000 of 0.20000000, deadline 4755289, anchor `44d409c6196ce773…`

