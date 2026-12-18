"""The app image holds every package and data file the API and the bot use at run time.

A Docker build is not run here (it needs the network); instead the Dockerfile's COPY lines are
checked against what api/, bot/ and core/ import and read.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = {p.name for p in ROOT.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
RUNTIME = ("api", "bot", "core")


def _copied() -> set[str]:
    out = set()
    for line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines():
        m = re.match(r"COPY\s+(.+)\s+\S+$", line.strip())
        if m:
            out.update(m[1].split())
    return out


def _imported_local_packages() -> dict[str, str]:
    found = {}
    for pkg in RUNTIME:
        for f in sorted((ROOT / pkg).rglob("*.py")):
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                for n in names:
                    top = n.split(".")[0]
                    if top in LOCAL and top not in found:
                        found[top] = f.relative_to(ROOT).as_posix()
    return found


def test_every_imported_local_package_is_in_the_image():
    copied = _copied()
    missing = {pkg: where for pkg, where in _imported_local_packages().items() if pkg not in copied}
    assert not missing, f"imported at run time but not copied into the image: {missing}"


def test_the_ask_helper_data_is_in_the_image():
    from core import ask

    copied = _copied()
    for f in (ask.QA_FILE, ask.REFUSE_FILE):
        assert f.relative_to(ROOT).as_posix() in copied, f"{f.name} is read by core/ask.py but not copied"


def test_tests_and_secrets_stay_out_of_the_image():
    copied = _copied()
    assert not {"tests", "docs", ".", "infra", "data"} & copied
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert {".env", "**/secrets", "**/wallets", "tests"} <= set(ignore)
