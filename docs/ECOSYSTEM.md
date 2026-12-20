# Five tools, one path

Five small tools follow one donation from the payment link to a sealed report. Each works alone; together they
are the path of [FUTURE.md](FUTURE.md) and [PATH.md](PATH.md), built on one idea:
[ACCOUNTABLE_PRIVACY.md](ACCOUNTABLE_PRIVACY.md). Two of them are separate submissions that live in their own
repositories; this page names them and does not claim their work. On the site: `#/ecosystem`.

## The five tools, in path order

| # | Tool | What it proves | Where |
|---|---|---|---|
| 1 | **zip321-kit**: a strict ZIP 321 payment-link toolkit (library, CLI, offline page, 147 conformance vectors) | A `zcash:` link means exactly the amount, memo and recipient shown, before anyone pays | [waynescript1-ctrl/zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) (sister repository; page: [zip321-kit.pages.dev](https://zip321-kit.pages.dev/)) |
| 2 | **Unstoppable KZ**: Unstoppable Wallet, Kazakhstan edition (Android fork) | A wallet can show a Kazakh interface and tenge prices, and its Receive screen builds a ZIP 321 request with an AQ1 memo | [waynescript1-ctrl/unstoppable-kazakhstan](https://github.com/waynescript1-ctrl/unstoppable-kazakhstan) (separate submission) |
| 3 | **Zingo × ZNS**: Zingo with a name check | Before a payment to a Zcash name, the wallet shows that name's public Zcash.me profile and whether it is verified (unit-tested, not run on a device) | [waynescript1-ctrl/zingo-zns-profile](https://github.com/waynescript1-ctrl/zingo-zns-profile) (separate submission) |
| 4 | **Ashyq Qor**: this repository, a public fund with hidden givers, donor votes, an audit and paid AI reports | Every coin in and out, every vote and its rule, recomputed by anyone from a published viewing key; the paid service's own books | [README.md](../README.md), [LIVE_RUN.md](LIVE_RUN.md), [OVERPAY.md](OVERPAY.md) |
| 5 | **Mör**: private file seals on Zcash | These exact bytes existed no later than a block, sealed by the holder of a published viewing key; one proof per document of a batch | [waynescript1-ctrl/mor](https://github.com/waynescript1-ctrl/mor) (sister repository; page: [mor-seal.pages.dev](https://mor-seal.pages.dev/)) |

What each does **not** prove is on the same line of [PATH.md](PATH.md#the-steps).

## What flows between them

```
zip321-kit ── zcash: link, memo = base64url(AQ1 memo) ──▶ wallet (Unstoppable KZ: tenge, AQ1 on Receive)
                                                              │  name → address, checked first (Zingo × ZNS)
                                                              ▼
                                         shielded payment with an AQ1 memo to the fund
                                                              │
Ashyq Qor  ◀── rows a viewing key shows ──────────────────────┘
   ├─ ledger, tally, audit ──▶ ashyq-qor-export/1 (rows + rows_sha256), quarterly report
   ├─ paid reports: AQ1 RPT / BRF / ZCG memo in, report out ──▶ ashyq-qor-books-public/1
   └─ spend receipt may name a seal: AQ1|slug|OUT|P1|M1|MOR1:<txid>:<commitment> …
                                                              │
Mör  ◀── the export, the reports, the books (files) ──────────┘
   └─ MOR1|<merkle root>|B<n> in one transaction ──▶ mor-proof/1 per document
```

1. **Link.** The fund's page builds a ZIP 321 link whose memo is the AQ1 donation memo ([core/zip321.py](../core/zip321.py)).
   `python -m tools path` checks the fund's link for the recorded donation with zip321-kit, when zip321-kit is
   next to this repository ([PATH.md](PATH.md#where-the-sister-tools-come-from)).
2. **Wallet.** Unstoppable KZ makes the same kind of request on its Receive screen: an AQ1 memo in a ZIP 321 link,
   prices in tenge ([tools/path.py](../tools/path.py), `SEPARATE`). Two pull requests to Unstoppable Wallet keep the
   memo of such links: [#10080](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10080),
   [#10081](https://github.com/horizontalsystems/unstoppable-wallet-android/pull/10081) (open).
3. **Name.** Zingo × ZNS resolves a Zcash name to its address and shows its profile before paying. No Ashyq Qor
   fund has a Zcash name yet, so this step is not run on the recorded donation ([PATH.md](PATH.md#the-steps), step 3).
4. **Fund.** The fund's watch-only wallet sees the payment and its memo; the audit recounts everything from those
   rows and writes the export. A paid report is ordered with a service memo and listed in the public books.
5. **Seal.** Mör seals the export, the quarterly report and the paid-report books in one batch; each document gets
   a proof. A fund's milestone payout can name a sealed report in its receipt, and the optional rule
   `milestone_needs_seal` checks it offline ([SEALED_MILESTONES.md](SEALED_MILESTONES.md)).

The recorded example of all five steps: donation txid `252ad922…05cc4` (block 4762190), seal txid
`975cd7e7…c080` (block 4762217), both on testnet; `python -m tools path` checks it offline.

## Shared formats

Every memo and file that crosses from one tool to another, in one place. The authoritative text is the one linked;
if this table and the spec disagree, the spec wins.

### Memos (UTF-8 text in the 512-byte memo field, ZIP 302)

| Format | Shape | Written by | Read by | Spec | Test vectors |
|---|---|---|---|---|---|
| AQ1 donation | `AQ1\|<slug>\|<CODE>\|<note>` (8-character Crockford donor code; the last `\|` is always written) | donor's wallet, from the fund's link | Ashyq Qor | [ZIP draft, grammar](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#grammar-canonical-form-written-by-senders) | [ZIP draft, test vectors](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#test-vectors) (`aq1-encode`, `aq1-parse`), [tests/test_zip_draft_vectors.py](../tests/test_zip_draft_vectors.py) |
| AQ1 spend | `AQ1\|<slug>\|OUT\|[P<id>\|[M<n>\|]]<receipt>` | the fund's own wallet | Ashyq Qor audit | same | same, and `memo-milestone` in [tests/test_memo_vectors.py](../tests/test_memo_vectors.py) |
| AQ1 vote | `AQ1\|<slug>\|VOTE\|P<id>\|<CODE>\|yes\|no\|abstain\|<level>.<key>` (one of the three words) | donor's wallet | Ashyq Qor tally | same | `aq1-encode`, `aq1-votekey`, `memo-vote-choice` |
| AQ1 anchor | `AQ1\|<slug>\|PROP\|P<id>\|<sha256 hex>` | the fund, to itself | Ashyq Qor | [ZIP draft, proposals and anchors](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#proposals-and-anchors) | `aq1-digest` |
| AQ1 delegation | `AQ1\|<slug>\|DELEG\|<CODE>\|<CODE or none>\|<level>.<key>` | donor's wallet | Ashyq Qor tally (optional rule) | ZIP draft, grammar | `memo-deleg` |
| AQ1 reviewer | `AQ1\|<slug>\|REVIEW\|…`, `RCOMMIT`, `RREVEAL` | reviewer's wallet | Ashyq Qor (optional rule `review_draw`) | ZIP draft, grammar; [REVIEW_DRAW.md](REVIEW_DRAW.md) | `memo-review`, [tests/test_review_draw.py](../tests/test_review_draw.py) |
| AQ1 RPT (paid report) | `AQ1 RPT <slug> <kk\|ru\|en> <nonce>` (spaces, no `\|`; 10-character Crockford nonce) | buyer's wallet | the paid-report service | [ZIP draft, service memos](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#service-memos-paid-report-and-pre-vote-brief) | `memo-service` in [tests/test_memo_vectors.py](../tests/test_memo_vectors.py) |
| AQ1 BRF (pre-vote brief) | `AQ1 BRF <slug>:P<id> <lang> <nonce>` | buyer's wallet | the paid-report service | same | same |
| AQ1 ZCG (grants review) | `AQ1 ZCG <lang> <nonce>` | buyer's wallet | the paid-report service | [OVERPAY.md, ZCG review](OVERPAY.md#review-of-the-public-zcg-grants-replay), [core/paid_report.py](../core/paid_report.py) (`zcg_memo`) | [tests/test_paid_report_zcg.py](../tests/test_paid_report_zcg.py) |
| Sealed receipt | `MOR1:<seal txid>:<document commitment> <note>` inside an AQ1 spend receipt | the fund | Ashyq Qor audit (rule `milestone_needs_seal`) | [SEALED_MILESTONES.md](SEALED_MILESTONES.md) | [tests/test_sealed_milestones.py](../tests/test_sealed_milestones.py) |
| MOR1 seal | `MOR1\|<sha256>`, `MOR1\|<sha256>\|S` (salted), `MOR1\|<root>\|B<n>` (batch), any of these `+ \|R<txid>` (next version), `MOR1\|SUPERSEDE\|<old>\|<new>` | the sealer, to itself | Mör (`mor verify`), Ashyq Qor audit | [mor/memo.py](https://github.com/waynescript1-ctrl/mor/blob/main/mor/memo.py) | [Mör tests/test_memo.py](https://github.com/waynescript1-ctrl/mor/blob/main/tests/test_memo.py) |

An AQ1 fund reader reads the service memos and every reviewer memo as `foreign`: they never count as a
donation or a vote. Mör accepts a MOR1 memo only from a transaction the sealer's wallet spent in; a MOR1 memo
someone else sent is never a seal.

### Links

| Format | Shape | Spec | Test vectors |
|---|---|---|---|
| ZIP 321 link with a memo | `zcash:<address>?amount=<ZEC>&memo=<base64url without padding of the memo's UTF-8 bytes>` | [ZIP 321](https://zips.z.cash/zip-0321); wallet notes in [ZIP draft](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#wallet-recommendations-for-zip-321-links-with-memos) | [zip321-kit vectors](https://github.com/waynescript1-ctrl/zip321-kit/blob/main/zip321/vectors/zip321-vectors.json) (147), the `zip321_memo` field of `aq1-encode` |
| Conformance adapter | one URI on stdin, one JSON line out: `{"ok": false, "error": "…"}` or `{"ok": true, "payments": [{"index", "address", "amount_zat", "memo_hex", "label", "message"}]}` | [zip321-kit README, section 5](https://github.com/waynescript1-ctrl/zip321-kit#5-running-the-project), [CONFORMANCE.md](https://github.com/waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md) | the same 147 vectors |

### Files (JSON)

| Format tag | What it holds | Written by | Spec | Tests |
|---|---|---|---|---|
| `ashyq-qor-export/1` (the audit export) | `network`, `tip_height`, `slugs`, `proposals`, `rows` (each: `txid`, `direction`, `amount_zat`, `memo_raw`, `block_height`, `seen_at`, optional `pool`), `rows_sha256` = sha256 of the rows as canonical JSON (sorted keys, one-space indent, UTF-8, final newline); optional `vote_rules`, `review_rules`, `block_hashes`, `app` | `ashyq-audit export` | [core/audit.py](../core/audit.py) (`export_doc`, `canonical_json`), [CONTRACT.md](../CONTRACT.md#independent-audit-coreauditpy) | [tests/unit/test_audit.py](../tests/unit/test_audit.py); a real one: [runs/live-round.audit.json](runs/live-round.audit.json) |
| `ashyq-qor-report/1`, `ashyq-qor-receipt/1` | audit report (`report.json`, `report.csv`, `SHA256SUMS`) and a receipt hashed over its canonical JSON | `python -m core.audit` | [CONTRACT.md](../CONTRACT.md#independent-audit-coreauditpy) | [tests/unit/test_audit.py](../tests/unit/test_audit.py) |
| `ashyq-qor-books-public/1` | the paid service's public books: orders (product, network, txids, received zatoshi, AI cost in cents, status), totals per product, day and network; no nonce, campaign, text or key | `python -m tools paidreport books --json --public` | [OVERPAY.md, public books](OVERPAY.md#public-books-books), [tools/paidreport.py](../tools/paidreport.py) | [tests/test_paid_report.py](../tests/test_paid_report.py); the record: [runs/paid-report-books.public.json](runs/paid-report-books.public.json) |
| `mor-proof/1` (a Mör proof) | `file`, `commitment`, `salt`, `index`, `size`, `path` (RFC 9162 siblings), `root`, `memo`, `txid`, `sealed` (`txid`, `height`, `time`, `network`) | `mor batch`, `mor proofs` | [Mör README](https://github.com/waynescript1-ctrl/mor#2-project-description), [mor/hashing.py](https://github.com/waynescript1-ctrl/mor/blob/main/mor/hashing.py) (leaf `H(0x00 ‖ c)`, node `H(0x01 ‖ l ‖ r)`) | [Mör tests/test_batch_proofs.py](https://github.com/waynescript1-ctrl/mor/blob/main/tests/test_batch_proofs.py); five real proofs: [path/mor/](path/mor/) |
| `mor-batch/1`, `mor-seals/1`, `mor-receipt/1` | a batch manifest, the exported seal list for Mör's web page, a single-seal receipt | `mor batch`, `mor export`, `mor seal` | [mor/cli.py](https://github.com/waynescript1-ctrl/mor/blob/main/mor/cli.py) | [Mör tests/test_cli.py](https://github.com/waynescript1-ctrl/mor/blob/main/tests/test_cli.py) |

The proof's tree is recomputed in this repository too, independently of Mör: `tools/path.py` (RFC 9162 code,
checked against a plain tree for sizes 1 to 11 in [tests/test_path.py](../tests/test_path.py)) and
`core/audit_seal.py`.

## Status

| Piece | Works today | Separate submission | Not yet |
|---|---|---|---|
| zip321-kit | library, CLI, offline page, 147 vectors, one link paid on testnet | | a hosted copy of its page |
| Unstoppable KZ | | Kazakh interface, tenge prices, AQ1 memo on Receive ([its repository](https://github.com/waynescript1-ctrl/unstoppable-kazakhstan)) | not run on the recorded donation; the two upstream pull requests are open, not merged |
| Zingo × ZNS | | name profile and verification before paying ([its repository](https://github.com/waynescript1-ctrl/zingo-zns-profile)) | not run on a device; no fund has a Zcash name yet |
| Ashyq Qor fund, votes, audit | testnet runs with txids ([LIVE_RUN.md](LIVE_RUN.md), [LIVE_ROUND.md](LIVE_ROUND.md)) | | a mainnet fund; secret ballots; spending signed by several keyholders on chain ([FROST.md](FROST.md)) |
| Paid reports | delivered on testnet; four mainnet sales delivered ([OVERPAY.md](OVERPAY.md)) | | |
| Mör | five fund documents sealed in one testnet batch, checked offline here by `python -m tools path` | | a hosted copy of its page; a named-issuer registry |
| AQ1 as a ZIP | a draft with test vectors ([ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md)) | | not submitted |

## How a new tool plugs in

A new tool (a wallet, an explorer, a grant tracker, an auditor's script) joins the path through the formats above,
not through our code:

1. **Read the audit export.** Load an `ashyq-qor-export/1` file, recompute `rows_sha256` over the rows as canonical
   JSON and refuse the file if it differs; classify each `memo_raw` with the AQ1 rules (anything else is `foreign`).
   Python: `core.audit.ExportChain`; any language: the grammar and vectors of the ZIP draft. To check the export
   against the chain, rerun it from the fund's viewing key ([INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)).
2. **Emit a MOR1 seal** for any document it publishes: one `MOR1|<root>|B<n>` memo from its own sealer wallet, a
   `mor-proof/1` file per document, and its sealer's viewing key published next to them. Mör's `mor link` prints the
   seal as a ZIP 321 link for any wallet.
3. **Build links with zip321-kit**, or check its own builder against the 147 vectors through the adapter protocol;
   a link with an AQ1 memo carries the memo as base64url without padding.
4. **Say what it does not prove**, as each row of [PATH.md](PATH.md#the-steps) does, and keep private codes,
   nonces and keys out of anything it publishes.

Wallet-side steps (showing an AQ1 memo in plain words, keeping the memo of a link): [INTEGRATE.md](INTEGRATE.md).
