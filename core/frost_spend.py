"""Check a FROST-signed testnet spend offline (docs/FROST.md#on-chain-spend-2-of-3-frost-signs-the-transaction).

A receipt (docs/runs/frost-spend-testnet*.json, written by ``tools/frost_spend send``) names the txid, the group key
``ak`` of the three treasurers, and for each spend the sighash, the randomizer ``alpha`` and the aggregated FROST
signature. The mined transaction's bytes sit next to it (``*.rawtx.hex``, fetched from lightwalletd by
``tools/frost_spend check --save-raw``). This module checks, with the pure-Python RedPallas code of
core/frost_auth.py and no Rust:

* ``rk = ak + [alpha]G`` (the key the spend is checked against is the group key, re-randomized);
* the signature verifies under ``rk`` over the sighash;
* that ``rk`` and that signature are bytes of the mined transaction.

That the transaction hashes to the txid and that the network accepted it is checked by the Rust ``check`` (it parses
the transaction) and by the chain itself; the Python check does not parse a V6 transaction.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .frost_auth import randomize_key, verify_redpallas

RUNS = Path(__file__).resolve().parent.parent / "docs" / "runs"


def receipts() -> list[Path]:
    return sorted(p for p in RUNS.glob("frost-spend-testnet*.json"))


def raw_for(receipt: Path) -> Path:
    return receipt.with_name(receipt.stem + ".rawtx.hex")


def check_receipt(receipt: dict[str, Any], raw: bytes) -> list[tuple[bool, str]]:
    """One (ok, line) per spend, plus a line when the receipt has no spend."""
    ak = bytes.fromhex(receipt["group_key_ak"])
    out: list[tuple[bool, str]] = []
    for sp in receipt.get("spends", []):
        alpha, sig, msg = (bytes.fromhex(sp[k]) for k in ("alpha", "signature", "sighash"))
        rk = randomize_key(ak, alpha)
        valid = verify_redpallas(rk, msg, sig)
        in_tx = rk in raw and sig in raw
        ok = valid and in_tx
        out.append((ok, f"{sp['pool']} action {sp['action']}: rk = ak + [alpha]G = {rk.hex()[:16]}..., "
                        f"signature verifies: {valid}, rk and signature in the mined tx: {in_tx}"))
    if not out:
        out.append((False, "the receipt lists no spend"))
    return out


def check_all() -> tuple[int, int, list[str]]:
    """(spends ok, spends, lines) over every committed receipt."""
    good = total = 0
    lines: list[str] = []
    for p in receipts():
        r = json.loads(p.read_text(encoding="utf-8"))
        raw = bytes.fromhex(raw_for(p).read_text(encoding="ascii").strip())
        lines.append(f"{r['txid']} (signers {','.join(str(s) for s in r['signers'])} of 3, height {r.get('mined_height')})")
        for ok, line in check_receipt(r, raw):
            good += ok
            total += 1
            lines.append(f"  {'PASS' if ok else 'FAIL'}  {line}")
    return good, total, lines
