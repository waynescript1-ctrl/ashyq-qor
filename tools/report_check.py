"""python -m tools report-check REPORT [--fund ID | --from-export FILE | --ufvk KEY] [--json]

A treasurer's written spending report, line by line, against every outgoing payment the fund's
viewing key shows. REPORT is a plain CSV, a Markdown table or JSON with one line per payment:
date, amount (ZEC/TAZ, or tenge with ₸ / KZT), payee or label, purpose; optional campaign, txid.

The fund's spends are read the way the audit reads them (core.audit: the export file with its
rows_sha256 check, or a throwaway watch-only wallet from the UFVK) and every outgoing row is
counted, except the fund's own 0.0001 ZEC notes (proposal anchors, vetoes, milestone reports).

Verdict per line:
  MATCHED           the line is a real payment of this amount: txid, block, CipherScan link
  AMOUNT DIFFERS    the payment exists (same txid, or same invoice number and campaign), the amount does not
  NOT ON CHAIN      claimed, but no outgoing payment fits it
  DUPLICATE CLAIM   the payment it names was already claimed by an earlier line
  UNREPORTED SPEND  paid on chain, missing from the report
Exit code: 0 all lines matched and nothing unreported, 1 anything off, 2 unreadable input.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.audit import load_export
from core.explorer import tx_template, tx_url
from core.memo import parse_memo
from core.models import LedgerTx, ZAT_PER_ZEC

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "docs" / "runs"
DEFAULT_FUND = "anon-vote"  # the newest committed testnet export: every run's rows, 9 payouts
RATE_FILE = RUNS / "zec-kzt.rate.json"
FUND_NOTES = {"anchor", "veto", "report"}  # the fund's own memo notes, not payments

MATCHED, DIFFERS, NOT_ON_CHAIN, DUPLICATE, UNREPORTED = (
    "MATCHED", "AMOUNT DIFFERS", "NOT ON CHAIN", "DUPLICATE CLAIM", "UNREPORTED SPEND")

_WORD_RE = re.compile(r"[0-9a-zа-яёәғқңөұүһі]+")
_STOP = {"invoice", "receipt", "the", "and", "for", "with", "from", "first", "other", "run", "frost", "zec", "taz",
         "kzt", "payment", "paid", "pay", "of", "to", "in", "on", "a"}
_TXID_RE = re.compile(r"^[0-9a-f]{8,64}$")
_PID_RE = re.compile(r"^p(\d+)$")


class InputError(ValueError):
    pass


@dataclass
class Spend:
    txid: str
    block: int | None
    amount_zat: int
    date: str  # YYYY-MM-DD the wallet first saw it
    campaign: str
    proposal: int | None
    text: str
    link: str = ""


@dataclass
class Line:
    n: int  # line number in the report (1 = first data line)
    date: str
    amount_zat: int  # ZEC lines exact; tenge lines converted at the dated rate
    shown: str  # the amount as the treasurer wrote it
    kzt: bool
    payee: str
    purpose: str
    campaign: str = ""
    txid: str = ""


@dataclass
class Verdict:
    verdict: str
    line: Line | None
    spend: Spend | None
    note: str = ""
    delta_zat: int = 0  # line - spend for AMOUNT DIFFERS

    def to_dict(self) -> dict[str, Any]:
        return {"verdict": self.verdict, "line": asdict(self.line) if self.line else None,
                "spend": asdict(self.spend) if self.spend else None, "note": self.note, "delta_zat": self.delta_zat}


@dataclass
class Result:
    verdicts: list[Verdict] = field(default_factory=list)
    spends: list[Spend] = field(default_factory=list)
    fund_notes: int = 0
    source: str = ""
    rate: dict[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return all(v.verdict == MATCHED for v in self.verdicts)


# --- the fund's spends (same reading as core.audit) ----------------------------


def spends_from_rows(rows: list[LedgerTx], network: str) -> tuple[list[Spend], int]:
    """Every outgoing row is a spend except the fund's own notes; returns (spends, notes skipped)."""
    tmpl = tx_template(network)
    out, notes = [], 0
    for t in rows:
        if t.direction != "out":
            continue
        m = parse_memo(t.memo_raw)
        if m.kind in FUND_NOTES:
            notes += 1
            continue
        out.append(Spend(t.txid, t.block_height, t.amount_zat, (t.seen_at or "")[:10], m.campaign_slug or "",
                         m.proposal_id, m.text if m.kind == "spend" else (t.memo_raw or ""), tx_url(t.txid, tmpl)))
    out.sort(key=lambda s: (s.block if s.block is not None else 1 << 62, s.txid))
    return out, notes


def load_spends(fund: str | None = None, export: str | Path | None = None) -> tuple[list[Spend], int, str]:
    path = Path(export) if export else RUNS / f"{fund or DEFAULT_FUND}.export.json"
    if not path.is_file():
        known = sorted(p.name[: -len(".export.json")] for p in RUNS.glob("*.export.json"))
        raise InputError(f"no export for fund {fund!r} ({path.name}); known: {', '.join(known)}")
    chain = load_export(path)  # checks rows_sha256
    spends, notes = spends_from_rows(chain.list_transactions(), chain.doc.get("network", "testnet"))
    try:
        shown = path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        shown = str(path)
    return spends, notes, shown


def load_spends_ufvk(ufvk: str, birthday: int | None, server: str, timeout: int, network: str) -> tuple[list[Spend], int, str]:
    from core.auditor import throwaway_watch_wallet

    chain = throwaway_watch_wallet(ufvk, birthday, server=server, timeout=timeout)
    spends, notes = spends_from_rows(chain.list_transactions(), network)
    return spends, notes, f"watch-only wallet from the viewing key ({network})"


# --- the treasurer's report ------------------------------------------------------


def load_rate(path: Path = RATE_FILE) -> dict[str, Any] | None:
    try:
        r = json.loads(path.read_text(encoding="utf-8"))
        return r if int(r.get("kzt_per_zec", 0)) > 0 else None
    except (OSError, ValueError, TypeError):
        return None


_ALIASES = {
    "date": ("date", "day", "дата", "күні"),
    "amount": ("amount", "sum", "amount_zec", "zec", "сумма", "сома"),
    "currency": ("currency", "cur", "unit", "валюта"),
    "payee": ("payee", "label", "to", "recipient", "получатель", "алушы"),
    "purpose": ("purpose", "description", "memo", "for", "назначение", "мақсаты"),
    "campaign": ("campaign", "slug", "fund", "кампания"),
    "txid": ("txid", "tx", "transaction"),
}


def _pick(row: dict[str, str], key: str) -> str:
    low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
    for name in _ALIASES[key]:
        if low.get(name):
            return low[name]
    return ""


def parse_amount(text: str, currency: str, rate: dict[str, Any] | None) -> tuple[int, bool]:
    """(zatoshi, is_tenge). ZEC/TAZ to the zatoshi; tenge converted at the dated rate."""
    raw = f"{text} {currency}".strip()
    kzt = bool(re.search(r"₸|kzt|тг|тенге|теңге", raw, re.I))
    num = re.sub(r"[^\d.,\-]", "", text.replace("\u00a0", "").replace(" ", ""))
    if num.count(",") == 1 and "." not in num:
        num = num.replace(",", ".")
    num = num.replace(",", "")
    try:
        value = Decimal(num)
    except InvalidOperation:
        raise InputError(f"amount {text!r} is not a number") from None
    if value < 0:
        raise InputError(f"amount {text!r} is negative")
    if kzt:
        if not rate:
            raise InputError("a tenge amount needs the dated rate file docs/runs/zec-kzt.rate.json")
        value = value / Decimal(int(rate["kzt_per_zec"]))
    return int((value * ZAT_PER_ZEC).to_integral_value()), kzt


def _rows_markdown(text: str) -> list[dict[str, str]]:
    table = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("|")]
    cells = [[c.strip() for c in ln.strip("|").split("|")] for ln in table]
    cells = [c for c in cells if not all(re.fullmatch(r":?-{2,}:?", x or "--") for x in c)]
    if not cells:
        raise InputError("no Markdown table found")
    head = cells[0]
    return [dict(zip(head, c)) for c in cells[1:]]


def load_report(path: Path, rate: dict[str, Any] | None) -> list[Line]:
    text = path.read_text(encoding="utf-8-sig")
    suffix = path.suffix.lower()
    if suffix == ".json":
        doc = json.loads(text)
        rows = doc.get("lines") if isinstance(doc, dict) else doc
        if not isinstance(rows, list):
            raise InputError("JSON report: a list of lines, or {\"lines\": [...]}")
        rows = [{k: str(v) for k, v in r.items()} for r in rows]
    elif suffix in (".md", ".markdown"):
        rows = _rows_markdown(text)
    else:
        rows = list(csv.DictReader(io.StringIO(text)))
    lines = []
    for n, r in enumerate(rows, 1):
        amount = _pick(r, "amount")
        if not amount:
            raise InputError(f"line {n}: no amount")
        zat, kzt = parse_amount(amount, _pick(r, "currency"), rate)
        tx = _pick(r, "txid").lower()
        if tx and not _TXID_RE.match(tx):
            raise InputError(f"line {n}: txid {tx[:20]!r} is not hex")
        cur = _pick(r, "currency")
        lines.append(Line(n, _pick(r, "date"), zat, f"{amount} {cur}".strip(), kzt, _pick(r, "payee"),
                          _pick(r, "purpose"), _pick(r, "campaign"), tx))
    return lines


# --- matching ---------------------------------------------------------------------


def _tokens(s: str) -> tuple[set[str], set[str]]:
    words = set(_WORD_RE.findall((s or "").lower()))
    nums = {w for w in words if w.isdigit()}
    return nums, {w for w in words - nums if len(w) >= 3 and w not in _STOP}


def text_score(line: Line, s: Spend) -> int:
    """Shared invoice/receipt numbers weigh most; campaign and proposal next; words last."""
    ln, lw = _tokens(f"{line.purpose} {line.payee}")
    sn, sw = _tokens(s.text)
    score = 3 * len(ln & sn) + len(lw & sw)
    if line.campaign and line.campaign == s.campaign:
        score += 2
    pids = {int(m.group(1)) for w in _WORD_RE.findall(f"{line.purpose} {line.campaign}".lower()) if (m := _PID_RE.match(w))}
    if s.proposal is not None and s.proposal in pids:
        score += 2
    return score


def amount_fits(line: Line, s: Spend, kzt_tol: Decimal) -> bool:
    if not line.kzt:
        return line.amount_zat == s.amount_zat
    return abs(Decimal(line.amount_zat - s.amount_zat)) <= kzt_tol * Decimal(s.amount_zat)


def reconcile(lines: list[Line], spends: list[Spend], kzt_tol: Decimal = Decimal("0.02"),
              min_text: int = 3) -> list[Verdict]:
    """One verdict per report line (in report order), then one UNREPORTED SPEND per unclaimed payment."""
    claimed: dict[str, int] = {}  # txid -> report line that claimed it
    out: dict[int, Verdict] = {}

    def claim(line: Line, s: Spend, verdict: str, note: str = "") -> None:
        claimed[s.txid] = line.n
        out[line.n] = Verdict(verdict, line, s, note, line.amount_zat - s.amount_zat if verdict == DIFFERS else 0)

    # 1. lines that name a txid
    for line in lines:
        if not line.txid:
            continue
        s = next((x for x in spends if x.txid.startswith(line.txid)), None)
        if s is None:
            out[line.n] = Verdict(NOT_ON_CHAIN, line, None, "this txid is not an outgoing payment of the fund")
        elif s.txid in claimed:
            out[line.n] = Verdict(DUPLICATE, line, s, f"already claimed by line {claimed[s.txid]}")
        elif amount_fits(line, s, kzt_tol):
            claim(line, s, MATCHED)
        else:
            claim(line, s, DIFFERS, "same txid")
    rest = [ln for ln in lines if ln.n not in out]
    # 2. same amount (best text score breaks ties between equal amounts)
    for line in rest:
        cands = [s for s in spends if s.txid not in claimed and amount_fits(line, s, kzt_tol)]
        if cands:
            best = max(cands, key=lambda s: (text_score(line, s), -(s.block or 0)))
            claim(line, best, MATCHED)
    # 3. no payment of that amount: the same invoice/campaign with another amount, else a repeat, else invented
    for line in rest:
        if line.n in out:
            continue
        open_ = [(text_score(line, s), s) for s in spends if s.txid not in claimed]
        open_ = [(sc, s) for sc, s in open_ if sc >= min_text]
        if open_:
            sc, s = max(open_, key=lambda x: x[0])
            claim(line, s, DIFFERS, f"same {'invoice' if _tokens(line.purpose)[0] & _tokens(s.text)[0] else 'purpose'}")
            continue
        taken = [(text_score(line, s) + (min_text if amount_fits(line, s, kzt_tol) else 0), s)
                 for s in spends if s.txid in claimed]
        taken = [(sc, s) for sc, s in taken if sc >= min_text]
        if taken:
            _, s = max(taken, key=lambda x: x[0])
            out[line.n] = Verdict(DUPLICATE, line, s, f"already claimed by line {claimed[s.txid]}")
        else:
            out[line.n] = Verdict(NOT_ON_CHAIN, line, None, "no outgoing payment of this amount or for this invoice")
    verdicts = [out[ln.n] for ln in lines]
    verdicts += [Verdict(UNREPORTED, None, s, "paid, not in the report") for s in spends if s.txid not in claimed]
    return verdicts


def check(report: Path, spends: list[Spend], *, kzt_tol: Decimal = Decimal("0.02"),
          rate: dict[str, Any] | None = None) -> list[Verdict]:
    return reconcile(load_report(report, rate), spends, kzt_tol)


# --- output -----------------------------------------------------------------------


def zec(zat: int) -> str:
    return f"{Decimal(zat) / ZAT_PER_ZEC:.8f}".rstrip("0").rstrip(".") if zat else "0"


def totals(res: Result) -> dict[str, Any]:
    by: dict[str, int] = {}
    for v in res.verdicts:
        by[v.verdict] = by.get(v.verdict, 0) + 1
    # a tenge line that matched counts at the paid amount: the dated rate is approximate, the chain is not
    reported = sum(v.spend.amount_zat if v.verdict == MATCHED and v.line.kzt and v.spend else v.line.amount_zat
                   for v in res.verdicts if v.line)
    paid = sum(s.amount_zat for s in res.spends)
    unbacked = sum(v.line.amount_zat for v in res.verdicts if v.line and v.verdict in (NOT_ON_CHAIN, DUPLICATE))
    over = sum(v.delta_zat for v in res.verdicts if v.verdict == DIFFERS)
    hidden = sum(v.spend.amount_zat for v in res.verdicts if v.verdict == UNREPORTED and v.spend)
    return {"lines": sum(1 for v in res.verdicts if v.line), "spends_on_chain": len(res.spends), "counts": by,
            "reported_zat": reported, "paid_zat": paid, "difference_zat": reported - paid,
            "claimed_without_payment_zat": unbacked, "amount_differences_zat": over, "unreported_zat": hidden,
            "fund_notes_skipped": res.fund_notes, "pass": res.ok}


def render(res: Result, report_name: str) -> str:
    t = totals(res)
    out = [f"report-check  {report_name}", f"spends from   {res.source}: {t['spends_on_chain']} outgoing payments "
           f"({zec(t['paid_zat'])} ZEC), {t['fund_notes_skipped']} fund notes skipped (anchors, vetoes, reports)"]
    if res.rate:
        out.append(f"tenge lines   at {res.rate['kzt_per_zec']} ₸/ZEC ({res.rate.get('date', '?')}), within 2%")
    out.append("")
    for v in res.verdicts:
        where = f"line {v.line.n}" if v.line else "on chain"
        head = f"{v.verdict:<17} {where:<8}"
        if v.line:
            claim = f"{v.line.date} {v.line.shown} {v.line.payee} | {v.line.purpose}".strip()
            out.append(f"{head} {claim}")
        if v.spend:
            s = v.spend
            block = f"block {s.block}" if s.block is not None else "not mined at export"
            paid = f"paid {zec(s.amount_zat)} ZEC"
            if v.verdict == DIFFERS:
                paid += f" (report says {zec(v.line.amount_zat)}, {'+' if v.delta_zat > 0 else ''}{zec(v.delta_zat)} ZEC)"
            lead = " " * 27 if v.line else f"{head} "
            out.append(f"{lead}{paid}, {s.date}, {s.campaign or '-'}: {s.text[:60]}")
            out.append(" " * 27 + f"txid {s.txid}, {block}")
            if s.link:
                out.append(" " * 27 + s.link)
        if v.note and v.verdict != MATCHED:
            out.append(" " * 27 + f"-> {v.note}")
    c = t["counts"]
    out += ["", "totals",
            f"  report lines {t['lines']}: " + ", ".join(f"{k} {c[k]}" for k in (MATCHED, DIFFERS, NOT_ON_CHAIN, DUPLICATE) if c.get(k))
            + (f"; {UNREPORTED} {c[UNREPORTED]}" if c.get(UNREPORTED) else ""),
            f"  reported     {zec(t['reported_zat'])} ZEC",
            f"  paid         {zec(t['paid_zat'])} ZEC on chain",
            f"  difference   {zec(t['difference_zat'])} ZEC (report minus chain)",
            f"  claimed, never paid      {zec(t['claimed_without_payment_zat'])} ZEC",
            f"  overstated on real lines {zec(t['amount_differences_zat'])} ZEC",
            f"  paid, not reported       {zec(t['unreported_zat'])} ZEC",
            "",
            "PASS: every line is a real payment and every payment is in the report" if res.ok else
            f"FAIL: {sum(1 for v in res.verdicts if v.verdict != MATCHED)} of {len(res.verdicts)} items do not reconcile"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tools report-check", description=__doc__.split("\n\n")[0])
    p.add_argument("report", type=Path, help="the treasurer's report: .csv, .md (a table) or .json")
    src = p.add_mutually_exclusive_group()
    src.add_argument("--fund", help=f"a committed run: docs/runs/<ID>.export.json (default {DEFAULT_FUND})")
    src.add_argument("--from-export", metavar="FILE", help="any export (python -m core.audit export ... --out FILE)")
    src.add_argument("--ufvk", help="the fund's viewing key (or a file holding it): a throwaway watch-only wallet")
    p.add_argument("--birthday", type=int, help="birthday height of the UFVK")
    p.add_argument("--server", default="zecrocks", help="lightwalletd for --ufvk (default: zecrocks)")
    p.add_argument("--sync-timeout", type=int, default=600)
    p.add_argument("--network", default="testnet", help="for --ufvk: testnet or mainnet (explorer links)")
    p.add_argument("--kzt-tolerance", type=Decimal, default=Decimal("0.02"), help="tenge lines: share of the amount (0.02)")
    p.add_argument("--json", action="store_true", help="verdicts and totals as JSON")
    a = p.parse_args(argv)
    rate = load_rate()
    try:
        if a.ufvk:
            spends, notes, source = load_spends_ufvk(a.ufvk, a.birthday, a.server, a.sync_timeout, a.network)
        else:
            spends, notes, source = load_spends(a.fund, a.from_export)
        verdicts = reconcile(load_report(a.report, rate), spends, a.kzt_tolerance)
    except (OSError, ValueError, KeyError) as e:
        print(f"cannot read input: {e}", file=sys.stderr)
        return 2
    res = Result(verdicts, spends, notes, source, rate)
    if a.json:
        print(json.dumps({"source": source, "totals": totals(res), "verdicts": [v.to_dict() for v in verdicts]},
                         ensure_ascii=False, indent=1))
    else:
        print(render(res, a.report.as_posix()))
    return 0 if res.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
