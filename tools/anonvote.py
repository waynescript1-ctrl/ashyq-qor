"""python -m tools anonvote page [--check] | demo

page   the anonymous club round of 20 Dec 2026 (docs/ANON_VOTE.md) counted from its export
       (docs/runs/anon-vote.export.json) and fund file (docs/runs/anon-vote.fund.json) by core.anonvote, written to
       docs/club/anon.json, which GET /api/club/anon serves and the page #/club/anon shows. --check: compare only.
demo   the same protocol offline (DEMO DATA, no chain): 6 members, a token each, ballots and five attacks, the count.

The independent recount of the same file is ``python -m tools retally anon`` (imports nothing from the project).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

from core import anonvote as av
from core import blindsig as bs
from core import votekey
from core.governance import load_proposal, proposal_digest
from core.memo import donation_memo, parse_memo

ROOT = Path(__file__).resolve().parent.parent
FUND = ROOT / "docs" / "runs" / "anon-vote.fund.json"
EXPORT = ROOT / "docs" / "runs" / "anon-vote.export.json"
PAGE = ROOT / "docs" / "club" / "anon.json"
EXPLORER = "https://testnet.cipherscan.app/tx/{txid}"


def anchors_of(rows: list[dict[str, Any]], upto: dict[int, int]) -> dict[tuple[str, int], str]:
    """(slug, pid) -> the first pinned sha256 mined at or below the proposal's deadline."""
    out: dict[tuple[str, int], str] = {}
    for r in sorted(rows, key=lambda r: (r.get("block_height") or 1 << 62, r["txid"])):
        if r["direction"] != "out" or r.get("block_height") is None:
            continue
        pm = parse_memo(r.get("memo_raw") or "")
        if pm.kind == "anchor" and (pm.campaign_slug, pm.proposal_id) not in out and \
                r["block_height"] <= upto.get(pm.proposal_id, -1):
            out[(pm.campaign_slug, pm.proposal_id)] = pm.text
    return out


def page_json(fund_file: Path = FUND, export_file: Path = EXPORT) -> dict[str, Any]:
    fund = json.loads(fund_file.read_text(encoding="utf-8"))
    ex = json.loads(export_file.read_text(encoding="utf-8"))
    rounds = [av.Round.from_dict(r) for r in fund.get("anon_rounds", [])]
    props = {int(p["id"]): p for p in ex["proposals"]}
    tip = int(ex["tip_height"])
    anchors = anchors_of(ex["rows"], {pid: int(p["deadline_height"]) for pid, p in props.items()})
    digests = {pid: proposal_digest(load_proposal(p)) for pid, p in props.items()}
    res = av.tally(rounds, props, ex["rows"], tip, anchors=anchors, digests=digests)
    camp = next((c for c in fund["campaigns"] if c["slug"] == rounds[0].campaign_slug), {}) if rounds else {}
    dues = av.dues_by_code(ex["rows"], rounds[0].campaign_slug) if rounds else {}
    cross = av.check_levels(rounds)
    for rr, rnd in zip(res["rounds"], rounds):
        rr["issuance_problems"] = av.check_issued(rnd, ex["rows"]) + [x for x in cross if f"R{rnd.id}" in x.split(" and ")[-1]]
        for p in rr["proposals"]:
            src = props.get(p["id"], {})
            p.update({k: src.get(k) for k in ("title_kk", "title_ru", "title_en", "amount_zat")})
            p["anchor_sha256"] = anchors.get((rnd.campaign_slug, p["id"]))
    members = sorted({e["code"] for r in rounds for e in r.issued})
    return {
        "demo": False, "source": "python -m tools anonvote page", "network": ex.get("network", "testnet"),
        "chain": "Zcash testnet", "doc": "docs/ANON_VOTE.md", "fund_file": fund_file.name,
        "export_file": export_file.name, "as_of": tip, "rows_sha256": ex.get("rows_sha256"), "explorer": EXPLORER,
        "club": {k: camp.get(k) for k in ("title_kk", "title_ru", "title_en")},
        "variant": bs.VARIANT, "key_bits": rounds[0].key.n.bit_length() if rounds else None,
        "members": [{"code": c, "dues_zat": dues.get(c, 0)} for c in members],
        "rounds": res["rounds"],
        "ballots": [{k: b[k] for k in ("txid", "height", "round", "proposal", "choice", "status", "nullifier")}
                    for b in res["ballots"] if rounds and b["slug"] == rounds[0].campaign_slug],
        "rejected": res["rejected"],
    }


def write_page(check: bool, doc: dict[str, Any], path: Path = PAGE) -> int:
    text = json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
    if check:
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        print(f"{path.relative_to(ROOT)}: {'up to date' if old == text else 'DIFFERS'}")
        return 0 if old == text else 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(ROOT).as_posix()} (export at block {doc['as_of']})")
    for r in doc["rounds"]:
        print(f"R{r['round']}: {r['counted']} counted ballots of {r['tokens_issued']} tokens")
        for p in r.get("proposals", []):
            print(f"  P{p['id']}: yes {p['yes']}, no {p['no']}, abstain {p['abstain']}: {p['status']}")
    print(f"rejected {sum(doc['rejected'].values())}: " + ", ".join(f"{k} {v}" for k, v in doc["rejected"].items() if v))
    return 0


def demo() -> int:
    """DEMO DATA: the whole protocol in memory."""
    rng = random.Random(20261220)
    slug, sk = "klub-demo", bs.generate(2048)
    rnd = av.Round(1, slug, [1], sk.public, votes_from=110)
    ms = []
    rows: list[dict[str, Any]] = []
    for i in range(6):
        seed = votekey.generate_seed()
        code = votekey.donor_code_for_seed(seed)
        ms.append({"seed": seed, "code": code})
        rows.append({"txid": hashlib.sha256(f"d{i}".encode()).hexdigest(), "direction": "in", "block_height": 100 + i,
                     "amount_zat": 100_000, "memo_raw": donation_memo(slug, code, "dues")})
    print("DEMO DATA: anonymous vote, RSABSSA-SHA384-PSS-Randomized (RFC 9474), 2048-bit issuer key")
    print(f"1. Round R1 on P1, issuer key sha256 {sk.public.key_id()[:16]}.., ballots count from height 111")
    for m in ms:
        p = av.request_token(rnd)
        bsig, e = av.issue(rnd, sk, code=m["code"], level=1, key=votekey.key_at(m["seed"], 1), blinded=p.blinded,
                           rows=rows, tip=108)
        rnd.issued.append(e)
        m["token"] = av.finish_token(rnd, p, bsig)
        print(f"2. {m['code']} paid dues: the issuer signs a blinded token (sees sha256 {e['blinded_sha256'][:12]}..)")
    props = {1: {"id": 1, "campaign_slug": slug, "deadline_height": 200}}
    memos = []
    for i, m in enumerate(ms[:5]):
        memos.append((av.send_height(110, 200, rng), av.ballot_memo(rnd, 1, "yes" if i % 3 else "no", m["token"])))
    memos.append((109, av.ballot_memo(rnd, 1, "yes", ms[5]["token"])))
    memos.append((199, av.ballot_memo(rnd, 1, "no", ms[0]["token"])))
    memos.append((181, av.ballot_memo(rnd, 1, "no", {"t": av.b64e(bytes(64)), "s": av.b64e(bytes(256))})))
    good = av.ballot_memo(rnd, 1, "no", ms[5]["token"])
    memos.append((182, good[: good.rindex("|") + 30]))
    memos.append((205, good))
    brow = [{"txid": hashlib.sha256(f"b{i}".encode()).hexdigest(), "direction": "in", "block_height": h,
             "amount_zat": 10_000, "memo_raw": mm} for i, (h, mm) in enumerate(memos)]
    r = av.tally([rnd], props, rows + brow, 210)
    print("3. Ballots (no member code in any of them):")
    for b in sorted(r["ballots"], key=lambda b: b["height"]):
        print(f"   height {b['height']}: {str(b['choice'] or '-'):7} {b['status']}")
    p = r["rounds"][0]["proposals"][0]
    print(f"4. P1: yes {p['yes']}, no {p['no']}: {p['status']}; {r['rounds'][0]['counted']} counted of "
          f"{r['rounds'][0]['tokens_issued']} tokens; rejected {r['rejected']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools anonvote", description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=("page", "demo"))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.what == "demo":
        return demo()
    try:
        doc = page_json()
    except (OSError, ValueError, KeyError) as e:
        print(f"cannot read the round: {e}", file=sys.stderr)
        return 1
    return write_page(a.check, doc)


if __name__ == "__main__":
    raise SystemExit(main())
