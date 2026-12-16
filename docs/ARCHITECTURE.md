# Architecture

Python 3.12, amounts in zatoshi (`int`, 1 ZEC = 100 000 000 zat). Module contract: [../CONTRACT.md](../CONTRACT.md).

```mermaid
flowchart LR
    subgraph Donor["Donor (own device)"]
        DW["Zcash wallet<br/>(spending key stays here)"]
    end

    subgraph Fund["Fund operator (own device)"]
        FW["Fund wallet<br/>spending key"]
    end

    subgraph Server["Ashyq Qor server (no spending key)"]
        BOT["bot/<br/>Telegram bot"]
        API["api/<br/>FastAPI JSON"]
        WEB["web/<br/>public page"]
        LINKS["ZIP-321 link + QR<br/>donor code generator"]
        POLL["poller<br/>parse AQ1 memos"]
        STORE[("core/store.py<br/>SQLite: campaigns,<br/>ledger, requests")]
        CHAIN["core/chain.py<br/>ChainAdapter"]
        MOCK["core/chain_mock.py<br/>MockChain (offline)"]
        WO["infra/<br/>watch-only wallet<br/>(viewing key)"]
    end

    NET[("Zcash testnet<br/>lightwalletd / node")]
    AUD["Independent auditor<br/>any wallet + published viewing key"]

    BOT -- "request donation" --> API
    WEB -- "request donation" --> API
    API --> LINKS
    LINKS -- "zcash: URI, QR, donor code" --> BOT
    LINKS -- "zcash: URI, QR, donor code" --> WEB
    DW -- "shielded tx, memo AQ1|slug|code" --> NET
    FW -- "shielded spend, memo AQ1|slug|OUT|receipt" --> NET
    NET -- "compact blocks" --> WO
    WO --> CHAIN
    MOCK -. "same Protocol, tests/demo" .-> CHAIN
    CHAIN -- "list_transactions, tip_height" --> POLL
    POLL -- "idempotent upsert txid+direction" --> STORE
    STORE --> API
    API -- "raised / spent / balance,<br/>in, out, viewing key" --> WEB
    API -- "donation received" --> BOT
    NET -- "same chain data" --> AUD
    WEB -- "published viewing key" --> AUD
```

## Data flow

1. **Request.** `POST /api/campaigns/{slug}/request {amount_zat}` creates a `PaymentRequest`: random 8-char Crockford base32 donor code, memo `AQ1|<slug>|<code>`, ZIP-321 URI `zcash:<address>?amount=<ZEC>&memo=<base64url>`, QR PNG.
2. **Pay.** The donor's wallet builds and signs a shielded transaction. Our server is not involved.
3. **Watch.** The watch-only wallet in `infra/` imports the fund's viewing key and scans the chain. `ChainAdapter.list_transactions(since_height)` returns `LedgerTx` rows for both directions.
4. **Store.** The poller parses memos (`AQ1|slug|code|text` → `direction="in"`, `AQ1|slug|OUT|text` → `direction="out"`), and upserts by `txid + direction`, so re-scans never duplicate rows. Transactions with no or foreign memo are kept with `campaign_slug=None`.
5. **Publish.** `GET /api/campaigns/{slug}` returns `{campaign, raised_zat, spent_zat, balance_zat, in, out, viewing_key}`; `GET /api/lookup/{donor_code}` finds a donation; `GET /api/health` shows `tip_height` and `last_sync`.
6. **Govern.** `GET /api/proposals/{id}` returns the live tally; `POST /api/proposals/{id}/vote` checks a revealed vote key and returns a ZIP-321 link for a 0.0001 ZEC vote payment. Votes and spends naming a proposal are ordinary memos, so the tally is recomputed from the ledger on every request.
7. **Audit.** Anyone imports the published viewing key into an independent wallet and compares the list with the page.

## Modules

| Path | Responsibility |
|---|---|
| `core/models.py` | `Campaign`, `LedgerTx`, `PaymentRequest` |
| `core/chain.py` | `ChainAdapter` Protocol |
| `core/chain_mock.py` | `MockChain`: deterministic fixtures, no network |
| `core/store.py` | SQLite at `data/ashyq.sqlite`: campaigns, ledger (+kind), requests, proposals; idempotent upsert |
| `core/sync.py` | Pull rows from a ChainAdapter, classify memos (donation / vote / spend / other), handle reorgs |
| `core/votekey.py` | Vote key seed -> hash chain -> donor code (PBKDF2); verification of revealed keys |
| `core/governance.py` | Proposal tally from ledger rows only; vote link builder; `python -m core.governance` recompute CLI |
| `core/reconcile.py` | Requested vs received per donor code (under/overpaid, repeated, pending) |
| `core/chain_zecd.py` | `ZecdChain`: watch-only zecd over JSON-RPC |
| `infra/` | zecd stacks: testnet (`docker-compose.yml`, `watch/`), regtest end-to-end (`regtest/`), `fund.json` campaigns and proposals |
| `api/` | FastAPI endpoints listed above |
| `web/` | Public page: totals, in/out tables, donor code search, viewing key |
| `bot/` | Telegram bot: campaign list, QR, "received" notification, code lookup |
| `tests/` | Unit tests per module, `tests/e2e/` scenario on `MockChain` |

## Trust boundary

The server never holds a spending key. Its worst case is publishing wrong data on its own page, which anyone can detect with the published viewing key. See [THREAT_MODEL.md](THREAT_MODEL.md).
