"""Isolation for the whole suite: no network, no leaked env vars, no real data/ or secrets, no clock races.

- A test that opens a socket to a non-local address fails, unless it is marked ``@pytest.mark.network``.
- Environment variables a test changes without monkeypatch are put back, and the test fails.
- The in-memory rate limiter (api.ratelimit) sees a frozen clock, so "the 241st request is refused"
  does not depend on how fast the machine is (a loaded full run used to refill a token or two).
- After each test, data/, infra/secrets/ and infra/.env must look exactly as before it.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import sys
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


def _snapshot() -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for p in PROTECTED:
        files = [p] if p.is_file() else (sorted(q for q in p.rglob("*") if q.is_file()) if p.is_dir() else [])
        for f in files:
            # SQLite's -wal/-shm sidecars change when any open connection checkpoints;
            # the database file itself is still compared.
            if f.name.endswith(("-wal", "-shm", "-journal")):
                continue
            st = f.stat()
            out[str(f.relative_to(ROOT))] = (st.st_size, st.st_mtime_ns)
        if p.is_dir() and not files:
            out[str(p.relative_to(ROOT)) + "/"] = (0, 0)
    return out


@pytest.fixture(autouse=True)
def _real_data_untouched():
    before = _snapshot()
    yield
    after = _snapshot()
    if after != before:
        diff = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        pytest.fail(f"test changed real files: {diff}; use tmp_path", pytrace=False)
