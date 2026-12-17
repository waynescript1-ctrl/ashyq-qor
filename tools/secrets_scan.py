"""Secret scan of the files git tracks: python -m tools secrets

Fails on files that must never be committed (.env, seeds, wallet dirs, private keys, databases)
and on high-confidence secret patterns inside tracked text (Zcash spending keys, PEM private
keys, Telegram bot tokens). The fund's viewing key (infra/fund.ufvk.txt) is public on purpose
and is checked to be a *viewing* key, not a spending key.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path

from .report import Check

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_FILES = [".env", "*.env", "*.seed", "*.key", "*.mnemonic", "*.pem", "id_rsa*", "id_ed25519*",
                   "*.sqlite", "*.sqlite-*", "*.wallet", "wallet.dat"]
FORBIDDEN_DIRS = ["wallets/", "secrets/", "infra/secrets/", ".venv/", "data/"]
ALLOWED_FILES = {".env.example", "bot/env.example"}

SECRET_PATTERNS = [
    ("Zcash Sapling spending key", re.compile(r"secret-extended-key-(?:main|test|regtest)1[0-9a-z]{30,}")),
    ("Zcash unified spending key", re.compile(r"\busk(?:ey)?(?:test|regtest)?1[0-9a-z]{60,}")),
    ("PEM private key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("Telegram bot token", re.compile(r"\b\d{8,10}:AA[0-9A-Za-z_-]{33}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{36}\b")),
]
TEXT_SUFFIXES = {".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".sh",
                 ".example", ".cfg", ".ini", ".tmpl", ""}


def tracked_files(root: Path = ROOT) -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
        return [p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        skip = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "data"}
        return [str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*")
                if p.is_file() and not skip.intersection(p.relative_to(root).parts)]


def forbidden(path: str) -> bool:
    if path in ALLOWED_FILES:
        return False
    name = path.rsplit("/", 1)[-1]
    if any(fnmatch.fnmatch(name, pat) for pat in FORBIDDEN_FILES):
        return True
    return any(path.startswith(d) or f"/{d}" in path for d in FORBIDDEN_DIRS)


def scan_text(text: str) -> list[str]:
    return [name for name, rx in SECRET_PATTERNS if rx.search(text)]


def scan(root: Path = ROOT, files: list[str] | None = None) -> list[Check]:
    files = tracked_files(root) if files is None else files
    checks: list[Check] = []
    bad_files = [f for f in files if forbidden(f)]
    checks.append(Check("FAIL" if bad_files else "PASS", "no secret files tracked",
                        ", ".join(bad_files[:8]) if bad_files else f"{len(files)} tracked files checked"))
    hits: list[str] = []
    for f in files:
        p = root / f
        if p.suffix.lower() not in TEXT_SUFFIXES or not p.is_file() or p.stat().st_size > 2_000_000:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits += [f"{f}: {name}" for name in scan_text(text)]
    checks.append(Check("FAIL" if hits else "PASS", "no secrets inside tracked files",
                        "; ".join(hits[:8]) if hits else "spending keys, private keys, bot tokens: none"))
    ufvk = root / "infra" / "fund.ufvk.txt"
    if ufvk.is_file():
        key = ufvk.read_text(encoding="ascii", errors="replace").strip()
        ok = key.startswith(("uviewtest1", "uview1", "uviewregtest1"))
        checks.append(Check("PASS" if ok else "FAIL", "published key is a viewing key",
                            f"{key[:14]}... ({len(key)} chars)" if ok else "infra/fund.ufvk.txt is not a UFVK"))
    return checks


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, check=True, timeout=300)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    return out.stdout.decode("utf-8", "replace")


def scan_history(root: Path = ROOT) -> list[Check]:
    """Every commit on every branch: files that were ever added, and every added line of every patch.

    A secret that was committed and later deleted is still in the history (and in every clone),
    so the working tree being clean is not enough.
    """
    names = _git(root, "log", "--all", "--diff-filter=A", "--name-only", "--pretty=format:")
    patch = _git(root, "log", "--all", "-p", "--no-color", "--no-ext-diff", "--unified=0", "--pretty=format:commit %H")
    commits = _git(root, "rev-list", "--all", "--count")
    if names is None or patch is None:
        return [Check("SKIP", "git history", "not a git checkout (or git is missing): history not scanned")]
    ever = sorted({n for n in names.splitlines() if n})
    bad_files = [f for f in ever if forbidden(f)]
    hits: list[str] = []
    commit = ""
    for line in patch.splitlines():
        if line.startswith("commit "):
            commit = line[7:19]
        elif line.startswith("+") and not line.startswith("+++"):
            hits += [f"{commit}: {name}" for name in scan_text(line)]
    n = (commits or "").strip() or "?"
    return [
        Check("FAIL" if bad_files else "PASS", "no secret files ever committed",
              ", ".join(bad_files[:8]) if bad_files else f"{len(ever)} paths in {n} commits"),
        Check("FAIL" if hits else "PASS", "no secrets in any commit",
              "; ".join(sorted(set(hits))[:8]) if hits else f"every added line of {n} commits"),
    ]


def main(argv: list[str] | None = None) -> int:
    import argparse

    from .report import emit

    ap = argparse.ArgumentParser(prog="python -m tools secrets", description=__doc__.split("\n\n")[0])
    ap.add_argument("--history", action="store_true", help="also scan every commit of the git history")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    checks = scan() + (scan_history() if a.history else [])
    title = "Secret scan (git-tracked files" + (" and git history)" if a.history else ")")
    return emit(checks, as_json=a.json, title=title)
