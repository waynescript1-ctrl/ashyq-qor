"""Isolation for the whole suite: no network, no leaked env vars, no real data/ or secrets, no clock races.

- A test that opens a socket to a non-local address fails, unless it is marked ``@pytest.mark.network``.
- Environment variables a test changes without monkeypatch are put back, and the test fails.
- The in-memory rate limiter (api.ratelimit) sees a frozen clock, so "the 241st request is refused"
  does not depend on how fast the machine is (a loaded full run used to refill a token or two).
- After each test, data/, infra/secrets/ and infra/.env must hold the same bytes as before it (a live
  service rewriting a file unchanged is not a change).
"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import socket
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PROTECTED = (ROOT / "data", ROOT / "infra" / "secrets", ROOT / "infra" / ".env")
IGNORED_ENV = {"PYTEST_CURRENT_TEST"}  # pytest's own, set around every phase
LOCAL_NAMES = {"localhost", "localhost.localdomain", "testserver", "testclient", ""}


def pytest_configure(config):
    config.addinivalue_line("markers", "network: the test may open sockets to non-local addresses")
    config.addinivalue_line("markers", "real_clock: the rate limiter runs on the real monotonic clock")


def _is_local_host(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if host is None:
        return True
    host = str(host).strip("[]").split("%", 1)[0].lower()
    if host in LOCAL_NAMES or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_unspecified


def _is_local_addr(addr) -> bool:
    if not isinstance(addr, tuple):  # AF_UNIX path or similar
        return True
    return _is_local_host(addr[0])


@pytest.fixture(autouse=True)
def _no_network(request, monkeypatch):
    if request.node.get_closest_marker("network"):
        yield
        return
    blocked: list[str] = []

    def refuse(what: str):
        blocked.append(what)
        pytest.fail(f"test tried to reach the network: {what} (mark it @pytest.mark.network if intended)",
                    pytrace=False)

    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, addr):
        if not _is_local_addr(addr):
            refuse(f"connect {addr!r}")
        return real_connect(self, addr)

    def connect_ex(self, addr):
        if not _is_local_addr(addr):
            refuse(f"connect_ex {addr!r}")
        return real_connect_ex(self, addr)

    def getaddrinfo(host, *a, **k):
        if not _is_local_host(host):
            refuse(f"resolve {host!r}")
        return real_getaddrinfo(host, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield
    if blocked:  # the code under test may have swallowed the failure
        pytest.fail(f"test tried to reach the network: {blocked}", pytrace=False)


@pytest.fixture(autouse=True)
def _env_is_restored():
    before = dict(os.environ)
    yield
    after = dict(os.environ)
    if after == before:
        return
    changed = sorted(k for k in before.keys() | after.keys()
                     if before.get(k) != after.get(k) and k not in IGNORED_ENV)
    if not changed:
        return
    os.environ.clear()
    os.environ.update(before)
    pytest.fail(f"test leaked environment variables {changed}; use monkeypatch.setenv", pytrace=False)


@pytest.fixture(autouse=True)
def _frozen_rate_limit_clock(request, monkeypatch):
    if request.node.get_closest_marker("real_clock"):
        return
    try:
        import api.ratelimit as rl
    except ImportError:
        return
    monkeypatch.setattr(rl, "time", types.SimpleNamespace(monotonic=lambda: 1_000_000.0))


_DIGESTS: dict[tuple[str, int, int], str] = {}  # (path, size, mtime_ns) -> sha256: a file is read once per change
_ATOMIC_TMP = (".paid-", ".quotes-")  # core.paid_report's half-written temp files, renamed over the book


def _digest(f: Path, st: os.stat_result) -> str:
    key = (str(f), st.st_size, st.st_mtime_ns)
    if key not in _DIGESTS:
        for attempt in range(20):
            try:
                _DIGESTS[key] = hashlib.sha256(f.read_bytes()).hexdigest()
                break
            except PermissionError:  # Windows: the service is renaming its new book over this one right now
                if attempt == 19:
                    raise
                time.sleep(0.05)
    return _DIGESTS[key]


def _snapshot(protected=PROTECTED, root: Path = ROOT) -> dict[str, tuple[int, str]]:
    """Size and content of every protected file. Content, not mtime: a running ``paidreport serve`` rewrites
    its unchanged book every 20 s and checkpoints its SQLite WAL now and then, and a test that happened to run
    then failed as if it had written them."""
    out: dict[str, tuple[int, str]] = {}
    for p in protected:
        files = [p] if p.is_file() else (sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else [])
        for f in files:
            # SQLite's -wal/-shm sidecars change when any open connection checkpoints;
            # the database file itself is still compared.
            if f.name.endswith(("-wal", "-shm", "-journal")) or f.name.startswith(_ATOMIC_TMP):
                continue
            if f.with_name(f.name + "-wal").exists():
                # a database another process holds open (its WAL is there): its checkpoints rewrite the file
                # whenever they like; a test opening it would create the WAL and show up here as a change
                out[str(f.relative_to(root))] = (-1, "open in WAL mode")
                continue
            try:
                st = f.stat()
                out[str(f.relative_to(root))] = (st.st_size, _digest(f, st))
            except FileNotFoundError:  # a temp file renamed away between the listing and the read
                continue
        if p.is_dir() and not files:
            out[str(p.relative_to(root)) + "/"] = (0, "")
    return out


@pytest.fixture(autouse=True)
def _real_data_untouched():
    before = _snapshot()
    yield
    after = _snapshot()
    if after != before:
        diff = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        pytest.fail(f"test changed real files: {diff}; use tmp_path", pytrace=False)
