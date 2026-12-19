"""One command from a fresh clone to a running demo: python -m tools quickstart [--port N] [--no-serve]

Works with the system Python (3.12+), before anything is installed, on Windows, Linux and macOS:

  1. makes .venv (if you are not in a virtual environment already) and installs requirements-dev.txt;
  2. walks the main feature on a fresh demo chain, in process: a new campaign and proposal from a fund
     file, the proposal pinned on chain, a donation, a weighted vote, the result final, a spend that
     names the proposal, then the independent recount (PASS/FAIL per number against the app);
  3. checks the evidence of live run 2: crosscheck against the wallet's own list, static replay;
  4. runs a quick subset of the tests (the donor path, the scenario, the replay, the crosscheck);
  5. starts the offline demo on the first free port from 8000 and prints its URL (Ctrl+C stops it).

Nothing here touches a network or a real coin. --no-serve stops after step 4; --skip-tests skips step 4.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_PY = (3, 12)
QUICK_TESTS = ["tests/test_vote_flow.py", "tests/e2e", "tests/test_replay.py", "tests/test_crosscheck.py"]


def say(msg: str) -> None:
    print(msg, flush=True)


def in_venv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def deps_ok() -> bool:
    try:
        import fastapi  # noqa: F401
        import httpx  # noqa: F401
        import pytest  # noqa: F401
        import qrcode  # noqa: F401
    except ImportError:
        return False
    return True


def setup_venv(venv: Path) -> Path | None:
    """Make the venv and install the pinned dependencies; return its python, or None on failure."""
    py = venv_python(venv)
    if not py.exists():
        say(f"[1/5] creating {venv.name} ...")
        r = subprocess.run([sys.executable, "-m", "venv", str(venv)])
        if r.returncode or not py.exists():
            say("cannot create the virtual environment. On Debian/Ubuntu: sudo apt install python3-venv")
            return None
    say("[1/5] installing requirements-dev.txt into .venv (about 20 s the first time) ...")
    r = subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(ROOT / "requirements-dev.txt")])
    if r.returncode:
        say("pip install failed: check the network or a proxy, then run this command again")
        return None
    return py


def free_port(host: str, start: int, tries: int = 50) -> int | None:
    for port in range(start, start + tries):
        with socket.socket() as s:
            try:
                s.bind((host, port))
            except OSError:
                continue
            return port
    return None


def walkthrough() -> bool:
    """The main feature end to end on a fresh demo chain, through the app's own API."""
    import json
    import tempfile

    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app
    from core import votekey
    from core.audit import audit, compare_with_api
    from core.chain_mock import MockChain, demo_address
    from core.governance import FINALITY_DEPTH, proposal_digest
    from core.memo import anchor_memo

    slug, pid, gift, cost = "quickstart-library", 1, 50_000_000, 30_000_000
    chain = MockChain(fixtures=False)
    deadline = chain.tip_height() + 5
    fund = {
        "campaigns": [{"slug": slug, "title_kk": "Ауыл кітапханасы", "title_ru": "Сельская библиотека",
                       "title_en": "Village library", "address": demo_address(slug), "goal_zat": 100_000_000}],
        "proposals": [{"id": pid, "campaign_slug": slug, "title_kk": "Кітап сөрелері", "title_ru": "Книжные полки",
                       "title_en": "Bookshelves", "amount_zat": cost, "recipient": "carpenter (demo)",
                       "deadline_height": deadline}],
    }
    ok = True

    def step(name: str, good: bool, detail: str) -> None:
        nonlocal ok
        ok &= bool(good)
        say(f"  {'PASS' if good else 'FAIL'}  {name}: {detail}")

    with tempfile.TemporaryDirectory() as d:
        fund_file = Path(d) / "fund.json"
        fund_file.write_text(json.dumps(fund, ensure_ascii=False), encoding="utf-8")
        app = create_app(Settings(chain="mock", db_path=str(Path(d) / "app.sqlite"), mock_autopay=0,
                                  rate_limit=False), run_sync_loop=False, chain=chain)
        with TestClient(app) as c:
            backend = app.state.backend

            def settle() -> None:
                for _ in range(3):
                    backend.sync()

            # 1. the fund publishes a campaign and a proposal, and pins the proposal's text on chain
            backend.load_fund_file(fund_file)
            chain.add_tx("out", 10_000, anchor_memo(slug, pid, proposal_digest(backend.store.get_proposal(pid))),
                         mined=True)
            settle()
            camp = c.get(f"/api/campaigns/{slug}")
            step("create campaign", camp.status_code == 200, f"{slug} from a fund file, proposal P{pid} anchored")

            # 2. a donor pays; the vote key seed stays on the donor's side, the server sees the code only
            seed = votekey.generate_seed()
            code = votekey.donor_code_for_seed(seed)
            r = c.post(f"/api/campaigns/{slug}/request", json={"amount_zat": gift, "donor_code": code})
            settle()
            found = c.post("/api/lookup", json={"donor_code": code}).json()
            step("donate", r.status_code == 200 and found.get("amount_zat") == gift,
                 f"0.5 ZEC with donor code {code}, confirmed")

            # 3. the donor votes yes with the key of the next level; the weight is the donation
            level = c.post("/api/voting", json={"donor_code": code}).json()["next_level"]
            v = c.post(f"/api/proposals/{pid}/vote",
                       json={"choice": "yes", "vote_key": votekey.key_at(seed, level), "level": level})
            settle()
            t = c.get(f"/api/proposals/{pid}").json()
            step("vote", v.status_code == 200 and t["yes_zat"] == gift, f"yes with weight {t['yes_zat']} zat")

            # 4. the deadline passes and the result becomes final; only then the fund pays
            chain.mine(deadline + FINALITY_DEPTH + 1 - chain.tip_height())
            chain.add_spend(slug, cost, "Invoice 17: six bookshelves (demo)", proposal_id=pid, mined=True)
            chain.mine()
            settle()
            t = c.get(f"/api/proposals/{pid}").json()
            flags = [s.get("flag") for s in t["spends"] if s.get("flag")]
            step("spend after finality", t["status"] == "approved" and t["spent_zat"] == cost and not flags,
                 f"P{pid} {t['status']}, spent {t['spent_zat']} zat, flags: {', '.join(flags) or 'none'}")

            # 5. the recount from chain rows alone, compared with what the app publishes
            tip = chain.tip_height()
            a = audit(chain.list_transactions(), [slug], [backend.store.get_proposal(pid)], tip)
            lines = a.checks + compare_with_api(a, {slug: c.get(f"/api/campaigns/{slug}").json()},
                                                c.get("/api/proposals").json())
            bad = [name for name, good, _ in lines if not good]
            step("audit", not bad, f"{len(lines) - len(bad)}/{len(lines)} checks" + (f", failed: {bad}" if bad else ""))
        backend.store.close()
    return ok


def run(args: list[str], title: str, py: str) -> bool:
    say(title)
    t0 = time.time()
    r = subprocess.run([py, *args], cwd=ROOT)
    say(f"  ({time.time() - t0:.0f} s)")
    return r.returncode == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools quickstart", description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000, help="first port to try for the demo (default 8000)")
    ap.add_argument("--no-serve", action="store_true", help="stop after the checks, do not start the demo")
    ap.add_argument("--skip-tests", action="store_true", help="skip the quick test subset")
    ap.add_argument("--venv", default=str(ROOT / ".venv"), help="where to make the virtual environment")
    a = ap.parse_args(argv)

    if sys.version_info < MIN_PY:
        say(f"Python {'.'.join(map(str, MIN_PY))}+ is needed, this is {sys.version.split()[0]}. "
            "Install a newer Python (python.org, or `sudo apt install python3.12` on Ubuntu) and run it again.")
        return 2
    if not in_venv():
        py = setup_venv(Path(a.venv))
        if py is None:
            return 1
        say(f"  continuing with {py}")
        return subprocess.call([str(py), "-m", "tools", "quickstart", *(argv if argv is not None else sys.argv[2:])],
                               cwd=ROOT, env={**os.environ, "ASHYQ_QUICKSTART_MADE_VENV": "1"})
    if not deps_ok():
        say("[1/5] installing requirements-dev.txt into this virtual environment ...")
        if subprocess.call([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                            "-r", str(ROOT / "requirements-dev.txt")]):
            return 1
    else:
        say(f"[1/5] Python {sys.version.split()[0]} in {sys.prefix}: dependencies present")

    py = sys.executable
    results: list[tuple[str, bool]] = []
    say("[2/5] main feature on a fresh demo chain: create campaign, donate, vote, spend after finality, audit")
    results.append(("walkthrough", walkthrough()))
    results.append(("crosscheck", run(["-m", "tools", "crosscheck", "docs/runs/live-run-2.audit.json",
                                       "docs/runs/live-run-2.wallet-export.json"],
                                      "[3/5] live run 2: audit rows against the wallet's own transaction list", py)))
    results.append(("replay", run(["-m", "tools", "snapshot", "--chain", "replay"],
                                  "      live run 2: static replay (open the index.html it names)", py)))
    if not a.skip_tests:
        results.append(("tests", run(["-m", "pytest", "-q", "-p", "no:cacheprovider", *QUICK_TESTS],
                                     "[4/5] quick test subset (the full suite: python -m pytest -q)", py)))
    failed = [n for n, good in results if not good]
    say(f"\n{'FAIL: ' + ', '.join(failed) if failed else 'PASS: ' + ', '.join(n for n, _ in results)}")
    if not failed and os.environ.get("ASHYQ_QUICKSTART_MADE_VENV") == "1":
        say("Your shell is not inside .venv yet. Before the next commands run:  "
            + (r".venv\Scripts\activate" if os.name == "nt" else ". .venv/bin/activate"))
    if failed or a.no_serve:
        return 1 if failed else 0

    port = free_port(a.host, a.port)
    if port is None:
        say(f"no free port in {a.port}..{a.port + 49}; try python -m tools demo --port 18000")
        return 1
    say(f"[5/5] offline demo: open http://{a.host}:{port}  (Ctrl+C to stop)")
    try:
        return subprocess.call([py, "-m", "tools", "demo", "--host", a.host, "--port", str(port)], cwd=ROOT)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
