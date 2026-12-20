"""python -m tools retally [--export F] [--fund-file F] [--published F] [--json]
python -m tools retally anon [--export F | --ufvk KEY_OR_FILE [--birthday H]] [--json]

``anon``: the club's anonymous round (docs/ANON_VOTE.md) counted again from its export and fund file, compared
with docs/club/anon.json: RSASSA-PSS (SHA-384, MGF1, 48-byte salt) written here again from RFC 8017, the token
message, nullifiers, the window, the issuance log against the dues on chain, the pinned text. With ``--ufvk``
the rows come from your own throwaway watch-only wallet (python -m core.audit export --ufvk, needs Docker).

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
        if set((r.get("pool") or "").lower().split("+")) == {"transparent"}:
            continue  # a transparent output has no memo on chain: the row carries no dues and no vote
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


# --- the anonymous round (docs/ANON_VOTE.md), from the RFC texts, not from core.anonvote / core.blindsig -----

ANON_EXPORT = ROOT / "docs" / "runs" / "anon-vote.export.json"
ANON_FUND = ROOT / "docs" / "runs" / "anon-vote.fund.json"
ANON_PUBLISHED = ROOT / "docs" / "club" / "anon.json"
SHA384_LEN = 48


def b64url(s: str) -> bytes | None:
    import base64
    if not re.fullmatch(r"[A-Za-z0-9_-]+", s or ""):
        return None
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except ValueError:
        return None


def pss_verify(n: int, e: int, msg: bytes, sig: bytes) -> bool:
    """RSASSA-PSS-VERIFY (RFC 8017 8.1.2, 9.1.2): SHA-384, MGF1-SHA-384, 48-byte salt (RFC 9474's PSS variants)."""
    k = (n.bit_length() + 7) // 8
    if len(sig) != k or int.from_bytes(sig, "big") >= n:
        return False
    em_bits = n.bit_length() - 1
    em_len = (em_bits + 7) // 8
    em = pow(int.from_bytes(sig, "big"), e, n).to_bytes(em_len, "big")
    if em[-1] != 0xBC or em_len < SHA384_LEN + SHA384_LEN + 2:
        return False
    db_len = em_len - SHA384_LEN - 1
    masked, h = em[:db_len], em[db_len:-1]
    zero_bits = 8 * em_len - em_bits
    if masked[0] >> (8 - zero_bits) if zero_bits else 0:
        return False
    mask, c = b"", 0
    while len(mask) < db_len:
        mask += hashlib.sha384(h + c.to_bytes(4, "big")).digest()
        c += 1
    db = bytearray(a ^ b for a, b in zip(masked, mask))
    db[0] &= 0xFF >> zero_bits
    ps = db_len - SHA384_LEN - 1
    if any(db[:ps]) or db[ps] != 1:
        return False
    salt = bytes(db[-SHA384_LEN:])
    return hashlib.sha384(b"\0" * 8 + hashlib.sha384(msg).digest() + salt).digest() == h


def anon_recount(export: dict[str, Any], fund: dict[str, Any]) -> dict[str, Any]:
    tip = int(export["tip_height"])
    props = {int(p["id"]): p for p in export["proposals"]}
    seen: set[tuple[str, str]] = set()
    rows = []
    for r in sorted(export["rows"], key=lambda r: (r.get("block_height") or 1 << 62, r["txid"])):
        if (r["txid"], r["direction"]) in seen or r.get("block_height") is None or r["block_height"] > tip:
            continue
        seen.add((r["txid"], r["direction"]))
        if set((r.get("pool") or "").lower().split("+")) == {"transparent"}:
            continue  # no memo on a transparent output
        rows.append(r)
    pins: dict[tuple[str, int], str] = {}
    for r in rows:
        m = read_memo(r.get("memo_raw", "")) if r["direction"] == "out" else None
        if m and m["kind"] == "pin" and (m["slug"], m["pid"]) not in pins and \
                r["block_height"] <= int(props.get(m["pid"], {}).get("deadline_height", -1)):
            pins[(m["slug"], m["pid"])] = m["digest"]
    out_rounds, statuses = [], {}
    known = {f"R{int(r['id'])}" for r in fund.get("anon_rounds", [])}
    shown: dict[tuple[str, int], int] = {}  # (code, key level) -> times a log showed it, all rounds
    for r in fund.get("anon_rounds", []):
        for x in r.get("issued", []):
            shown[(x["code"], int(x["level"]))] = shown.get((x["code"], int(x["level"])), 0) + 1
    for rd in fund.get("anon_rounds", []):
        slug, rid, vf = rd["campaign_slug"], int(rd["id"]), int(rd["votes_from"])
        n, e = int(rd["key"]["n"], 16), int(rd["key"]["e"])
        nb = n.to_bytes((n.bit_length() + 7) // 8, "big")
        eb = e.to_bytes((e.bit_length() + 7) // 8, "big")
        key_id = hashlib.sha256(len(nb).to_bytes(4, "big") + nb + len(eb).to_bytes(4, "big") + eb).hexdigest()
        tokens = sum(int(x.get("tokens", 1)) for x in rd.get("issued", []))
        # each issuance: the key opens the code (vote-key definition), the code paid dues before votes_from
        dues: dict[str, int] = {}
        for r in rows:
            m = read_memo(r.get("memo_raw", "")) if r["direction"] == "in" else None
            if m and m["kind"] == "dues" and m["slug"] == slug and r["block_height"] <= vf:
                dues[m["code"]] = dues.get(m["code"], 0) + int(r["amount_zat"])
        log_ok = all(key_ok(x["key"], int(x["level"]), x["code"]) and dues.get(x["code"], 0) >= int(rd.get("unit_zat", 100000))
                     and int(x.get("height", vf)) < vf and shown[(x["code"], int(x["level"]))] == 1
                     for x in rd.get("issued", []))
        used: set[str] = set()
        counted: list[tuple[int, str]] = []
        by_block: dict[tuple[int, str], list[tuple[dict, str]]] = {}
        token_of: dict[str, bytes] = {}
        for r in rows:
            parts = (r.get("memo_raw") or "").strip().split("|")
            if r["direction"] != "in" or len(parts) < 3 or parts[0].upper() != "AQ1" or parts[2].upper() != "AVOTE" \
                    or parts[1].lower() != slug:
                continue
            f = parts[3:]
            if f and f[0] in known and f[0] != f"R{rid}":
                continue  # another round's ballot: judged in that round's pass
            if f and f[0] not in known and rd is not fund["anon_rounds"][0]:
                continue  # judged once, in the first pass
            tp = b64url(f[3]) if len(f) == 5 else None
            sig = b64url(f[4]) if len(f) == 5 else None
            if len(f) != 5 or f[0] != f"R{rid}" or f[2] not in ("yes", "no", "abstain") or not re.fullmatch(r"P[0-9]+", f[1]) \
                    or tp is None or sig is None or len(tp) != 64 or len(sig) != len(nb):
                statuses[r["txid"]] = "malformed" if not (len(f) == 5 and re.fullmatch(r"R[0-9]+", f[0]) and f[0] != f"R{rid}") \
                    else "unknown_round"
                continue
            pid = int(f[1][1:])
            if pid not in [int(x) for x in rd["proposals"]] or pid not in props:
                statuses[r["txid"]] = "wrong_proposal"
                continue
            prefix, token = tp[:32], tp[32:]
            if not pss_verify(n, e, prefix + f"AQ1-anon-token|{slug}|R{rid}|".encode() + token, sig):
                statuses[r["txid"]] = "bad_signature"
            elif r["block_height"] <= vf:
                statuses[r["txid"]] = "too_early"
            elif r["block_height"] > int(props[pid]["deadline_height"]):
                statuses[r["txid"]] = "late"
            else:
                nf = hashlib.sha256(f"AQ1-anon-null|{slug}|R{rid}|P{pid}|".encode() + token).hexdigest()
                by_block.setdefault((r["block_height"], nf), []).append((r, f[2]))
                token_of[nf] = token
        first_block: dict[bytes, int] = {}  # token -> block of its first counted ballot (any proposal)
        for (h, nf), group in sorted(by_block.items()):
            group.sort(key=lambda x: x[0]["txid"])
            if nf in used:
                for r, _ in group:
                    statuses[r["txid"]] = "double_vote"
            elif first_block.get(token_of[nf], h) < h:
                for r, _ in group:
                    statuses[r["txid"]] = "token_reused"  # the token was public on chain already
            elif len({c for _, c in group}) > 1:
                for r, _ in group:
                    statuses[r["txid"]] = "conflict"
            else:
                used.add(nf)
                first_block.setdefault(token_of[nf], h)
                statuses[group[0][0]["txid"]] = "counted"
                counted.append((int(group[0][0]["memo_raw"].split("|")[4][1:]), group[0][1]))
                for r, _ in group[1:]:
                    statuses[r["txid"]] = "double_vote"
        out_props = []
        for pid in [int(x) for x in rd["proposals"]]:
            p = props[pid]
            c = {k: sum(1 for q, ch in counted if q == pid and ch == k) for k in ("yes", "no", "abstain")}
            if tip < int(p["deadline_height"]):
                st = "open"
            elif not sum(c.values()):
                st = "no_votes"
            else:
                st = "approved" if c["yes"] > c["no"] else "rejected"
            pinned = pins.get((slug, pid)) == text_digest(p) and key_id in str(p.get("disclosure_en", "")) \
                and f"from height {vf + 1}" in str(p.get("disclosure_en", ""))
            if st == "approved" and not pinned:
                st = "not_anchored"
            if c["yes"] + c["no"] + c["abstain"] > tokens and st == "approved":
                st = "flagged"
            out_props.append({"id": pid, **c, "status": st, "pinned": pinned})
        out_rounds.append({"round": rid, "slug": slug, "key_id": key_id, "key_id_ok": key_id == rd.get("key_id"),
                           "tokens_issued": tokens, "issuance_log_ok": log_ok, "counted": len(counted),
                           "proposals": out_props})
    return {"as_of": tip, "rows_sha256_ok": rows_digest(export["rows"]) == export.get("rows_sha256"),
            "rounds": out_rounds, "statuses": statuses}


def anon_compare(mine: dict[str, Any], pub: dict[str, Any]) -> list[tuple[str, bool, str]]:
    lines: list[tuple[str, bool, str]] = [
        ("export rows", mine["rows_sha256_ok"], "rows_sha256 recomputed" if mine["rows_sha256_ok"]
         else "rows_sha256 does not match the rows"),
        ("as of block", mine["as_of"] == pub.get("as_of"), f"{mine['as_of']} / {pub.get('as_of')}"),
    ]
    pubr = {int(r["round"]): r for r in pub.get("rounds", [])}
    for r in mine["rounds"]:
        q = pubr.get(r["round"], {})
        lines += [(f"R{r['round']} key sha256", r["key_id_ok"] and r["key_id"] == q.get("key_id"), r["key_id"][:16]),
                  (f"R{r['round']} issuance log (keys open codes, codes paid dues, before the window, no key shown twice)",
                   r["issuance_log_ok"] and not q.get("issuance_problems"), f"{r['tokens_issued']} tokens"),
                  (f"R{r['round']} tokens issued", r["tokens_issued"] == q.get("tokens_issued"),
                   f"{r['tokens_issued']} / {q.get('tokens_issued')}"),
                  (f"R{r['round']} counted ballots", r["counted"] == q.get("counted"), f"{r['counted']} / {q.get('counted')}")]
        pp = {int(p["id"]): p for p in q.get("proposals", [])}
        for p in r["proposals"]:
            o = pp.get(p["id"], {})
            for k in ("yes", "no", "abstain", "status"):
                lines.append((f"P{p['id']} {k}", p[k] == o.get(k), f"{p[k]} / {o.get(k)}"))
            lines.append((f"P{p['id']} text with key and window pinned", p["pinned"] and bool(o.get("pinned")),
                          f"{p['pinned']} / {o.get('pinned')}"))
    pubs = {b["txid"]: b["status"] for b in pub.get("ballots", [])}
    same = sorted(mine["statuses"]) == sorted(pubs) and all(mine["statuses"][t] == pubs[t] for t in pubs)
    kinds: dict[str, int] = {}
    for s in mine["statuses"].values():
        kinds[s] = kinds.get(s, 0) + 1
    lines.append(("status of every ballot", same, f"{len(mine['statuses'])} / {len(pubs)} ballots: "
                  + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items()))))
    return lines


def anon_run(export: Path = ANON_EXPORT, fund: Path = ANON_FUND, published: Path = ANON_PUBLISHED) -> dict[str, Any]:
    load = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))  # noqa: E731
    mine = anon_recount(load(export), load(fund))
    lines = anon_compare(mine, load(published))
    k = sum(1 for _, ok, _ in lines if ok)
    return {"ok": k == len(lines), "passed": k, "checks": len(lines), "recount": mine,
            "lines": [{"check": n, "ok": ok, "mine / published": d} for n, ok, d in lines]}


def anon_main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools retally anon",
                                 description="the anonymous round counted again, compared with docs/club/anon.json")
    ap.add_argument("--export", type=Path, default=ANON_EXPORT)
    ap.add_argument("--fund-file", type=Path, default=ANON_FUND)
    ap.add_argument("--published", type=Path, default=ANON_PUBLISHED)
    ap.add_argument("--ufvk", help="read the chain yourself: a throwaway watch-only wallet from this viewing key "
                                   "(or a file holding it), via python -m core.audit export --ufvk")
    ap.add_argument("--birthday", type=int, help="birthday height of the viewing key (with --ufvk)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    export = a.export
    if a.ufvk:
        import subprocess
        import tempfile
        export = Path(tempfile.mkdtemp()) / "anon-vote.mine.json"
        bday = Path(a.ufvk).with_name(Path(a.ufvk).name.replace(".ufvk.txt", ".birthday.txt"))
        if not a.birthday and bday != Path(a.ufvk) and bday.is_file():  # infra/fund2.ufvk.txt -> fund2.birthday.txt
            a.birthday = int(bday.read_text(encoding="ascii").strip())
        cmd = [sys.executable, "-m", "core.audit", "export", "--ufvk", a.ufvk, "--fund", str(a.fund_file),
               "--out", str(export)] + (["--birthday", str(a.birthday)] if a.birthday else [])
        print("reading the chain with your own watch-only wallet:", " ".join(cmd[1:]), flush=True)
        if subprocess.call(cmd, cwd=ROOT):
            print("RETALLY FAIL: the export from the viewing key did not finish")
            return 1
    try:
        load = lambda f: json.loads(Path(f).read_text(encoding="utf-8"))  # noqa: E731
        mine = anon_recount(load(export), load(a.fund_file))
        pub = load(a.published)
    except (OSError, ValueError, KeyError) as e:
        print(f"RETALLY FAIL: cannot read the inputs ({type(e).__name__}: {e})")
        return 1
    if a.ufvk:  # a newer tip than the published file: compare the count only, not the height
        pub = dict(pub, as_of=mine["as_of"])
    lines = anon_compare(mine, pub)
    k = sum(1 for _, ok, _ in lines if ok)
    if a.json:
        print(json.dumps({"ok": k == len(lines), "passed": k, "checks": len(lines), "recount": mine,
                          "lines": [{"check": n, "ok": ok, "mine / published": d} for n, ok, d in lines]}, indent=1))
    else:
        print(f"Separate recount of the anonymous rounds (block {mine['as_of']}), recomputed / published:")
        for n_, ok, d in lines:
            print(f"  {'PASS' if ok else 'FAIL'}  {n_}: {d}")
        print(f"RETALLY ANON {'PASS' if k == len(lines) else 'FAIL'} {k}/{len(lines)}")
    sys.stdout.flush()
    return 0 if k == len(lines) else 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "anon":
        return anon_main(argv[1:])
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
