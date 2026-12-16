# Telegram bot

Donors pick a campaign, get a ZIP-321 link and QR with a memo `AQ1|<slug>|<donor_code>`, pay from any Zcash wallet, and later check the payment by code. Languages: Kazakh, Russian, English.

## Run

```
pip install -r bot/requirements.txt
python -m bot --dry-run                 # console, no Telegram, demo data
python -m bot --dry-run --backend api   # console against the running API
python -m bot                           # real bot, needs BOT_TOKEN
```

Settings (environment or `.env` in the repo root, never committed):

| Variable | Default | Meaning |
|---|---|---|
| `BOT_TOKEN` | — | token from @BotFather |
| `ASHYQ_API_URL` | `http://127.0.0.1:8000` | API from CONTRACT.md |
| `ASHYQ_BACKEND` | `api` | `demo` uses built-in sample campaigns |
| `PUBLIC_URL` | — | public fund page, linked from campaign cards |
| `BOT_DB` | `data/bot.sqlite` | the bot's own small database |
| `MIN_CONFIRMATIONS` | `1` | when a payment counts as confirmed |
| `NOTIFY_INTERVAL` | `20` | seconds between notification checks |

In dry-run, type messages as the user would; `!N` presses button N, `!pay last 0.05 1` pretends the chain saw a payment for the last code, `!poll` runs one notification round. QR images are saved to the system temp folder.

## Commands

`/start` (language, then menu), `/campaigns`, `/check [code]`, `/verify`, `/about`, `/forget`, `/lang`. A bare 8-character code sent at any time is treated as a lookup.

## What the bot stores, and why

The fund ledger and the API never know who a donor is: the memo holds only a random code. The bot is the one place where a code could be tied to a person, because it has to know which chat to tell "your payment arrived". So:

- It stores exactly `donor_code ↔ chat_id` (plus the chat's language), in its own SQLite file, separate from the fund data. No names, usernames, amounts or wallet addresses.
- The link is deleted automatically after the "confirmed" message, after 7 days if nothing arrives, or when the user blocks the bot.
- `/forget` deletes every link and the language for that chat immediately. Codes keep working for lookups, since lookups don't need the link.
- Someone who gets the bot's database could match chats to codes that are still waiting. That is the trade-off for notifications; a donor who doesn't want it can skip the bot and use the QR on the web page, or send `/forget` right after getting the code.

## Code

- `handlers.py` — all dialogs; `texts.py` — all copy.
- `backend.py` — `ApiBackend` (HTTP, CONTRACT.md) and `DemoBackend` (in memory).
- `notifier.py` — "received" / "confirmed" messages; `poll_once()` or `on_tx(tx)` from the sync loop.
- `storage.py` — the bot's SQLite; `dryrun.py` — fake Telegram session for console and tests.
- `_compat.py` — temporary copies of core helpers (donor code, memo, ZIP-321, QR); models come from `core.models` when it exists.

Tests: `pytest tests -k bot`.
