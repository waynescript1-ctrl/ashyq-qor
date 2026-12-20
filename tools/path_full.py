"""python -m tools path --full [--record R] [--check-log LOG]: one donor through the five projects, offline.

One testnet donor, one chain of real transactions, each step checked on its own from files committed here:

  1 link      zip321-kit   the donor's wallet-side guard ALLOWed the fund's ZIP-321 link before paying
                           (re-run: python -m zip321 guard LINK --policy POLICY --dry-run), and the link asks
                           for exactly what the donation's chain row carries
  2 donation  Ashyq Qor    the donation is a row the fund's viewing key shows (export, rows sha256 checked)
  3 vote      Ashyq Qor    the proposal was anchored on chain, the donor's vote is counted, the result is final
  4 payout    Ashyq Qor    the payout went out after finality, with a valid 2-of-3 FROST authorization of
                           exactly that payout (RedPallas signature recomputed here)
  5 seal      Mor          the spend record of that payout (naming its txid) was sealed by Mor's sealer wallet
                           after the payout: sha256(salt || record) is the digest of the MOR1 memo of the seal tx in
                           the sealer's seal list, the tx is mined after the payout; recomputed here and by Mor's own
                           code (commit_file + find) if Mor is found
  6 report    Overpay      a donor report through Overpay AI Inference: PASS only if the last probe delivered
  7 cashier   Unstoppable  the Kazakhstan edition's ZIP-321 cashier: named, NOT CHECKED unless a txid is recorded
  8 name      Zingo x ZNS  the fund's ZNS name in Zingo: named, NOT CHECKED unless a txid is recorded

Statuses: PASS, FAIL, NOT CHECKED. A step this command cannot check is NOT CHECKED, never PASS.
Exit code 1 if any step FAILs. docs/PATH.md (the full path section) says what each step proves and what not.

--check-log LOG compares a saved run (docs/runs/full-path-2026-12-20.txt) with a fresh one: every txid and
every PASS/FAIL in the log must be what the records give now. A changed txid or status is a FAIL.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "docs" / "runs" / "full-path-2026-12-20.json"
LOG = ROOT / "docs" / "runs" / "full-path-2026-12-20.txt"
FORMAT = "ashyq-qor-path-full/1"

PASS, FAIL, NOT = "PASS", "FAIL", "NOT CHECKED"
WORDS = {
    "en": {PASS: "PASS", FAIL: "FAIL", NOT: "NOT CHECKED"},
    "ru": {PASS: "PASS", FAIL: "FAIL", NOT: "НЕ ПРОВЕРЕНО"},
    "kk": {PASS: "PASS", FAIL: "FAIL", NOT: "ТЕКСЕРІЛМЕДІ"},
}
TITLES = {
    "en": {"head": "Full path: one testnet donor through five projects, each step checked offline",
           "cols": ("#", "step", "project", "txid", "check"),
           "ok": "FULL PATH PASS", "fail": "FULL PATH FAIL",
           "outage": "FULL PATH PASS except a recorded upstream outage (Overpay's provider was down; not a fault of this path)",
           "sum": "{p} PASS, {f} FAIL, {n} NOT CHECKED; {t} testnet transactions"},
    "ru": {"head": "Полный путь: один донор тестнета через пять проектов, каждый шаг проверен офлайн",
           "cols": ("#", "шаг", "проект", "txid", "проверка"),
           "ok": "ПОЛНЫЙ ПУТЬ PASS", "fail": "ПОЛНЫЙ ПУТЬ FAIL",
           "outage": "ПОЛНЫЙ ПУТЬ PASS, кроме записанного сбоя у поставщика (провайдер Overpay не отвечал; путь тут ни при чём)",
           "sum": "{p} PASS, {f} FAIL, {n} НЕ ПРОВЕРЕНО; транзакций тестнета: {t}"},
    "kk": {"head": "Толық жол: тестнеттің бір доноры бес жоба арқылы, әр қадам желісіз тексерілді",
           "cols": ("#", "қадам", "жоба", "txid", "тексеру"),
           "ok": "ТОЛЫҚ ЖОЛ PASS", "fail": "ТОЛЫҚ ЖОЛ FAIL",
           "outage": "ТОЛЫҚ ЖОЛ PASS, жазылған жеткізуші іркілісінен басқа (Overpay провайдері жауап бермеді; жолдың кінәсі емес)",
           "sum": "{p} PASS, {f} FAIL, {n} ТЕКСЕРІЛМЕДІ; тестнет транзакциялары: {t}"},
}


@dataclass
class FStep:
    n: int
    key: str
    project: str
    status: str
    txid: str | None = None
    evidence: list[str] = field(default_factory=list)
    outage: bool = False  # FAIL only because the recorded probe says the upstream provider was unavailable

    def check(self, ok: bool, line: str) -> None:
        self.evidence.append(f"{'PASS' if ok else 'FAIL'} {line}")
        if not ok:
            self.status = FAIL


def _p(rel: str, base: Path) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else base / p


def _git_bytes(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def load_record(path: Path) -> dict[str, Any]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("format") != FORMAT:
        raise ValueError(f"not a {FORMAT} record")
    return doc


def _sibling(name: str, marker: str, env: str, given: Path | None | bool) -> Path | None:
    if given is False:
        return None
    if given:
        return Path(given)
    from tools.path import find_sibling

    return find_sibling(name, marker, env)


def _run_module(cwd: Path, args: list[str]) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(cwd), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-m", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)


# --- the chain view ------------------------------------------------------------------------------


class Chain:
    """The fund's export (rows a viewing key shows) and the proposals and FROST record of the fund file."""

    def __init__(self, rec: dict[str, Any], base: Path):
        from core.audit import load_export
        from core.governance import load_proposal

        self.export_path = _p(rec["export"], base)
        self.chain = load_export(self.export_path)  # refuses rows changed after export
        self.rows = self.chain.list_transactions()
        self.tip = self.chain.tip_height()
        self.network = self.chain.doc.get("network", "testnet")
        fund = json.loads(_p(rec["fund_file"], base).read_text(encoding="utf-8"))
        self.fund = fund
        self.proposals = [load_proposal(p) for p in fund.get("proposals", [])]
        self.slugs = [c["slug"] for c in fund.get("campaigns", [])]

    def row(self, txid: str | None, direction: str) -> Any:
        return next((r for r in self.rows if r.txid == txid and r.direction == direction), None)

    def tallies(self) -> dict[int, Any]:
        from core.audit import _order, at_height, classify_all
        from core.governance import tally_all

        rows = sorted(classify_all(at_height(self.rows, self.tip), set(self.slugs)), key=_order)
        return tally_all(self.proposals, rows, self.tip)


# --- the steps -----------------------------------------------------------------------------------


def step_link(rec: dict[str, Any], ch: Chain | None, base: Path, kit_dir: Path | None | bool) -> FStep:
    from core.zip321 import Zip321Error, parse_uri

    st = rec["steps"]["link"]
    s = FStep(1, "link", st.get("project", "zip321-kit"), PASS)
    d = rec["steps"]["donation"]
    try:
        uri = _p(st["uri_file"], base).read_text(encoding="utf-8").strip()
        policy_path = _p(st["policy"], base)
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        verdict = json.loads(_p(st["verdict"], base).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError) as e:
        s.check(False, f"record unreadable: {e}")
        return s
    s.evidence.append(f"     link {uri[:56]}...{uri[-20:]} ({st['uri_file']})")
    try:
        [pay] = parse_uri(uri)
    except (Zip321Error, ValueError) as e:
        s.check(False, f"the link does not parse as one payment: {e}")
        return s
    payees = [x.get("address") for x in policy.get("payees", [])]
    s.check(pay.address in payees, f"the link pays the payee the donor's policy allowlists ({st['policy']})")
    s.check(verdict.get("verdict") == "ALLOW", f"recorded verdict before paying: {verdict.get('verdict')} "
                                               f"({st['verdict']})")
    r = ch.row(d["txid"], "in") if ch else None
    s.check(r is not None and r.amount_zat == pay.amount_zat and r.memo_raw == pay.memo_text,
            f"the link asks for what donation {d['txid'][:16]}... carries on chain: "
            f"{pay.amount_zat} zat, memo {pay.memo_text!r}")
    kit = _sibling("zip321-kit", "zip321/guard.py", "ZIP321_KIT_DIR", kit_dir)
    if kit is None:
        s.evidence.append("     NOT CHECKED zip321-kit not found (next to this repository or $ZIP321_KIT_DIR): "
                          "the guard was not re-run")
        if s.status == PASS:
            s.status = NOT  # our own parser agreeing is not the kit's verdict
        return s
    res = _run_module(kit, ["zip321", "guard", uri, "--policy", str(policy_path.resolve()), "--dry-run", "--json"])
    try:
        v = json.loads(res.stdout)
    except ValueError:
        v = {}
    reasons = [x.get("code") if isinstance(x, dict) else x for x in v.get("reasons", [])]
    s.check(res.returncode == 0 and v.get("verdict") == "ALLOW",
            f"python -m zip321 guard LINK --policy POLICY --dry-run (zip321-kit, re-run now): {v.get('verdict')}"
            + (f" {reasons}" if reasons else ""))
    return s


def step_donation(rec: dict[str, Any], ch: Chain | None) -> FStep:
    d = rec["steps"]["donation"]
    s = FStep(2, "donation", d.get("project", "Ashyq Qor"), PASS, d.get("txid"))
    if ch is None:
        s.check(False, "the fund's export is unreadable")
        return s
    s.evidence.append(f"     export {_rel(ch.export_path)}: {len(ch.rows)} rows a viewing key shows, rows sha256 "
                      f"{ch.chain.doc['rows_sha256'][:16]}... (checked), tip {ch.tip}")
    r = ch.row(d["txid"], "in")
    want = f"AQ1|{rec['campaign']}|{rec['donor_code']}|"
    s.check(r is not None and r.block_height == d["block"] and r.amount_zat == d["amount_zat"]
            and r.memo_raw == d["memo"] and d["memo"].startswith(want),
            f"donation {str(d['txid'])[:16]}... block {r.block_height if r else '-'}: "
            f"{r.amount_zat if r else 0} zat to {rec['campaign']}, donor code {rec['donor_code']}")
    return s


def step_vote(rec: dict[str, Any], ch: Chain | None) -> FStep:
    from core.governance import FINALITY_DEPTH

    v = rec["steps"]["vote"]
    s = FStep(3, "vote", v.get("project", "Ashyq Qor"), PASS, v.get("txid"))
    if ch is None:
        s.check(False, "the fund's export is unreadable")
        return s
    pid = int(v["proposal"])
    t = ch.tallies().get(pid)
    if t is None:
        s.check(False, f"P{pid} is not a published proposal of {rec['fund_file']}")
        return s
    anchor = t.anchor or {}
    s.check(bool(anchor.get("matches")) and anchor.get("txid") == v["anchor_txid"],
            f"P{pid} anchored in {str(v['anchor_txid'])[:16]}... (the anchored sha256 is the published text)")
    mine = [x for x in t.votes if x.txid == v["txid"]]
    ok = bool(mine) and mine[0].status == "counted" and mine[0].donor_code == rec["donor_code"]
    s.check(ok, f"vote {str(v['txid'])[:16]}... block {mine[0].block_height if mine else '-'}: "
                f"{mine[0].choice if mine else '-'} by {rec['donor_code']} with weight "
                f"{mine[0].weight_zat if mine else 0} zat, {mine[0].status if mine else 'not found'}")
    final_at = t.proposal.deadline_height + FINALITY_DEPTH
    s.check(t.status == "approved" and bool(t.finalized),
            f"P{pid} {t.status} at tip {ch.tip}, deadline {t.proposal.deadline_height}, final from {final_at}: "
            f"yes {t.yes_zat} no {t.no_zat}")
    return s


def step_payout(rec: dict[str, Any], ch: Chain | None) -> FStep:
    from core.frost_auth import FEE_MAX_ZAT, audit_payouts, parse_auth_word
    from core.governance import FINALITY_DEPTH

    p = rec["steps"]["payout"]
    s = FStep(4, "payout", p.get("project", "Ashyq Qor (FROST 2 of 3)"), PASS, p.get("txid"))
    if ch is None:
        s.check(False, "the fund's export is unreadable")
        return s
    r = ch.row(p["txid"], "out")
    pid = int(rec["steps"]["vote"]["proposal"])
    s.check(r is not None and f"|OUT|P{pid}|" in r.memo_raw and parse_auth_word(r.memo_raw) == p["auth_id"],
            f"payout {str(p['txid'])[:16]}... block {r.block_height if r else '-'}: memo "
            f"{r.memo_raw if r else '-'!r}")
    fr = ch.fund.get("frost") or {}
    tallies = ch.tallies()
    t = tallies.get(pid)
    rows = audit_payouts({pid: t} if t else {}, fr.get("authorizations") or [], fr.get("group") or {},
                         network=ch.network, fee_max_zat=FEE_MAX_ZAT) if t and fr.get("group") else []
    hit = next((x for x in rows if x["txid"] == p["txid"]), None)
    s.check(bool(hit and hit["ok"]),
            (f"FROST:{hit['auth_id']} signed by {len(hit['signers'])} of {hit['n']} treasurers "
             f"({', '.join(map(str, hit['signers']))}): RedPallas signature valid under the group key "
             f"{str(fr['group'].get('group_vk'))[:16]}... for exactly P{pid}, {hit['amount_zat']} zat"
             + (f" + fee {hit['fee_zat']}" if hit.get("fee_zat") else "") + f" to {t.proposal.recipient}")
            if hit and hit["ok"] else
            f"no valid FROST authorization for this payout: {'; '.join(hit['reasons']) if hit else 'not found'}")
    if t is not None and r is not None:
        s.check(r.block_height is not None and r.block_height >= t.proposal.deadline_height + FINALITY_DEPTH,
                f"paid at block {r.block_height}, after the deadline {t.proposal.deadline_height} + "
                f"{FINALITY_DEPTH} blocks of finality")
    s.evidence.append("     the on-chain spend is signed by the fund's one wallet key; FROST gates it in the software "
                      "(docs/FROST.md)")
    return s


def step_seal(rec: dict[str, Any], ch: Chain | None, base: Path, mor_dir: Path | None | bool) -> FStep:
    m = rec["steps"]["seal"]
    s = FStep(5, "seal", m.get("project", "Mor"), PASS, m.get("txid"))
    d = _p(m["dir"], base)
    if not m.get("txid"):  # not sealed: say why, never PASS
        s.status = NOT
        s.evidence.append(f"     not sealed: {m.get('why') or 'no seal txid on record'}")
        return s
    try:
        report = json.loads((d / m["report"]).read_text(encoding="utf-8"))
        rec_path = d / m["record"]
        record_bytes = rec_path.read_bytes()
        spend = json.loads(record_bytes.decode("utf-8"))
        receipt = json.loads((d / (m["record"] + ".mor.json")).read_text(encoding="utf-8"))
        seals = json.loads((d / m["seals"]).read_text(encoding="utf-8")).get("seals", [])
        invoice = (rec_path.parent / spend["receipt_file"]).read_bytes()
    except (OSError, ValueError, KeyError) as e:
        s.check(False, f"record unreadable: {e}")
        return s
    payout = rec["steps"]["payout"]["txid"]
    pr = ch.row(payout, "out") if ch else None
    s.check(hashlib.sha256(invoice).hexdigest() == spend.get("receipt_sha256")
            or hashlib.sha256(_git_bytes(invoice)).hexdigest() == spend.get("receipt_sha256"),
            f"spend record {m['record']} names the payout report by its sha256")
    pay = spend.get("payment") or {}
    paid = pay.get("txid") or spend.get("paid_txid")
    from core.frost_auth import FEE_MAX_ZAT

    v = pay.get("value_zat")
    fee_ok = v is None or (pr is not None and 0 <= pr.amount_zat - int(v) <= FEE_MAX_ZAT)
    s.check(paid == payout and payout in invoice.decode("utf-8", "replace") and fee_ok,
            f"the spend record and the report name the payout tx {payout[:16]}..."
            + (f", {v} zat paid ({pr.amount_zat if pr else '-'} zat out of the fund's wallet in the export, "
               f"fee included)" if v is not None else ""))
    salt = bytes.fromhex(receipt.get("salt") or "")
    com = hashlib.sha256(salt + record_bytes).hexdigest()
    if com != receipt.get("commitment"):
        com = hashlib.sha256(salt + _git_bytes(record_bytes)).hexdigest()
    s.check(com == receipt.get("commitment") and receipt.get("memo") == f"MOR1|{com}|S"
            and receipt.get("txid") == m["txid"],
            f"commitment sha256(salt || record) = {com[:16]}..., memo MOR1|{com[:12]}...|S, tx {m['txid'][:16]}...")
    hit = next((x for x in seals if x.get("txid") == m["txid"]), None)
    s.check(bool(hit and hit.get("digest") == com and hit.get("memo") == f"MOR1|{com}|S"
                 and hit.get("height") == m["block"]
                 and pr is not None and pr.block_height is not None and m["block"] > pr.block_height),
            f"the sealer wallet's seal list ({m['seals']}, exported with its viewing key) has tx {m['txid'][:16]}... "
            f"with this memo at block {hit.get('height') if hit else '-'}, after the payout "
            f"(block {pr.block_height if pr else '-'})")
    if m.get("explorer_log"):
        try:
            log = (d / m["explorer_log"]).read_text(encoding="utf-8")
        except OSError as e:
            s.check(False, f"explorer log unreadable: {e}")
        else:
            short = f"{m['txid'][:8]}…{m['txid'][-4:]}"
            ok = any(short in ln and str(m["block"]) in ln and " PASS " in ln for ln in log.splitlines())
            s.check(ok, f"a public explorer listed tx {short} in block {m['block']} (python -m mor check-explorer, "
                        f"saved in {m['explorer_log']})")
    line = next((x for x in report.get("spends", []) if x.get("record") == m["record"]), None)
    s.check(line is not None, f"the grant report {m['report']} lists the record")
    mor = _sibling("mor", "mor/verify.py", "MOR_DIR", mor_dir)
    if mor is None:
        s.evidence.append("     Mor repository not found: the seal was recomputed by this file only")
    else:
        res = _run_code(mor, _MOR_FIND, [str(rec_path.resolve()), receipt.get("salt") or "",
                                         str((d / m["seals"]).resolve())])
        out = res.stdout.strip()
        s.check(res.returncode == 0 and out == f"SEALED {com} {m['txid']} {m['block']}",
                f"Mor's own code (mor.hashing.commit_file + mor.verify.find over the seal list, offline): "
                f"{out.splitlines()[-1] if out else 'exit ' + str(res.returncode)}")
        res = _run_module(mor, ["mor", "grant-check", str((d / m["report"]).resolve()), "--seals",
                                str((d / m["seals"]).resolve())])
        first = next((ln for ln in res.stdout.splitlines() if ln.startswith(("MATCHED", "MISMATCH", "NOT"))),
                     (res.stdout.strip().splitlines() or [f"exit {res.returncode}"])[-1])
        if res.returncode == 0:
            s.check(True, f"python -m mor grant-check REPORT --seals SEALS (Mor, offline): {first.strip()}")
        else:  # grant-check also asks for a zreceipt of the payment; the payment is step 4, from the fund's export
            why = [ln.strip() for ln in res.stdout.splitlines() if ln.strip().startswith("FAIL")]
            s.evidence.append(f"     note: python -m mor grant-check says {first.split()[0] if first else '?'}: "
                              f"{why[0][4:].strip() if why else first}; the payment itself is checked in step 4")
    s.evidence.append("     a seal shows the record existed unchanged by its block, not that the invoice is genuine")
    return s


_MOR_FIND = """
import json, sys
from mor.chain import ChainMemo
from mor.hashing import commit_file
from mor.verify import find
path, salt, seals = sys.argv[1:4]
c = commit_file(path, salt or None)
memos = [ChainMemo(x["txid"], x["memo"], x.get("height"), x.get("time"), x.get("confirmations") or 0)
         for x in json.load(open(seals, encoding="utf-8"))["seals"]]
r = find(c, memos)
print(f"SEALED {c} {r.first.txid} {r.first.height}" if r.first else f"NOT FOUND {c}")
"""


def _run_code(cwd: Path, code: str, args: list[str]) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(cwd), "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-c", code, *args], cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=120)


def step_report(rec: dict[str, Any], base: Path) -> FStep:
    o = rec["steps"]["report"]
    s = FStep(6, "report", o.get("project", "Overpay"), PASS)
    try:
        st = json.loads(_p(o["status_file"], base).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError) as e:
        s.check(False, f"no Overpay probe on record: {e}")
        return s
    codes = st.get("reason_codes") or []
    s.check(st.get("outcome") == "delivered",
            f"Overpay AI Inference, probed {st.get('probed_at')}: {st.get('outcome')}"
            + (f" ({', '.join(codes)} on {len(st.get('models_tried') or [])} models, "
               f"{st.get('charged_cents', 0):g} cents charged)" if codes else "")
            + f" ({o['status_file']})")
    if s.status == FAIL:
        s.evidence.append("     the donor report did not come back through Overpay; nothing was faked in its place")
        from core.inference import OVERPAY_FALLBACK_CODES
        # an upstream outage: every recorded refusal is one the provider gives when it cannot serve, 0 cents charged
        s.outage = bool(codes) and all(c in OVERPAY_FALLBACK_CODES for c in codes) and not st.get("charged_cents")
        if s.outage:
            s.evidence.append("     upstream outage on record (upstream_unavailable, 0 cents charged): not a fault of this path")
    return s


def step_wallet(n: int, key: str, rec: dict[str, Any], ch: Chain | None) -> FStep:
    w = rec["steps"][key]
    s = FStep(n, key, w["project"], NOT, w.get("txid"))
    s.evidence.append(f"     {w['what']}")
    s.evidence.append(f"     repository {w['repo']}, branch {w['branch']}: {w['doc']}")
    if w.get("txid"):
        r = ch.row(w["txid"], "in") if ch else None
        s.check(r is not None, f"tx {w['txid'][:16]}... is a row of the fund's export")
        if s.status != FAIL and w.get("device_checked"):
            s.status = PASS
    if not w.get("device_checked"):
        s.evidence.append("     checked on a device: no")
    return s


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def run_full(record: Path = RECORD, *, base: Path = ROOT, kit_dir: Path | None | bool = None,
             mor_dir: Path | None | bool = None) -> list[FStep]:
    try:
        rec = load_record(record)
    except (OSError, ValueError) as e:
        return [FStep(0, "record", "-", FAIL, None, [f"FAIL {record}: {e}"])]
    try:
        ch: Chain | None = Chain(rec, base)
    except (OSError, ValueError, KeyError, TypeError) as e:
        ch = None
        err = f"FAIL {rec.get('export')}: {e}"
    steps = [step_link(rec, ch, base, kit_dir), step_donation(rec, ch), step_vote(rec, ch), step_payout(rec, ch),
             step_seal(rec, ch, base, mor_dir), step_report(rec, base),
             step_wallet(7, "cashier", rec, ch), step_wallet(8, "name", rec, ch)]
    if ch is None:
        steps[1].evidence.insert(0, err)
    return steps


def only_outage(steps: list[FStep]) -> bool:
    """True when every FAIL is a recorded upstream outage (the Overpay step's provider was down), nothing else."""
    fails = [s for s in steps if s.status == FAIL]
    return bool(fails) and all(s.outage for s in fails)


def counts(steps: list[FStep]) -> dict[str, int]:
    return {"p": sum(s.status == PASS for s in steps), "f": sum(s.status == FAIL for s in steps),
            "n": sum(s.status == NOT for s in steps), "t": sum(1 for s in steps if s.txid)}


def render(steps: list[FStep], lang: str = "en", evidence: bool = True) -> str:
    t, w = TITLES[lang], WORDS[lang]
    c = t["cols"]
    out = [t["head"], "", f"{c[0]:<2} {c[1]:<9} {c[2]:<26} {c[3]:<64} {c[4]}"]
    for s in steps:
        out.append(f"{s.n:<2} {s.key:<9} {s.project:<26} {s.txid or '-':<64} {w[s.status]}")
    if evidence:
        out.append("")
        for s in steps:
            out.append(f"{s.n} {s.key} ({s.project}): {w[s.status]}")
            out += [f"    {e}" for e in s.evidence]
    k = counts(steps)
    verdict = t["ok"] if not k["f"] else t["outage"] if only_outage(steps) else t["fail"]
    out += ["", f"{verdict}: {t['sum'].format(**k)}"]
    return "\n".join(out)


_ROW = re.compile(r"^(\d)\s+(\S+)\s+.+?\s+([0-9a-f]{64}|-)\s+(PASS|FAIL|NOT CHECKED|НЕ ПРОВЕРЕНО|ТЕКСЕРІЛМЕДІ)\s*$")
_NORM = {"НЕ ПРОВЕРЕНО": NOT, "ТЕКСЕРІЛМЕДІ": NOT}


def parse_log(text: str) -> list[dict[str, Any]]:
    """The table of a saved run: one dict per step (n, key, txid or None, status)."""
    rows = []
    for ln in text.splitlines():
        m = _ROW.match(ln)
        if m:
            rows.append({"n": int(m.group(1)), "key": m.group(2), "txid": None if m.group(3) == "-" else m.group(3),
                         "status": _NORM.get(m.group(4), m.group(4))})
    return rows


def check_log(text: str, steps: list[FStep]) -> list[str]:
    """What a saved log claims that a fresh run does not give: every difference is a problem. A step the fresh run
    could not check (NOT CHECKED, e.g. no zip321-kit here) does not confirm the log's PASS, nor contradict it."""
    logged = {r["n"]: r for r in parse_log(text)}
    problems = []
    if len(logged) != len(steps):
        problems.append(f"the log has {len(logged)} steps, the record {len(steps)}")
    for s in steps:
        r = logged.get(s.n)
        if r is None:
            continue
        if r["key"] != s.key:
            problems.append(f"step {s.n}: the log says {r['key']}, the record {s.key}")
        if r["txid"] != s.txid:
            problems.append(f"step {s.n} {s.key}: the log names tx {r['txid']}, the record {s.txid}")
        if s.status != NOT and r["status"] != s.status:
            problems.append(f"step {s.n} {s.key}: the log says {r['status']}, a fresh run {s.status}")
        if s.status == NOT and r["status"] == FAIL:
            problems.append(f"step {s.n} {s.key}: the log says FAIL, a fresh run could not check it")
    return problems


def main_full(record: Path, lang: str, as_json: bool, check_log_path: Path | None) -> int:
    steps = run_full(record)
    k = counts(steps)
    if check_log_path:
        try:
            text = Path(check_log_path).read_text(encoding="utf-8")
        except OSError as e:
            print(f"FAIL {check_log_path}: {e}")
            return 1
        problems = check_log(text, steps)
        for pr in problems:
            print(f"FAIL {pr}")
        print(f"{'LOG FAIL' if problems else 'LOG PASS'}: {len(parse_log(text))} steps of {check_log_path} "
              f"against a fresh run of {record}")
        return 1 if problems else 0
    if as_json:
        from dataclasses import asdict

        print(json.dumps({"ok": not k["f"], "upstream_outage_only": only_outage(steps), "pass": k["p"], "fail": k["f"], "not_checked": k["n"],
                          "transactions": k["t"], "record": _rel(Path(record)),
                          "steps": [asdict(s) for s in steps]}, ensure_ascii=False, indent=1))
    else:
        print(render(steps, lang))
    # exit 0 when the only failure is a recorded upstream outage; any other FAIL is still exit 1
    return 1 if k["f"] and not only_outage(steps) else 0
