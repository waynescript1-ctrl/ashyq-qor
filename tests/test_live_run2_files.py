"""The committed evidence of live run 2 agrees with itself (no network)."""

import json
import re
from pathlib import Path

from tools import crosscheck

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
RUNS = DOCS / "runs"
TXID = re.compile(r"testnet\.cipherscan\.app/tx/([0-9a-f]{64})")


def _record_txids() -> list[str]:
    text = (DOCS / "LIVE_RUN.md").read_text(encoding="utf-8")
    return list(dict.fromkeys(TXID.findall(text)))


def test_record_audit_and_wallet_export_list_the_same_transactions():
    record = set(_record_txids())
    audit = json.loads((RUNS / "live-run-2.audit.json").read_text(encoding="utf-8"))
    audit_ids = {r["txid"] for r in audit["rows"]}
    wallet = json.loads((RUNS / "live-run-2.wallet-export.json").read_text(encoding="utf-8"))
    wallet_ids = {t["txid"] for t in wallet["result"]}
    assert len(record) == 6
    assert record == audit_ids == wallet_ids
    assert len(audit["rows"]) == 6


def test_crosscheck_of_the_committed_files_matches():
    audit = crosscheck.load_audit(RUNS / "live-run-2.audit.json")
    wallet = crosscheck.load_wallet(RUNS / "live-run-2.wallet-export.json")
    res = crosscheck.compare(audit, wallet)
    assert len(res) == 6 and all(ok for _, ok, _ in res)


def test_verification_doc_links_every_transaction_and_names_both_funds():
    text = (DOCS / "INDEPENDENT_VERIFICATION.md").read_text(encoding="utf-8")
    assert set(TXID.findall(text)) == set(_record_txids())
    assert "filled after the live run" not in text
    assert "fund2.ufvk.txt" in text and "fund.ufvk.txt" in text
    assert "MATCH: 6 of 6 transactions agree" in text


def test_run2_fund_file_and_record_name_the_second_key():
    assert "fund2.ufvk.txt" in (DOCS / "LIVE_RUN.md").read_text(encoding="utf-8")
    assert (ROOT / "infra" / "fund2.ufvk.txt").read_text(encoding="ascii").strip() != \
        (ROOT / "infra" / "fund.ufvk.txt").read_text(encoding="ascii").strip()
