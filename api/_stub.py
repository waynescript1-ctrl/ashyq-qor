"""Local stand-in for `core` until the shared package lands.

Implements the shapes from CONTRACT.md (Campaign, LedgerTx, PaymentRequest,
a deterministic mock chain, a SQLite store and the ZIP-321 link builder) so
the API and the page can run on their own. `api/backend.py` prefers the real
`core` modules whenever they import.
"""
from __future__ import annotations

import base64
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

ZAT_PER_ZEC = 100_000_000
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
MEMO_PREFIX = "AQ1"


# ---------------------------------------------------------------- models
@dataclass
class Campaign:
    slug: str
    title_kk: str
    title_ru: str
    title_en: str
    address: str
    goal_zat: int
    created_at: int


@dataclass
class LedgerTx:
    txid: str
    campaign_slug: str | None
    direction: str  # "in" | "out"
    amount_zat: int
    memo_raw: str
    donor_code: str | None
    note: str
    block_height: int | None
    confirmations: int
    seen_at: int


@dataclass
class PaymentRequest:
    campaign_slug: str
    address: str
    amount_zat: int
    donor_code: str
    memo: str
    uri: str
    qr_png_path: str | None = None


def to_dict(obj) -> dict:
    return asdict(obj)


# ---------------------------------------------------------------- memo + links
def new_donor_code() -> str:
    return "".join(secrets.choice(CROCKFORD) for _ in range(8))


def normalize_code(code: str) -> str:
    """Crockford decoding rules: case-insensitive, O->0, I/L->1, dashes ignored."""
    code = code.strip().upper().replace("-", "").replace(" ", "")
    return code.translate(str.maketrans({"O": "0", "I": "1", "L": "1"}))


def parse_memo(memo: str) -> dict | None:
    parts = (memo or "").split("|", 3)
    if len(parts) < 3 or parts[0] != MEMO_PREFIX:
        return None
    slug, tag = parts[1], parts[2]
    text = parts[3] if len(parts) > 3 else ""
    if tag == "OUT":
        return {"slug": slug, "direction": "out", "donor_code": None, "note": text}
    return {"slug": slug, "direction": "in", "donor_code": tag, "note": text}


def format_zec(amount_zat: int) -> str:
    whole, frac = divmod(amount_zat, ZAT_PER_ZEC)
    frac_s = f"{frac:08d}".rstrip("0")
    return f"{whole}.{frac_s}" if frac_s else str(whole)


def build_uri(address: str, amount_zat: int, memo: str) -> str:
    memo_b64 = base64.urlsafe_b64encode(memo.encode()).decode().rstrip("=")
    return f"zcash:{address}?amount={format_zec(amount_zat)}&memo={memo_b64}"


def make_request(campaign: Campaign, amount_zat: int, note: str = "") -> PaymentRequest:
    code = new_donor_code()
    memo = f"{MEMO_PREFIX}|{campaign.slug}|{code}|{note}".rstrip("|")
    return PaymentRequest(
        campaign_slug=campaign.slug,
        address=campaign.address,
        amount_zat=amount_zat,
        donor_code=code,
        memo=memo,
        uri=build_uri(campaign.address, amount_zat, memo),
    )


# ---------------------------------------------------------------- mock chain
DAY = 86_400
T0 = 1_797_300_000  # fixed epoch (mid-December 2026) so fixtures are deterministic

_ADDR = {
    "dos-shelter": "utest1dosshelter9q8x7mock0000000000000000000000000000000000000000000000000000000000000000k3",
    "hearing-aid": "utest1hearingaid4w2zmock0000000000000000000000000000000000000000000000000000000000000000p7",
    "robotics-taraz": "utest1roboticstaraz6mock000000000000000000000000000000000000000000000000000000000000000000m2",
}

FIXTURE_CAMPAIGNS = [
    Campaign("dos-shelter", "«Дос» баспанасының иттеріне азық",
             "Корм для собак приюта «Дос»", "Food for the dogs at Dos shelter",
             _ADDR["dos-shelter"], 12 * ZAT_PER_ZEC, T0 - 20 * DAY),
    Campaign("hearing-aid", "Жеті жасар Әлидің есту аппараты",
             "Слуховой аппарат для семилетнего Али", "A hearing aid for seven-year-old Ali",
             _ADDR["hearing-aid"], 30 * ZAT_PER_ZEC, T0 - 12 * DAY),
    Campaign("robotics-taraz", "Тараздағы мектеп үйірмесіне робот жинақтары",
             "Наборы роботов для школьного кружка в Таразе", "Robot kits for a school club in Taraz",
             _ADDR["robotics-taraz"], 8 * ZAT_PER_ZEC, T0 - 6 * DAY),
]

# (slug, direction, zec, donor_code or None, note, hours after T0-20d, height)
_RAW = [
    ("dos-shelter", "in", 0.5, "7K3MQ2XA", "", 2, 3_120_010),
    ("dos-shelter", "in", 1.2, "H9PRT4VD", "сәттілік!", 30, 3_120_890),
    ("dos-shelter", "in", 0.25, "M2C8WQ1E", "", 51, 3_121_400),
    ("dos-shelter", "in", 2.0, "Q6ZJ0N5B", "Барсик үшін", 76, 3_122_100),
    ("dos-shelter", "out", 1.8, None, "Чек №12, 60 кг құрғақ азық, «Зоомир» Алматы", 98, 3_122_700),
    ("dos-shelter", "in", 0.75, "4TGV8KRS", "", 120, 3_123_300),
    ("dos-shelter", "in", 3.0, "XW7D2PHM", "", 160, 3_124_350),
    ("dos-shelter", "in", 0.1, "B5N1FJ9C", "аз да болса", 190, 3_125_200),
    ("dos-shelter", "out", 0.9, None, "Чек №13, ветеринар: 4 итке екпе", 230, 3_126_150),
    ("dos-shelter", "in", 1.0, "R8E3YK6T", "", 300, 3_128_000),
    ("dos-shelter", "in", 0.4, "D1A7MZ4W", "", 410, 3_131_000),
    ("dos-shelter", "out", 1.25, None, "Чек №14, вольерге 2 жылытқыш", 440, 3_131_800),
    ("dos-shelter", "in", 0.6, "S3K9PV2G", "", 470, 3_132_650),
    ("hearing-aid", "in", 5.0, "J4W8C1NQ", "", 200, 3_126_000),
    ("hearing-aid", "in", 0.3, "Z7T2MA6H", "", 230, 3_126_800),
    ("hearing-aid", "in", 2.5, "E9V5BK3R", "Әлиге амандық", 260, 3_127_600),
    ("hearing-aid", "in", 1.0, "N6D4XG8P", "", 300, 3_128_700),
    ("hearing-aid", "out", 4.0, None, "«Аудиомед» клиникасы, алдын ала төлем, шот №А-311", 330, 3_129_500),
    ("hearing-aid", "in", 7.5, "C2R7HQ9K", "", 390, 3_131_200),
    ("hearing-aid", "in", 0.8, "W5M1TZ4F", "", 455, 3_133_000),
    ("robotics-taraz", "in", 0.5, "P8G3KD7X", "", 340, 3_130_100),
    ("robotics-taraz", "in", 1.5, "T1Q6VN2M", "Тараз алға!", 380, 3_131_000),
    ("robotics-taraz", "in", 0.2, "K4H9AW5E", "", 430, 3_132_400),
]


class MockChain:
    """Deterministic ledger plus donations that 'arrive' for pending requests."""

    tip = 3_133_420

    def __init__(self, autopay_after: float | None = None, store: "Store | None" = None):
        self.autopay_after = autopay_after
        self.store = store

    def tip_height(self) -> int:
        return self.tip

    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]:
        out: list[LedgerTx] = []
        for i, (slug, d, zec, code, note, hours, height) in enumerate(_RAW):
            if since_height is not None and height <= since_height:
                continue
            amount = round(zec * ZAT_PER_ZEC)
            memo = f"{MEMO_PREFIX}|{slug}|{'OUT' if d == 'out' else code}|{note}".rstrip("|")
            out.append(LedgerTx(
                txid=_fake_txid(i),
                campaign_slug=slug, direction=d, amount_zat=amount, memo_raw=memo,
                donor_code=code, note=note, block_height=height,
                confirmations=self.tip - height + 1, seen_at=T0 - 20 * DAY + hours * 3600,
            ))
        if self.autopay_after is not None and self.store is not None:
            now = time.time()
            for req in self.store.pending_requests(older_than=now - self.autopay_after):
                out.append(LedgerTx(
                    txid=_fake_txid(-1, salt=req["donor_code"]),
                    campaign_slug=req["campaign_slug"], direction="in",
                    amount_zat=req["amount_zat"], memo_raw=req["memo"],
                    donor_code=req["donor_code"], note=(parse_memo(req["memo"]) or {}).get("note", ""),
                    block_height=None, confirmations=0, seen_at=int(now),
                ))
        return out


def _fake_txid(i: int, salt: str = "") -> str:
    import hashlib
    return hashlib.sha256(f"ashyq-mock-{i}-{salt}".encode()).hexdigest()


# ---------------------------------------------------------------- store
class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS campaigns(slug TEXT PRIMARY KEY, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ledger(
                txid TEXT, direction TEXT, campaign_slug TEXT, donor_code TEXT,
                block_height INTEGER, data TEXT NOT NULL, PRIMARY KEY(txid, direction));
            CREATE TABLE IF NOT EXISTS requests(
                donor_code TEXT PRIMARY KEY, campaign_slug TEXT, amount_zat INTEGER,
                memo TEXT, created_at REAL);
        """)

    def upsert_campaign(self, c: Campaign) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO campaigns VALUES(?,?)", (c.slug, json.dumps(to_dict(c))))
            self.db.commit()

    def campaigns(self) -> list[Campaign]:
        rows = self.db.execute("SELECT data FROM campaigns ORDER BY rowid").fetchall()
        return [Campaign(**json.loads(r["data"])) for r in rows]

    def campaign(self, slug: str) -> Campaign | None:
        r = self.db.execute("SELECT data FROM campaigns WHERE slug=?", (slug,)).fetchone()
        return Campaign(**json.loads(r["data"])) if r else None

    def upsert_tx(self, tx: LedgerTx) -> None:
        with self._lock:
            self.db.execute(
                "INSERT OR REPLACE INTO ledger VALUES(?,?,?,?,?,?)",
                (tx.txid, tx.direction, tx.campaign_slug, tx.donor_code, tx.block_height, json.dumps(to_dict(tx))),
            )
            if tx.donor_code:
                self.db.execute("DELETE FROM requests WHERE donor_code=?", (tx.donor_code,))
            self.db.commit()

    def ledger(self, slug: str) -> list[LedgerTx]:
        rows = self.db.execute("SELECT data FROM ledger WHERE campaign_slug=?", (slug,)).fetchall()
        txs = [LedgerTx(**json.loads(r["data"])) for r in rows]
        return sorted(txs, key=lambda t: t.seen_at, reverse=True)

    def find_by_code(self, code: str) -> LedgerTx | None:
        r = self.db.execute("SELECT data FROM ledger WHERE donor_code=? AND direction='in'", (code,)).fetchone()
        return LedgerTx(**json.loads(r["data"])) if r else None

    def save_request(self, req: PaymentRequest) -> None:
        with self._lock:
            self.db.execute("INSERT OR REPLACE INTO requests VALUES(?,?,?,?,?)",
                            (req.donor_code, req.campaign_slug, req.amount_zat, req.memo, time.time()))
            self.db.commit()

    def pending_requests(self, older_than: float) -> list[dict]:
        rows = self.db.execute("SELECT * FROM requests WHERE created_at<=?", (older_than,)).fetchall()
        return [dict(r) for r in rows]


def seed(store: Store) -> None:
    for c in FIXTURE_CAMPAIGNS:
        if store.campaign(c.slug) is None:
            store.upsert_campaign(c)


def sync_once(store: Store, chain) -> int:
    txs = chain.list_transactions()
    tip = chain.tip_height()
    for tx in txs:
        if tx.block_height is not None:
            tx.confirmations = max(0, tip - tx.block_height + 1)
        store.upsert_tx(tx)
    return len(txs)


MOCK_VIEWING_KEY = (
    "uviewtest1mockonly7q2k9x4m8t3w6r1y5p0z2c7v4b9n6h3j8d1f5g2s7a4l0e6u9i3o8"
    "qwertyzx5c2v7b4n1m8k6j3h9g0f5d2s7a4p1o8i6u3y9t0r5e2w7q4"
)
