"""python -m tools crosscheck: audit rows vs a transaction list from a separate wallet."""

import json

from tools.__main__ import main as tools_main

T1, T2 = "a1" * 32, "b2" * 32
M1, M2 = "AQ1|test|21BFBNPA|hello", "AQ1|test|OUT|P1|receipt 12"


def _audit(tmp_path):
    rows = [{"txid": T1, "direction": "in", "amount_zat": 25000000, "memo_raw": M1, "block_height": 13, "seen_at": "x"},
            {"txid": T2, "direction": "out", "amount_zat": 10010000, "memo_raw": M2, "block_height": 51, "seen_at": "x"}]
    p = tmp_path / "snap.json"
    p.write_text(json.dumps({"format": "x", "rows": rows}), encoding="utf-8")
    return p


def _entries(**over):
    e1 = {"txid": T1, "category": "receive", "amountZat": 25000000, "memoStr": M1, "blockheight": 13,
          "confirmations": 20, "pool": "orchard", "outindex": 0}
    e2 = {"txid": T2, "category": "send", "amountZat": -10000000, "feeZat": 10000, "memoStr": M2,
          "blockheight": 51, "confirmations": 5, "pool": "orchard", "outindex": 0}
    return [e for e in ({**e1, **over.get("e1", {})}, {**e2, **over.get("e2", {})}) if e["txid"] not in over.get("drop", ())]


def _wallet(tmp_path, entries):
    p = tmp_path / "wallet.json"
    p.write_text(json.dumps({"result": entries}), encoding="utf-8")
    return p


def _run(capsys, a, w, *extra):
    code = tools_main(["crosscheck", str(a), str(w), *extra])
    return code, capsys.readouterr().out


def test_matching(tmp_path, capsys):
    code, out = _run(capsys, _audit(tmp_path), _wallet(tmp_path, _entries()))
    assert code == 0 and out.count("MATCH   ") == 2 and "MISMATCH" not in out.replace("MISMATCH:", "")


def test_missing_tx(tmp_path, capsys):
    code, out = _run(capsys, _audit(tmp_path), _wallet(tmp_path, _entries(drop=(T2,))))
    assert code == 1 and "missing in wallet" in out


def test_amount_mismatch(tmp_path, capsys):
    code, out = _run(capsys, _audit(tmp_path), _wallet(tmp_path, _entries(e1={"amountZat": 24999999})))
    assert code == 1 and "amount audit 25000000 wallet 24999999" in out


def test_reorg_dropped_tx(tmp_path, capsys):
    # the wallet marks the transaction expired after a reorg: it never happened on chain
    code, out = _run(capsys, _audit(tmp_path), _wallet(tmp_path, _entries(e2={"status": "expired", "confirmations": -1})))
    assert code == 1 and "missing in wallet" in out


def test_height_and_memo_mismatch(tmp_path, capsys):
    code, out = _run(capsys, _audit(tmp_path), _wallet(tmp_path, _entries(e1={"blockheight": 14, "memoStr": "other memo text here"})))
    assert code == 1 and "height audit 13 wallet 14" in out and "memo prefix" in out


def test_extra_wallet_tx(tmp_path, capsys):
    extra = {"txid": "c3" * 32, "category": "receive", "amountZat": 5, "memoStr": "", "blockheight": 60,
             "confirmations": 1, "pool": "orchard", "outindex": 0}
    code, out = _run(capsys, _audit(tmp_path), _wallet(tmp_path, _entries() + [extra]))
    assert code == 1 and "not in the audit" in out


def test_fork_csv(tmp_path, capsys):
    csv_ = tmp_path / "journal.csv"
    csv_.write_text("txid,date,direction,amount_zec,type,campaign,donor_code,memo\r\n"
                    f"{T1},2026-12-17T10:00:00Z,in,0.25,donation,test,21BFBNPA,{M1}\r\n", encoding="utf-8")
    audit = json.loads(_audit(tmp_path).read_text())
    audit["rows"] = audit["rows"][:1]
    a = tmp_path / "one.json"
    a.write_text(json.dumps(audit), encoding="utf-8")
    code, out = _run(capsys, a, csv_)
    assert code == 0 and "MATCH" in out


def test_unreadable_input(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("[1, 2]", encoding="utf-8")
    assert tools_main(["crosscheck", str(bad), str(_wallet(tmp_path, []))]) == 2
