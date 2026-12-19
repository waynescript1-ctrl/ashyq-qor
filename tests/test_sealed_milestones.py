"""Paid only after a sealed report: campaign rule ``milestone_needs_seal`` (core/governance.py, core/audit_seal.py).

The positive case uses the real Mör batch on Zcash testnet (tx 975cd7e7..., block 4762217, 5 Ashyq Qor documents;
tests/fixtures/mor-ashyq-qor-q4/SOURCE.txt). Everything is offline: proof files and the exported seal list."""

import copy
import hashlib
import json
from pathlib import Path

import pytest

from core import votekey
from core.audit import audit, canonical_json, export_doc, main as audit_main
from core.audit_seal import MorSeals, load_mor, load_proofs, root_from_path, seal_txs_from_doc
from core.governance import (FINALITY_DEPTH, PAID_WITHOUT_SEAL, check_milestones, proposal_digest, seal_receipt,
                             seal_reference, tally_all)
from core.memo import anchor_memo, spend_memo, vote_memo
from core.models import LedgerTx, Proposal

FIX = Path(__file__).resolve().parent / "fixtures" / "mor-ashyq-qor-q4"
PROOFS, SEALS = FIX / "proofs", FIX / "seals.testnet.json"
SEAL_TX = "975cd7e78cebe229555c619bd58ead0fc3c041286228846aee5b51a67562c080"
OTHER_SEAL_TX = "dacf40f5e30d0ce08d5f9e69baa09e75bdd70ccfcfd6cdc9946b7ba0bf2773b4"  # Mör's first seal (one file)
ROOT = "a18fde3559484d5bfd7c31fab8ecf8b073c3b7120d560d55d3ae0638e5ae9f84"
QMD = "33c31e7452c7099d2c1d55a0e3cdd04d15d20806395de41b96f807f5c666d6fa"  # quarterly-0-4761185.md
QCSV = "195284a526e0492bd36c2ede36a32584c898acd3e478157a5e90277755e9f623"  # quarterly-0-4761185.csv

ZEC = 100_000_000
SLUG = "sealed-test"
H0 = 4_762_000
DL = H0 + 50
PAY = 4_762_300  # above the seal's block 4762217
TIP = PAY + 100
SEEDS = ["0123456789ABCDEF", "1123456789ABCDEF"]
CODES = [votekey.donor_code_for_seed(s) for s in SEEDS]
_n = iter(range(1, 10_000))


def tx(direction, amount, memo, height):
    return LedgerTx(txid=f"{next(_n):064x}", campaign_slug=None, direction=direction, amount_zat=amount,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=TIP - height + 1, seen_at="2026-12-19T12:00:00+00:00")


def proposal(pid=1):
    m = [{"title_kk": f"k{i}", "title_ru": f"r{i}", "title_en": f"e{i}", "amount_zat": ZEC // 2} for i in (1, 2)]
    return Proposal(id=pid, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                    recipient="r", deadline_height=DL, created_at="", milestones=check_milestones(m, ZEC))


def ledger(p, payouts):
    """Donations, the anchor, a yes vote, then ``payouts``: [(milestone, receipt, height)]."""
    rows = [tx("in", 3 * ZEC, f"AQ1|{SLUG}|{CODES[0]}|", H0), tx("in", ZEC, f"AQ1|{SLUG}|{CODES[1]}|", H0),
            tx("out", 10_000, anchor_memo(SLUG, p.id, proposal_digest(p)), H0 + 1),
            tx("in", 10_000, vote_memo(SLUG, p.id, CODES[0], "yes", 0, votekey.key_at(SEEDS[0], 0)), H0 + 10)]
    rows += [tx("out", ZEC // 2, spend_memo(SLUG, receipt, proposal_id=p.id, milestone=m), h) for m, receipt, h in payouts]
    return rows


def mor():
    return load_mor([PROOFS], SEALS)


def run(payouts, evidence=None, rule=True):
    p = proposal()
    rows = ledger(p, payouts)
    return tally_all([p], rows, TIP, seal_rules={SLUG: evidence or mor()} if rule else None)[p.id]


def sealed(commitment=QMD, txid=SEAL_TX, text="report sealed by Mor"):
    return seal_receipt(txid, commitment, text)


# --- the real batch ---------------------------------------------------------------------------


def test_the_real_mor_proofs_rebuild_the_root_in_the_seal_memo():
    proofs = load_proofs([PROOFS])
    assert len(proofs) == 5
    txs = seal_txs_from_doc(json.loads(SEALS.read_text(encoding="utf-8")))
    assert txs[SEAL_TX] == {"height": 4762217, "memo": f"MOR1|{ROOT}|B5"}
    for pr in proofs:
        assert root_from_path(pr["commitment"], pr["index"], pr["size"], pr["path"]) == ROOT
        assert pr["txid"] == SEAL_TX


def test_payout_after_a_real_seal_counts():
    t = run([(1, sealed(QMD), PAY), (2, sealed(QCSV), PAY + 5)])
    assert [s.get("flag") for s in t.spends] == [None, None]
    assert t.spent_zat == ZEC and t.flags == []
    s = t.spends[0]["seal"]
    assert s["ok"] and s["txid"] == SEAL_TX and s["seal_height"] == 4762217 and s["root"] == ROOT
    assert (s["leaf"], s["leaves"]) == (5, 5)
    assert t.spends[0]["note"].startswith("MOR1:" + SEAL_TX)


def test_rule_is_off_by_default():
    p = proposal()
    rows = ledger(p, [(1, "no seal named", PAY)])
    t = tally_all([p], rows, TIP)[p.id]
    assert t.spent_zat == ZEC // 2 and "seal" not in t.spends[0] and "flag" not in t.spends[0]
    assert t.to_dict() == tally_all([p], rows, TIP, seal_rules={})[p.id].to_dict()


# --- negatives --------------------------------------------------------------------------------


def _flagged(t, why):
    s = t.spends[-1]
    assert s["flag"] == PAID_WITHOUT_SEAL and s["seal"]["ok"] is False and s["seal"]["why"] == why
    assert PAID_WITHOUT_SEAL in t.flags


def test_missing_seal_reference_is_flagged_and_not_counted():
    t = run([(1, "invoice 17, no seal", PAY)])
    _flagged(t, "no_reference")
    assert t.spent_zat == 0 and t.milestones[0]["spent_zat"] == 0


def test_wrong_document_hash_is_flagged():
    t = run([(1, sealed(hashlib.sha256(b"another report").hexdigest()), PAY)])
    _flagged(t, "no_proof")
    assert t.spent_zat == 0


def test_tampered_proof_commitment_does_not_rebuild_the_root():
    proofs = load_proofs([PROOFS])
    forged = hashlib.sha256(b"forged report").hexdigest()
    for pr in proofs:
        if pr["commitment"] == QMD:
            pr["commitment"] = forged  # same path and root, another leaf
    ev = MorSeals(proofs, seal_txs_from_doc(json.loads(SEALS.read_text(encoding="utf-8"))))
    _flagged(run([(1, sealed(forged), PAY)], ev), "bad_path")


def test_wrong_root_is_flagged():
    other = "ab" * 32
    # a proof that claims another root (its own path does not give it)
    proofs = load_proofs([PROOFS])
    for pr in proofs:
        pr["root"], pr["memo"] = other, f"MOR1|{other}|B5"
    seals = json.loads(SEALS.read_text(encoding="utf-8"))
    _flagged(run([(1, sealed(), PAY)], MorSeals(proofs, seal_txs_from_doc(seals))), "bad_path")
    # a seal list whose transaction commits to another root
    bad = copy.deepcopy(seals)
    for s in bad["seals"]:
        if s["txid"] == SEAL_TX:
            s["memo"] = f"MOR1|{other}|B5"
    _flagged(run([(1, sealed(), PAY)], MorSeals(load_proofs([PROOFS]), seal_txs_from_doc(bad))), "root_not_in_memo")


def test_other_txid_is_flagged():
    _flagged(run([(1, sealed(txid=OTHER_SEAL_TX), PAY)]), "other_txid")  # a real seal, but not of this batch
    _flagged(run([(1, sealed(txid="cd" * 32), PAY)]), "other_txid")
    # the proof's txid is right but the seal list does not hold it
    seals = json.loads(SEALS.read_text(encoding="utf-8"))
    seals["seals"] = [s for s in seals["seals"] if s["txid"] != SEAL_TX]
    _flagged(run([(1, sealed(), PAY)], MorSeals(load_proofs([PROOFS]), seal_txs_from_doc(seals))), "seal_tx_unknown")


def test_one_seal_reused_for_two_milestones_is_flagged_once():
    t = run([(1, sealed(QMD), PAY), (2, sealed(QMD), PAY + 5)])
    assert "flag" not in t.spends[0]
    _flagged(t, "seal_reused")
    assert t.spends[1]["seal"]["used_by"] == "P1 M1"
    assert t.spent_zat == ZEC // 2
    # paying one milestone twice against its own seal is not reuse (here it overpays the milestone instead)
    t = run([(1, sealed(QMD), PAY), (1, sealed(QMD), PAY + 5)])
    assert [s.get("flag") for s in t.spends] == [None, None] and t.flags == ["over_milestone"]


def test_seal_after_the_payment_is_flagged():
    p = proposal(pid=1)
    early = DL + FINALITY_DEPTH + 1  # approved and final, but below the seal's block 4762217
    assert early < 4762217
    t = tally_all([p], ledger(p, [(1, sealed(), early)]), TIP, seal_rules={SLUG: mor()})[1]
    _flagged(t, "sealed_after_payment")


def test_reference_parsing():
    assert seal_reference(sealed()) == (SEAL_TX, QMD)
    assert seal_reference("see MOR1:" + SEAL_TX.upper() + ":" + QMD) is None  # lower-case hex only
    assert seal_reference("xMOR1:" + SEAL_TX + ":" + QMD) is None
    with pytest.raises(ValueError):
        seal_receipt("abc", QMD)
    assert len(spend_memo(SLUG, sealed(), proposal_id=1, milestone=1).encode()) <= 512


# --- the audit ---------------------------------------------------------------------------------


def test_audit_fails_like_a_veto_violation_and_passes_with_the_seal():
    p = proposal()
    ok = audit(ledger(p, [(1, sealed(QMD), PAY)]), [SLUG], [p], TIP, seal_rules={SLUG: mor()})
    assert ok.ok
    assert ("P1 milestone reports sealed", True, "1 milestone payout(s), each after a verified seal") in ok.checks
    p2 = proposal()
    bad = audit(ledger(p2, [(1, "no seal", PAY)]), [SLUG], [p2], TIP, seal_rules={SLUG: mor()})
    lines = {n: (k, d) for n, k, d in bad.checks}
    assert not bad.ok
    assert lines["P1 spends backed by the vote"][0] is False and "paid_without_sealed_report" in lines["P1 spends backed by the vote"][1]
    assert lines["P1 milestone reports sealed"][0] is False
    assert "paid without a sealed report" in lines["P1 milestone reports sealed"][1]
    # no rule: no new line
    plain = audit(ledger(proposal(), [(1, "no seal", PAY)]), [SLUG], [proposal()], TIP)
    assert not any("sealed" in n for n, _, _ in plain.checks)


def test_cli_offline(tmp_path, capsys):
    p = proposal()
    exp = tmp_path / "e.json"
    exp.write_bytes(canonical_json(export_doc(ledger(p, [(1, sealed(QMD), PAY)]), TIP, [SLUG], [p], "testnet")))
    base = ["verify", "--from-export", str(exp)]
    assert audit_main(base + ["--milestone-needs-seal", SLUG, "--mor-proof", str(PROOFS), "--mor-seals", str(SEALS)]) == 0
    assert "PASS  P1 milestone reports sealed" in capsys.readouterr().out
    assert audit_main(base + ["--milestone-needs-seal", SLUG]) == 2  # evidence missing: says so
    bad = tmp_path / "b.json"
    bad.write_bytes(canonical_json(export_doc(ledger(p, [(1, sealed(QCSV, txid=OTHER_SEAL_TX), PAY)]), TIP, [SLUG],
                                              [p], "testnet")))
    assert audit_main(["verify", "--from-export", str(bad), "--milestone-needs-seal", SLUG,
                       "--mor-proof", str(PROOFS), "--mor-seals", str(SEALS)]) == 1
    assert "paid without a sealed report" in capsys.readouterr().out


def test_quarterly_lists_the_seal(tmp_path):
    from tools.quarterly import quarterly, to_csv, to_markdown

    p = proposal()
    q = quarterly(ledger(p, [(1, sealed(QMD), PAY), (2, "unsealed", PAY + 1)]), [SLUG], [p], TIP, 0, TIP,
                  seal_rules={SLUG: mor()})
    assert not q["ok"] and q["seal_rules"] == [SLUG]
    md = to_markdown(q)
    assert "## Sealed milestone reports" in md and "sealed before payment" in md
    assert "paid without a sealed report (no_reference)" in md
    assert "seal " + SEAL_TX in to_csv(q)


def test_example_export_in_the_docs(capsys):
    """docs/SEALED_MILESTONES.md runs this file (synthetic fund rows, real seal evidence)."""
    exp = Path(__file__).resolve().parent / "fixtures" / "sealed-milestones.export.json"
    args = ["verify", "--from-export", str(exp)]
    assert audit_main(args + ["--milestone-needs-seal", SLUG, "--mor-proof", str(PROOFS), "--mor-seals", str(SEALS)]) == 0
    assert "PASS: 9/9 checks" in capsys.readouterr().out
    assert audit_main(args) == 0  # without the rule: the default audit, no seal line
    assert "PASS: 8/8 checks" in capsys.readouterr().out


def test_run2_quarterly_report_is_still_the_sealed_document(tmp_path):
    """Without the rule the run-2 quarterly report keeps its bytes: they still match the commitment sealed by Mör."""
    from tools.quarterly import main as quarterly_main

    run2 = Path(__file__).resolve().parents[1] / "docs" / "runs" / "live-run-2.audit.json"
    assert quarterly_main(["--from-export", str(run2), "--out", str(tmp_path)]) == 0
    for pr in load_proofs([PROOFS]):
        if pr["file"].startswith("quarterly-0-4761185."):
            data = (tmp_path / pr["file"]).read_bytes()
            assert hashlib.sha256(bytes.fromhex(pr["salt"]) + data).hexdigest() == pr["commitment"]
