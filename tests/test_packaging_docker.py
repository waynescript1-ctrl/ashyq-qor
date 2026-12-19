"""infra/docker/: the deployable stack (app + optional watch-only zecd + optional bot).

No image is built here (that needs the network and a Docker engine). The Dockerfile's COPY lines are
checked against what the runtime imports, the example env file against secrets, and the compose file
with `docker compose config`, which needs only the Docker CLI (skipped when it is missing).
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "infra" / "docker"
DOCKERFILE = (D / "Dockerfile").read_text(encoding="utf-8")
COMPOSE = (D / "docker-compose.yml").read_text(encoding="utf-8")
SECRETS = ("ZECD_RPC_PASSWORD", "BOT_TOKEN", "OVERPAY_API_KEY")


def _copied() -> set[str]:
    out = set()
    for line in DOCKERFILE.splitlines():
        m = re.match(r"COPY\s+(.+)\s+\S+$", line.strip())
        if m:
            out.update(m[1].split())
    return out


def test_the_image_installs_the_package_with_every_runtime_part():
    copied = _copied()
    assert {"core", "api", "bot", "tools", "web", "pyproject.toml", "README.md", "requirements.txt"} <= copied
    assert not {"tests", "docs", ".", "infra", "data"} & copied
    assert "pip install --no-cache-dir -r requirements.txt" in DOCKERFILE  # the pip-audited pins
    assert "pip install --no-cache-dir --no-deps -e ." in DOCKERFILE
    assert re.search(r"^USER app$", DOCKERFILE, re.M) and '"ashyq-api"' in DOCKERFILE


def test_compose_mounts_no_secret_and_publishes_only_the_page():
    for bad in (".seed", ".key", "wallets", "secrets/"):
        assert bad not in COMPOSE, bad
    # only the app publishes a port, bound to loopback by default; zecd's RPC stays inside the network
    assert re.findall(r"^\s+- \"(.+:8000)\"$", COMPOSE, re.M) == ["${APP_BIND:-127.0.0.1}:${APP_PORT:-8000}:8000"]
    assert COMPOSE.count("ports:") == 1
    assert "profiles: [watch]" in COMPOSE and "profiles: [bot]" in COMPOSE
    assert "image:" not in COMPOSE  # everything is built from pinned bases (tests/test_image_pins.py)


def test_the_env_example_holds_no_secret():
    text = (D / ".env.example").read_text(encoding="utf-8")
    values = dict(re.findall(r"^([A-Z_]+)=(.*)$", text, re.M))
    assert values.get("CHAIN") == "mock"
    for key in SECRETS:
        assert values.get(key, "") == "", f"{key} must stay empty in the example"
    # names in comments are fine; a key itself is a long bech32 string
    assert not re.search(r"\b(?:secret-extended-key|zxviews|uview|uviewtest|usk|xprv)[0-9a-z-]{20,}", text)
    # the filled-in copy is never committed
    r = subprocess.run(["git", "check-ignore", "-q", "infra/docker/.env"], cwd=ROOT, capture_output=True)
    assert r.returncode == 0, "infra/docker/.env must be git-ignored"


@pytest.mark.skipif(shutil.which("docker") is None, reason="no Docker CLI")
def test_compose_config_resolves_with_every_profile():
    r = subprocess.run(["docker", "compose", "-f", str(D / "docker-compose.yml"), "--profile", "watch",
                        "--profile", "bot", "config", "--services"], cwd=ROOT, capture_output=True, text=True,
                       timeout=60)
    # Docker Desktop's WSL stub and some CLIs print their errors to stdout, others to stderr: read both.
    out = f"{r.stdout}\n{r.stderr}"
    if r.returncode and "docker" in out.lower() and "compose" in out.lower() and "unknown" in out.lower():
        pytest.skip("docker compose plugin missing")
    if r.returncode and ("could not be found" in out or "Cannot connect to the Docker daemon" in out):
        pytest.skip("Docker CLI present but not usable here (e.g. a WSL stub without Docker Desktop)")
    assert r.returncode == 0, out
    assert set(r.stdout.split()) == {"app", "zecd-watch", "bot"}
