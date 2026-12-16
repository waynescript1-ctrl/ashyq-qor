"""End-to-end run on a private regtest chain (no public network, no faucet needed).

Proves the whole chain path the product relies on, with the same zecd build as the testnet
stack:
  1. donor and fund spending wallets + a watch-only wallet built from the fund's UFVK;
  2. zebra mines Orchard coinbase straight to the donor (ZIP-213 shielded coinbase);
  3. donor -> fund shielded payment with an AQ1 donation memo;
  4. fund -> donor spend with an AQ1 ...|OUT| receipt memo;
  5. core.chain_zecd.ZecdChain over the WATCH-ONLY wallet must list both, with memos.

    python infra/regtest/run_regtest.py          # fresh chain every run (volumes reset)
    python infra/regtest/run_regtest.py --keep   # leave the stack running afterwards

Exit code 0 = all checks passed. Mnemonics of these throwaway regtest wallets stay inside the
docker volumes and are never printed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

from core.chain_zecd import ZecdChain, ZecdRpc, send_with_memo  # noqa: E402
from core.memo import generate_donor_code, parse_memo  # noqa: E402

PLACEHOLDER_MINER = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"  # never mined to: see step 1
PORTS = {"fund": 18332, "donor": 18342, "watch": 18352}
ZEBRA_URL = "http://127.0.0.1:18432/"
PASSWORD = "regtest-only"


def dc(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(["docker", "compose", *args], cwd=HERE, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        tail = re.sub(r"\b(?:[a-z]{3,8}\s+){11,}[a-z]{3,8}\b", "<redacted>", r.stderr)[-1500:]
        raise SystemExit(f"docker compose {' '.join(args[:3])} failed:\n{tail}")
    return r


def write_zebra_conf(miner: str) -> None:
    tmpl = (HERE / "zebrad.toml.tmpl").read_text(encoding="utf-8")
    (HERE / "zebrad.toml").write_text(tmpl.replace("@MINER_ADDRESS@", miner), encoding="utf-8")


def zebra(method: str, *params) -> object:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
    req = urllib.request.Request(ZEBRA_URL, data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        doc = json.loads(resp.read())
    if doc.get("error"):
        raise RuntimeError(f"zebra {method}: {doc['error']}")
    return doc["result"]


def wait_zebra(timeout: int = 120) -> int:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            return int(zebra("getblockcount"))
        except Exception:
            time.sleep(2)
    raise SystemExit("zebra regtest RPC did not come up")


def mine(n: int) -> None:
    hashes = zebra("generate", n)
    if not isinstance(hashes, list) or len(hashes) != n:
        raise SystemExit(f"generate mined {hashes!r}, wanted {n}")


def oneshot(service: str, *args: str) -> str:
    r = dc("run", "--rm", "--no-deps", service, *args, "--conf=/etc/zecd/zecd.toml", check=False)
    out = r.stdout + r.stderr
    if r.returncode != 0:
        raise SystemExit(f"{service} {args[0]} failed:\n"
                         + re.sub(r"\b(?:[a-z]{3,8}\s+){11,}[a-z]{3,8}\b", "<redacted>", out)[-1500:])
    return out


def rpc(name: str) -> ZecdRpc:
    return ZecdRpc(f"http://127.0.0.1:{PORTS[name]}/", "zec", PASSWORD, timeout=120)


def wait_synced(name: str, height: int, timeout: int = 180) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if int(rpc(name).call("getblockcount")) >= height:
                return
        except Exception:
            pass
        time.sleep(2)
    raise SystemExit(f"zecd-{name} did not reach height {height}")


def wait_ledger(chain: ZecdChain, txid: str, direction: str, timeout: int = 120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        for t in chain.list_transactions():
            if t.txid == txid and t.direction == direction and t.block_height and t.memo_raw:
                return t
        time.sleep(2)
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave the stack running")
    a = ap.parse_args()

    print("[1] fresh regtest chain; zebra with a placeholder miner (no blocks yet)")
    dc("down", "-v", "--remove-orphans", check=False)
    write_zebra_conf(PLACEHOLDER_MINER)
    dc("up", "-d", "zebra")
    wait_zebra()
    mine(3)  # init needs a tree state at the birthday height

    print("[2] init the donor wallet and derive its Orchard address")
    oneshot("zecd-donor", "init", "--birthday=2")
    out = oneshot("zecd-donor", "derive-address", "--address-type", "orchard", "--index", "0")
    donor_addr = re.search(r"\buregtest1[0-9a-z]+\b", out).group(0)

    print("[3] restart zebra mining Orchard coinbase to the donor; mine 12 blocks")
    dc("stop", "zebra")
    write_zebra_conf(donor_addr)
    dc("up", "-d", "--force-recreate", "zebra")
    h0 = wait_zebra()
    mine(12)
    # A restart may drop zebra's newest (non-finalized) blocks, so rebuild the donor's wallet
    # database from its seed against the chain as it is now.
    oneshot("zecd-donor", "rescan", "--yes")
    print(f"    zebra kept {h0} blocks across the restart, now {int(zebra('getblockcount'))}")

    print("[4] init the fund wallet, then a watch-only wallet from the fund UFVK")
    oneshot("zecd-fund", "init", "--birthday=2")
    out = oneshot("zecd-fund", "export-ufvk")
    ufvk = re.search(r"\buview\w*1[0-9a-z]+\b", out).group(0)
    oneshot("zecd-watch", "init", f"--ufvk={ufvk}", "--birthday=2")
    print(f"    fund UFVK {ufvk[:28]}...")
    dc("up", "-d", "zecd-fund", "zecd-donor", "zecd-watch")
    tip = int(zebra("getblockcount"))
    for w in ("donor", "fund", "watch"):
        wait_synced(w, tip)
    bal = rpc("donor").call("getbalance")
    print(f"    tip {tip}, donor balance {bal} ZEC")

    watch = ZecdChain(rpc("watch"))
    ok = True
    info = watch.wallet_info()
    if info.get("private_keys_enabled"):
        print("FAIL watch wallet holds spending keys"); ok = False

    print("[5] donor -> fund 0.25 ZEC with an AQ1 donation memo")
    fund_addr = str(watch.new_address())  # issued by the WATCH-ONLY wallet
    code = generate_donor_code()
    memo_in = f"AQ1|test|{code}|hello"
    txid_in = send_with_memo(rpc("donor"), fund_addr, 25_000_000, memo_in)
    mine(1)
    t_in = wait_ledger(watch, txid_in, "in")
    if t_in and t_in.memo_raw == memo_in and parse_memo(t_in.memo_raw).donor_code == code:
        print(f"    OK watch-only sees IN  {txid_in[:16]}.. {t_in.amount_zat} zat "
              f"h={t_in.block_height} memo={t_in.memo_raw!r}")
    else:
        print(f"FAIL donation not seen with memo by the watch-only wallet: {t_in}"); ok = False

    print("[6] fund -> donor 0.1 ZEC with an AQ1 OUT receipt memo")
    mine(10)  # let the received note reach the fund's confirmation policy
    wait_synced("fund", int(zebra("getblockcount")))
    donor_rx = str(rpc("donor").call("getnewaddress", "", "orchard"))
    memo_out = "AQ1|test|OUT|receipt 12, dog food 10 kg"
    txid_out = send_with_memo(rpc("fund"), donor_rx, 10_000_000, memo_out)
    mine(1)
    t_out = wait_ledger(watch, txid_out, "out")
    if t_out and t_out.memo_raw == memo_out:
        print(f"    OK watch-only sees OUT {txid_out[:16]}.. {t_out.amount_zat} zat (incl. fee) "
              f"h={t_out.block_height} memo={t_out.memo_raw!r}")
    else:
        print(f"FAIL spend not seen with memo by the watch-only wallet: {t_out}"); ok = False

    mine(10)
    tip = int(zebra("getblockcount"))
    wait_synced("fund", tip)
    wait_synced("watch", tip)
    time.sleep(3)
    wb = watch.balance_zat(minconf=1)
    fb = int(round(float(rpc("fund").call("getbalance", "*", 1)) * 1e8))
    ledger = watch.list_transactions()
    raised = sum(t.amount_zat for t in ledger if t.direction == "in")
    spent = sum(t.amount_zat for t in ledger if t.direction == "out")
    print(f"[7] ledger raised-spent {raised - spent} zat, watch-only balance {wb} zat, "
          f"fund wallet balance {fb} zat -> {'match' if wb == fb == raised - spent else 'MISMATCH'}")
    ok = ok and wb == fb == raised - spent
    try:
        rpc("watch").call("sendtoaddress", donor_rx, 0.01)
        print("FAIL the watch-only wallet accepted a send"); ok = False
    except Exception as e:  # expected: -4 Private keys are disabled
        print(f"    watch-only send refused as expected: {e}")
    print("\nREGTEST E2E OK" if ok else "\nREGTEST E2E FAILED")
    if not a.keep:
        dc("down", "-v", check=False)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
