"""docs/REGRESSIONS.md stays true: every test it names still exists (and so still runs)."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "REGRESSIONS.md"
ID = re.compile(r"`(tests/[\w/]+\.py::[\w\[\]\-]+)`")


def named_tests() -> list[str]:
    return ID.findall(DOC.read_text(encoding="utf-8"))


def test_every_row_names_a_test():
    rows = [l for l in DOC.read_text(encoding="utf-8").splitlines() if re.match(r"\| (F|RT|CS)-\d+ ", l)]
    assert len(rows) >= 60
    for row in rows:
        assert ID.search(row), f"row without a test: {row[:80]}"
    ids = [r.split("|")[1].strip() for r in rows]
    assert len(ids) == len(set(ids))
    assert "F-28" in ids  # the finality finding of the live run


def test_every_named_test_exists():
    names = named_tests()
    files = sorted({n.split("::")[0] for n in names})
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-o", "addopts=", "-p", "no:cacheprovider", *files],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    collected = {l.strip() for l in out.splitlines() if "::" in l}
    collected |= {c.split("[")[0] for c in collected}  # a parametrised test counts by its name too
    missing = [n for n in names if n not in collected]
    assert not missing, f"docs/REGRESSIONS.md names tests that no longer exist: {missing}"


def test_every_redteam_attack_has_a_row():
    from tools.redteam import ATTACKS

    pinned = set(named_tests())
    for a in ATTACKS:
        assert f"tests/test_redteam.py::test_attack_is_rejected[{a.key}]" in pinned, a.key


def test_requirements_are_exact_pins():
    """F-20: open ranges let a vulnerable release in; every dependency is pinned with ==."""
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith("-r"):
                continue
            assert re.fullmatch(r"[A-Za-z0-9_.\-\[\]]+==[\w.]+", line), f"{name}: not an exact pin: {line}"
