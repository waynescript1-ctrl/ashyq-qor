"""python -m tools seal: the fund seals its public outputs with Mör, --verify checks them offline.

No network and no Mör here: a small stand-in plays Mör's batch / proofs / export (same RFC 9162 tree, same
file formats), so the tests run anywhere. The real seal is in docs/seals/ (checked by the last test).
"""

from __future__ import annotations

import hashlib
import json
import secrets
from argparse import Namespace
from pathlib import Path

import pytest

from core.audit_seal import root_from_path
from tools import seal

ROOT = Path(__file__).resolve().parents[1]
TXID = "ab" * 32
HEIGHT = 4_800_000


def _leaf(c: bytes) -> bytes:
    return hashlib.sha256(b"\x00" + c).digest()


def _node(a: bytes, b: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + a + b).digest()


def _mth(leaves: list[bytes]) -> bytes:
    if len(leaves) == 1:
        return _leaf(leaves[0])
    k = 1
    while k * 2 < len(leaves):
        k *= 2
    return _node(_mth(leaves[:k]), _mth(leaves[k:]))


def _path(leaves: list[bytes], i: int) -> list[str]:
    if len(leaves) == 1:
        return []
    k = 1
    while k * 2 < len(leaves):
        k *= 2
    if i < k:
        return _path(leaves[:k], i) + [_mth(leaves[k:]).hex()]
    return _path(leaves[k:], i - k) + [_mth(leaves[:k]).hex()]


class FakeMor:
    """Mör's batch, proofs and export, as files; ``mined`` decides whether proofs get a block."""

    def __init__(self, mined: bool = True):
        self.mined = mined
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        self.calls.append(argv)
        opt = {argv[i]: argv[i + 1] for i in range(1, len(argv) - 1) if argv[i].startswith("-")}
        if argv[0] == "batch":
            d = Path(argv[1])
            files = sorted(p for p in d.iterdir() if p.is_file())
            entries = []
            for p in files:
                salt = secrets.token_hex(32)
                entries.append({"name": p.name, "salt": salt,
                                "commitment": hashlib.sha256(bytes.fromhex(salt) + p.read_bytes()).hexdigest()})
            cs = [bytes.fromhex(e["commitment"]) for e in entries]
            root = _mth(cs).hex()
            dry = "--dry-run" in argv
            batch = {"format": "mor-batch/1", "root": root, "size": len(entries), "memo": f"MOR1|{root}|B{len(entries)}",
                     "files": entries, "txid": None if dry else TXID}
            Path(opt["--out"]).write_text(json.dumps(batch), encoding="utf-8")
            self._proofs(batch, Path(opt["--proofs"]), None)
            return 0, f"root:  {root}"
        if argv[0] == "proofs":
            batch = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
            sealed = {"txid": TXID, "height": HEIGHT, "time": "t", "network": "test"} if self.mined else None
            self._proofs(batch, Path(opt["--out"]), sealed)
            return 0, ""
        if argv[0] == "export":
            batch_root = self.last_root
            seals = [{"txid": TXID, "height": HEIGHT if self.mined else None, "memo": f"MOR1|{batch_root}|B{self.size}"}]
            Path(opt["-o"]).write_text(json.dumps({"format": "mor-seals/1", "network": "test", "seals": seals}),
                                       encoding="utf-8")
            return 0, ""
        return 2, "unknown"

    def _proofs(self, batch, out: Path, sealed) -> None:
        out.mkdir(parents=True, exist_ok=True)
        cs = [bytes.fromhex(f["commitment"]) for f in batch["files"]]
        self.last_root, self.size = batch["root"], len(cs)
        for i, f in enumerate(batch["files"]):
            p = {"format": "mor-proof/1", "file": f["name"], "commitment": f["commitment"], "salt": f["salt"],
                 "index": i, "size": len(cs), "path": _path(cs, i), "root": batch["root"], "memo": batch["memo"],
                 "txid": batch["txid"]}
            if sealed:
                p["sealed"] = sealed
            (out / (f["name"] + ".mor-proof.json")).write_text(json.dumps(p), encoding="utf-8")


def _args(tmp: Path, **kw) -> Namespace:
    base = dict(period="2026-Q4", doc=None, mor=None, chain="zecd", rpc="http://127.0.0.1:1/", env_file=None,
                ufvk_file=str(tmp / "k.txt"), wait=0.0, interval=0.0, dry_run=False, out=str(tmp / "seals"),
                verify=False, all=False, anchor=False)
    base.update(kw)
    return Namespace(**base)


@pytest.fixture()
def sealed(tmp_path):
    (tmp_path / "k.txt").write_text("uviewtest1example\n", encoding="ascii")
    rc = seal.cmd_seal(_args(tmp_path), run=FakeMor(), how="fake")
    assert rc == 0
    return tmp_path, tmp_path / "seals" / "2026-Q4"


def test_the_fake_tree_is_moers_tree():
    cs = [hashlib.sha256(bytes([i])).digest() for i in range(7)]
    for i in range(7):
        assert root_from_path(cs[i].hex(), i, 7, _path(cs, i)) == _mth(cs).hex()


def test_manifest_roundtrip_every_default_document_passes(sealed, capsys):
    tmp, d = sealed
    m = json.loads((d / seal.MANIFEST).read_text(encoding="utf-8"))
    assert m["format"] == seal.FORMAT and m["txid"] == TXID and m["block"] == HEIGHT and m["leaves"] == 7
    assert {f["source"] for f in m["files"]} == set(seal.DEFAULT_DOCS)
    for f in m["files"]:
        assert set(f) >= {"file", "sha256", "leaf", "root", "txid", "block"}
        assert f["sha256"] == hashlib.sha256((ROOT / f["source"]).read_bytes()).hexdigest()  # byte-exact copy
        assert (f["root"], f["txid"], f["block"]) == (m["root"], TXID, HEIGHT)
    assert sorted(f["leaf"] for f in m["files"]) == list(range(1, 8))
    ok, lines = seal.verify_period(d)
    assert ok, lines
    assert sum(ln.startswith("PASS  documents/") for ln in lines) == 7 and lines[-1].startswith("PASS  seal:")
    assert seal.main(["--verify", "--out", str(tmp / "seals")]) == 0
    assert "PASS: 2026-Q4" in capsys.readouterr().out


def test_tampered_file_fails_and_is_named(sealed, capsys):
    tmp, d = sealed
    f = d / "documents" / "quarterly-4762185-4762252.md"
    f.write_bytes(f.read_bytes().replace(b"0.0", b"0.1", 1))
    ok, lines = seal.verify_period(d)
    assert not ok
    bad = [ln for ln in lines if ln.startswith("FAIL")]
    assert bad == ["FAIL  documents/quarterly-4762185-4762252.md: changed since it was sealed "
                   "(sha256 differs from the manifest)"]
    assert seal.main(["--verify", "--out", str(tmp / "seals"), "--period", "2026-Q4"]) == 1
    assert "FAIL  documents/quarterly-4762185-4762252.md" in capsys.readouterr().out


def test_file_and_manifest_changed_together_still_fail_on_the_proof(sealed):
    _, d = sealed
    f = d / "documents" / "REPORT.md"
    f.write_bytes(f.read_bytes() + b"\nedited\n")
    m = json.loads((d / seal.MANIFEST).read_text(encoding="utf-8"))
    for row in m["files"]:
        if row["file"].endswith("REPORT.md"):
            row["sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()
    (d / seal.MANIFEST).write_text(json.dumps(m), encoding="utf-8")
    ok, lines = seal.verify_period(d)
    assert not ok and "FAIL  documents/REPORT.md: the file does not match its proof's commitment" in lines


def test_a_proof_with_a_changed_path_or_a_seal_list_without_the_root_fails(sealed):
    _, d = sealed
    p = next((d / "proofs").glob("live-round*"))
    proof = json.loads(p.read_text(encoding="utf-8"))
    proof["path"][0] = "00" * 32
    p.write_text(json.dumps(proof), encoding="utf-8")
    sl = json.loads((d / seal.SEAL_LIST).read_text(encoding="utf-8"))
    sl["seals"][0]["memo"] = "MOR1|" + "11" * 32 + "|B7"
    (d / seal.SEAL_LIST).write_text(json.dumps(sl), encoding="utf-8")
    ok, lines = seal.verify_period(d)
    assert not ok
    assert "FAIL  documents/live-round.audit.json: the proof's Merkle path does not rebuild the manifest's root" in lines
    assert any(ln.startswith("FAIL  seal: the memo of tx") for ln in lines)


def test_not_mined_then_anchor_finishes_the_manifest(tmp_path):
    (tmp_path / "k.txt").write_text("uviewtest1example\n", encoding="ascii")
    fake = FakeMor(mined=False)
    assert seal.cmd_seal(_args(tmp_path), run=fake, how="fake") == 0
    d = tmp_path / "seals" / "2026-Q4"
    m = json.loads((d / seal.MANIFEST).read_text(encoding="utf-8"))
    assert m["txid"] == TXID and m["block"] is None
    ok, lines = seal.verify_period(d)
    assert not ok and any("is mined at None" in ln for ln in lines)
    fake.mined = True
    assert seal.cmd_anchor(_args(tmp_path), run=fake, how="fake") == 0
    assert json.loads((d / seal.MANIFEST).read_text(encoding="utf-8"))["block"] == HEIGHT
    assert seal.verify_period(d)[0]


def test_dry_run_sends_nothing_and_never_verifies(tmp_path):
    fake = FakeMor()
    assert seal.cmd_seal(_args(tmp_path, dry_run=True), run=fake, how="fake") == 0
    assert [c[0] for c in fake.calls] == ["batch"] and "--dry-run" in fake.calls[0]
    assert "--chain" not in fake.calls[0]
    ok, lines = seal.verify_period(tmp_path / "seals" / "2026-Q4")
    assert not ok and "FAIL  seal: no seal transaction in the manifest (a dry run, never sent)" in lines


def test_a_sealed_period_is_never_sealed_again(sealed):
    tmp, _ = sealed
    with pytest.raises(seal.SealError, match="sealed"):
        seal.cmd_seal(_args(tmp), run=FakeMor(), how="fake")


def test_missing_mor_is_a_clear_error_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("MOR_REPO", raising=False)
    missing = tmp_path / "no-mor-here"
    out = tmp_path / "seals"
    rc = seal.main(["--mor", str(missing), "--out", str(out), "--period", "x"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "Mör not found" in err and "Nothing was sealed" in err
    assert not out.exists()
    monkeypatch.setenv("MOR_REPO", str(missing))
    with pytest.raises(seal.SealError):
        seal.mor_runner()


def test_find_mor_repo_looks_next_to_the_repository_and_its_parents(tmp_path, monkeypatch):
    monkeypatch.delenv("MOR_REPO", raising=False)
    (tmp_path / "mor" / "mor").mkdir(parents=True)
    (tmp_path / "mor" / "mor" / "cli.py").write_text("", encoding="utf-8")
    deep = tmp_path / "ashyq-qor" / ".claude" / "worktrees" / "w"
    deep.mkdir(parents=True)
    assert seal.find_mor_repo(start=deep) == (tmp_path / "mor").resolve()
    assert seal.find_mor_repo(str(tmp_path / "elsewhere"), start=deep) is None  # named but wrong: no fallback


def test_a_failed_mor_call_leaves_no_half_period(tmp_path):
    def broken(argv):
        return 2, "error: HTTP 401 Unauthorized"

    with pytest.raises(seal.SealError, match="401"):
        seal.cmd_seal(_args(tmp_path), run=broken, how="fake")
    d = tmp_path / "seals" / "2026-Q4"
    assert not (d / "documents").exists() and not (d / seal.MANIFEST).exists()


def test_committed_seals_verify_offline():
    base = ROOT / "docs" / "seals"
    periods = [p for p in base.iterdir() if (p / seal.MANIFEST).is_file()] if base.is_dir() else []
    for p in periods:
        ok, lines = seal.verify_period(p)
        assert ok, "\n".join(lines)
