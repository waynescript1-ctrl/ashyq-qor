"""Docs tell the truth.

  python -m tools docs       every command, path, link and anchor in the docs exists; numbers match
  python -m tools promises   no overclaims ("fully anonymous", "untraceable", "guaranteed", "100% private",
                             their kk / ru equivalents) in the docs, the page texts and the bot texts

A phrase inside quotes or backticks is an example, not a promise, and is allowed; so is a line
carrying the marker ``promise-ok`` (use it for a sentence that quotes or rejects such a claim).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "CONTRACT.md", "CONTRIBUTING.md", "PRIVACY.md", "SECURITY.md", "bot/README.md", "docs/*.md"]
TEXTS = ["web/i18n.js", "bot/texts.py"]  # what donors read on the page and in the bot

# --- promises -------------------------------------------------------------------------

OVERCLAIMS = [
    # en
    r"\b(?:fully|completely|totally|perfectly|absolutely) (?:anonymous|private|untraceable|secure)\b",
    r"\buntraceable\b", r"\bguaranteed?\b", r"\bwe guarantee\b",
    r"\b100 ?% (?:anonymous|anonymity|private|privacy|safe|secure|untraceable)\b",
    r"\b(?:cannot|can't|can never) be traced\b", r"\bimpossible to trace\b", r"\bperfect privacy\b",
    r"\bzero risk\b", r"\bunhackable\b",
    # ru
    r"(?:полностью|абсолютно|совершенно|стопроцентно) (?:анонимн|конфиденциальн|приватн|безопасн)\w*",
    r"неотслеживаем\w*", r"гарантир(?:ую|уем|ует|ованн)\w*", r"100 ?% (?:анонимн|конфиденц|приватн|безопасн)\w*",
    r"невозможно отследить", r"без (?:всякого )?риска",
    # kk
    r"толық(?:тай)? (?:анонимді|құпия|қауіпсіз)\w*", r"кепілдік (?:бер|бере)\w*", r"кепілді\w*",
    r"ізсіз\w*", r"бақылау мүмкін емес", r"100 ?% (?:анонимді|құпия|қауіпсіз)\w*",
]
_RX = re.compile("|".join(f"(?:{p})" for p in OVERCLAIMS), re.I)
QUOTES = {'"': '"', "'": "'", "`": "`", "«": "»", "“": "”", "„": "“"}
MARKER = "promise-ok"


def _files(root: Path, patterns: list[str]) -> list[Path]:
    out: list[Path] = []
    for pat in patterns:
        out += sorted(root.glob(pat)) if "*" in pat else [root / pat] if (root / pat).exists() else []
    return out


def _quoted(line: str, start: int, end: int) -> bool:
    before, after = line[:start].rstrip(), line[end:].lstrip()
    return bool(before and after) and QUOTES.get(before[-1]) == after[0]


def overclaims(text: str) -> list[tuple[int, str]]:
    """(line number, phrase) for every overclaim that is not a quoted example."""
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        if MARKER in line:
            continue
        for m in _RX.finditer(line):
            if not _quoted(line, m.start(), m.end()):
                hits.append((n, m.group(0)))
    return hits


def check_promises(root: Path = ROOT) -> list[str]:
    problems = []
    for p in _files(root, DOCS + TEXTS):
        for n, phrase in overclaims(p.read_text(encoding="utf-8")):
            problems.append(f"{p.relative_to(root).as_posix()}:{n}: overclaim {phrase!r}")
    return problems


# --- docs tell the truth ---------------------------------------------------------------

FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
INLINE = re.compile(r"`([^`\n]+)`")
LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)|!\[[^\]]*\]\(([^)\s]+)\)")
PYM = re.compile(r"python3? -m ([\w.]+)(?: ([\w-]+))?")
MAKE = re.compile(r"(?:^|[\s;&(])make ([a-z][\w-]*)")
PATHLIKE = re.compile(r"^(?:api|bot|core|tools|tests|infra|docs|web)/[\w./-]*[\w/]$")


def tool_commands(root: Path = ROOT) -> set[str]:
    src = (root / "tools" / "__main__.py").read_text(encoding="utf-8")
    return set(re.findall(r'cmd == "([\w-]+)"', src))


def make_targets(root: Path = ROOT) -> set[str]:
    return set(re.findall(r"^([a-z][\w-]*):", (root / "Makefile").read_text(encoding="utf-8"), re.M))


def slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    h = re.sub(r"<[^>]+>|`", "", heading.strip().lower())
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def anchors(text: str) -> set[str]:
    seen: dict[str, int] = {}
    out = set()
    for m in re.finditer(r"^#{1,6} (.+)$", FENCE.sub("", text), re.M):
        s = slug(m.group(1))
        k = seen.get(s, 0)
        out.add(s if k == 0 else f"{s}-{k}")
        seen[s] = k + 1
    out |= set(re.findall(r'<a (?:name|id)="([^"]+)"', text))
    return out


def _code(text: str) -> list[str]:
    return [m.group(1) for m in FENCE.finditer(text)] + INLINE.findall(FENCE.sub("", text))


def check_docs(root: Path = ROOT) -> list[str]:
    problems: list[str] = []
    tools, targets = tool_commands(root), make_targets(root)
    ignored = {l.strip() for l in (root / ".gitignore").read_text(encoding="utf-8").splitlines()}
    sys.path.insert(0, str(root))
    for p in _files(root, DOCS):
        rel, text = p.relative_to(root).as_posix(), p.read_text(encoding="utf-8")
        for code in _code(text):
            for mod, sub in PYM.findall(code):
                if mod == "tools" and sub and sub not in tools:
                    problems.append(f"{rel}: `python -m tools {sub}`: no such command")
                # optional extras named in CONTRIBUTING (playwright for screenshots) are not installed by requirements-dev
                elif mod not in ("venv", "pip", "pytest", "http.server", "playwright") and importlib.util.find_spec(mod) is None:
                    problems.append(f"{rel}: `python -m {mod}`: no such module")
            for t in MAKE.findall(code):
                if t not in targets:
                    problems.append(f"{rel}: `make {t}`: no such target")
            token = code.strip().split(" ")[0].split("::")[0].rstrip(".,:;")
            if PATHLIKE.match(token) and "<" not in token and "*" not in token and token not in ignored \
                    and not (root / token).exists():
                problems.append(f"{rel}: path `{token}` does not exist")
        for a, b in LINK.findall(FENCE.sub("", text)):
            target = a or b
            if re.match(r"^[a-z]+:", target) or target.startswith("<"):
                continue  # web links are not checked offline; <placeholders> are filled in later
            path, _, frag = target.partition("#")
            dest = (p.parent / path).resolve() if path else p
            if path and not dest.exists():
                problems.append(f"{rel}: link to missing {path}")
            elif frag and dest.suffix == ".md" and frag not in anchors(dest.read_text(encoding="utf-8")):
                problems.append(f"{rel}: link to missing anchor {target}")
    from . import project_numbers

    problems += [f"numbers: {d}" for d in project_numbers.check_marks(root)]
    return problems


def _report(problems: list[str], ok: str) -> int:
    for line in problems:
        print(line)
    print(f"FAIL: {len(problems)} problem(s)" if problems else f"PASS: {ok}")
    return 1 if problems else 0


def main_docs(argv: list[str] | None = None) -> int:
    return _report(check_docs(), f"{len(_files(ROOT, DOCS))} documents: commands, paths, links, anchors, numbers")


def main_promises(argv: list[str] | None = None) -> int:
    n = len(_files(ROOT, DOCS + TEXTS))
    return _report(check_promises(), f"no overclaims in {n} files (docs, page and bot texts)")


if __name__ == "__main__":
    raise SystemExit(main_docs(sys.argv[1:]))
