"""The only things the bot remembers about people.

- chat_lang: chat_id -> chosen language.
- watches: donor_code -> chat_id, kept only so we can say "received" in the
  chat that asked for the code. This is the one place where a code can be tied
  to a Telegram account, so it lives only in the bot's own SQLite file (never
  in the fund ledger or the API), is deleted after the "confirmed" message,
  expires after WATCH_TTL, and /forget wipes it immediately.
- follows / my_codes / notif_sent / notif_log / bot_meta: /follow subscriptions (chat_id, campaign slug),
  the donor codes a chat sent with /mycode, the keys of notifications already delivered, delivery times
  (for the hourly cap) and the last audit verdict per campaign (bot/follow.py). /unfollow deletes it all.
- reminders: chat_id -> campaign slug, only for chats that asked for vote-deadline
  reminders (bot/reminders.py), plus marks of reminders already sent. No donor code.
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
CREATE TABLE IF NOT EXISTS reminders (
    chat_id INTEGER NOT NULL,
    campaign_slug TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, campaign_slug)
);
CREATE TABLE IF NOT EXISTS reminders_sent (
    chat_id INTEGER NOT NULL,
    mark TEXT NOT NULL,
    PRIMARY KEY (chat_id, mark)
);
CREATE TABLE IF NOT EXISTS follows (
    chat_id INTEGER NOT NULL,
    campaign_slug TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, campaign_slug)
);
CREATE TABLE IF NOT EXISTS my_codes (
    chat_id INTEGER NOT NULL,
    donor_code TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, donor_code)
);
CREATE TABLE IF NOT EXISTS notif_sent (
    chat_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    PRIMARY KEY (chat_id, key)
);
CREATE TABLE IF NOT EXISTS notif_log (
    chat_id INTEGER NOT NULL,
    sent_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS notif_log_chat ON notif_log(chat_id, sent_at);
CREATE TABLE IF NOT EXISTS bot_meta (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
"""
MAX_FOLLOWS = 10
MAX_CODES = 5


class BotStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def __del__(self) -> None:
        # dropped without close(): release the SQLite handle anyway (no ResourceWarning)
        db = getattr(self, "db", None)
        if db is not None:
            try:
                db.close()
            except Exception:
                pass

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

    # vote-deadline reminders (chat <-> campaign, never a donor code)
    def add_reminder(self, chat_id: int, campaign_slug: str, now: float | None = None) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO reminders(chat_id, campaign_slug, created_at) VALUES(?, ?, ?)",
                (chat_id, campaign_slug, int(now if now is not None else time.time())),
            )

    def drop_reminder(self, chat_id: int, campaign_slug: str) -> bool:
        with self.db:
            cur = self.db.execute("DELETE FROM reminders WHERE chat_id=? AND campaign_slug=?", (chat_id, campaign_slug))
            if not self.db.execute("SELECT 1 FROM reminders WHERE chat_id=?", (chat_id,)).fetchone():
                self.db.execute("DELETE FROM reminders_sent WHERE chat_id=?", (chat_id,))
        return cur.rowcount > 0

    def reminders(self, chat_id: int | None = None) -> list[tuple[int, str]]:
        if chat_id is None:
            return self.db.execute("SELECT chat_id, campaign_slug FROM reminders ORDER BY created_at").fetchall()
        return self.db.execute(
            "SELECT chat_id, campaign_slug FROM reminders WHERE chat_id=? ORDER BY created_at", (chat_id,)
        ).fetchall()

    def has_reminder(self, chat_id: int, campaign_slug: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM reminders WHERE chat_id=? AND campaign_slug=?", (chat_id, campaign_slug)
        ).fetchone() is not None

    def reminder_sent(self, chat_id: int, mark: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM reminders_sent WHERE chat_id=? AND mark=?", (chat_id, mark)
        ).fetchone() is not None

    def mark_reminder(self, chat_id: int, mark: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO reminders_sent(chat_id, mark) VALUES(?, ?)", (chat_id, mark))

    # /follow subscriptions, /mycode codes, delivered keys (bot/follow.py)
    def add_follow(self, chat_id: int, slug: str, now: float | None = None) -> bool:
        """False when the chat already follows MAX_FOLLOWS funds (a re-follow is always fine)."""
        if not self.is_following(chat_id, slug) and len(self.follows(chat_id)) >= MAX_FOLLOWS:
            return False
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO follows(chat_id, campaign_slug, created_at) VALUES(?, ?, ?)",
                            (chat_id, slug, int(now if now is not None else time.time())))
        return True

    def drop_follow(self, chat_id: int, slug: str) -> bool:
        with self.db:
            cur = self.db.execute("DELETE FROM follows WHERE chat_id=? AND campaign_slug=?", (chat_id, slug))
        return cur.rowcount > 0

    def is_following(self, chat_id: int, slug: str) -> bool:
        return self.db.execute("SELECT 1 FROM follows WHERE chat_id=? AND campaign_slug=?",
                               (chat_id, slug)).fetchone() is not None

    def follows(self, chat_id: int | None = None) -> list[tuple[int, str]]:
        if chat_id is None:
            return self.db.execute("SELECT chat_id, campaign_slug FROM follows ORDER BY created_at").fetchall()
        return self.db.execute("SELECT chat_id, campaign_slug FROM follows WHERE chat_id=? ORDER BY created_at",
                               (chat_id,)).fetchall()

    def add_my_code(self, chat_id: int, code: str, now: float | None = None) -> bool:
        have = self.my_codes(chat_id)
        if code not in have and len(have) >= MAX_CODES:
            return False
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO my_codes(chat_id, donor_code, created_at) VALUES(?, ?, ?)",
                            (chat_id, code, int(now if now is not None else time.time())))
        return True

    def my_codes(self, chat_id: int | None = None) -> list[str] | list[tuple[int, str]]:
        if chat_id is None:
            return self.db.execute("SELECT chat_id, donor_code FROM my_codes").fetchall()
        return [r[0] for r in self.db.execute(
            "SELECT donor_code FROM my_codes WHERE chat_id=? ORDER BY created_at", (chat_id,))]

    def notif_done(self, chat_id: int) -> set[str]:
        return {r[0] for r in self.db.execute("SELECT key FROM notif_sent WHERE chat_id=?", (chat_id,))}

    def mark_notif(self, chat_id: int, keys: list[str], now: float | None = None, delivered: bool = True) -> None:
        """Remember keys as handled. ``delivered``: one message went out (counts toward the hourly cap)."""
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO notif_sent(chat_id, key) VALUES(?, ?)",
                                [(chat_id, k) for k in keys])
            if delivered:
                self.db.execute("INSERT INTO notif_log(chat_id, sent_at) VALUES(?, ?)",
                                (chat_id, int(now if now is not None else time.time())))

    def sent_last_hour(self, chat_id: int, now: float | None = None) -> int:
        cutoff = int((now if now is not None else time.time()) - 3600)
        with self.db:
            self.db.execute("DELETE FROM notif_log WHERE sent_at < ?", (cutoff,))
        return self.db.execute("SELECT COUNT(*) FROM notif_log WHERE chat_id=?", (chat_id,)).fetchone()[0]

    def get_meta(self, k: str) -> str | None:
        row = self.db.execute("SELECT v FROM bot_meta WHERE k=?", (k,)).fetchone()
        return row[0] if row else None

    def set_meta(self, k: str, v: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO bot_meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    def unfollow_all(self, chat_id: int) -> int:
        """Delete every follow, code, delivered key and delivery time of this chat (the language stays)."""
        n = 0
        with self.db:
            for table in ("follows", "my_codes", "notif_sent", "notif_log"):
                cur = self.db.execute(f"DELETE FROM {table} WHERE chat_id=?", (chat_id,))
                if table in ("follows", "my_codes"):
                    n += cur.rowcount
        return n

    def forget_chat(self, chat_id: int) -> int:
        """Delete everything about this chat. Returns how many codes and reminders were unlinked."""
        with self.db:
            cur = self.db.execute("DELETE FROM watches WHERE chat_id=?", (chat_id,))
            n = cur.rowcount
            cur = self.db.execute("DELETE FROM reminders WHERE chat_id=?", (chat_id,))
            n += cur.rowcount
            self.db.execute("DELETE FROM reminders_sent WHERE chat_id=?", (chat_id,))
            self.db.execute("DELETE FROM chat_lang WHERE chat_id=?", (chat_id,))
        return n + self.unfollow_all(chat_id)
