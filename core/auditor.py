"""A throwaway watch-only wallet built from nothing but the published UFVK and its birthday.

Used by ``python -m core.audit ... --ufvk KEY --birthday H``: it starts the same zecd image as the
app's watch-only service (infra/watch) in a fresh container with a fresh data volume and a random
RPC password, bound to 127.0.0.1 only, waits until the wallet has caught up with the chain, and
hands back a ChainAdapter. ``close()`` removes the container and its data. Nothing of the app
(database, API, its own zecd) is involved, so the audit trusts only the chain and the light server.
"""

from __future__ import annotations

import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from .chain_zecd import ZecdChain, ZecdError, ZecdRpc

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "ashyq-qor/watch:local"
VIEWING_KEY_PREFIXES = ("uviewtest1", "uview1", "uviewregtest1")


class AuditorError(RuntimeError):
    pass


def read_ufvk(value: str) -> str:
    """The key itself, or a file that holds it. Refuses anything that is not a unified full viewing key."""
    p = Path(value)
    try:
        if len(value) < 400 and p.is_file():
            value = p.read_text(encoding="ascii")
    except OSError:
        pass
    key = "".join(value.split())
    if not key.startswith(VIEWING_KEY_PREFIXES):
        raise AuditorError("not a unified full viewing key (expected uviewtest1... or uview1...); "
                           "never paste a seed phrase or spending key here")
    return key


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def docker_run_args(name: str, port: int, fund_dir: Path, password: str, server: str) -> list[str]:
    return ["docker", "run", "-d", "--rm", "--name", name,
            "-e", f"ZECD_RPC_PASSWORD={password}", "-e", f"ZECD_SERVER={server}",
            "-p", f"127.0.0.1:{port}:18252",
            "-v", f"{fund_dir}:/fund:ro",
            "-v", f"{fund_dir / 'zecd.toml'}:/etc/zecd/zecd.toml:ro",
            "--security-opt", "no-new-privileges:true", IMAGE]


class ThrowawayZecd(ZecdChain):
    def __init__(self, rpc: ZecdRpc, name: str, tmp: tempfile.TemporaryDirectory):
        super().__init__(rpc)
        self.name = name
        self._tmp = tmp

    def close(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)
        self._tmp.cleanup()


def wait_synced(chain: ZecdChain, birthday: int, timeout: float, *, poll: float = 5.0, settle: int = 3,
                log=print, clock=time.monotonic, sleep=time.sleep) -> int:
    """Wait until zecd answers and its scanned height stops jumping (at most 2 blocks per poll)."""
    end = clock() + timeout
    last, calm = None, 0
    while clock() < end:
        try:
            h = int(chain.tip_height())
        except ZecdError:
            h = None
        if h is not None and h >= birthday:
            calm = calm + 1 if last is not None and 0 <= h - last <= 2 else 0
            if calm >= settle:
                return h
            if last is None or h - last > 2:
                log(f"  scanning... height {h}")
            last = h
        sleep(poll)
    raise AuditorError(f"the throwaway wallet did not catch up within {timeout:.0f} s (last height {last})")


def throwaway_watch_wallet(ufvk: str, birthday: int, *, server: str = "zecrocks", timeout: float = 600,
                           log=print) -> ThrowawayZecd:
    if not shutil.which("docker"):
        raise AuditorError("docker is needed for --ufvk (or run zecd yourself and use --zecd)")
    key = read_ufvk(ufvk)
    tmp = tempfile.TemporaryDirectory(prefix="aq-audit-")
    d = Path(tmp.name)
    (d / "fund.ufvk.txt").write_text(key + "\n", encoding="ascii")
    (d / "fund.birthday.txt").write_text(f"{int(birthday)}\n", encoding="ascii")
    shutil.copyfile(ROOT / "infra" / "zecd" / "watch.toml", d / "zecd.toml")
    log("building the watch-only zecd image (infra/watch)...")
    b = subprocess.run(["docker", "build", "-q", "-t", IMAGE, str(ROOT / "infra" / "watch")],
                       capture_output=True, text=True)
    if b.returncode:
        tmp.cleanup()
        raise AuditorError(f"docker build failed: {b.stderr.strip()[-400:]}")
    name = f"aq-audit-{secrets.token_hex(4)}"
    password, port = secrets.token_urlsafe(18), free_port()
    r = subprocess.run(docker_run_args(name, port, d, password, server), capture_output=True, text=True)
    if r.returncode:
        tmp.cleanup()
        raise AuditorError(f"docker run failed: {r.stderr.strip()[-400:]}")
    chain = ThrowawayZecd(ZecdRpc(f"http://127.0.0.1:{port}/", "zec", password, timeout=20), name, tmp)
    log(f"watch-only wallet {name} from the UFVK, birthday {birthday}, via {server}; waiting for sync")
    try:
        h = wait_synced(chain, int(birthday), timeout, log=log)
    except BaseException:
        chain.close()
        raise
    log(f"  synced to height {h}")
    return chain
