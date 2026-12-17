"""The whole pipeline, one verdict: python -m tools pipeline [--venv] [--skip-<stage> ...]

What a stranger runs after cloning. Each stage runs as its own process (the same command you
would type), its output is saved to ``docs/pipeline/logs/<stage>.txt``, and the result is
written to ``docs/pipeline/REPORT.md`` and ``docs/pipeline/REPORT.html`` (one file, no
external assets): PASS / FAIL / SKIP per stage, how long it took, its key numbers and links to
its artifacts. Exit code 1 when any stage FAILs; a SKIP never fails the run and always says why.

Stages, in order:

  venv           fresh virtual environment from requirements-dev.txt (only with --venv)
  doctor         is this machine ready
  tests          full pytest, with line coverage when pytest-cov is installed
  redteam        adversarial chain rows: "0 of N attacks accepted"
  audit-demo     independent audit of the demo chain against the app
  audit-testnet  the same against your own watch-only zecd (read-only), when one answers
  bench          sync, audit and tally speed, page weight (--full-bench for README sizes)
  i18n           kk / ru / en completeness
  a11y           contrast, labels, alt text, skip link, zoom
  secrets        secret scan of the working tree and of every commit in the git history
  pip-audit      known vulnerabilities in the pinned dependencies (needs pip-audit and network)
  screenshots    key pages at 1440 and 390 px in headless Chromium (needs Playwright)
  numbers        every number in the README still matches the repository
  docs           every command, path, link and anchor in the docs exists
  promises       no overclaims ("fully anonymous", "guaranteed", ...) in docs, page and bot texts

    python -m tools pipeline                       # everything that can run here
    python -m tools pipeline --skip-bench --skip-screenshots
    python -m tools pipeline --only tests,redteam  # just these
    make pipeline ARGS="--venv"
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
OUT = Path("docs") / "pipeline"
STATUSES = ("PASS", "FAIL", "SKIP")


class Skip(Exception):
    """Raised by a stage that cannot run here; the message is the reason shown in the report."""


@dataclass
class Result:
    status: str  # PASS | FAIL | SKIP
    summary: str = ""
    numbers: dict[str, str] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)  # paths relative to the report directory
    duration_s: float = 0.0


@dataclass
class Stage:
    key: str
    title: str
    run: Callable[["Ctx"], Result]
    optional: bool = False  # SKIP unless asked for (the venv stage)
    why_off: str = ""  # reason shown when an optional stage is not asked for


@dataclass
class Ctx:
    root: Path = ROOT
    out: Path = ROOT / OUT
    python: str = sys.executable
    full_bench: bool = False
    testnet_api: str | None = None
    timeout: int = 1800
    env: dict[str, str] = field(default_factory=dict)

    @property
    def logs(self) -> Path:
        return self.out / "logs"

    def sh(self, key: str, args: list[str], *, timeout: int | None = None) -> tuple[int, str]:
        """Run a command from the repository root, save its output as logs/<key>.txt."""
        self.logs.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **self.env}
        try:
            p = subprocess.run(args, cwd=self.root, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env, timeout=timeout or self.timeout)
            code, text = p.returncode, p.stdout + (("\n" + p.stderr) if p.stderr.strip() else "")
        except subprocess.TimeoutExpired as e:
            code, text = 124, f"{e.stdout or ''}\nTIMEOUT after {e.timeout} s"
        except OSError as e:
            code, text = 127, f"cannot run {args[0]}: {e}"
        cmd = " ".join(_short(a, self.root) for a in args)
        (self.logs / f"{key}.txt").write_text(f"$ {cmd}\n(exit {code})\n\n{text}", encoding="utf-8")
        return code, text

    def py(self, key: str, *args: str, timeout: int | None = None) -> tuple[int, str]:
        return self.sh(key, [self.python, *args], timeout=timeout)

    def log(self, key: str) -> str:
        return f"logs/{key}.txt"


def _short(a: str, root: Path) -> str:
    if a == sys.executable or a.endswith(("python", "python.exe", "python3")):
        return "python"
    return a.replace(str(root) + os.sep, "")


def _last(rx: str, text: str) -> re.Match[str] | None:
    m = None
    for m in re.finditer(rx, text, re.M):
        pass
    return m


def _verdict(code: int) -> str:
    return "PASS" if code == 0 else "FAIL"


# --- stages ------------------------------------------------------------------------------


def st_venv(c: Ctx) -> Result:
    venv = c.root / ".venv-pipeline"
    if venv.exists():
        shutil.rmtree(venv)
    code, text = c.sh("venv", [sys.executable, "-m", "venv", str(venv)])
    if code:
        return Result("FAIL", "python -m venv failed", artifacts=[c.log("venv")])
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    code, text2 = c.sh("venv", [str(py), "-m", "pip", "install", "-q", "-r", "requirements-dev.txt", "pytest-cov"],
                       timeout=1200)
    if code:
        return Result("FAIL", "pip install -r requirements-dev.txt failed", artifacts=[c.log("venv")])
    c.python = str(py)  # every later stage runs in the fresh environment
    return Result("PASS", "fresh .venv-pipeline from requirements-dev.txt; later stages use it",
                  {"python": platform.python_version()}, [c.log("venv")])


def st_doctor(c: Ctx) -> Result:
    code, text = c.py("doctor", "-m", "tools", "doctor", "--json")
    try:
        checks = json.loads(text[text.index("["):text.rindex("]") + 1])
    except ValueError:
        return Result("FAIL", "doctor printed no result", artifacts=[c.log("doctor")])
    n = {s: sum(1 for x in checks if x["status"] == s) for s in ("PASS", "WARN", "FAIL")}
    fails = [x["name"] for x in checks if x["status"] == "FAIL"]
    return Result(_verdict(code), f"{n['PASS']} pass, {n['WARN']} warn, {n['FAIL']} fail"
                  + (f" ({', '.join(fails)})" if fails else ""),
                  {"checks": str(len(checks)), "warnings": str(n["WARN"])}, [c.log("doctor")])


def _has(c: Ctx, module: str) -> bool:
    return subprocess.run([c.python, "-c", f"import {module}"], capture_output=True).returncode == 0


def st_tests(c: Ctx) -> Result:
    args = ["-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", "-o", "addopts="]
    cov = _has(c, "pytest_cov")
    if cov:
        args += ["--cov=core", "--cov=api", "--cov=bot", "--cov=tools", "--cov-report=term"]
    code, text = c.py("tests", *args)
    m = _last(r"^=*\s*(.*\b(?:passed|failed|error)\b.*?) in ([\d.]+)s", text)
    counts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|errors?)", m[1])} if m else {}
    nums = {k: str(v) for k, v in counts.items()}
    summary = m[1].strip(" =") if m else "pytest printed no summary"
    t = _last(r"^TOTAL\s+\d+\s+\d+\s+(\d+%)", text)
    if t:
        nums["coverage"] = t[1]
        summary += f"; line coverage {t[1]} (core, api, bot, tools)"
    elif not cov:
        summary += "; coverage not measured (pip install pytest-cov)"
    return Result(_verdict(code), summary, nums, [c.log("tests")])


def st_redteam(c: Ctx) -> Result:
    code, text = c.py("redteam", "-m", "tools", "redteam", "--json")
    try:
        doc = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        return Result("FAIL", "red team printed no result", artifacts=[c.log("redteam")])
    acc, n = doc["accepted"], doc["attacks"]
    return Result("PASS" if code == 0 and acc == 0 else "FAIL", f"{acc} of {n} attacks accepted",
                  {"attacks": str(n), "accepted": str(acc)}, [c.log("redteam")])


def _audit_result(c: Ctx, key: str, code: int, text: str, what: str) -> Result:
    m = _last(r"^(PASS|FAIL): (\d+)/(\d+) checks", text)
    if m is None:
        return Result("FAIL", f"{what}: no summary ({text.strip().splitlines()[-1][:120] if text.strip() else 'no output'})",
                      artifacts=[c.log(key)])
    return Result("PASS" if code == 0 and m[1] == "PASS" else "FAIL", f"{what}: {m[1]} {m[2]}/{m[3]} checks",
                  {"checks": m[3], "passed": m[2]}, [c.log(key)])


def st_audit_demo(c: Ctx) -> Result:
    code, text = c.py("audit-demo", "-m", "core.audit", "verify", "--mock")
    return _audit_result(c, "audit-demo", code, text, "demo chain vs the app")


def zecd_reachable(root: Path = ROOT) -> str | None:
    """None if a watch-only zecd answers (ZECD_URL / ZECD_RPC_PASSWORD or infra/.env), else why not."""
    try:
        from core.chain_zecd import ZecdChain

        ch = ZecdChain.from_env(root / "infra" / ".env")
        ch.tip_height()
    except Exception as e:  # not configured, refused, timeout
        return f"no watch-only zecd answers ({type(e).__name__}: {str(e)[:90]}); set ZECD_URL and ZECD_RPC_PASSWORD"
    return None


def st_audit_testnet(c: Ctx) -> Result:
    why = zecd_reachable(c.root)
    if why:
        raise Skip(why)
    args = ["-m", "core.audit", "verify", "--zecd"] + (["--api", c.testnet_api] if c.testnet_api else [])
    code, text = c.py("audit-testnet", *args)
    return _audit_result(c, "audit-testnet", code, text,
                         "your zecd vs " + (c.testnet_api if c.testnet_api else "the chain only (no --testnet-api)"))


def st_bench(c: Ctx) -> Result:
    code, text = c.py("bench", "-m", "tools", "bench", "--json", *([] if c.full_bench else ["--quick"]))
    try:
        r = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        return Result("FAIL", "bench printed no result", artifacts=[c.log("bench")])
    s, t, p = r["sync"], r["tally"], r["page"]
    nums = {"rows": f"{s['rows']:,}", "sync_s": f"{s['first_s']:.2f}", "rows_per_s": f"{s['rows_per_s']:,.0f}",
            "audit_s": f"{s['audit_s']:.2f}", "votes": f"{t['votes']:,}", "tally_cold_s": f"{t['cold_s']:.2f}",
            "tally_warm_s": f"{t['warm_s']:.2f}", "page_kb": f"{p['raw_bytes'] / 1024:.0f}",
            "third_party": str(p["third_party_requests"])}
    size = "full" if c.full_bench else "quick sizes; --full-bench for the README sizes"
    return Result(_verdict(code), f"{nums['rows']} rows synced in {nums['sync_s']} s, {nums['votes']} votes tallied "
                  f"in {nums['tally_cold_s']} s cold ({size})", nums, [c.log("bench")])


def _checks_result(c: Ctx, key: str, code: int, text: str) -> Result:
    m = _last(r"^(PASS|FAIL): (\d+) passed, (\d+) warnings, (\d+) failed", text)
    fails = re.findall(r"^\s+FAIL\s+(.+?)\s{2,}", text, re.M)
    if m is None:
        return Result("FAIL", "no summary", artifacts=[c.log(key)])
    return Result(_verdict(code), f"{m[2]} passed, {m[3]} warnings, {m[4]} failed" + (f" ({'; '.join(fails[:3])})" if fails else ""),
                  {"passed": m[2], "failed": m[4]}, [c.log(key)])


def st_i18n(c: Ctx) -> Result:
    code, text = c.py("i18n", "-m", "tools", "i18n")
    return _checks_result(c, "i18n", code, text)


def st_a11y(c: Ctx) -> Result:
    code, text = c.py("a11y", "-m", "tools", "a11y")
    return _checks_result(c, "a11y", code, text)


def st_secrets(c: Ctx) -> Result:
    code, text = c.py("secrets", "-m", "tools", "secrets", "--history")
    r = _checks_result(c, "secrets", code, text)
    m = re.search(r"in (\d+) commits", text)
    if m:
        r.numbers["commits"] = m[1]
        r.summary += f"; working tree and {m[1]} commits"
    gl = shutil.which("gitleaks")
    if gl:
        gcode, _ = c.sh("gitleaks", [gl, "git", str(c.root), "--no-banner", "--redact"], timeout=600)
        r.artifacts.append(c.log("gitleaks"))
        r.summary += "; gitleaks " + ("clean" if gcode == 0 else "found leaks")
        if gcode:
            r.status = "FAIL"
    else:
        r.summary += "; gitleaks not on PATH (CI runs it)"
    return r


def st_pip_audit(c: Ctx) -> Result:
    if _has(c, "pip_audit"):
        cmd = [c.python, "-m", "pip_audit"]
    elif shutil.which("pip-audit"):
        cmd = [shutil.which("pip-audit") or "pip-audit"]
    else:
        raise Skip("pip-audit is not installed (pip install pip-audit)")
    code, text = c.sh("pip-audit", cmd + ["-r", "requirements-dev.txt", "--strict", "--progress-spinner", "off"], timeout=900)
    if code and re.search(r"ConnectionError|Max retries|NameResolution|getaddrinfo|timed out", text):
        raise Skip("pip-audit could not reach the vulnerability database (offline?)")
    if code == 0:
        return Result("PASS", "no known vulnerabilities in requirements-dev.txt", {"vulnerabilities": "0"},
                      [c.log("pip-audit")])
    m = re.search(r"Found (\d+) known vulnerabilit", text)
    return Result("FAIL", f"{m[1]} known vulnerabilities" if m else "pip-audit failed", {"vulnerabilities": m[1] if m else "?"},
                  [c.log("pip-audit")])


def st_screenshots(c: Ctx) -> Result:
    # render into a scratch folder and replace the old screenshots only on success, so a machine
    # without Playwright (SKIP) or a failed run never deletes the committed ones
    shots, fresh = c.out / "shots", c.out / "shots.new"
    shutil.rmtree(fresh, ignore_errors=True)
    code, text = c.py("screenshots", "-m", "tools", "shots", "--out", str(fresh))
    if code == 0:
        for old in shots.glob("*.png"):
            old.unlink()
        shots.mkdir(parents=True, exist_ok=True)
        for new in fresh.glob("*.png"):
            new.replace(shots / new.name)
    shutil.rmtree(fresh, ignore_errors=True)
    if code == 3:
        raise Skip(text.strip().removeprefix("SKIP: ").splitlines()[0])
    files = sorted(shots.glob("*.png")) if code == 0 else []
    return Result(_verdict(code), f"{len(files)} screenshots (1440 and 390 px)" if code == 0 else "screenshots failed",
                  {"files": str(len(files))}, [c.log("screenshots")] + [f"shots/{f.name}" for f in files])


def st_numbers(c: Ctx) -> Result:
    code, text = c.py("numbers", "-m", "tools", "numbers", "--check")
    drift = [ln for ln in text.splitlines() if ": " in ln and ("says" in ln or "no value" in ln)]
    return Result(_verdict(code), "every README number matches the repository" if code == 0
                  else f"{len(drift)} drifted (python -m tools numbers regenerates them)",
                  {"drifted": str(len(drift))}, [c.log("numbers")])


def _lint_result(c: Ctx, key: str, code: int, text: str) -> Result:
    m = _last(r"^(PASS|FAIL): (.+)$", text)
    n = _last(r"^FAIL: (\d+) problem", text)
    return Result(_verdict(code), m[2] if m else "no summary", {"problems": n[1] if n else "0"}, [c.log(key)])


def st_docs(c: Ctx) -> Result:
    return _lint_result(c, "docs", *c.py("docs", "-m", "tools", "docs"))


def st_promises(c: Ctx) -> Result:
    return _lint_result(c, "promises", *c.py("promises", "-m", "tools", "promises"))


STAGES: list[Stage] = [
    Stage("venv", "Fresh virtual environment", st_venv, optional=True,
          why_off="uses the current interpreter; --venv builds a fresh .venv-pipeline first"),
    Stage("doctor", "Doctor", st_doctor),
    Stage("tests", "Tests and coverage", st_tests),
    Stage("redteam", "Red team", st_redteam),
    Stage("audit-demo", "Independent audit, demo chain", st_audit_demo),
    Stage("audit-testnet", "Independent audit, testnet (read-only)", st_audit_testnet),
    Stage("bench", "Benchmark", st_bench),
    Stage("i18n", "kk / ru / en", st_i18n),
    Stage("a11y", "Accessibility", st_a11y),
    Stage("secrets", "Secret scan, tree and history", st_secrets),
    Stage("pip-audit", "Dependency vulnerabilities", st_pip_audit),
    Stage("screenshots", "Screenshots 1440 / 390", st_screenshots),
    Stage("numbers", "README numbers", st_numbers),
    Stage("docs", "Docs tell the truth", st_docs),
    Stage("promises", "No overclaims", st_promises),
]


# --- runner --------------------------------------------------------------------------------


@dataclass
class Run:
    results: list[tuple[Stage, Result]]
    started: str
    duration_s: float

    @property
    def failed(self) -> list[str]:
        return [s.key for s, r in self.results if r.status == "FAIL"]

    @property
    def verdict(self) -> str:
        return "FAIL" if self.failed else "PASS"


def run_stages(stages: list[Stage], ctx: Ctx, *, skip: dict[str, str] | None = None, enable: set[str] | None = None,
               fail_fast: bool = False, echo: Callable[[str], None] | None = print,
               clock: Callable[[], float] = time.perf_counter) -> Run:
    """Run the stages in the given order. ``skip``: key -> reason. A stage that raises Skip is SKIP
    with its message; any other exception is FAIL with the error. After a FAIL with ``fail_fast``
    the remaining stages are SKIP ("not run: <stage> failed")."""
    skip, enable = skip or {}, enable or set()
    out: list[tuple[Stage, Result]] = []
    started = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    t_all = clock()
    stop: str | None = None
    for st in stages:
        t0 = clock()
        if stop:
            r = Result("SKIP", f"not run: {stop} failed and --fail-fast is set")
        elif st.key in skip:
            r = Result("SKIP", skip[st.key])
        elif st.optional and st.key not in enable:
            r = Result("SKIP", st.why_off or "optional stage, not requested")
        else:
            if echo:
                echo(f"[{st.key}] {st.title} ...")
            try:
                r = st.run(ctx)
            except Skip as e:
                r = Result("SKIP", str(e) or "skipped")
            except Exception as e:  # a broken stage is a failed stage, never a crashed pipeline
                r = Result("FAIL", f"{type(e).__name__}: {e}"[:300])
            if r.status not in STATUSES:
                r = Result("FAIL", f"stage returned unknown status {r.status!r}")
        r.duration_s = clock() - t0
        out.append((st, r))
        if echo:
            echo(f"  {r.status:<4} {r.duration_s:6.1f} s  {st.key}: {r.summary}")
        if r.status == "FAIL" and fail_fast and not stop:
            stop = st.key
    return Run(out, started, clock() - t_all)


# --- report --------------------------------------------------------------------------------


def _env_line() -> str:
    return f"{platform.system()} {platform.release()}, Python {platform.python_version()}"


def _git_rev(root: Path) -> str:
    try:
        p = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                               capture_output=True, text=True, timeout=10).stdout.strip()
        return p.stdout.strip() + (" (with local changes)" if dirty else "") if p.returncode == 0 else "?"
    except OSError:
        return "?"


def render_md(run: Run, root: Path = ROOT, argv: list[str] | None = None) -> str:
    n = {s: sum(1 for _, r in run.results if r.status == s) for s in STATUSES}
    lines = [
        "# Pipeline report",
        "",
        f"**{run.verdict}**: {n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped in {run.duration_s:.0f} s.",
        "",
        f"- Command: `python -m tools pipeline{(' ' + ' '.join(argv)) if argv else ''}`",
        f"- Started: {run.started} (UTC), commit {_git_rev(root)}",
        f"- Machine: {_env_line()}",
        "- HTML version: [REPORT.html](REPORT.html)",
        "",
        "| # | Stage | Result | Time | Key numbers | Artifacts |",
        "|---|---|---|---|---|---|",
    ]
    for i, (st, r) in enumerate(run.results, 1):
        nums = ", ".join(f"{k} {v}" for k, v in r.numbers.items())
        # logs/ is git-ignored (local paths), so it is named, not linked: a link would be dead in the repository
        arts = " ".join(f"`{a}`" if a.startswith("logs/") else f"[{Path(a).name}]({a})" for a in r.artifacts[:4]) + (f" +{len(r.artifacts) - 4}" if len(r.artifacts) > 4 else "")
        what = r.summary.replace("|", "\\|")
        lines.append(f"| {i} | {st.title} (`{st.key}`) | **{r.status}** | {r.duration_s:.1f} s | {what}"
                     f"{'; ' + nums if nums and r.status != 'SKIP' else ''} | {arts} |")
    shots = [a for _, r in run.results for a in r.artifacts if a.endswith(".png")]
    if shots:
        lines += ["", "## Screenshots", ""] + [f"- [{Path(a).name}]({a})" for a in shots]
    lines += ["", "Each stage's full output is in `logs/` on the machine that ran it (not committed; CI uploads it with the report). SKIP never fails the run; every SKIP says why.", ""]
    return "\n".join(lines)


def _thumb(path: Path, width: int = 360) -> str | None:
    """A small JPEG data URI so the HTML report shows the screenshots without loading anything."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            h = min(round(im.height * width / im.width), width * 3)
            im = im.resize((width, round(im.height * width / im.width))).crop((0, 0, width, h))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=72, optimize=True)
    except OSError:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


CSS = """
body{font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;color:#1d1b16;background:#f7f4ec}
main{max-width:1180px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:26px;margin:0 0 6px}.meta{color:#5b574c;margin:0 0 18px}
.verdict{display:inline-block;font-weight:700;padding:4px 12px;border-radius:4px;margin-right:8px}
.PASS{background:#d9ecd9;color:#14451c}.FAIL{background:#f6d5d0;color:#7a1408}.SKIP{background:#ebe7da;color:#4a4639}
table{border-collapse:collapse;width:100%;background:#fff}th,td{border:1px solid #d8d2c2;padding:7px 9px;text-align:left;vertical-align:top}
th{background:#efe9da;font-weight:600}td.st span{font-weight:700;padding:2px 7px;border-radius:3px}
td.t{white-space:nowrap;text-align:right}code{font:13px ui-monospace,Consolas,monospace}
.nums{color:#5b574c;font-size:13px}a{color:#0b5a7a}
.shots{display:flex;flex-wrap:wrap;gap:14px;margin-top:10px}.shots figure{margin:0;background:#fff;border:1px solid #d8d2c2;padding:6px}
.shots img{display:block;width:180px;height:auto}.shots figcaption{font-size:12px;color:#5b574c}
"""


def render_html(run: Run, out_dir: Path, root: Path = ROOT, argv: list[str] | None = None) -> str:
    e = html.escape
    n = {s: sum(1 for _, r in run.results if r.status == s) for s in STATUSES}
    rows = []
    for i, (st, r) in enumerate(run.results, 1):
        nums = "" if r.status == "SKIP" else ", ".join(f"{e(k)} <b>{e(v)}</b>" for k, v in r.numbers.items())
        arts = " ".join(f"<code>{e(a)}</code>" if a.startswith("logs/") else f'<a href="{e(a)}">{e(Path(a).name)}</a>'
                        for a in r.artifacts if not a.endswith(".png"))
        npng = sum(1 for a in r.artifacts if a.endswith(".png"))
        if npng:
            arts += f' <a href="#shots">{npng} screenshots</a>'
        rows.append(f"<tr><td>{i}</td><td>{e(st.title)}<br><code>{e(st.key)}</code></td>"
                    f'<td class="st"><span class="{r.status}">{r.status}</span></td><td class="t">{r.duration_s:.1f} s</td>'
                    f'<td>{e(r.summary)}{f"<div class=nums>{nums}</div>" if nums else ""}</td><td>{arts}</td></tr>')
    figs = []
    for _, r in run.results:
        for a in r.artifacts:
            if a.endswith(".png"):
                src = _thumb(out_dir / a)
                img = f'<img src="{src}" alt="{e(Path(a).stem)}">' if src else ""
                figs.append(f'<figure><a href="{e(a)}">{img}</a><figcaption>{e(Path(a).name)}</figcaption></figure>')
    shots = f'<h2 id="shots">Screenshots</h2><div class="shots">{"".join(figs)}</div>' if figs else ""
    cmd = "python -m tools pipeline" + ((" " + " ".join(argv)) if argv else "")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pipeline report: {run.verdict}</title><style>{CSS}</style></head>
<body><main>
<h1>Pipeline report</h1>
<p class="meta"><span class="verdict {run.verdict}">{run.verdict}</span>{n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped in {run.duration_s:.0f} s
 &middot; <code>{e(cmd)}</code><br>Started {e(run.started)} (UTC) &middot; commit {e(_git_rev(root))} &middot; {e(_env_line())}</p>
<table><thead><tr><th>#</th><th>Stage</th><th>Result</th><th>Time</th><th>What it found</th><th>Artifacts</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
{shots}
<p class="meta">Full output of each stage: <code>logs/</code> on the machine that ran it (not committed; CI uploads it). SKIP never fails the run; every SKIP says why.</p>
</main></body></html>
"""


def write_report(run: Run, out_dir: Path, root: Path = ROOT, argv: list[str] | None = None) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md, h = out_dir / "REPORT.md", out_dir / "REPORT.html"
    md.write_text(render_md(run, root, argv), encoding="utf-8")
    h.write_text(render_html(run, out_dir, root, argv), encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps({
        "verdict": run.verdict, "started": run.started, "duration_s": round(run.duration_s, 1),
        "stages": [{"key": s.key, "title": s.title, "status": r.status, "summary": r.summary,
                    "duration_s": round(r.duration_s, 1), "numbers": r.numbers, "artifacts": r.artifacts}
                   for s, r in run.results]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return md, h


# --- CLI -----------------------------------------------------------------------------------


def parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="python -m tools pipeline", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="\n".join(__doc__.split("\n\n")[2:4]))
    ap.add_argument("--venv", action="store_true", help="build a fresh .venv-pipeline and run every stage in it")
    ap.add_argument("--only", help="comma-separated stage keys to run; the rest are SKIP")
    ap.add_argument("--full-bench", action="store_true", help="benchmark at the README sizes (~20 s)")
    ap.add_argument("--testnet-api", help="with a reachable zecd: also compare with this running app")
    ap.add_argument("--fail-fast", action="store_true", help="stop after the first FAIL (the rest are SKIP)")
    ap.add_argument("--out", default=str(ROOT / OUT), help="report directory (default docs/pipeline)")
    for st in STAGES:
        if not st.optional:
            ap.add_argument(f"--skip-{st.key}", action="store_true", help=f"skip: {st.title}")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    a = parse(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    keys = {s.key for s in STAGES}
    skip: dict[str, str] = {}
    for st in STAGES:
        if not st.optional and getattr(a, "skip_" + st.key.replace("-", "_")):
            skip[st.key] = f"skipped with --skip-{st.key}"
    if a.only:
        only = {k.strip() for k in a.only.split(",") if k.strip()}
        bad = only - keys
        if bad:
            print(f"unknown stage(s): {', '.join(sorted(bad))}; stages: {', '.join(s.key for s in STAGES)}", file=sys.stderr)
            return 2
        for k in keys - only:
            skip.setdefault(k, "not selected with --only")
    out = Path(a.out)
    if out.joinpath("logs").is_dir():
        shutil.rmtree(out / "logs")  # no stale logs from an earlier run next to this report
    ctx = Ctx(out=out, full_bench=a.full_bench, testnet_api=a.testnet_api)
    run = run_stages(STAGES, ctx, skip=skip, enable={"venv"} if a.venv else set(), fail_fast=a.fail_fast)
    md, h = write_report(run, out, argv=argv)
    n = {s: sum(1 for _, r in run.results if r.status == s) for s in STATUSES}
    print(f"\n{run.verdict}: {n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped in {run.duration_s:.0f} s"
          + (f" (failed: {', '.join(run.failed)})" if run.failed else ""))
    print(f"report: {md.relative_to(ROOT).as_posix() if md.is_relative_to(ROOT) else md}, "
          f"{h.relative_to(ROOT).as_posix() if h.is_relative_to(ROOT) else h}")
    return 1 if run.failed else 0
