"""python -m tools export <slug> [--format csv|json|zip] [--out PATH] [source]  |  --verify <zip>

The auditor pack of one campaign (core/auditpack.py). Sources are the same as core.audit:
--mock (default, DEMO DATA), --zecd, --ufvk KEY --birthday H, --from-export FILE.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core import audit as A
from core import auditpack as P
from .report import safe_stdout


def pack_from_audit(res: A.Audit, slug: str, network: str, wallet_balance_zat: int | None, fmt: str) -> tuple[bytes, str, str]:
    """(body, media type, file name) for ``fmt`` in csv | json | zip."""
    files = P.build_pack(res, slug, network, wallet_balance_zat)
    if fmt == "zip":
        return P.to_zip(files), "application/zip", f"ashyq-qor-{slug}-{res.as_of}-auditor-pack.zip"
    if fmt == "csv":
        return files["ledger.csv"], "text/csv; charset=utf-8", f"ashyq-qor-{slug}-{res.as_of}-ledger.csv"
    import json

    doc = {n: files[n].decode("utf-8") for n in sorted(files)}
    return A.canonical_json({"format": P.PACK_FORMAT, "files": doc}), "application/json", f"ashyq-qor-{slug}-{res.as_of}-auditor-pack.json"


def verify(path: str) -> int:
    safe_stdout()
    lines = P.verify_pack(Path(path).read_bytes())
    for st, name, detail in lines:
        print(f"  {st:<4}  {name}  {detail}")
    bad = any(st == "FAIL" for st, _, _ in lines)
    print(f"\n{'FAIL' if bad else 'PASS'}: {sum(1 for s, _, _ in lines if s == 'PASS')} passed, "
          f"{sum(1 for s, _, _ in lines if s == 'WARN')} warnings, {sum(1 for s, _, _ in lines if s == 'FAIL')} failed")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools export", description=__doc__.split("\n\n")[0])
    ap.add_argument("slug", nargs="?", help="campaign slug")
    ap.add_argument("--verify", metavar="ZIP", help="recompute hashes and totals of a pack; nothing else is read")
    ap.add_argument("--format", choices=("csv", "json", "zip"), default="zip")
    ap.add_argument("--out", help="output file (default: the pack's own name in the current directory)")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--mock", action="store_true")
    src.add_argument("--zecd", action="store_true")
    src.add_argument("--ufvk")
    src.add_argument("--from-export", metavar="FILE")
    ap.add_argument("--birthday", type=int)
    ap.add_argument("--server", default="zecrocks")
    ap.add_argument("--sync-timeout", type=int, default=600)
    ap.add_argument("--fund", default=str(Path(__file__).resolve().parent.parent / "infra" / "fund.json"))
    ap.add_argument("--proposals")
    ap.add_argument("--as-of", type=int)
    ap.add_argument("--require-anchor", action="store_true")
    ap.add_argument("--network", default="testnet")
    a = ap.parse_args(argv)
    if a.verify:
        return verify(a.verify)
    if not a.slug:
        ap.error("give a campaign slug, or --verify ZIP")
    if a.ufvk and a.birthday is None:
        ap.error("--ufvk needs --birthday")
    if not (a.mock or a.zecd or a.ufvk or a.from_export):
        a.mock = True
        print("no source given: using the demo chain (--mock). DEMO DATA, not real coins.", file=sys.stderr)
    try:
        chain, slugs, props, network = A._source(a)
    except Exception as e:
        print(f"FAIL: cannot read the chain: {e}", file=sys.stderr)
        return 2
    try:
        if a.slug not in slugs:
            print(f"FAIL: unknown campaign {a.slug!r}; published: {', '.join(sorted(slugs))}", file=sys.stderr)
            return 2
        as_of = a.as_of if a.as_of is not None else int(chain.tip_height())
        res = A.audit(chain.list_transactions(), slugs, props, as_of, require_anchor=a.require_anchor)
        bal = getattr(chain, "balance_zat", None)
        wallet = int(bal()) if callable(bal) and not a.as_of else None  # a wallet balance is "now", not at an old height
        body, _, name = pack_from_audit(res, a.slug, network, wallet, a.format)
    finally:
        close = getattr(chain, "close", None)
        if close:
            close()
    out = Path(a.out or name)
    out.write_bytes(body)
    print(f"{out}: {len(body)} bytes, sha256 {A.sha256_hex(body)}, audit {'PASS' if res.ok else 'FAIL'} at block {res.as_of}")
    if a.format == "zip":
        print(f"check it: python -m tools export --verify {out}")
    return 0
