# Contract between modules

Language: Python 3.12+. All amounts in zatoshi (int). 1 ZEC = 100_000_000 zat. Network: testnet first.
`core/` is the only implementation of models, memos, links, storage, sync and governance; `api/` and
`bot/` import it and keep no copies.

## Memo format (UTF-8, <= 512 bytes)

| Kind | Memo | Direction |
|---|---|---|
| donation | `AQ1\|<slug>\|<donor_code>\|<optional short text>` | in |
| spend | `AQ1\|<slug>\|OUT\|<receipt text>` | out |
| spend under a proposal | `AQ1\|<slug>\|OUT\|P<proposal_id>\|<receipt text>` | out |
| vote | `AQ1\|<slug>\|VOTE\|P<proposal_id>\|<donor_code>\|<yes\|no>\|<level>.<vote_key>` | in |

- Donor wish (optional, `core/wishes.py`, docs/WISHES.md): the first word of a donation's text (after an optional
  `[kz:XXX]` region tag) may be `#<category>`, e.g. `AQ1|<slug>|<donor_code>|#med thanks`; a spend names its
  category the same way, `AQ1|<slug>|OUT|#med <receipt>`. The memo grammar above does not change.
- donor_code: 8 chars Crockford base32, never linked to a person. Since the vote layer it is
  **derived from a secret vote key seed** (below), so it is still random to everyone else.
- Parsing never raises: unknown or malformed memos are `foreign`, empty ones `empty` (`core/memo.py`).
  A memo longer than 512 bytes (UTF-8) cannot come from a memo field and is `foreign` as well.
- `core/sync.py` stores the kind of every row: `donation`, `vote`, `spend`, `other`
  (no/foreign/malformed memo, unknown campaign, memo kind does not match direction).
- The amount of a row is always what the chain says the fund received (sum of the notes of that
  transaction) or paid (outputs + fee), never the amount a payment request asked for.

## Vote keys (`core/votekey.py`)

Donor codes are public (anyone with the viewing key reads memos), so they cannot authorise a vote.

```
seed         16 Crockford chars (80 random bits), kept by the donor only; shown as XXXX-XXXX-XXXX-XXXX
step(k)      crockford(sha256("AQ1-vote-step|" + k)[:10])               -> 16 chars
key(seed,j)  step^(64 - j)(seed),  j = 0..64                             (CHAIN_LEN = 64)
donor_code   crockford(PBKDF2-HMAC-SHA256(key(seed,0), "AQ1-donor-code", 100000, dklen=5))  -> 8 chars
```

A vote reveals `key(seed, j)` and `j`; anyone checks `donor_code == code(step^j(key))`. Each vote of a
code must use a higher level than every earlier verified vote of that code (any proposal), so a
revealed key cannot be replayed and a donor can change their mind up to 64 times. Known-answer test:
seed `0123456789ABCDEF` -> key(0) `7NS9NANXQWWV3HWA`, key(1) `N287TZHAERKN66K9`, donor_code `05VA0QHP`
(same vector in Python tests and in the browser code). The web page derives everything in the
browser; the server only sees the revealed key when the vote is built.

## Governance rules (`core/governance.py`)

- A proposal: `Proposal(id, campaign_slug, title_kk, title_ru, title_en, amount_zat, recipient,
  deadline_height, created_at)`, published by the fund (MockChain fixtures or `FUND_FILE` JSON).
  `digest` = sha256 of its canonical JSON (without `created_at`) so copies of the text can be compared.
- Weight of a donor code for a proposal = its confirmed **donations** (not votes) to the proposal's
  campaign mined at height <= `deadline_height`. Repeated codes add up.
- A vote counts if it is confirmed, mined at height <= deadline, names a proposal of the same
  campaign, its key verifies, its level is fresh, and the code has weight. Order: (block_height, txid).
- One code = one vote per proposal: the last counted vote wins (earlier ones become `replaced`).
- Vote statuses: `counted`, `replaced`, `pending`, `late`, `stale_key`, `bad_key`, `no_weight`,
  `wrong_campaign`, `unknown_proposal`.
- Proposal status: `open` while tip < deadline; then `approved` if yes weight > no weight,
  `rejected` otherwise, `no_votes` if nobody with weight voted, `no_quorum` if the proposal sets
  `quorum_bps` (0..10000, default 0) and yes + no weight < `quorum_zat` = ceil(eligible × bps / 10000),
  `not_anchored` (only with `REQUIRE_ANCHOR=1`) if it would be approved but has no valid anchor.
  `finalized` is true once tip >= deadline + 10 (`FINALITY_DEPTH`). `quorum_bps` enters the digest
  only when it is not 0, so digests of older proposals do not change.
- Optional proposal fields, in the digest only when non-empty: `disclosure_kk|ru|en` (conflict of
  interest, ≤600 chars) and `milestones` (`[{title_kk, title_ru, title_en, amount_zat}]`, ≤12, adding up
  to `amount_zat`). A spend `AQ1|<slug>|OUT|P<id>|M<n>|<receipt>` is paid under milestone n; tally field
  `milestones` (`{n, title_*, amount_zat, spent_zat}`), flags `over_milestone` and per spend
  `unknown_milestone` (not counted).
- Proposal anchor: the fund sends a memo `AQ1|<slug>|PROP|P<id>|<sha256 digest, 64 lowercase hex>`
  from its own account (a self-transfer; only the spending key can do it). Only confirmed outgoing
  rows count; the first one per proposal is the anchor. Tally fields: `anchor`
  (`{txid, block_height, digest, matches}` or null), `anchor_memo` (the exact memo to send);
  flags `not_anchored`, `anchor_mismatch`, `anchored_late` (anchored after the deadline).
  Anchor rows have `kind: "anchor"`; their fee counts in `spent_zat` like any outgoing fee.
- Memo structural fields (prefix, slug, code, markers) must be plain ASCII; `note` is shown with
  control, format (bidi, zero-width) and private-use characters removed; `memo_raw` stays exact.
- Spends `OUT|P<id>|...` are listed under the proposal. Flags: `not_approved`, `before_deadline`
  (proposal still open, or the spend mined at or below the deadline), `before_finality` (approved, but
  the spend was mined at or below deadline + `FINALITY_DEPTH`, before the result was final; a pending
  spend is judged at tip + 1), `wrong_campaign` (flagged spends are not counted toward `spent_zat`),
  `over_amount` (approved spends exceed amount). `infra/live.py spend` refuses (exit 2) until
  tip >= deadline + `FINALITY_DEPTH`, so its spend lands after the window.
- A vote transaction pays `VOTE_AMOUNT_ZAT = 10_000` (0.0001 ZEC) to the campaign address. Its coins
  are part of `raised_zat` (so raised - spent = wallet balance) and reported as `votes_zat`.
- The tally is a pure function of `(proposals, ledger rows, tip height)`: `tally_all()`. Anyone can run
  it on rows from their own watch-only wallet: `python -m core.governance proposals.json`.

## Reconciliation (`core/reconcile.py`)

Per donor code: `unpaid | pending | paid | underpaid | overpaid | received | unrequested`, with
`requested_zat`, `received_zat`, `pending_zat`, `delta_zat`, `payments` (repeated code),
`other_campaign_zat` (memo named another campaign). Reorgs: rows above a lower tip go back to
unconfirmed, then confirm again when re-mined. The same holds when the tip goes up: a row mined
inside the rescan window that the chain no longer lists goes back to unconfirmed and stops counting.

## Core types (`core/models.py`)

- Campaign(slug, title_kk, title_ru, title_en, address, goal_zat, created_at)
- LedgerTx(txid, campaign_slug|None, direction: "in"|"out", amount_zat, memo_raw, donor_code|None, note,
  block_height|None, confirmations, seen_at, kind="", pool="")
- Proposal(id, campaign_slug, title_kk, title_ru, title_en, amount_zat, recipient, deadline_height, created_at)
- PaymentRequest(campaign_slug, address, amount_zat|None, donor_code, memo, uri, qr_png_path|None,
  vote_key|None) — `vote_key` is the seed, returned once when the server generated the code, never stored.

## Chain adapter (`core/chain.py`)

```python
class ChainAdapter(Protocol):
    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]: ...
    def tip_height(self) -> int: ...
```

`list_transactions(since)` returns every transaction mined at height `>= since` plus the unmined
ones; `core/sync.py` relies on that to notice a row that vanished in a reorg inside its rescan window.

Implementations: `MockChain` (`core/chain_mock.py`, deterministic fixtures with demo proposals and
votes), `ZecdChain` (`core/chain_zecd.py`, watch-only zecd wallet over RPC).

## Storage (`core/store.py`)

SQLite at `data/ashyq.sqlite`. Tables: campaigns, ledger (+kind), requests, proposals, meta.
Idempotent upsert by txid+direction.

## Independent audit (`core/audit.py`)

Input: chain rows as a viewing key shows them (txid, direction, amount, height, memo), the
published campaign slugs and proposals. Output: totals per campaign and for the fund (same
definitions as `Store.totals`), tallies (`core.governance.tally_all`), invariant checks, and a
comparison with the app's API (PASS/FAIL per number). Rows above the audit height `as_of` count
as pending. Reports: `report.csv` (columns `block_height, txid, direction, kind, campaign,
amount_zat, amount_zec, donor_code, proposal, choice, memo`; rows by height, txid, direction; a
memo that starts with `= + - @` is prefixed with `'` so a spreadsheet never runs it),
`report.json` (canonical: sorted keys, one-space indent, UTF-8, no wall-clock time) and
`SHA256SUMS`. Format tags: `ashyq-qor-report/1`, `ashyq-qor-receipt/1`. A receipt's `sha256` is
over its canonical JSON without the `sha256` field.

## API (`api/`) JSON

| Method | Path | Result |
|---|---|---|
| GET | `/api/campaigns` | `[{campaign, raised_zat, spent_zat, balance_zat, pending_in_zat, donations, spends, in_amounts, out_amounts, proposals, proposals_open}]` |
| GET | `/api/regions?lang=` | `{min_donors, regions:[{code, lat, lon, name, short, city, donors?, raised_zat?}], tagged_donors, hidden_donors, untagged_donors}`: confirmed donations whose note starts with `[kz:XXX] ` (`core/regions.py`); `donors` and `raised_zat` only for a region with `min_donors` or more distinct donor codes |
| GET | `/api/campaigns/{slug}` | `{campaign, raised_zat, spent_zat, balance_zat, pending_in_zat, pending_out_zat, votes_zat, in:[LedgerTx], out:[LedgerTx], proposals:[Tally], viewing_key, viewing_key_birthday, tip_height, crowd:{days, donors, gifts, similar, blends}}` |
| POST | `/api/campaigns/{slug}/request` `{amount_zat, note?, donor_code?, lang?}` | PaymentRequest + `crowd` for that amount (409 code already used, also when two requests race for one code: the check and the insert are one transaction; 422 bad input). Unpaid requests older than 90 days are deleted after a sync; paid ones stay |
| POST | `/api/lookup` `{donor_code}` | LedgerTx + `reconciliation`, or 404 `{detail: not_found}` (unknown, unpaid and malformed codes look the same) |
| GET | `/api/lookup/{donor_code}` | same, kept for old clients (puts the code in the URL: avoid) |
| GET | `/api/proposals?campaign=slug` | `[Tally]` |
| GET | `/api/proposals/{id}` | Tally: `{proposal (+digest), status, blocks_left, tip_height, yes_zat, no_zat, yes_voters, no_voters, eligible_zat, votes:[{txid, donor_code, choice, level, block_height, weight_zat, status, proposal_id}], spends, spent_zat, flags}` |
| POST | `/api/voting` `{donor_code}` | `{donor_code, next_level, chain_len, weights:{slug: zat}, vote_amount_zat}`; 404 `not_found` |
| GET | `/api/voting/{donor_code}` | same, kept for old clients |
| POST | `/api/proposals/{id}/vote` `{choice, vote_key, level, lang?}` (the seed is never accepted; `choice` is `yes`, `no`, or `abstain` where the campaign's `vote_rule` counts it) | `{proposal_id, campaign_slug, address, amount_zat, donor_code, choice, level, memo, uri, weight_zat}`; 409 `voting_closed\|stale_level\|abstain_off`, 422 `no_weight\|bad_key\|bad_choice` |
| POST | `/api/campaigns/{slug}/delegate` `{delegate_code or null, vote_key, level, lang?}` (only under the campaign's `vote_rule.delegation`; null revokes) | `{campaign_slug, address, amount_zat, donor_code, delegate_code, level, memo, uri, weight_zat}` with a DELEG memo; 409 `delegation_off\|stale_level`, 422 `no_weight\|bad_key\|bad_delegate\|self_delegation` |
| GET | `/api/ask?q=&lang=` | the offline helper (`core/ask.py`, [docs/ASK.md](docs/ASK.md)): `{lang, answered, confidence, answer, sources, matches:[{id, topic, score, matched_question, answer, sources, review}], suggestions?, reason?}`; `answered: false` carries "I do not know" and where to look; 422 for an empty or too long `q`; rate-limited like the other groups |
| GET | `/api/health` | `{status, health, tip_height, last_sync, chain, network, error}`; `status` is `ok`, `starting`, `down` (3 failed syncs in a row or no good sync for 5 intervals) or `stale_tip` (tip unchanged for `STALE_TIP_SECONDS`, default 900; never on the demo chain); `health` adds `last_ok`, `seconds_since_ok`, `fails_in_a_row`, `last_error` (exception type only), `seconds_since_tip_moved` (`core/health.py`) |
| GET | `/api/meta` | `{zec_kzt, network, chain (mock on the demo chain), viewing_key_birthday}` |
| GET | `/api/report?month=YYYY-MM` | `{month, months, from_height, as_of_height, network, files:{report.csv|report.json:{sha256, bytes}}, command}`; 404 `empty_period` |
| GET | `/api/report/{report.csv\|report.json\|SHA256SUMS}?month=` | the file (attachment); byte-identical to `python -m core.audit report` at the same heights |
| POST | `/api/receipt` `{donor_code}` | `{format, donor_code, as_of_height, donations:[{txid, campaign, amount_zat, block_height, confirmations, memo, in_total, campaign_raised_zat}], proposals:[{id, titles, status, weight_zat, yes_zat, no_zat, votes, counted_as, counted_weight_zat}], sha256}`; 404 like `/api/lookup` |
| POST | `/api/qr.svg` `{data}` | QR as SVG (the page shows it from a `blob:` URL) |
| GET | `/api/qr.svg?data=zcash:...` | same, kept for old clients |

All JSON bodies are strict (no type coercion, unknown fields rejected, at most 8 KiB); 422 is
`{detail: "invalid_request", fields: [...]}` without the submitted values; 429 with `Retry-After`
when a client exceeds the rate limits (`RATE_LIMIT=0` turns them off). Every response carries a
strict CSP and the other headers listed in SECURITY.md; `/api/*` is `Cache-Control: no-store`.

Config: `CHAIN=mock|zecd`, `ASHYQ_DB`, `SYNC_INTERVAL`, `FUND_FILE` (campaigns + proposals JSON,
`address: "auto"` takes a fresh address from the watch-only wallet; `drafts` are ignored by the app;
the file is reloaded on the next sync when it changes, see `infra/live.py propose`), `VIEWING_KEY`,
`VIEWING_KEY_BIRTHDAY` (default `infra/fund.ufvk.txt`, `infra/fund.birthday.txt`), `ZECD_URL`,
`ZECD_RPC_PASSWORD`, `MOCK_AUTOPAY` (mock demo: requests and votes are "paid" after N seconds),
`ZCASH_NETWORK` (campaign addresses must match it), `RATE_LIMIT`, `REQUIRE_ANCHOR`,
`EXPLORER_TX_URL` (`https://...{txid}` or `off`; default CipherScan for testnet and mainnet, none on the
demo chain), `TRUSTED_PROXIES` (comma-separated proxy IPs or CIDRs whose `X-Forwarded-For` is believed; empty by
default, `*` refused; `FORWARDED_ALLOW_IPS` is read as an older name), `LIMIT_CONCURRENCY`, and for the
bot `BOT_VOTE_KEYS` (`web`: vote keys only in the donor's browser, the default with `PUBLIC_URL`; `bot`).
