"""CHAIN=replay: the second live testnet run (19 Dec 2026) served from its committed files, no wallet or network.

The rows are exactly those of the audit snapshot the fund's watch-only wallet exported after the run
(docs/runs/live-run-2.audit.json, checked against its rows_sha256), the campaigns and proposal P1 are
those of the run's fund file (docs/runs/live-run-2.fund.json), the viewing key is fund 2's public key
(infra/fund2.ufvk.txt). Campaign addresses are fund 2 addresses the wallet export shows
(docs/runs/live-run-2.wallet-export.json): the one the donors paid, and the fund's own anchor address.

This is a replay of a real run, not a live chain: nothing moves, the tip stays at the audit height.
The app always runs it as a read-only public demo; the donor sandbox gets its own copy per visitor.
Docs: docs/PUBLIC_DEMO.md, docs/LIVE_RUN.md
"""
from __future__ import annotations

import json
from pathlib import Path

from core.audit import ExportChain
from core.chain_mock import MockChain, _Raw, demo_txid
from core.governance import load_proposal
from core.models import Campaign, utc_now_iso

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "docs" / "runs"
AUDIT_FILE = RUNS / "live-run-2.audit.json"
FUND_FILE = RUNS / "live-run-2.fund.json"
WALLET_FILE = RUNS / "live-run-2.wallet-export.json"
UFVK_FILE = ROOT / "infra" / "fund2.ufvk.txt"
BIRTHDAY_FILE = ROOT / "infra" / "fund2.birthday.txt"
RUN_DATE = "2026-12-19"
RUN_STARTED = "2026-12-19T02:08:54+00:00"  # docs/LIVE_RUN.md
# repo-relative names the page shows next to the replay (never an absolute path)
INFO = {"date": RUN_DATE, "record": "docs/LIVE_RUN.md", "export": "docs/runs/live-run-2.audit.json",
        "ufvk_file": "infra/fund2.ufvk.txt"}


def _addresses() -> dict[str, str]:
    """Fund 2 addresses from the wallet export: where the run's donations came in, and the fund's own address
    (the receiving side of the anchor self-transfer). All campaigns share the fund account; the memo names the campaign."""
    res = json.loads(WALLET_FILE.read_text(encoding="utf-8"))["result"]
    paid = next(t["address"] for t in res if t["category"] == "receive" and "|VOTE|" not in t["memoStr"]
                and "|PROP|" not in t["memoStr"])
    own = next(t["address"] for t in res if t["category"] == "receive" and "|PROP|" in t["memoStr"])
    return {"baspana-almaty": paid, "*": own}


class ReplayChain(MockChain):
    """A MockChain loaded with the run's rows instead of the demo fixtures (so the sandbox can copy it)."""

    replay = INFO

    def __init__(self) -> None:
        doc = json.loads(AUDIT_FILE.read_text(encoding="utf-8"))
        rows = ExportChain(doc).list_transactions()  # checks the format and rows_sha256
        super().__init__(tip=int(doc["tip_height"]), fixtures=False)
        self.network = doc["network"]
        self._txs = [_Raw(t.txid, t.direction, t.amount_zat, t.memo_raw, t.block_height, t.seen_at, t.pool) for t in rows]
        self._n = len(self._txs)
        fund = json.loads(FUND_FILE.read_text(encoding="utf-8"))
        addr = _addresses()
        self.campaigns = [Campaign(slug=c["slug"], title_kk=c["title_kk"], title_ru=c["title_ru"], title_en=c["title_en"],
                                   address=addr.get(c["slug"], addr["*"]), goal_zat=int(c["goal_zat"]),
                                   created_at=RUN_STARTED)
                          for c in fund["campaigns"]]
        self.proposals = [load_proposal(p) for p in doc["proposals"]]
        self.viewing_key = UFVK_FILE.read_text(encoding="ascii").strip()
        self.birthday = int(BIRTHDAY_FILE.read_text(encoding="ascii").strip())

    def add_tx(self, direction: str, amount_zat: int, memo: str, **kw) -> str:
        """Sandbox only (a visitor's private copy): a pretend payment, dated now and never on CipherScan."""
        kw.setdefault("txid", "sandbox-" + demo_txid(f"replay-{self._n + 1}")[:24])  # not a txid: no explorer link
        tid = super().add_tx(direction, amount_zat, memo, **kw)
        self._txs[-1].seen_at = utc_now_iso()
        return tid
