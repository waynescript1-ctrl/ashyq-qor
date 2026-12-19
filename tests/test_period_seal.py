"""Payouts cite the last seal: campaign rule ``payout_needs_period_seal`` (core/governance.py, core/audit_seal.py).

The positive case uses the fund's real sealed period docs/seals/2026-Q4 (7 files, quarterly-4762185-4762252.md
among them, testnet tx 85baacf9..., block 4762782), read in place. Attacks work on copies under tmp_path.
Everything is offline."""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from core import votekey
from core.audit import audit, main as audit_main, parse_period_arg
from core.audit_seal import PERIOD_WHY, PeriodSeals, quarterly_report_name
from core.governance import (PAID_WITHOUT_PERIOD_SEAL, PeriodSealRule, check_milestones, proposal_digest,
                             tally_all)
from core.memo import (MEMO_MAX_BYTES, MemoError, anchor_memo, parse_memo, parse_period_seal, period_seal_word,
                       spend_memo, vote_memo)
from core.models import LedgerTx, Proposal

REPO = Path(__file__).resolve().parent.parent
SEALS = REPO / "docs" / "seals"
Q4 = ("2026-Q4", 4762185, 4762252)  # the live round's quarterly report: quarterly-4762185-4762252.md
SEAL_TX = "85baacf915970db92a149750a0feb67757f2c200747417d6b3a4a8f0b369f89d"
ROOT = "48a672f3bfc8798e1b4ac874f34ef88670e4b81575c814324d3c9fe66a9ac662"
SEAL_BLOCK = 4762782

ZEC = 100_000_000
SLUG = "period-test"
H0 = 4_762_000
DL = H0 + 50
BEFORE_END = 4_762_200  # approved and final, inside the period: nothing to cite yet
AFTER_END = 4_762_300  # the period ended, the seal (4762782) is not mined yet
AFTER_SEAL = 4_762_800
TIP = 4_762_900
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 100_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-19T12:00:00+00:00")


def proposal(pid=1):
    m = [{"title_kk": f"k{i}", "title_ru": f"r{i}", "title_en": f"e{i}", "amount_zat": ZEC // 2} for i in (1, 2)]
    return Proposal(id=pid, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                    recipient="r", deadline_height=DL, created_at="", milestones=check_milestones(m, ZEC))


def ledger(p, payouts):
    """Donations, the anchor, a yes vote, then ``payouts``: [(receipt, height, period_seal or None)]."""
    rows = [tx("in", 3 * ZEC, f"AQ1|{SLUG}|{CODES[0]}|", H0), tx("in", ZEC, f"AQ1|{SLUG}|{CODES[1]}|", H0),
            tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1),
            tx("in", 10_000, vote_memo(SLUG, p.id, CODES[0], "yes", 0, votekey.key_at(SEEDS[0], 0)), H0 + 10)]
    rows += [tx("out", ZEC // 4, spend_memo(SLUG, receipt, proposal_id=p.id, period_seal=ref), h)
             for receipt, h, ref in payouts]
    return rows


def check(periods=(Q4,), seals_dir=SEALS):
    return PeriodSeals(PeriodSealRule(periods=tuple(periods)), seals_dir)


def run(payouts, ev=None):
    p = proposal()
    return tally_all([p], ledger(p, payouts), TIP, period_seals={SLUG: ev or check()})[p.id]


def flagged(t, why, i=-1):
    s = t.spends[i]
    assert s["flag"] == PAID_WITHOUT_PERIOD_SEAL, s
    assert s["period_seal"]["ok"] is False and s["period_seal"]["why"] == why
    assert why in PERIOD_WHY and PAID_WITHOUT_PERIOD_SEAL in t.flags


# --- a synthetic sealed period, built exactly like tools/seal.py and Mör write one ------------------------------


def _leaf(c: str) -> bytes:
    return hashlib.sha256(b"\x00" + bytes.fromhex(c)).digest()


def make_period(base: Path, label: str, lo: int, hi: int, height: int, txid: str) -> str:
    """A two-file sealed period (its quarterly report and one more file) under ``base/label``; returns the root."""
    d = base / label
    (d / "documents").mkdir(parents=True)
    (d / "proofs").mkdir()
    docs = [(quarterly_report_name(lo, hi), f"# report {lo}-{hi}\n".encode()), ("notes.txt", b"public notes\n")]
    salts = [hashlib.sha256(label.encode() + bytes([i])).hexdigest() for i in range(2)]
    cs = [hashlib.sha256(bytes.fromhex(s) + data).hexdigest() for s, (_, data) in zip(salts, docs)]
    root = hashlib.sha256(b"\x01" + _leaf(cs[0]) + _leaf(cs[1])).hexdigest()
    files = []
    for i, ((name, data), salt, c) in enumerate(zip(docs, salts, cs)):
        (d / "documents" / name).write_bytes(data)
        proof = {"format": "mor-proof/1", "commitment": c, "salt": salt, "index": i, "size": 2,
                 "path": [_leaf(cs[1 - i]).hex()], "root": root, "txid": txid}
        (d / "proofs" / f"{name}.mor-proof.json").write_text(json.dumps(proof), encoding="utf-8")
        files.append({"file": f"documents/{name}", "source": name, "sha256": hashlib.sha256(data).hexdigest(),
                      "commitment": c, "leaf": i + 1, "leaves": 2, "root": root, "txid": txid, "block": height,
                      "proof": f"proofs/{name}.mor-proof.json"})
    (d / "seals.json").write_text(json.dumps({"format": "mor-seals/1", "network": "test", "seals": [
        {"txid": txid, "height": height, "memo": f"MOR1|{root}|B2"}]}), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({
        "format": "ashyq-qor-seals/1", "period": label, "root": root, "leaves": 2, "txid": txid, "block": height,
        "seal_list": "seals.json", "files": files}), encoding="utf-8")
    return root


Q3 = ("2026-Q3", 4761000, 4761185)
Q3_TX = "ab" * 32
Q3_BLOCK = 4761300


@pytest.fixture
def two_periods(tmp_path):
    """docs/seals/2026-Q4 copied, plus a sealed 2026-Q3 before it."""
    shutil.copytree(SEALS / "2026-Q4", tmp_path / "2026-Q4")
    q3_root = make_period(tmp_path, *Q3, Q3_BLOCK, Q3_TX)
    return tmp_path, q3_root


# --- memo grammar ------------------------------------------------------------------------------


def test_seal_word_is_the_last_word_of_the_receipt():
    memo = spend_memo(SLUG, "invoice 9", proposal_id=1, milestone=2, period_seal=(SEAL_TX, ROOT))
    assert memo == f"AQ1|{SLUG}|OUT|P1|M2|invoice 9 SEAL:{SEAL_TX}:{ROOT}"
    pm = parse_memo(memo)
    assert pm.kind == "spend" and pm.proposal_id == 1
    assert parse_period_seal(pm.text) == (SEAL_TX, ROOT)
    assert parse_period_seal(spend_memo(SLUG, "rent", period_seal=(SEAL_TX.upper(), ROOT))[len(f"AQ1|{SLUG}|OUT|"):]) \
        == (SEAL_TX, ROOT)  # the sender writes lower-case hex
    assert period_seal_word(SEAL_TX, ROOT) == f"SEAL:{SEAL_TX}:{ROOT}"


def test_seal_word_elsewhere_or_malformed_is_plain_text():
    word = f"SEAL:{SEAL_TX}:{ROOT}"
    assert parse_period_seal(f"{word} invoice 9") is None  # not the last word
    assert parse_period_seal(f"x{word}") is None
    assert parse_period_seal(f"invoice SEAL:{SEAL_TX.upper()}:{ROOT}") is None  # lower-case hex only
    assert parse_period_seal(f"invoice SEAL:{SEAL_TX}:{ROOT[:-1]}") is None
    assert parse_period_seal(f"invoice seal:{SEAL_TX}:{ROOT}") is None
    assert parse_period_seal(f"invoice {word}  ") == (SEAL_TX, ROOT)
    assert parse_period_seal(f"M1|{word}") == (SEAL_TX, ROOT)  # right after the milestone label
    assert parse_period_seal(None) is None
    with pytest.raises(MemoError):
        period_seal_word("abc", ROOT)


ZIP = (REPO / "docs" / "ZIP_DRAFT_PUBLIC_FUND_MEMOS.md").read_text(encoding="utf-8")
VEC = {name: [json.loads(line) for line in body.splitlines() if line.strip()]
       for name, body in re.findall(r"^```json (memo-period-seal[a-z-]*)\n(.*?)^```", ZIP, re.S | re.M)}


def test_zip_draft_vectors():
    assert set(VEC) == {"memo-period-seal-encode", "memo-period-seal"}
    for v in VEC["memo-period-seal-encode"]:
        kw = dict(v["kwargs"], period_seal=tuple(v["kwargs"]["period_seal"]))
        assert spend_memo(*v["args"], **kw) == v["memo"] and len(v["memo"].encode()) == v["bytes"]
    assert any(v["seal"] is None for v in VEC["memo-period-seal"])
    for v in VEC["memo-period-seal"]:
        pm = parse_memo(v["memo"])
        assert pm.kind == v["kind"] == "spend"
        ref = parse_period_seal(pm.text)
        assert (f"SEAL:{ref[0]}:{ref[1]}" if ref else None) == v["seal"]
    assert f"SEAL:{SEAL_TX}:{ROOT}" in ZIP


def test_truncation_cuts_the_receipt_never_the_seal_word():
    memo = spend_memo(SLUG, "x" * 600, proposal_id=1, truncate=True, period_seal=(SEAL_TX, ROOT))
    assert len(memo.encode()) <= MEMO_MAX_BYTES
    assert parse_period_seal(parse_memo(memo).text) == (SEAL_TX, ROOT)
    with pytest.raises(MemoError):
        spend_memo(SLUG, "x" * 600, proposal_id=1, period_seal=(SEAL_TX, ROOT))


def test_rule_validation():
    with pytest.raises(ValueError):
        PeriodSealRule(periods=())
    with pytest.raises(ValueError):
        PeriodSealRule(periods=(("2026-Q4", 10, 5),))
    with pytest.raises(ValueError):
        PeriodSealRule(periods=(("a", 0, 10), ("b", 10, 20)))  # overlap
    with pytest.raises(ValueError):
        PeriodSealRule(periods=(("../x", 0, 10),))
    r = PeriodSealRule.from_dict({"periods": [{"period": "2026-Q4", "from": Q4[1], "to": Q4[2]}]})
    assert r.periods == (Q4,) and PeriodSealRule.from_dict(r.to_dict()) == r
    with pytest.raises(ValueError):
        PeriodSealRule.from_dict({"periods": [{"period": "2026-Q4", "from": 1}]})
    assert parse_period_arg("2026-Q4:4762185:4762252") == Q4
    with pytest.raises(ValueError):
        parse_period_arg("2026-Q4:4762185")


# --- the real sealed period ------------------------------------------------------------------------


def test_the_real_2026_q4_seal_checks():
    ev = check().evidence(*Q4)
    assert ev == {"ok": True, "why": "", "txid": SEAL_TX, "root": ROOT, "seal_height": SEAL_BLOCK,
                  "period": "2026-Q4"}


def test_payout_after_the_real_seal_counts():
    t = run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))])
    s = t.spends[-1]
    assert "flag" not in s and t.spent_zat == ZEC // 4 and t.flags == []
    assert s["period_seal"] == {"ok": True, "why": "", "period": "2026-Q4", "txid": SEAL_TX, "root": ROOT,
                                "seal_height": SEAL_BLOCK}


def test_payout_before_the_period_end_needs_no_seal():
    t = run([("invoice 1", BEFORE_END, None)])
    assert "flag" not in t.spends[0] and "period_seal" not in t.spends[0] and t.spent_zat == ZEC // 4
    assert check()(None, Q4[2]) is None and check()(None, Q4[2] + 1)["why"] == "no_reference"


def test_rule_is_off_by_default():
    p = proposal()
    rows = ledger(p, [("invoice 9", AFTER_SEAL, None)])
    t = tally_all([p], rows, TIP)[p.id]
    assert "flag" not in t.spends[0] and "period_seal" not in t.spends[0] and t.spent_zat == ZEC // 4
    assert t.to_dict() == tally_all([p], rows, TIP, period_seals={})[p.id].to_dict()
    a = audit(rows, [SLUG], [p], TIP)
    assert a.ok and not any("period seal" in n for n, _, _ in a.checks)


# --- attacks ----------------------------------------------------------------------------------------


def test_payout_after_the_period_end_without_the_seal_word_is_flagged():
    t = run([("invoice 9", AFTER_SEAL, None)])
    flagged(t, "no_reference")
    assert t.spent_zat == 0


def test_seal_mined_after_the_payout_is_flagged():
    flagged(run([("invoice 9", AFTER_END, (SEAL_TX, ROOT))]), "sealed_after_payment")
    flagged(run([("invoice 9", SEAL_BLOCK, (SEAL_TX, ROOT))]), "sealed_after_payment")  # same block: not before
    assert "flag" not in run([("invoice 9", SEAL_BLOCK + 1, (SEAL_TX, ROOT))]).spends[0]


def test_root_mismatch_is_flagged():
    flagged(run([("invoice 9", AFTER_SEAL, (SEAL_TX, "cd" * 32))]), "root_mismatch")


def test_seal_of_another_period_is_flagged(two_periods):
    base, q3_root = two_periods
    ev = check((Q3, Q4), base)
    assert ev.evidence(*Q3)["ok"] and ev.evidence(*Q4)["ok"]
    flagged(run([("invoice 9", AFTER_SEAL, (Q3_TX, q3_root))], ev), "other_period")
    # an older seal of the sealer (Mör's first one, a real testnet seal, but no period's)
    flagged(run([("invoice 9", AFTER_SEAL, ("dacf40f5e30d0ce08d5f9e69baa09e75bdd70ccfcfd6cdc9946b7ba0bf2773b4", ROOT))],
                ev), "wrong_seal")
    # between the two period ends the Q3 seal is the one to cite
    t = run([("invoice 1", BEFORE_END, (Q3_TX, q3_root)), ("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], ev)
    assert [s.get("flag") for s in t.spends] == [None, None]
    assert t.spends[0]["period_seal"]["period"] == "2026-Q3"


def test_earlier_period_left_unsealed_is_flagged(tmp_path):
    shutil.copytree(SEALS / "2026-Q4", tmp_path / "2026-Q4")  # no 2026-Q3 folder: the fund never sealed it
    ev = check((Q3, Q4), tmp_path)
    t = run([("invoice 1", BEFORE_END, None), ("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], ev)
    flagged(t, "no_reference", 0)
    flagged(t, "earlier_period_unsealed")
    assert t.spends[-1]["period_seal"]["detail"] == "2026-Q3"


def test_forged_manifest_file_hash_is_flagged(tmp_path):
    shutil.copytree(SEALS / "2026-Q4", tmp_path / "2026-Q4")
    man = tmp_path / "2026-Q4" / "manifest.json"
    m = json.loads(man.read_text(encoding="utf-8"))
    for f in m["files"]:
        if f["file"].endswith(".md") and "quarterly" in f["file"]:
            f["sha256"] = hashlib.sha256(b"a quietly edited report").hexdigest()
    man.write_text(json.dumps(m), encoding="utf-8")
    t = run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], check(seals_dir=tmp_path))
    flagged(t, "file_changed")
    assert "quarterly-4762185-4762252.md" in t.spends[-1]["period_seal"]["detail"]


def test_edited_sealed_report_is_flagged(tmp_path):
    shutil.copytree(SEALS / "2026-Q4", tmp_path / "2026-Q4")
    doc = tmp_path / "2026-Q4" / "documents" / "quarterly-4762185-4762252.md"
    doc.write_bytes(doc.read_bytes() + b"\none more line\n")
    flagged(run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], check(seals_dir=tmp_path)), "file_changed")


def test_manifest_without_the_period_report_is_flagged():
    other = ("2026-Q4", 4762185, 4762260)  # the declared period's report would be quarterly-4762185-4762260.md
    t = run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], check((other,)))
    flagged(t, "report_not_sealed")


def test_seal_list_that_does_not_commit_to_the_root_is_flagged(tmp_path):
    shutil.copytree(SEALS / "2026-Q4", tmp_path / "2026-Q4")
    sl = tmp_path / "2026-Q4" / "seals.json"
    doc = json.loads(sl.read_text(encoding="utf-8"))
    for s in doc["seals"]:
        if s["txid"] == SEAL_TX:
            s["memo"] = f"MOR1|{'ef' * 32}|B7"
    sl.write_text(json.dumps(doc), encoding="utf-8")
    flagged(run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], check(seals_dir=tmp_path)), "root_not_in_memo")
    doc["seals"] = [s for s in doc["seals"] if s["txid"] != SEAL_TX]
    sl.write_text(json.dumps(doc), encoding="utf-8")
    flagged(run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], check(seals_dir=tmp_path)), "seal_tx_unknown")


def test_missing_manifest_is_flagged(tmp_path):
    flagged(run([("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))], check(seals_dir=tmp_path)), "no_manifest")


# --- the audit ------------------------------------------------------------------------------------------------


def test_audit_line_covers_proposal_payouts_and_plain_spends():
    p = proposal()
    rows = ledger(p, [("invoice 9", AFTER_SEAL, (SEAL_TX, ROOT))])
    rows.append(tx("out", 1000, spend_memo(SLUG, "rent", period_seal=(SEAL_TX, ROOT)), AFTER_SEAL + 1))
    ok = audit(rows, [SLUG], [p], TIP, period_seals={SLUG: check()})
    assert ok.ok, [c for c in ok.checks if not c[1]]
    assert (f"{SLUG}: payouts cite the last period seal", True,
            "2 payout(s) after an ended period, each citing its verified seal") in ok.checks
    rows.append(tx("out", 1000, spend_memo(SLUG, "rent, no seal"), AFTER_SEAL + 2))  # a plain spend, no proposal
    bad = audit(rows, [SLUG], [p], TIP, period_seals={SLUG: check()})
    line = {n: (k, d) for n, k, d in bad.checks}[f"{SLUG}: payouts cite the last period seal"]
    assert line[0] is False and "2026-Q4 (no_reference)" in line[1] and not bad.ok


def test_cli_rule_flags(capsys):
    assert audit_main(["verify", "--mock", "--period", "2026-Q4:1:2"]) == 2  # --period alone
    assert "--period needs --payout-needs-period-seal" in capsys.readouterr().err
    assert audit_main(["verify", "--mock", "--payout-needs-period-seal", "baspana-almaty"]) == 2  # no periods
    # a period that has not ended at the demo tip: nothing to cite, the line passes
    rc = audit_main(["verify", "--mock", "--payout-needs-period-seal", "baspana-almaty",
                     "--period", "late:9000000:9000001"])
    out = capsys.readouterr().out
    assert "baspana-almaty: payouts cite the last period seal" in out and "no payout after an ended period" in out
    assert rc == 0
