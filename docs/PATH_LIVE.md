# The path of one donation, live on testnet

    python -m tools path --live docs/runs/path-live.json            # PASS, FAIL, SKIP or separate submission per step
    python -m tools path --live docs/runs/path-live.json --json     # the same, machine-readable

[PATH.md](PATH.md) follows a donation of the live round through the five tools from records. This page is
one donation that really went through all five on 19 Dec 2026: a person scanned the fund's link in a wallet
and paid, the fund saw it with its viewing key, reported it and sealed the report. The command above checks
it offline from [runs/path-live.json](runs/path-live.json) and the files it names; no wallet and no network.

The donation: 0.002 TAZ to `auyl-mektep`, donor code `115X5DVS`, memo `AQ1|auyl-mektep|115X5DVS|path live: one donation`.

| # | Step | Tool | What happened | Txid / block | How to re-check |
|---|---|---|---|---|---|
| 1 | link | zip321-kit | Built the fund's ZIP-321 link: a fund2 shielded address, `amount=0.002`, the memo above, label `Ashyq Qor auyl-mektep` | none (a link, not a transaction) | `python -m tools path --live docs/runs/path-live.json` (step 1: the link asks for what the chain row carries; zip321-kit's own `zip321 lint --network test` when zip321-kit is next to this repository) |
| 2 | wallet | Unstoppable Wallet, Kazakhstan edition | Scanned the link's QR code on an Android emulator and paid it | [`37dad24120f0c131…`](https://testnet.zcashexplorer.app/transactions/37dad24120f0c1317638b22f7958204b90a239588590ec3d637a3f5a96b50019), block 4763020 | Step 2: the tx is an incoming row of the fund's export with this amount and memo. That this wallet sent it is recorded in `waynescript1-ctrl/unstoppable-kazakhstan`, branch `kazakhstan-edition`, commit `82fcd5b3` (docs/HOW_WE_TESTED.md, Path step 2) |
| 3 | name | Zingo x ZNS | Opened the same link first and showed Review via Nym. Checked before paying: the fund has no ZNS name, so the address check was shown. Cancelled; Zingo sent nothing for this donation | none (a check, not a payment) | Recorded in `waynescript1-ctrl/zingo-zns-profile`, branch `zcashme-profile-check`, commit [`e38f2f65`](https://github.com/waynescript1-ctrl/zingo-zns-profile/commit/e38f2f65851a9a44ba78ee36aa2beb7ff18b256c) ([RUN-TESTNET-2026-12-19.md](https://github.com/waynescript1-ctrl/zingo-zns-profile/blob/e38f2f65851a9a44ba78ee36aa2beb7ff18b256c/docs/RUN-TESTNET-2026-12-19.md), section 1) |
| 4 | fund | Ashyq Qor | The fund2 watch-only wallet (viewing key only) shows the donation; the audit passes 4/4 and `auyl-mektep` raised 0.0164 ZEC including it; the quarterly report of blocks 4762253..4763084 holds it and ends `AUDIT PASS 4/4` | block 4763020, audit as of block 4763084 | `python -m core.audit verify --from-export docs/runs/path-live.audit.json`; `python -m core.audit receipt 115X5DVS --from-export docs/runs/path-live.audit.json`; `python -m tools quarterly --from-export docs/runs/path-live.audit.json --from 4762253 --to 4763084` (byte for byte [the committed report](runs/path-live/quarterly-4762253-4763084.md)). Online, with the fund's viewing key: `python -m tools verify --zecd --fund <fund file> --as-of 4763084` ([its output](runs/path-live.audit.txt)) |
| 5 | seal | Mör | Sealed the export, the auditor's view and the quarterly report (md, csv) as one batch, `MOR1\|0ce9dd23…\|B4`, from Mör's sealer wallet | [`664ba365f4461601…`](https://testnet.zcashexplorer.app/transactions/664ba365f4461601a49533c48dd9bf7a53108103ee2dc1b126cd7dd050a64bc7), block 4763093 | `python -m tools seal --verify --period 2026-Q4-path-live`; per file in the Mör repository: `mor verify FILE --proof PROOF` ([seals/2026-Q4-path-live](seals/2026-Q4-path-live/manifest.json)) |

The same evening the two wallets also paid the Unstoppable cashier (to the same fund2 test wallet, campaign
`dukeni-almaty`, which this fund file does not list, so the audit counts them as unassigned):
Zingo x ZNS paid invoice #8 (300 KZT) in [`7001c6198300ff77…`](https://testnet.zcashexplorer.app/transactions/7001c6198300ff7777a1cd91093ccbc73c3b1b9e8aadaff73eeaf2f2b959cde7), block 4763052,
and Unstoppable paid invoice #7 (1000 KZT) in [`29e605fdb89f5eef…`](https://testnet.zcashexplorer.app/transactions/29e605fdb89f5eefebf6276632b5f8d4491c46da255ff4fb9ee7f30fa281f137), block 4763011.
Step 4 checks both rows in the export.

## Notes

- Testnet (TAZ), not mainnet. The amounts are small on purpose.
- Step 3 is a check, not a payment. The fund has no ZNS name, so there was no name to resolve; Zingo showed the
  address check on its review screen and was cancelled. The donation was paid once, by step 2.
- Steps 2 and 3 are separate submissions. Their screenshots and run logs are in their own repositories, made on
  another machine; this repository names the commits and checks only what reaches the fund's chain rows. The
  Unstoppable record is docs/HOW_WE_TESTED.md on its kazakhstan-edition branch.
- The fund file used for step 4 lists the campaigns of fund2 and no proposals (it was reset during the day), so
  the audit shows campaign totals and the four fund-wide checks; the decisions of the live round are in
  [LIVE_ROUND.md](LIVE_ROUND.md).
- The receiving address is the one the link names. The export does not record which fund2 address received a
  row, so step 1 checks the link against the record and the row's amount and memo, not the address on chain.
- The seal shows that these files existed unchanged at block 4763093, not that they are true or complete. The
  seal list is the sealer's export; to trust nobody, check it against your own watch-only wallet of the sealer's
  viewing key (`mor verify … --ufvk-file KEY --chain zecd`).

## Tests

`tests/test_path_live.py`, offline (a socket guard): the committed record; a changed amount, a link to another
address, a name step that does not say it sent nothing, an export changed after export, an export without the
donation, a wrong campaign total, an edited quarterly report, a missing cashier payment, a changed sealed file, a
seal of another transaction and a seal before the donation all FAIL.
