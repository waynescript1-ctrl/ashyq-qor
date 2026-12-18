"""The in-browser verifier (web/verify.js) and core.auditpack.verify_pack agree on shared vectors."""

import io
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import auditpack as P  # noqa: E402
from core.audit import sha256_hex  # noqa: E402
from tools import export as X  # noqa: E402

VECTORS = json.loads((ROOT / "tests" / "verify_vectors.json").read_text(encoding="utf-8"))
SAMPLE = json.loads((ROOT / "web" / "sample-pack.json").read_text(encoding="utf-8"))
SLUG = "baspana-almaty"


def case_zip(mutate):
    files = {n: t.encode("utf-8") for n, t in SAMPLE["files"].items()}
    if mutate:
        files[mutate["file"]] = files[mutate["file"]].decode().replace(mutate["from"], mutate["to"], 1).encode()
        if mutate.get("rehash"):
            m = json.loads(files["manifest.json"])
            m["files"][mutate["file"]]["sha256"] = sha256_hex(files[mutate["file"]])
            files["manifest.json"] = json.dumps(m).encode()
    return P.to_zip(files)


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda c: c["name"])
def test_python_matches_vectors(case):
    got = P.verify_pack(case_zip(case.get("mutate")))
    want = case["expect"]["lines"]
    assert [[s, n] for s, n, _ in got] == [[w[0], w[1]] for w in want]
    for (s, _, d), w in zip(got, want):
        if s == "PASS" and w[2] is not None:
            assert d == w[2]
    assert (not any(s == "FAIL" for s, _, _ in got)) == case["expect"]["ok"]


def test_sample_is_the_exporters_json_and_good():
    assert SAMPLE["format"] == P.PACK_FORMAT and len(json.dumps(SAMPLE)) < 20000
    assert not any(s == "FAIL" for s, _, _ in P.verify_pack(case_zip(None)))


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_js_matches_vectors_json_and_zip(tmp_path):
    z = tmp_path / "p.zip"
    assert X.main([SLUG, "--mock", "--out", str(z)]) == 0
    r = subprocess.run(["node", str(ROOT / "tests" / "verify_check.js"), str(z)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "ok zip" in r.stdout
