"""python -m tools path: each step on the committed records, a tampered record fails, a missing sibling skips."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from core.audit import canonical_json, sha256_hex
from tools import path as P


def _no_siblings(monkeypatch):
    monkeypatch.setenv("ZIP321_KIT_DIR", "/nonexistent-zip321-kit")
    monkeypatch.setenv("MOR_DIR", "/nonexistent-mor")
    monkeypatch.setattr(P.importlib.util, "find_spec", lambda name: None)


def _fake_kit(tmp_path: Path, report: dict) -> Path:
    kit = tmp_path / "zip321-kit"
    (kit / "zip321").mkdir(parents=True)
    (kit / "zip321" / "__init__.py").write_text("", encoding="utf-8")
    (kit / "zip321" / "lint.py").write_text("", encoding="utf-8")
    (kit / "zip321" / "__main__.py").write_text(f"print({json.dumps(json.dumps(report))})\n", encoding="utf-8")
    return kit


def _export_copy(tmp_path: Path, change=None, *, reseal: bool = True) -> Path:
    doc = json.loads(P.LIVE_ROUND_EXPORT.read_text(encoding="utf-8"))
    if change:
        change(doc)
    if reseal:
        doc["rows_sha256"] = sha256_hex(canonical_json(doc["rows"]))
    out = tmp_path / "export.json"
    out.write_text(json.dumps(doc), encoding="utf-8")
    return out


def _row(doc, txid):
    return next(r for r in doc["rows"] if r["txid"] == txid)


# --- step 1 ------------------------------------------------------------------------------


def test_link_without_zip321_kit_is_skip_not_pass(monkeypatch):
    _no_siblings(monkeypatch)
    s = P.step_link()
    assert s.status == "SKIP"
    assert any(e.startswith("SKIP zip321-kit not found") for e in s.evidence)
    assert any(e.startswith("PASS the link asks for what tx 252ad922") for e in s.evidence)


def test_link_with_a_missing_kit_folder_is_skip(tmp_path):
    assert P.step_link(kit_dir=tmp_path / "nope").status == "SKIP"


def test_link_passes_when_the_kit_says_valid(tmp_path):
    kit = _fake_kit(tmp_path, {"ok": True, "errors": [], "warnings": [{"code": "MEMO_IS_PUBLIC"}]})
    s = P.step_link(kit_dir=kit)
    assert s.status == "PASS", s.evidence
    assert "warnings MEMO_IS_PUBLIC" in s.evidence[-1]


def test_link_fails_when_the_kit_finds_errors(tmp_path):
    kit = _fake_kit(tmp_path, {"ok": False, "errors": [{"code": "INVALID_AMOUNT"}], "warnings": []})
    s = P.step_link(kit_dir=kit)
    assert s.status == "FAIL"
    assert "INVALID_AMOUNT" in s.evidence[-1]


def test_link_fails_when_it_asks_for_another_amount(tmp_path):
    from core.zip321 import payment_uri

    uri = payment_uri(P.fund_address(P.WALLET_EXPORT), 2 * P.DONATION_ZAT, P.DONATION_MEMO)
    assert P.step_link(uri=uri, kit_dir=False).status == "FAIL"


def test_link_fails_on_a_tampered_donation_row(tmp_path):
    exp = _export_copy(tmp_path, lambda d: _row(d, P.DONATION_TXID).update(amount_zat=1))
    assert P.step_link(export=exp, kit_dir=False).status == "FAIL"


def test_link_with_the_real_kit_when_it_is_next_to_this_repo():
    kit = P.find_sibling("zip321-kit", "zip321/lint.py", "ZIP321_KIT_DIR")
    if kit is None:
        pytest.skip("zip321-kit is not next to this checkout")
    assert P.step_link(kit_dir=kit).status == "PASS"


# --- steps 2 and 3 -----------------------------------------------------------------------


@pytest.mark.parametrize("n,repo", [(2, "unstoppable-kazakhstan"), (3, "zingo-zns-profile")])
@pytest.mark.parametrize("lang", P.LANGS)
def test_separate_submissions_are_named_not_passed(n, repo, lang):
    s = P.step_separate(n, lang)
    assert s.status == "SEPARATE"
    assert repo in s.evidence[0] and P.T[lang]["separate"] in s.evidence[0]


# --- step 4 ------------------------------------------------------------------------------


def test_fund_passes_on_the_committed_live_round():
    s = P.step_fund()
    assert s.status == "PASS", s.evidence
    text = "\n".join(s.evidence)
    for needle in ("252ad922", "d39ca6eb", "f2c258be", "AUDIT PASS 14/14", "4YE739S9HN", "d545601f"):
        assert needle in text


def test_fund_fails_when_the_export_was_changed_after_export(tmp_path):
    exp = _export_copy(tmp_path, lambda d: _row(d, P.DONATION_TXID).update(amount_zat=2_000_000), reseal=False)
    s = P.step_fund(export=exp)
    assert s.status == "FAIL" and "rows_sha256" in s.evidence[0]


def test_fund_fails_without_the_counted_vote(tmp_path):
    vote = "d39ca6eb89d3cd81f9f7e4fae0ecc21eb91821ff7e3e4ff79df2eb3b6037339e"
    exp = _export_copy(tmp_path, lambda d: d.update(rows=[r for r in d["rows"] if r["txid"] != vote]))
    s = P.step_fund(export=exp)
    assert s.status == "FAIL"
    assert any(e.startswith("FAIL no counted vote of 77S25X98") for e in s.evidence)


def test_fund_fails_when_the_payout_came_before_finality(tmp_path):
    payout = "f2c258be6e43920475ad4f39f5b7f05a56fffca407da894d4d70f070c9e106ca"
    exp = _export_copy(tmp_path, lambda d: _row(d, payout).update(block_height=4762216))
    s = P.step_fund(export=exp)
    assert s.status == "FAIL"
    assert any(e.startswith("FAIL P2") or e.startswith("FAIL payout") for e in s.evidence), s.evidence


def test_fund_fails_without_a_delivery_record(tmp_path):
    rec = tmp_path / "reports.txt"
    rec.write_text("nonce: SOMETHINGELSE\nstatus: delivered\n", encoding="utf-8")
    s = P.step_fund(reports=rec)
    assert s.status == "FAIL" and "no delivery record" in s.evidence[-1]


# --- step 5 ------------------------------------------------------------------------------


def _mth(leaves: list[bytes]) -> bytes:  # RFC 9162 tree hash, the plain recursive definition
    if len(leaves) == 1:
        return hashlib.sha256(b"\x00" + leaves[0]).digest()
    k = 1
    while k << 1 < len(leaves):
        k <<= 1
    return hashlib.sha256(b"\x01" + _mth(leaves[:k]) + _mth(leaves[k:])).digest()


def _audit_path(m: int, leaves: list[bytes]) -> list[bytes]:
    if len(leaves) == 1:
        return []
    k = 1
    while k << 1 < len(leaves):
        k <<= 1
    if m < k:
        return _audit_path(m, leaves[:k]) + [_mth(leaves[k:])]
    return _audit_path(m - k, leaves[k:]) + [_mth(leaves[:k])]


@pytest.mark.parametrize("size", range(1, 12))
def test_root_from_path_matches_the_rfc_tree(size):
    leaves = [hashlib.sha256(bytes([i])).digest() for i in range(size)]
    root = _mth(leaves).hex()
    for i in range(size):
        path = [p.hex() for p in _audit_path(i, leaves)]
        assert P.root_from_path(leaves[i].hex(), i, size, path) == root
        if path:
            assert P.root_from_path(leaves[i].hex(), i, size, path[:-1]) != root
    assert P.root_from_path(leaves[0].hex(), size, size, []) is None


def test_seal_passes_on_the_committed_proofs_without_mor(monkeypatch):
    _no_siblings(monkeypatch)
    s = P.step_seal()
    assert s.status == "PASS", s.evidence
    assert sum(1 for e in s.evidence if e.startswith("PASS")) == 6
    assert any("Mor repository not found" in e for e in s.evidence)
    assert P.SEAL_TXID[:16] in s.evidence[0] and str(P.SEAL_HEIGHT) in s.evidence[0]


def test_seal_fails_on_a_tampered_document(tmp_path):
    md = tmp_path / "quarterly-0-4761185.md"
    md.write_bytes(P.SEALED_DOCS["quarterly-0-4761185.md"].read_bytes().replace(b"0.02000000", b"0.02100000"))
    s = P.step_seal(docs={**P.SEALED_DOCS, "quarterly-0-4761185.md": md}, mor_dir=False)
    assert s.status == "FAIL"
    assert any(e.startswith("FAIL") and "the file changed" in e for e in s.evidence)


def test_seal_fails_on_a_tampered_proof(tmp_path):
    pd = tmp_path / "proofs"
    shutil.copytree(P.PROOF_DIR, pd)
    f = pd / "live-run-2.audit.json.mor-proof.json"
    proof = json.loads(f.read_text(encoding="utf-8"))
    proof["path"][0] = "00" * 32
    f.write_text(json.dumps(proof), encoding="utf-8")
    assert P.step_seal(proof_dir=pd, mor_dir=False).status == "FAIL"


def test_seal_fails_when_the_proof_names_another_tx(tmp_path):
    pd = tmp_path / "proofs"
    shutil.copytree(P.PROOF_DIR, pd)
    f = pd / "paid-report-live.books.txt.mor-proof.json"
    proof = json.loads(f.read_text(encoding="utf-8"))
    proof["sealed"]["height"] = 4762218
    f.write_text(json.dumps(proof), encoding="utf-8")
    assert P.step_seal(proof_dir=pd, mor_dir=False).status == "FAIL"


def test_seal_reads_crlf_checkouts_as_git_stores_them(tmp_path):
    src = P.SEALED_DOCS["paid-report-live.books.txt"]
    crlf = tmp_path / "paid-report-live.books.txt"
    crlf.write_bytes(P._git_bytes(src.read_bytes()).replace(b"\n", b"\r\n"))
    s = P.step_seal(docs={"paid-report-live.books.txt": crlf}, mor_dir=False)
    assert s.status == "PASS", s.evidence


def test_seal_with_the_real_mor_when_it_is_next_to_this_repo():
    mor = P.find_sibling("mor", "mor/verify.py", "MOR_DIR")
    if mor is None:
        pytest.skip("mor is not next to this checkout")
    s = P.step_seal(mor_dir=mor)
    assert s.status == "PASS", s.evidence
    assert sum("python -m mor verify: IN BATCH" in e for e in s.evidence) == 5


# --- the command -------------------------------------------------------------------------


def test_cli_json_and_exit_code(monkeypatch, capsys):
    _no_siblings(monkeypatch)
    assert P.main(["--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert [s["status"] for s in out["steps"]] == ["SKIP", "SEPARATE", "SEPARATE", "PASS", "PASS"]


@pytest.mark.parametrize("lang", P.LANGS)
def test_cli_languages(monkeypatch, capsys, lang):
    _no_siblings(monkeypatch)
    assert P.main(["--lang", lang]) == 0
    out = capsys.readouterr().out
    assert out.startswith(P.T[lang]["head"])
    assert P.T[lang]["sum_ok"] in out


def test_cli_exit_code_is_one_on_any_fail(monkeypatch, capsys):
    monkeypatch.setattr(P, "run", lambda lang="en": [P.Step(1, "link", "FAIL", "x", ["FAIL y"]),
                                                     P.Step(4, "fund", "PASS", "z")])
    assert P.main([]) == 1
    assert "PATH FAIL" in capsys.readouterr().out


def test_registered_in_tools_main(monkeypatch, capsys):
    import tools.__main__ as m

    _no_siblings(monkeypatch)
    assert "path      one donation" in m.__doc__
    assert m.main(["path", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["failed"] == 0
