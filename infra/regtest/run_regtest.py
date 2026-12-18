"""End-to-end run on a private regtest chain (no public network, no faucet needed).

Proves the whole chain path the product relies on, with the same zecd build as the testnet
stack:
  1. donor and fund spending wallets + a watch-only wallet built from the fund's UFVK;
  2. zebra mines Orchard coinbase straight to the donor (ZIP-213 shielded coinbase);
  3. two donor -> fund shielded donations whose donor codes come from vote key seeds;
  4. the API (api.main, CHAIN=zecd over the WATCH-ONLY wallet) publishes proposal P1; both donors
     vote through it (ZIP-321 vote memos), and a replay of a revealed key is sent too;
  5. after the deadline the fund spends with an AQ1 ...|OUT|P1| receipt memo;
  6. the API's tally (approved, weights, replay ignored, spend under P1) and totals must match the
     chain and both wallets' balances.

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
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import votekey  # noqa: E402
from core.chain_zecd import ZecdChain, ZecdRpc, send_with_memo  # noqa: E402
from core.memo import donation_memo, parse_memo, spend_memo, vote_memo  # noqa: E402

PLACEHOLDER_MINER = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"  # never mined to: see step 1
PORTS = {"fund": 18332, "donor": 18342, "watch": 18352}
ZEBRA_URL = "http://127.0.0.1:18432/"
PASSWORD = "regtest-only"
SLUG = "test"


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


def bring_up() -> str:
    """Steps 1-4: fresh chain, donor with Orchard coinbase, fund and watch-only wallets.

    Returns the fund's UFVK. Also used by run_live_regtest.py.
    """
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
    return ufvk


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="leave the stack running")
    a = ap.parse_args()

    ufvk = bring_up()

    watch = ZecdChain(rpc("watch"))
    ok = True
    info = watch.wallet_info()
    if info.get("private_keys_enabled"):
        print("FAIL watch wallet holds spending keys"); ok = False

    fund_addr = str(watch.new_address())  # issued by the WATCH-ONLY wallet
    donor = rpc("donor")

    def pay(memo: str, zat: int) -> str:
        txid = send_with_memo(donor, fund_addr, zat, memo)
        mine(1)
        wait_synced("donor", int(zebra("getblockcount")))
        return txid

    print("[5] two donations with codes derived from vote key seeds (0.25 and 0.05 ZEC)")
    seed_a, seed_b = votekey.generate_seed(), votekey.generate_seed()
    code_a, code_b = votekey.donor_code_for_seed(seed_a), votekey.donor_code_for_seed(seed_b)
    memo_in = donation_memo(SLUG, code_a, "hello")
    txid_in = pay(memo_in, 25_000_000)
    pay(donation_memo(SLUG, code_b), 5_000_000)
    t_in = wait_ledger(watch, txid_in, "in")
    if t_in and t_in.memo_raw == memo_in and parse_memo(t_in.memo_raw).donor_code == code_a:
        print(f"    OK watch-only sees IN  {txid_in[:16]}.. {t_in.amount_zat} zat "
              f"h={t_in.block_height} memo={t_in.memo_raw!r}")
    else:
        print(f"FAIL donation not seen with memo by the watch-only wallet: {t_in}"); ok = False

    print("[6] the API (CHAIN=zecd over the watch-only wallet) publishes proposal P1; donors vote")
    tip = int(zebra("getblockcount"))
    deadline = tip + 25
    tmp = Path(tempfile.mkdtemp(prefix="ashyq-regtest-"))
    fund_file = tmp / "fund.json"
    fund_file.write_text(json.dumps({
        "campaigns": [{"slug": SLUG, "title_kk": "Сынақ", "title_ru": "Тест", "title_en": "Test",
                       "address": fund_addr, "goal_zat": 100_000_000}],
        "proposals": [{"id": 1, "campaign_slug": SLUG, "title_kk": "Азық", "title_ru": "Корм",
                       "title_en": "Dog food", "amount_zat": 10_010_000, "recipient": "Supplier",
                       "deadline_height": deadline}],
    }), encoding="utf-8")
    settings = Settings(chain="zecd", db_path=str(tmp / "ashyq.sqlite"), fund_file=str(fund_file),
                        viewing_key=ufvk, viewing_key_birthday=2, network="regtest")
    client = TestClient(create_app(settings, run_sync_loop=False, chain=watch))
    client.__enter__()
    backend = client.app.state.backend

    def api_sync():
        wait_synced("watch", int(zebra("getblockcount")))
        time.sleep(2)
        backend.sync()
        if backend.last_error:
            raise SystemExit(f"API sync failed: {backend.last_error}")

    api_sync()
    votes = {}
    for name, seed, choice in (("A", seed_a, "yes"), ("B", seed_b, "no")):
        # like the page: ask for the next level, reveal only that key; the seed stays here
        level = client.post("/api/voting", json={"donor_code": votekey.donor_code_for_seed(seed)}).json()["next_level"]
        r = client.post("/api/proposals/1/vote",
                        json={"choice": choice, "vote_key": votekey.key_at(seed, level), "level": level})
        if r.status_code != 200:
            raise SystemExit(f"vote request {name}: {r.status_code} {r.text}")
        v = r.json()
        votes[name] = v
        pay(v["memo"], v["amount_zat"])
        print(f"    vote {name}: {v['memo'][:60]}... weight {v['weight_zat']} zat")
    # someone who read A's revealed key tries to reuse it with the opposite choice
    pa = parse_memo(votes["A"]["memo"])
    replay = vote_memo(SLUG, 1, code_a, "no", pa.vote_level, pa.vote_key)
    pay(replay, 10_000)
    print("    replay of A's revealed key sent (must be ignored)")

    print("[7] past the deadline; fund -> supplier 0.1 ZEC with memo naming P1")
    mine(max(1, deadline - int(zebra("getblockcount")) + 1) + 10)
    wait_synced("fund", int(zebra("getblockcount")))
    donor_rx = str(donor.call("getnewaddress", "", "orchard"))
    memo_out = spend_memo(SLUG, "receipt 12, dog food 10 kg", proposal_id=1)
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
    api_sync()

    print("[8] API tally and totals vs the wallets")
    p = client.get("/api/proposals/1").json()
    statuses = sorted(v["status"] for v in p["votes"])
    print(f"    P1 status={p['status']} yes={p['yes_zat']} ({p['yes_voters']}) no={p['no_zat']} "
          f"({p['no_voters']}) spent={p['spent_zat']} flags={p['flags']} votes={statuses}")
    checks = {
        "approved": p["status"] == "approved",
        "yes weight = donation A": p["yes_zat"] == 25_000_000 and p["yes_voters"] == 1,
        "no weight = donation B": p["no_zat"] == 5_000_000 and p["no_voters"] == 1,
        "replay ignored": statuses == ["counted", "counted", "stale_key"],
        "spend under P1": p["spent_zat"] == (t_out.amount_zat if t_out else -1) and p["flags"] == [],
    }
    c = client.get(f"/api/campaigns/{SLUG}").json()
    wb = watch.balance_zat(minconf=1)
    fb = int(round(float(rpc("fund").call("getbalance", "*", 1)) * 1e8))
    ledger = watch.list_transactions()
    raised = sum(t.amount_zat for t in ledger if t.direction == "in")
    spent = sum(t.amount_zat for t in ledger if t.direction == "out")
    print(f"    API raised {c['raised_zat']} spent {c['spent_zat']} balance {c['balance_zat']} "
          f"(votes {c['votes_zat']}); chain raised {raised} spent {spent}; "
          f"watch-only balance {wb}, fund wallet balance {fb}")
    checks["API totals = chain"] = (c["raised_zat"], c["spent_zat"]) == (raised, spent)
    checks["balance = both wallets"] = c["balance_zat"] == wb == fb
    checks["raised = donations + votes"] = c["raised_zat"] == 30_000_000 + 3 * 10_000
    look = client.get(f"/api/lookup/{code_a}").json()
    checks["lookup by code"] = look.get("amount_zat") == 25_000_000
    for name, good in checks.items():
        print(f"    {'OK  ' if good else 'FAIL'} {name}")
        ok = ok and good
    client.__exit__(None, None, None)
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
