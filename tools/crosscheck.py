"""python -m tools crosscheck AUDIT WALLET [--memo-prefix N]

Compares the audit's rows with a transaction list exported from a wallet you run yourself,
per txid: direction, amount, block height and the first characters of the memo.

AUDIT   the audit snapshot (python -m core.audit export ... --out snap.json) or report.csv
        (python -m core.audit report ...).
WALLET  JSON from zecd `z_listtransactions` (a list, or {"result": [...]}) or the CSV of the
        Unstoppable fork's memo journal (txid,date,direction,amount_zec,type,campaign,donor_code,memo;
        it has no block height, so the height is not compared).

Prints MATCH or MISMATCH per txid and ends with exit code 0 (all match), 1 (some mismatch) or 2 (unreadable input).
A transaction the audit lists but the wallet does not (for example dropped by a reorg) is MISMATCH: missing in wallet.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.chain_zecd import entries_to_ledger
from core.models import ZAT_PER_ZEC


@dataclass
class Row:
    txid: str
    direction: str
    amount_zat: int
    height: int | None
    memo: str


class InputError(ValueError):
    pass


def _norm_memo(s: str) -> str:
    s = (s or "").strip()
    return s[1:] if s.startswith("'") else s  # the fork's CSV guards formula-like memos with a leading '


def _int_or_none(v: Any) -> int | None:
    try:
        return int(v) if v not in (None, "") else None
    except ValueError:
        return None


def load_audit(path: Path) -> list[Row]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".csv":
        return [Row(r["txid"], r["direction"], int(r["amount_zat"]), _int_or_none(r["block_height"]), r.get("memo", ""))
                for r in csv.DictReader(io.StringIO(text))]
    doc = json.loads(text)
    rows = doc.get("rows") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or (rows and not isinstance(rows[0], dict)):
        raise InputError("not an audit snapshot: expected a JSON object with a list of rows "
                         "(python -m core.audit export ... --out snap.json); report.json holds only totals")
    return [Row(r["txid"], r["direction"], int(r["amount_zat"]), _int_or_none(r.get("block_height")), r.get("memo_raw", ""))
            for r in rows]


def load_wallet(path: Path) -> list[Row]:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".csv":
        out = []
        for r in csv.DictReader(io.StringIO(text)):
            zat = int((Decimal(r["amount_zec"]) * ZAT_PER_ZEC).to_integral_value())
            out.append(Row(r["txid"], r["direction"], zat, None, _norm_memo(r.get("memo", ""))))
        return out
    doc = json.loads(text)
    entries = doc.get("result") if isinstance(doc, dict) else doc
    if not isinstance(entries, list):
        raise InputError("not a zecd transaction list: expected a JSON list or {\"result\": [...]}")
    return [Row(t.txid, t.direction, t.amount_zat, t.block_height, t.memo_raw) for t in entries_to_ledger(entries)]


def compare(audit: list[Row], wallet: list[Row], prefix: int = 16) -> list[tuple[str, bool, str]]:
    by_key = {(w.txid, w.direction): w for w in wallet}
    results: list[tuple[str, bool, str]] = []
    seen = set()
    for a in audit:
        key = (a.txid, a.direction)
        seen.add(key)
        w = by_key.get(key)
        label = f"{a.txid[:16]} {a.direction}"
        if w is None:
            results.append((label, False, "missing in wallet (never seen, or dropped by a reorg)"))
            continue
        bad = []
        if a.amount_zat != w.amount_zat:
            bad.append(f"amount audit {a.amount_zat} wallet {w.amount_zat} zat")
        if a.height is not None and w.height is not None and a.height != w.height:
            bad.append(f"height audit {a.height} wallet {w.height}")
        want = _norm_memo(a.memo)[:prefix]
        if want and not _norm_memo(w.memo).startswith(want) and want not in w.memo:
            bad.append(f"memo prefix audit {want!r} wallet {_norm_memo(w.memo)[:prefix]!r}")
        results.append((label, not bad, "; ".join(bad) or f"{a.amount_zat} zat" + (f" at {a.height}" if a.height else "")))
    for (txid, d), w in by_key.items():
        if (txid, d) not in seen:
            results.append((f"{txid[:16]} {d}", False, "in wallet, not in the audit"))
    return results


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools crosscheck", description=__doc__.split("\n\n")[0])
    p.add_argument("audit", type=Path)
    p.add_argument("wallet", type=Path)
    p.add_argument("--memo-prefix", type=int, default=16, help="memo characters compared (default 16)")
    a = p.parse_args(argv)
    try:
        res = compare(load_audit(a.audit), load_wallet(a.wallet), a.memo_prefix)
    except (OSError, ValueError, KeyError) as e:
        print(f"cannot read input: {e}", file=sys.stderr)
        return 2
    for label, ok, detail in res:
        print(f"{'MATCH   ' if ok else 'MISMATCH'}  {label}: {detail}")
    bad = sum(1 for _, ok, _ in res if not ok)
    print(f"\n{'MATCH' if not bad else 'MISMATCH'}: {len(res) - bad} of {len(res)} transactions agree")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
