# Contract between modules (owner: lead; change only via lead)

Language: Python 3.12+. All amounts in zatoshi (int). 1 ZEC = 100_000_000 zat. Network: testnet first.

## Memo format (UTF-8, <= 512 bytes)
`AQ1|<campaign_slug>|<donor_code>|<optional short text>` for donations,
`AQ1|<campaign_slug>|OUT|<receipt text>` for fund spends.
donor_code: 8 chars Crockford base32, random, generated per donation request, never linked to a person.

## Core types (core/models.py)
- Campaign(slug, title_kk, title_ru, title_en, address, goal_zat, created_at)
- LedgerTx(txid, campaign_slug|None, direction: "in"|"out", amount_zat, memo_raw, donor_code|None, note, block_height|None, confirmations, seen_at)
- PaymentRequest(campaign_slug, address, amount_zat, donor_code, memo, uri, qr_png_path|None)

## Chain adapter (core/chain.py)
class ChainAdapter(Protocol):
    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]: ...
    def tip_height(self) -> int: ...
Implementations: MockChain (core/chain_mock.py, deterministic fixtures), real one in infra/ (ZecdChain or fallback) exposing the same Protocol.

## Storage (core/store.py)
SQLite at data/ashyq.sqlite. Tables: campaigns, ledger, requests. Idempotent upsert by txid+direction.

## API (api/) JSON
GET /api/campaigns ; GET /api/campaigns/{slug} -> {campaign, raised_zat, spent_zat, balance_zat, in:[LedgerTx], out:[LedgerTx], viewing_key}
POST /api/campaigns/{slug}/request {amount_zat} -> PaymentRequest
GET /api/lookup/{donor_code} -> LedgerTx|404
GET /api/health -> {tip_height, last_sync}
