"""Coinholder Voting Chain cross-check: python -m tools cvc-check [--rounds N] [--round HEX] [--record DIR | --snapshot FILE]

Zcash coinholder votes run on the Shielded Vote chain (valargroup/vote-sdk, chain zvote-1). Its published
tallies are served by independent vote servers; the list of servers and the election-authority key (ea_pk)
each round was ratified with are in the wallet configuration
https://voting.valargroup.org/prod/dynamic-voting-config.json. The auditor guide https://tally.valargroup.org/
tells a full-node operator to read `/shielded-vote/v1/tally-results/<round>` and to compare the round's
`ea_pk` with the attestation in that configuration. This command does the same against the public servers,
without a full node:

  1. read the configuration (vote servers, round attestations) and the guide (it must still name the
     endpoints and the configuration we use, else GUIDE_CHANGED);
  2. take the N most recent finalized rounds (status 3) from the first server, or --round;
  3. ask every server for each round's tally-results and round (ea_pk, status);
  4. per round: PASS when at least 3 servers answered, all of them publish the same tally rows and the same
     ea_pk, and that ea_pk equals the configuration's attestation; MISMATCH when any of them differ;
     TOO_FEW when fewer than 3 answered.

What it does not do: it does not recombine the validators' partial decryptions (`svoted query vote
verify-tally` on a synced full node does) and it does not check the ed25519 signatures of the attestations.
Agreement of servers run by different operators shows they follow one chain state; it does not prove the
decryption was right.

  --record DIR    also write the snapshot (everything the check read, trimmed to the fields it uses)
                  and the report into DIR as cvc-check-<date>.json / .txt
  --snapshot FILE re-run the check offline on a recorded snapshot (no network)
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable

CONFIG_URL = "https://voting.valargroup.org/prod/dynamic-voting-config.json"
GUIDE_URL = "https://tally.valargroup.org/"
API = "/shielded-vote/v1"
FINALIZED = 3
MIN_SERVERS = 3
USER_AGENT = "cvc-check/1.0 (public tally reader)"
GUIDE_MARKERS = ("/shielded-vote/v1/tally-results/", "dynamic-voting-config.json", "ea_pk")

Getter = Callable[[str], bytes]


def _get(url: str) -> bytes:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html"})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (public hosts from the published config)
        return r.read()


def hex_id(b64: str) -> str:
    return base64.b64decode(b64).hex()


def tally_rows(results: list[dict[str, Any]]) -> list[list[int]]:
    """[proposal_id, vote_decision, total_value], sorted; a missing vote_decision is 0 (protobuf default)."""
    return sorted([int(r.get("proposal_id", 0)), int(r.get("vote_decision", 0)), int(r.get("total_value", 0))]
                  for r in results)


def rows_digest(rows: list[list[int]]) -> str:
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()[:16]


def _json(get: Getter, url: str) -> Any:
    return json.loads(get(url).decode("utf-8"))


def fetch(get: Getter = _get, rounds: int = 3, round_id: str | None = None, now: str | None = None) -> dict[str, Any]:
    """Read everything the check needs into one snapshot (trimmed, JSON-serializable)."""
    cfg = _json(get, CONFIG_URL)
    servers = [{"label": s.get("label", s["url"]), "url": s["url"].rstrip("/")} for s in cfg.get("vote_servers", [])]
    att = cfg.get("rounds") or {}
    if isinstance(att, list):  # the guide's jq reads a list with vote_round_id; the live file is a dict by hex id
        att = {a.get("vote_round_id"): a for a in att}
    try:
        guide = get(GUIDE_URL).decode("utf-8", "replace")
        guide_ok = {m: (m in guide) for m in GUIDE_MARKERS}
    except Exception as e:  # noqa: BLE001
        guide_ok = {"error": f"{type(e).__name__}: {e}"}

    listing, seed = None, None
    for s in servers:
        try:
            listing = _json(get, f"{s['url']}{API}/rounds")
            seed = s["label"]
            break
        except Exception:  # noqa: BLE001
            continue
    if listing is None:
        raise RuntimeError("no vote server answered /rounds")
    meta = {hex_id(r["vote_round_id"]): {"status": r.get("status"), "vote_end_time": r.get("vote_end_time"),
                                          "snapshot_height": r.get("snapshot_height"),
                                          "description": (r.get("description") or "")[:160],
                                          "proposals": len(r.get("proposals") or [])}
            for r in listing.get("rounds", [])}
    if round_id:
        chosen = [round_id.lower()]
    else:
        done = sorted((k for k, v in meta.items() if v["status"] == FINALIZED),
                      key=lambda k: (meta[k]["vote_end_time"] or 0, k), reverse=True)
        chosen = done[:rounds]

    def one(server: dict[str, str], rid: str) -> tuple[str, str, dict[str, Any]]:
        out: dict[str, Any] = {}
        try:
            out["rows"] = tally_rows(_json(get, f"{server['url']}{API}/tally-results/{rid}").get("results") or [])
            rnd = _json(get, f"{server['url']}{API}/round/{rid}").get("round") or {}
            out["ea_pk"], out["status"] = rnd.get("ea_pk"), rnd.get("status")
        except Exception as e:  # noqa: BLE001
            out = {"error": f"{type(e).__name__}: {str(e)[:120]}"}
        return server["label"], rid, out

    answers: dict[str, dict[str, Any]] = {rid: {} for rid in chosen}
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        for label, rid, out in pool.map(lambda a: one(*a), [(s, r) for r in chosen for s in servers]):
            answers[rid][label] = out
    return {
        "fetched_at": now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config_url": CONFIG_URL, "guide_url": GUIDE_URL, "guide_markers": guide_ok,
        "seed_server": seed, "servers": servers,
        "rounds": {rid: {**meta.get(rid, {}), "attested_ea_pk": (att.get(rid) or {}).get("ea_pk"),
                         "answers": answers[rid]} for rid in chosen},
    }


def check(snap: dict[str, Any]) -> dict[str, Any]:
    """Per round PASS / MISMATCH / TOO_FEW, and an overall verdict."""
    out = []
    for rid, r in snap["rounds"].items():
        ok = {k: v for k, v in r["answers"].items() if "rows" in v}
        groups: dict[str, list[str]] = {}
        for label, v in ok.items():
            groups.setdefault(rows_digest(v["rows"]), []).append(label)
        keys = {v.get("ea_pk") for v in ok.values()}
        problems = []
        if len(groups) > 1:
            problems.append("servers publish different tallies: " +
                            "; ".join(f"{d} from {', '.join(sorted(ls))}" for d, ls in sorted(groups.items())))
        if len(keys) > 1:
            problems.append("servers report different ea_pk")
        att = r.get("attested_ea_pk")
        if att is None:
            problems.append("no attestation for this round in the configuration")
        elif keys and keys != {att}:
            problems.append("ea_pk differs from the configuration's attestation")
        if any(v.get("status") != FINALIZED for v in ok.values()):
            problems.append("a server does not report the round as finalized")
        verdict = "MISMATCH" if problems else ("TOO_FEW" if len(ok) < MIN_SERVERS else "PASS")
        first = next(iter(ok.values()), {})
        out.append({"round": rid, "verdict": verdict, "servers_answered": len(ok), "servers_asked": len(r["answers"]),
                    "digest": next(iter(groups), None), "tally_rows": len(first.get("rows", [])),
                    "ballot_weight_total": sum(x[2] for x in first.get("rows", [])),
                    "unreachable": sorted(k for k, v in r["answers"].items() if "error" in v),
                    "problems": problems, "description": r.get("description", ""), "vote_end_time": r.get("vote_end_time")})
    g = snap.get("guide_markers", {})
    guide = "UNREACHABLE" if "error" in g else ("OK" if all(g.values()) else "GUIDE_CHANGED")
    verdicts = {x["verdict"] for x in out}
    overall = "MISMATCH" if "MISMATCH" in verdicts else ("TOO_FEW" if "TOO_FEW" in verdicts or not out else "PASS")
    return {"overall": overall, "guide": guide, "rounds": out}


def render(snap: dict[str, Any], res: dict[str, Any]) -> str:
    lines = [f"Coinholder Voting Chain cross-check, {snap['fetched_at']}",
             f"configuration: {snap['config_url']} ({len(snap['servers'])} vote servers)",
             f"auditor guide: {snap['guide_url']} -> {res['guide']} (names the tally-results endpoint, the configuration and ea_pk)",
             f"rounds listed by: {snap['seed_server']}", ""]
    for r in res["rounds"]:
        end = dt.datetime.fromtimestamp(r["vote_end_time"], dt.timezone.utc).strftime("%Y-%m-%d") if r["vote_end_time"] else "?"
        lines.append(f"{r['verdict']:8} round {r['round'][:16]}... ended {end}: {r['servers_answered']}/{r['servers_asked']} servers agree "
                     f"on {r['tally_rows']} tally rows (digest {r['digest']}), ea_pk = attestation"
                     + (" (every server publishes an empty tally)" if not r['tally_rows'] else "")
                     if r["verdict"] == "PASS" else
                     f"{r['verdict']:8} round {r['round'][:16]}... ended {end}: {r['servers_answered']}/{r['servers_asked']} answered; "
                     + ("; ".join(r["problems"]) or f"fewer than {MIN_SERVERS} servers answered"))
        if r["description"]:
            lines.append(f"         {r['description'].splitlines()[0][:110]}")
        if r["unreachable"]:
            lines.append(f"         no answer: {', '.join(r['unreachable'])}")
    lines += ["", f"{res['overall']}: {sum(r['verdict'] == 'PASS' for r in res['rounds'])} of {len(res['rounds'])} rounds",
              "Not checked: the threshold decryption itself (svoted query vote verify-tally on a full node) and the "
              "attestation signatures."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools cvc-check", description=__doc__.splitlines()[0])
    p.add_argument("--rounds", type=int, default=3, help="most recent finalized rounds to check (default 3)")
    p.add_argument("--round", dest="round_id", help="one round id (hex)")
    p.add_argument("--record", type=Path, help="write cvc-check-<date>.json and .txt into this folder")
    p.add_argument("--snapshot", type=Path, help="offline: check a recorded snapshot")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if a.snapshot:
        snap = json.loads(a.snapshot.read_text(encoding="utf-8"))
    else:
        try:
            snap = fetch(rounds=a.rounds, round_id=a.round_id)
        except Exception as e:  # noqa: BLE001
            print(f"UNREACHABLE: the voting configuration or every vote server failed ({type(e).__name__}: {e}).\n"
                  f"Offline: python -m tools cvc-check --snapshot docs/runs/cvc-check-2026-12-19.json", file=sys.stderr)
            return 3
    res = check(snap)
    text = render(snap, res)
    if a.record:
        a.record.mkdir(parents=True, exist_ok=True)
        day = snap["fetched_at"][:10]
        (a.record / f"cvc-check-{day}.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        (a.record / f"cvc-check-{day}.txt").write_text(text, encoding="utf-8")
    sys.stdout.write(json.dumps(res, indent=1) + "\n" if a.json else text)
    return {"PASS": 0, "TOO_FEW": 1, "MISMATCH": 2}[res["overall"]]


if __name__ == "__main__":
    raise SystemExit(main())
