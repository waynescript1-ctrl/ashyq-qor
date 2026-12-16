"""Smoke test of the live testnet stack.

    python infra/smoke.py                 # read-only: watch wallet health + ledger with memos
    python infra/smoke.py --donate        # donor -> fund payment with an AQ1 memo, then wait
                                          #   until the WATCH-ONLY wallet shows it
    python infra/smoke.py --spend         # fund -> donor spend with an AQ1|..|OUT memo, then
                                          #   wait until the watch-only wallet shows it as "out"

--donate/--spend need the spending wallets: docker compose --profile wallets up -d
Exit code 0 = every requested check passed.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.chain_zecd import (  # noqa: E402
    ZecdChain,
    ZecdError,
    ZecdRpc,
    _read_env_file,
    public_viewing_key,
    send_with_memo,
)
from core.memo import generate_donor_code, parse_memo  # noqa: E402

ENV = _read_env_file(ROOT / "infra" / ".env")
PORTS = {"fund": 18232, "donor": 18242, "watch": 18252}


def rpc(name: str) -> ZecdRpc:
    return ZecdRpc(f"http://127.0.0.1:{PORTS[name]}/", "zec", ENV.get("ZECD_RPC_PASSWORD", ""),
                   timeout=60)


def show_ledger(chain: ZecdChain) -> list:
    txs = chain.list_transactions()
    print(f"{'dir':4} {'amount ZEC':>12} {'height':>8} {'conf':>4}  txid / memo")
    for t in txs:
        pm = parse_memo(t.memo_raw)
        h = t.block_height if t.block_height is not None else "mempool"
        print(f"{t.direction:4} {t.amount_zat / 1e8:12.8f} {h!s:>8} {t.confirmations:>4}  "
              f"{t.txid}")
        print(f"{'':32}memo: {t.memo_raw!r}  [{pm.kind}"
              + (f" campaign={pm.campaign_slug}" if pm.campaign_slug else "")
              + (f" donor_code={pm.donor_code}" if pm.donor_code else "") + "]")
    return txs


def wait_for(chain: ZecdChain, txid: str, direction: str, timeout: int) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        for t in chain.list_transactions():
            if t.txid == txid and t.direction == direction:
                state = "mined at %s" % t.block_height if t.block_height else "in mempool"
                print(f"  watch-only wallet sees {txid[:16]}... as '{direction}' ({state}), "
                      f"memo={t.memo_raw!r}, amount={t.amount_zat} zat")
                return True
        time.sleep(10)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--donate", action="store_true")
    ap.add_argument("--spend", action="store_true")
    ap.add_argument("--amount-zat", type=int, default=1_000_000)  # 0.01 TAZ
    ap.add_argument("--campaign", default="test")
    ap.add_argument("--memo", default=None, help="donation memo (default: fresh AQ1 memo)")
    ap.add_argument("--timeout", type=int, default=900)
    a = ap.parse_args()

    watch = ZecdChain(rpc("watch"))
    try:
        info = watch.wallet_info()
        tip = watch.tip_height()
    except ZecdError as e:
        print(f"FAIL zecd-watch: {e}\n  start it: cd infra && docker compose up -d")
        return 1
    ok = True
    print(f"zecd-watch: tip={tip} scanning={info.get('scanning')} "
          f"private_keys_enabled={info.get('private_keys_enabled')} txcount={info.get('txcount')}")
    if info.get("private_keys_enabled"):
        print("FAIL the app-facing wallet can spend; it must be watch-only")
        ok = False
    ufvk = public_viewing_key()
    print(f"fund UFVK: {ufvk[:24] + '...' if ufvk else 'missing (run infra/setup_wallets.py)'}")
    print(f"fund address: {rpc('watch').call('getnewaddress', '', 'orchard')}")
    show_ledger(watch)

    if a.donate:
        fund_addr = str(rpc("watch").call("getnewaddress", "", "orchard"))
        memo = a.memo or f"AQ1|{a.campaign}|{generate_donor_code()}|smoke"
        print(f"\ndonor -> fund {a.amount_zat} zat, memo {memo!r}")
        txid = send_with_memo(rpc("donor"), fund_addr, a.amount_zat, memo)
        print(f"  broadcast txid {txid}")
        if not wait_for(watch, txid, "in", a.timeout):
            print("FAIL donation not visible to the watch-only wallet in time")
            ok = False

    if a.spend:
        to = str(rpc("donor").call("getnewaddress", "", "orchard"))
        memo = f"AQ1|{a.campaign}|OUT|smoke receipt {time.strftime('%Y-%m-%d %H:%M')}"
        print(f"\nfund -> external {a.amount_zat // 2} zat, memo {memo!r}")
        txid = send_with_memo(rpc("fund"), to, a.amount_zat // 2, memo)
        print(f"  broadcast txid {txid}")
        if not wait_for(watch, txid, "out", a.timeout):
            print("FAIL spend not visible to the watch-only wallet in time")
            ok = False

    print("\nSMOKE OK" if ok else "\nSMOKE FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
