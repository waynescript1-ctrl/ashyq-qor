import base64
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ASHYQ_DB", ":memory:")  # module-level app must not touch the repo

from fastapi.testclient import TestClient  # noqa: E402

from api import _stub  # noqa: E402
from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402


def make_client(**kw) -> TestClient:
    s = Settings(db_path=":memory:", **kw)
    return TestClient(create_app(s, run_sync_loop=False))


@pytest.fixture
def client():
    with make_client() as c:
        yield c


def test_campaign_list_totals(client):
    r = client.get("/api/campaigns")
    assert r.status_code == 200
    slugs = [c["campaign"]["slug"] for c in r.json()]
    assert slugs == ["dos-shelter", "hearing-aid", "robotics-taraz"]
    dos = r.json()[0]
    assert dos["balance_zat"] == dos["raised_zat"] - dos["spent_zat"]
    assert sum(dos["in_amounts"]) == dos["raised_zat"]


def test_campaign_detail_matches_contract(client):
    d = client.get("/api/campaigns/dos-shelter").json()
    assert set(d) >= {"campaign", "raised_zat", "spent_zat", "balance_zat", "in", "out", "viewing_key"}
    assert d["raised_zat"] == sum(t["amount_zat"] for t in d["in"])
    assert d["spent_zat"] == sum(t["amount_zat"] for t in d["out"])
    assert all(t["direction"] == "out" and t["donor_code"] is None for t in d["out"])
    assert all(t["memo_raw"].startswith("AQ1|dos-shelter|") for t in d["in"] + d["out"])
    assert d["viewing_key"].startswith("uview")
    tx_fields = {"txid", "campaign_slug", "direction", "amount_zat", "memo_raw", "donor_code",
                 "note", "block_height", "confirmations", "seen_at"}
    assert set(d["in"][0]) == tx_fields


def test_unknown_campaign_404(client):
    assert client.get("/api/campaigns/nope").status_code == 404
    assert client.post("/api/campaigns/nope/request", json={"amount_zat": 1}).status_code == 404


def test_payment_request_builds_zip321(client):
    r = client.post("/api/campaigns/hearing-aid/request", json={"amount_zat": 25_000_000, "note": "сәттілік|x"})
    assert r.status_code == 200
    req = r.json()
    code = req["donor_code"]
    assert len(code) == 8 and set(code) <= set(_stub.CROCKFORD)
    assert req["memo"] == f"AQ1|hearing-aid|{code}|сәттілік/x"  # separator stripped from user text
    u = urlparse(req["uri"])
    assert u.scheme == "zcash" and u.path == req["address"]
    q = parse_qs(u.query)
    assert q["amount"] == ["0.25"]
    memo = base64.urlsafe_b64decode(q["memo"][0] + "=" * (-len(q["memo"][0]) % 4)).decode()
    assert memo == req["memo"]


@pytest.mark.parametrize("amount", [0, -5, 21_000_001 * 100_000_000])
def test_payment_request_rejects_bad_amount(client, amount):
    assert client.post("/api/campaigns/dos-shelter/request", json={"amount_zat": amount}).status_code == 422


def test_lookup_found_normalized(client):
    r = client.get("/api/lookup/xw7d-2phm")
    assert r.status_code == 200
    assert r.json()["donor_code"] == "XW7D2PHM"
    assert r.json()["amount_zat"] == 300_000_000


def test_lookup_pending_and_missing(client):
    code = client.post("/api/campaigns/dos-shelter/request", json={"amount_zat": 10_000_000}).json()["donor_code"]
    r = client.get(f"/api/lookup/{code}")
    assert r.status_code == 404 and r.json()["detail"] == "pending"
    r = client.get("/api/lookup/ZZZZZZZZ")
    assert r.status_code == 404 and r.json()["detail"] == "missing"
    assert client.get("/api/lookup/short").status_code == 404


def test_mock_autopay_delivers_request():
    with make_client(mock_autopay=0.0) as c:
        req = c.post("/api/campaigns/robotics-taraz/request", json={"amount_zat": 50_000_000}).json()
        c.app.state.backend.sync()
        tx = c.get(f"/api/lookup/{req['donor_code']}").json()
        assert tx["amount_zat"] == 50_000_000 and tx["confirmations"] == 0
        d = c.get("/api/campaigns/robotics-taraz").json()
        assert any(t["donor_code"] == req["donor_code"] for t in d["in"])


def test_sync_is_idempotent(client):
    before = client.get("/api/campaigns/dos-shelter").json()
    client.app.state.backend.sync()
    client.app.state.backend.sync()
    after = client.get("/api/campaigns/dos-shelter").json()
    assert len(after["in"]) == len(before["in"]) and after["raised_zat"] == before["raised_zat"]


def test_sync_failure_keeps_serving(client):
    class Broken:
        def list_transactions(self, since_height=None):
            raise ConnectionError("node down")

        def tip_height(self):
            raise ConnectionError("node down")

    b = client.app.state.backend
    b.chain = Broken()
    assert b.sync() == 0
    h = client.get("/api/health").json()
    assert h["tip_height"] is None and "node down" in h["error"]
    assert client.get("/api/campaigns/dos-shelter").status_code == 200


def test_health_and_meta():
    with make_client(zec_kzt=200000.0) as c:
        h = c.get("/api/health").json()
        assert h["tip_height"] == _stub.MockChain.tip and h["last_sync"]
        assert c.get("/api/meta").json()["zec_kzt"] == 200000.0


def test_qr_only_for_zcash_uris(client):
    r = client.get("/api/qr.svg", params={"data": "zcash:utest1abc?amount=1"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in r.content
    assert client.get("/api/qr.svg", params={"data": "https://evil.example"}).status_code == 422


def test_static_page_and_no_cors(client):
    r = client.get("/")
    assert r.status_code == 200 and "Ашық қор" in r.text
    r = client.get("/api/campaigns", headers={"Origin": "https://other.example"})
    assert "access-control-allow-origin" not in r.headers


def test_kazakh_strings_present():
    text = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    for ch in "әғқңөұүі":
        assert ch in text
