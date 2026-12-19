# Architecture

Python 3.12+, amounts in zatoshi (`int`, 1 ZEC = 100 000 000 zat). Module contract and exact rules:
[../CONTRACT.md](../CONTRACT.md). How to build on it: [INTEGRATE.md](INTEGRATE.md).

The system is a stack of small layers. Each layer reads only what the layer below gives it, and the
bottom of the stack is what a viewing key shows: transaction id, direction, amount, height, memo.
Everything above that (campaigns, donor codes, votes, tallies, flags, audits, reports) is recomputed
from those rows, so anyone holding the same viewing key gets the same answer without trusting the server.

| Layer | What it does | Code |
|---|---|---|
| 1. Memo standard | `AQ1\|...` memos for donations, spends, votes, anchors, vetoes and milestone reports; ZIP 321 links that carry them | `core/memo.py`, `core/zip321.py`, `core/votekey.py`; spec [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md) |
| 2. Chain adapters | List the fund's transactions and the tip height; nothing else | `core/chain.py` (Protocol), `core/chain_zecd.py`, `core/chain_mock.py`, `api/replay.py`, `core.audit.ExportChain` |
| 3. Sync and store | Classify each row by its memo, upsert by txid + direction, roll back rows a reorg removed | `core/sync.py`, `core/store.py` (SQLite) |
| 4. Governance engine | A pure function of (proposals, rows, tip): weights, votes, statuses, spend flags, milestones, optional ZIP 1016 and self-vote rules | `core/governance.py` |
| 5. Audit | Totals, tallies and invariants recomputed from rows; comparison with what the app publishes; deterministic report files | `core/audit.py`, `core/auditpack.py`, `tools/quarterly.py`, `tools/crosscheck.py` |
| 6. API | JSON over HTTP for the page, the bot and other clients | `api/main.py`, `api/backend.py` |
| 7. Web and bot | Public page (kk / ru / en) and Telegram bot; both only call the API | `web/`, `bot/` |
| 8. Paid AI service | A payment with a memo buys a plain-words report or a pre-vote brief; the model only rewords computed facts | `core/paid_report.py`, `core/inference.py`, `core/fact_guard.py`, `api/paidreports.py`, `tools/paidreport.py` |

## Data flow

```mermaid
flowchart TB
    subgraph Wallets["Wallets (any, spending keys stay here)"]
        DW["Donor wallet<br/>pays a ZIP 321 link"]
        FW["Fund wallet<br/>spending key, offline machine"]
    end

    NET[("Zcash chain<br/>node / lightwalletd")]

    subgraph Server["Fund server: viewing key only"]
        WO["watch-only wallet<br/>zecd from the UFVK"]
        AD["chain adapter<br/>core/chain_zecd.py"]
        SY["sync<br/>core/sync.py"]
        ST[("store<br/>SQLite")]
        GOV["governance engine<br/>core/governance.py"]
        API["API<br/>api/"]
        WEB["page<br/>web/"]
        BOT["bot<br/>bot/"]
        PAID["paid AI reports<br/>core/paid_report.py"]
    end

    subgraph Anyone["Anyone with the published UFVK"]
        AW["own watch-only wallet"]
        AUD["audit<br/>core/audit.py, tools quarterly"]
    end

    LLM["inference API<br/>(rewording only)"]

    DW -- "donation / vote memo" --> NET
    FW -- "spend, anchor, veto, report memo" --> NET
    NET -- "blocks" --> WO
    WO -- "JSON-RPC: getblockcount, z_listtransactions" --> AD
    AD -- "LedgerTx rows" --> SY
    SY -- "upsert txid+direction" --> ST
    ST --> GOV
    GOV --> API
    ST --> API
    API --> WEB
    API --> BOT
    WEB -- "ZIP 321 link + QR" --> DW
    API -- "anchor_memo to send" --> FW
    ST --> PAID
    GOV --> PAID
    PAID -- "facts only" --> LLM
    LLM -- "wording, checked by fact_guard" --> PAID
    NET -- "same blocks" --> AW
    AW -- "rows" --> AUD
    API -- "published numbers" --> AUD
```

1. **Request.** `POST /api/campaigns/{slug}/request` returns a donor code (derived from a vote-key seed
   the donor keeps), the memo `AQ1|<slug>|<code>|`, a ZIP 321 link and a QR. The server is not
   involved in the payment.
2. **Pay.** The donor's wallet signs and sends a shielded transaction with that memo.
3. **Watch.** The watch-only wallet, made from the fund's UFVK, scans the chain. The adapter turns its
   transaction list into `LedgerTx` rows for both directions.
4. **Store.** `core/sync.py` classifies each row by its memo (`donation`, `vote`, `spend`, `anchor`,
   `other`) and upserts by `txid + direction`; a rescan never duplicates and a reorg sends rows back to
   unconfirmed.
5. **Decide.** `core.governance.tally_all(proposals, rows, tip)` recounts every proposal on each request:
   weights from donations up to the deadline, one counted vote per donor code, statuses, and a flag on
   any spend that was not approved, came before the result was final, or went over the amount.
6. **Publish.** The API serves totals, rows, tallies, the viewing key and its birthday; the page and the
   bot show them.
7. **Audit.** Anyone imports the UFVK into their own wallet, exports rows and runs `core/audit.py`
   (or `tools/quarterly.py`) to recompute the same numbers and compare them with the API.

## Trust boundaries

| Who | Holds | Can | Cannot |
|---|---|---|---|
| Donor's wallet | the donor's spending key; the vote-key seed (in the donor's notes or wallet) | pay, vote, change a vote up to 64 times | be linked to its address through the fund's books |
| Fund operator's wallet (off the server) | the fund's **spending key** and seed | spend, pin proposals (`PROP`), veto (`VETO`), pin milestone reports (`RPT`) | spend unseen: every outgoing payment and memo shows with the viewing key, and a spend against the result is flagged |
| Fund server (`api/`, `bot/`, watch-only zecd) | the **viewing key (UFVK)** only; the zecd RPC password; for paid reports an inference API key | read every incoming and outgoing payment and memo of the fund, publish them | spend, forge a vote (needs the donor's seed), or change a pinned proposal without `anchor_mismatch` |
| Paid AI service | the same viewing key (a wallet RPC allow list `READ_RPCS` refuses every send method); the inference API key | order a rewording of computed facts | change a number: `core/fact_guard.py` rejects any wording whose numbers, txids or verdicts differ, and the template text goes out instead |
| Inference provider | the facts of one report | see those facts (already public through the viewing key) | see a key, a donor code's owner or anything not in the report |
| Auditor | the published UFVK in their own wallet | recompute everything, independently of our server | see donors' addresses or other payments |

The server's worst case is publishing wrong numbers on its own page; anyone detects that with the
published viewing key ([THREAT_MODEL.md](THREAT_MODEL.md), [INDEPENDENT_VERIFICATION.md](INDEPENDENT_VERIFICATION.md)).
`python -m tools secrets` fails on a committed seed, spending key, `.env` file or wallet directory.
Mainnet checks that the server's wallet holds no spending key: [MAINNET.md](MAINNET.md).

## Stable interfaces

Depend on these; they change only with a new version as described [below](#versioning).

| Interface | Where | Version mark |
|---|---|---|
| Python library surface: `parse_memo`, the memo builders, `payment_uri` / `parse_uri`, vote keys, `proposal_digest`, `evaluate` (tally), `verify` (audit), `newfund_files` / `newfund` | `core/api_public.py`; tests that import only it: `tests/test_public_api.py` | `API_VERSION = "1.0"` |
| Memo format | spec [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md), vectors checked by `tests/test_memo_vectors.py` and `tests/test_zip_draft_vectors.py` | prefix `AQ1` |
| Chain adapter | `core/chain.py`: `list_transactions(since_height)`, `tip_height()` returning `core/models.py` `LedgerTx` | Protocol (structural) |
| Fund file (campaigns, proposals, drafts) | `infra/fund.json`, made by `python -m tools newfund` ([ADOPT.md](ADOPT.md)) | fields in `core/models.py` `Campaign`, `Proposal` |
| Audit export and reports | `python -m core.audit export` / `report` | `ashyq-qor-export/1`, `ashyq-qor-report/1` |
| HTTP API | `GET /api/campaigns/{slug}`, `GET /api/proposals`, `GET /api/proposals/{id}`, `POST /api/campaigns/{slug}/request`, `GET /api/campaigns/{slug}/export`, `GET /api/health` (`api/main.py`) | not versioned yet: read only the fields named in [INTEGRATE.md](INTEGRATE.md) |
| Console scripts | `ashyq` (= `python -m tools`), `ashyq-audit` (= `python -m core.audit`), `ashyq-api` (= `python -m api`), from `pyproject.toml` | package version |

Everything else (`core/store.py` tables, `api/backend.py`, page and bot internals) is internal and may
change without notice.

## Swapping the chain backend

The rest of the system sees the chain only through `ChainAdapter`:

```python
class ChainAdapter(Protocol):
    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]: ...
    def tip_height(self) -> int: ...
```

`list_transactions(since)` must return every transaction of the fund mined at height `>= since`, plus the
unmined ones, each as one `LedgerTx` per direction: `txid`, `direction` (`in` for what the fund received,
`out` for what it sent), `amount_zat` (received: the sum of the fund's notes in that transaction; sent:
outputs to others plus the fee), `memo_raw` (the text memo, or the raw 512-byte field), `block_height`
(`None` when unmined). `campaign_slug`, `donor_code`, `note` and `kind` may stay empty: sync derives
them from the memo. `tip_height()` is the height the wallet has scanned to.

To plug a new backend in, write a class with those two methods and point the app at its factory:

```bash
CHAIN_FACTORY=mypkg.chain_zallet:make python -m api     # module:callable returning the adapter
```

The audit takes rows from anywhere through an export file (`python -m core.audit export`, read back by
`core.audit.ExportChain`), and the library takes plain rows (`core.api_public.row(...)`), so neither needs a
running backend.

| Backend | Status | Notes for an adapter |
|---|---|---|
| zecd watch-only (`core/chain_zecd.py`) | built, used on testnet and regtest | `getblockcount`, `z_listtransactions` (paged); a wallet made with `zecd init --ufvk` |
| MockChain (`core/chain_mock.py`) | built, offline demo and tests | deterministic fixtures, DEMO DATA |
| Replay (`api/replay.py`), export (`core.audit.ExportChain`) | built | a recorded run or an export file; read-only |
| zallet | not built | import the UFVK as a watch-only account and map its transaction listing to rows; one adapter class |
| zcashd | not built | `z_importviewingkey` accepts Sapling viewing keys, not unified ones, so an Orchard fund cannot be watched by zcashd; zcashd is also being retired in favour of zallet |
| lightwalletd directly | not built | lightwalletd serves compact blocks and does no decryption: a light client library with the UFVK (for example the librustzcash wallet crates) must sit between it and the adapter |

## Versioning

* **Memo format.** The first field `AQ1` names the format and its version. A change an `AQ1` reader would
  misread gets a new prefix (`AQ2`); `AQ1` readers return any other prefix as `foreign` and count nothing
  from it. A new marker in the third field is also safe for old readers: they cannot read it as a donor
  code, so the memo is `foreign`. A new optional part goes where an old reader keeps it as free text, as
  the milestone `M<n>|` does inside a spend's receipt. Service memos (`AQ1 RPT ...`, `AQ1 BRF ...`) contain no `|`, so no fund reader takes them for a
  donation or a vote. Rules: [ZIP_DRAFT_PUBLIC_FUND_MEMOS.md](ZIP_DRAFT_PUBLIC_FUND_MEMOS.md#versioning).
* **Proposal digest.** Optional fields (`quorum_bps`, `disclosure_*`, `milestones`, `recipient_codes`)
  enter the digest only when set, so adding a field never changes the digest of an older proposal that
  was already pinned on chain.
* **Tally output.** Keys of optional rules (`rule`, `veto`, `vote_rule`, `self_votes`) appear only when
  used; output for a fund without them stays the same, byte for byte (`tests/test_selfvote.py`).
* **Files.** Export and report files carry `format` (`ashyq-qor-export/1`, `ashyq-qor-report/1`); a new
  incompatible layout gets `/2`.
* **Library.** `core.api_public.API_VERSION`: a new major only when a name or a result's meaning changes.
* **Package.** `pyproject.toml` `version`; the top-level packages are `core`, `api`, `bot` and `tools`.
  Those names are generic, so install into its own virtual environment.

## Deployment

`infra/docker/docker-compose.yml` runs the app (API and page on one origin), and on request a watch-only
zecd (`--profile watch`) and the bot (`--profile bot`); settings in `infra/docker/.env.example`. Steps:
[INTEGRATE.md](INTEGRATE.md#deploy-with-docker). The root `docker-compose.yml` is the testnet demo
stack of this repository.

## Plain-language explainer and paid reports

`python -m tools explain <slug> --lang kk|ru|en`, `GET /api/campaigns/{slug}/explain?lang=` and `/explain <slug>`
in the bot say what the audit found in 4-6 short sentences: raised and the number of donations, each
mined spend with its proposal and receipt, each vote's outcome and whether it is final, the balance
recounted from the rows the watch-only wallet sees and how many checks pass (or which check failed), and
how to check it yourself.

**The model never computes or decides anything.** Every number and verdict comes from the verified
audit: `core.audit.audit` (totals, tallies, invariants) and `core.audit.compare_with_api` (the app's
published numbers against the recomputed ones). Step 1 fills fixed templates with those values; it needs
nothing else and is the default. Step 2 is optional: a model rewords the template text, and the rewording
is kept only if the fact guard passes; otherwise the template text is used and the reason is returned in
`note`. The paid version (a payment with the memo `AQ1 RPT <campaign> <lang> <nonce>` or
`AQ1 BRF <campaign>:P<id> <lang> <nonce>`) uses the same guard: [OVERPAY.md](OVERPAY.md),
[AI_HELPER.md](AI_HELPER.md).
