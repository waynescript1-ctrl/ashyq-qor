"""Every number the README states comes from here: python -m tools numbers [--check | --bench]

A number in a document is written as a mark, ``<!--n:key-->value<!--/n-->``, and only this
tool writes the value. ``docs/numbers.json`` holds each value with where it came from.

    python -m tools numbers            # recount, write docs/numbers.json, rewrite the marks
    python -m tools numbers --bench    # the same, and re-measure the benchmark first (~20 s)
    python -m tools numbers --check    # exit 1 if a mark or a count drifted (tests run this too)

Counted from the repository on every run (cheap, deterministic): the number of tests
(``pytest --collect-only``), the red-team attacks and how many were accepted, the audit's
PASS count on the demo chain, the page weight. Measured (machine-dependent): the benchmark
timings, read from ``docs/bench.json`` (written by ``--bench``), so ``--check`` compares
the README with that file instead of re-measuring.

Adapted from the owner's earlier project tooling (collect / apply / check of README marks).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
NUMBERS = Path("docs") / "numbers.json"
BENCH = Path("docs") / "bench.json"
MARK = re.compile(r"<!--n:([a-z0-9_]+)-->(.*?)<!--/n-->", re.S)
# The tests badge in the README is an image address, where a comment mark cannot live.
BADGE = re.compile(r"(!\[tests: )(\d[\d,]*)( passed\]\(https://img\.shields\.io/badge/tests-)(\d[\d,]*)(%20passed-)")
DOCS = ["README.md", "SECURITY.md", "PRIVACY.md", "bot/README.md", "docs/*.md"]
NODE = re.compile(r"^(\S+?)::")
# tests that need an optional extra and skip without it (README states them as "skipped")
# (the QR decode needs pyzbar; the packaging test is opt-in with ASHYQ_PACKAGING_VENV=1, it needs the network)
OPTIONAL_TESTS = {"tests/unit/test_qr.py::test_png_decodes_back_if_decoder_available",
                  "tests/test_packaging.py::test_editable_install_in_a_fresh_venv"}


# --- counting -------------------------------------------------------------------------


def collect_test_ids(root: Path = ROOT) -> list[str]:
    """Test ids from ``pytest --collect-only -q`` (nothing runs)."""
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-o", "addopts=", "-p", "no:cacheprovider"],
                       cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**os.environ, "PYTHONUTF8": "1"}, timeout=600)
    ids = [ln.strip() for ln in p.stdout.splitlines() if NODE.match(ln.strip())]
    if p.returncode != 0 or not ids:
        raise SystemExit("pytest --collect-only failed:\n" + (p.stdout + p.stderr)[-800:])
    # modules that importorskip("playwright") collect nothing on a plain install: count them from
    # the source, so the number is the same with and without the browser extra
    have = {i.split("::")[0] for i in ids}
    for f in sorted((root / "tests").rglob("test_*.py")):
        rel = f.relative_to(root).as_posix()
        text = f.read_text(encoding="utf-8")
        if rel not in have and 'importorskip("playwright' in text:
            ids += [f"{rel}::{n}" for n in re.findall(r"^def (test_\w+)", text, re.M)]
    return ids


def browser_test_ids(ids: list[str], root: Path = ROOT) -> list[str]:
    """The ids that need Playwright and Chromium: a module that importorskips playwright, a test whose
    decorator names it, or a test that takes a fixture which does (a plain install skips all of them)."""
    import ast

    out = []
    trees: dict[str, ast.Module] = {}
    for i in ids:
        rel, _, name = i.partition("::")
        name = re.split(r"[\[:]", name)[0]
        f = root / rel
        if not f.suffix == ".py" or not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        if "playwright" not in text:
            continue
        tree = trees.setdefault(rel, ast.parse(text))
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        module_skip = any("playwright" in ast.get_source_segment(text, n) for n in tree.body
                          if isinstance(n, ast.Expr))
        fn = funcs.get(name)
        if fn is None:
            continue
        deco = any("playwright" in ast.get_source_segment(text, d) for d in fn.decorator_list)
        fixture = any(a.arg in funcs and "playwright" in ast.get_source_segment(text, funcs[a.arg])
                      for a in fn.args.args)
        if module_skip or deco or fixture:
            out.append(i)
    return out


def _kb(b: int) -> str:
    return f"{b / 1024:.0f}"


def counts(root: Path = ROOT, ids: list[str] | None = None) -> dict[str, tuple[str, str]]:
    """{key: (text, source)} for everything that can be counted without measuring time."""
    from core import audit
    from tools import bench, redteam

    ids = collect_test_ids(root) if ids is None else ids
    optional = sum(1 for i in ids if i in OPTIONAL_TESTS)
    out = {
        "tests_total": (str(len(ids)), "pytest --collect-only -q"),
        "tests_passed": (str(len(ids) - optional), "pytest --collect-only -q, minus tests that need optional extras"),
        "tests_skipped": (str(optional), "tools/project_numbers.py OPTIONAL_TESTS"),
        "tests_browser": (str(len(browser_test_ids(ids, root))), "tools/project_numbers.py browser_test_ids"),
    }
    results = redteam.run_all()
    out["redteam_total"] = (str(len(results)), "python -m tools redteam")
    out["redteam_accepted"] = (str(sum(r["accepted"] for r in results)), "python -m tools redteam")
    from tools import vote_attacks

    va = vote_attacks.run_all()
    src = "python -m tools vote-attacks"
    out["vote_attacks_total"] = (str(sum(r["kind"] == "attack" for r in va)), src)
    out["vote_attacks_caught"] = (str(sum(r["ok"] for r in va if r["kind"] == "attack")), src)
    out["vote_attacks_honest"] = (str(sum(r["ok"] for r in va if r["kind"] == "honest")), src)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        audit.main(["verify", "--mock"])
    m = re.search(r"^(PASS|FAIL): (\d+)/(\d+) checks", buf.getvalue(), re.M)
    if m is None:
        raise SystemExit("python -m core.audit verify --mock printed no summary")
    out["audit_mock"] = (f"{m[1]}: {m[2]}/{m[3]} checks", "python -m core.audit verify --mock")

    p = bench.bench_page()
    src = "python -m tools bench (page weight is deterministic)"
    out["page_files"] = (str(len(p["files"])), src)
    out["page_kb"] = (_kb(p["raw_bytes"]), src)
    out["page_gzip_kb"] = (_kb(p["gzip_bytes"]), src)
    out["page_third_party"] = (str(p["third_party_requests"]), src)
    out["campaign_json_kb"] = (_kb(p["campaign_json_bytes"]), src)

    from tools import findings
    f = findings.counts(findings.load(root))
    src = "docs/findings.json (python -m tools findings --counts)"
    out["findings_total"] = (str(f["total"]), src)
    out["findings_projects"] = (str(f["projects"]), src)
    out["findings_fixed"] = (str(f["fixed"]), src)
    out["findings_prs"] = (str(f["upstream_prs"]), src)
    out["findings_funds"] = (str(f["by_severity"]["funds"]), src)
    out["findings_observed"] = (str(f["by_status"]["observed"]), src)

    recs = sorted((root / "docs" / "runs").glob("txids-????-??-??.json"))
    if recs:
        t = json.loads(recs[-1].read_text(encoding="utf-8"))
        net = t.get("by_network") or {}
        out["txids_onchain"] = (f"{t['found']} of {t['claimed']} found on chain ({net.get('testnet', 0)} testnet, "
                                f"{net.get('mainnet', 0)} mainnet)",
                                f"docs/runs/{recs[-1].name} (python -m tools txids --record)")
    return out


def bench_values(doc: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """Machine-dependent timings from a saved ``python -m tools bench --json`` run."""
    s, t = doc["sync"], doc["tally"]
    src = f"{BENCH.as_posix()} ({doc.get('os') or doc['machine']}, Python {doc['python']})"
    v = {
        "bench_os": doc.get("os") or doc["machine"].split(",")[0],
        "bench_python": ".".join(doc["python"].split(".")[:2]),
        "bench_rows": f"{s['rows']:,}",
        "bench_sync_s": f"{s['first_s']:.2f}",
        "bench_rows_per_s": f"{round(s['rows_per_s'], -3):,.0f}",
        "bench_rescan_s": f"{s['rescan_s']:.2f}",
        "bench_audit_s": f"{s['audit_s']:.2f}",
        "bench_votes": f"{t['votes']:,}",
        "bench_donors": f"{t['donors']:,}",
        "bench_tally_cold_s": f"{t['cold_s']:.1f}",
        "bench_pbkdf2_ms": f"{t['pbkdf2_ms']:.0f}",
        "bench_tally_warm_s": f"{t['warm_s']:.1f}",
        "bench_spam_votes": f"{t['spam_votes']:,}",
        "bench_spam_s": f"{t['spam_s']:.2f}",
    }
    return {k: (x, src) for k, x in v.items()}


# --- files ----------------------------------------------------------------------------


def doc_files(root: Path = ROOT) -> list[Path]:
    out: list[Path] = []
    for pat in DOCS:
        out += sorted(root.glob(pat))
    return [p for p in out if p.is_file()]


def load(root: Path = ROOT) -> dict[str, dict[str, str]]:
    p = root / NUMBERS
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def collect(root: Path = ROOT, *, run_bench: bool = False, ids: list[str] | None = None) -> dict[str, dict[str, str]]:
    data = load(root)
    if run_bench:
        from tools import bench

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            bench.main(["--json"])
        (root / BENCH).write_text(buf.getvalue(), encoding="utf-8")
    vals = counts(root, ids)
    if (root / BENCH).exists():
        vals.update(bench_values(json.loads((root / BENCH).read_text(encoding="utf-8"))))
    for k, (text, src) in vals.items():
        data[k] = {"text": text, "source": src}
    (root / NUMBERS).parent.mkdir(parents=True, exist_ok=True)
    (root / NUMBERS).write_text(json.dumps(dict(sorted(data.items())), ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
    return data


def apply(root: Path = ROOT, data: dict[str, dict[str, str]] | None = None) -> list[str]:
    data = load(root) if data is None else data
    changed = []
    for f in doc_files(root):
        src = f.read_bytes().decode("utf-8")
        new = MARK.sub(lambda m: f"<!--n:{m[1]}-->{data[m[1]]['text'] if m[1] in data else m[2]}<!--/n-->", src)
        if "tests_passed" in data:
            n = data["tests_passed"]["text"].replace(",", "")
            new = BADGE.sub(lambda m: f"{m[1]}{n}{m[3]}{n}{m[5]}", new)
        if new != src:
            f.write_bytes(new.encode("utf-8"))
            changed.append(f.relative_to(root).as_posix())
    return changed


def check_marks(root: Path = ROOT) -> list[str]:
    """Marks in the documents against docs/numbers.json."""
    data, bad = load(root), []
    for f in doc_files(root):
        src = f.read_bytes().decode("utf-8")
        for m in MARK.finditer(src):
            where = f"{f.relative_to(root).as_posix()}:{src.count(chr(10), 0, m.start()) + 1} {m[1]}"
            if m[1] not in data:
                bad.append(f"{where}: no value in {NUMBERS.as_posix()}")
            elif m[2] != data[m[1]]["text"]:
                bad.append(f"{where}: text says {m[2]!r}, {NUMBERS.as_posix()} says {data[m[1]]['text']!r}")
        for m in BADGE.finditer(src):
            want = data.get("tests_passed", {}).get("text", "").replace(",", "")
            if want and (m[2] != want or m[4] != want):
                bad.append(f"{f.relative_to(root).as_posix()}: tests badge says {m[4]}, {NUMBERS.as_posix()} says {want}")
    return bad


def check_counts(root: Path = ROOT, ids: list[str] | None = None) -> list[str]:
    """docs/numbers.json against what the repository counts right now (and docs/bench.json)."""
    data, bad = load(root), []
    vals = counts(root, ids)
    if (root / BENCH).exists():
        vals.update(bench_values(json.loads((root / BENCH).read_text(encoding="utf-8"))))
    for k, (text, _src) in vals.items():
        have = data.get(k, {}).get("text")
        if have != text:
            bad.append(f"{k}: {NUMBERS.as_posix()} says {have!r}, the repository gives {text!r}")
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools numbers", description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="report drift, change nothing")
    ap.add_argument("--bench", action="store_true", help="re-measure the benchmark into docs/bench.json first")
    a = ap.parse_args(argv)
    if a.check:
        bad = check_counts() + check_marks()
        for b in bad:
            print(b)
        print("OK: every number in the documents matches the repository" if not bad
              else f"{len(bad)} drifted; regenerate with: python -m tools numbers")
        return 1 if bad else 0
    data = collect(run_bench=a.bench)
    changed = apply(data=data)
    print(f"{NUMBERS.as_posix()}: {len(data)} numbers; rewritten: {', '.join(changed) or 'nothing'}")
    return 0
