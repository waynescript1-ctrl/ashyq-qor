"""pyproject.toml lets others depend on the library: `pip install -e .` gives `ashyq`, `ashyq-audit`, `ashyq-api`.

The fast tests read pyproject.toml and check what it promises: the library needs no third-party package,
every console script points at a callable, every listed package exists. The real install into a fresh
virtual environment needs the network for setuptools, so it runs only with ASHYQ_PACKAGING_VENV=1
(docs/INTEGRATE.md, "Install").
"""

import importlib
import os
import re
import shutil
import subprocess
import sys
import tomllib
import venv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PY = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
THIRD_PARTY = ("fastapi", "starlette", "uvicorn", "pydantic", "qrcode", "PIL", "aiogram", "aiohttp", "multidict",
               "httpx", "yarl")


def test_build_system_and_scripts():
    assert PY["build-system"]["build-backend"] == "setuptools.build_meta"
    scripts = PY["project"]["scripts"]
    assert {"ashyq", "ashyq-audit", "ashyq-api"} <= set(scripts)
    for name, target in scripts.items():
        module, _, attr = target.partition(":")
        assert callable(getattr(importlib.import_module(module), attr)), name


def test_every_listed_package_exists_and_nothing_is_left_out():
    listed = set(PY["tool"]["setuptools"]["packages"])
    for pkg in listed:
        assert (ROOT / pkg / "__init__.py").is_file(), pkg
    assert "core" in listed and "tools" in listed  # the library and the CLI behind `ashyq`


def test_extras_name_the_pinned_requirements():
    pinned = {re.split(r"[=\[]", line)[0].strip().lower()
              for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
              if line.strip() and not line.startswith(("#", "-"))}
    extras = PY["project"]["optional-dependencies"]
    for group in ("server", "bot"):
        for req in extras[group]:
            assert re.split(r"[<>=\[]", req)[0].strip().lower() in pinned, (group, req)
    assert PY["project"]["dependencies"] == []


def test_the_library_and_the_cli_run_without_any_third_party_package():
    """What a wallet or a grant program installs with plain `pip install ashyq-qor` (no extras)."""
    code = f"""
import importlib.abc, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in {THIRD_PARTY!r}:
            raise ImportError('blocked: ' + name)
sys.meta_path.insert(0, Block())
import core.api_public as P
assert P.parse_memo('AQ1|club|OUT|invoice 1').kind == 'spend'
assert P.evaluate([], [], 1) == {{}}
assert 'fund.json' in P.newfund_files(name='Club', preset='club')
from tools.__main__ import main
assert main(['--help']) == 0
assert main(['newfund', '--help']) == 0
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120,
                       env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert r.returncode == 0, r.stderr[-2000:]


@pytest.mark.skipif(os.environ.get("ASHYQ_PACKAGING_VENV") != "1",
                    reason="installs into a fresh venv (needs the network for setuptools): ASHYQ_PACKAGING_VENV=1")
def test_editable_install_in_a_fresh_venv(tmp_path):
    leftovers = [ROOT / d for d in ("build", "ashyq_qor.egg-info") if not (ROOT / d).exists()]
    env_dir = tmp_path / "venv"
    venv.create(env_dir, with_pip=True)
    bindir = env_dir / ("Scripts" if os.name == "nt" else "bin")
    py = bindir / ("python.exe" if os.name == "nt" else "python")
    subprocess.run([str(py), "-m", "pip", "install", "-q", "-e", str(ROOT)], check=True, timeout=600)
    try:
        out = subprocess.run([str(bindir / "ashyq"), "--help"], cwd=tmp_path, capture_output=True, text=True,
                             check=True, timeout=60).stdout
        assert "newfund" in out
        subprocess.run([str(py), "-c", "import core.api_public as P; assert P.API_VERSION.startswith('1.')"],
                       cwd=tmp_path, check=True, timeout=60)
    finally:
        for d in leftovers:  # only what this install made in the checkout
            shutil.rmtree(d, ignore_errors=True)
