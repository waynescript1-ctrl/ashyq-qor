"""The only things the bot remembers about people.

- chat_lang: chat_id -> chosen language.
- watches: donor_code -> chat_id, kept only so we can say "received" in the
  chat that asked for the code. This is the one place where a code can be tied
  to a Telegram account, so it lives only in the bot's own SQLite file (never
  in the fund ledger or the API), is deleted after the "confirmed" message,
  expires after WATCH_TTL, and /forget wipes it immediately.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

WATCH_TTL = 7 * 24 * 3600

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_lang (
    chat_id INTEGER PRIMARY KEY,
    lang TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watches (
    donor_code TEXT PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    stage TEXT NOT NULL DEFAULT 'waiting'
);
CREATE INDEX IF NOT EXISTS watches_chat ON watches(chat_id);
"""


class BotStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # language
    def get_lang(self, chat_id: int) -> str | None:
        row = self.db.execute("SELECT lang FROM chat_lang WHERE chat_id=?", (chat_id,)).fetchone()
        return row[0] if row else None

    def set_lang(self, chat_id: int, lang: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO chat_lang(chat_id, lang) VALUES(?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET lang=excluded.lang",
                (chat_id, lang),
            )

    # donor_code <-> chat_id
    def add_watch(self, donor_code: str, chat_id: int, now: float | None = None) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO watches(donor_code, chat_id, created_at, stage) "
                "VALUES(?, ?, ?, 'waiting')",
                (donor_code, chat_id, int(now if now is not None else time.time())),
            )

    def watches(self) -> list[tuple[str, int, str]]:
        return self.db.execute(
            "SELECT donor_code, chat_id, stage FROM watches ORDER BY created_at"
        ).fetchall()

    def get_watch(self, donor_code: str) -> tuple[int, str] | None:
        row = self.db.execute(
            "SELECT chat_id, stage FROM watches WHERE donor_code=?", (donor_code,)
        ).fetchone()
        return (row[0], row[1]) if row else None

    def set_stage(self, donor_code: str, stage: str) -> None:
        with self.db:
            self.db.execute("UPDATE watches SET stage=? WHERE donor_code=?", (stage, donor_code))

    def drop_watch(self, donor_code: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM watches WHERE donor_code=?", (donor_code,))

    def purge_expired(self, now: float | None = None, ttl: int = WATCH_TTL) -> int:
        cutoff = int((now if now is not None else time.time()) - ttl)
        with self.db:
            cur = self.db.execute("DELETE FROM watches WHERE created_at < ?", (cutoff,))
        return cur.rowcount

    def forget_chat(self, chat_id: int) -> int:
        """Delete everything about this chat. Returns how many codes were unlinked."""
        with self.db:
            cur = self.db.execute("DELETE FROM watches WHERE chat_id=?", (chat_id,))
            self.db.execute("DELETE FROM chat_lang WHERE chat_id=?", (chat_id,))
        return cur.rowcount
