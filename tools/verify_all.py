"""python -m tools verify-all [--offline]: the project's own checks in one command, one PASS/FAIL with numbers.

  txids        every txid the README and docs claim, looked up on a public explorer (python -m tools txids;
               --offline: format and explorer links only, no network)
  audit-ccf    the ZIP 1016 quarterly round through the app and the audit (python -m tools club ccf, AUDIT k/n)
  audit-run6   the audit of live run 6 on testnet from its export (python -m tools club live, AUDIT k/n)
  path         one donation through the five tools from committed testnet records (python -m tools path)
  buyer-guard  the recorded zip321-kit guard run (docs/runs/buyer-guard-2026-12-20.txt and .json): the DENY
               paid nothing, the ALLOW paid one txid, the report's sha256 equals the receipt, within the cap
  retally      a separate recount of the club vote of live run 6 against the published tally (python -m tools retally)
  retally-anon the anonymous rounds (blind-signed tokens) counted again by the same separate code (python -m tools retally anon)

Each check prints its own line; the last line is "VERIFY-ALL PASS n/n" or "VERIFY-ALL FAIL k/n: names".
Exit 0 when every check passes, 1 when any fails (a check that cannot run, e.g. the explorer is not
reachable, is a FAIL: nothing is counted as verified that was not).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
GUARD_TXT = ROOT / "docs" / "runs" / "buyer-guard-2026-12-20.txt"
GUARD_JSON = ROOT / "docs" / "runs" / "buyer-guard-2026-12-20.json"


@dataclass
class Result:
    ok: bool
    passed: int  # sub-checks passed (txids found, audit lines, path steps ...)
    total: int
    detail: str


# --- the checks ------------------------------------------------------------------------------------

def check_txids(offline: bool = False, fetch: Callable | None = None) -> Result:
    from . import txids as T

    found_all = T.dedupe(T.scan(ROOT))
    if offline:
        unlinked = [t for t in found_all if t.in_md and not t.linked]
        bad = [t for t in found_all if not T.HEX64.fullmatch(t.txid)]
        n = len(found_all)
        return Result(not unlinked and not bad, n - len(unlinked) - len(bad), n,
                      f"{n} claimed txids, offline: format ok and linked to an explorer "
                      f"({len(unlinked)} without a link); not looked up on chain")
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda t: T.lookup(t, fetch or T.fetch_cipherscan), found_all))
    found = sum(1 for t in found_all if t.found)
    missing = sum(1 for t in found_all if t.found is False)
    unchecked = sum(1 for t in found_all if t.found is None)
    tail = (f", {missing} not found" if missing else "") + (f", {unchecked} explorer unreachable" if unchecked else "")
    return Result(found == len(found_all) and found > 0, found, len(found_all),
                  f"{found} of {len(found_all)} claimed transactions found on chain{tail}")


def check_audit_ccf() -> Result:
    from .club import run_ccf

    r = run_ccf("en", out=lambda *_: None)
    return Result(bool(r["ok"]), r["passed"], r["checks"], f"club ccf: AUDIT {r['passed']}/{r['checks']}")


def check_audit_run6() -> Result:
    from .club import live_json

    a = live_json()["audit"]
    return Result(a["passed"] == a["checks"] > 0, a["passed"], a["checks"],
                  f"live run 6 (testnet export): AUDIT {a['passed']}/{a['checks']}")


def check_path() -> Result:
    from . import path as P

    c = P.summary(P.run("en"))
    n = c["passed"] + c["failed"] + c["skipped"]
    return Result(not c["failed"] and c["passed"] > 0, c["passed"], n,
                  f"{c['passed']} PASS, {c['failed']} FAIL, {c['skipped']} SKIP, {c['sep']} separate")


def guard_log_lines(txt: str, rec: dict) -> list[tuple[str, bool]]:
    """What the recorded buyer-guard run must show, from the log and its JSON record together."""
    txt = txt.replace("\r\n", "\n")  # a checkout on Windows may have CRLF line ends
    blocks = [b for b in re.split(r"\n(?=\$ )", txt) if b.startswith("$ ")]
    deny = next((b for b in blocks if "guard: DENY" in b), "")
    allow = next((b for b in blocks if "guard: ALLOW" in b), "")
    paid = re.search(r"^paid: txid ([0-9a-f]{64})$", allow, re.M)
    ver = re.search(r"^verified: sha256 ([0-9a-f]{8,64})\S* = receipt", allow, re.M)
    text = rec.get("text")
    receipt = rec.get("receipt") or {}
    kit = rec.get("kit_guard") or {}
    return [
        ("a DENY run and an ALLOW run are logged", bool(deny) and bool(allow)),
        ("DENY: nothing paid", "nothing paid" in deny and "paid: txid" not in deny),
        ("DENY: exit 3", re.search(r"^exit 3$", deny, re.M) is not None),
        ("ALLOW: one txid paid", paid is not None and len(re.findall(r"^paid: txid", allow, re.M)) == 1),
        ("ALLOW: exit 0", re.search(r"^exit 0$", allow, re.M) is not None),
        ("record: same txid as the log", bool(paid) and rec.get("txid") == paid.group(1)),
        ("record: kit verdict ALLOW", kit.get("verdict") == "ALLOW" and not kit.get("reasons")),
        ("record: result verified", rec.get("result") == "verified"),
        ("record: amount within the cap", 0 < int(rec.get("amount_zat") or 0) <= int(rec.get("cap_zat") or 0)),
        ("record: test network", rec.get("network") == "test" and str(rec.get("address", "")).startswith("utest")),
        ("report text sha256 = receipt", isinstance(text, str) and
         hashlib.sha256(text.encode("utf-8")).hexdigest() == receipt.get("text_sha256")),
        ("log sha256 = receipt", bool(ver) and str(receipt.get("text_sha256", "")).startswith(ver.group(1))),
        ("explorer link names the txid", bool(paid) and paid.group(1) in str(rec.get("explorer", ""))
         and paid.group(1) in allow.split("verified:")[-1]),
    ]


def check_buyer_guard(txt_path: Path = GUARD_TXT, json_path: Path = GUARD_JSON) -> Result:
    lines = guard_log_lines(Path(txt_path).read_text(encoding="utf-8"),
                            json.loads(Path(json_path).read_text(encoding="utf-8")))
    k = sum(1 for _, ok in lines if ok)
    bad = [n for n, ok in lines if not ok]
    return Result(k == len(lines), k, len(lines), f"{Path(txt_path).name}: {k}/{len(lines)} facts hold"
                  + (f" (not: {'; '.join(bad)})" if bad else ""))


def check_retally() -> Result:
    from .retally import run

    r = run()
    return Result(bool(r["ok"]), r["passed"], r["checks"],
                  f"separate recount of the club vote = published: {r['passed']}/{r['checks']}")


def check_retally_anon() -> Result:
    from .retally import anon_run

    r = anon_run()
    return Result(bool(r["ok"]), r["passed"], r["checks"],
                  f"separate recount of the anonymous rounds = published: {r['passed']}/{r['checks']}")


def checks(offline: bool = False) -> list[tuple[str, Callable[[], Result]]]:
    return [("txids", lambda: check_txids(offline)), ("audit-ccf", check_audit_ccf), ("audit-run6", check_audit_run6),
            ("path", check_path), ("buyer-guard", check_buyer_guard), ("retally", check_retally),
            ("retally-anon", check_retally_anon)]


def run_all(items: list[tuple[str, Callable[[], Result]]], out=print) -> tuple[bool, list[tuple[str, Result]]]:
    done: list[tuple[str, Result]] = []
    for name, fn in items:
        t0 = time.monotonic()
        try:
            with contextlib.redirect_stdout(io.StringIO()):  # the sub-checks' own chatter stays out of the summary
                r = fn()
        except Exception as e:  # noqa: BLE001 - a check that cannot run is a FAIL, never skipped
            r = Result(False, 0, 0, f"could not run: {type(e).__name__}: {e}")
        done.append((name, r))
        out(f"{'PASS' if r.ok else 'FAIL'}  {name:<12} {r.passed}/{r.total}  {r.detail}  ({time.monotonic() - t0:.1f} s)")
    failed = [n for n, r in done if not r.ok]
    out("")
    out(f"VERIFY-ALL PASS {len(done)}/{len(done)}" if not failed
        else f"VERIFY-ALL FAIL {len(done) - len(failed)}/{len(done)}: {', '.join(failed)}")
    return not failed, done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools verify-all", description=__doc__.split("\n\n")[0])
    ap.add_argument("--offline", action="store_true", help="txids: format and explorer links only, no network")
    a = ap.parse_args(argv)
    from .report import safe_stdout

    safe_stdout()
    ok, _ = run_all(checks(a.offline))
    sys.stdout.flush()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
