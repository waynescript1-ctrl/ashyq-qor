"""Zcash Community Grants, replayed through our rules: python -m tools zcg-replay [report|fetch]

Real, public grant data of Zcash Community Grants (ZCG) read by the same milestone rules this fund
applies to its own spends (core/governance.py, rule ``zip1016``). No chain access.

  report  (default)  read docs/zcg_replay/grants.json, run the checks, write docs/zcg_replay/REPORT.md
                     (--check: only say whether REPORT.md is up to date; --as-of YYYY-MM-DD)
  fetch              rebuild grants.json from the public sources (network): ZCG's public grant tracker
                     (Google Sheet, tabs "ZCG Grants" and "ZCG All Grants Tracking") and the grant threads
                     on forum.zcashcommunity.com (milestone reports). --limit N grants (default 40)

What the checks mean (our model, not ZCG's process):
  milestone_overdue     an unpaid milestone of an open grant whose estimated date in the tracker has passed
                        and for which no report was found by that date
  paid_without_report   milestone k+1 paid while no report of milestone k was found before that day
                        (core.governance._missing_report with days in place of block heights)
  decision days         from submission to the committee's decision, against a 30-day public review
  size vs quorum        a grant's size in ZEC next to the 420,000 ZEC a ZIP 1016 coinholder vote must reach
  model fit             core.governance.check_milestones: positive amounts adding up, at most 12 milestones

A report that our search did not find is "not found", never "missing": it may exist elsewhere.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import io
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "zcg_replay"
DATA = OUT_DIR / "grants.json"
REPORT = OUT_DIR / "REPORT.md"

SHEET_ID = "1FQ28rDCyRW0TiNxrm3rgD8ai2KGUsXAjPieQmI1kKKg"
GID_GRANTS = 803214474  # tab "ZCG Grants": one row per milestone
GID_TRACKING = 1164534734  # tab "ZCG All Grants Tracking": one row per application
GID_DASHBOARD = 135980745  # tab "ZCG Dashboard": the ZEC/USD price the tracker uses
FORUM = "https://forum.zcashcommunity.com"
SITE = "https://zcashcommunitygrants.org/"
QUORUM_ZEC = 420_000  # ZIP 1016: "a minimum of 420,000 ZEC ... MUST be voted"
REVIEW_DAYS = 30  # ZIP 1016: applications are public 30 days before a coinholder vote
APPROVED_FROM, APPROVED_TO = dt.date(2024, 1, 1), dt.date(2026, 12, 31)
USER_AGENT = "zcg-replay/1.0 (public data reader)"


def sheet_csv_url(gid: int) -> str:
    return f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={gid}"


def sheet_row_url(gid: int, row: int) -> str:
    """A link that opens the public tracker at that row (1-based, the header is row 1)."""
    return f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid={gid}&range=A{row}"


# --- parsing the tracker ------------------------------------------------------------------


def norm_title(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def parse_date(s: str) -> str | None:
    """' 26 Jan 2021' or '7/13/21' or '1/6/2021' -> '2021-01-26'; anything else -> None."""
    s = (s or "").strip()
    for fmt in ("%d %b %Y", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def parse_usd_cents(s: str) -> int | None:
    s = (s or "").strip().replace("$", "").replace(",", "")
    if not s:
        return None
    try:
        return round(float(s) * 100)
    except ValueError:
        return None


def parse_zec(s: str) -> float | None:
    s = (s or "").strip().replace(",", "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def _col(row: dict[str, str], prefix: str) -> str:
    """A column by the start of its header (the tracker's headers carry notes and line breaks)."""
    for k, v in row.items():
        if k and k.strip().lower().startswith(prefix.lower()):
            return (v or "").strip()
    return ""


def _rows(text: str) -> list[tuple[int, dict[str, str]]]:
    """(sheet row number, row) for every data row; the header is row 1."""
    return [(i + 2, r) for i, r in enumerate(csv.DictReader(io.StringIO(text)))]


def build_grants(grants_csv: str, tracking_csv: str, limit: int = 40,
                 approved_from: dt.date = APPROVED_FROM, approved_to: dt.date = APPROVED_TO) -> list[dict[str, Any]]:
    """Join the two tracker tabs by title: approved applications of the period that have milestone rows.

    Selection (fixed, so anyone gets the same list): every grant whose milestone rows say "Open", then the
    others by approved USD from the largest, until ``limit``. A title that appears twice in either tab
    within the period is skipped (the join would be ambiguous).
    """
    by_title: dict[str, list[tuple[int, dict[str, str]]]] = {}
    for n, r in _rows(grants_csv):
        if _col(r, "Project"):
            by_title.setdefault(norm_title(_col(r, "Project")), []).append((n, r))
    apps: dict[str, list[tuple[int, dict[str, str]]]] = {}
    for n, r in _rows(tracking_csv):
        if _col(r, "Grant Status") != "Approved":
            continue
        d = parse_date(_col(r, "Date Committee"))
        if d and approved_from <= dt.date.fromisoformat(d) <= approved_to:
            apps.setdefault(norm_title(_col(r, "Proposal Title")), []).append((n, r))
    out = []
    for key, found in apps.items():
        rows = by_title.get(key)
        if not rows or len(found) != 1:
            continue
        out.append(_grant(found[0], rows))
    open_ = [g for g in out if g["status"]["value"] == "Open"]
    rest = sorted((g for g in out if g["status"]["value"] != "Open"),
                  key=lambda g: (-(g["approved_usd_cents"]["value"] or 0), g["project"]))
    chosen = sorted(open_, key=lambda g: (g["approved"]["value"], g["project"]))[:limit]
    chosen += rest[: max(0, limit - len(chosen))]
    return sorted(chosen, key=lambda g: (g["approved"]["value"], g["project"]))


def _grant(app: tuple[int, dict[str, str]], rows: list[tuple[int, dict[str, str]]]) -> dict[str, Any]:
    tn, t = app
    t_src = sheet_row_url(GID_TRACKING, tn)
    first = rows[0][1]
    g_src = sheet_row_url(GID_GRANTS, rows[0][0])
    milestones = []
    for seq, (n, r) in enumerate(rows, 1):
        milestones.append({
            "seq": seq,
            "label": _col(r, "Milestone") or None,
            "amount_usd_cents": parse_usd_cents(_col(r, "Amount (USD)")),
            "paid": parse_date(_col(r, "Paid Out")),
            "estimate": parse_date(_col(r, "Estimate")),
            "zec_disbursed": parse_zec(_col(r, "ZEC Disbursed")),
            "usd_disbursed_cents": parse_usd_cents(_col(r, "USD Disbursed")),
            "row_status": _col(r, "Grant Status") or None,
            "source": sheet_row_url(GID_GRANTS, n),
            "report": None,
        })
    amounts = [m["amount_usd_cents"] for m in milestones]
    days = _col(t, "Decision Turnaround")
    forum = _col(t, "Forum Link") or None
    return {
        "project": _col(t, "Proposal Title").replace("\n", " ").strip(),
        "category": {"value": _col(first, "Category") or None, "source": g_src},
        "reporting_frequency": {"value": _col(first, "Reporting Frequency") or None, "source": g_src},
        "status": {"value": _grant_status(r for _, r in rows), "source": g_src},
        "submitted": {"value": parse_date(_col(t, "Date Submitted")), "source": t_src},
        "approved": {"value": parse_date(_col(t, "Date Committee")), "source": t_src},
        "decision_days": {"value": int(days) if re.fullmatch(r"-?\d+", days) else None, "source": t_src},
        "approved_usd_cents": {"value": sum(a for a in amounts if a is not None) if any(a is not None for a in amounts)
                               else None, "source": g_src},
        "application_url": _col(t, "Grant Platform Link") or None,
        "forum_url": forum,
        "milestones": milestones,
    }


def _grant_status(rows: Iterable[dict[str, str]]) -> str | None:
    statuses = [_col(r, "Grant Status") for r in rows]
    for s in ("Open", "Cancelled", "Completed"):
        if s in statuses:
            return s
    return statuses[0] if statuses else None


# --- milestone reports on the forum ---------------------------------------------------------

_REPORT_WORDS = re.compile(r"\b(complete[ds]?|completion|report|delivered|deliverables?|finished|achieved|update|done)\b",
                           re.I)
_MS = re.compile(r"milestones?\s*#?\s*(\d{1,2})(?:\s*(?:-|–|—|to|and|&|,)\s*#?\s*(\d{1,2}))?", re.I)


def milestone_numbers(text: str) -> set[int]:
    """Milestone numbers a post says it reports on: 'Milestone 3', 'Milestones 2–6', 'milestone 1 and 2'."""
    if not _REPORT_WORDS.search(text):
        return set()
    out: set[int] = set()
    for a, b in _MS.findall(text):
        lo, hi = int(a), int(b) if b else int(a)
        if lo <= hi <= lo + 24:
            out.update(range(lo, hi + 1))
        else:
            out.update({lo, hi})
    return out


def plain(cooked: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", cooked or ""))


def topic_id(url: str | None) -> int | None:
    m = re.search(r"/t/(?:[^/]+/)?(\d+)", url or "")
    return int(m.group(1)) if m else None


def find_reports(posts: list[dict[str, Any]], author: str, approved: str) -> dict[int, dict[str, str]]:
    """Earliest post per milestone number by the thread's author after the approval day.

    ``posts`` are Discourse posts ({topic_id, post_number, username, created_at, text}). Only the author of the
    grant thread counts (a team may post from other accounts: those reports are not found).
    """
    found: dict[int, dict[str, str]] = {}
    for p in sorted(posts, key=lambda p: p["created_at"]):
        day = p["created_at"][:10]
        if p.get("username") != author or day < approved or p.get("post_number") == 1:
            continue
        for n in milestone_numbers(p["text"]):
            found.setdefault(n, {"url": f"{FORUM}/t/{p['topic_id']}/{p['post_number']}", "date": day})
    return found


def attach_reports(grant: dict[str, Any], reports: dict[int, dict[str, str]]) -> None:
    """Match reports to milestones by their label number in the tracker (a label like '1.5' matches none)."""
    for m in grant["milestones"]:
        lab = m["label"] or ""
        if lab.isdigit() and int(lab) in reports:
            m["report"] = dict(reports[int(lab)], found_by="forum: post by the grant thread's author")


def _get(url: str) -> bytes:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/csv"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed public hosts)
        return r.read()


def forum_posts(tid: int, get: Callable[[str], bytes] = _get, pause: float = 1.0) -> tuple[str | None, list[dict]]:
    """(author of the thread, every post of topic ``tid``) from Discourse's public JSON."""
    d = json.loads(get(f"{FORUM}/t/{tid}.json"))
    posts = list(d["post_stream"]["posts"])
    have = {p["id"] for p in posts}
    rest = [i for i in d["post_stream"]["stream"] if i not in have]
    for i in range(0, len(rest), 20):
        time.sleep(pause)
        q = "&".join(f"post_ids[]={x}" for x in rest[i:i + 20])
        posts += json.loads(get(f"{FORUM}/t/{tid}/posts.json?{q}"))["post_stream"]["posts"]
    author = next((p["username"] for p in posts if p["post_number"] == 1), None)
    return author, [{"topic_id": tid, "post_number": p["post_number"], "username": p["username"],
                     "created_at": p["created_at"], "text": plain(p.get("cooked", ""))} for p in posts]


def fetch(limit: int, get: Callable[[str], bytes] = _get, pause: float = 1.0) -> dict[str, Any]:
    grants = build_grants(get(sheet_csv_url(GID_GRANTS)).decode("utf-8"),
                          get(sheet_csv_url(GID_TRACKING)).decode("utf-8"), limit)
    dash = list(csv.reader(io.StringIO(get(sheet_csv_url(GID_DASHBOARD)).decode("utf-8"))))
    price = next((parse_usd_cents(r[1]) for r in dash if r and r[0].strip().startswith("ZECUSD price")), None)
    block_time = next((r[1].strip() for r in dash if r and r[0].strip().startswith("Block time")), None)
    notes = []
    for g in grants:
        tid = topic_id(g["forum_url"])
        if not tid:
            continue
        time.sleep(pause)
        try:
            author, posts = forum_posts(tid, get, pause)
        except Exception as e:  # a removed or private thread: leave the reports unknown
            notes.append(f"{g['project']}: forum thread not read ({type(e).__name__})")
            continue
        if author and g["approved"]["value"]:
            attach_reports(g, find_reports(posts, author, g["approved"]["value"]))
    return {
        "as_of": dt.date.today().isoformat(),
        "sources": {
            "site": SITE,
            "tracker": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit",
            "grants_tab": sheet_csv_url(GID_GRANTS),
            "tracking_tab": sheet_csv_url(GID_TRACKING),
            "dashboard_tab": sheet_csv_url(GID_DASHBOARD),
            "forum": FORUM,
            "zip_1016": "https://zips.z.cash/zip-1016",
        },
        "tracker_block_time": block_time,
        "zec_usd_cents": {"value": price, "source": sheet_row_url(GID_DASHBOARD, 4)},
        "selection": (f"Applications with status Approved and a committee decision dated {APPROVED_FROM} to "
                      f"{APPROVED_TO} in 'ZCG All Grants Tracking', joined by title with their milestone rows in "
                      f"'ZCG Grants'; every grant still Open, then the others by approved USD, largest first, up to "
                      f"{limit}. Titles that appear twice are skipped."),
        "fetch_notes": notes,
        "grants": grants,
    }


# --- the checks ---------------------------------------------------------------------------


def _day(s: str) -> int:
    return dt.date.fromisoformat(s).toordinal()


def to_proposal_milestones(g: dict[str, Any]) -> list[dict[str, Any]]:
    """The grant's milestones in our model: amount in cents as the unit, the estimated date as the due day,
    and a found report as ``{"block_height": day}`` (days stand in for block heights)."""
    out = []
    for m in g["milestones"]:
        item: dict[str, Any] = {"title_kk": f"M{m['label'] or m['seq']}", "title_ru": f"M{m['label'] or m['seq']}",
                                "title_en": f"M{m['label'] or m['seq']}", "amount_zat": m["amount_usd_cents"] or 0}
        due = m["estimate"] or m["paid"]
        if due:
            item["due_height"] = _day(due)  # every milestone is a reporting point, as in ZIP 1016
        if m["report"]:
            item["report"] = {"block_height": _day(m["report"]["date"])}
        out.append(item)
    return out


def check_grant(g: dict[str, Any], as_of: str) -> dict[str, Any]:
    from core.governance import MAX_MILESTONES, _missing_report, check_milestones

    ms = to_proposal_milestones(g)
    fit = []
    try:
        check_milestones(ms and [{k: v for k, v in m.items() if k != "report"} for m in ms],
                         sum(m["amount_zat"] for m in ms))
    except ValueError as e:
        fit.append(str(e))
    if len(ms) > MAX_MILESTONES:
        fit[:] = [f"{len(ms)} milestones, our model allows at most {MAX_MILESTONES}"]
    zero = sum(1 for m in g["milestones"] if not m["amount_usd_cents"])
    paid_before_report, report_not_found = [], []
    for k, m in enumerate(g["milestones"][1:], 2):
        if not m["paid"] or not _missing_report(ms, k, _day(m["paid"])):
            continue
        prev = g["milestones"][k - 2]
        (paid_before_report if prev["report"] else report_not_found).append(f"M{m['label'] or m['seq']}")
    overdue = []
    if g["status"]["value"] == "Open":
        for m, item in zip(g["milestones"], ms):
            if m["paid"] or not m["estimate"]:
                continue
            rep = item.get("report")
            late = rep["block_height"] > item["due_height"] if rep else _day(as_of) > item["due_height"]
            if late:
                overdue.append({"milestone": f"M{m['label'] or m['seq']}", "estimate": m["estimate"],
                                "days_past": _day(as_of) - item["due_height"],
                                "amount_usd_cents": m["amount_usd_cents"]})
    paid = [m for m in g["milestones"] if m["paid"]]
    return {
        "paid_milestones": len(paid),
        "paid_usd_cents": sum(m["amount_usd_cents"] or 0 for m in paid),
        "paid_zec": round(sum(m["zec_disbursed"] or 0 for m in paid), 4),
        "reports_found": sum(1 for m in g["milestones"] if m["report"]),
        "paid_without_report": paid_before_report,
        "paid_report_not_found": report_not_found,
        "milestone_overdue": overdue,
        "zero_amount_milestones": zero,
        "model_fit": fit,
        "early_decision": g["decision_days"]["value"] is not None and g["decision_days"]["value"] < REVIEW_DAYS,
    }


def replay(data: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
    as_of = as_of or data["as_of"]
    price = (data.get("zec_usd_cents") or {}).get("value")
    rows = []
    for g in data["grants"]:
        c = check_grant(g, as_of)
        usd = g["approved_usd_cents"]["value"]
        c["size_zec"] = round(usd / price, 1) if usd and price else None
        rows.append((g, c))
    days = sorted(g["decision_days"]["value"] for g in data["grants"] if g["decision_days"]["value"] is not None)
    return {"as_of": as_of, "rows": rows, "decision_days": days, "price_cents": price}


# --- the report ---------------------------------------------------------------------------


def _usd(cents: int | None) -> str:
    return "unknown" if cents is None else f"${cents / 100:,.0f}"


def _cell(s: Any) -> str:
    return str(s).replace("|", "/").replace("\n", " ").strip()


def _median(xs: list[int]) -> float | None:
    if not xs:
        return None
    m = len(xs) // 2
    return float(xs[m]) if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def render(data: dict[str, Any], r: dict[str, Any]) -> str:
    rows = r["rows"]
    n = len(rows)
    ms_total = sum(len(g["milestones"]) for g, _ in rows)
    paid_ms = sum(c["paid_milestones"] for _, c in rows)
    approved = sum(g["approved_usd_cents"]["value"] or 0 for g, _ in rows)
    paid_usd = sum(c["paid_usd_cents"] for _, c in rows)
    paid_zec = sum(c["paid_zec"] for _, c in rows)
    reps = sum(c["reports_found"] for _, c in rows)
    pwr = [(g, c) for g, c in rows if c["paid_without_report"]]
    pnf = sum(len(c["paid_report_not_found"]) for _, c in rows)
    pnf_grants = sum(1 for _, c in rows if c["paid_report_not_found"])
    od = [(g, c) for g, c in rows if c["milestone_overdue"]]
    od_ms = sum(len(c["milestone_overdue"]) for _, c in od)
    od_usd = sum(o["amount_usd_cents"] or 0 for _, c in od for o in c["milestone_overdue"])
    status: dict[str, int] = {}
    for g, _ in rows:
        status[g["status"]["value"] or "unknown"] = status.get(g["status"]["value"] or "unknown", 0) + 1
    days = r["decision_days"]
    early = sum(1 for _, c in rows if c["early_decision"])
    fit = [(g, c) for g, c in rows if c["model_fit"]]
    zero = sum(c["zero_amount_milestones"] for _, c in rows)
    sizes = [c["size_zec"] for _, c in rows if c["size_zec"]]
    price = r["price_cents"]
    s = data["sources"]
    out = [
        "# Zcash Community Grants, read by our rules",
        "",
        f"Public data as of {r['as_of']} (tracker dashboard block time: {data.get('tracker_block_time') or 'unknown'}). "
        f"Generated by `python -m tools zcg-replay` from [grants.json](grants.json); no chain access. "
        "Our rules are a model, not ZCG's process: ZCG is a committee that approves grants and pays milestones "
        "on its own terms; the coinholder vote, the 30-day review and the 420,000 ZEC participation are rules of "
        "ZIP 1016, which this fund's `zip1016` rule follows.",
        "",
        "## Sources",
        "",
        f"- ZCG public grant tracker (linked from [zcashcommunitygrants.org]({s['site']})): [the sheet]({s['tracker']}); "
        f"tab \"ZCG Grants\" (milestones, amounts, payout dates, estimates) and tab \"ZCG All Grants Tracking\" "
        f"(submission and decision dates, forum links). Every value in grants.json carries the link to its row.",
        f"- Milestone reports: posts in each grant's thread on [the Zcash forum]({s['forum']}), public JSON.",
        f"- Rules: [ZIP 1016]({s['zip_1016']}); ours in core/governance.py and docs/GOVERNANCE_FIT.md.",
        f"- Selection: {data['selection']}",
        "",
        "## Totals",
        "",
        "| | |",
        "|---|---|",
        f"| Grants | {n} ({', '.join(f'{k} {v}' for k, v in sorted(status.items()))}) |",
        f"| Approved (sum of milestone amounts) | {_usd(approved)} |",
        f"| Milestones | {ms_total}, of them paid {paid_ms} |",
        f"| Paid | {_usd(paid_usd)} in milestone amounts, {paid_zec:,.2f} ZEC disbursed |",
        f"| Milestone reports found on the forum | {reps} of {ms_total} milestones |",
        f"| Decision time (submission to decision) | median {_median(days)} days, range {days[0] if days else '-'} to "
        f"{days[-1] if days else '-'}; {early} of {n} under {REVIEW_DAYS} days |",
        f"| Grant size at the tracker's ZEC price (${(price or 0) / 100:,.2f}) | "
        + (f"{min(sizes):,.1f} to {max(sizes):,.1f} ZEC |" if sizes else "unknown |"),
        "",
        "## What our rules would show",
        "",
        f"- **milestone_overdue**: {od_ms} unpaid milestones in {len(od)} open grants ({_usd(od_usd)}) are past the "
        "estimated date in the tracker with no report found by then. An estimate in the tracker is a plan, not a "
        "deadline the grantee agreed to, and it may simply not have been updated.",
        f"- **paid_without_report**: {sum(len(c['paid_without_report']) for _, c in pwr)} payouts in {len(pwr)} grants "
        "came on or before the day of the earliest forum post we found reporting the previous milestone. "
        f"For {pnf} more payouts in {pnf_grants} grants we found no report of the previous milestone at all: the "
        "report may be elsewhere (GitHub, a call, a post by a teammate, a monthly update without the word "
        "\"milestone\"), so this is a gap in our search, not a finding about the grant.",
        f"- **review window**: {early} of {n} decisions came less than {REVIEW_DAYS} days after submission. Under "
        "ZIP 1016's coinholder process an application is public for 30 days before the vote; ZCG's committee "
        "process has no such rule, so this only shows how the two processes differ in time.",
        f"- **size vs quorum**: every grant here is far smaller than the 420,000 ZEC a ZIP 1016 vote must reach "
        f"(largest {max(sizes):,.1f} ZEC). A per-grant coinholder vote would ask many times the grant's size to "
        "take part; ZIP 1016 votes on a round of grants, not one at a time." if sizes else
        "- **size vs quorum**: unknown (no price).",
        f"- **model fit**: {len(fit)} grants do not fit our milestone model as is ({zero} milestones carry $0 in the "
        "tracker, an amount not yet set; some grants have more than 12 monthly milestones). Nothing was paid "
        "against a $0 row; it means our model would need the amount fixed first.",
        "",
        "## Per grant",
        "",
        "| Approved | Project | Status | USD approved | Paid (milestones) | ZEC paid | Reports found | Decision days | "
        "Flags |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for g, c in rows:
        flags = []
        if c["milestone_overdue"]:
            flags.append("milestone_overdue " + ", ".join(f"{o['milestone']} (+{o['days_past']}d)"
                                                         for o in c["milestone_overdue"]))
        if c["paid_without_report"]:
            flags.append("paid_without_report " + ", ".join(c["paid_without_report"]))
        if c["paid_report_not_found"]:
            flags.append(f"report not found before {len(c['paid_report_not_found'])} payouts")
        if c["model_fit"]:
            flags.append("model fit: " + c["model_fit"][0])
        name = f"[{_cell(g['project'])}]({g['forum_url']})" if g["forum_url"] else _cell(g["project"])
        out.append(f"| {g['approved']['value']} | {name} | {g['status']['value']} | "
                   f"{_usd(g['approved_usd_cents']['value'])} | {_usd(c['paid_usd_cents'])} "
                   f"({c['paid_milestones']}/{len(g['milestones'])}) | {c['paid_zec']:,.2f} | "
                   f"{c['reports_found']} | {g['decision_days']['value'] if g['decision_days']['value'] is not None else 'unknown'} | "
                   f"{'; '.join(flags) or '-'} |")
    out += [
        "",
        "## What these rules cannot judge",
        "",
        "- Whether the work was done or done well. A found post says a milestone was reported, not that it was met.",
        "- Off-chain context: committee minutes, calls, private agreements on dates, changed scope, a milestone "
        "split or merged after approval. The tracker's estimates are not agreed deadlines.",
        "- Reports outside the grant's forum thread or by another account than the thread's author.",
        "- Who received the money: ZCG pays to addresses we do not see here, and our checks use no chain data.",
        "- The ZEC/USD conversion of each payout beyond what the tracker states.",
        "",
        "## Caveats",
        "",
        f"- Public data as of {r['as_of']}; dates are those the tracker states (decision dates as entered after "
        "committee meetings), not dates of on-chain transactions.",
        "- Our rules are a model, not ZCG's process. They were written for a fund whose spends and reports are "
        "pinned on chain in memos; here days stand in for block heights and a forum post for a pinned report.",
        "- \"Not found\" means our search did not find it. If a value is unknown it is null in grants.json, never guessed.",
        f"- {n} grants out of the tracker's list, chosen by the fixed rule above; not a sample of quality.",
    ]
    if data.get("fetch_notes"):
        out += ["", "Fetch notes:", ""] + [f"- {x}" for x in data["fetch_notes"]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools zcg-replay", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", nargs="?", default="report", choices=["report", "fetch"])
    ap.add_argument("--data", default=str(DATA), help="grants file (default docs/zcg_replay/grants.json)")
    ap.add_argument("--out", default=str(REPORT), help="report file (default docs/zcg_replay/REPORT.md)")
    ap.add_argument("--as-of", help="judge overdue milestones on this day (default: the data's as_of)")
    ap.add_argument("--limit", type=int, default=40, help="fetch: how many grants (default 40)")
    ap.add_argument("--check", action="store_true", help="report: only say whether the report is up to date")
    a = ap.parse_args(argv)
    from .report import safe_stdout

    safe_stdout()
    data_path, out_path = Path(a.data), Path(a.out)
    if a.action == "fetch":
        data = fetch(a.limit)
        data_path.parent.mkdir(parents=True, exist_ok=True)
        data_path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"{data_path}: {len(data['grants'])} grants")
    data = json.loads(data_path.read_text(encoding="utf-8"))
    text = render(data, replay(data, a.as_of))
    if a.check:
        same = out_path.exists() and out_path.read_text(encoding="utf-8") == text
        print(f"{out_path}: {'up to date' if same else 'out of date (run python -m tools zcg-replay)'}")
        return 0 if same else 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{out_path}: {len(data['grants'])} grants")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
