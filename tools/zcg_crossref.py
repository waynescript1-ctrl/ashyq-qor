"""Our ZCG replay next to two other public sources: python -m tools zcg-replay crossref [--check] | crossref-fetch

  - Zcash Grant Health Tracker (github.com/oolu4236/zcash-grant-tracker): a weekly automated report on ZCG and
    CDRGP grants from OpenZcash, GitHub issues and the forum. We compare its per-grant milestone counts and its
    "stalled" list (no payment in 60+ days, or approved and never paid) with our 40 grants and our flags.
  - Zcash Community Grants GitHub (ZcashCommunityGrants/zcashcommunitygrants): each grant's application issue.

Inputs are committed in docs/zcg_replay/crossref_sources.json (the tracker files at a pinned commit, trimmed to
our grants, and the list of issue numbers and titles); `crossref-fetch` refreshes them (network). Output:
docs/zcg_replay/CROSSREF.md. A title is matched when the normalized titles are equal, one contains the other,
or they are at least 90 % similar; anything else is "not found", never guessed.
"""

from __future__ import annotations

import difflib
import json
import re
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "docs" / "zcg_replay" / "crossref_sources.json"
OUT = ROOT / "docs" / "zcg_replay" / "CROSSREF.md"
TRACKER_REPO = "oolu4236/zcash-grant-tracker"
ZCG_REPO = "ZcashCommunityGrants/zcashcommunitygrants"
UA = "zcg-crossref/1.0 (public data reader)"


def norm(s: str) -> str:
    s = re.sub(r"(?i)^\s*(grant application|grant proposal|application)\s*[-:\u2013\u2014]\s*", "", s or "")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def match_all(title: str, cands: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Every candidate with the best score (several issues can carry the same title), or [] below 90 %."""
    t = norm(title)
    best: list[dict[str, Any]] = []
    score = 0.0
    for c in cands:
        o = norm(c[key])
        if not o:
            continue
        r = 1.0 if o == t else (0.99 if min(len(o), len(t)) >= 12 and (o in t or t in o) else
                                difflib.SequenceMatcher(None, t, o).ratio())
        if r > score:
            best, score = [c], r
        elif r == score and best:
            best.append(c)
    return best if score >= 0.9 else []


def match(title: str, cands: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    m = match_all(title, cands, key)
    return m[0] if m else None


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed public hosts)
        return r.read()


def fetch(ours: list[dict[str, Any]], get=_get) -> dict[str, Any]:
    sha = json.loads(get(f"https://api.github.com/repos/{TRACKER_REPO}/commits/HEAD"))["sha"]
    raw = f"https://raw.githubusercontent.com/{TRACKER_REPO}/{sha}/data/"
    fin = json.loads(get(raw + "financials.json"))["grants"]["data"]
    health = json.loads(get(raw + "grant_health.json"))
    issues, page = [], 1
    while True:
        batch = json.loads(get(f"https://api.github.com/repos/{ZCG_REPO}/issues?state=all&per_page=100&page={page}"))
        issues += [{"n": i["number"], "t": i["title"]} for i in batch if "pull_request" not in i]
        if len(batch) < 100:
            break
        page += 1
    rows = [m for g in ours if (m := match(g["project"], fin, "grant"))]
    return {"tracker_commit": sha, "tracker_generated_at": health.get("generated_at"),
            "tracker_grants": rows, "tracker_stalled": health.get("stalled_grants", {}).get("grants", []),
            "tracker_stalled_threshold_days": health.get("stalled_grants", {}).get("threshold_days"),
            "zcg_issues": sorted(issues, key=lambda i: i["n"])}


def crossref(data: dict[str, Any], src: dict[str, Any]) -> list[dict[str, Any]]:
    from .zcg_replay import replay

    r = replay(data)
    out = []
    for g, c in r["rows"]:
        t = match(g["project"], src["tracker_grants"], "grant")
        st = match(g["project"], src["tracker_stalled"], "grant")
        iss = [i["n"] for i in match_all(g["project"], src["zcg_issues"], "t")]
        ours_flags = [f for f, on in (("milestone_overdue", c["milestone_overdue"]),
                                      ("paid_without_report", c["paid_without_report"])) if on]
        diffs = []
        if t:
            if t["milestones"] != len(g["milestones"]):
                diffs.append(f"milestones {len(g['milestones'])} here, {t['milestones']} in the tracker")
            if t["milestonesPaid"] != c["paid_milestones"]:
                diffs.append(f"paid {c['paid_milestones']} here, {t['milestonesPaid']} in the tracker")
        if st and "milestone_overdue" not in ours_flags:
            diffs.append("tracker: stalled; we: not overdue")
        if "milestone_overdue" in ours_flags and not st:
            diffs.append("we: overdue; tracker: not stalled")
        out.append({"project": g["project"], "status": g["status"]["value"], "milestones": len(g["milestones"]),
                    "paid": c["paid_milestones"], "ours": ours_flags,
                    "tracker": None if not t else {"milestones": t["milestones"], "paid": t["milestonesPaid"],
                                                   "status": t.get("status"), "last_paid": t.get("lastPaid")},
                    "stalled": None if not st else (st.get("note") or f"{st.get('days_since_payment')} days since payment"),
                    "issues": iss, "diffs": diffs})
    return out


def render(rows: list[dict[str, Any]], src: dict[str, Any]) -> str:
    n = len(rows)
    t_found = sum(1 for x in rows if x["tracker"])
    i_found = sum(1 for x in rows if x["issues"])
    same_ms = sum(1 for x in rows if x["tracker"] and x["tracker"]["milestones"] == x["milestones"])
    same_paid = sum(1 for x in rows if x["tracker"] and x["tracker"]["paid"] == x["paid"])
    stalled = [x for x in rows if x["stalled"]]
    od = [x for x in rows if "milestone_overdue" in x["ours"]]
    both = [x for x in stalled if "milestone_overdue" in x["ours"]]
    sha = src["tracker_commit"]
    lines = [
        "# Our ZCG replay next to the Grant Health Tracker and ZCG's GitHub",
        "",
        "Generated by `python -m tools zcg-replay crossref` from [grants.json](grants.json) and "
        "[crossref_sources.json](crossref_sources.json); no chain access.",
        "",
        f"- [Zcash Grant Health Tracker](https://github.com/{TRACKER_REPO}) at commit "
        f"[`{sha[:7]}`](https://github.com/{TRACKER_REPO}/tree/{sha}) (report of {(src.get('tracker_generated_at') or '?')[:10]}): "
        "a weekly automated report built from OpenZcash, GitHub issues and the forum. Same frame as ours: it lists "
        "questions (a grant with no payment for 60+ days is \"stalled\", which it says measures payment gaps, not "
        "productivity), not verdicts. Different inputs: OpenZcash payment records, where we read ZCG's own sheet and "
        "each grant's forum thread for report posts.",
        f"- [ZCG GitHub issues](https://github.com/{ZCG_REPO}/issues): {len(src['zcg_issues'])} issues read.",
        "",
        "## Summary",
        "",
        f"- Found in the tracker: {t_found} of {n}. Same milestone count: {same_ms}; same paid count: {same_paid}.",
        f"- Tracker \"stalled\" among our grants: {len(stalled)}; our `milestone_overdue`: {len(od)}; both: {len(both)}.",
        "  The two flags ask different questions: \"stalled\" counts days since the last payment, `milestone_overdue` "
        "compares an unpaid milestone's estimated date with the report posts in the grant's thread.",
        f"- GitHub issue found: {i_found} of {n}. Older grants were applied for on zcashgrants.org, before the GitHub "
        "process, so some have no issue.",
        "",
        "## Per grant",
        "",
        "| Project | GitHub issue | Milestones paid / total (ours) | Tracker | Tracker: stalled | Our flags | Differences |",
        "|---|---|---|---|---|---|---|",
    ]
    for x in rows:
        tr = x["tracker"]
        lines.append(
            f"| {x['project'].replace('|', '/')} | "
            + (", ".join(f"[#{i}](https://github.com/{ZCG_REPO}/issues/{i})" for i in x["issues"]) or "not found")
            + f" | {x['paid']}/{x['milestones']} | "
            + (f"{tr['paid']}/{tr['milestones']} ({tr['status']})" if tr else "not found")
            + f" | {x['stalled'] or '-'} | {', '.join(x['ours']) or '-'} | {'; '.join(x['diffs']) or 'same'} |")
    lines += ["", "Matching: normalized titles equal, one containing the other, or at least 90 % similar; several issues "
              "with the same title are all listed (a resubmitted application); "
              "otherwise \"not found\" (it may exist under another title)."]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    from .zcg_replay import DATA

    data = json.loads(DATA.read_text(encoding="utf-8"))
    if argv and argv[0] == "fetch":
        src = fetch(data["grants"])
        SOURCES.write_text(json.dumps(src, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{SOURCES}: tracker {src['tracker_commit'][:7]}, {len(src['zcg_issues'])} issues")
    src = json.loads(SOURCES.read_text(encoding="utf-8"))
    text = render(crossref(data, src), src)
    if "--check" in argv:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print(f"{OUT}: {'up to date' if same else 'out of date (run python -m tools zcg-replay crossref)'}")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"{OUT}: {len(data['grants'])} grants")
    return 0
