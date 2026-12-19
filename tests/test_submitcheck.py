"""python -m tools timeline and python -m tools submitcheck, on this repository and on throwaway git repos."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import submitcheck, timeline

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_README = (ROOT / "README.md").read_text(encoding="utf-8")


def git(root: Path, *args: str, date: str | None = None) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    out = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args], cwd=root,
                         env=env, capture_output=True, check=True)
    return out.stdout.decode("utf-8", "replace").strip()


def commit(root: Path, name: str, text: str, msg: str, date: str) -> None:
    (root / name).write_text(text, encoding="utf-8")
    git(root, "add", name)
    git(root, "commit", "-q", "-m", msg, date=date)


def minimal_readme(video: str = "will be added") -> str:
    parts = ["# P\n"]
    for title, prompts in submitcheck.TEMPLATE:
        parts.append(f"## {title}\n" + "".join(f"- {q} x\n" for q in prompts))
    parts[-1] = parts[-1].replace("Link to your video presentation: x", f"Link to your video presentation: {video}")
    parts += ["## Built before the event vs during the event\n", f"{timeline.BEGIN}\n{timeline.END}\n",
              "## Use of AI tools\nyes\n", "## Third-party code and licenses\nMIT\n",
              "See [the license](LICENSE) and [demo](#8-demo).\n"]
    return "\n".join(parts)


@pytest.fixture
def repo(tmp_path):
    """A repo with one commit before the event and a bare origin it is pushed to."""
    if not shutil.which("git"):
        pytest.skip("git not installed")
    origin, root = tmp_path / "origin.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "remote", "add", "origin", str(origin))
    (root / "LICENSE").write_text("MIT\n", encoding="utf-8")
    git(root, "add", "LICENSE")
    commit(root, "README.md", minimal_readme(), "Start", "2026-12-17T10:00:00+05:00")
    return root


def finish(root: Path, date: str = "2026-12-19T12:00:00+05:00") -> None:
    """Regenerate the timeline, commit it README-only and push, as the owner would."""
    assert timeline.write(root)
    git(root, "commit", "-q", "-am", "Timeline", date=date)
    git(root, "push", "-q", "origin", "main")


def by_name(checks):
    return {c.name: c for c in checks}


# --- timeline -------------------------------------------------------------------------

def test_this_readme_timeline_matches_git_history():
    if subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                      capture_output=True, text=True).stdout.strip() != "false":
        pytest.skip("needs the full git history")
    assert timeline.check(ROOT) == []
    text = (ROOT / timeline.target(ROOT)).read_text(encoding="utf-8")
    sha = timeline.through(text)
    rendered = timeline.render(ROOT, sha)
    assert rendered == timeline.section(text)
    assert "judge" not in rendered.lower() and "scor" not in rendered.lower()


def test_timeline_splits_at_event_start_by_commit_time(repo):
    commit(repo, "a.py", "1", "Just before", "2026-12-19T10:59:00+05:00")
    commit(repo, "b.py", "2", "At the start | with a pipe", "2026-12-19T06:00:00+00:00")  # 11:00 UTC+5
    text = timeline.render(repo)
    before, during = text.split("**During the event:**")
    assert "Start" in before and "Just before" in before and "2 commits" in before
    assert "At the start \\| with a pipe" in during and "1 commit," in during and "2026-12-19 11:00" in during
    assert git(repo, "rev-parse", "HEAD") in text


def test_timeline_check_write_and_staleness(repo):
    assert timeline.check(repo)  # empty section
    assert timeline.write(repo)
    assert timeline.check(repo) == [] and timeline.stale_commits(repo) == []
    git(repo, "commit", "-q", "-am", "Timeline", date="2026-12-17T11:00:00+05:00")
    assert timeline.stale_commits(repo) == []  # a README-only commit does not make it stale
    assert not timeline.write(repo)  # nothing to do
    commit(repo, "c.py", "x", "Work during the event", "2026-12-19T15:00:00+05:00")
    assert timeline.check(repo) == [] and len(timeline.stale_commits(repo)) == 1
    assert timeline.write(repo)
    assert "Work during the event" in timeline.section((repo / "README.md").read_text(encoding="utf-8"))
    readme = repo / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8").replace("Work during", "Work before"), encoding="utf-8")
    assert "differs" in timeline.check(repo)[0]  # a hand edit is caught


def test_timeline_can_live_in_docs(repo):
    """With docs/TIMELINE.md holding the markers, the section is written there and README-only commits stay fresh."""
    (repo / "docs").mkdir()
    (repo / "docs" / "TIMELINE.md").write_text(f"# T\n\n{timeline.BEGIN}\n{timeline.END}\n", encoding="utf-8")
    git(repo, "add", "docs/TIMELINE.md")
    git(repo, "commit", "-q", "-m", "Move the timeline", date="2026-12-17T11:00:00+05:00")
    assert timeline.target(repo) == "docs/TIMELINE.md"
    assert timeline.write(repo)
    assert "Move the timeline" in timeline.section((repo / "docs" / "TIMELINE.md").read_text(encoding="utf-8"))
    git(repo, "commit", "-q", "-am", "Timeline", date="2026-12-17T12:00:00+05:00")
    commit(repo, "README.md", "# P\nshorter\n", "README only", "2026-12-19T12:00:00+05:00")
    assert timeline.check(repo) == [] and timeline.stale_commits(repo) == []


def test_timeline_keeps_crlf(repo):
    readme = repo / "README.md"
    readme.write_bytes(readme.read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8"))
    assert timeline.write(repo)
    raw = readme.read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n") and timeline.check(repo) == []


# --- submitcheck ----------------------------------------------------------------------

def test_ready_repo_passes_and_prints_full_hash(repo, capsys):
    finish(repo)
    checks = by_name(submitcheck.run_checks(repo, fast=True))
    assert not [c for c in checks.values() if c.status == "FAIL"], [c for c in checks.values() if c.status == "FAIL"]
    head = git(repo, "rev-parse", "HEAD")
    assert checks["commit hash"].detail == head and re.fullmatch(r"[0-9a-f]{40}", head)
    assert checks["README: video link"].status == "WARN"  # placeholder
    assert checks["tests"].status == "SKIP" and checks["demo video"].status == "SKIP"


def test_dirty_unpushed_and_wrong_branch_fail(repo):
    finish(repo)
    (repo / "new.txt").write_text("x", encoding="utf-8")
    assert by_name(submitcheck.git_checks(repo))["clean working tree"].status == "FAIL"
    git(repo, "add", "new.txt")
    git(repo, "commit", "-q", "-m", "Local only", date="2026-12-19T13:00:00+05:00")
    pushed = by_name(submitcheck.git_checks(repo))["pushed"]
    assert pushed.status == "FAIL" and "1 ahead" in pushed.detail
    git(repo, "checkout", "-q", "-b", "feature")
    assert by_name(submitcheck.git_checks(repo))["on main"].status == "FAIL"


def test_never_pushed_fails(repo):
    assert by_name(submitcheck.git_checks(repo))["pushed"].status == "FAIL"


def test_readme_template_gaps_links_and_stale_timeline(repo):
    finish(repo)
    readme = repo / "README.md"
    text = readme.read_text(encoding="utf-8")
    bad = (text.replace("## 6. Testing", "## Tests").replace("## Use of AI tools", "## Tools")
           .replace("Known issues", "Bugs") + "\n[gone](docs/NOPE.md) [anchor](#no-such-heading)\n"
           "- Name: (second member, if any)\n")
    readme.write_text(bad, encoding="utf-8")
    checks = by_name(submitcheck.readme_checks(repo))
    sections = checks["README: template sections 1-8"]
    assert sections.status == "FAIL" and "6. Testing" in sections.detail and "Known issues" in sections.detail
    assert "use of AI" in checks["README: rules' extra sections"].detail
    links = checks["README: relative links"]
    assert links.status == "FAIL" and "docs/NOPE.md" in links.detail and "#no-such-heading" in links.detail
    assert checks["README: placeholders"].status == "WARN"
    readme.write_text(text, encoding="utf-8")
    commit(repo, "core.py", "x", "Code after the timeline", "2026-12-19T16:00:00+05:00")
    stale = by_name(submitcheck.readme_checks(repo))["README: built before / during (git history)"]
    assert stale.status == "FAIL" and "1 commit(s)" in stale.detail


def test_sections_out_of_order_fail(repo):
    text = (repo / "README.md").read_text(encoding="utf-8")
    a, b = text.index("## 7. Project Limitations"), text.index("## 8. Demo")
    end = text.index("## Built before")
    swapped = text[:a] + text[b:end] + text[a:b] + text[end:]
    (repo / "README.md").write_text(swapped, encoding="utf-8")
    assert "out of order" in by_name(submitcheck.readme_checks(repo))["README: template sections 1-8"].detail


def test_video_link_and_secret_in_tree(repo):
    (repo / "README.md").write_text(minimal_readme("https://t.me/zcashkz/123"), encoding="utf-8")
    (repo / "bot.env").write_text("TOKEN=1", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Oops", date="2026-12-17T12:00:00+05:00")
    finish(repo)
    checks = submitcheck.run_checks(repo, fast=True)
    named = by_name(checks)
    assert named["README: video link"].status == "PASS"
    assert named["secrets: no secret files tracked"].status == "FAIL"


def test_video_length(tmp_path, monkeypatch):
    clip = tmp_path / "demo.mp4"
    assert submitcheck.video_check(clip).status == "FAIL"  # missing
    clip.write_bytes(b"\0")
    monkeypatch.setattr(submitcheck, "video_duration", lambda p: 179.6)
    ok = submitcheck.video_check(clip)
    assert ok.status == "PASS" and ok.detail.startswith("2:59")
    monkeypatch.setattr(submitcheck, "video_duration", lambda p: 181.0)
    assert submitcheck.video_check(clip).status == "FAIL"
    monkeypatch.setattr(submitcheck, "video_duration", lambda p: None)
    assert "ffprobe" in submitcheck.video_check(clip).detail


def test_this_readme_meets_the_template():
    checks = by_name(submitcheck.readme_checks(ROOT))
    for name in ("README: template sections 1-8", "README: rules' extra sections", "README: relative links"):
        assert checks[name].status == "PASS", checks[name]
