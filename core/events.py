"""What happened in a fund, read from its auditor pack (core/auditpack.py).

``feed_from_files`` turns the pack's ``ledger.csv``, ``proposals.csv`` and ``manifest.json`` into a
:class:`Feed`; ``public_events`` and ``code_events`` list everything a follower or a donor could be
told about it. Every event has a stable ``key`` (type plus txid or proposal id), so a caller that
remembers the keys it already delivered never delivers one twice, however often it re-reads the
ledger. Nothing here holds an address or a name: only the 8-character donor code the ledger shows.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

DECIDED = ("approved", "rejected", "no_quorum")


@dataclass(frozen=True)
class Event:
    key: str  # unique per thing that happened: "<type>:<txid or proposal id>"
    kind: str  # donation | spend | prop_open | prop_close | mine_don | mine_vote | mine_dec
    slug: str
    data: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)


@dataclass
class Feed:
    slug: str
    tip: int
    audit_ok: bool
    rows: list[dict[str, Any]]
    proposals: list[dict[str, Any]]


def _int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _table(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def feed_from_files(files: dict[str, str]) -> Feed:
    """``files``: the pack's file name -> text (what the API's ``format=json`` export carries)."""
    manifest = json.loads(files["manifest.json"])
    rows = [{**r, "block_height": _int(r["block_height"]), "amount_zat": _int(r["amount_zat"])}
            for r in _table(files["ledger.csv"])]
    props = [{**p, "id": _int(str(p["proposal"]).lstrip("P")), "deadline_height": _int(p["deadline_height"]),
              "requested_zat": _int(p["requested_zat"]), "yes_zat": _int(p["yes_zat"]), "no_zat": _int(p["no_zat"])}
             for p in _table(files["proposals.csv"])]
    return Feed(manifest["campaign"], _int(manifest["as_of_height"]), bool(manifest["audit"]["ok"]), rows, props)


def feed_from_export(doc: dict[str, Any]) -> Feed:
    """The API's ``GET /api/campaigns/<slug>/export?format=json`` answer."""
    return feed_from_files(doc["files"])


def public_events(feed: Feed) -> list[Event]:
    out: list[Event] = []
    for r in feed.rows:
        if r["memo_type"] == "donation" and r["direction"] == "in":
            out.append(Event(f"donation:{r['txid']}", "donation", feed.slug, {
                "amount_zat": r["amount_zat"], "height": r["block_height"], "code": r["donor_code"]}))
        elif r["memo_type"] == "spend" and r["direction"] == "out":
            out.append(Event(f"spend:{r['txid']}", "spend", feed.slug, {
                "amount_zat": r["amount_zat"], "height": r["block_height"], "receipt": r["receipt_text"],
                "flag": r["flag"], "proposal": r["proposal"]}))
    for p in feed.proposals:
        base = {"id": p["id"], "requested_zat": p["requested_zat"], "deadline_height": p["deadline_height"]}
        out.append(Event(f"prop_open:{p['id']}", "prop_open", feed.slug, base))
        if p["status"] != "open":
            out.append(Event(f"prop_close:{p['id']}:{p['deadline_height']}", "prop_close", feed.slug, {
                **base, "status": p["status"], "yes_zat": p["yes_zat"], "no_zat": p["no_zat"]}))
    return out


def code_events(feed: Feed, codes: Iterable[str]) -> list[Event]:
    """Events about donor codes the caller was told (the donor's own): a confirmed donation, a vote
    on chain, and a closed proposal whose weight the donation gave."""
    out: list[Event] = []
    mine = set(codes)
    props = {p["id"]: p for p in feed.proposals}
    for r in feed.rows:
        code = r["donor_code"]
        if code not in mine or r["direction"] != "in":
            continue
        if r["memo_type"] == "donation":
            out.append(Event(f"mine_don:{r['txid']}", "mine_don", feed.slug, {
                "amount_zat": r["amount_zat"], "height": r["block_height"], "code": code}))
            for p in props.values():
                if p["status"] in DECIDED and r["block_height"] <= p["deadline_height"]:
                    out.append(Event(f"mine_dec:{p['id']}:{r['txid']}", "mine_dec", feed.slug, {
                        "id": p["id"], "status": p["status"], "code": code, "amount_zat": r["amount_zat"]}))
        elif r["memo_type"] == "vote" and r["proposal"]:
            out.append(Event(f"mine_vote:{r['txid']}", "mine_vote", feed.slug, {
                "id": _int(str(r["proposal"]).lstrip("P")), "choice": r.get("choice", ""), "code": code,
                "height": r["block_height"]}))
    return out
