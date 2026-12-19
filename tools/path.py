"""python -m tools path [--json] [--lang kk|ru|en]: one donation through the five tools, offline.

Every step reads records committed to this repository (testnet, 19 Dec 2026) and prints PASS, FAIL or
SKIP with its evidence (txid, block, file). Nothing touches the network and nothing is faked:

  1 link    the fund's ZIP-321 donation link is valid (checked by zip321-kit when it is installed or its
            repository sits next to this one; otherwise SKIP with the reason) and asks for exactly the
            amount and memo the chain row of the donation shows
  2 wallet  separate submission (Unstoppable Wallet, Kazakhstan edition): named, not run here
  3 name    separate submission (Zingo x ZNS profile check): named, not run here
  4 fund     the live round's export: the donation seen by the viewing-key audit, its vote counted, the
            payout after the review window and finality, the quarterly audit, a paid AI report bought
  5 seal    the fund's public documents are leaves of the Mor batch sealed in tx 975cd7e7... (block
            4762217): each proof recomputed offline (RFC 9162), plus `python -m mor verify` if Mor is found

Exit code 1 if any step FAILs; SKIP and separate submissions are not failures and are never PASS.
What each step proves and what it does not: docs/PATH.md.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# --- the records -----------------------------------------------------------------------------

LIVE_ROUND_EXPORT = ROOT / "docs" / "runs" / "live-round.audit.json"
WALLET_EXPORT = ROOT / "docs" / "runs" / "live-run-2.wallet-export.json"
PAID_REPORTS = ROOT / "docs" / "runs" / "paid-report-live.reports.txt"
PROOF_DIR = ROOT / "docs" / "path" / "mor" / "proofs"
SEAL_LIST = ROOT / "docs" / "path" / "mor" / "seals.testnet.json"
SEALED_DOCS = {  # the file a proof names -> where its bytes are in this repository
    "live-run-2.audit.json": ROOT / "docs" / "runs" / "live-run-2.audit.json",
    "paid-report-live.books.txt": ROOT / "docs" / "runs" / "paid-report-live.books.txt",
    "paid-report-live.reports.txt": ROOT / "docs" / "runs" / "paid-report-live.reports.txt",
    "quarterly-0-4761185.csv": ROOT / "docs" / "path" / "sealed" / "quarterly-0-4761185.csv",
    "quarterly-0-4761185.md": ROOT / "docs" / "path" / "sealed" / "quarterly-0-4761185.md",
}

# The donation this path follows: step 1 of docs/LIVE_ROUND.md (donor C, campaign auyl-mektep).
SLUG = "auyl-mektep"
DONOR_CODE = "77S25X98"
DONATION_TXID = "252ad922cffba4b9a71d9716abb3e26c4815c9b6f7cf9bfa821afb37a2805cc4"
DONATION_ZAT = 1_000_000  # 0.01 TAZ
DONATION_MEMO = f"AQ1|{SLUG}|{DONOR_CODE}|round Q4: school books"
PROPOSAL = 2
# The round's zip1016 numbers: recorded with the anchor steps and in docs/LIVE_ROUND.md, not on chain.
QUORUM_ZAT, REVIEW_UNTIL = 500_000, 4_762_197
QUARTER_FROM = 4_762_185
REPORT_NONCE = "4YE739S9HN"  # the paid AI report on auyl-mektep (docs/OVERPAY.md, live record)
REPORT_TXID = "d545601f44624023f624a58b2ccbcfcf58f5ad82ad4a58398f878d840d263bb2"

SEAL_TXID = "975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080"
SEAL_HEIGHT = 4_762_217

SEPARATE = {
    2: ("waynescript1-ctrl/unstoppable-kazakhstan",
        {"en": "Unstoppable Wallet, Kazakhstan edition (Android fork): Kazakh interface, tenge (KZT) prices, a "
               "ZIP-321 payment request with an AQ1 memo on Receive",
         "ru": "Unstoppable Wallet, казахстанская версия (форк Android): казахский интерфейс, цены в тенге (KZT), "
               "запрос оплаты ZIP-321 с memo AQ1 на экране Receive",
         "kk": "Unstoppable Wallet, Қазақстан нұсқасы (Android форкы): қазақша интерфейс, теңгемен (KZT) баға, "
               "Receive экранында AQ1 memo бар ZIP-321 төлем сұрауы"}),
    3: ("waynescript1-ctrl/zingo-zns-profile",
        {"en": "Zingo x ZNS: before a payment to a Zcash name, the wallet shows the name's public Zcash.me profile "
               "and whether it is verified (unit-tested, not run on a device)",
         "ru": "Zingo x ZNS: перед оплатой на имя Zcash кошелёк показывает публичный профиль Zcash.me и "
               "подтверждён ли он (проверено юнит-тестами, на устройстве не запускалось)",
         "kk": "Zingo x ZNS: Zcash атына төлемнің алдында әмиян атаудың жария Zcash.me профилін және оның "
               "расталғанын көрсетеді (юнит-тестпен тексерілген, құрылғыда іске қосылмаған)"}),
}

# --- texts -----------------------------------------------------------------------------------

T: dict[str, dict[str, str]] = {
    "en": {
        "head": "Path of one donation through five tools: committed testnet records, offline",
        "t1": "link: the fund's ZIP-321 donation link is valid",
        "t2": "wallet: paid from a wallet in tenge terms",
        "t3": "name: the recipient's name is checked before paying",
        "t4": "fund: donation seen, vote counted, payout by the rules, audit, paid AI report",
        "t5": "seal: the fund's public documents are in the Mor batch",
        "separate": "separate submission",
        "not_run": "not run by this command; this repository makes no claim about it",
        "repo": "repository",
        "proves": "what it proves",
        "sum_ok": "PATH PASS",
        "sum_fail": "PATH FAIL",
        "sum": "{passed} PASS, {failed} FAIL, {skipped} SKIP, {sep} separate submissions",
    },
    "ru": {
        "head": "Путь одного пожертвования через пять инструментов: записи тестнета из репозитория, офлайн",
        "t1": "ссылка: ссылка фонда ZIP-321 для пожертвования корректна",
        "t2": "кошелёк: оплата из кошелька в тенге",
        "t3": "имя: имя получателя проверено до оплаты",
        "t4": "фонд: пожертвование видно, голос учтён, выплата по правилам, аудит, платный ИИ-отчёт",
        "t5": "печать: публичные документы фонда в пакете Mor",
        "separate": "отдельная заявка",
        "not_run": "эта команда её не запускает; этот репозиторий ничего о ней не утверждает",
        "repo": "репозиторий",
        "proves": "что доказывает",
        "sum_ok": "ПУТЬ PASS",
        "sum_fail": "ПУТЬ FAIL",
        "sum": "{passed} PASS, {failed} FAIL, {skipped} SKIP, отдельных заявок: {sep}",
    },
    "kk": {
        "head": "Бір қайырмалдықтың бес құрал арқылы жолы: репозиторийдегі тестнет жазбалары, желісіз",
        "t1": "сілтеме: қордың ZIP-321 қайырмалдық сілтемесі дұрыс",
        "t2": "әмиян: төлем әмияннан теңгемен",
        "t3": "атау: алушының атауы төлемге дейін тексерілді",
        "t4": "қор: қайырмалдық көрінеді, дауыс есептелді, төлем ереже бойынша, аудит, ақылы ЖИ есебі",
        "t5": "мөр: қордың жария құжаттары Mor пакетінде",
        "separate": "бөлек өтінім",
        "not_run": "бұл команда оны іске қоспайды; бұл репозиторий ол туралы ештеңе айтпайды",
        "repo": "репозиторий",
        "proves": "нені дәлелдейді",
        "sum_ok": "ЖОЛ PASS",
        "sum_fail": "ЖОЛ FAIL",
        "sum": "{passed} PASS, {failed} FAIL, {skipped} SKIP, бөлек өтінімдер: {sep}",
    },
}
LANGS = tuple(T)


@dataclass
class Step:
    n: int
    key: str
    status: str  # PASS, FAIL, SKIP or SEPARATE
    title: str
    evidence: list[str] = field(default_factory=list)


def _rel(p: Path) -> str:
    try:
        return p.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def _git_bytes(data: bytes) -> bytes:
    """The bytes git stores for a text file: a Windows checkout may have turned LF into CRLF."""
    return data.replace(b"\r\n", b"\n")


# --- sibling repositories --------------------------------------------------------------------


def find_sibling(name: str, marker: str, env: str) -> Path | None:
    """A sibling repository: $ENV, else a folder NAME next to this checkout or next to any parent
    (a git worktree sits a few levels below the main checkout). Only read, never written."""
    if os.environ.get(env):
        p = Path(os.environ[env])
        return p if (p / marker).is_file() else None
    for anc in [ROOT, *ROOT.parents]:
        p = anc.parent / name
        if (p / marker).is_file():
            return p
    return None


def _zip321_lint(uri: str, kit_dir: Path | None | bool = None) -> tuple[dict[str, Any] | None, str]:
    """zip321-kit's lint report (its JSON) and how it ran, or (None, reason).

    kit_dir None: the installed library, else the sibling repository; False: neither (tests)."""
    if kit_dir is None and importlib.util.find_spec("zip321") is not None:
        try:
            from zip321.lint import lint  # type: ignore[import-not-found]
        except ImportError:
            pass
        else:
            return lint(uri, network="test").to_json("en"), "zip321-kit library (installed)"
    if kit_dir is None:
        kit_dir = find_sibling("zip321-kit", "zip321/lint.py", "ZIP321_KIT_DIR")
    if not kit_dir:
        return None, ("zip321-kit not found: install it (python -m pip install -e ../zip321-kit) or put its "
                      "repository next to this one, or set ZIP321_KIT_DIR")
    kit_dir = Path(kit_dir)
    if not (kit_dir / "zip321" / "lint.py").is_file():
        return None, f"zip321-kit not found at {kit_dir}"
    env = {**os.environ, "PYTHONPATH": str(kit_dir), "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "zip321", "lint", "--json", "--network", "test", uri],
                       cwd=kit_dir, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    try:
        return json.loads(r.stdout), f"python -m zip321 lint --network test (sibling {kit_dir.name})"
    except ValueError:
        return None, f"python -m zip321 lint gave no JSON (exit {r.returncode}): {r.stderr.strip()[:200]}"


# --- step 1: the link ------------------------------------------------------------------------


def _load_rows(export: Path) -> tuple[Any, list[Any]]:
    from core.audit import load_export

    chain = load_export(export)  # refuses a file whose rows do not match rows_sha256
    return chain, chain.list_transactions()


def fund_address(wallet_export: Path) -> str:
    """A receive address of the fund2 watch-only wallet, from its own committed transaction list."""
    rows = json.loads(wallet_export.read_text(encoding="utf-8"))["result"]
    for r in rows:
        if r.get("category") == "receive" and str(r.get("address", "")).startswith("utest1"):
            return r["address"]
    raise ValueError(f"{_rel(wallet_export)}: no receive address")


def step_link(lang: str = "en", *, export: Path = LIVE_ROUND_EXPORT, wallet_export: Path = WALLET_EXPORT,
              uri: str | None = None, kit_dir: Path | None | bool = None) -> Step:
    from core.zip321 import Zip321Error, parse_uri, payment_uri

    s = Step(1, "link", "PASS", T[lang]["t1"])
    ev = s.evidence
    try:
        address = fund_address(wallet_export)
        uri = uri or payment_uri(address, DONATION_ZAT, DONATION_MEMO)
        _, rows = _load_rows(export)
    except (OSError, ValueError, KeyError) as e:
        s.status, ev[:] = "FAIL", [f"record unreadable: {e}"]
        return s
    ev.append(f"link {uri[:60]}...{uri[-24:]}")
    ev.append(f"address: a receive address of the fund2 watch-only wallet ({_rel(wallet_export)})")
    try:
        pays = parse_uri(uri)
    except Zip321Error as e:
        s.status = "FAIL"
        ev.append(f"FAIL ashyq-qor's own parser refuses the link: {e}")
        return s
    p = pays[0]
    row = next((r for r in rows if r.txid == DONATION_TXID and r.direction == "in"), None)
    if row is None:
        s.status = "FAIL"
        ev.append(f"FAIL donation {DONATION_TXID[:16]}... is not in {_rel(export)}")
        return s
    same = len(pays) == 1 and p.amount_zat == row.amount_zat and p.memo_text == row.memo_raw
    ev.append(f"{'PASS' if same else 'FAIL'} the link asks for what tx {DONATION_TXID[:16]}... (block "
              f"{row.block_height}) carries: {row.amount_zat} zat, memo {row.memo_raw!r} ({_rel(export)})")
    if not same:
        s.status = "FAIL"
    report, how = _zip321_lint(uri, kit_dir)
    if report is None:
        ev.append(f"SKIP {how}")
        if s.status == "PASS":
            s.status = "SKIP"  # our own parser agreeing is not an independent check: never PASS here
        return s
    codes = [e.get("code") for e in report.get("errors", [])]
    warns = [w.get("code") for w in report.get("warnings", [])]
    ok = bool(report.get("ok")) and not codes
    ev.append(f"{'PASS' if ok else 'FAIL'} {how}: "
              + ("valid" if ok else "errors " + ", ".join(map(str, codes)))
              + (f"; warnings {', '.join(map(str, warns))}" if warns else ""))
    if not ok:
        s.status = "FAIL"
    return s


# --- steps 2 and 3 ---------------------------------------------------------------------------


def step_separate(n: int, lang: str = "en") -> Step:
    repo, what = SEPARATE[n]
    t = T[lang]
    return Step(n, "wallet" if n == 2 else "name", "SEPARATE", t[f"t{n}"],
                [f"{t['separate']}: {t['repo']} {repo}", f"{t['proves']}: {what[lang]}", t["not_run"]])


# --- step 4: the fund ------------------------------------------------------------------------


def step_fund(lang: str = "en", *, export: Path = LIVE_ROUND_EXPORT, reports: Path = PAID_REPORTS) -> Step:
    from core.governance import FINALITY_DEPTH, Zip1016Rule, load_proposal
    from tools.quarterly import quarterly, rule_audit

    s = Step(4, "fund", "PASS", T[lang]["t4"])
    ev = s.evidence

    def check(ok: bool, line: str) -> None:
        ev.append(f"{'PASS' if ok else 'FAIL'} {line}")
        if not ok:
            s.status = "FAIL"

    try:
        chain, rows = _load_rows(export)
        props = [load_proposal(p) for p in chain.doc["proposals"]]
        slugs, tip = list(chain.doc["slugs"]), chain.tip_height()
    except (OSError, ValueError, KeyError, TypeError) as e:
        s.status, ev[:] = "FAIL", [f"FAIL {_rel(export)}: {e}"]
        return s
    ev.append(f"source {_rel(export)}: {len(rows)} rows a viewing key shows, rows sha256 "
              f"{chain.doc['rows_sha256'][:16]}... (checked), tip {tip}")
    rules = {SLUG: Zip1016Rule(quorum_zat=QUORUM_ZAT, review_until=REVIEW_UNTIL)}
    tallies, _ = rule_audit(rows, slugs, props, tip, rules)

    don = next((r for r in rows if r.txid == DONATION_TXID and r.direction == "in"), None)
    check(don is not None and don.memo_raw == DONATION_MEMO and don.amount_zat == DONATION_ZAT,
          f"donation {DONATION_TXID[:16]}... block {don.block_height if don else '-'}: "
          f"{don.amount_zat if don else 0} zat to {SLUG}, donor code {DONOR_CODE}")

    t = tallies.get(PROPOSAL)
    if t is None:
        check(False, f"P{PROPOSAL} is not in the export")
        return s
    votes = [v for v in t["votes"] if v["donor_code"] == DONOR_CODE]
    counted = [v for v in votes if v["status"] == "counted"]
    check(len(counted) == 1 and counted[0]["block_height"] > REVIEW_UNTIL and counted[0]["weight_zat"] == DONATION_ZAT,
          f"vote {counted[0]['txid'][:16]}... block {counted[0]['block_height']}: {counted[0]['choice']} on "
          f"P{PROPOSAL}, counted with weight {counted[0]['weight_zat']} zat" if counted else
          f"no counted vote of {DONOR_CODE} on P{PROPOSAL}")
    early = [v for v in t["votes"] if v["status"] == "voted_before_review_end"]
    if early:
        ev.append(f"     vote {early[0]['txid'][:16]}... block {early[0]['block_height']} fell inside the review "
                  f"window (to {REVIEW_UNTIL}): shown, not counted")
    dl = t["proposal"]["deadline_height"]
    spends = [x for x in t["spends"] if x.get("block_height") is not None]
    good = [x for x in spends if not x.get("flag") and x["block_height"] >= dl + FINALITY_DEPTH]
    check(t["status"] == "approved" and bool(spends) and len(good) == len(spends),
          (f"payout {good[0]['txid'][:16]}... block {good[0]['block_height']}: {good[0]['amount_zat']} zat, "
           f"P{PROPOSAL} {t['status']}, after the review window ({REVIEW_UNTIL}) and finality "
           f"({dl} + {FINALITY_DEPTH})") if good else
          f"P{PROPOSAL} {t['status']}: payouts flagged or missing "
          + ", ".join(f"{x['txid'][:12]} ({x.get('flag') or 'before finality'})" for x in spends))

    q = quarterly(rows, slugs, props, tip, QUARTER_FROM, tip, rules)
    k = sum(1 for _, ok, _ in q["checks"] if ok)
    check(q["ok"], f"quarterly report blocks {q['from_height']}..{q['to_height']}: "
                   f"{'AUDIT PASS' if q['ok'] else 'AUDIT FAIL'} {k}/{len(q['checks'])}"
                   + ("" if q["ok"] else "; " + "; ".join(n for n, ok, _ in q["checks"] if not ok)))

    from core.paid_report import parse_paid_memo

    pay = next((r for r in rows if r.txid == REPORT_TXID and r.direction == "in"), None)
    pm = parse_paid_memo(pay.memo_raw) if pay else None
    try:
        rec = _git_bytes(reports.read_bytes()).decode("utf-8")
    except OSError:
        rec = ""
    block = next((b for b in rec.split("----") if f"nonce: {REPORT_NONCE}" in b), "")
    delivered = "status: delivered" in block and f"campaign: {SLUG}" in block
    paid_ok = bool(pay and pm and pay.amount_zat >= 100_000 and REPORT_NONCE in pay.memo_raw and SLUG in pay.memo_raw)
    check(paid_ok and delivered,
          f"paid AI report {REPORT_NONCE}: payment {REPORT_TXID[:16]}... block {pay.block_height if pay else '-'}, "
          f"{pay.amount_zat if pay else 0} zat, memo {pay.memo_raw if pay else '-'!r}; "
          f"{'delivered' if delivered else 'no delivery record'} ({_rel(reports)})")
    return s


# --- step 5: the seal ------------------------------------------------------------------------


def _leaf(c: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + c).digest()


def _node(a: bytes, b: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + a + b).digest()


def root_from_path(commitment: str, index: int, size: int, path: list[str]) -> str | None:
    """RFC 9162 section 2.1.3.2: the root from one leaf and its audit path (None if the path is malformed).
    Written from the RFC, not copied from Mor, so the two implementations check each other."""
    if not (isinstance(index, int) and isinstance(size, int) and 0 <= index < size):
        return None
    fn, sn = index, size - 1
    r = _leaf(bytes.fromhex(commitment))
    for p_hex in path:
        p = bytes.fromhex(p_hex)
        if sn == 0:
            return None
        if fn & 1 or fn == sn:
            r = _node(p, r)
            while not fn & 1 and fn != 0:
                fn >>= 1
                sn >>= 1
        else:
            r = _node(r, p)
        fn >>= 1
        sn >>= 1
    return r.hex() if sn == 0 else None


def check_proof(data: bytes, proof: dict[str, Any]) -> tuple[bool, str]:
    """Offline: this exact file is leaf ``index`` of the batch root the proof's memo and tx name."""
    try:
        salt = bytes.fromhex(proof.get("salt") or "")
        commitment = hashlib.sha256(salt + data).hexdigest()
        if commitment != proof["commitment"]:
            return False, f"commitment {commitment[:16]}... is not the proof's: the file changed"
        root = root_from_path(commitment, proof["index"], proof["size"], proof["path"])
        if root is None or root != proof["root"]:
            return False, "the path does not lead to the proof's root"
        if proof.get("memo") != f"MOR1|{root}|B{proof['size']}":
            return False, "the memo does not carry this root"
        sealed = proof.get("sealed") or {}
        if proof.get("txid") != SEAL_TXID or sealed.get("txid") != SEAL_TXID or sealed.get("height") != SEAL_HEIGHT:
            return False, f"the proof names tx {str(proof.get('txid'))[:16]}... at {sealed.get('height')}, not the batch"
    except (KeyError, ValueError, TypeError) as e:
        return False, f"malformed proof: {e}"
    return True, f"leaf {proof['index'] + 1} of {proof['size']}, root {root[:16]}..."


def _mor_verify(mor_dir: Path, data: bytes, name: str, proof_path: Path) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / name
        f.write_bytes(data)
        env = {**os.environ, "PYTHONPATH": str(mor_dir), "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([sys.executable, "-m", "mor", "verify", str(f), "--proof", str(proof_path)],
                           cwd=mor_dir, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    first = (r.stdout.strip().splitlines() or [""])[0]
    return r.returncode == 0 and first.startswith("IN BATCH"), first.split("  ")[0] or f"exit {r.returncode}"


def step_seal(lang: str = "en", *, proof_dir: Path = PROOF_DIR, docs: dict[str, Path] | None = None,
              seal_list: Path = SEAL_LIST, mor_dir: Path | None | bool = None) -> Step:
    docs = SEALED_DOCS if docs is None else docs
    s = Step(5, "seal", "PASS", T[lang]["t5"])
    ev = s.evidence
    ev.append(f"batch tx {SEAL_TXID[:16]}... block {SEAL_HEIGHT} (Mor, testnet); proofs {_rel(proof_dir)}")
    if mor_dir is None:
        mor_dir = find_sibling("mor", "mor/verify.py", "MOR_DIR")
    for name, path in docs.items():
        pp = proof_dir / f"{name}.mor-proof.json"
        try:
            proof = json.loads(pp.read_text(encoding="utf-8"))
            raw = path.read_bytes()
        except (OSError, ValueError) as e:
            s.status = "FAIL"
            ev.append(f"FAIL {name}: {e}")
            continue
        data, note = raw, ""
        ok, why = check_proof(raw, proof)
        if not ok and _git_bytes(raw) != raw:
            ok2, why2 = check_proof(_git_bytes(raw), proof)
            if ok2:
                data, ok, why, note = _git_bytes(raw), ok2, why2, " (LF, as git stores it)"
        line = f"{'PASS' if ok else 'FAIL'} {_rel(path)}{note}: {why}"
        if ok and mor_dir:
            mok, mwhy = _mor_verify(Path(mor_dir), data, name, pp)
            line += f"; python -m mor verify: {mwhy}"
            ok = ok and mok
            line = ("PASS" if ok else "FAIL") + line[4:]
        ev.append(line)
        if not ok:
            s.status = "FAIL"
    if not mor_dir:
        ev.append("     Mor repository not found: proofs checked by this file's RFC 9162 code only")
    try:
        seals = json.loads(seal_list.read_text(encoding="utf-8")).get("seals", [])
        hit = next((x for x in seals if x.get("txid") == SEAL_TXID), None)
        ok = bool(hit and hit.get("height") == SEAL_HEIGHT and hit.get("kind") == "batch")
        ev.append(f"{'PASS' if ok else 'FAIL'} the sealer wallet's seal list ({_rel(seal_list)}) has tx "
                  f"{SEAL_TXID[:16]}... at block {hit.get('height') if hit else '-'}, memo "
                  f"{hit.get('memo') if hit else '-'}")
        if not ok:
            s.status = "FAIL"
    except (OSError, ValueError) as e:
        s.status = "FAIL"
        ev.append(f"FAIL seal list {_rel(seal_list)}: {e}")
    ev.append("     offline: that the tx carries this memo on chain is read from the records, not from a node "
              "(online: python -m mor verify FILE --proof P --ufvk-file KEY --chain zecd)")
    return s


# --- the command -----------------------------------------------------------------------------


def run(lang: str = "en") -> list[Step]:
    return [step_link(lang), step_separate(2, lang), step_separate(3, lang), step_fund(lang), step_seal(lang)]


def summary(steps: list[Step]) -> dict[str, int]:
    c = {k: sum(1 for s in steps if s.status == k) for k in ("PASS", "FAIL", "SKIP", "SEPARATE")}
    return {"passed": c["PASS"], "failed": c["FAIL"], "skipped": c["SKIP"], "sep": c["SEPARATE"]}


def render(steps: list[Step], lang: str = "en") -> str:
    t = T[lang]
    out = [t["head"], ""]
    for s in steps:
        word = t["separate"].upper() if s.status == "SEPARATE" else s.status
        out.append(f"{s.n} {word:<8} {s.title}")
        out += [f"    {e}" for e in s.evidence]
    c = summary(steps)
    out += ["", f"{t['sum_fail'] if c['failed'] else t['sum_ok']}: {t['sum'].format(**c)}"]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools path", description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true", help="machine-readable steps")
    ap.add_argument("--lang", choices=LANGS, default="en")
    a = ap.parse_args(argv)
    from .report import safe_stdout

    safe_stdout()
    steps = run(a.lang)
    c = summary(steps)
    if a.json:
        print(json.dumps({"ok": not c["failed"], **c, "steps": [asdict(s) for s in steps]},
                         ensure_ascii=False, indent=1))
    else:
        print(render(steps, a.lang))
    return 1 if c["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
