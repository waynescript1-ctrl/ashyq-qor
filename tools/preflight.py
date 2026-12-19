"""Ready for the live testnet run? python -m tools preflight [--json]

Read-only. Checks the secret files (names only), the light-wallet server, the organizers' faucet
status (GET only, no claim), donor and fund balances against what the two-phase run needs,
infra/fund.json (which proposals exist, anchored or final) and the finality time, then git state.
Sends nothing: no transaction, no faucet claim. The last line is the command to run next.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import socket
import ssl
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .report import Check, emit

ROOT = Path(__file__).resolve().parent.parent
LIGHT_HOST, LIGHT_PORT = "testnet.zec.rocks", 443


def _live():
    import sys
    if "infra_live" in sys.modules:
        return sys.modules["infra_live"]
    spec = importlib.util.spec_from_file_location("infra_live", ROOT / "infra" / "live.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["infra_live"] = mod
    spec.loader.exec_module(mod)
    return mod


def tcp_tls(host: str, port: int) -> bool:
    with socket.create_connection((host, port), timeout=8) as raw:
        with ssl.create_default_context().wrap_socket(raw, server_hostname=host):
            return True


def http_get(url: str) -> tuple[int, Any]:
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20)
    if r.returncode:
        raise OSError(r.stderr.strip()[:100])
    return r.stdout.strip()


def make_rpcs(live, wallet_set: str = "run1") -> dict[str, Any]:
    net = live.net_for("testnet", wallet_set)
    try:
        pw = live.resolve_password(net)
    except live.Failed:
        return {}
    return {n: live.ZecdRpc(f"http://127.0.0.1:{port}/", "zec", pw, timeout=15) for n, port in net.ports.items()}


class Preflight:
    def __init__(self, root: Path = ROOT, rpcs: dict[str, Any] | None = None, tcp: Callable[[str, int], bool] = tcp_tls,
                 get: Callable[[str], tuple[int, Any]] = http_get, run_git: Callable[..., str] = git,
                 faucet_url: str | None = None, now: Callable[[], datetime] | None = None, hours: float = 2.0,
                 wallet_set: str = "run1"):
        self.live = _live()
        self.wset = self.live.WALLET_SETS[wallet_set]
        self.wallet_set = wallet_set
        self.root, self.tcp, self.get, self.git = root, tcp, get, run_git
        self.rpcs = make_rpcs(self.live, wallet_set) if rpcs is None else rpcs
        self.faucet_url = (faucet_url or self.live.DEFAULT_FAUCET).rstrip("/")
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.hours = hours
        self.tip: int | None = None
        self.per_block = float(self.live.BLOCK_S)
        self.cli = "python infra/live.py" + ("" if wallet_set == "run1" else f" --wallet-set {wallet_set}")
        self.next_cmd = f"{self.cli} run --phase 1"
        self.checks: list[Check] = []

    def add(self, status: str, name: str, detail: str = "") -> None:
        self.checks.append(Check(status, name, detail))

    # 1
    def secrets(self) -> None:
        sec = self.root / "infra" / "secrets"
        have = {n: (self.root / "infra" / n).is_file() for n in (".env",)}
        have.update({f"secrets/{n}.init.txt": (sec / f"{n}.init.txt").is_file() for n in self.wset["secrets"]})
        miss = [n for n, ok in have.items() if not ok]
        self.add("FAIL" if miss else "PASS", "secret files (names only)",
                 ("missing: " + ", ".join(miss) + " (python infra/setup_wallets.py)") if miss else ", ".join(have))
        self.add("PASS" if (self.root / self.wset["ufvk"]).is_file() else "FAIL", "public viewing key file",
                 self.wset["ufvk"])

    # 2
    def light_server(self) -> None:
        try:
            self.tcp(LIGHT_HOST, LIGHT_PORT)
            up = f"{LIGHT_HOST}:{LIGHT_PORT} answers (TLS)"
        except OSError as e:
            self.add("FAIL", "light-wallet server", f"{LIGHT_HOST}:{LIGHT_PORT} unreachable: {type(e).__name__}")
            return
        watch = self.rpcs.get("watch")
        if watch is None:
            self.add("WARN", "light-wallet server", f"{up}, but no watch-wallet settings: "
                     "python infra/setup_wallets.py, then docker compose -f infra/docker-compose.yml up -d")
            return
        try:
            self.tip = int(watch.call("getblockcount"))
            bt = self.live.measure_block_time(watch)
            if bt:
                self.per_block = bt[0]
            self.add("PASS", "light-wallet server", f"{up}; watch wallet tip {self.tip}, "
                     f"{self.per_block:.1f} s/block" + ("" if bt else " (default, not measurable)"))
        except Exception as e:
            self.add("WARN", "light-wallet server", f"{up}, but the watch wallet is not reachable "
                     f"({type(e).__name__}): docker compose -f infra/docker-compose.yml up -d")

    # 3
    def faucet(self) -> None:
        try:
            st, doc = self.get(self.faucet_url + "/api/status")
        except Exception as e:
            self.add("WARN", "organizers' faucet", f"unreachable ({type(e).__name__}); fund the donor by hand with --no-faucet")
            return
        ok = st == 200 and isinstance(doc, dict) and doc.get("ready")
        self.add("PASS" if ok else "WARN", "organizers' faucet",
                 f"ready, payout {doc.get('payout')} TAZ (status read only, no claim)" if ok else
                 f"answers {st}, not ready: fund the donor by hand with --no-faucet")

    # 4
    def balances(self) -> None:
        lv = self.live
        need_donor = sum(lv.to_zat(a) for _, a, _ in lv.DONATIONS) + 4 * lv.FEE_EST_ZAT
        need_fund = lv.ANCHOR_ZAT + 2 * lv.FEE_EST_ZAT
        got: dict[str, int | None] = {}
        for name, rpc_name in (("donor", "donor"), ("fund", "watch")):  # the fund is read through the watch-only wallet
            try:
                got[name] = lv.to_zat(self.rpcs[rpc_name].call("getbalance", "*", 1))
            except Exception:
                got[name] = None
        for name, need in (("donor", need_donor), ("fund", need_fund)):
            bal = got[name]
            if bal is None:
                self.add("WARN", f"{name} balance", f"not readable; needs about {lv.zec(need)} ZEC for the run")
            elif bal >= need:
                self.add("PASS", f"{name} balance", f"{lv.zec(bal)} ZEC, needs {lv.zec(need)}: enough")
            else:
                miss = need - bal
                if name == "donor":
                    how = (f"one faucet claim ({lv.zec(lv.FAUCET_PAYOUT_ZAT)} TAZ) is needed: phase 1 makes it itself "
                           "(or fund by hand and use --no-faucet)")
                else:
                    how = "the fund pays the anchor fee before donations arrive: send it a little TAZ"
                self.add("WARN", f"{name} balance", f"{lv.zec(bal)} ZEC, needs {lv.zec(need)} (short {lv.zec(miss)}); {how}")

    # 5 + 6
    def fund_state(self) -> None:
        lv = self.live
        try:
            doc = json.loads((self.root / self.wset["fund_file"]).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            self.add("FAIL", "fund file", str(e)[:100])
            return
        props, drafts = doc.get("proposals", []), doc.get("drafts", [])
        run = {}
        try:
            run = json.loads((self.root / (self.wset["state"] or "infra/secrets/live2-testnet.json")).read_text(encoding="utf-8")).get("run") or {}
        except (OSError, ValueError):
            pass
        finality = 10
        if not props:
            ids = [d["id"] for d in drafts]
            self.add("PASS", "fund.json", f"no published proposals; drafts {ids}")
            if run.get("allowed_height") and self.tip is not None:
                self._timeline(run["deadline_height"], run["allowed_height"], "run state")
                if run.get("phase1_done"):
                    self.next_cmd = f"{self.cli} run --phase 2 --wait"
            else:
                blocks = math.ceil(self.hours * 3600 / self.per_block)
                eta = self.now() + timedelta(seconds=(blocks + finality) * self.per_block)
                self.add("PASS", "finality timeline", f"planned: {self.hours:g} h voting = {blocks} blocks + {finality} = "
                         f"{blocks + finality} blocks, spend allowed about {eta:%Y-%m-%d %H:%M} UTC after the anchor "
                         "(measured from now)")
            return
        for p in props:
            pid, dl = p.get("id"), p.get("deadline_height")
            state = "published"
            if self.tip is not None:
                try:
                    from core.chain_zecd import ZecdChain
                    from core.governance import load_proposal, tally_all
                    pr = [load_proposal(x) for x in props]
                    r = tally_all(pr, ZecdChain(self.rpcs["watch"]).list_transactions(), self.tip)[pid]
                    state = (f"{r.status}, anchor {'yes' if r.anchor else 'no'}, "
                             f"{'finalized' if r.finalized else 'not final'}")
                    anchored, final = bool(r.anchor), r.finalized
                except Exception as e:
                    anchored = final = None
                    state += f" (tally not readable: {type(e).__name__})"
            else:
                anchored = final = None
            self.add("WARN" if not final else "PASS", f"proposal P{pid}", f"deadline {dl}, {state}")
            if dl and self.tip is not None:
                self._timeline(dl, dl + finality, f"P{pid}")
            free = next((d["id"] for d in drafts if d["id"] not in {x.get("id") for x in props}), None)
            if anchored is False:
                self.next_cmd = f"{self.cli} propose --draft {pid} --replace"
            elif final:
                self.next_cmd = f"{self.cli} run --phase 2"
            elif anchored:
                self.next_cmd = f"wait until the finality height, then: {self.cli} run --phase 2 --wait"
            if free is not None and anchored is not False:
                self.add("PASS", "next free draft", f"P{free}: {self.cli} propose --draft {free}")

    def _timeline(self, deadline: int, allowed: int, what: str) -> None:
        left = max(0, allowed - self.tip)
        eta = self.now() + timedelta(seconds=left * self.per_block)
        self.add("PASS", "finality timeline", f"{what}: deadline {deadline} + 10 = {allowed}; tip {self.tip}, {left} blocks "
                 f"x {self.per_block:.1f} s = about {eta:%Y-%m-%d %H:%M} UTC" if left else
                 f"{what}: height {allowed} reached, the result is final")

    # 7
    def git_state(self) -> None:
        try:
            dirty = self.git("status", "--porcelain")
            head = self.git("rev-parse", "--short", "HEAD")
        except (OSError, subprocess.SubprocessError) as e:
            self.add("WARN", "git", f"not readable: {e}")
            return
        n = len([x for x in dirty.splitlines() if x.strip()])
        self.add("PASS" if not n else "WARN", "git state", f"HEAD {head}, " + ("clean" if not n else f"{n} uncommitted changes"))

    def run(self) -> list[Check]:
        for step in (self.secrets, self.light_server, self.faucet, self.balances, self.fund_state, self.git_state):
            step()
        return self.checks


def main(argv: list[str] | None = None, pre: Preflight | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools preflight", description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--wallet-set", choices=("run1", "run2"), default="run1",
                    help="run2: fund2 + watch2 wallets, infra/fund2.json, state live3-testnet.json")
    a = ap.parse_args(argv)
    pre = pre or Preflight(wallet_set=a.wallet_set)
    checks = pre.run()
    rc = emit(checks, as_json=a.json, title="Ashyq Qor live-run preflight")
    cmd = pre.next_cmd if rc == 0 else "fix the FAIL lines above, then run: python -m tools preflight"
    if not a.json:
        print(f"Next command: {cmd}")
    return rc
