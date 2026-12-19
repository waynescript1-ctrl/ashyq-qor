"""The findings ledger: docs/findings.json is the one source; docs/FINDINGS.md and the #/findings page are made from it.

    python -m tools findings           # check the data, rewrite docs/FINDINGS.md and the data block in web/app.js
    python -m tools findings --check   # only compare (exit 1 when either is out of date or the data is invalid)
    python -m tools findings --counts  # the counts as JSON

The counts the README states (tools/project_numbers.py) come from counts() below.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = Path("docs") / "findings.json"
DOC = Path("docs") / "FINDINGS.md"
APP = Path("web") / "app.js"
BEGIN, END = "/* findings-data */", "/* /findings-data */"
URL = re.compile(r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(/[A-Za-z0-9_./#%-]*)?$")
SEV_LABEL = {"security": "security", "funds": "funds", "privacy": "privacy", "ux": "UX", "spec": "spec", "process": "process"}
STATUS_LABEL = {
    "pr_open": "PR open upstream",
    "fixed_fork": "fixed in our fork, not filed",
    "drafted": "report drafted, not filed",
    "documented": "documented, not filed",
    "published": "published as questions",
    "observed": "observed 19 Dec, evidence pending",
}


def load(root: Path = ROOT) -> dict[str, Any]:
    return json.loads((root / DATA).read_text(encoding="utf-8"))


def validate(d: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    sev, st, proj, tools = set(d["severities"]), set(d["statuses"]), set(d["projects"]), set(d["tools"])
    if set(STATUS_LABEL) != st or set(SEV_LABEL) != sev:
        errs.append("severities / statuses differ from tools/findings.py")
    ids = [f.get("id") for f in d["findings"]]
    if len(ids) != len(set(ids)):
        errs.append(f"duplicate ids: {sorted(i for i, n in Counter(ids).items() if n > 1)}")
    tops = sorted(f["top"] for f in d["findings"] if "top" in f)
    if tops != list(range(1, len(tops) + 1)):
        errs.append(f"top ranks must be 1..n, got {tops}")
    for f in d["findings"]:
        i = f.get("id", "?")
        for k in ("id", "project", "severity", "found_by", "status", "where", "what", "before", "after", "evidence"):
            if k not in f or (k != "evidence" and not str(f[k]).strip()):
                errs.append(f"{i}: missing {k}")
        if f.get("severity") not in sev:
            errs.append(f"{i}: severity {f.get('severity')!r}")
        if f.get("status") not in st:
            errs.append(f"{i}: status {f.get('status')!r}")
        if f.get("project") not in proj:
            errs.append(f"{i}: project {f.get('project')!r}")
        if f.get("found_by") not in tools:
            errs.append(f"{i}: found_by {f.get('found_by')!r}")
        ev = f.get("evidence") or []
        if f.get("status") == "observed":
            if ev:
                errs.append(f"{i}: an observed row has no evidence yet; give it a status once it has")
        elif not ev:
            errs.append(f"{i}: no evidence")
        for e in ev:
            if not URL.match(e.get("url", "")) or ".." in e.get("url", "") or not e.get("label"):
                errs.append(f"{i}: evidence {e!r}")
        if f.get("status") == "pr_open" and not any("/pull/" in e["url"] for e in ev):
            errs.append(f"{i}: PR open but no pull request link")
    return errs


def counts(d: dict[str, Any] | None = None) -> dict[str, Any]:
    d = load() if d is None else d
    rows = d["findings"]
    pulls = sorted({e["url"] for f in rows for e in f["evidence"] if "/pull/" in e["url"]})
    by_status = Counter(f["status"] for f in rows)
    return {
        "total": len(rows),
        "projects": len({f["project"] for f in rows}),
        "by_severity": {s: sum(f["severity"] == s for f in rows) for s in d["severities"]},
        "by_project": {p: sum(f["project"] == p for f in rows) for p in d["projects"]},
        "by_status": {s: by_status[s] for s in d["statuses"]},
        "fixed": by_status["fixed_fork"] + by_status["pr_open"],
        "upstream_prs": len(pulls),
        "merged": 0,
        "own": len(d.get("own", [])),
    }


# --- docs/FINDINGS.md ------------------------------------------------------------------


def _cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def _ev(f: dict[str, Any]) -> str:
    if not f["evidence"]:
        return "evidence pending"
    return "<br>".join(f"[{_cell(e['label'])}]({e['url']})" for e in f["evidence"])


def render_md(d: dict[str, Any]) -> str:
    c, P, T = counts(d), d["projects"], d["tools"]
    sev = " · ".join(f"{SEV_LABEL[s]} {n}" for s, n in c["by_severity"].items())
    proj = " · ".join(f"{P[p]} {n}" for p, n in c["by_project"].items() if n)
    stat = " · ".join(f"{STATUS_LABEL[s]} {n}" for s, n in c["by_status"].items() if n)
    top = sorted((f for f in d["findings"] if "top" in f), key=lambda f: f["top"])
    out = [
        "<!-- Generated by `python -m tools findings` from docs/findings.json. Edit the JSON, then run the command. -->",
        "# Found in Zcash, and what we did about it",
        "",
        f"**{c['total']} findings in {c['projects']} projects**, made by our five tools while building one donation's path "
        f"through Zcash. **{c['fixed']} are fixed** in our forks or have their fix in an open upstream pull request "
        f"({c['upstream_prs']} pull requests); **nothing is merged upstream yet**. "
        "The same data is on the page [#/findings](https://ashyq-qor.pages.dev/#/findings) and in "
        "[findings.json](findings.json).",
        "",
        d["note"],
        "",
        f"**By severity:** {sev}.",
        "",
        f"**By project:** {proj}.",
        "",
        f"**By status:** {stat}.",
        "",
        "Severity: **security** (an attacker can mislead a user or a check), **funds** (a wrong amount, recipient or "
        "reference can be paid), **privacy**, **UX**, **spec** (a ZIP rule broken or unsettled, no direct loss shown), "
        "**process** (governance transparency: a question, not a finding about anyone).",
        "",
        "## The strongest, before and after",
        "",
        "| # | Where | Before | After | Status | Evidence |",
        "|---|---|---|---|---|---|",
    ]
    for f in top:
        out.append(f"| {f['id']} | {_cell(f['where'])} | {_cell(f['before'])} | {_cell(f['after'])} | "
                   f"{STATUS_LABEL[f['status']]} | {_ev(f)} |")
    out += ["", "## Every finding", "",
            "| # | Project | Where | What | Severity | Before → after | Found by | Status | Evidence |",
            "|---|---|---|---|---|---|---|---|---|"]
    for f in d["findings"]:
        out.append(f"| {f['id']} | {_cell(P[f['project']])} | {_cell(f['where'])} | {_cell(f['what'])} | "
                   f"{SEV_LABEL[f['severity']]} | {_cell(f['before'])} → {_cell(f['after'])} | {_cell(T[f['found_by']])} | "
                   f"{STATUS_LABEL[f['status']]} | {_ev(f)} |")
    out += ["", f"## ZIP 321 MUST violations per parser ({d['vectors']} vectors, 19 Dec 2026)", "",
            "| Parser | Agree | MUST violations | Note |", "|---|---|---|---|"]
    for r in d["conformance"]:
        out.append(f"| {_cell(r['parser'])} | {r['agree']}/{d['vectors']} | {r['must']} | {_cell(r['ours'])} |")
    out += ["", "Source: [zip321-kit CONFORMANCE.md](https://github.com/waynescript1-ctrl/zip321-kit/blob/main/docs/CONFORMANCE.md).",
            "", "## Our own bugs, found by the same tools (not counted above)", "", "| What | Where | Status |", "|---|---|---|"]
    for o in d.get("own", []):
        out.append(f"| [{_cell(o['what'])}]({o['url']}) | {_cell(o['where'])} | {_cell(o['status'])} |")
    out += ["", "## Left out until they can be backed", ""]
    out += [f"- **{x['id']}**: {x['reason']}" for x in d.get("left_out", [])]
    out += ["", "## How to check a row", "",
            "- Links to `horizontalsystems`, `zingolabs` and `zcash` open the upstream code at the commit we tested "
            "(Unstoppable `214feb1d0`, Zingo `93dc58a`) and the open pull requests.",
            "- Links to `waynescript1-ctrl` repositories (our forks, zip321-kit, this repository) are private until "
            "they are published; the tests named in each row fail on the upstream file and pass on the fork.",
            "- `python -m tools findings --check` checks this file, the page data and every row's fields against "
            "[findings.json](findings.json).", ""]
    return "\n".join(out)


# --- web/app.js data block --------------------------------------------------------------


GH = "https://github.com/"


def _gh(url: str) -> str:
    # the page loads nothing from another origin and its source names no other origin: links are kept as
    # "owner/repo/..." and the page puts its one GitHub prefix (ECO_GH) in front
    return url[len(GH):] if url.startswith(GH) else url


def page_data(d: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "project", "severity", "found_by", "status", "top", "where", "what", "before", "after")
    rows = [{**{k: f[k] for k in keep if k in f},
             "evidence": [{"label": e["label"], "url": _gh(e["url"])} for e in f["evidence"]]} for f in d["findings"]]
    own = [{**o, "url": _gh(o["url"])} for o in d.get("own", [])]
    return {"as_of": d["as_of"], "vectors": d["vectors"], "projects": list(d["projects"]),
            "findings": rows, "conformance": d["conformance"], "own": own}


def app_block(d: dict[str, Any]) -> str:
    # "</" cannot close a script, and the block stays one line so the test can read it back
    return BEGIN + json.dumps(page_data(d), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + END


def sync_app(text: str, d: dict[str, Any]) -> str:
    a, b = text.index(BEGIN), text.index(END) + len(END)
    return text[:a] + app_block(d) + text[b:]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    d = load()
    if "--counts" in argv:
        print(json.dumps(counts(d), indent=1))
        return 0
    errs = validate(d)
    for e in errs:
        print(f"FAIL  {e}")
    if errs:
        return 1
    doc, app = ROOT / DOC, ROOT / APP
    want_doc, text = render_md(d), app.read_text(encoding="utf-8")
    want_app = sync_app(text, d)
    if "--check" in argv:
        stale = [str(p) for p, ok in ((DOC, doc.exists() and doc.read_text(encoding="utf-8") == want_doc),
                                       (APP, text == want_app)) if not ok]
        print(f"FAIL  out of date: {', '.join(stale)} (run python -m tools findings)" if stale
              else f"PASS  {DOC.as_posix()} and the #/findings data match {DATA.as_posix()}")
        return 1 if stale else 0
    doc.write_text(want_doc, encoding="utf-8", newline="\n")
    if text != want_app:
        app.write_text(want_app, encoding="utf-8", newline="\n")
    c = counts(d)
    print(f"wrote {DOC.as_posix()} and the #/findings data: {c['total']} findings, {c['fixed']} fixed, "
          f"{c['upstream_prs']} upstream pull requests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
