"""Auditor pack: one campaign's books as files an accountant opens and a script re-checks.

Built only from :class:`core.audit.Audit` (the rows a viewing key shows, the recomputed totals,
tallies and checks), so nothing here is a second source of truth and nothing goes beyond what
the public ledger shows: donors appear only as their 8-character code.

    ledger.csv         one row per mined chain row of the campaign
    proposals.csv      tally, quorum, finality status and flags per proposal
    balance_check.json derived balance next to the watch-only wallet's balance
    manifest.json      sha256 of the other files, the audit result, the re-derivable totals
    README.txt         the columns in kk, ru and en

The zip is deterministic: sorted rows, files stored (not compressed) in sorted order with a fixed
timestamp, so the same chain data gives the same bytes. :func:`verify_pack` recomputes the
hashes and re-derives the totals from the rows.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any

from .audit import Audit, _csv_safe, _zec, canonical_json, sha256_hex
from .explorer import tx_template, tx_url
from .memo import parse_memo

PACK_FORMAT = "ashyq-qor-auditor-pack/1"
FILES = ("README.txt", "balance_check.json", "ledger.csv", "manifest.json", "proposals.csv")
LEDGER_COLUMNS = ["block_height", "time", "txid", "direction", "memo_type", "campaign", "amount_zat", "amount_zec",
                  "donor_code", "proposal", "choice", "receipt_text", "flag", "explorer"]
PROPOSAL_COLUMNS = ["proposal", "campaign", "status", "finalized", "deadline_height", "requested_zat", "yes_zat",
                    "no_zat", "yes_voters", "no_voters", "eligible_zat", "quorum_zat", "quorum_met", "spent_zat",
                    "flags", "digest", "anchor_txid", "anchor_height"]
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)


def _csv(columns: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _spend_flags(a: Audit) -> dict[str, str]:
    return {s["txid"]: s["flag"] for t in a.tallies.values() for s in t["spends"] if s.get("flag")}


def pack_rows(a: Audit, slug: str):
    return [r for r in a.rows if r.campaign_slug == slug and r.block_height is not None]


def ledger_csv(a: Audit, slug: str, network: str) -> bytes:
    tpl = tx_template(network)
    flags = _spend_flags(a)
    rows = []
    for r in pack_rows(a, slug):
        pm = parse_memo(r.memo_raw)
        # the memo text is shown only for spends (the receipt); donation notes are the donor's own words
        rows.append([r.block_height, r.seen_at, r.txid, r.direction, r.kind, slug, r.amount_zat, _zec(r.amount_zat),
                     r.donor_code or "", f"P{pm.proposal_id}" if pm.proposal_id else "", pm.choice or "",
                     _csv_safe(pm.text) if r.kind == "spend" else "", flags.get(r.txid, ""), tx_url(r.txid, tpl)])
    return _csv(LEDGER_COLUMNS, rows)


def proposals_csv(a: Audit, slug: str) -> bytes:
    rows = []
    for pid, t in a.tallies.items():
        p = t["proposal"]
        if p["campaign_slug"] != slug:
            continue
        anchor = t.get("anchor") or {}
        met = t["quorum_zat"] == 0 or t["yes_zat"] + t["no_zat"] >= t["quorum_zat"]
        rows.append([f"P{pid}", slug, t["status"], str(t["finalized"]).lower(), p["deadline_height"], p["amount_zat"],
                     t["yes_zat"], t["no_zat"], t["yes_voters"], t["no_voters"], t["eligible_zat"], t["quorum_zat"],
                     str(met).lower(), t["spent_zat"], " ".join(t["flags"]), p["digest"], anchor.get("txid", ""),
                     anchor.get("block_height", "")])
    return _csv(PROPOSAL_COLUMNS, rows)


def balance_doc(a: Audit, slug: str, wallet_balance_zat: int | None) -> dict[str, Any]:
    c, f = a.campaigns[slug], a.fund
    doc: dict[str, Any] = {
        "as_of_height": a.as_of,
        "campaign": {"slug": slug, "raised_zat": c.raised_zat, "spent_zat": c.spent_zat, "balance_zat": c.balance_zat},
        "fund": {"raised_zat": f.raised_zat, "spent_zat": f.spent_zat, "derived_balance_zat": f.balance_zat},
        "wallet_balance_zat": wallet_balance_zat,
        "note": "The wallet holds the whole fund (all campaigns), so it is compared with the fund's derived balance.",
    }
    if wallet_balance_zat is None:
        doc["status"], doc["difference_zat"] = "not_available", None
    else:
        doc["difference_zat"] = wallet_balance_zat - f.balance_zat
        doc["status"] = "match" if doc["difference_zat"] == 0 else "mismatch"
    return doc


def _readme() -> bytes:
    cols = "block_height, time, txid, direction (in/out), memo_type (donation, vote, anchor, spend, foreign, empty), " \
           "campaign, amount_zat, amount_zec, donor_code, proposal, choice, receipt_text, flag, explorer"
    text = f"""ASHYQ QOR - AUDITOR PACK ({PACK_FORMAT})

[en]
Books of one campaign, from the public ledger only (what the fund's published viewing key shows).
ledger.csv: one row per mined transaction: {cols}.
  amount_zat is the exact amount (1 ZEC = 100000000 zat); amount_zec is the same, written out.
  donor_code is the 8-character public code of a donation or vote, never a name or address.
  receipt_text is the memo text of spends (the fund's receipt). flag: before_finality, before_deadline,
  not_approved, wrong_campaign = the spend is NOT counted against the proposal.
proposals.csv: per proposal the status, tally in zat (yes_zat, no_zat), quorum_zat and quorum_met,
  finalized (true once the tip is 10 blocks past the deadline), spent_zat (only unflagged spends), flags, digest.
balance_check.json: balance derived from the ledger next to the watch-only wallet's balance.
manifest.json: sha256 of each file, the audit result and the totals recomputed from the rows.
Check: python -m tools export --verify <this zip>. Amounts and dates come from the chain; a spreadsheet
may show long numbers in scientific notation: import txid and amount columns as text.

[ru]
Книги одной кампании только из публичного реестра (то, что показывает опубликованный ключ просмотра).
ledger.csv: строка на каждую подтверждённую транзакцию, столбцы выше. amount_zat - точная сумма
(1 ZEC = 100000000 zat), amount_zec - она же записью ZEC. donor_code - публичный 8-значный код
пожертвования или голоса, не имя и не адрес. receipt_text - текст чека в мемо расхода.
flag: before_finality, before_deadline, not_approved, wrong_campaign - расход НЕ засчитан по предложению.
proposals.csv: по каждому предложению статус, итог (yes_zat, no_zat), quorum_zat и quorum_met,
finalized (true, когда высота на 10 блоков позже срока), spent_zat (только расходы без флага), flags, digest.
balance_check.json: баланс из реестра рядом с балансом watch-only кошелька.
manifest.json: sha256 каждого файла, результат аудита и суммы, пересчитанные из строк.
Проверка: python -m tools export --verify <этот zip>. В таблице импортируйте txid и суммы как текст.

[kk]
Бір кампанияның кітабы тек ашық тізілімнен (жарияланған көру кілті көрсететін деректер).
ledger.csv: расталған әр транзакцияға бір жол, бағандар жоғарыда. amount_zat - нақты сома
(1 ZEC = 100000000 zat), amount_zec - сол сома ZEC түрінде. donor_code - қайырымдылық не дауыстың
ашық 8 таңбалы коды, есім де, мекенжай да емес. receipt_text - шығыстың мемодағы чек мәтіні.
flag: before_finality, before_deadline, not_approved, wrong_campaign - шығыс ұсыныс бойынша ЕСЕПКЕ ЖАТПАЙДЫ.
proposals.csv: әр ұсыныстың мәртебесі, қорытындысы (yes_zat, no_zat), quorum_zat және quorum_met,
finalized (биіктік мерзімнен 10 блок кейін болса true), spent_zat (белгісіз шығыстар ғана), flags, digest.
balance_check.json: тізілімнен шыққан баланс watch-only әмиян балансымен қатар.
manifest.json: әр файлдың sha256, аудит нәтижесі және жолдардан қайта есептелген сомалар.
Тексеру: python -m tools export --verify <осы zip>. Кестеде txid мен сомаларды мәтін ретінде импорттаңыз.
"""
    return text.encode("utf-8")


def build_pack(a: Audit, slug: str, network: str, wallet_balance_zat: int | None = None) -> dict[str, bytes]:
    """The five files of the pack for campaign ``slug`` (KeyError if it is not published)."""
    if slug not in a.campaigns:
        raise KeyError(slug)
    files = {"README.txt": _readme(), "ledger.csv": ledger_csv(a, slug, network),
             "proposals.csv": proposals_csv(a, slug),
             "balance_check.json": canonical_json(balance_doc(a, slug, wallet_balance_zat))}
    c = a.campaigns[slug]
    manifest = {
        "format": PACK_FORMAT, "campaign": slug, "network": network, "as_of_height": a.as_of,
        "files": {n: {"sha256": sha256_hex(b), "bytes": len(b)} for n, b in sorted(files.items())},
        "totals": {"rows": len(pack_rows(a, slug)), "raised_zat": c.raised_zat, "spent_zat": c.spent_zat,
                   "balance_zat": c.balance_zat},
        "audit": {"ok": a.ok, "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in a.checks]},
    }
    files["manifest.json"] = canonical_json(manifest)
    return files


def to_zip(files: dict[str, bytes]) -> bytes:
    """Stored (never compressed) entries in sorted order with a fixed timestamp: same files, same bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, _ZIP_TIME)
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            zi.create_system = 3
            z.writestr(zi, files[name])
    return buf.getvalue()


# --- verifier ----------------------------------------------------------------


def _read_csv(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


def _lf(b: bytes) -> bytes:
    return b.replace(b"\r\n", b"\n")


def verify_pack(blob: bytes) -> list[tuple[str, str, str]]:
    """(status, name, detail) lines, status PASS | WARN | FAIL. Hashes of the files, then totals
    re-derived from ledger.csv against the manifest, balance_check.json and proposals.csv."""
    out: list[tuple[str, str, str]] = []

    def add(st: str, name: str, detail: str = "") -> None:
        out.append((st, name, detail))

    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = z.namelist()
            files = {n: z.read(n) for n in names}
    except (zipfile.BadZipFile, ValueError) as e:
        return [("FAIL", "zip", f"not a readable zip: {e}")]
    if sorted(names) != sorted(FILES) or len(names) != len(set(names)):
        return [("FAIL", "file list", f"expected {', '.join(FILES)}; found {', '.join(names)}")]
    try:
        manifest = json.loads(files["manifest.json"].decode("utf-8"))
        if manifest.get("format") != PACK_FORMAT:
            raise ValueError("wrong format")
        listed = manifest["files"]
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return [("FAIL", "manifest.json", f"unreadable: {e}")]

    ends_ok = True
    for n in FILES:
        if n == "manifest.json":
            continue
        want = (listed.get(n) or {}).get("sha256") if isinstance(listed, dict) else None
        got = sha256_hex(files[n])
        if got == want:
            add("PASS", f"sha256 {n}", got[:16])
        elif want and sha256_hex(_lf(files[n])) == want:
            files[n] = _lf(files[n])  # a tool turned LF into CRLF on the way: same content
            add("WARN", f"sha256 {n}", "matches after converting Windows line endings (CRLF) back to LF")
        else:
            ends_ok = False
            add("FAIL", f"sha256 {n}", "the file differs from the manifest: it was changed")
    if not ends_ok:
        return out

    try:
        rows = _read_csv(files["ledger.csv"])
        derived = {"raised_zat": 0, "spent_zat": 0}
        spent_by_p: dict[str, int] = {}
        seen = set()
        for r in rows:
            amt = int(r["amount_zat"])
            if r["amount_zec"] != f"{amt // 100_000_000}.{amt % 100_000_000:08d}":
                raise ValueError(f"amount_zec of {r['txid'][:12]} does not match amount_zat")
            key = (r["txid"], r["direction"])
            if key in seen:
                raise ValueError(f"row {r['txid'][:12]} listed twice")
            seen.add(key)
            if r["direction"] == "in":
                derived["raised_zat"] += amt
            elif r["direction"] == "out":
                derived["spent_zat"] += amt
                if r["proposal"] and r["memo_type"] == "spend" and not r["flag"]:
                    spent_by_p[r["proposal"]] = spent_by_p.get(r["proposal"], 0) + amt
            else:
                raise ValueError(f"bad direction {r['direction']!r}")
        derived["balance_zat"] = derived["raised_zat"] - derived["spent_zat"]
        derived["rows"] = len(rows)
        tot = manifest["totals"]
        same = all(tot.get(k) == v for k, v in derived.items())
        add("PASS" if same else "FAIL", "totals re-derived from ledger.csv",
            f"{len(rows)} rows, raised {derived['raised_zat']}, spent {derived['spent_zat']}, balance {derived['balance_zat']} zat"
            + ("" if same else f"; the manifest says {tot}"))
        bal = json.loads(files["balance_check.json"].decode("utf-8"))
        ok = bal["campaign"] == {"slug": manifest["campaign"], "raised_zat": derived["raised_zat"],
                                 "spent_zat": derived["spent_zat"], "balance_zat": derived["balance_zat"]}
        add("PASS" if ok else "FAIL", "balance_check.json campaign figures = ledger.csv", "")
        if bal["status"] == "match":
            add("PASS", "wallet balance", f"derived fund balance = wallet balance {bal['wallet_balance_zat']} zat")
        elif bal["status"] == "mismatch":
            add("FAIL", "wallet balance", f"difference {bal['difference_zat']} zat between the ledger and the wallet")
        else:
            add("WARN", "wallet balance", "no watch-only wallet was compared when the pack was made")
        props = _read_csv(files["proposals.csv"])
        bad = [p["proposal"] for p in props if int(p["spent_zat"]) != spent_by_p.get(p["proposal"], 0)]
        add("FAIL" if bad else "PASS", "proposals.csv spent_zat = unflagged spends in ledger.csv",
            "differs for " + ", ".join(bad) if bad else f"{len(props)} proposals")
        flagged = [r["txid"][:12] for r in rows if r["flag"]]
        if flagged:
            add("WARN", "flagged spends", "not counted against a proposal: " + ", ".join(flagged))
        add("PASS" if manifest["audit"]["ok"] else "FAIL", "audit result in the manifest",
            f"{sum(1 for c in manifest['audit']['checks'] if c['ok'])}/{len(manifest['audit']['checks'])} checks")
    except (KeyError, ValueError, TypeError) as e:
        add("FAIL", "contents", f"cannot re-derive the totals: {e}")
    return out
