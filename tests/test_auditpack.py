"""Auditor pack: deterministic zip, CSV columns, balance check, verifier, tampering, Windows line endings."""

import csv
import io
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import audit as A  # noqa: E402
from core import auditpack as P  # noqa: E402
from core.chain_mock import MockChain  # noqa: E402
from tools import export as X  # noqa: E402

SLUG = "baspana-almaty"


def pack(tmp_path, *extra, name="p.zip"):
    out = tmp_path / name
    assert X.main([SLUG, "--mock", "--out", str(out), *extra]) == 0
    return out


def rewrite(blob: bytes, changes: dict[str, bytes]) -> bytes:
    files = {}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in z.namelist():
            files[n] = changes.get(n, z.read(n))
    return P.to_zip(files)


def statuses(blob):
    return [s for s, _, _ in P.verify_pack(blob)]


def test_zip_is_deterministic_and_fixed_time(tmp_path):
    a, b = pack(tmp_path, name="a.zip").read_bytes(), pack(tmp_path, name="b.zip").read_bytes()
    assert a == b
    with zipfile.ZipFile(io.BytesIO(a)) as z:
        assert z.namelist() == sorted(P.FILES)
        assert {i.date_time for i in z.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_ledger_columns_and_privacy(tmp_path):
    blob = pack(tmp_path).read_bytes()
    z = zipfile.ZipFile(io.BytesIO(blob))
    rows = list(csv.DictReader(io.StringIO(z.read("ledger.csv").decode(), newline="")))
    assert list(rows[0]) == P.LEDGER_COLUMNS
    assert {r["memo_type"] for r in rows} >= {"donation", "vote", "anchor", "spend"}
    assert rows == sorted(rows, key=lambda r: (int(r["block_height"]), r["txid"], r["direction"]))
    assert all(len(r["donor_code"]) in (0, 8) for r in rows)
    text = z.read("ledger.csv").decode()
    assert "AQ1|" not in text and b"\r" not in z.read("ledger.csv")  # raw memos (vote keys) never copied
    assert any(r["memo_type"] == "spend" and r["receipt_text"] for r in rows)
    props = list(csv.DictReader(io.StringIO(z.read("proposals.csv").decode())))
    assert {"status", "quorum_zat", "quorum_met", "finalized", "flags"} <= set(props[0])


def test_totals_equal_audit_and_verify_passes(tmp_path, capsys):
    out = pack(tmp_path)
    assert X.main(["--verify", str(out)]) == 0
    assert "PASS" in capsys.readouterr().out
    import json
    m = json.loads(zipfile.ZipFile(out).read("manifest.json"))
    from core.chain_mock import MockChain as M
    from core.chain_mock import DEMO_CAMPAIGNS
    c = M()
    a = A.audit(c.list_transactions(), [x.slug for x in DEMO_CAMPAIGNS], c.proposals, c.tip_height())
    assert m["totals"]["balance_zat"] == a.campaigns[SLUG].balance_zat and m["audit"]["ok"] is True


def test_balance_check_with_wallet(tmp_path):
    c = MockChain()
    from core.chain_mock import DEMO_CAMPAIGNS
    a = A.audit(c.list_transactions(), [x.slug for x in DEMO_CAMPAIGNS], c.proposals, c.tip_height())
    ok = P.build_pack(a, SLUG, "testnet", a.fund.balance_zat)
    assert P.balance_doc(a, SLUG, a.fund.balance_zat)["status"] == "match"
    assert statuses(P.to_zip(ok)).count("FAIL") == 0
    bad = P.build_pack(a, SLUG, "testnet", a.fund.balance_zat + 1)
    assert "FAIL" in statuses(P.to_zip(bad))


def test_tampered_row_fails(tmp_path):
    blob = pack(tmp_path).read_bytes()
    led = zipfile.ZipFile(io.BytesIO(blob)).read("ledger.csv")
    assert "FAIL" in statuses(rewrite(blob, {"ledger.csv": led.replace(b"50000000,0.50000000", b"90000000,0.90000000", 1)}))


def test_consistent_ledger_edit_without_manifest_still_fails_and_bad_zip(tmp_path):
    blob = pack(tmp_path).read_bytes()
    z = zipfile.ZipFile(io.BytesIO(blob))
    # attacker fixes the manifest hash but not the totals: the re-derived totals disagree
    import json
    led = z.read("ledger.csv").replace(b"50000000,0.50000000", b"90000000,0.90000000", 1)
    m = json.loads(z.read("manifest.json"))
    m["files"]["ledger.csv"] = {"sha256": A.sha256_hex(led), "bytes": len(led)}
    out = rewrite(blob, {"ledger.csv": led, "manifest.json": A.canonical_json(m)})
    assert "FAIL" in statuses(out)
    assert statuses(b"not a zip") == ["FAIL"]
    assert "FAIL" in statuses(rewrite(blob, {"README.txt": b"x"}))


def test_windows_line_endings_warn_not_fail(tmp_path):
    blob = pack(tmp_path).read_bytes()
    z = zipfile.ZipFile(io.BytesIO(blob))
    crlf = {n: z.read(n).replace(b"\n", b"\r\n") for n in ("ledger.csv", "proposals.csv", "README.txt", "balance_check.json")}
    st = statuses(rewrite(blob, crlf))
    assert "FAIL" not in st and "WARN" in st
    led = crlf["ledger.csv"].replace(b"50000000,0.50000000", b"90000000,0.90000000", 1)
    assert "FAIL" in statuses(rewrite(blob, {**crlf, "ledger.csv": led}))


def test_unknown_slug_and_formats(tmp_path, capsys):
    assert X.main(["nope", "--mock", "--out", str(tmp_path / "x")]) == 2
    out = tmp_path / "l.csv"
    assert X.main([SLUG, "--mock", "--format", "csv", "--out", str(out)]) == 0
    assert out.read_bytes().startswith(b"block_height,time,txid")
    out = tmp_path / "j.json"
    assert X.main([SLUG, "--mock", "--format", "json", "--out", str(out)]) == 0
    assert b"ashyq-qor-auditor-pack/1" in out.read_bytes()


def test_api_export_equals_cli(tmp_path):
    with TestClient(create_app(Settings(db_path=":memory:"), run_sync_loop=False, chain=MockChain())) as c:
        r = c.get(f"/api/campaigns/{SLUG}/export?format=zip")
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert r.content == pack(tmp_path).read_bytes()
        assert c.get(f"/api/campaigns/{SLUG}/export?format=csv").content.startswith(b"block_height,")
        assert c.get("/api/campaigns/nope/export").status_code == 404
        assert c.get(f"/api/campaigns/{SLUG}/export?format=exe").status_code == 422
