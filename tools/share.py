"""Public demo from this PC: python -m tools share [--port 8787] [--chain mock|zecd|replay] [--yes-publish]

Starts the app in public-demo mode (PUBLIC_DEMO=1: read-only, strict limits, banner) bound to
127.0.0.1 and prints the exact cloudflared quick-tunnel command. Nothing leaves this PC unless
you add --yes-publish: then it also runs the tunnel and prints the public address.
Ctrl+C stops the tunnel and the server. --dry-run only prints what would run.
Docs: docs/PUBLIC_DEMO.md
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLOUDFLARED_WIN = Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe")
WARNING = """
!! --yes-publish: this exposes the demo to the whole internet at a public address.
!! It is read-only and rate-limited (docs/PUBLIC_DEMO.md), but anyone with the link can open it.
!! Ctrl+C here closes the tunnel and the server; the address stops working at once.
"""


def demo_env(db: Path, chain: str, port: int) -> dict[str, str]:
    env = {"PUBLIC_DEMO": "1", "CHAIN": chain, "ASHYQ_DB": str(db), "HOST": "127.0.0.1", "PORT": str(port),
           "TRUSTED_PROXIES": "127.0.0.1,::1",  # the tunnel connects from here; its X-Forwarded-For names the visitor
           "SYNC_INTERVAL": "20"}
    if chain in ("mock", "replay"):
        env["MOCK_AUTOPAY"] = ""  # no pretend payments: nothing in the demo moves
    return env


def tunnel_command(port: int, exe: str = "cloudflared") -> list[str]:
    return [exe, "tunnel", "--url", f"http://127.0.0.1:{port}"]


def find_cloudflared(explicit: str | None = None) -> str | None:
    for c in (explicit, shutil.which("cloudflared"), str(CLOUDFLARED_WIN) if CLOUDFLARED_WIN.is_file() else None):
        if c and (shutil.which(c) or Path(c).is_file()):
            return c
    return None


def _wait_ready(port: int, proc: subprocess.Popen, seconds: float = 40.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end and proc.poll() is None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as r:
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.4)
    return False


def _stop(proc: subprocess.Popen | None) -> None:
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(8)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools share", description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--chain", choices=("mock", "zecd", "replay"), default="mock",
                    help="mock: offline demo data; zecd: read-only watch-only view of the testnet fund (needs zecd-watch); "
                         "replay: the recorded live testnet run of 19 Dec 2026 from its committed files (not live)")
    ap.add_argument("--yes-publish", action="store_true", help="also run the cloudflared tunnel (exposes the demo to the internet)")
    ap.add_argument("--cloudflared", help="path to cloudflared (default: PATH, then Program Files (x86))")
    ap.add_argument("--dry-run", action="store_true", help="print what would run, start nothing")
    a = ap.parse_args(argv)

    exe = find_cloudflared(a.cloudflared)
    cmd = tunnel_command(a.port, exe or "cloudflared")
    shown = subprocess.list2cmdline(cmd) if os.name == "nt" else " ".join(cmd)
    print(f"public demo ({a.chain}) on http://127.0.0.1:{a.port}  [PUBLIC_DEMO=1, bound to 127.0.0.1 only]")
    if a.chain == "replay":
        print("data: the recorded public testnet run of 19 Dec 2026 (docs/LIVE_RUN.md), replayed read-only; not a live chain")
    print(f"tunnel command (not run without --yes-publish):\n  {shown}")
    if exe is None:
        print("  cloudflared was not found; install it or pass --cloudflared <path>")
    if a.dry_run:
        print("dry run: nothing started")
        return 0
    if a.yes_publish and exe is None:
        print("cannot publish: cloudflared not found", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        env = {**os.environ, **demo_env(Path(tmp) / "demo.sqlite", a.chain, a.port), "PYTHONUTF8": "1"}
        server = tunnel = None
        try:
            server = subprocess.Popen([sys.executable, "-m", "api", "--host", "127.0.0.1", "--port", str(a.port)],
                                      cwd=ROOT, env=env)
            if not _wait_ready(a.port, server):
                print("the server did not become ready (is the port busy?)", file=sys.stderr)
                return 1
            print(f"server ready: http://127.0.0.1:{a.port}/healthz ok")
            if a.yes_publish:
                print(WARNING)
                tunnel = subprocess.Popen(cmd)  # cloudflared prints the https://....trycloudflare.com address itself
            else:
                print("local only. To publish, stop this and run again with --yes-publish. Ctrl+C to stop.")
            while server.poll() is None and (tunnel is None or tunnel.poll() is None):
                time.sleep(0.5)
            print("a process ended; shutting down", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("\nstopping ...")
            return 0
        finally:
            _stop(tunnel)
            _stop(server)


if __name__ == "__main__":
    raise SystemExit(main())
