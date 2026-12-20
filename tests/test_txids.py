"""python -m tools txids: every claimed txid found by the scanner and looked up on a public explorer.

No network here: lookups go to a fake fetch.
"""

import json

import pytest

from tools import txids as T
from tools.__main__ import main as tools_main

A, B, C, D = "a1" * 32, "b2" * 32, "c3" * 32, "d4" * 32
SHA = "e5" * 32


def _repo(tmp_path, readme="", docs=None, runs=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    for name, text in (docs or {}).items():
        p = tmp_path / "docs" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    for name, text in (runs or {}).items():
        p = tmp_path / "docs" / "runs" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def test_links_and_txid_context_count_but_sha256_does_not():
    text = (f"paid in tx [{A[:8]}](https://testnet.cipherscan.app/tx/{A})\n"
            f"rows sha256 {SHA}\n"
            f"the seal sits in txid `{B}`, block 1\n"
            f"mainnet sale https://cipherscan.app/tx/{C}\n")
    got = {c.txid: c for c in T.scan_text(text, "x.md", md=True)}
    assert set(got) == {A, B, C}
    assert got[A].network == "testnet" and got[A].linked and got[A].where == "x.md:1"
    assert got[C].network == "mainnet" and got[C].linked
    assert not got[B].linked and got[B].where == "x.md:3"


def test_other_explorer_path_and_uppercase_hex_are_not_txids():
    text = f"[x](https://testnet.zcashexplorer.app/transactions/{A}) and tx {SHA.upper()}"
    assert [c.txid for c in T.scan_text(text, "x.md", md=True)] == [A]


def test_json_fields_and_network_of_the_enclosing_object():
    doc = {"orders": [{"network": "main", "txids": [A]}, {"network": "test", "txid": B}],
           "rows_sha256": SHA, "explorer": f"https://testnet.cipherscan.app/tx/{C}", "funding_txid": D}
    got = {c.txid: c for c in T.scan_json(json.dumps(doc, indent=1), "r.json")}
    assert set(got) == {A, B, C, D}
    assert got[A].network == "mainnet" and got[B].network == "testnet" and got[C].linked
    assert got[D].network is None


def test_csv_txid_column():
    text = f"height,txid,amount\n10,{A},1\n11,{SHA[:10]},2\n"
    assert [(c.txid, c.where) for c in T.scan_csv(text, "q.csv")] == [(A, "q.csv:2")]


def test_dedupe_keeps_every_place_and_the_link_network():
    claims = [T.Claim(A, "a.md:1", None, False, True), T.Claim(A, "b.json:3", "testnet", False, False),
              T.Claim(A, "c.md:9", "mainnet", True, True), T.Claim(B, "a.md:2", None, False, True)]
    txs = T.dedupe(claims)
    assert [t.txid for t in txs] == [A, B]
    assert txs[0].claims == ["a.md:1", "b.json:3", "c.md:9"] and txs[0].hint == "mainnet" and txs[0].linked
    assert txs[1].hint == "testnet" and not txs[1].linked


def test_scan_reads_readme_docs_md_and_runs_but_not_its_own_records(tmp_path):
    root = _repo(tmp_path, readme=f"tx https://testnet.cipherscan.app/tx/{A}\n",
                 docs={"X.md": f"txid {B}\n", "img/a.json": json.dumps({"txid": C})},
                 runs={"r.json": json.dumps({"txid": B}), "txids-2026-01-01.json": json.dumps({"txid": D})})
    assert {c.txid for c in T.scan(root)} == {A, B}


def test_mainnet_hint_from_the_line():
    (c,) = T.scan_text(f"First mainnet sale: 0.001 ZEC, tx {A}", "m.md", md=True)
    assert c.network == "mainnet"


def _fake(chain):
    calls = []

    def fetch(net, txid):
        calls.append((net, txid))
        if txid == C:
            raise OSError("down")
        rec = chain.get((net, txid))
        return None if rec is None else {"txid": txid, "blockHeight": str(rec), "confirmations": 7}

    return fetch, calls


def test_lookup_falls_back_to_the_other_network():
    fetch, calls = _fake({("mainnet", A): 100})
    t = T.lookup(T.Tx(A, hint="testnet"), fetch)
    assert (t.found, t.network, t.height, t.confirmations) == (True, "mainnet", 100, 7)
    assert calls == [("testnet", A), ("mainnet", A)]


def test_lookup_not_found_and_unreachable():
    fetch, _ = _fake({})
    assert T.lookup(T.Tx(B, hint="testnet"), fetch).found is False
    t = T.lookup(T.Tx(C, hint="testnet"), fetch)
    assert t.found is None and "OSError" in t.error


def test_main_live_reports_and_saves(tmp_path, capsys, monkeypatch):
    root = _repo(tmp_path, readme=f"tx https://testnet.cipherscan.app/tx/{A}\n",
                 docs={"X.md": f"txid [{B}](https://testnet.cipherscan.app/tx/{B})\n"})
    fetch, _ = _fake({("testnet", A): 5})
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setattr(T.tempfile, "gettempdir", lambda: str(tmp))
    assert T.main(["--root", str(root)], fetch=fetch) == 1
    assert not (root / "docs" / "runs").exists(), "without --record the working copy stays clean"
    assert len(list(tmp.glob("ashyq-qor-txids-*.json"))) == 1
    capsys.readouterr()
    assert T.main(["--root", str(root), "--record"], fetch=fetch) == 1
    out = capsys.readouterr().out
    assert "1 of 2 claimed transactions found on chain" in out and f"NOT FOUND {B} docs/X.md:1" in out
    (rec_path,) = (root / "docs" / "runs").glob("txids-*.json")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    assert (rec["claimed"], rec["found"], rec["not_found"]) == (2, 1, [B])
    assert rec["rows"][0]["claimed_in"] == ["README.md:1"]


def test_main_all_found_exit_0_and_unreachable_exit_2(tmp_path, capsys):
    root = _repo(tmp_path, readme=f"tx https://testnet.cipherscan.app/tx/{A}\n")
    fetch, _ = _fake({("testnet", A): 5})
    assert T.main(["--root", str(root), "--no-save"], fetch=fetch) == 0
    assert "1 of 1 claimed" in capsys.readouterr().out
    assert not (root / "docs" / "runs").exists()
    root2 = _repo(tmp_path / "two", readme=f"tx https://testnet.cipherscan.app/tx/{C}\n")
    assert T.main(["--root", str(root2), "--no-save"], fetch=fetch) == 2


def test_offline_needs_a_link_for_txids_in_markdown(tmp_path, capsys):
    def no_net(*_):
        raise AssertionError("offline mode must not fetch")

    root = _repo(tmp_path, readme=f"tx https://testnet.cipherscan.app/tx/{A}\n", runs={"r.json": json.dumps({"txid": D})})
    assert T.main(["--root", str(root), "--offline"], fetch=no_net) == 0
    (root / "docs" / "Y.md").write_text(f"paid in txid {B}\n", encoding="utf-8")
    assert T.main(["--root", str(root), "--offline"], fetch=no_net) == 1
    assert f"NO LINK {B} docs/Y.md:1" in capsys.readouterr().out


def test_registered_in_python_m_tools(monkeypatch):
    seen = {}
    monkeypatch.setattr(T, "main", lambda argv: seen.setdefault("argv", argv) and 0)
    tools_main(["txids", "--offline"])
    assert seen["argv"] == ["--offline"]


@pytest.mark.parametrize("value,net", [("main", "mainnet"), ("Testnet", "testnet"), ("regtest", None), (None, None)])
def test_norm_net(value, net):
    assert T.norm_net(value) == net


def test_repository_docs_offline_clean(capsys):
    """Every txid this repository names in its Markdown links to an explorer."""
    assert T.main(["--offline"]) == 0, capsys.readouterr().out
