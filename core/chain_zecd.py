"""ZecdChain: the real ChainAdapter, backed by a zecd watch-only wallet.

zecd (https://github.com/zecrocks/zecd) is a Bitcoin-Core-style JSON-RPC wallet server. The
stack in infra/ runs a zecd wallet created from the fund's Unified Full Viewing Key only, so
this adapter can read every incoming and outgoing shielded transaction with its memo, and
cannot spend.

Mapping of zecd's ``z_listtransactions`` entries (one per non-change output) to LedgerTx:

* entries are grouped by txid;
* a transaction with ``send`` entries is an outgoing spend of the fund: one ``out`` LedgerTx,
  amount = sum of the outputs paid to other wallets + the fee, so the published balance
  (raised - spent) equals the wallet balance. The memo is the one the fund wrote on the
  outgoing note, which the full viewing key can decrypt;
* an output that appears as both ``send`` and ``receive`` (the fund paying itself) is internal:
  it is never reported as an incoming donation (so the fund cannot give itself vote weight).
  A transaction made only of such outputs is one ``out`` row of the fee, with the memo the fund
  wrote to itself (this is how proposal anchors ``AQ1|slug|PROP|...`` become visible);
* a transaction with only ``receive`` entries is a donation: one ``in`` LedgerTx, amount = sum
  of the received outputs, memo = the first non-empty memo.

Only the standard library is used (urllib), so the adapter adds no dependency.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

from .memo import memo_to_text
from .models import LedgerTx, ZAT_PER_ZEC, join_pools

DEFAULT_URL = "http://127.0.0.1:18252/"  # zecd-watch in infra/docker-compose.yml
DEFAULT_USER = "zec"
PAGE = 500
INFRA_DIR = Path(__file__).resolve().parent.parent / "infra"


class ZecdError(RuntimeError):
    """An RPC call failed (transport error or a JSON-RPC error object)."""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def _read_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class ZecdRpc:
    """Minimal JSON-RPC 1.0 client for zecd (HTTP Basic auth)."""

    def __init__(self, url: str, user: str, password: str, timeout: float = 30.0):
        self.url = url if url.endswith("/") else url + "/"
        self.timeout = timeout
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._auth = f"Basic {token}"
        self._id = 0

    def call(self, method: str, *params: Any) -> Any:
        self._id += 1
        body = json.dumps({"jsonrpc": "1.0", "id": self._id, "method": method,
                           "params": list(params)}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST", headers={
            "Content-Type": "application/json", "Authorization": self._auth})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            # Bitcoin-Core style servers answer RPC errors with HTTP 4xx/5xx and a JSON body.
            raw = e.read()
            if not raw or e.code == 401:
                raise ZecdError(f"{method}: HTTP {e.code} {e.reason}", e.code) from None
        except (urllib.error.URLError, OSError) as e:
            raise ZecdError(f"{method}: zecd unreachable at {self.url}: {e}") from None
        try:
            doc = json.loads(raw)
        except ValueError:
            raise ZecdError(f"{method}: non-JSON reply: {raw[:200]!r}") from None
        err = doc.get("error")
        if err:
            raise ZecdError(f"{method}: {err.get('message')}", err.get("code"))
        return doc.get("result")


def _zat(entry: dict[str, Any], zat_key: str, zec_key: str) -> int:
    if entry.get(zat_key) is not None:
        return int(entry[zat_key])
    v = entry.get(zec_key)
    return int((Decimal(str(v)) * ZAT_PER_ZEC).to_integral_value()) if v is not None else 0


def _memo_text(entry: dict[str, Any]) -> str:
    if entry.get("memoStr"):
        return str(entry["memoStr"]).rstrip("\x00")
    if entry.get("memo"):
        try:
            return memo_to_text(bytes.fromhex(entry["memo"]))
        except ValueError:
            return ""
    return ""


def _iso(ts: Any) -> str:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).replace(microsecond=0).isoformat()
    except (TypeError, ValueError, OSError):
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def entries_to_ledger(entries: Iterable[dict[str, Any]]) -> list[LedgerTx]:
    """Group zecd per-output entries into one LedgerTx per (txid, direction)."""
    by_tx: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for e in entries:
        txid = e.get("txid")
        if not txid:
            continue
        if txid not in by_tx:
            by_tx[txid] = []
            order.append(txid)
        by_tx[txid].append(e)

    out: list[LedgerTx] = []
    for txid in order:
        es = by_tx[txid]
        if any(e.get("status") == "expired" or (e.get("confirmations") or 0) < 0 for e in es):
            continue  # expired/conflicted: never happened on chain
        sends = [e for e in es if e.get("category") == "send"]
        recvs = [e for e in es if e.get("category") == "receive"]
        # An output listed on both sides is the wallet paying itself.
        own = {(e.get("pool"), e.get("outindex")) for e in recvs}
        external = [e for e in sends if (e.get("pool"), e.get("outindex")) not in own]
        first = es[0]
        height = first.get("blockheight")
        conf = int(first.get("confirmations") or 0)
        seen = _iso(first.get("blocktime") or first.get("time"))
        if sends:
            paid = sum(abs(_zat(e, "amountZat", "amount")) for e in external)
            fee = max((abs(_zat(e, "feeZat", "fee")) for e in sends), default=0)
            # A pure self-transfer (e.g. a proposal anchor AQ1|slug|PROP|...) still costs the fee,
            # so it is an "out" row of the fee with the memo the fund wrote to itself.
            memo = next((m for m in (_memo_text(e) for e in (external or sends)) if m), "")
            if not external and not fee and not memo:
                continue
            out.append(LedgerTx(txid=txid, campaign_slug=None, direction="out",
                                amount_zat=paid + fee, memo_raw=memo, donor_code=None,
                                note="", block_height=height, confirmations=conf,
                                seen_at=seen))
        elif recvs:
            amount = sum(_zat(e, "amountZat", "amount") for e in recvs)
            memo = next((m for m in (_memo_text(e) for e in recvs) if m), "")
            out.append(LedgerTx(txid=txid, campaign_slug=None, direction="in",
                                amount_zat=amount, memo_raw=memo, donor_code=None,
                                note="", block_height=height, confirmations=conf,
                                seen_at=seen, pool=join_pools(e.get("pool") for e in recvs)))
    return out


def entries_to_payments(entries: Iterable[dict[str, Any]]) -> list[LedgerTx]:
    """:func:`entries_to_ledger`, except that an incoming transaction with two or more memo-carrying outputs
    becomes one row per output, its txid written ``<txid>#<pool letter><outindex>`` (one buyer's wallet may pay
    several orders in one transaction, each output to its own quote address with its own memo). The fund's
    audit keeps :func:`entries_to_ledger` (one row per transaction); this view is for the paid-report service."""
    entries = list(entries)
    by_tx: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e.get("txid"):
            by_tx.setdefault(e["txid"], []).append(e)
    out: list[LedgerTx] = []
    for row in entries_to_ledger(entries):
        es = by_tx.get(row.txid, [])
        recvs = [e for e in es if e.get("category") == "receive"]
        with_memo = [e for e in recvs if _memo_text(e)]
        if row.direction != "in" or len(with_memo) < 2 or any(e.get("category") == "send" for e in es):
            out.append(row)
            continue
        for e in recvs:
            pool = str(e.get("pool") or "")
            out.append(LedgerTx(txid=f"{row.txid}#{pool[:1]}{e.get('outindex', '')}", campaign_slug=None,
                                direction="in", amount_zat=_zat(e, "amountZat", "amount"), memo_raw=_memo_text(e),
                                donor_code=None, note="", block_height=row.block_height,
                                confirmations=row.confirmations, seen_at=row.seen_at, pool=pool))
    return out


@dataclass
class ZecdChain:
    """ChainAdapter over a zecd wallet (normally the watch-only one)."""

    rpc: ZecdRpc

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> "ZecdChain":
        """Build from ZECD_URL / ZECD_RPC_USER / ZECD_RPC_PASSWORD, falling back to infra/.env."""
        file_env = _read_env_file(Path(env_file) if env_file else INFRA_DIR / ".env")

        def get(key: str, default: str | None = None) -> str | None:
            return os.environ.get(key) or file_env.get(key) or default

        password = get("ZECD_RPC_PASSWORD")
        if not password:
            raise ZecdError("ZECD_RPC_PASSWORD is not set (env or infra/.env)")
        return cls(ZecdRpc(get("ZECD_URL", DEFAULT_URL), get("ZECD_RPC_USER", DEFAULT_USER),
                           password))

    # --- ChainAdapter -------------------------------------------------------

    def tip_height(self) -> int:
        """Height the wallet has scanned to (zecd's getblockcount)."""
        return int(self.rpc.call("getblockcount"))

    def list_transactions(self, since_height: int | None = None) -> list[LedgerTx]:
        """Transactions mined at height >= since_height, plus unmined ones."""
        return entries_to_ledger(self._entries(since_height))

    def list_payments(self, since_height: int | None = None) -> list[LedgerTx]:
        """As :meth:`list_transactions`, one row per memo output of a transaction that pays several orders
        (:func:`entries_to_payments`): what the paid-report service reads."""
        return entries_to_payments(self._entries(since_height))

    def _entries(self, since_height: int | None = None) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        skip = 0
        while True:
            params: list[Any] = [PAGE, skip, False]
            if since_height is not None:
                params.append(int(since_height))
            page = self.rpc.call("z_listtransactions", *params) or []
            entries.extend(page)
            if len(page) < PAGE:
                break
            skip += PAGE
        return entries

    # --- extras used by infra/smoke.py and operators -------------------------

    def new_address(self, receivers: str = "orchard") -> str:
        """A fresh diversified address of the fund (the watch-only wallet can issue them)."""
        return str(self.rpc.call("getnewaddress", "", receivers))

    def wallet_info(self) -> dict[str, Any]:
        return dict(self.rpc.call("getwalletinfo"))

    def balance_zat(self, minconf: int = 1) -> int:
        bal = self.rpc.call("getbalance", "*", minconf)
        return int((Decimal(str(bal)) * ZAT_PER_ZEC).to_integral_value())

    # --- network checks (docs/MAINNET.md) -------------------------------------

    def wallet_network(self) -> str:
        """``main`` / ``test`` / ``regtest``: the network the zecd wallet is on (getblockchaininfo ``chain``)."""
        name = str((self.rpc.call("getblockchaininfo") or {}).get("chain") or "").strip().lower()
        name = {"mainnet": "main", "testnet": "test"}.get(name, name)
        if name not in ("main", "test", "regtest"):
            raise ZecdError(f"getblockchaininfo: unknown chain {name!r}")
        return name

    def can_spend(self) -> bool:
        """True if the wallet holds spending keys (getwalletinfo ``private_keys_enabled``); a watch-only
        wallet built from a UFVK says False. Unknown (field missing) counts as True: fail closed."""
        info = self.wallet_info()
        return info.get("private_keys_enabled") is not False


def network_of_viewing_key(key: str) -> str:
    """``main`` / ``test`` / ``regtest`` of a UFVK (or UIVK / Sapling viewing key); AddressError if it is not one."""
    from .address import classify_viewing_key

    return classify_viewing_key(key).network


def public_viewing_key(path: str | Path | None = None) -> str | None:
    """The fund's UFVK as published by infra/setup_wallets.py (infra/fund.ufvk.txt)."""
    p = Path(path) if path else INFRA_DIR / "fund.ufvk.txt"
    try:
        key = p.read_text(encoding="ascii").strip()
    except OSError:
        return None
    return key or None


def send_with_memo(rpc: ZecdRpc, to_address: str, amount_zat: int, memo: str,
                   from_address: str = "ANY_ORCHARD", wait_secs: int = 180) -> str:
    """Send from a SPENDING zecd wallet (fund or donor, not the watch-only one).

    Returns the txid. Uses z_sendmany (async) and waits for the operation to finish.
    """
    memo_hex = memo.encode("utf-8").hex()
    amount = str(Decimal(amount_zat) / ZAT_PER_ZEC)
    opid = rpc.call("z_sendmany", from_address,
                    [{"address": to_address, "amount": float(amount), "memo": memo_hex}])
    res = rpc.call("z_waitforoperation", opid, wait_secs) if opid else None
    status = (res or {}).get("status") if isinstance(res, dict) else None
    if status != "success":
        raise ZecdError(f"z_sendmany {opid}: {json.dumps(res)[:500]}")
    txid = (res.get("result") or {}).get("txid")
    if not txid:
        raise ZecdError(f"z_sendmany {opid}: no txid in {json.dumps(res)[:500]}")
    return str(txid)
