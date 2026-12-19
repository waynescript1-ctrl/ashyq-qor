"""Is this machine ready? python -m tools doctor [--json]

Checks Python, pinned dependencies, optional tools (Node, Docker), the watch-only zecd if one is
configured, the app port, the public viewing key and birthday, that the page makes no third-party
requests, and that no secret is tracked by git. FAIL means the offline demo or tests will not
work; WARN means an optional part (live testnet stack, page-render tests) is not available.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

from .report import Check, emit
from .secrets_scan import scan as secret_scan

ROOT = Path(__file__).resolve().parent.parent
MIN_PY = (3, 12)


def check_python() -> Check:
    v = sys.version_info
    ok = v[:2] >= MIN_PY
    return Check("PASS" if ok else "FAIL", "Python", f"{v.major}.{v.minor}.{v.micro}"
                 + ("" if ok else f" (need {MIN_PY[0]}.{MIN_PY[1]}+)"))


def pins(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^]]+\])?==([^\s#]+)", line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def check_deps() -> list[Check]:
    out = []
    for req, required in (("requirements.txt", True), ("requirements-dev.txt", False)):
        want = pins(ROOT / req)
        missing, other = [], []
        for name, ver in want.items():
            try:
                have = md.version(name)
            except md.PackageNotFoundError:
                missing.append(name)
                continue
            if have != ver:
                other.append(f"{name} {have} (pinned {ver})")
        if missing:
            out.append(Check("FAIL" if required else "WARN", f"deps: {req}",
                             f"missing {', '.join(missing)}: pip install -r {req}"))
        elif other:
            out.append(Check("WARN", f"deps: {req}", "versions differ: " + "; ".join(other)))
        else:
            out.append(Check("PASS", f"deps: {req}", f"{len(want)} pinned packages installed"))
    return out


def _run(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def check_tools() -> list[Check]:
    node = _run(["node", "--version"])
    docker = _run(["docker", "--version"])
    compose = _run(["docker", "compose", "version", "--short"]) if docker else None
    daemon = _run(["docker", "info", "--format", "{{.ServerVersion}}"]) if docker else None
    return [
        Check("PASS" if node else "WARN", "Node.js (optional)",
              node or "not found: the page-rendering security tests are skipped"),
        Check("PASS" if daemon else "WARN", "Docker (optional)",
              f"{docker}; compose {compose}; daemon {daemon}" if daemon else
              (f"{docker}, but the daemon is not running" if docker else
               "not found: needed only for the live testnet stack and the regtest run")),
    ]


def check_zecd() -> Check:
    env_file = ROOT / "infra" / ".env"
    url = os.environ.get("ZECD_URL")
    configured = bool(url or os.environ.get("ZECD_RPC_PASSWORD") or env_file.is_file())
    if not configured:
        return Check("SKIP", "zecd watch-only wallet", "not configured (only CHAIN=zecd needs it; "
                     "`docker compose up --build` starts one)")
    try:
        from core.chain_zecd import ZecdChain

        chain = ZecdChain.from_env()
        chain.rpc.timeout = 5
        tip = chain.tip_height()
        return Check("PASS", "zecd watch-only wallet", f"{chain.rpc.url} answers, scanned to height {tip}")
    except Exception as e:  # unreachable, wrong password, not synced
        return Check("WARN", "zecd watch-only wallet", f"configured but not reachable: {type(e).__name__}: "
                     f"{str(e)[:120]}")


def check_port(port: int) -> Check:
    with socket.socket() as s:
        s.settimeout(0.5)
        busy = s.connect_ex(("127.0.0.1", port)) == 0
    if not busy:
        return Check("PASS", f"port {port}", "free for `python -m api`")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as r:
            h = json.loads(r.read())
        return Check("PASS", f"port {port}", f"Ashyq Qor is already running there (chain {h.get('chain')}, "
                     f"tip {h.get('tip_height')})")
    except Exception:
        return Check("WARN", f"port {port}", "taken by another program: use `python -m api --port 8001`")


def check_fund_key() -> list[Check]:
    out = []
    key = (ROOT / "infra" / "fund.ufvk.txt")
    bday = (ROOT / "infra" / "fund.birthday.txt")
    k = key.read_text(encoding="ascii", errors="replace").strip() if key.is_file() else ""
    b = bday.read_text(encoding="ascii", errors="replace").strip() if bday.is_file() else ""
    out.append(Check("PASS" if k.startswith("uviewtest1") else "FAIL", "public UFVK (infra/fund.ufvk.txt)",
                     f"testnet viewing key, {len(k)} chars" if k.startswith("uviewtest1") else "missing or not testnet"))
    out.append(Check("PASS" if b.isdigit() else "FAIL", "UFVK birthday (infra/fund.birthday.txt)",
                     f"height {b}" if b.isdigit() else "missing: an auditor would see nothing"))
    try:
        doc = json.loads((ROOT / "infra" / "fund.json").read_text(encoding="utf-8"))
        out.append(Check("PASS", "fund file (infra/fund.json)",
                         f"{len(doc.get('campaigns', []))} campaigns, {len(doc.get('proposals', []))} published "
                         f"proposals, {len(doc.get('drafts', []))} drafts"))
    except (OSError, ValueError) as e:
        out.append(Check("FAIL", "fund file (infra/fund.json)", str(e)[:120]))
    return out


EXTERNAL = re.compile(r"""(?:src|href|url)\s*[=(]\s*["']?(?:https?:)?//""", re.I)


def check_page() -> Check:
    hits = []
    for p in sorted((ROOT / "web").glob("*.*")):
        if p.suffix in (".html", ".css", ".js"):
            text = p.read_text(encoding="utf-8")
            hits += [f"{p.name}" for _ in EXTERNAL.finditer(text)]
    return Check("FAIL" if hits else "PASS", "page loads nothing from third parties",
                 ", ".join(sorted(set(hits))) if hits else "fonts, scripts and styles are served locally")


def check_data_dir() -> Check:
    d = ROOT / "data"
    try:
        d.mkdir(exist_ok=True)
        probe = d / ".doctor-probe"
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
        return Check("PASS", "data/ is writable", str(d.relative_to(ROOT)) + "/ (SQLite ledger)")
    except OSError as e:
        return Check("FAIL", "data/ is writable", str(e)[:120])


GENERATED_COMMENT = re.compile(r"<!--(?:n:[\w.-]+|/n|timeline:(?:begin|end))-->")


def readme_placeholders(readme: str) -> list[str]:
    """Things that must not ship: <owner>-style slots, leftover HTML comments, "(... if any)" slots.

    The comments the tools generate themselves (numbers, timeline) are not leftovers."""
    left = set(re.findall(r"<(?:repository URL|owner)>", readme))
    # the generated timeline quotes commit subjects, which may mention these slots by name
    stripped = re.sub(r"<!--timeline:begin-->.*?<!--timeline:end-->", "", readme, flags=re.S)
    stripped = GENERATED_COMMENT.sub("", stripped)
    left |= {f"HTML comment {c.strip()[:40]!r}" for c in re.findall(r"<!--(.*?)-->", stripped, re.S)}
    left |= {m.group(0) for m in re.finditer(r"\([^()\n]*\bif any\)", stripped, re.I)}
    return sorted(left)


def check_release() -> list[Check]:
    left = readme_placeholders((ROOT / "README.md").read_text(encoding="utf-8"))
    return [Check("WARN" if left else "PASS", "README placeholders",
                  f"fill before publishing: {', '.join(left)}" if left else "none")]


def run_checks(port: int = 8000) -> list[Check]:
    checks = [check_python(), *check_deps(), *check_tools(), check_zecd(), check_port(port),
              *check_fund_key(), check_page(), check_data_dir()]
    checks += secret_scan()
    checks += check_release()
    return checks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools doctor", description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    return emit(run_checks(a.port), as_json=a.json, title="Ashyq Qor doctor")
