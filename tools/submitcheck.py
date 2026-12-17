"""Pre-submission gate: python -m tools submitcheck [--video demo.mp4] [--fast] [--fetch]

Checks that the commit you are about to submit is the one a reviewer will see, and that the
README follows the event's template:

  git       clean tree, on main, local HEAD == origin/main; prints the FULL commit hash
  files     LICENSE present
  README    the template's sections 1-8 in order with their prompts, plus "built before / during",
            AI use and third-party licenses; relative links and anchors resolve; the timeline
            section matches git history and lists every commit; placeholders are warned about
  video     with --video PATH: the file exists and lasts at most 3:00 (ffprobe)
  secrets   the secret scan of tracked files (python -m tools secrets)
  tests     pytest -q (--fast skips it)

--fetch runs `git fetch origin main` first, so "pushed" is checked against GitHub, not a stale ref.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import secrets_scan, timeline
from .report import Check, emit

ROOT = Path(__file__).resolve().parent.parent
MAX_VIDEO_S = 180.0

# The official README template: numbered sections in this order, each with its prompts.
TEMPLATE = [
    ("1. Team", ["Name:", "Role:"]),
    ("2. Project Description", ["What problem does your project solve?", "Who is it for?", "How does it work?"]),
    ("3. Zcash Integration", ["How does your project use or contribute to Zcash?",
                              "Which Zcash tools, libraries or protocols does it use?",
                              "What information remains private", "Who can access this information"]),
    ("4. Installation", ["Prerequisites:", "Dependencies:", "Installation steps:"]),
    ("5. Running the Project", ["Configuration requirements:", "Commands to run the project:"]),
    ("6. Testing", ["Steps to test the project:", "Expected results:"]),
    ("7. Project Limitations", ["Incomplete features:", "Known issues"]),
    ("8. Demo", ["Link to your video presentation:", "Link to your application"]),
]
# Required by the event rules on top of the template (heading must contain one of the words).
EXTRA = [("work before / during the event", ("before the event",)),
         ("use of AI", ("use of ai",)),
         ("third-party code and licenses", ("third-party", "licenses"))]
PLACEHOLDERS = [(re.compile(r"\(second member, if any\)"), "team: unfilled second member"),
                (re.compile(r"<!--\s*full name"), "team: full name not filled in"),
                (re.compile(r"<repository URL>"), "<repository URL> placeholder")]
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)|!\[[^\]]*\]\(([^)\s]+)\)|<img [^>]*src=\"([^\"]+)\"")
FENCE = re.compile(r"```[^\n]*\n.*?```", re.S)
URL = re.compile(r"https?://\S+")


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True)
    except OSError as e:
        return 1, str(e)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()


def _headings(text: str) -> list[tuple[int, str, int]]:
    """(level, title, offset) of every markdown heading outside code fences."""
    clean = FENCE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)  # same length: offsets stay valid
    return [(len(m.group(1)), m.group(2).strip(), m.start()) for m in re.finditer(r"^(#{1,6}) (.+)$", clean, re.M)]


def _body(text: str, heads: list[tuple[int, str, int]], i: int) -> str:
    level, _, start = heads[i]
    end = next((o for lv, _, o in heads[i + 1:] if lv <= level), len(text))
    return text[start:end]


# --- checks ---------------------------------------------------------------------------

def git_checks(root: Path, branch: str = "main", remote: str = "origin", fetch: bool = False) -> list[Check]:
    checks: list[Check] = []
    rc, status = _git(root, "status", "--porcelain")
    checks.append(Check("FAIL", "clean working tree", "not a git repository") if rc else
                  Check("FAIL" if status else "PASS", "clean working tree",
                        f"{len(status.splitlines())} changed or untracked file(s)" if status else "nothing to commit"))
    _, cur = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    checks.append(Check("PASS" if cur == branch else "FAIL", f"on {branch}", f"current branch: {cur or '?'}"))
    if fetch:
        rc, _ = _git(root, "fetch", "--quiet", remote, branch)
        if rc:
            checks.append(Check("WARN", "fetch", f"git fetch {remote} {branch} failed; comparing with the last known ref"))
    _, head = _git(root, "rev-parse", "HEAD")
    rc, up = _git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}")
    if rc or not up:
        checks.append(Check("FAIL", "pushed", f"no {remote}/{branch}; push first"))
    elif up != head:
        _, ahead = _git(root, "rev-list", "--count", f"{up}..HEAD")
        _, behind = _git(root, "rev-list", "--count", f"HEAD..{up}")
        checks.append(Check("FAIL", "pushed", f"HEAD {head[:12]} != {remote}/{branch} {up[:12]} "
                                              f"({ahead} ahead, {behind} behind)"))
    else:
        checks.append(Check("PASS", "pushed", f"HEAD == {remote}/{branch}"))
    checks.append(Check("PASS" if re.fullmatch(r"[0-9a-f]{40}", head or "") else "FAIL", "commit hash", head or "none"))
    return checks


def readme_checks(root: Path) -> list[Check]:
    p = root / "README.md"
    if not p.is_file():
        return [Check("FAIL", "README.md present", "missing")]
    text = p.read_text(encoding="utf-8")
    heads = _headings(text)
    checks: list[Check] = []

    found, missing, order = [], [], []
    for title, prompts in TEMPLATE:
        idx = next((i for i, (lv, h, _) in enumerate(heads) if lv == 2 and h.lower().startswith(title.lower())), None)
        if idx is None:
            missing.append(title)
            continue
        body = _body(text, heads, idx)
        lost = [q for q in prompts if q.lower() not in body.lower()]
        if lost:
            missing.append(f"{title}: {', '.join(lost)}")
        found.append(heads[idx][2])
    if found != sorted(found):
        order.append("sections 1-8 are out of order")
    checks.append(Check("FAIL" if missing or order else "PASS", "README: template sections 1-8",
                        "; ".join(missing + order) or "all sections and prompts, in order"))

    lacking = [name for name, words in EXTRA
               if not any(lv == 2 and any(w in h.lower() for w in words) for lv, h, _ in heads)]
    checks.append(Check("FAIL" if lacking else "PASS", "README: rules' extra sections",
                        "missing: " + ", ".join(lacking) if lacking else ", ".join(n for n, _ in EXTRA)))

    demo = next((i for i, (lv, h, _) in enumerate(heads) if lv == 2 and h.lower().startswith("8. demo")), None)
    video_line = ""
    if demo is not None:
        video_line = next((l for l in _body(text, heads, demo).splitlines() if "video presentation" in l.lower()), "")
    checks.append(Check("PASS", "README: video link", URL.search(video_line).group(0)) if URL.search(video_line)
                  else Check("WARN", "README: video link", "placeholder: add the Telegram post link before submitting"))

    left = [msg for rx, msg in PLACEHOLDERS if rx.search(text)]
    checks.append(Check("WARN" if left else "PASS", "README: placeholders", "; ".join(left) or "none"))

    checks.append(link_check(root, text))

    t = timeline.check(root)
    if not t:
        stale = timeline.stale_commits(root)
        t = [f"{len(stale)} commit(s) after the named one are missing; run python -m tools timeline"] if stale else []
    checks.append(Check("FAIL" if t else "PASS", "README: built before / during (git history)",
                        "; ".join(t) or "matches git log and lists every commit"))
    return checks


def link_check(root: Path, text: str) -> Check:
    from .docs_check import anchors

    own = anchors(text)
    bad = []
    for groups in LINK.findall(FENCE.sub("", text)):
        target = next(g for g in groups if g)
        if re.match(r"^[a-z]+:", target, re.I) or target.startswith("<"):
            continue  # web links are checked online, not here
        path, _, frag = target.partition("#")
        dest = (root / path) if path else root / "README.md"
        if path and not dest.exists():
            bad.append(f"missing {path}")
        elif frag and dest.suffix == ".md" and dest.is_file():
            if frag not in (own if not path else anchors(dest.read_text(encoding="utf-8"))):
                bad.append(f"missing anchor {target}")
    return Check("FAIL" if bad else "PASS", "README: relative links", "; ".join(bad[:8]) or "every file and anchor exists")


def video_duration(path: Path) -> float | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    p = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return None


def video_check(path: Path) -> Check:
    if not path.is_file():
        return Check("FAIL", "demo video", f"{path} not found")
    d = video_duration(path)
    if d is None:
        return Check("FAIL", "demo video", "could not read the length (is ffprobe installed?)")
    mmss = f"{int(d // 60)}:{int(d % 60):02d}"
    return Check("PASS" if d <= MAX_VIDEO_S else "FAIL", "demo video at most 3:00", f"{mmss} ({d:.1f} s)")


def run_checks(root: Path = ROOT, *, video: Path | None = None, fast: bool = False, fetch: bool = False,
               branch: str = "main", remote: str = "origin") -> list[Check]:
    checks = git_checks(root, branch, remote, fetch)
    checks.append(Check("PASS" if (root / "LICENSE").is_file() else "FAIL", "LICENSE present",
                        "LICENSE" if (root / "LICENSE").is_file() else "add a LICENSE file"))
    checks += readme_checks(root)
    checks.append(video_check(video) if video else Check("SKIP", "demo video", "no --video PATH given"))
    checks += [Check(c.status, f"secrets: {c.name}", c.detail) for c in secrets_scan.scan(root)]
    if fast:
        checks.append(Check("SKIP", "tests", "--fast"))
    else:
        rc = subprocess.call([sys.executable, "-m", "pytest", "-q", "-x"], cwd=root)
        checks.append(Check("PASS" if rc == 0 else "FAIL", "tests", "pytest -q" + ("" if rc == 0 else f": exit {rc}")))
    return checks


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools submitcheck", description=__doc__.split("\n")[0])
    ap.add_argument("--video", type=Path, help="the demo video file; its length must be at most 3:00")
    ap.add_argument("--fast", action="store_true", help="skip the test suite")
    ap.add_argument("--fetch", action="store_true", help="git fetch origin main first")
    a = ap.parse_args(argv or [])
    checks = run_checks(video=a.video, fast=a.fast, fetch=a.fetch)
    rc = emit(checks, title="Submission check")
    head = next(c.detail for c in checks if c.name == "commit hash")
    print(f"\nCommit to submit (full hash): {head}" if rc == 0 else f"\nNot ready. HEAD is {head}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
