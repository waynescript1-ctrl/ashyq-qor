"""python -m tools txids [--offline] [--record] [--no-save] [--root DIR]

Every transaction the project claims, re-checked on chain in one step.

Scans README.md, docs/**/*.md and everything under docs/runs/ for full 64-hex txids, dedupes
them and asks a public explorer API (CipherScan, no key, no wallet) whether each exists:

  testnet  https://api.testnet.cipherscan.app/api/tx/<txid>
  mainnet  https://api.mainnet.cipherscan.app/api/tx/<txid>   (read-only lookup, nothing else)

A 64-hex string counts as a claimed txid when it sits in an explorer link (/tx/ or
/transactions/), right after the word txid / tx / transaction, in a JSON field named txid,
txids, *_txid or explorer, or in a CSV column named txid. Other 64-hex strings (sha256 digests,
block hashes, keys) are not txids and are skipped. The network comes from the link's host, else
from the line or JSON object ("mainnet", "network": "main"), else testnet; if the txid is not on
the hinted network, the other one is tried too.

Prints one row per txid (short txid, network, where claimed, found, height, confirmations) and
"N of M claimed transactions found on chain". The result is saved to the system temp folder
(<tmp>/ashyq-qor-txids-<date>.json), so the working copy stays clean; with --record it is saved to
the tracked docs/runs/txids-<date>.json instead (the dated record the README links to).

--offline  no network: checks the format and that every txid named in a .md file has an explorer
           link somewhere in the docs. Exit 1 if one has none.

Exit code: 0 all found, 1 some not found (or unlinked with --offline), 2 the explorer could not be
asked for some txid. An explorer only proves that a shielded transaction exists at a height;
amounts and memos need the fund's viewing key (docs/INDEPENDENT_VERIFICATION.md).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
API = {"testnet": "https://api.testnet.cipherscan.app/api/tx/{txid}",
       "mainnet": "https://api.mainnet.cipherscan.app/api/tx/{txid}"}
UA = "ashyq-qor-txids/1"
HEX64 = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{64}(?![0-9a-fA-F])")
LINK = re.compile(r"https?://([a-z0-9.-]+)/(?:[a-z]+/)?(?:tx|transactions)/([0-9a-f]{64})(?![0-9a-fA-F])", re.I)
CONTEXT = re.compile(r"\b(?:txids?|tx|transactions?)\b[\s:=`'\"\[(]{0,4}$", re.I)
TXID_KEYS = re.compile(r"^(?:txids?|tx|.+_txid)$", re.I)
TEXT_SUFFIXES = {".md", ".txt", ".csv", ".json"}


@dataclass
class Claim:
    txid: str
    where: str  # file:line, relative to the root
    network: str | None  # hint; None = unknown
    linked: bool
    md: bool


@dataclass
class Tx:
    txid: str
    hint: str
    claims: list[str] = field(default_factory=list)
    linked: bool = False
    in_md: bool = False
    network: str = ""
    found: bool | None = None
    height: int | None = None
    confirmations: int | None = None
    error: str = ""


def norm_net(value: Any) -> str | None:
    v = str(value or "").strip().lower()
    if v in ("main", "mainnet"):
        return "mainnet"
    if v in ("test", "testnet"):
        return "testnet"
    return None


def host_net(host: str) -> str:
    return "testnet" if "testnet" in host.lower() else "mainnet"


def line_net(line: str) -> str | None:
    low = line.lower()
    if "testnet" in low or "--network test" in low:
        return "testnet"
    if "mainnet" in low or "main net" in low or "--network main" in low:
        return "mainnet"
    return None


def scan_text(text: str, rel: str, md: bool) -> list[Claim]:
    """Txids in prose, Markdown or plain text: explorer links and hex right after txid/tx."""
    out: list[Claim] = []
    for n, line in enumerate(text.splitlines(), 1):
        linked_spans = []
        for m in LINK.finditer(line):
            out.append(Claim(m.group(2).lower(), f"{rel}:{n}", host_net(m.group(1)), True, md))
            linked_spans.append(m.span(2))
        for m in HEX64.finditer(line):
            if any(a <= m.start() < b for a, b in linked_spans):
                continue
            if CONTEXT.search(line[max(0, m.start() - 24):m.start()]):
                out.append(Claim(m.group(0), f"{rel}:{n}", line_net(line), False, md))
    return out


def _line_of(text: str, needle: str) -> int:
    i = text.find(needle)
    return text.count("\n", 0, i) + 1 if i >= 0 else 1


def scan_json(text: str, rel: str) -> list[Claim]:
    """Txids in JSON fields named txid, txids, *_txid, or explorer links in any string."""
    try:
        doc = json.loads(text)
    except ValueError:
        return scan_text(text, rel, md=False)
    out: list[Claim] = []

    def walk(o: Any, key: str, net: str | None) -> None:
        if isinstance(o, dict):
            net = norm_net(o.get("network")) or net
            for k, v in o.items():
                walk(v, str(k), net)
        elif isinstance(o, list):
            for v in o:
                walk(v, key, net)
        elif isinstance(o, str):
            for m in LINK.finditer(o):
                t = m.group(2).lower()
                out.append(Claim(t, f"{rel}:{_line_of(text, t)}", host_net(m.group(1)), True, False))
            if TXID_KEYS.match(key) and HEX64.fullmatch(o):
                out.append(Claim(o, f"{rel}:{_line_of(text, o)}", net, False, False))

    top = norm_net(doc.get("network")) if isinstance(doc, dict) else None
    walk(doc, "", top)
    return out


def scan_csv(text: str, rel: str) -> list[Claim]:
    out = scan_text(text, rel, md=False)
    rows = list(csv.reader(io.StringIO(text)))
    if rows and "txid" in [h.strip().lower() for h in rows[0]]:
        col = [h.strip().lower() for h in rows[0]].index("txid")
        for n, row in enumerate(rows[1:], 2):
            if col < len(row) and HEX64.fullmatch(row[col].strip()):
                out.append(Claim(row[col].strip(), f"{rel}:{n}", line_net(",".join(row)), False, False))
    return out


def corpus(root: Path) -> list[Path]:
    files = [root / "README.md"] if (root / "README.md").is_file() else []
    docs = root / "docs"
    if docs.is_dir():
        files += sorted(docs.rglob("*.md"))
        runs = docs / "runs"
        if runs.is_dir():
            files += sorted(p for p in runs.rglob("*") if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES
                            and not p.name.startswith("txids-"))
    seen, out = set(), []
    for p in files:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def scan(root: Path = ROOT) -> list[Claim]:
    claims: list[Claim] = []
    for p in corpus(root):
        rel = p.relative_to(root).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        suf = p.suffix.lower()
        if suf == ".json":
            claims += scan_json(text, rel)
        elif suf == ".csv":
            claims += scan_csv(text, rel)
        else:
            claims += scan_text(text, rel, md=suf == ".md")
    return claims


def dedupe(claims: list[Claim]) -> list[Tx]:
    """One entry per txid, in order of first claim; a link's network beats a text hint."""
    txs: dict[str, Tx] = {}
    for c in claims:
        t = txs.setdefault(c.txid, Tx(c.txid, hint=""))
        if c.where not in t.claims:
            t.claims.append(c.where)
        if c.network and (c.linked and not t.linked or not t.hint):
            t.hint = c.network
        t.linked |= c.linked
        t.in_md |= c.md
    for t in txs.values():
        t.hint = t.hint or "testnet"
    return list(txs.values())


Fetch = Callable[[str, str], "dict | None"]


def fetch_cipherscan(network: str, txid: str, timeout: float = 20) -> dict | None:
    """The explorer's record of txid, or None if it says not found. Raises on other failures."""
    req = urllib.request.Request(API[network].format(txid=txid), headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def lookup(tx: Tx, fetch: Fetch = fetch_cipherscan) -> Tx:
    other = "mainnet" if tx.hint == "testnet" else "testnet"
    errors = []
    for net in (tx.hint, other):
        try:
            rec = fetch(net, tx.txid)
        except Exception as e:  # noqa: BLE001 - network trouble is reported, not raised
            errors.append(f"{net}: {type(e).__name__}")
            continue
        if rec and str(rec.get("txid", tx.txid)).lower() == tx.txid:
            tx.network, tx.found = net, True
            h = rec.get("blockHeight")
            tx.height = int(h) if h not in (None, "") else None
            c = rec.get("confirmations")
            tx.confirmations = int(c) if c is not None else None
            tx.error = ""
            return tx
    tx.network = tx.hint
    if errors and len(errors) == 2:
        tx.found, tx.error = None, "; ".join(errors)
    else:
        tx.found, tx.error = False, "; ".join(errors)
    return tx


def _where(t: Tx, width: int = 46) -> str:
    s = t.claims[0] + (f" (+{len(t.claims) - 1})" if len(t.claims) > 1 else "")
    return s if len(s) <= width else ".." + s[-(width - 2):]


def table(txs: list[Tx], offline: bool) -> str:
    lines = [f"{'txid':<19} {'network':<8} {'claimed in':<46} " + ("linked" if offline else "found  height    conf")]
    for t in txs:
        short = f"{t.txid[:8]}..{t.txid[-8:]}"
        if offline:
            tail = "yes" if t.linked else ("NO" if t.in_md else "-")
            lines.append(f"{short:<19} {t.hint:<8} {_where(t):<46} {tail}")
        else:
            found = {True: "yes", False: "NO", None: "?"}[t.found]
            h = "" if t.height is None else str(t.height)
            c = "" if t.confirmations is None else str(t.confirmations)
            lines.append(f"{short:<19} {t.network:<8} {_where(t):<46} {found:<6} {h:<9} {c}")
    return "\n".join(lines)


def record(txs: list[Tx], when: dt.datetime) -> dict:
    found = sum(1 for t in txs if t.found)
    return {
        "checked_at": when.isoformat(timespec="seconds"),
        "source": {k: v.replace("{txid}", "<txid>") for k, v in API.items()},
        "command": "python -m tools txids",
        "claimed": len(txs), "found": found,
        "not_found": [t.txid for t in txs if t.found is False],
        "unchecked": [t.txid for t in txs if t.found is None],
        "by_network": {n: sum(1 for t in txs if t.found and t.network == n) for n in ("testnet", "mainnet")},
        "rows": [{"txid": t.txid, "network": t.network, "found": t.found, "height": t.height,
                  "confirmations": t.confirmations, "claimed_in": t.claims, **({"error": t.error} if t.error else {})}
                 for t in txs],
    }


def main(argv: list[str] | None = None, *, fetch: Fetch = fetch_cipherscan) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools txids", description=__doc__.split("\n\n")[1])
    ap.add_argument("--offline", action="store_true", help="no network: format and explorer links only")
    ap.add_argument("--record", action="store_true", help="write the tracked docs/runs/txids-<date>.json "
                    "(default: the system temp folder)")
    ap.add_argument("--no-save", action="store_true", help="write no file at all")
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(argv)

    txs = dedupe(scan(a.root))
    bad = [t.txid for t in txs if not HEX64.fullmatch(t.txid)]
    if a.offline:
        unlinked = [t for t in txs if t.in_md and not t.linked]
        print(table(txs, offline=True))
        print(f"\n{len(txs)} claimed txids, format ok: {len(txs) - len(bad)}; "
              f"named in .md without an explorer link: {len(unlinked)}")
        for t in unlinked:
            print(f"  NO LINK {t.txid} {', '.join(t.claims)}")
        return 1 if bad or unlinked else 0

    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        list(pool.map(lambda t: lookup(t, fetch), txs))
    print(table(txs, offline=False))
    found = sum(1 for t in txs if t.found)
    missing = [t for t in txs if t.found is False]
    unchecked = [t for t in txs if t.found is None]
    print(f"\n{found} of {len(txs)} claimed transactions found on chain"
          f" (testnet {sum(1 for t in txs if t.found and t.network == 'testnet')},"
          f" mainnet {sum(1 for t in txs if t.found and t.network == 'mainnet')})")
    for t in missing:
        print(f"  NOT FOUND {t.txid} {', '.join(t.claims)}")
    for t in unchecked:
        print(f"  UNCHECKED {t.txid} ({t.error})")
    if not a.no_save:
        now = dt.datetime.now(dt.timezone.utc)
        if a.record:
            out = a.root / "docs" / "runs" / f"txids-{now.date().isoformat()}.json"
        else:
            out = Path(tempfile.gettempdir()) / f"ashyq-qor-txids-{now.date().isoformat()}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(record(txs, now), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"saved {out.relative_to(a.root).as_posix() if out.is_relative_to(a.root) else out}")
    return 2 if unchecked else (1 if missing else 0)


if __name__ == "__main__":
    raise SystemExit(main())
