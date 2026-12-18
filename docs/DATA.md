# Data: what is stored, where, how long, how to delete

For operators of a fund. The donor-facing version, in Kazakh, Russian and English, is
[PRIVACY.md](../PRIVACY.md); this page adds file paths and commands. Each row names the code
that makes it true; `tests/test_privacy_doc.py` fails when a new table appears without a row.

## The one thing that cannot be deleted

**A transaction on the Zcash chain is permanent.** Its amount, its memo
(`AQ1|campaign|donor code|text`, vote memos, spend receipts, proposal anchors) and its block
height stay on the chain for as long as the chain exists. Nobody can edit or remove them: not
the donor, not the fund, not us. The fund publishes its viewing key on purpose, so anyone can
read these memos, today and in the future. Deleting every file below does not change that.

So: never put a name, phone number, address or anything personal in a memo text, and do not
let donors do it either (the bot says so with every payment request).

## Where data lives

| Where | What | How long | How to delete |
|---|---|---|---|
| Zcash chain | Amount, memo, block height of every donation, vote, spend and anchor | Permanently | Cannot be deleted |
| Server SQLite `data/ashyq.sqlite` (`core/store.py`) | `ledger`: rows read from the chain with the viewing key; `requests`: payment requests (donor code, campaign, amount, memo, URI, time); `campaigns`, `proposals`: what the fund published; `meta`: sync cursor, tip, last sync, health | Until the operator deletes it; an unpaid payment request is deleted after 90 days (`core/requests.py`), a paid one stays | Stop the app, delete `data/ashyq.sqlite*` (with `-wal` and `-shm`). The next sync rebuilds the chain rows from the viewing key; payment requests are gone for good |
| Bot SQLite `data/bot.sqlite` (`bot/storage.py`, path set by `BOT_DB`) | `chat_lang`: chat language; `watches`: chat ↔ donor code until the "received" message is sent, at most 7 days (`WATCH_TTL`); `reminders`, `reminders_sent`: chat ↔ campaign for vote reminders the donor asked for | Watches 7 days at most; the rest until `/forget` | The donor sends `/forget` (removes every row of that chat); the operator deletes the file |
| Server memory (`api/ratelimit.py`) | Client IP per rate-limit bucket | About a minute after the last request; nothing on disk | Restart the app |
| Server logs | No access log (`access_log=False` in `api/__main__.py`); the bot logs the kind of a pasted secret, never the secret (`bot/guard.py`) | As long as your process manager keeps stdout | Rotate or delete the log files of your process manager or `docker compose logs` |
| Audit files you make (`reports/`, `snap.json`) | Copies of public chain rows and the app's answers | Until you delete them | Delete the files |
| The donor's browser | Language and light/dark theme in `localStorage`; the secret vote key is made in the browser and never sent | Until the donor clears site data | Clear site data |

What is never stored anywhere by this software: names, phone numbers, wallet addresses of
donors, IP addresses on disk, vote-key seeds on the server.

## Deleting everything (operator)

```bash
docker compose down                     # or stop `python -m api` and `python -m bot`
rm -f data/ashyq.sqlite* data/bot.sqlite*
rm -rf reports snap.json
```

After this the page shows the same public ledger again after one sync, because it is read back
from the chain. Payment requests, bot chats and reminders do not come back.

## Crash safety

A sync writes all of its rows, the confirmations and the cursor in one SQLite transaction
(`core/sync.py`, `Store.transaction()`): a process killed half-way leaves the database as it
was before, and running the sync again gives the same result as a run that never crashed
(`tests/unit/test_crash_safety.py`).
