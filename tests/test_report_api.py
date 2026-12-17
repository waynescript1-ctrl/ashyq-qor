"""GET /api/report*, POST /api/receipt: the app's report equals the independent audit byte for byte."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import audit as A  # noqa: E402
from core.chain_mock import DEMO_CAMPAIGNS, MockChain, demo_voter_code  # noqa: E402


def make_client(**kw) -> TestClient:
    return TestClient(create_app(Settings(db_path=":memory:", **kw), run_sync_loop=False, chain=MockChain()))


@pytest.fixture
def client():
    with make_client() as c:
        yield c


def cli_files(capsys, tmp_path, *extra):
    out = tmp_path / "r"
    assert A.main(["report", "--mock", "--out", str(out), *extra]) == 0
    capsys.readouterr()
    return {n: (out / n).read_bytes() for n in ("report.csv", "report.json", "SHA256SUMS")}


def test_manifest_lists_hashes_and_command(client):
    m = client.get("/api/report").json()
    assert set(m) == {"month", "months", "from_height", "as_of_height", "network", "files", "command"}
    assert m["months"] == ["2026-12"] and m["network"] == "demo (MockChain)"
    assert m["command"] == f"python -m core.audit report --mock --from-height 0 --as-of {m['as_of_height']}"
    for name, f in m["files"].items():
        body = client.get(f"/api/report/{name}").content
        assert A.sha256_hex(body) == f["sha256"] and len(body) == f["bytes"]


def test_app_report_equals_independent_cli(client, capsys, tmp_path):
    mine = cli_files(capsys, tmp_path)
    for name, data in mine.items():
        assert client.get(f"/api/report/{name}").content == data, name


def test_month_report_and_bad_months(client, capsys, tmp_path):
    m = client.get("/api/report?month=2026-12").json()
    mine = cli_files(capsys, tmp_path, "--month", "2026-12")
    assert client.get("/api/report/report.csv?month=2026-12").content == mine["report.csv"]
    assert m["from_height"] > 0
    assert client.get("/api/report?month=2025-01").json() == {"detail": "empty_period"}
    assert client.get("/api/report?month=2026-13").status_code == 422
    assert client.get("/api/report/../../etc/passwd").status_code in (404, 422)
    assert client.get("/api/report/other.txt").status_code == 422


def test_download_headers(client):
    r = client.get("/api/report/report.csv")
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].startswith('attachment; filename="ashyq-qor-all-')
    assert r.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in r.headers["content-security-policy"]


def test_receipt_by_code(client):
    code = demo_voter_code("dana")
    r = client.post("/api/receipt", json={"donor_code": code.lower()})
    assert r.status_code == 200
    doc = r.json()
    assert doc["donor_code"] == code and doc["format"] == "ashyq-qor-receipt/1"
    assert any(p["counted_as"] for p in doc["proposals"])


def test_receipt_unknown_answers_like_lookup(client):
    a = client.post("/api/receipt", json={"donor_code": "ZZZZZZZZ"})
    b = client.post("/api/receipt", json={"donor_code": "not a code"})
    c = client.post("/api/lookup", json={"donor_code": "ZZZZZZZZ"})
    assert a.status_code == b.status_code == c.status_code == 404
    assert a.json() == b.json() == c.json()
    assert client.get("/api/receipt").status_code in (404, 405)  # codes never travel in URLs


def test_receipt_is_rate_limited():
    with make_client(rate_limit=True) as c:
        codes = [c.post("/api/receipt", json={"donor_code": "ZZZZZZZZ"}).status_code for _ in range(70)]
    assert 429 in codes


def test_report_follows_new_blocks():
    chain = MockChain()
    with TestClient(create_app(Settings(db_path=":memory:"), run_sync_loop=False, chain=chain)) as c:
        before = c.get("/api/report").json()
        chain.add_donation(DEMO_CAMPAIGNS[1].slug, "QQQQQQQQ", 12345)
        chain.mine()
        c.app.state.backend.sync()
        after = c.get("/api/report").json()
    assert after["as_of_height"] == before["as_of_height"] + 1
    assert after["files"]["report.csv"]["sha256"] != before["files"]["report.csv"]["sha256"]
    doc = json.loads(A.canonical_json({"x": 1}))
    assert doc == {"x": 1}


def test_meta_says_demo_and_birthday(client):
    m = client.get("/api/meta").json()
    assert m["chain"] == "mock" and m["viewing_key_birthday"] == 3_150_000


def test_receipt_has_titles_in_three_languages(client):
    doc = client.post("/api/receipt", json={"donor_code": demo_voter_code("aigerim")}).json()
    assert set(doc["proposals"][0]["titles"]) == {"kk", "ru", "en"}
