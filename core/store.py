"""SQLite storage: campaigns, ledger, payment requests, sync metadata.

The ledger is keyed by (txid, direction) and every write is an idempotent
upsert, so replaying the same chain data any number of times is safe.
Confirmations are recomputed from the stored tip height on every sync.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable, Literal

from .memo import normalize_donor_code, MemoError
from .models import Campaign, LedgerTx, PaymentRequest, utc_now_iso

DEFAULT_DB_PATH = Path("data") / "ashyq.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
    slug        TEXT PRIMARY KEY,
    title_kk    TEXT NOT NULL,
    title_ru    TEXT NOT NULL,
    title_en    TEXT NOT NULL,
    address     TEXT NOT NULL,
    goal_zat    INTEGER NOT NULL CHECK (goal_zat >= 0),
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    txid          TEXT NOT NULL,
    direction     TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    campaign_slug TEXT,
    amount_zat    INTEGER NOT NULL CHECK (amount_zat >= 0),
    memo_raw      TEXT NOT NULL DEFAULT '',
    donor_code    TEXT,
    note          TEXT NOT NULL DEFAULT '',
    block_height  INTEGER,
    confirmations INTEGER NOT NULL DEFAULT 0,
    seen_at       TEXT NOT NULL,
    PRIMARY KEY (txid, direction)
);
CREATE INDEX IF NOT EXISTS ledger_campaign ON ledger (campaign_slug, direction);
CREATE INDEX IF NOT EXISTS ledger_donor ON ledger (donor_code);
CREATE INDEX IF NOT EXISTS ledger_height ON ledger (block_height);
CREATE TABLE IF NOT EXISTS requests (
    donor_code    TEXT PRIMARY KEY,
    campaign_slug TEXT NOT NULL,
    address       TEXT NOT NULL,
    amount_zat    INTEGER,
    memo          TEXT NOT NULL,
    uri           TEXT NOT NULL,
    qr_png_path   TEXT,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""

_LEDGER_COLS = (
    "txid, campaign_slug, direction, amount_zat, memo_raw, donor_code, note, "
    "block_height, confirmations, seen_at"
)

UpsertResult = Literal["inserted", "updated", "unchanged"]


def _row_to_tx(r: sqlite3.Row) -> LedgerTx:
    return LedgerTx(
        txid=r["txid"],
        campaign_slug=r["campaign_slug"],
        direction=r["direction"],
        amount_zat=r["amount_zat"],
        memo_raw=r["memo_raw"],
        donor_code=r["donor_code"],
        note=r["note"],
        block_height=r["block_height"],
        confirmations=r["confirmations"],
        seen_at=r["seen_at"],
    )


def _row_to_campaign(r: sqlite3.Row) -> Campaign:
    return Campaign(**{k: r[k] for k in r.keys()})


class Store:
    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL" if self.path != ":memory:" else "PRAGMA journal_mode=MEMORY")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # --- campaigns -------------------------------------------------------

    def upsert_campaign(self, c: Campaign) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO campaigns (slug, title_kk, title_ru, title_en, address, goal_zat, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(slug) DO UPDATE SET title_kk=excluded.title_kk, title_ru=excluded.title_ru,
                     title_en=excluded.title_en, address=excluded.address, goal_zat=excluded.goal_zat""",
                (c.slug, c.title_kk, c.title_ru, c.title_en, c.address, c.goal_zat, c.created_at),
            )

    def get_campaign(self, slug: str) -> Campaign | None:
        r = self.conn.execute("SELECT * FROM campaigns WHERE slug = ?", (slug,)).fetchone()
        return _row_to_campaign(r) if r else None

    def list_campaigns(self) -> list[Campaign]:
        rows = self.conn.execute("SELECT * FROM campaigns ORDER BY created_at, slug").fetchall()
        return [_row_to_campaign(r) for r in rows]

    def campaign_slugs(self) -> set[str]:
        return {r[0] for r in self.conn.execute("SELECT slug FROM campaigns")}

    # --- ledger ----------------------------------------------------------

    def upsert_tx(self, tx: LedgerTx) -> UpsertResult:
        """Insert or update by (txid, direction). seen_at keeps the first value."""
        if tx.direction not in ("in", "out"):
            raise ValueError(f"direction must be 'in' or 'out', got {tx.direction!r}")
        if tx.amount_zat < 0:
            raise ValueError("amount_zat must not be negative")
        with self._lock:
            old = self.conn.execute(
                f"SELECT {_LEDGER_COLS} FROM ledger WHERE txid = ? AND direction = ?", (tx.txid, tx.direction)
            ).fetchone()
            if old is None:
                self.conn.execute(
                    f"INSERT INTO ledger ({_LEDGER_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        tx.txid, tx.campaign_slug, tx.direction, tx.amount_zat, tx.memo_raw or "",
                        tx.donor_code, tx.note or "", tx.block_height, tx.confirmations, tx.seen_at,
                    ),
                )
                return "inserted"
            new_vals = (
                tx.campaign_slug, tx.amount_zat, tx.memo_raw or "", tx.donor_code, tx.note or "",
                tx.block_height, tx.confirmations,
            )
            old_vals = (
                old["campaign_slug"], old["amount_zat"], old["memo_raw"], old["donor_code"], old["note"],
                old["block_height"], old["confirmations"],
            )
            if new_vals == old_vals:
                return "unchanged"
            self.conn.execute(
                """UPDATE ledger SET campaign_slug=?, amount_zat=?, memo_raw=?, donor_code=?, note=?,
                   block_height=?, confirmations=? WHERE txid=? AND direction=?""",
                (*new_vals, tx.txid, tx.direction),
            )
            return "updated"

    def upsert_many(self, txs: Iterable[LedgerTx]) -> dict[str, int]:
        counts = {"inserted": 0, "updated": 0, "unchanged": 0}
        with self._lock:
            self.conn.execute("BEGIN")
            try:
                for tx in txs:
                    counts[self.upsert_tx(tx)] += 1
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
        return counts

    def get_tx(self, txid: str, direction: str = "in") -> LedgerTx | None:
        r = self.conn.execute(
            f"SELECT {_LEDGER_COLS} FROM ledger WHERE txid = ? AND direction = ?", (txid, direction)
        ).fetchone()
        return _row_to_tx(r) if r else None

    def list_ledger(
        self, campaign_slug: str | None = None, direction: str | None = None, *, unassigned: bool = False
    ) -> list[LedgerTx]:
        """Newest first. ``unassigned=True`` selects rows with no campaign."""
        where, args = [], []
        if unassigned:
            where.append("campaign_slug IS NULL")
        elif campaign_slug is not None:
            where.append("campaign_slug = ?")
            args.append(campaign_slug)
        if direction is not None:
            where.append("direction = ?")
            args.append(direction)
        sql = f"SELECT {_LEDGER_COLS} FROM ledger"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY block_height IS NOT NULL, block_height DESC, seen_at DESC, txid"
        return [_row_to_tx(r) for r in self.conn.execute(sql, args)]

    def totals(self, campaign_slug: str | None = None, *, min_confirmations: int = 1) -> dict[str, int]:
        """raised/spent/balance over confirmed rows, plus pending incoming.

        Without ``campaign_slug`` the totals cover the whole fund, including
        transactions that could not be attributed to a campaign.
        """
        where, args = "", []
        if campaign_slug is not None:
            where, args = "WHERE campaign_slug = ?", [campaign_slug]
        r = self.conn.execute(
            f"""SELECT
                  COALESCE(SUM(CASE WHEN direction='in'  AND confirmations >= ? THEN amount_zat END), 0),
                  COALESCE(SUM(CASE WHEN direction='out' AND confirmations >= ? THEN amount_zat END), 0),
                  COALESCE(SUM(CASE WHEN direction='in'  AND confirmations <  ? THEN amount_zat END), 0),
                  COALESCE(SUM(CASE WHEN direction='out' AND confirmations <  ? THEN amount_zat END), 0),
                  COALESCE(SUM(CASE WHEN direction='in'  AND confirmations >= ? THEN 1 END), 0)
                FROM ledger {where}""",
            [min_confirmations] * 5 + args,
        ).fetchone()
        raised, spent, pending_in, pending_out, donations = r
        return {
            "raised_zat": raised,
            "spent_zat": spent,
            "balance_zat": raised - spent,
            "pending_in_zat": pending_in,
            "pending_out_zat": pending_out,
            "donations": donations,
        }

    def lookup_donor(self, donor_code: str) -> list[LedgerTx]:
        """All incoming transactions carrying this donor code (normalised)."""
        try:
            code = normalize_donor_code(donor_code)
        except MemoError:
            return []
        rows = self.conn.execute(
            f"SELECT {_LEDGER_COLS} FROM ledger WHERE donor_code = ? AND direction = 'in' "
            "ORDER BY block_height IS NOT NULL, block_height DESC",
            (code,),
        )
        return [_row_to_tx(r) for r in rows]

    def find_by_donor_code(self, donor_code: str) -> LedgerTx | None:
        found = self.lookup_donor(donor_code)
        return found[0] if found else None

    def unmine_above(self, height: int) -> int:
        """Reorg: rows mined above ``height`` go back to unconfirmed."""
        with self._lock:
            cur = self.conn.execute(
                "UPDATE ledger SET block_height = NULL, confirmations = 0 WHERE block_height > ?", (height,)
            )
            return cur.rowcount

    def refresh_confirmations(self, tip: int) -> None:
        with self._lock:
            self.conn.execute(
                """UPDATE ledger SET confirmations = CASE
                     WHEN block_height IS NULL OR block_height > ? THEN 0
                     ELSE ? - block_height + 1 END""",
                (tip, tip),
            )

    def drop_unmined_missing(self, seen_txids: set[tuple[str, str]]) -> int:
        """Remove unmined rows that the chain no longer reports (expired/dropped)."""
        with self._lock:
            rows = self.conn.execute("SELECT txid, direction FROM ledger WHERE block_height IS NULL").fetchall()
            gone = [(r[0], r[1]) for r in rows if (r[0], r[1]) not in seen_txids]
            for txid, d in gone:
                self.conn.execute("DELETE FROM ledger WHERE txid = ? AND direction = ?", (txid, d))
            return len(gone)

    # --- requests --------------------------------------------------------

    def save_request(self, req: PaymentRequest, created_at: str | None = None) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO requests (donor_code, campaign_slug, address, amount_zat, memo, uri, qr_png_path, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    req.donor_code, req.campaign_slug, req.address, req.amount_zat, req.memo, req.uri,
                    req.qr_png_path, created_at or utc_now_iso(),
                ),
            )

    def get_request(self, donor_code: str) -> PaymentRequest | None:
        try:
            code = normalize_donor_code(donor_code)
        except MemoError:
            return None
        r = self.conn.execute(
            "SELECT donor_code, campaign_slug, address, amount_zat, memo, uri, qr_png_path FROM requests "
            "WHERE donor_code = ?",
            (code,),
        ).fetchone()
        return PaymentRequest(**{k: r[k] for k in r.keys()}) if r else None

    def donor_code_exists(self, donor_code: str) -> bool:
        q1 = self.conn.execute("SELECT 1 FROM requests WHERE donor_code = ?", (donor_code,)).fetchone()
        q2 = self.conn.execute("SELECT 1 FROM ledger WHERE donor_code = ? LIMIT 1", (donor_code,)).fetchone()
        return bool(q1 or q2)

    # --- sync metadata ---------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        r = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return r[0] if r else None

    def set_meta(self, key: str, value: str | None) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_cursor(self) -> int | None:
        v = self.get_meta("sync_cursor")
        return int(v) if v is not None else None

    def set_cursor(self, height: int | None) -> None:
        self.set_meta("sync_cursor", None if height is None else str(height))

    def get_tip(self) -> int | None:
        v = self.get_meta("tip_height")
        return int(v) if v is not None else None

    def last_sync(self) -> str | None:
        return self.get_meta("last_sync")
