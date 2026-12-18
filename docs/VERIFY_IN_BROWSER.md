# Check an auditor pack in the browser

Open `#/verify` (nav link "Pack", or the link on the audit page). Pick or drop the pack that
`python -m tools export <slug>` wrote (the zip, or `--format json`). Nothing else is needed.

- Hashes are recomputed with the browser's Web Crypto (SHA-256), the same steps as
  `python -m tools export --verify`: file list, sha256 of each file against `manifest.json`,
  totals re-derived from `ledger.csv`, `balance_check.json`, `proposals.csv`.
- The result shows pass or fail, the first divergence (file, and for a ledger row its line and field),
  and counts of donations, votes and spends.
- Zip files are read with the browser's own `DecompressionStream`; no library, no upload, no network call.
- "Try the sample pack" loads `web/sample-pack.json` (one demo campaign, 13 KB); "Tampered sample" changes
  one amount in it and must fail. Both work offline, also in `python -m tools snapshot` (the sample is inlined
  in `snapshot-data.js` because `file://` forbids fetching a sibling file).

What it does not prove: it does not read the chain. A pack is only as good as the chain data it was made
from; it shows that the files are unchanged and that the totals follow from the rows. To compare with the
chain, run `python -m core.audit verify` with the fund's viewing key.

Code: `web/verify.js`. Tests: `tests/verify_vectors.json` is used by `tests/test_verify_in_browser.py`
(Python `verify_pack`) and by `tests/verify_check.js` (run through node), so both give the same lines.
