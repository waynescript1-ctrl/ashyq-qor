"""In-memory stand-in for three zecd wallets (fund, donor, watch-only view of the fund).

Speaks the subset of zecd 0.11 JSON-RPC that core.chain_zecd and infra/live.py use, with the
same entry shapes as z_listtransactions (one entry per non-change output; a self-transfer shows
up as both ``send`` and ``receive`` with the same pool/outindex). Fee: 10 000 zat per transaction.
"""

from __future__ import annotations

import hashlib
import itertools
from decimal import Decimal
from typing import Any

from core.chain_mock import demo_address
from core.chain_zecd import ZecdError

FEE = 10_000
T0 = 1_797_000_000
OWNER = {"fund": "fund", "watch": "fund", "donor": "donor", "faucet": "faucet"}


class World:
    def __init__(self, height: int = 4_753_000, block_time: int = 24):
        self.height = height
        self.block_time = block_time
        self.txs: list[dict[str, Any]] = []
        self.addr_owner: dict[str, str] = {}
        self._n = itertools.count(1)
        self.ops: dict[str, dict[str, Any]] = {}

    # --- chain ---------------------------------------------------------------------------
    def mine(self, n: int = 1) -> None:
        for _ in range(n):
            self.height += 1
            for t in self.txs:
                if t["height"] is None:
                    t["height"] = self.height

    def new_address(self, wallet: str) -> str:
        a = demo_address(f"{OWNER[wallet]}-{next(self._n)}")
        self.addr_owner[a] = OWNER[wallet]
        return a

    def credit(self, wallet: str, zat: int) -> None:
        self.txs.append(self._tx("faucet", [(self.new_address(wallet), zat, "")], fee=0))
        self.mine(1)

    def _tx(self, sender: str, outputs: list[tuple[str, int, str]], fee: int = FEE) -> dict[str, Any]:
        txid = hashlib.sha256(f"tx{len(self.txs)}{outputs}".encode()).hexdigest()
        return {"txid": txid, "from": sender, "outputs": outputs, "fee": fee, "height": None}

    def conf(self, t: dict[str, Any]) -> int:
        return 0 if t["height"] is None else self.height - t["height"] + 1

    def balance(self, owner: str, minconf: int) -> int:
        bal = 0
        for t in self.txs:
            for addr, zat, _ in t["outputs"]:
                if self.addr_owner.get(addr) == owner and self.conf(t) >= minconf:
                    bal += zat
            if t["from"] == owner:
                bal -= sum(z for _, z, _ in t["outputs"]) + t["fee"]
        return bal

    def entries(self, owner: str, since: int | None) -> list[dict[str, Any]]:
        out = []
        for t in self.txs:
            if since is not None and t["height"] is not None and t["height"] < since:
                continue
            base = {"txid": t["txid"], "status": "mined" if t["height"] else "waiting",
                    "confirmations": self.conf(t), "time": T0, "pool": "orchard", "change": False}
            if t["height"] is not None:
                base.update(blockheight=t["height"], blocktime=T0 + t["height"] * self.block_time)
            for i, (addr, zat, memo) in enumerate(t["outputs"]):
                mine = self.addr_owner.get(addr) == owner
                m = {"memo": (memo.encode() + b"\0" * (512 - len(memo.encode()))).hex(), "memoStr": memo} if memo else {}
                if t["from"] == owner:
                    out.append({**base, **m, "category": "send", "address": addr, "outindex": i,
                                "amountZat": -zat, "amount": -zat / 1e8, "feeZat": -t["fee"], "fee": -t["fee"] / 1e8})
                if mine:
                    out.append({**base, **m, "category": "receive", "address": addr, "outindex": i,
                                "amountZat": zat, "amount": zat / 1e8})
        return out


class FakeRpc:
    def __init__(self, world: World, name: str):
        self.w = world
        self.name = name
        self.owner = OWNER[name]
        self.calls: list[str] = []

    def call(self, method: str, *params: Any) -> Any:
        self.calls.append(method)
        w = self.w
        if method == "getblockcount":
            return w.height
        if method == "getblockhash":
            h = int(params[0])
            if h > w.height or h < w.height - 500:  # a light wallet holds recent headers only
                raise ZecdError("getblockhash: Block height out of range", -8)
            return f"{h:064x}"
        if method == "getblockheader":
            h = int(params[0], 16)
            return {"hash": params[0], "height": h, "time": T0 + h * w.block_time}
        if method == "getblockchaininfo":
            return {"chain": "test", "blocks": w.height, "headers": w.height, "initialblockdownload": False,
                    "verificationprogress": 1.0, "consensus": {"chaintip": "42e13092"}}
        if method == "getwalletinfo":
            return {"private_keys_enabled": self.name != "watch", "scanning": False,
                    "txcount": len(w.entries(self.owner, None))}
        if method == "getbalance":
            minconf = int(params[1]) if len(params) > 1 else 1
            return float(Decimal(w.balance(self.owner, minconf)) / 100_000_000)
        if method == "getnewaddress":
            return w.new_address(self.name)
        if method == "z_listtransactions":
            count, skip = int(params[0]), int(params[1])
            since = int(params[3]) if len(params) > 3 else None
            return w.entries(self.owner, since)[skip:skip + count]
        if method == "z_sendmany":
            if self.name == "watch":
                raise ZecdError("z_sendmany: Private keys are disabled for this wallet", -4)
            outs = []
            for o in params[1]:
                memo = bytes.fromhex(o.get("memo", "")).rstrip(b"\0").decode()
                outs.append((o["address"], int((Decimal(str(o["amount"])) * 100_000_000).to_integral_value()), memo))
            need = sum(z for _, z, _ in outs) + FEE
            if w.balance(self.owner, 1) < need:  # only confirmed coins are spendable
                raise ZecdError(f"z_sendmany: Insufficient funds: {w.balance(self.owner, 1)} zatoshis spendable", -6)
            t = w._tx(self.owner, outs)
            w.txs.append(t)
            opid = f"opid-{len(w.ops)}"
            w.ops[opid] = {"status": "success", "result": {"txid": t["txid"]}}
            return opid
        if method == "z_waitforoperation":
            return w.ops[params[0]]
        raise ZecdError(f"{method}: Method not found", -32601)


def wallets(world: World) -> dict[str, FakeRpc]:
    return {n: FakeRpc(world, n) for n in ("fund", "donor", "watch")}
