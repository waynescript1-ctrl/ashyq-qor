"""Zcash Community Grants, replayed through our rules: python -m tools zcg-replay [report|fetch]

Real, public grant data of Zcash Community Grants (ZCG) read by the same milestone rules this fund
applies to its own spends (core/governance.py, rule ``zip1016``). No chain access.

  report  (default)  read docs/zcg_replay/grants.json, run the checks, write docs/zcg_replay/REPORT.md
                     (--check: only say whether REPORT.md is up to date; --as-of YYYY-MM-DD)
  crossref           docs/zcg_replay/CROSSREF.md: our grants next to the Grant Health Tracker and ZCG's GitHub issues
                     (crossref-fetch: refresh docs/zcg_replay/crossref_sources.json; --check)
  fetch              rebuild grants.json from the public sources (network): ZCG's public grant tracker
                     (Google Sheet, tabs "ZCG Grants" and "ZCG All Grants Tracking") and the grant threads
                     on forum.zcashcommunity.com (milestone reports). --limit N grants (default 40)

What the checks mean (our model, not ZCG's process):
  milestone_overdue     an unpaid milestone of an open grant whose estimated date in the tracker has passed,
                        with no report post since the last payout by that date
  paid_without_report   a payout with no report post since the previous payout day (payouts in date order,
                        the first one is not checked; core.governance._missing_report with days for heights)

A "report post" is a post by the author of the grant's forum thread, after the approval day, of at least
200 characters that says report, update, progress or milestone. Grants report monthly, per milestone or
in other threads, and labels in the tracker are not always in payout order, so a report is matched to the
payout window it falls in, not to a milestone number.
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
        "report_posts": None,  # filled by fetch from the forum; None = not read, [] = read, none found
        "milestones": milestones,
    }


def _grant_status(rows: Iterable[dict[str, str]]) -> str | None:
    statuses = [_col(r, "Grant Status") for r in rows]
    for s in ("Open", "Cancelled", "Completed"):
        if s in statuses:
            return s
    return statuses[0] if statuses else None


# --- milestone reports on the forum ---------------------------------------------------------

_REPORT_WORDS = re.compile(r"\b(reports?|updates?|progress|milestones?)\b", re.I)
REPORT_MIN_CHARS = 200


def is_report_post(text: str) -> bool:
    """A post that reads like a report: at least REPORT_MIN_CHARS of text naming a report, update, progress or a
    milestone. It says nothing about the report's quality."""
    t = re.sub(r"\s+", " ", text or "").strip()
    return len(t) >= REPORT_MIN_CHARS and bool(_REPORT_WORDS.search(t))


def plain(cooked: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", cooked or ""))


def topic_id(url: str | None) -> int | None:
    m = re.search(r"/t/(?:[^/]+/)?(\d+)", url or "")
    return int(m.group(1)) if m else None


def find_reports(posts: list[dict[str, Any]], author: str, approved: str) -> list[dict[str, str]]:
    """Report posts ({url, date}, by date) of the thread's author on or after the approval day.

    ``posts`` are Discourse posts ({topic_id, post_number, username, created_at, text}). Only the author of the
    grant thread counts (a team may post from other accounts: those reports are not found). No usernames or
    texts are kept, only the link and the day.
    """
    out = []
    for p in sorted(posts, key=lambda p: (p["created_at"], p["post_number"])):
        day = p["created_at"][:10]
        if p.get("username") != author or day < approved or p.get("post_number") == 1:
            continue
        if is_report_post(p["text"]):
            out.append({"url": f"{FORUM}/t/{p['topic_id']}/{p['post_number']}", "date": day})
    return out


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
            g["report_posts"] = find_reports(posts, author, g["approved"]["value"])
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


def label(m: dict[str, Any]) -> str:
    lab = m["label"] or str(m["seq"])
    return f"M{lab}" if re.fullmatch(r"[\d.]+", lab) else lab


def _first_after(reports: list[dict[str, str]], day: int) -> int | None:
    """The day of the first report post after ``day``."""
    return next((_day(r["date"]) for r in reports if _day(r["date"]) > day), None)


def payout_windows(g: dict[str, Any]) -> list[dict[str, Any]]:
    """Payout days in order as our milestones: one per distinct day, ``due_height`` = 2 * day, and the report of
    that window = the first report post after it, at height 2 * its day. A payout of window i + 1 is then looked at
    by core.governance._missing_report at height 2 * day + 1: a report posted on the payout day counts as before it
    (a day is much coarser than a block)."""
    reports = g.get("report_posts") or []
    days = sorted({_day(m["paid"]) for m in g["milestones"] if m["paid"]})
    out = []
    for d in days:
        item: dict[str, Any] = {"day": d, "due_height": 2 * d}
        r = _first_after(reports, d)
        if r is not None:
            item["report"] = {"block_height": 2 * r}
        out.append(item)
    return out


def check_grant(g: dict[str, Any], as_of: str) -> dict[str, Any]:
    from core.governance import MAX_MILESTONES, _missing_report, check_milestones

    model = [{"title_kk": label(m), "title_ru": label(m), "title_en": label(m), "amount_zat": m["amount_usd_cents"] or 0}
             for m in g["milestones"]]
    fit = []
    try:
        check_milestones(model, sum(m["amount_zat"] for m in model))
    except ValueError as e:
        fit.append(str(e))
    if len(model) > MAX_MILESTONES:
        fit[:] = [f"{len(model)} milestones, our model allows at most {MAX_MILESTONES}"]
    zero = sum(1 for m in g["milestones"] if not m["amount_usd_cents"])
    reports = g.get("report_posts")
    judged = reports is not None
    windows = payout_windows(g)
    flagged_days = {w["day"] for i, w in enumerate(windows[1:], 2)
                    if judged and _missing_report(windows, i, w["due_height"] + 1)}
    no_report = [label(m) for m in g["milestones"] if m["paid"] and _day(m["paid"]) in flagged_days]
    overdue = []
    if g["status"]["value"] == "Open" and judged:
        start = windows[-1]["day"] if windows else _day(g["approved"]["value"]) - 1
        rep = _first_after(reports, start)
        for m in g["milestones"]:
            if m["paid"] or not m["estimate"]:
                continue
            due = _day(m["estimate"])
            if (rep > due) if rep is not None else _day(as_of) > due:  # the rule of core.governance.tally_all
                overdue.append({"milestone": label(m), "estimate": m["estimate"], "days_past": _day(as_of) - due,
                                "amount_usd_cents": m["amount_usd_cents"]})
    paid = [m for m in g["milestones"] if m["paid"]]
    return {
        "paid_milestones": len(paid),
        "paid_usd_cents": sum(m["amount_usd_cents"] or 0 for m in paid),
        "paid_zec": round(sum(m["zec_disbursed"] or 0 for m in paid), 4),
        "reports_found": len(reports) if judged else None,
        "payouts_checked": max(0, len(windows) - 1) if judged else 0,
        "paid_without_report": no_report,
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


def totals(r: dict[str, Any]) -> dict[str, Any]:
    """The sums the report and the web page (#/zcg) both show."""
    rows = r["rows"]
    pwr = [(g, c) for g, c in rows if c["paid_without_report"]]
    od = [(g, c) for g, c in rows if c["milestone_overdue"]]
    status: dict[str, int] = {}
    for g, _ in rows:
        status[g["status"]["value"] or "unknown"] = status.get(g["status"]["value"] or "unknown", 0) + 1
    return {
        "grants": len(rows),
        "status": dict(sorted(status.items())),
        "milestones": sum(len(g["milestones"]) for g, _ in rows),
        "paid_milestones": sum(c["paid_milestones"] for _, c in rows),
        "approved_usd_cents": sum(g["approved_usd_cents"]["value"] or 0 for g, _ in rows),
        "paid_usd_cents": sum(c["paid_usd_cents"] for _, c in rows),
        "paid_zec": sum(c["paid_zec"] for _, c in rows),
        "report_posts": sum(c["reports_found"] or 0 for _, c in rows),
        "threads_read": sum(1 for _, c in rows if c["reports_found"] is not None),
        "grants_with_reports": sum(1 for _, c in rows if c["reports_found"]),
        "payouts_checked": sum(c["payouts_checked"] for _, c in rows),
        "pwr_grants": len(pwr),
        "pwr_days": sum(len({m["paid"] for m in g["milestones"] if label(m) in c["paid_without_report"] and m["paid"]})
                        for g, c in pwr),
        "paid_usd_only": sum(1 for g, _ in rows for m in g["milestones"] if m["paid"] and not m["zec_disbursed"]),
        "overdue_grants": len(od),
        "overdue_milestones": sum(len(c["milestone_overdue"]) for _, c in od),
        "overdue_usd_cents": sum(o["amount_usd_cents"] or 0 for _, c in od for o in c["milestone_overdue"]),
        "early": sum(1 for _, c in rows if c["early_decision"]),
        "fit_grants": sum(1 for _, c in rows if c["model_fit"]),
        "zero_amount_milestones": sum(c["zero_amount_milestones"] for _, c in rows),
        "sizes_zec": [c["size_zec"] for _, c in rows if c["size_zec"]],
    }


def page_json(data: dict[str, Any], as_of: str | None = None) -> dict[str, Any]:
    """What the web page #/zcg shows (served at /api/zcg, frozen into the static snapshot): the totals, the rule
    results and one row per grant. Values only; every sentence is in the page's own kk / ru / en strings."""
    r = replay(data, as_of)
    tot = totals(r)
    days = r["decision_days"]
    sizes = tot.pop("sizes_zec")
    grants = []
    for g, c in r["rows"]:
        flags = [f for f, on in (("milestone_overdue", c["milestone_overdue"]),
                                 ("paid_without_report", c["paid_without_report"]),
                                 ("early_decision", c["early_decision"]), ("model_fit", c["model_fit"])) if on]
        grants.append({
            "project": g["project"], "forum_url": g["forum_url"], "status": g["status"]["value"],
            "approved": g["approved"]["value"], "decision_days": g["decision_days"]["value"],
            "approved_usd_cents": g["approved_usd_cents"]["value"], "paid_usd_cents": c["paid_usd_cents"],
            "milestones": len(g["milestones"]), "paid_milestones": c["paid_milestones"], "paid_zec": c["paid_zec"],
            "report_posts": c["reports_found"], "size_zec": c["size_zec"], "flags": flags,
            "overdue": [{"milestone": o["milestone"], "days_past": o["days_past"]} for o in c["milestone_overdue"]],
            "paid_without_report": c["paid_without_report"], "model_fit": c["model_fit"][:1],
        })
    s = data.get("sources") or {}
    return {
        "as_of": r["as_of"], "tracker_block_time": data.get("tracker_block_time"),
        "sources": {k: s.get(k) for k in ("site", "tracker", "forum", "zip_1016")},
        "zec_usd_cents": r["price_cents"], "quorum_zec": QUORUM_ZEC, "review_days": REVIEW_DAYS,
        "totals": {**tot, "decision_median": _median(days), "decision_min": days[0] if days else None,
                   "decision_max": days[-1] if days else None,
                   "size_min_zec": min(sizes) if sizes else None, "size_max_zec": max(sizes) if sizes else None},
        "grants": grants,
    }


def render(data: dict[str, Any], r: dict[str, Any]) -> str:
    rows = r["rows"]
    tot = totals(r)
    n = tot["grants"]
    ms_total, paid_ms = tot["milestones"], tot["paid_milestones"]
    approved, paid_usd, paid_zec = tot["approved_usd_cents"], tot["paid_usd_cents"], tot["paid_zec"]
    reps, read, with_reps = tot["report_posts"], tot["threads_read"], tot["grants_with_reports"]
    checked, pwr_days, usd_only = tot["payouts_checked"], tot["pwr_days"], tot["paid_usd_only"]
    od_ms, od_usd = tot["overdue_milestones"], tot["overdue_usd_cents"]
    status = tot["status"]
    days = r["decision_days"]
    early, zero, sizes = tot["early"], tot["zero_amount_milestones"], tot["sizes_zec"]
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
        "- Row by row next to the Zcash Grant Health Tracker and each grant's GitHub issue: [CROSSREF.md](CROSSREF.md).",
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
        f"| Paid without a ZEC amount in the tracker | {usd_only} milestones (paid in USD or not stated) |",
        f"| Forum threads read | {read} of {n}; report posts found: {reps}, in {with_reps} grants |",
        f"| Decision time (submission to decision) | median {_median(days)} days, range {days[0] if days else '-'} to "
        f"{days[-1] if days else '-'}; {early} of {n} under {REVIEW_DAYS} days |",
        f"| Grant size at the tracker's ZEC price (${(price or 0) / 100:,.2f}) | "
        + (f"{min(sizes):,.1f} to {max(sizes):,.1f} ZEC |" if sizes else "unknown |"),
        "",
        "## What our rules would show",
        "",
        f"- **milestone_overdue**: {od_ms} unpaid milestones in {tot['overdue_grants']} open grants ({_usd(od_usd)}) are past the "
        "estimated date in the tracker with no report post found since the last payout by that date. An estimate "
        "in the tracker is a plan, not a deadline the grantee agreed to, and it may simply not have been updated.",
        f"- **paid_without_report**: of {checked} payout days we could check (every payout day after a grant's "
        f"first), {pwr_days} in {tot['pwr_grants']} grants had no report post in the grant's thread since the previous "
        "payout day. This is what our rule would flag, and it is a limit of our search as much as of the record: "
        "the report may be in another thread, on GitHub, in a call or from a teammate's account.",
        f"- **review window**: {early} of {n} decisions came less than {REVIEW_DAYS} days after submission. Under "
        "ZIP 1016's coinholder process an application is public for 30 days before the vote; ZCG's committee "
        "process has no such rule, so this only shows how the two processes differ in time.",
        f"- **size vs quorum**: every grant here is far smaller than the 420,000 ZEC a ZIP 1016 vote must reach "
        f"(largest {max(sizes):,.1f} ZEC). A per-grant coinholder vote would ask many times the grant's size to "
        "take part; ZIP 1016 votes on a round of grants, not one at a time." if sizes else
        "- **size vs quorum**: unknown (no price).",
        f"- **model fit**: {tot['fit_grants']} grants do not fit our milestone model as is ({zero} milestones carry $0 in the "
        "tracker, an amount not yet set; some grants have more than 12 monthly milestones). Nothing was paid "
        "against a $0 row; it means our model would need the amount fixed first.",
        "",
        "## Per grant",
        "",
        "| Approved | Project | Status | USD approved | Paid (milestones) | ZEC paid | Report posts | Decision days | "
        "Flags |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for g, c in rows:
        flags = []
        if c["milestone_overdue"]:
            flags.append("milestone_overdue " + ", ".join(f"{o['milestone']} (+{o['days_past']}d)"
                                                         for o in c["milestone_overdue"]))
        if c["paid_without_report"]:
            pw = c["paid_without_report"]
            flags.append("paid_without_report " + (", ".join(pw) if len(pw) <= 4 else f"{len(pw)} milestones"))
        if c["reports_found"] is None:
            flags.append("forum thread not read")
        if c["model_fit"]:
            flags.append("model fit: " + c["model_fit"][0])
        name = f"[{_cell(g['project'])}]({g['forum_url']})" if g["forum_url"] else _cell(g["project"])
        out.append(f"| {g['approved']['value']} | {name} | {g['status']['value']} | "
                   f"{_usd(g['approved_usd_cents']['value'])} | {_usd(c['paid_usd_cents'])} "
                   f"({c['paid_milestones']}/{len(g['milestones'])}) | {c['paid_zec']:,.2f} | "
                   f"{'unknown' if c['reports_found'] is None else c['reports_found']} | {g['decision_days']['value'] if g['decision_days']['value'] is not None else 'unknown'} | "
                   f"{'; '.join(flags) or '-'} |")
    out += [
        "",
        "## What these rules cannot judge",
        "",
        "- Whether the work was done or done well. A report post is a post that reads like a report (at least "
        f"{REPORT_MIN_CHARS} characters naming a report, update, progress or milestone); it says something was "
        "reported, not that a milestone was met.",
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
        "pinned on chain in memos; here days stand in for block heights and a forum post for a pinned report. "
        "Payouts are taken in date order (the tracker's milestone order is not always the payout order), payouts "
        "on the same day form one window, and a report posted on the payout day counts as before it.",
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
    raw = sys.argv[1:] if argv is None else argv
    if raw and raw[0] in ("crossref", "crossref-fetch"):
        from .zcg_crossref import main as crossref_main

        return crossref_main(["fetch"] * (raw[0] == "crossref-fetch") + raw[1:])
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
