# Checking a treasurer's report against the chain

A fund's treasurer writes a spending report: a table of dates, amounts, payees and purposes. Donors usually take it
on trust. `report-check` reads that report and puts every line next to the fund's real outgoing payments, the rows
its viewing key shows, so a padded line, an invented payment or a hidden one is named with its txid.

```bash
python -m tools report-check docs/examples/treasurer-report-honest.csv    # PASS, exit 0
python -m tools report-check docs/examples/treasurer-report-padded.csv    # FAIL 3 of 10, exit 1
python -m tools report-check REPORT --fund live-run-6                     # another committed run (docs/runs/<ID>.export.json)
python -m tools report-check REPORT --from-export snap.json               # any export from python -m core.audit export
python -m tools report-check REPORT --ufvk KEY --birthday H               # live: a throwaway watch-only wallet from the viewing key
python -m tools report-check REPORT --json                                # verdicts and totals as JSON
```

Recorded output of both examples: [runs/report-check-2026-12-20.txt](runs/report-check-2026-12-20.txt).

## The report

A plain CSV, a Markdown table (`.md`) or JSON (a list, or `{"lines": [...]}`), one payment per line. Column names
are matched loosely (English, Russian or Kazakh):

| Column | Needed | Example |
|---|---|---|
| `date` | no | `2026-12-19` |
| `amount` | yes | `0.0016`, `0,0016 ZEC`, `423 ₸`, `1 500 KZT` |
| `currency` | no | `ZEC`, `TAZ`, `₸`, `KZT` (or written in the amount) |
| `payee` (or `label`, `recipient`) | no | `«Жарық» дүкені` |
| `purpose` (or `description`, `memo`) | no, but it pairs equal amounts | `4 desk lamps, invoice 41` |
| `campaign` | no | `oqu-zaly-r4` |
| `txid` | no | full or at least 8 hex characters |

ZEC amounts are compared to the zatoshi. Tenge amounts are converted at the dated rate in
[runs/zec-kzt.rate.json](runs/zec-kzt.rate.json) (313,296 ₸ per ZEC, 20 Dec 2026) and match within 2 %
(`--kzt-tolerance`).

## The fund's payments

The spends come from the same rows the audit recounts (`core.audit.load_export`, which refuses a file whose
`rows_sha256` does not match its rows; or `core.auditor.throwaway_watch_wallet` with `--ufvk`). Every outgoing row
counts as a payment, with or without a memo the fund understands, except the fund's own 0.0001 ZEC notes:
proposal anchors, vetoes and milestone reports. The default is the newest committed testnet run,
`docs/runs/anon-vote.export.json`: 9 payouts, 0.046 ZEC, and 15 notes skipped. The network fee is not part of a
payment's amount.

## Verdicts

Each report line, in order:

1. If it names a txid, that payment: MATCHED when the amount fits, AMOUNT DIFFERS when not, DUPLICATE CLAIM when an
   earlier line already took it, NOT ON CHAIN when no outgoing payment has that txid.
2. Otherwise a payment of the same amount not yet claimed: MATCHED. When several have that amount, the one sharing
   the invoice or receipt number, campaign and words of the purpose wins.
3. Otherwise a payment not yet claimed for the same invoice (a shared number, or the campaign and a word of the
   purpose): AMOUNT DIFFERS, with the difference.
4. Otherwise, if such a payment was already claimed by an earlier line: DUPLICATE CLAIM.
5. Otherwise: NOT ON CHAIN.

Every payment no line claimed is UNREPORTED SPEND. A MATCHED or AMOUNT DIFFERS line shows the txid, the block and
its CipherScan link. The totals give what the report claims, what was paid, the money claimed but never paid, the
overstatement on real lines and the payments left out. Exit code 0 only when every line is MATCHED and nothing is
unreported; 1 otherwise; 2 when the report or the export cannot be read.

## The two examples

`treasurer-report-honest.csv` lists the 9 real payouts, one of them in tenge (`423 ₸` for the 0.00135 ZEC tickets):
`report lines 9: MATCHED 9`, PASS.

`treasurer-report-padded.csv` changes three things:

| Change | Verdict |
|---|---|
| invoice 41 (desk lamps) written as 0.0026 ZEC; 0.0016 was paid, tx `9901037c…` | AMOUNT DIFFERS, +0.001 ZEC |
| a new line, 0.0045 ZEC for paint, invoice 63, that was never paid | NOT ON CHAIN |
| invoice 32 (0.0011 ZEC, tx `149999e3…`) left out | UNREPORTED SPEND |

The other 7 lines are MATCHED: `FAIL: 3 of 10 items do not reconcile`, exit 1.

## Limits

- Matching without a txid is a heuristic: two payments of the same amount with no invoice number in either the
  report or the memo can be paired the wrong way round. Both are still real payments, so the totals hold; a report
  with a txid column removes the doubt.
- A report line that pays several invoices at once, or one invoice paid in two transactions, shows as AMOUNT
  DIFFERS or NOT ON CHAIN plus UNREPORTED SPEND: a person reads those lines.
- A payment's recipient address is not visible to the fund's viewing key on a shielded spend, so the payee column
  is compared only through the memo text.
- The two examples are built from testnet payouts of our own runs; no real treasurer's report has been checked yet.
- Tests: [tests/test_report_check.py](../tests/test_report_check.py).
