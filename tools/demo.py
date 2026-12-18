"""Offline demo with seeded DEMO DATA: python -m tools demo [--port 8000] [--autopay 5]

Starts the app on the deterministic MockChain with a fresh database: three campaigns, three
proposals (approved and paid, open, rejected), weighted votes, a replayed vote key that is
ignored, two mock spends the rules flag (before_finality, not_approved), a foreign memo, a broken memo and a transaction in the mempool. Payment links and votes
you create are "paid" by the demo chain after --autopay seconds. The page shows a DEMO DATA
banner; nothing here is real money and the demo addresses have no keys behind them.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOMENT = """  MOCK MOMENT "spends the rules do not count" (mock rows, not real payments):
    P1 has a spend paid before its result was final  -> flag before_finality
    P3 was rejected, yet a spend names it             -> flag not_approved
    both are listed under the proposal and left out of the counted spend;
    the audit reports them as FAIL on purpose ("spends backed by the vote")
  check of these numbers against the same mock chain:
    MOCK_FLAGGED_SPENDS=1 python -m core.audit verify --mock
"""
BANNER = """
==============================================================
  Ashyq Qor  --  DEMO DATA (MockChain, no real coins, offline)
==============================================================
  page:       http://{host}:{port}
  database:   {db} (fresh)
  autopay:    requests and votes are mined ~{autopay} s after you create them
  demo vote keys (public fixtures, paste one into "Vote" on P2):
{keys}
{moment}  Ctrl+C to stop
"""


def port_busy(host: str, port: int) -> bool:
    import socket

    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def prepare(db: Path) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    for p in db.parent.glob(db.name + "*"):
        p.unlink()


def env_for(db: Path, autopay: float, sync_interval: float, flagged: bool = True) -> dict[str, str]:
    env = {"CHAIN": "mock", "ASHYQ_DB": str(db), "MOCK_AUTOPAY": str(autopay), "SYNC_INTERVAL": str(sync_interval)}
    if flagged:
        env["MOCK_FLAGGED_SPENDS"] = "1"
    return env


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools demo", description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--autopay", type=float, default=5.0, help="seconds until the demo chain pays a request")
    ap.add_argument("--sync-interval", type=float, default=2.0)
    ap.add_argument("--db", default=str(ROOT / "data" / "demo.sqlite"))
    ap.add_argument("--plain", action="store_true", help="without the two mock spends that the rules flag")
    ap.add_argument("--dry-run", action="store_true", help="prepare and print, do not start the server")
    a = ap.parse_args(argv)

    from core.chain_mock import DEMO_VOTERS, demo_voter_code
    from core.votekey import format_seed

    if not a.dry_run and port_busy(a.host, a.port):
        print(f"Port {a.port} is already in use (maybe the demo is already running: open http://{a.host}:{a.port}).\n"
              f"Pick another one: python -m tools demo --port {a.port + 1}")
        return 2
    db = Path(a.db)
    prepare(db)
    os.environ.update(env_for(db, a.autopay, a.sync_interval, not a.plain))
    keys = "\n".join(f"    {name:<7} {format_seed(seed)}   donor code {demo_voter_code(name)}"
                     for name, seed in DEMO_VOTERS.items())
    print(BANNER.format(host=a.host, port=a.port, db=db, autopay=a.autopay, keys=keys,
                        moment="" if a.plain else MOMENT))
    if a.dry_run:
        return 0
    import uvicorn

    from api.main import create_app

    uvicorn.run(create_app(), host=a.host, port=a.port, access_log=False, log_level="warning", server_header=False)
    return 0
