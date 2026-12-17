"""PASS / WARN / FAIL lines shared by the tools."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass


@dataclass
class Check:
    status: str  # PASS | WARN | FAIL | SKIP
    name: str
    detail: str = ""


def safe_stdout() -> None:
    """A Windows console or pipe in cp1252 cannot print Kazakh letters: replace, never crash."""
    enc = (getattr(sys.stdout, "encoding", "") or "").lower().replace("-", "")
    if enc != "utf8" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")


def emit(checks: list[Check], *, as_json: bool = False, title: str = "") -> int:
    """Print the checks; exit code 1 if any FAIL."""
    safe_stdout()
    if as_json:
        print(json.dumps([asdict(c) for c in checks], ensure_ascii=False, indent=1))
    else:
        if title:
            print(title)
        w = max((len(c.name) for c in checks), default=0)
        for c in checks:
            print(f"  {c.status:<4}  {c.name:<{w}}  {c.detail}")
        n = {s: sum(1 for c in checks if c.status == s) for s in ("PASS", "WARN", "FAIL", "SKIP")}
        verdict = "FAIL" if n["FAIL"] else "PASS"
        print(f"\n{verdict}: {n['PASS']} passed, {n['WARN']} warnings, {n['FAIL']} failed, {n['SKIP']} skipped")
    sys.stdout.flush()
    return 1 if any(c.status == "FAIL" for c in checks) else 0
