"""Create the testnet wallets used by the stack and pair the watch-only wallet.

Steps (each is skipped when already done, so the script is safe to re-run):
  1. infra/.env with a random RPC password.
  2. `zecd init` for the fund and donor spending wallets. The full init output (it contains the
     24-word mnemonic) goes to infra/secrets/<wallet>.init.txt and is never printed.
  3. `zecd export-ufvk` on the fund wallet -> infra/fund.ufvk.txt (public by design: anyone can
     audit the fund with it) and `zecd init --ufvk` for the watch-only wallet.

Usage:  python infra/setup_wallets.py [--birthday HEIGHT]
"""

from __future__ import annotations

import argparse
import re
import secrets
import subprocess
import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parent
SECRETS = INFRA / "secrets"
ENV_FILE = INFRA / ".env"
UFVK_FILE = INFRA / "fund.ufvk.txt"
BIRTHDAY_FILE = INFRA / "fund.birthday.txt"

# A line holding 12+ lowercase words in a row is treated as a mnemonic and redacted.
_MNEMONIC_RE = re.compile(r"\b(?:[a-z]{3,8}\s+){11,}[a-z]{3,8}\b")


def redact(text: str) -> str:
    return _MNEMONIC_RE.sub("<mnemonic redacted - see infra/secrets>", text)


def compose(*args: str, capture: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "compose", "--profile", "wallets", *args]
    return subprocess.run(
        cmd, cwd=INFRA, capture_output=capture, text=True, encoding="utf-8", errors="replace"
    )


def ensure_env() -> None:
    if ENV_FILE.exists():
        return
    ENV_FILE.write_text(
        f"ZECD_RPC_PASSWORD={secrets.token_hex(16)}\nZECD_TAG=0.11.0-rc1\nZECD_SERVER=zecrocks\n",
        encoding="ascii",
    )
    print("wrote infra/.env")


def run_oneshot(service: str, *args: str) -> subprocess.CompletedProcess[str]:
    return compose(
        "run", "--rm", "--no-deps", service, *args, "--conf=/etc/zecd/zecd.toml",
        "--server=zecrocks",
    )


def is_initialized(service: str) -> bool:
    # The image is distroless (no shell); `config check` warns while keys.toml is missing.
    chk = run_oneshot(service, "config", "check")
    if chk.returncode not in (0, 255) and not chk.stdout:
        raise SystemExit(f"{service}: config check failed:\n{chk.stderr[-2000:]}")
    return "is not initialized" not in (chk.stdout + chk.stderr)


def init_spending(service: str, name: str, birthday: int | None) -> None:
    if is_initialized(service):
        print(f"{name}: already initialized")
        return
    args = ["init"]
    if birthday:
        args.append(f"--birthday={birthday}")
    r = run_oneshot(service, *args)
    SECRETS.mkdir(exist_ok=True)
    out = SECRETS / f"{name}.init.txt"
    out.write_text(r.stdout + "\n--- stderr ---\n" + r.stderr, encoding="utf-8")
    if r.returncode != 0:
        print(redact(r.stderr[-2000:]), file=sys.stderr)
        raise SystemExit(f"{name}: init failed (rc={r.returncode}); output in {out}")
    print(f"{name}: initialized; mnemonic saved to {out.relative_to(INFRA.parent)}")


def export_ufvk() -> str:
    r = run_oneshot("zecd-fund", "export-ufvk")
    m = re.search(r"\buview(?:test)?1[0-9a-z]+\b", r.stdout + r.stderr)
    if not m:
        raise SystemExit("export-ufvk: no UFVK in output:\n" + redact(r.stdout + r.stderr)[-2000:])
    UFVK_FILE.write_text(m.group(0) + "\n", encoding="ascii")
    return m.group(0)


def init_watch(ufvk: str, birthday: int | None) -> None:
    if is_initialized("zecd-watch"):
        print("watch: already initialized")
        return
    args = ["init", f"--ufvk={ufvk}"]
    if birthday:
        args.append(f"--birthday={birthday}")
    r = run_oneshot("zecd-watch", *args)
    if r.returncode != 0:
        raise SystemExit("watch init failed:\n" + redact(r.stdout + r.stderr)[-2000:])
    print("watch: initialized from the fund UFVK")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--birthday", type=int, default=None,
                    help="wallet birthday height (default: chain tip at init time)")
    a = ap.parse_args()
    ensure_env()
    # One birthday for all three wallets, so the watch-only wallet scans from the block the fund
    # wallet was born at and cannot miss its first donations.
    birthday = a.birthday
    if birthday is None and BIRTHDAY_FILE.exists():
        birthday = int(BIRTHDAY_FILE.read_text().strip())
    if birthday is None:
        birthday = chain_birthday()
    BIRTHDAY_FILE.write_text(f"{birthday}\n", encoding="ascii")
    print(f"birthday height: {birthday}")
    init_spending("zecd-fund", "fund", birthday)
    init_spending("zecd-donor", "donor", birthday)
    ufvk = export_ufvk()
    print(f"fund UFVK (public): {ufvk}")
    init_watch(ufvk, birthday)


def chain_birthday() -> int:
    r = run_oneshot("zecd-watch", "chain-info")
    m = re.search(r"birthday for new\s+(\d+)", r.stdout)
    if not m:
        raise SystemExit("chain-info failed:\n" + (r.stdout + r.stderr)[-2000:])
    return int(m.group(1))


if __name__ == "__main__":
    main()
