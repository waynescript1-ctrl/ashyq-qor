"""python -m tools wishes [--record R] [--lang en|ru|kk] | --live [...]: donor wishes next to actual spending.

Offline (default): reads the committed testnet record docs/runs/donor-wishes-2026-12-20.json (the chain rows of the
run, as the fund's watch-only wallet listed them, and the campaign's categories), recomputes the summary with
core/wishes.py and compares it with the summary written in the record. PASS / FAIL, exit 1 on a difference.

--live: the testnet run itself (docs/WISHES.md). Sends the planned donations one at a time from a spending wallet
(``--from-port``, default 18232) to the run-2 fund (watch-only wallet ``--watch-port``, default 18272), each with a
wish memo ``AQ1|<slug>|<code>|#<category> ...``, then optionally one spend from the fund (``--fund-port``, default
18262) with ``AQ1|<slug>|OUT|#<category> <receipt>``; waits until the watch-only wallet shows every row confirmed,
and writes the record (.json) and the log (.txt). The RPC password comes from ZECD_RPC_PASSWORD or infra/.env and is
never printed. Main net is refused.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import wishes as W  # noqa: E402
from core.memo import donation_memo, generate_donor_code, parse_memo, spend_memo  # noqa: E402
from core.models import LedgerTx  # noqa: E402
from core.zip321 import payment_uri, zat_to_zec_str  # noqa: E402

RECORD = ROOT / "docs" / "runs" / "donor-wishes-2026-12-20.json"
LOG = ROOT / "docs" / "runs" / "donor-wishes-2026-12-20.txt"
FORMAT = "ashyq-qor-donor-wishes/1"
EXPLORER = "https://testnet.cipherscan.app/tx/{txid}"

SLUG = "paws-wishes"
CAMPAIGN = {
    "slug": SLUG, "title_kk": "Баспанадағы жануарларға көмек", "title_ru": "Помощь животным приюта",
    "title_en": "Help for the shelter's animals", "address": "auto", "goal_zat": 10_000_000, "mode": "report",
    "categories": [
        {"code": "food", "title_kk": "Азық", "title_ru": "Корм", "title_en": "Food"},
        {"code": "med", "title_kk": "Дәрі", "title_ru": "Лекарства", "title_en": "Medicine"},
        {"code": "vet", "title_kk": "Емдеу", "title_ru": "Лечение", "title_en": "Treatment"},
        {"code": "warm", "title_kk": "Жылу", "title_ru": "Тепло", "title_en": "Heating"},
    ],
}
# (wish or None, zat, note): three wishes for medicine, one for food, one without a wish
PLAN = [("med", 400_000, "for the cats"), ("food", 300_000, ""), ("med", 200_000, "spasibo"),
        (None, 100_000, "no preference"), ("med", 100_000, "")]
SPEND = ("med", 300_000, "vet pharmacy: antibiotics, receipt 0412")


def rows_of(doc: dict[str, Any]) -> list[LedgerTx]:
    return [LedgerTx(txid=r["txid"], campaign_slug=None, direction=r["direction"], amount_zat=int(r["amount_zat"]),
                     memo_raw=r["memo"], donor_code=None, note="", block_height=r.get("block_height"),
                     confirmations=int(r.get("confirmations") or 0), seen_at=r.get("seen_at") or "")
            for r in doc["rows"]]


def check_record(path: Path, lang: str = "en", out=print) -> int:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("format") != FORMAT:
        out(f"FAIL {path}: format is not {FORMAT}")
        return 1
    camp = doc["campaign"]
    cats = W.check_categories(camp.get("categories"))
    mode = W.check_mode(camp.get("mode"))
    got = W.summarize(rows_of(doc), camp["slug"], cats)
    out(f"campaign {camp['slug']} (mode {mode}), {len(doc['rows'])} testnet rows from the watch-only wallet")
    for r in doc["rows"]:
        pm = parse_memo(r["memo"])
        tag = "donation" if pm.kind == "donation" else pm.kind
        out(f"  {r['direction']:3} {zat_to_zec_str(int(r['amount_zat'])):>8} ZEC  {tag:8}  txid {r['txid']}  {r['memo']}")
    for line in W.lines(got, lang):
        out("  " + line)
    ok = got == doc["summary"]
    out(("PASS" if ok else "FAIL") + " summary recomputed from the chain rows "
        + ("equals" if ok else "differs from") + " the recorded one")
    return 0 if ok else 1


# --- the live run -----------------------------------------------------------------------------------------------


def _rpc(port: int):
    from core.chain_zecd import ZecdRpc, _read_env_file
    import os

    pw = os.environ.get("ZECD_RPC_PASSWORD") or _read_env_file(ROOT / "infra" / ".env").get("ZECD_RPC_PASSWORD")
    if not pw:
        raise SystemExit("no RPC password: set ZECD_RPC_PASSWORD or create infra/.env")
    return ZecdRpc(f"http://127.0.0.1:{port}/", "zec", pw)


def live(a: argparse.Namespace, out=print) -> int:
    from core.chain_zecd import ZecdChain, send_with_memo

    if a.watch_port == 18282 or a.from_port == 18282 or a.fund_port == 18282:
        raise SystemExit("refused: 18282 is a main net wallet")
    watch = ZecdChain(_rpc(a.watch_port))
    info = watch.rpc.call("getblockchaininfo")
    if str(info.get("chain")) not in ("test", "testnet", "regtest"):
        raise SystemExit(f"refused: the watch wallet is on {info.get('chain')!r}, not testnet")
    if watch.rpc.call("getwalletinfo").get("private_keys_enabled"):
        raise SystemExit("refused: the watch wallet holds spending keys")
    address = str(watch.new_address())
    sender = _rpc(a.from_port)
    state_path = Path(a.state)
    st = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"sent": []}

    def save() -> None:
        state_path.write_text(json.dumps(st, indent=1), encoding="utf-8")

    def wait(txid: str, direction: str) -> LedgerTx:
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.timeout:
            for t in watch.list_transactions():
                if t.txid == txid and t.direction == direction and t.block_height and t.confirmations >= 1:
                    return t
            time.sleep(15)
        raise SystemExit(f"{txid} not seen by the watch-only wallet in {a.timeout:.0f} s")

    plan = PLAN[: a.count]
    for i, (wish, zat, note) in enumerate(plan):
        if i < len(st["sent"]):
            continue
        memo = donation_memo(SLUG, generate_donor_code(), W.with_wish(wish, note))
        uri = payment_uri(address, zat, memo)  # the donor's ZIP 321 link; paid exactly as it says
        out(f"donation {i + 1}/{len(plan)}: {zat_to_zec_str(zat)} ZEC, memo {memo!r}")
        txid = send_with_memo(sender, address, zat, memo)
        st["sent"].append({"txid": txid, "direction": "in", "uri": uri})
        save()
        t = wait(txid, "in")
        out(f"  txid {txid} mined at {t.block_height}")
    if a.spend and len(st["sent"]) == len(plan):
        wish, zat, text = SPEND
        memo = spend_memo(SLUG, W.with_wish(wish, text))
        to = str(_rpc(a.to_port).call("getnewaddress", "", "orchard")) if a.to_port else address
        out(f"spend: {zat_to_zec_str(zat)} ZEC, memo {memo!r}")
        txid = send_with_memo(_rpc(a.fund_port), to, zat, memo)
        st["sent"].append({"txid": txid, "direction": "out"})
        save()
        t = wait(txid, "out")
        out(f"  txid {txid} mined at {t.block_height}")
    ours = {(x["txid"], x["direction"]) for x in st["sent"]}
    rows = [t for t in watch.list_transactions() if (t.txid, t.direction) in ours]
    rows.sort(key=lambda t: (t.block_height or 0, t.txid))
    cats = W.check_categories(CAMPAIGN["categories"])
    doc = {
        "format": FORMAT,
        "network": "testnet",
        "note": "rows as the run-2 fund's watch-only wallet lists them (amount = what the fund received or paid); "
                "the summary is core.wishes.summarize over them. Re-run: python -m tools wishes",
        "campaign": {k: v for k, v in CAMPAIGN.items() if k != "address"},
        "rows": [{"txid": t.txid, "direction": t.direction, "amount_zat": t.amount_zat, "memo": t.memo_raw,
                  "block_height": t.block_height, "confirmations": 1, "seen_at": t.seen_at} for t in rows],
        "summary": W.summarize(rows, SLUG, cats),
    }
    Path(a.record).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    lines: list[str] = []
    check_record(Path(a.record), "en", lines.append)
    lines.append("")
    lines.append("Explorer links (testnet):")
    lines += [f"  {EXPLORER.format(txid=t.txid)}" for t in rows]
    Path(a.log).write_text("Donor wishes, live testnet run 2026-12-20 (python -m tools wishes --live)\n\n"
                           + "\n".join(lines) + "\n", encoding="utf-8")
    out("\n".join(lines))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools wishes", description=__doc__.split("\n\n")[0])
    ap.add_argument("--record", default=str(RECORD))
    ap.add_argument("--lang", choices=("en", "ru", "kk"), default="en")
    ap.add_argument("--live", action="store_true", help="send the testnet run (needs the wallets)")
    ap.add_argument("--count", type=int, default=len(PLAN))
    ap.add_argument("--spend", action="store_true", help="--live: also one spend from the fund with a category")
    ap.add_argument("--from-port", type=int, default=18232)
    ap.add_argument("--watch-port", type=int, default=18272)
    ap.add_argument("--fund-port", type=int, default=18262)
    ap.add_argument("--to-port", type=int, default=0, help="--live: the spend goes to this wallet's address")
    ap.add_argument("--state", default=str(ROOT / "data" / "wishes-live-state.json"))
    ap.add_argument("--log", default=str(LOG))
    ap.add_argument("--timeout", type=float, default=1800.0)
    a = ap.parse_args(argv)
    if a.live:
        Path(a.state).parent.mkdir(parents=True, exist_ok=True)
        return live(a)
    return check_record(Path(a.record), a.lang)


if __name__ == "__main__":
    sys.exit(main())
