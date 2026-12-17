"""The live scenario (infra/live.py) end to end on the private regtest chain.

Same commands the owner runs on testnet, only with ``--net regtest`` and blocks mined on demand:

  1-4. fresh regtest stack (run_regtest.bring_up): donor with Orchard coinbase, fund wallet,
       watch-only wallet from the fund's UFVK;
  5.   the app (python -m api) as a real HTTP server over the watch-only wallet, FUND_FILE with
       drafts only;
  6.   live.py status / donate A, B / propose --draft 1 / vote A yes, B no / spend before the
       deadline (must be refused) / mine past the deadline / spend / audit / record.

    python infra/regtest/run_live_regtest.py          # fresh chain, stack removed afterwards
    python infra/regtest/run_live_regtest.py --keep   # leave the stack and the app's files

Exit code 0 = every step returned what it should and the audit passed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))

import run_regtest as rt  # noqa: E402

API_PORT = 18480
SLUG = "test"


def live(tmp: Path, *args: str) -> tuple[int, str]:
    cmd = [sys.executable, str(ROOT / "infra" / "live.py"), "--net", "regtest",
           "--api", f"http://127.0.0.1:{API_PORT}", "--fund-file", str(tmp / "fund.json"),
           "--state", str(tmp / "state.json"), "--record-file", str(tmp / "LIVE_RUN.md"),
           "--timeout", "180", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
    out = (r.stdout + r.stderr).rstrip()
    print(f"$ live.py {' '.join(args)}   -> exit {r.returncode}")
    for line in out.splitlines():
        print("    " + line)
    return r.returncode, out


def wait_api(timeout: int = 90) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{API_PORT}/api/health", timeout=5) as r:
                h = json.loads(r.read())
            if h.get("tip_height") and not h.get("error"):
                return
        except Exception:
            pass
        time.sleep(1)
    raise SystemExit("the app did not come up")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()

    ufvk = rt.bring_up()
    tmp = Path(tempfile.mkdtemp(prefix="ashyq-live-regtest-"))
    (tmp / "fund.json").write_text(json.dumps({
        "campaigns": [{"slug": SLUG, "title_kk": "Сынақ", "title_ru": "Тест", "title_en": "Test",
                       "address": "auto", "goal_zat": 100_000_000}],
        "proposals": [],
        "drafts": [{"id": 1, "campaign_slug": SLUG, "title_kk": "Азық", "title_ru": "Корм",
                    "title_en": "Dog food", "amount_zat": 10_100_000, "recipient": "Supplier"}],
    }, ensure_ascii=False), encoding="utf-8")

    print("[5] the app over the watch-only wallet (real HTTP, fund file with drafts only)")
    env = dict(os.environ, CHAIN="zecd", ZECD_URL=f"http://127.0.0.1:{rt.PORTS['watch']}/",
               ZECD_RPC_PASSWORD=rt.PASSWORD, FUND_FILE=str(tmp / "fund.json"),
               ASHYQ_DB=str(tmp / "ashyq.sqlite"), SYNC_INTERVAL="2", ZCASH_NETWORK="regtest",
               RATE_LIMIT="0", VIEWING_KEY=ufvk, VIEWING_KEY_BIRTHDAY="2")
    app = subprocess.Popen([sys.executable, "-m", "api", "--port", str(API_PORT)], cwd=ROOT, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ok = True
    try:
        wait_api()
        print("[6] live.py, step by step")
        expect = [
            (("status",), 0),
            (("donate", "--donor", "A", "--amount", "0.25", "--note", "hello"), 0),
            (("donate", "--donor", "B", "--amount", "0.05"), 0),
            (("mine", "10"), 0),  # coins become spendable for the anchor fee
            (("propose", "--draft", "1", "--blocks", "30"), 0),
            (("vote", "--donor", "A", "--proposal", "1", "--choice", "yes"), 0),
            (("vote", "--donor", "B", "--proposal", "1", "--choice", "no"), 0),
            (("spend", "--proposal", "1", "--receipt", "too early"), 2),
        ]
        for args, code in expect:
            rc, _ = live(tmp, *args)
            if rc != code:
                print(f"FAIL live.py {args[0]}: exit {rc}, expected {code}")
                ok = False
                raise StopIteration
        deadline = json.loads((tmp / "fund.json").read_text(encoding="utf-8"))["proposals"][0]["deadline_height"]
        rt.mine(max(1, deadline - int(rt.zebra("getblockcount")) + 11))
        for args, code in [
            (("spend", "--proposal", "1", "--receipt", "receipt 12, dog food 10 kg"), 0),
            (("mine", "2"), 0),
            (("audit",), 0),
            (("record", "--note", "regtest run"), 0),
            (("status",), 0),
        ]:
            if args[0] == "audit":
                time.sleep(5)  # let the app sync the last blocks
            rc, out = live(tmp, *args)
            if rc != code:
                print(f"FAIL live.py {args[0]}: exit {rc}, expected {code}")
                ok = False
                break
        with urllib.request.urlopen(f"http://127.0.0.1:{API_PORT}/api/proposals/1", timeout=10) as r:
            t = json.loads(r.read())
        votes = sorted(v["status"] for v in t["votes"])
        print(f"    app: P1 {t['status']} yes {t['yes_zat']} no {t['no_zat']} spent {t['spent_zat']} "
              f"flags {t['flags']} anchor {bool(t['anchor'] and t['anchor']['matches'])} votes {votes}")
        checks = {
            "approved": t["status"] == "approved",
            "weights": (t["yes_zat"], t["no_zat"]) == (25_000_000, 5_000_000),
            "anchored, text matches": bool(t["anchor"] and t["anchor"]["matches"]),
            "spend under P1, no flags": t["spent_zat"] > 0 and t["flags"] == [],
        }
        for k, good in checks.items():
            print(f"    {'OK  ' if good else 'FAIL'} {k}")
            ok = ok and good
    except StopIteration:
        pass
    finally:
        app.terminate()
        app.wait(timeout=20)
    print("\nLIVE REGTEST OK" if ok else "\nLIVE REGTEST FAILED")
    if not a.keep:
        rt.dc("down", "-v", check=False)
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        print(f"files in {tmp}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
