"""python -m tools retally [--export F] [--fund-file F] [--published F] [--json]

A second, separate count of the club vote of live run 6 (docs/LIVE_RUN_6.md), compared with what the
page publishes (docs/club/live.json).

This file imports nothing from the project: no core.governance (the tally the app and the audit use),
no core.memo, no core.votekey, no core.audit, no tools.club. It reads the same inputs as
``python -m tools club live`` (the export docs/runs/live-run-6.export.json and the fund file
docs/runs/live-run-6.fund.json) and re-derives every number from the rules as the docs state them:

  * the export's rows are hashed again (canonical JSON) and must give its ``rows_sha256``;
  * memos are split by "|" (AQ1|slug|CODE|text is dues, AQ1|slug|VOTE|P<id>|CODE|choice|<level>.<key>
    a vote, AQ1|slug|PROP|P<id>|<sha256> the fund pinning a proposal's text);
  * a vote key is checked from its definition: step(k) = crockford(sha256("AQ1-vote-step|" + k)[:10]),
    step^level(key) must give the base key whose pbkdf2_sha256(base, "AQ1-donor-code", 100000, 5) is the code;
  * per code and block only the highest level above every earlier level counts (copies are stale);
  * a vote's weight is the code's confirmed dues to the proposal's campaign at or below its deadline;
    a later vote of the same code on the same proposal replaces the earlier one;
  * approved when the yes weight is above the no weight and the text was pinned (first pin, same sha256,
    at or below the deadline); one member one vote is counted from the same ballots;
  * the budget is the dues times the club's share, split from the top by yes weight
    (only approved lines, each whole or not at all).

PASS when every recomputed number equals the published one. Exit 0 PASS, 1 FAIL.
Scope: the rules the club round uses. Delegation, secret ballots, ZIP 1016 rules, vote caps and the
9th check symbol of a donor code are not re-implemented here; a round that used them would not match
and would say FAIL, never a quiet PASS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
EXPORT = ROOT / "docs" / "runs" / "live-run-6.export.json"
FUND = ROOT / "docs" / "runs" / "live-run-6.fund.json"
PUBLISHED = ROOT / "docs" / "club" / "live.json"

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_RE = re.compile(rf"^[{ALPHABET}]{{8}}$")
KEY_RE = re.compile(rf"^([0-9]{{1,2}})\.([{ALPHABET}]{{16}})$")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
PID_RE = re.compile(r"^[Pp]([0-9]{1,9})$")
CHAIN_LEN = 64
TYPO = str.maketrans({"I": "1", "L": "1", "O": "0", "-": None, " ": None})
OPTIONAL = ("quorum_bps", "disclosure_kk", "disclosure_ru", "disclosure_en", "milestones", "recipient_codes",
            "conflicted_codes", "arguments")


# --- the vote key, from its definition -------------------------------------------------------------

def b32(data: bytes) -> str:
    n, bits = int.from_bytes(data, "big"), len(data) * 8
    return "".join(ALPHABET[(n >> (bits - 5 * (i + 1))) & 31] for i in range(bits // 5))


def key_step(k: str) -> str:
    return b32(hashlib.sha256(b"AQ1-vote-step|" + k.encode("ascii")).digest()[:10])


_codes: dict[str, str] = {}


def code_of(base: str) -> str:
    if base not in _codes:
        _codes[base] = b32(hashlib.pbkdf2_hmac("sha256", base.encode("ascii"), b"AQ1-donor-code", 100_000, dklen=5))
    return _codes[base]


def key_ok(key: str, level: int, code: str) -> bool:
    if not 0 <= level <= CHAIN_LEN:
        return False
    for _ in range(level):
        key = key_step(key)
    return code_of(key) == code


# --- the inputs ------------------------------------------------------------------------------------

def rows_digest(rows: list[dict[str, Any]]) -> str:
    return hashlib.sha256((json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode()).hexdigest()


def text_digest(p: dict[str, Any]) -> str:
    doc = {k: v for k, v in p.items() if k != "created_at"}
    for k in OPTIONAL:
        if not doc.get(k):
            doc.pop(k, None)
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def norm_code(s: str) -> str | None:
    c = s.strip().upper().translate(TYPO)
    return c if CODE_RE.match(c) else None


def read_memo(raw: str) -> dict[str, Any] | None:
    """{"kind": "dues"|"vote"|"pin"|"out", ...} or None for anything else."""
    parts = [x.strip() for x in (raw or "").strip().split("|")]
    if len(parts) < 3 or parts[0].upper() != "AQ1":
        return None
    slug, mark, rest = parts[1].lower(), parts[2].upper(), parts[3:]
    if mark == "VOTE":
        if len(rest) != 4 or not (pid := PID_RE.match(rest[0])) or not (code := norm_code(rest[1])):
            return None
        choice = {"for": "yes", "against": "no"}.get(rest[2].lower(), rest[2].lower())
        level, _, k = rest[3].partition(".")
        key = KEY_RE.match(f"{level}.{k.upper().translate(TYPO)}")
        if choice not in ("yes", "no", "abstain") or not key:
            return None
        return {"kind": "vote", "slug": slug, "pid": int(pid.group(1)), "code": code, "choice": choice,
                "level": int(key.group(1)), "key": key.group(2)}
    if mark == "PROP":
        if len(rest) != 2 or not (pid := PID_RE.match(rest[0])) or not DIGEST_RE.match(rest[1]):
            return None
        return {"kind": "pin", "slug": slug, "pid": int(pid.group(1)), "digest": rest[1]}
    if mark in ("OUT", "DELEG", "VETO", "RPT"):
        return {"kind": mark.lower(), "slug": slug}
    code = norm_code(parts[2])
    return {"kind": "dues", "slug": slug, "code": code} if code else None


# --- the count -------------------------------------------------------------------------------------

def recount(export: dict[str, Any], fund: dict[str, Any]) -> dict[str, Any]:
    club = fund.get("club") or {}
    slug, bps = club.get("slug"), int(club.get("budget_bps", 7500))
    if not slug:
        raise ValueError("the fund file names no club")
    tip = int(export["tip_height"])
    seen: set[tuple[str, str]] = set()
    rows = []
    for r in sorted(export["rows"], key=lambda r: (r.get("block_height") or 1 << 62, r["txid"])):
        if (r["txid"], r["direction"]) in seen:
            continue  # the same transaction listed twice counts once
        seen.add((r["txid"], r["direction"]))
        h = r.get("block_height")
        if h is None or h > tip:
            continue  # not mined at the export's tip
        rows.append((r, read_memo(r.get("memo_raw", ""))))

    def dues(campaign: str, upto: int | None = None) -> dict[str, int]:
        out: dict[str, int] = {}
        for r, m in rows:
            if r["direction"] == "in" and m and m["kind"] == "dues" and m["slug"] == campaign and \
                    (upto is None or r["block_height"] <= upto):
                out[m["code"]] = out.get(m["code"], 0) + int(r["amount_zat"])
        return out

    donors = {m["code"] for r, m in rows if r["direction"] == "in" and m and m["kind"] == "dues"}
    props = {int(p["id"]): p for p in export["proposals"]}
    pins: dict[tuple[str, int], dict[str, Any]] = {}
    for r, m in rows:
        if r["direction"] == "out" and m and m["kind"] == "pin":
            pins.setdefault((m["slug"], m["pid"]), {"digest": m["digest"], "height": r["block_height"]})

    # key levels: per code and block, the highest verified level above all earlier ones; copies are stale
    by_block: dict[int, list[tuple[dict, dict]]] = {}
    for r, m in rows:
        if r["direction"] == "in" and m and m["kind"] == "vote" and m["code"] in donors \
                and key_ok(m["key"], m["level"], m["code"]):
            by_block.setdefault(r["block_height"], []).append((r, m))
    top: dict[str, int] = {}
    valid: list[tuple[dict, dict]] = []
    for h in sorted(by_block):
        per: dict[str, list[tuple[dict, dict]]] = {}
        for r, m in by_block[h]:
            per.setdefault(m["code"], []).append((r, m))
        for code, items in per.items():
            best = max(m["level"] for _, m in items)
            if best <= top.get(code, -1):
                continue
            top[code] = best
            tops = sorted((x for x in items if x[1]["level"] == best), key=lambda x: x[0]["txid"])
            if len({(m["slug"], m["pid"], m["choice"]) for _, m in tops}) == 1:
                valid.append(tops[0])

    last: dict[tuple[int, str], dict[str, Any]] = {}
    for r, m in sorted(valid, key=lambda x: (x[0]["block_height"], x[0]["txid"])):
        p = props.get(m["pid"])
        if p is None or p["campaign_slug"] != m["slug"] or r["block_height"] > int(p["deadline_height"]):
            continue
        if m["choice"] == "abstain":
            continue  # counts only under a rule; the club round has none
        w = dues(p["campaign_slug"], int(p["deadline_height"])).get(m["code"], 0)
        if w > 0:
            last[(m["pid"], m["code"])] = {"choice": m["choice"], "weight": w, "txid": r["txid"]}

    out_props = []
    for pid, p in sorted(props.items()):
        if p["campaign_slug"] != slug:
            continue
        votes = [v for (vp, _), v in last.items() if vp == pid]
        yes = sum(v["weight"] for v in votes if v["choice"] == "yes")
        no = sum(v["weight"] for v in votes if v["choice"] == "no")
        yh = sum(1 for v in votes if v["choice"] == "yes")
        nh = sum(1 for v in votes if v["choice"] == "no")
        eligible = sum(dues(slug, min(tip, int(p["deadline_height"]))).values())
        quorum = -(-eligible * int(p.get("quorum_bps") or 0) // 10_000)
        if tip < int(p["deadline_height"]):
            status = heads = "open"
        elif not votes:
            status = heads = "no_votes"
        else:
            status = "approved" if yes > no else "rejected"
            if yes + no < quorum:
                status = "no_quorum"
            pin = pins.get((slug, pid))
            if status == "approved" and (pin is None or pin["digest"] != text_digest(p)
                                         or pin["height"] > int(p["deadline_height"])):
                status = "not_anchored"
            heads = "approved" if yh > nh else "rejected"
        out_props.append({"id": pid, "amount_zat": int(p["amount_zat"]), "status": status, "yes_zat": yes,
                          "no_zat": no, "yes_heads": yh, "no_heads": nh, "heads_status": heads,
                          "pinned": (slug, pid) in pins and pins[(slug, pid)]["digest"] == text_digest(p)})

    raised = sum(dues(slug).values())
    budget = raised * bps // 10_000
    return {"slug": slug, "as_of": tip, "rows_sha256_ok": rows_digest(export["rows"]) == export.get("rows_sha256"),
            "members": len(dues(slug)), "raised_zat": raised, "budget_zat": budget, "proposals": out_props,
            "counted_ballots": sum(1 for (vp, _) in last if vp in {p["id"] for p in out_props}),
            "funded": split(out_props, budget, "yes_zat", "status"),
            "funded_heads": split(out_props, budget, "yes_heads", "heads_status")}


def split(props: list[dict[str, Any]], budget: int, yes: str, status: str) -> dict[str, Any]:
    """Approved lines from the top by yes (then yes minus no, smaller amount, lower id); whole or skipped."""
    no = "no_zat" if yes == "yes_zat" else "no_heads"
    order = sorted((p for p in props if p[status] == "approved"),
                   key=lambda p: (-p[yes], -(p[yes] - p[no]), p["amount_zat"], p["id"]))
    left, funded = budget, []
    for p in order:
        if p["amount_zat"] <= left:
            funded.append(p["id"])
            left -= p["amount_zat"]
    return {"ids": funded, "left_zat": left}


def compare(mine: dict[str, Any], pub: dict[str, Any]) -> list[tuple[str, bool, str]]:
    lines: list[tuple[str, bool, str]] = [
        ("export rows", mine["rows_sha256_ok"], "rows_sha256 recomputed" if mine["rows_sha256_ok"]
         else "rows_sha256 does not match the rows"),
        ("club", mine["slug"] == pub.get("slug"), f"{mine['slug']} / {pub.get('slug')}"),
        ("as of block", mine["as_of"] == pub.get("as_of"), f"{mine['as_of']} / {pub.get('as_of')}"),
        ("members who paid", mine["members"] == len(pub.get("members", [])),
         f"{mine['members']} / {len(pub.get('members', []))}"),
        ("dues raised", mine["raised_zat"] == pub.get("raised_zat"), f"{mine['raised_zat']} / {pub.get('raised_zat')} zat"),
        ("budget", mine["budget_zat"] == pub.get("budget_zat"), f"{mine['budget_zat']} / {pub.get('budget_zat')} zat"),
    ]
    pubp = {int(p["id"]): p for p in pub.get("proposals", [])}
    lines.append(("proposals", sorted(pubp) == [p["id"] for p in mine["proposals"]],
                  f"{[p['id'] for p in mine['proposals']]} / {sorted(pubp)}"))
    for p in mine["proposals"]:
        q = pubp.get(p["id"], {})
        for k in ("status", "yes_zat", "no_zat", "yes_heads", "no_heads", "heads_status"):
            lines.append((f"P{p['id']} {k}", p[k] == q.get(k), f"{p[k]} / {q.get(k)}"))
        lines.append((f"P{p['id']} text pinned", p["pinned"] == bool(q.get("anchor_txid")),
                      f"{'same sha256 on chain' if p['pinned'] else 'no matching pin'} / "
                      f"{'anchor ' + str(q.get('anchor_txid'))[:12] if q.get('anchor_txid') else 'none'}"))
    counted = sum(1 for b in pub.get("ballots", []) if b.get("status") == "counted")
    lines.append(("counted ballots", mine["counted_ballots"] == counted, f"{mine['counted_ballots']} / {counted}"))
    for mk, pk in (("funded", "allocation"), ("funded_heads", "allocation_heads")):
        a = pub.get(pk) or {}
        ok = mine[mk]["ids"] == a.get("funded") and mine[mk]["left_zat"] == a.get("left_zat")
        lines.append((f"budget split ({'weighted' if mk == 'funded' else 'one member one vote'})", ok,
                      f"funded {mine[mk]['ids']} left {mine[mk]['left_zat']} / funded {a.get('funded')} "
                      f"left {a.get('left_zat')}"))
    return lines


def run(export: Path = EXPORT, fund: Path = FUND, published: Path = PUBLISHED) -> dict[str, Any]:
    load = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))  # noqa: E731
    mine = recount(load(export), load(fund))
    lines = compare(mine, load(published))
    k = sum(1 for _, ok, _ in lines if ok)
    return {"ok": k == len(lines), "passed": k, "checks": len(lines), "recount": mine,
            "lines": [{"check": n, "ok": ok, "mine / published": d} for n, ok, d in lines]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools retally", description=__doc__.split("\n\n")[1])
    ap.add_argument("--export", type=Path, default=EXPORT)
    ap.add_argument("--fund-file", type=Path, default=FUND)
    ap.add_argument("--published", type=Path, default=PUBLISHED)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        r = run(a.export, a.fund_file, a.published)
    except (OSError, ValueError, KeyError) as e:
        print(f"RETALLY FAIL: cannot read the inputs ({type(e).__name__}: {e})")
        return 1
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
    else:
        print(f"Separate recount of the club vote ({r['recount']['slug']}, block {r['recount']['as_of']}), "
              f"recomputed / published:")
        for x in r["lines"]:
            print(f"  {'PASS' if x['ok'] else 'FAIL'}  {x['check']}: {x['mine / published']}")
        print(f"RETALLY {'PASS' if r['ok'] else 'FAIL'} {r['passed']}/{r['checks']}")
    sys.stdout.flush()
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
