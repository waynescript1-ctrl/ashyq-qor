"""python -m tools pipeline: stage order, failure propagation, skip reasons, the report files."""

import re
from pathlib import Path

import pytest

from tools import pipeline
from tools.pipeline import Ctx, Result, Skip, Stage, render_html, render_md, run_stages, write_report


def _stage(key, status="PASS", calls=None, **kw):
    def run(ctx):
        if calls is not None:
            calls.append(key)
        if status == "RAISE":
            raise RuntimeError("boom")
        if status == "SKIPRAISE":
            raise Skip("no zecd here")
        return Result(status, f"{key} done", {"n": "1"}, [f"logs/{key}.txt"])

    return Stage(key, key.title(), run, **kw)


def _ticks():
    t = iter(range(0, 1000))
    return lambda: float(next(t))


def test_stages_run_in_declared_order(tmp_path):
    calls = []
    stages = [_stage(k, calls=calls) for k in ("doctor", "tests", "redteam", "numbers")]
    run = run_stages(stages, Ctx(out=tmp_path), echo=None)
    assert calls == ["doctor", "tests", "redteam", "numbers"]
    assert [s.key for s, _ in run.results] == calls
    assert run.verdict == "PASS" and run.failed == []


def test_real_pipeline_order_is_the_documented_one():
    keys = [s.key for s in pipeline.STAGES]
    assert keys == ["venv", "doctor", "tests", "redteam", "audit-demo", "audit-testnet", "bench", "i18n", "a11y",
                    "secrets", "pip-audit", "screenshots", "numbers", "docs", "promises"]
    doc = pipeline.__doc__
    assert [k for k in keys if re.search(rf"^  {re.escape(k)}\s", doc, re.M)] == keys


def test_a_failure_fails_the_run_but_later_stages_still_run(tmp_path):
    calls = []
    stages = [_stage("a", calls=calls), _stage("b", "FAIL", calls), _stage("c", calls=calls)]
    run = run_stages(stages, Ctx(out=tmp_path), echo=None)
    assert calls == ["a", "b", "c"]
    assert run.verdict == "FAIL" and run.failed == ["b"]


def test_an_exception_is_a_fail_not_a_crash(tmp_path):
    run = run_stages([_stage("a", "RAISE"), _stage("b")], Ctx(out=tmp_path), echo=None)
    (_, ra), (_, rb) = run.results
    assert ra.status == "FAIL" and "RuntimeError: boom" in ra.summary
    assert rb.status == "PASS"


def test_fail_fast_skips_the_rest_and_says_why(tmp_path):
    calls = []
    stages = [_stage("a", "FAIL", calls), _stage("b", calls=calls)]
    run = run_stages(stages, Ctx(out=tmp_path), fail_fast=True, echo=None)
    assert calls == ["a"]
    assert run.results[1][1].status == "SKIP" and "a failed" in run.results[1][1].summary


def test_every_skip_states_its_reason_and_never_fails(tmp_path):
    stages = [_stage("flagged"), _stage("self", "SKIPRAISE"),
              _stage("venv", optional=True, why_off="uses the current interpreter"), _stage("ok")]
    run = run_stages(stages, Ctx(out=tmp_path), skip={"flagged": "skipped with --skip-flagged"}, echo=None)
    got = {s.key: (r.status, r.summary) for s, r in run.results}
    assert got["flagged"] == ("SKIP", "skipped with --skip-flagged")
    assert got["self"] == ("SKIP", "no zecd here")
    assert got["venv"] == ("SKIP", "uses the current interpreter")
    assert run.verdict == "PASS"
    assert all(r.summary for _, r in run.results if r.status == "SKIP")


def test_optional_stage_runs_when_enabled(tmp_path):
    calls = []
    run_stages([_stage("venv", calls=calls, optional=True)], Ctx(out=tmp_path), enable={"venv"}, echo=None)
    assert calls == ["venv"]


def test_unknown_status_is_a_fail(tmp_path):
    st = Stage("x", "X", lambda c: Result("MAYBE"))
    assert run_stages([st], Ctx(out=tmp_path), echo=None).results[0][1].status == "FAIL"


def test_durations_are_measured_per_stage(tmp_path):
    run = run_stages([_stage("a"), _stage("b")], Ctx(out=tmp_path), echo=None, clock=_ticks())
    assert [r.duration_s for _, r in run.results] == [1.0, 1.0]


def test_report_files_have_every_stage_and_no_external_assets(tmp_path):
    stages = [_stage("doctor"), _stage("tests", "FAIL"), _stage("bench", "SKIPRAISE")]
    run = run_stages(stages, Ctx(out=tmp_path), echo=None)
    md, h = write_report(run, tmp_path, argv=["--skip-bench"])
    text, page = md.read_text(encoding="utf-8"), h.read_text(encoding="utf-8")
    assert text.startswith("# Pipeline report") and "**FAIL**" in text
    for key in ("doctor", "tests", "bench"):
        assert f"`{key}`" in text and f"<code>{key}</code>" in page
    assert "no zecd here" in text and "no zecd here" in page
    # logs/ is git-ignored, so the committed report names it instead of linking to a file that is not there
    assert "`logs/tests.txt`" in text and "](logs/" not in text and 'href="logs/' not in page
    # self-contained: nothing fetched from anywhere
    assert not re.search(r"""(src|href)=["']?(https?:)?//""", page)
    assert "<script" not in page and "@import" not in page and "url(" not in page
    assert (tmp_path / "report.json").is_file()


def test_report_escapes_stage_output(tmp_path):
    st = Stage("x", "X", lambda c: Result("FAIL", "<img src=x onerror=alert(1)>"))
    page = render_html(run_stages([st], Ctx(out=tmp_path), echo=None), tmp_path)
    assert "<img src=x" not in page and "&lt;img" in page
    md = render_md(run_stages([Stage("y", "Y", lambda c: Result("PASS", "a|b"))], Ctx(out=tmp_path), echo=None))
    assert "a\\|b" in md


def test_cli_skip_flags_and_only(monkeypatch, tmp_path):
    seen = {}

    def fake_run(stages, ctx, *, skip, enable, fail_fast, **kw):
        seen.update(skip=skip, enable=enable)
        return pipeline.Run([(s, Result("SKIP", skip.get(s.key, "x"))) for s in stages], "t", 0.0)

    monkeypatch.setattr(pipeline, "run_stages", fake_run)
    assert pipeline.main(["--out", str(tmp_path), "--skip-bench", "--skip-pip-audit", "--venv"]) == 0
    assert seen["skip"] == {"bench": "skipped with --skip-bench", "pip-audit": "skipped with --skip-pip-audit"}
    assert seen["enable"] == {"venv"}
    assert pipeline.main(["--out", str(tmp_path), "--only", "tests,redteam"]) == 0
    assert set(seen["skip"]) == {s.key for s in pipeline.STAGES} - {"tests", "redteam"}
    assert all(v == "not selected with --only" for v in seen["skip"].values())
    assert pipeline.main(["--out", str(tmp_path), "--only", "nope"]) == 2


def test_cli_exit_code_follows_the_verdict(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "STAGES", [_stage("a"), _stage("b", "FAIL")])
    assert pipeline.main(["--out", str(tmp_path)]) == 1
    monkeypatch.setattr(pipeline, "STAGES", [_stage("a")])
    assert pipeline.main(["--out", str(tmp_path)]) == 0


def test_stage_parsers_read_real_tool_output(tmp_path):
    ctx = Ctx(out=tmp_path)
    ctx.py = lambda key, *a, **k: (0, "...\nPASS: 39/39 checks\n")
    r = pipeline.st_audit_demo(ctx)
    assert (r.status, r.numbers["checks"]) == ("PASS", "39")
    ctx.py = lambda key, *a, **k: (1, "  FAIL  page has lang  missing\n\nFAIL: 3 passed, 0 warnings, 1 failed, 0 skipped\n")
    r = pipeline.st_a11y(ctx)
    assert r.status == "FAIL" and "page has lang" in r.summary
    ctx.py = lambda key, *a, **k: (0, '{"attacks": 37, "accepted": 0, "results": []}')
    assert pipeline.st_redteam(ctx).summary == "0 of 37 attacks accepted"
    ctx.py = lambda key, *a, **k: (1, '{"attacks": 37, "accepted": 1, "results": []}')
    assert pipeline.st_redteam(ctx).status == "FAIL"


def test_testnet_audit_skips_without_a_node(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "zecd_reachable", lambda root: "no watch-only zecd answers")
    with pytest.raises(Skip, match="no watch-only zecd"):
        pipeline.st_audit_testnet(Ctx(out=tmp_path))


def test_history_scan_finds_a_secret_that_was_deleted_later(tmp_path):
    import shutil
    import subprocess

    from tools import secrets_scan

    if not shutil.which("git"):
        pytest.skip("git is not installed")

    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                        *a], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "a.txt").write_text("hello\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    clean = {c.name: c.status for c in secrets_scan.scan_history(tmp_path)}
    assert clean == {"no secret files ever committed": "PASS", "no secrets in any commit": "PASS"}
    token = "123456789:AA" + "b" * 33
    (tmp_path / "a.txt").write_text(f"token={token}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("X=1\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "two")
    git("rm", "-q", ".env")
    (tmp_path / "a.txt").write_text("hello\n", encoding="utf-8")
    git("commit", "-q", "-am", "three")
    got = {c.name: c for c in secrets_scan.scan_history(tmp_path)}
    assert got["no secret files ever committed"].status == "FAIL" and ".env" in got["no secret files ever committed"].detail
    assert got["no secrets in any commit"].status == "FAIL" and "Telegram bot token" in got["no secrets in any commit"].detail
    assert token not in got["no secrets in any commit"].detail  # the report never repeats the secret


@pytest.mark.parametrize("code, expect", [(3, "SKIP"), (1, "FAIL")])
def test_screenshots_stage_keeps_committed_shots_when_it_cannot_render(tmp_path, monkeypatch, code, expect):
    shots = tmp_path / "shots"
    shots.mkdir()
    (shots / "desktop-list.png").write_bytes(b"old")
    monkeypatch.setattr(Ctx, "py", lambda self, key, *a, **kw: (code, "SKIP: Playwright is not installed"))
    run = run_stages([s for s in pipeline.STAGES if s.key == "screenshots"], Ctx(out=tmp_path), echo=None)
    assert run.results[0][1].status == expect
    assert (shots / "desktop-list.png").read_bytes() == b"old" and not (tmp_path / "shots.new").exists()


def test_screenshots_stage_replaces_shots_after_a_good_run(tmp_path, monkeypatch):
    shots = tmp_path / "shots"
    shots.mkdir()
    (shots / "stale.png").write_bytes(b"old")

    def fake_py(self, key, *args, **kw):
        out = Path(args[args.index("--out") + 1])
        out.mkdir(parents=True)
        (out / "desktop-list.png").write_bytes(b"new")
        return 0, "ok"

    monkeypatch.setattr(Ctx, "py", fake_py)
    run = run_stages([s for s in pipeline.STAGES if s.key == "screenshots"], Ctx(out=tmp_path), echo=None)
    assert run.results[0][1].status == "PASS"
    assert sorted(p.name for p in shots.iterdir()) == ["desktop-list.png"]
    assert (shots / "desktop-list.png").read_bytes() == b"new"
