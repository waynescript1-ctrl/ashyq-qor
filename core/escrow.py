"""A grant milestone held in a 2-of-3 FROST safe: fund, grantee, and an arbiter seat (docs/ESCROW.md).

The fund (payer), the grantee (payee) and an arbiter seat hold the three shares of one FROST RedPallas key
(tools/frost_spend ``keygen``). The safe is the group's shielded address: no single spending key exists for it.

* **Release.** The fund and the grantee sign together (seats 1 and 2): the milestone is paid out.
* **Dispute.** One party opens a dispute and names, in a memo mined on chain, a block height D that is not mined
  yet. The arbiter is drawn by lot from the pool of reviewers with the hash of block D
  (:func:`core.draw.draw_reviewers`, ``k = 1``, slug = escrow id, proposal = milestone number); only then does the
  drawn reviewer take seat 3 and sign with one of the parties.

The idea is ZBOND's (github.com/c00lca75/zbond): escrow between two parties who do not trust each other, a
2-of-3 FROST safe, an arbiter drawn from a future Zcash block hash. This module is our own code for a fund's
milestone payout; nothing of ZBOND's code is used.

A record (docs/runs/frost-escrow-testnet.json) names the safe, the seats, the funding transaction, the dispute and
its draw, and the spend receipts (docs/runs/frost-spend-testnet-escrow-*.json, the same format and the same
offline check as core/frost_spend.py). :func:`check_escrow` checks, offline:

* each payout is a spend whose authorization signature is the group's FROST signature, and its ``rk`` and signature
  are bytes of the mined transaction (core.frost_spend.check_receipt);
* every receipt names the safe's group key;
* a release is signed by seats 1 and 2; a dispute payout by seat 3 and one party;
* the dispute memo was mined below the draw height (the height was fixed before its block existed);
* the arbiter recomputes from the recorded block hash and the pool; the dispute payout was mined after the draw
  block;
* the payouts do not exceed what was put into the safe.

Not checked offline: that the recorded block hash is the hash of block D on the chain. ``python -m tools frost
escrow check --online`` asks a zecd node (``getblockhash``); anyone can also compare it with an explorer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .draw import check_block_hash, draw_reviewers, draw_score
from .frost_spend import RUNS, check_receipt, raw_for

SEATS = {1: "fund", 2: "grantee", 3: "arbiter"}
PARTIES = {1, 2}
ARBITER_SEAT = 3


def records() -> list[Path]:
    return sorted(RUNS.glob("frost-escrow-testnet*.json"))


def draw_arbiter(block_hash: str, escrow_id: str, milestone: int, pool: list[str],
                 excluded: list[str] | tuple[str, ...] = ()) -> str | None:
    """The one reviewer of ``pool`` drawn by the hash of the draw block (lowest score), or None if none is left."""
    drawn = draw_reviewers(block_hash, escrow_id, milestone, pool, 1, excluded)
    return drawn[0] if drawn else None


def draw_table(block_hash: str, escrow_id: str, milestone: int, pool: list[str]) -> list[tuple[str, str]]:
    """(code, score) for each reviewer, lowest score (the one drawn) first: the whole computation, to print."""
    return sorted(((c, draw_score(block_hash, escrow_id, milestone, c)) for c in pool), key=lambda x: (x[1], x[0]))


def _load_receipt(name: str, runs: Path) -> tuple[dict[str, Any], bytes]:
    p = runs / name
    r = json.loads(p.read_text(encoding="utf-8"))
    return r, bytes.fromhex(raw_for(p).read_text(encoding="ascii").strip())


def check_escrow(doc: dict[str, Any], runs: Path = RUNS) -> list[tuple[bool, str]]:
    """One (ok, line) per check of one escrow record."""
    out: list[tuple[bool, str]] = []
    ak = doc["group_key_ak"]
    seats = {int(k): v for k, v in doc["seats"].items()}
    out.append((seats == SEATS, f"seats: {', '.join(f'{k} {v}' for k, v in sorted(seats.items()))}"))
    funded = int(doc["funding"]["amount_zat"])
    paid = 0
    dispute = doc.get("dispute")
    for pay in doc["payouts"]:
        r, raw = _load_receipt(pay["receipt"], runs)
        signers = set(r["signers"])
        spend = check_receipt(r, raw)
        sig_ok = all(ok for ok, _ in spend)
        out.append((sig_ok, f"{pay['kind']} {pay['milestone']} {r['txid'][:16]}... (block {r.get('mined_height')}): "
                            f"FROST signature of the safe's key on chain: {sig_ok}"))
        out.append((r["group_key_ak"] == ak, f"  receipt names the safe's group key: {r['group_key_ak'] == ak}"))
        names = "+".join(seats.get(s, str(s)) for s in sorted(signers))
        if pay["kind"] == "release":
            ok = signers == PARTIES
            out.append((ok, f"  signed by {names}: a release needs fund + grantee: {ok}"))
        elif pay["kind"] == "dispute":
            ok = ARBITER_SEAT in signers and len(signers & PARTIES) == 1 and len(signers) == 2
            out.append((ok, f"  signed by {names}: a dispute payout needs the arbiter seat + one party: {ok}"))
            if dispute is None:
                out.append((False, "  a dispute payout without a recorded dispute"))
            else:
                after = int(r.get("mined_height") or 0) > int(dispute["draw_height"])
                out.append((after, f"  mined after the draw block {dispute['draw_height']}: {after}"))
        else:
            out.append((False, f"  unknown payout kind {pay['kind']!r}"))
        if pay.get("amount_zat") != r.get("amount_zat"):
            out.append((False, f"  amount {pay.get('amount_zat')} differs from the receipt's {r.get('amount_zat')}"))
        paid += int(r["amount_zat"]) + int(r.get("fee_zat") or 0)
    out.append((paid <= funded, f"paid out with fees {paid} zat of {funded} zat put into the safe"))
    if dispute:
        out.extend(check_dispute(doc["escrow_id"], doc["arbiter_pool"], dispute))
    return out


def check_dispute(escrow_id: str, pool: list[str], d: dict[str, Any]) -> list[tuple[bool, str]]:
    out: list[tuple[bool, str]] = []
    opened, dh = int(d["opened_height"]), int(d["draw_height"])
    out.append((opened < dh, f"dispute memo {d['opened_txid'][:16]}... mined at {opened}, below the draw height "
                             f"{dh} it names: {opened < dh}"))
    out.append((f"draw={dh}" in d.get("memo", ""), f"  the memo names draw={dh}"))
    try:
        bh = check_block_hash(d["block_hash"])
    except ValueError as e:
        return out + [(False, f"  block hash: {e}")]
    got = draw_arbiter(bh, escrow_id, int(d["milestone_number"]), pool, d.get("excluded", ()))
    out.append((got == d["arbiter"], f"arbiter drawn from block {dh} hash {bh[:16]}...: {got} "
                                     f"(recorded {d['arbiter']})"))
    return out


def check_all(runs: Path = RUNS) -> tuple[int, int, list[str]]:
    good = total = 0
    lines: list[str] = []
    for p in sorted(runs.glob("frost-escrow-testnet*.json")):
        doc = json.loads(p.read_text(encoding="utf-8"))
        lines.append(f"{doc['escrow_id']} ({p.name}): safe {doc['address'][:20]}..., group key {doc['group_key_ak'][:16]}...")
        for ok, line in check_escrow(doc, runs):
            good += ok
            total += 1
            lines.append(f"  {'PASS' if ok else 'FAIL'}  {line}")
    return good, total, lines
