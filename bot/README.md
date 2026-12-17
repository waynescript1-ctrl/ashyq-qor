# Telegram bot

Donors pick a campaign, get a ZIP-321 link and QR with a memo `AQ1|<slug>|<donor_code>|`, pay from any Zcash wallet, and later check the payment by code. With the link they also get a secret **vote key** (the seed the donor code is derived from, `core/votekey.py`) and can vote on the fund's spending proposals. Languages: Kazakh, Russian, English.

**With a public page (`PUBLIC_URL`) the bot never sees a vote key.** Donate and Vote become links to the fund's page, where the key is created and used in the browser; the bot keeps checking donations by code (`/check`) and sending reminders. The seed flow described below runs only without a page or with `BOT_VOTE_KEYS=bot`.

## Proposals and votes

Campaign card -> **Proposals**: every proposal with its amount, recipient, deadline height and blocks left, status (open / approved / rejected / nobody voted), a text tally bar with yes/no weight in ZEC and voter counts, and what was already spent under it. Open proposals have **Yes** / **No** buttons. The bot then asks for the vote key, derives the next one-time key (`core.governance.build_vote_from_seed`, via `POST /api/proposals/{id}/vote` with the API backend), and replies with a QR and memo `AQ1|<slug>|VOTE|P<id>|<code>|<yes|no>|<level>.<key>` for a 0.0001 ZEC payment to the fund. Refusals (voting closed, key already used, no confirmed donation with that code, unreadable key) get a plain message.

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
| `ASHYQ_BACKEND` | `api` | `demo` runs the core MockChain demo fund in memory |
| `PUBLIC_URL` | — | public fund page, linked from campaign cards; with it the bot never handles vote keys (below) |
| `BOT_VOTE_KEYS` | `web` with `PUBLIC_URL`, else `bot` | `web`: Donate and Vote are deep links to the page (`#/c/<slug>/donate`, `#/c/<slug>/vote/<pid>`), the vote key is made and used in the donor's browser only; `bot`: the bot makes the seed and takes it back to vote (console dry run, no page) |
| `BOT_DB` | `data/bot.sqlite` | the bot's own small database |
| `MIN_CONFIRMATIONS` | `1` | when a payment counts as confirmed |
| `NOTIFY_INTERVAL` | `20` | seconds between notification checks |

In dry-run, type messages as the user would; `!N` presses button N, `!pay last 0.05 1` pretends the chain saw a payment for the last code, `!poll` runs one notification round. QR images are saved to the system temp folder.

## Commands

`/start` (language, then menu), `/campaigns`, `/check [code]`, `/verify`, `/explain <campaign>` (the audit in plain words), `/follow <campaign>`, `/unfollow [campaign]`, `/following`, `/mycode <code>` (notifications, below), `/ask <question>` (the offline helper about Zcash and the fund, [docs/ASK.md](../docs/ASK.md): a stored answer with its sources, or "I do not know"; the question is not stored), `/remind` (vote-deadline reminders: list and turn off), `/about`, `/forget`, `/lang`. A bare 8-character code sent at any time is treated as a lookup.

## What the bot stores, and why

The fund ledger and the API never know who a donor is: the memo holds only a random code. The bot is the one place where a code could be tied to a person, because it has to know which chat to tell "your payment arrived". So:

- It stores exactly `donor_code ↔ chat_id` (plus the chat's language), in its own SQLite file, separate from the fund data. No names, usernames, amounts or wallet addresses.
- The link is deleted automatically after the "confirmed" message, after 7 days if nothing arrives, or when the user blocks the bot.
- Vote keys are never stored: the dialog state is cleared right after the key is read, the message with the key is deleted from the chat when Telegram allows it, and the key goes only to the fund API to build the vote (with the API backend the API sees it, as it would see the revealed key anyway once the vote is on chain). A donor who does not want the bot to see the key can vote from the web page, which derives the key in the browser.
- **Secret guard** (`guard.py`). A message (or an edit) that looks like a wallet seed phrase (12+ BIP-39 words), a spending key (`secret-extended-key-…`, `usk…`, a WIF private key), a viewing key of someone's own wallet (`uview…`, `uivk…`; the fund's own published key is fine) or a bot token is deleted from the chat before any handler sees it, a half-finished dialog is dropped, and the donor gets a warning in their language (seed or spending key: move the money to a new wallet; viewing key: the history is exposed; token: revoke it in @BotFather). The text is never stored; the log line names only the kind of secret.
- **Vote-deadline reminders** (`reminders.py`), only after the donor presses "Remind me before voting closes" under a campaign's proposals: about a day and an hour before each deadline (heights turned into hours at ~75 s per block, said to be an estimate) and the result after it, never late after downtime. Stored: `chat_id ↔ campaign slug` and which reminders were sent. Not stored: any donor code, vote or whether the chat donated. Removed by the same button, `/forget`, or when the user blocks the bot.
- **Follow notifications** (`follow.py`), only after `/follow <campaign>` or `/mycode <code>`. A follower gets a short message in the chat's saved language (the Telegram language when none was chosen) when a donation is confirmed (amount, block, the 8-character donor code), a spend is recorded (amount, receipt text, a note when it was paid before the deadline or before the result was final), a proposal is published or closes with its tally, and when the audit result changes (PASS to FAIL or back). A chat that sent its own code with `/mycode` is also told when that donation is confirmed, when its vote is on chain, and when it gave weight to a decision. Events come from the fund's auditor pack after each round; each has a key (`type:txid` or `type:proposal`) kept in the store, so nothing is sent twice, a restart repeats nothing, and a failed send is retried. Following starts from now: what is already on the books is not replayed. At most 20 messages an hour per chat; more events go out as one digest, and a full hour waits. A message never carries an address. Stored: chat id, language, campaign slugs (at most 10), codes (at most 5), delivered keys and send times, the last audit verdict per campaign. `/unfollow` deletes all of it for the chat (`/unfollow <campaign>` one fund), `/forget` too, blocking the bot too.
- `/forget` deletes every link and the language for that chat immediately. Codes keep working for lookups, since lookups don't need the link.
- Someone who gets the bot's database could match chats to codes that are still waiting. That is the trade-off for notifications; a donor who doesn't want it can skip the bot and use the QR on the web page, or send `/forget` right after getting the code.

## Code

- `handlers.py` — all dialogs; `texts.py` — all copy.
- `backend.py` — `ApiBackend` (HTTP, CONTRACT.md) and `DemoBackend` (core in memory: MockChain + Store + sync, the same demo fund, proposals and votes as the API in mock mode).
- `common.py` — thin wrappers over core (donor code input, amounts with a comma, QR, seed formatting).
- `guard.py` — secret guard (seed phrases, spending and viewing keys, bot tokens); `bip39_english.txt` — the BIP-39 English word list it checks against.
- `reminders.py` — vote-deadline reminders, sent by the notifier's round.
- `follow.py` — `/follow` and `/mycode` notifications built from `core/events.py`; `pytest tests/test_bot_follow.py`.
- `notifier.py` — "received" / "confirmed" messages; `poll_once()` or `on_tx(tx)` from the sync loop.
- `storage.py` — the bot's SQLite; `dryrun.py` — fake Telegram session for console and tests.

Tests: `pytest tests -k bot`.
