"""CHAIN=replay: the recorded second live testnet run served from its committed files (no network, no wallet)."""

import hashlib
import io
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.backend import Settings
from api.main import create_app
from core import audit as A
from core.auditpack import verify_pack
from tools import share, snapshot
from tools.__main__ import main as tools_main

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "docs" / "runs"
RECORD = (ROOT / "docs" / "LIVE_RUN.md").read_text(encoding="utf-8")
ROW = re.compile(r"^\| (\w+) \| [^|]+ \| \[`[0-9a-f]+…`\]\((https://testnet\.cipherscan\.app/tx/([0-9a-f]{64}))\) \| (\d+) \|", re.M)
FILES = ("live-run-2.audit.json", "live-run-2.fund.json", "live-run-2.wallet-export.json")
BANNER = {"en": "Recorded from the public testnet run of 19 Dec 2026 — replay, not live."}


def zat(s: str) -> int:
    whole, frac = s.split(".")
    return int(whole) * 100_000_000 + int(frac.ljust(8, "0"))


def record_number(pattern: str) -> str:
    m = re.search(pattern, RECORD)
    assert m, pattern
    return m.group(1)


def files_hash() -> str:
    return hashlib.sha256(b"".join((RUNS / f).read_bytes() for f in FILES)).hexdigest()


@pytest.fixture()
def client():
    with TestClient(create_app(Settings(chain="replay", rate_limit=False), run_sync_loop=False)) as c:
        yield c


def test_replay_books_equal_the_run_record(client):
    raised = zat(record_number(r"fund: raised ([\d.]+) ZEC"))
    spent = zat(record_number(r"fund: raised [\d.]+ ZEC, spent ([\d.]+) ZEC"))
    balance = zat(record_number(r"balance ([\d.]+) ZEC, \d+ donations"))
    donations = int(record_number(r"(\d+) donations"))
    tip = int(record_number(r"as of block (\d+)"))
    assert (raised, spent, balance, donations, tip) == (5_020_000, 3_020_000, 2_000_000, 2, 4_761_185)

    camps = {c["campaign"]["slug"]: c for c in client.get("/api/campaigns").json()}
    b = camps["baspana-almaty"]
    assert (b["raised_zat"], b["spent_zat"], b["balance_zat"], b["donations"]) == (raised, spent, balance, donations)
    assert camps["auyl-mektep"]["raised_zat"] == 0
    assert client.get("/api/health").json()["tip_height"] == tip

    s = client.get("/api/campaigns/baspana-almaty").json()
    rows = {t["txid"]: t for t in s["in"] + s["out"]}
    table = ROW.findall(RECORD)
    assert len(table) == 6 and set(rows) == {t[2] for t in table}
    for kind, _url, txid, height in table:
        assert rows[txid]["kind"] == kind and rows[txid]["block_height"] == int(height)

    p = client.get("/api/proposals/1").json()
    assert p["status"] == "approved" and p["flags"] == [] and p["anchor"]["matches"]
    assert p["yes_zat"] == zat(record_number(r"yes ([\d.]+) / no")) == 3_000_000
    assert p["no_zat"] == zat(record_number(r"/ no ([\d.]+) ZEC")) == 2_000_000
    assert p["spent_zat"] == zat(record_number(r"spent ([\d.]+) of")) == 3_010_000
    assert p["anchor"]["block_height"] == int(record_number(r"anchor at (\d+)"))
    assert s["viewing_key"] == (ROOT / "infra" / "fund2.ufvk.txt").read_text(encoding="ascii").strip()


def test_explorer_links_are_the_records_links(client):
    meta = client.get("/api/meta").json()
    assert meta["chain"] == "replay" and meta["replay"]["date"] == "2026-12-19" and meta["public_demo"] is True
    for _kind, url, txid, _h in ROW.findall(RECORD):
        assert meta["explorer_tx"].replace("{txid}", txid) == url


def test_replay_audit_equals_the_committed_audit_snapshot(client):
    doc = json.loads((RUNS / "live-run-2.audit.json").read_text(encoding="utf-8"))
    chain = A.ExportChain(doc)
    res = A.audit(chain.list_transactions(), doc["slugs"], [A.load_proposal(p) for p in doc["proposals"]],
                  doc["tip_height"], require_anchor=True)
    assert all(ok for _, ok, _ in res.checks) and len(res.checks) == 8
    want = A.report_files(res, 0, doc["network"])
    manifest = client.get("/api/report").json()
    assert manifest["as_of_height"] == doc["tip_height"] and manifest["network"] == "testnet"
    assert "--from-export docs/runs/live-run-2.audit.json --require-anchor" in manifest["command"]
    for name in ("report.csv", "report.json", "SHA256SUMS"):
        assert client.get(f"/api/report/{name}").content == want[name], name


def test_replay_is_read_only_and_the_sandbox_is_private(client):
    before = files_hash()
    books = client.get("/api/campaigns").json()
    r = client.post("/api/campaigns/baspana-almaty/request", json={"amount_zat": 10_000_000})
    assert r.status_code == 200 and "aq_sandbox" in r.cookies  # the visitor's own copy, not the books
    client.cookies.clear()
    assert client.get("/api/campaigns").json() == books
    for method in ("put", "delete", "patch"):
        assert getattr(client, method)("/api/campaigns").status_code == 405
    assert files_hash() == before


def test_replay_is_always_the_public_read_only_face(tmp_path):
    db = tmp_path / "never.sqlite"
    s = Settings(chain="replay", db_path=str(db), public_demo=False, sandbox=False, rate_limit=False)
    with TestClient(create_app(s, run_sync_loop=False)) as c:
        assert c.get("/api/meta").json()["public_demo"] is True
        r = c.post("/api/campaigns/baspana-almaty/request", json={"amount_zat": 10_000_000})
        assert r.status_code == 403 and r.json() == {"detail": "demo_read_only"}
        assert c.post("/api/proposals/1/vote", json={"choice": "yes"}).status_code == 403
    assert not db.exists()


def test_banner_in_three_languages():
    i18n = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    texts = re.findall(r'replay_banner: "([^"]+)"', i18n)
    assert len(texts) == 3 and BANNER["en"] in texts
    assert all("2026" in t and "testnet" in t for t in texts)
    assert any("повтор" in t for t in texts) and any("қайта ойнату" in t for t in texts)
    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert 'state.meta.replay ? "replay_banner"' in app


def test_share_replay_prints_the_command_and_starts_nothing(capsys, monkeypatch):
    monkeypatch.setattr(share.subprocess, "Popen", lambda *a, **k: pytest.fail("a process was started"))
    assert tools_main(["share", "--chain", "replay", "--dry-run", "--port", "9124"]) == 0
    out = capsys.readouterr().out
    assert "tunnel --url http://127.0.0.1:9124" in out and "not a live chain" in out and "nothing started" in out
    env = share.demo_env(Path("x.sqlite"), "replay", 9124)
    assert env["CHAIN"] == "replay" and env["PUBLIC_DEMO"] == "1" and env["HOST"] == "127.0.0.1"


@pytest.fixture(scope="module")
def snap(tmp_path_factory):
    out = tmp_path_factory.mktemp("live2") / "snapshot-live2"
    data = snapshot.build(out, "replay")
    return out, data


def test_replay_snapshot_has_no_absolute_paths(snap):
    out, _ = snap
    needles = [str(ROOT), str(ROOT).replace("\\", "/"), str(out), str(out).replace("\\", "/"), str(Path.home())]
    for f in out.rglob("*"):
        if f.is_file() and f.suffix in (".js", ".json", ".html", ".css", ".csv", ".txt", ""):
            text = f.read_text(encoding="utf-8", errors="replace")
            assert not any(n in text for n in needles), f.name
            assert not re.search(r'(?<![\w/])[A-Za-z]:\\\\|file:///|/(?:Users|home)/\w', text), f.name


def test_replay_snapshot_serves_the_run_and_its_pack(snap):
    out, data = snap
    meta = json.loads(data["/api/meta"]["body"])
    assert meta["snapshot"] and meta["replay"] and meta["sandbox"] is False  # no server: no sandbox either
    camps = {c["campaign"]["slug"]: c for c in json.loads(data["/api/campaigns"]["body"])}
    assert camps["baspana-almaty"]["balance_zat"] == 2_000_000
    pack = json.loads((out / "sample-pack.json").read_text(encoding="utf-8"))
    assert "f9a88a82f5b941848f844fbb0e7063976889e974ea8494a018d5613a142b7c48" in pack["files"]["ledger.csv"]
    js = (out / "snapshot-data.js").read_text(encoding="utf-8")
    assert "__SAMPLE_TAMPER__" in js and json.dumps(pack["files"]["manifest.json"])[:40] in js

    def as_zip(files: dict) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, body in files.items():
                z.writestr(n, body.encode("utf-8"))
        return buf.getvalue()

    assert not any(st == "FAIL" for st, _, _ in verify_pack(as_zip(pack["files"])))
    bad = {**pack["files"], "ledger.csv": pack["files"]["ledger.csv"].replace(*snapshot.REPLAY_TAMPER, 1)}
    assert any(st == "FAIL" for st, _, _ in verify_pack(as_zip(bad)))
    for name in ("report.csv", "report.json", "SHA256SUMS"):
        assert (out / "api" / "report" / name).is_file()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_replay_pack_passes_the_in_browser_verifier(snap):
    out, _ = snap
    script = ("const V=require(process.argv[1]);const fs=require('fs');(async()=>{"
              "const r=await V.verify(await V.read(fs.readFileSync(process.argv[2])));"
              "process.stdout.write(JSON.stringify({ok:r.ok,counts:r.counts}))})()")
    r = subprocess.run(["node", "-e", script, str(ROOT / "web" / "verify.js"), str(out / "sample-pack.json")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    res = json.loads(r.stdout)
    assert res["ok"] and res["counts"]["donations"] == 2 and res["counts"]["votes"] == 2 and res["counts"]["spends"] == 1
