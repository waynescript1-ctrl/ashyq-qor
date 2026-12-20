"""PUBLIC_DEMO sandbox (api/sandbox.py): a visitor can try the donor path; nothing reaches the shared books."""

import hashlib
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from api.sandbox import COOKIE, Sandbox, SandboxError  # noqa: E402
from core import votekey  # noqa: E402

SLUG = "auyl-mektep"
REQ = f"/api/campaigns/{SLUG}/request"


def make(db=":memory:", **kw) -> TestClient:
    return TestClient(create_app(Settings(db_path=db, public_demo=True, **kw), run_sync_loop=False),
                      raise_server_exceptions=False)


def shared_state(c: TestClient) -> str:
    b = c.app.state.backend
    db = b.store.conn
    dump = [tuple(r) for t in ("requests", "ledger", "proposals", "campaigns")
            for r in db.execute(f"select * from {t} order by 1")]
    return hashlib.sha256(repr(dump).encode()).hexdigest()


def fresh(c: TestClient) -> TestClient:
    return TestClient(c.app, raise_server_exceptions=False)


def test_full_donor_path_in_the_sandbox_and_nothing_shared_changes():
    with make() as c:
        before = shared_state(c)
        shared_ledger = c.get("/api/campaigns").text
        r = c.post(REQ, json={"amount_zat": 150_000_000, "lang": "en"})
        assert r.status_code == 200
        code, uri = r.json()["donor_code"], r.json()["uri"]
        assert uri.startswith("zcash:") and r.json()["vote_key"]
        ck = r.headers["set-cookie"]
        assert COOKIE in ck and "HttpOnly" in ck and "SameSite=lax" in ck and "Max-Age=900" in ck
        assert c.post("/api/lookup", json={"donor_code": code}).status_code == 404  # not paid yet
        time.sleep(4.2)
        found = c.post("/api/lookup", json={"donor_code": code})
        assert found.status_code == 200 and found.json()["amount_zat"] == 150_000_000
        assert c.post("/api/receipt", json={"donor_code": code}).status_code == 200
        assert c.post("/api/voting", json={"donor_code": code}).json()["next_level"] == 0
        mine = c.get("/api/report/report.json").text
        assert code in mine or "150000000" in mine
        # vote through the sandbox as well
        seed = r.json()["vote_key"]
        v = c.post("/api/proposals/2/vote", json={"choice": "yes", "vote_key": votekey.key_at(seed, 0), "level": 0})
        assert v.status_code in (200, 409, 422)
        # the shared books, in this very process, are untouched
        assert shared_state(c) == before
        assert code not in "".join(fresh(c).get(p).text for p in ("/api/campaigns", f"/api/campaigns/{SLUG}", "/api/report/report.json"))
        assert fresh(c).get("/api/campaigns").text == shared_ledger


def test_two_sessions_do_not_see_each_other():
    with make() as a:
        b = fresh(a)
        ra, rb = a.post(REQ, json={"amount_zat": 100_000_000}), b.post(REQ, json={"amount_zat": 200_000_000})
        assert ra.json()["donor_code"] != rb.json()["donor_code"]
        assert a.cookies.get(COOKIE) != b.cookies.get(COOKIE)
        time.sleep(4.2)
        assert a.post("/api/lookup", json={"donor_code": ra.json()["donor_code"]}).status_code == 200
        assert a.post("/api/lookup", json={"donor_code": rb.json()["donor_code"]}).status_code == 404
        assert b.post("/api/lookup", json={"donor_code": rb.json()["donor_code"]}).status_code == 200
        assert b.post("/api/lookup", json={"donor_code": ra.json()["donor_code"]}).status_code == 404
        assert fresh(a).post("/api/lookup", json={"donor_code": ra.json()["donor_code"]}).status_code == 404  # no cookie
        forged = fresh(a)
        forged.cookies.set(COOKIE, "A" * 43)
        assert forged.post("/api/lookup", json={"donor_code": ra.json()["donor_code"]}).status_code == 404


def test_caps_and_expiry_and_lru_in_the_store():
    now = [1000.0]
    from core.chain_mock import MockChain  # noqa: F401  (the sandbox is the mock chain)
    s = Sandbox(Settings(), ttl=900, max_sessions=3, per_session=2, per_ip_hour=5, global_hour=100, clock=lambda: now[0])
    t1, b1, new = s.acquire(None, "ip-a")
    assert new and s.get(t1) is b1
    s.acquire(t1, "ip-a")
    with pytest.raises(SandboxError) as e:
        s.acquire(t1, "ip-a")
    assert e.value.detail == "sandbox_limit"  # per session
    toks = [s.acquire(None, f"ip-{i}")[0] for i in range(2)]
    t4, _, _ = s.acquire(None, "ip-x")  # a fourth session: the least recently used (t1) is evicted
    assert s.size() == 3 and s.get(t1) is None and s.get(t4) is not None and s.get(toks[0]) is not None
    with pytest.raises(SandboxError) as e:
        for _ in range(6):
            s.acquire(None, "ip-same")
    assert e.value.status == 429  # per address hash and hour
    now[0] += 901  # everything expires after 15 minutes
    assert s.size() == 0 and s.get(t4) is None
    s = Sandbox(Settings(), global_hour=6, clock=lambda: now[0])
    for i in range(6):
        s.acquire(None, f"fresh-{i}")
    with pytest.raises(SandboxError) as e:
        s.acquire(None, "fresh-z")
    assert e.value.status == 503  # the global cap
    now[0] += 3601
    s.acquire(None, "fresh-z")  # an hour later it is open again


def test_http_caps_answer_429_and_headers_stay():
    with make() as c:
        codes = [fresh(c).post(REQ, json={"amount_zat": 100_000}).status_code for _ in range(6)]
        assert codes[:5] == [200] * 5 and codes[5] == 429  # 5 a minute per address (endpoint limit)
        h = fresh(c).post(REQ, json={"amount_zat": 100_000}).headers
        assert "default-src 'none'" in h["content-security-policy"] and "strict-transport-security" in h


def test_shared_ledger_file_and_fund_file_never_written(tmp_path):
    db = tmp_path / "real.sqlite"
    fund = tmp_path / "fund.json"
    fund.write_text("{}")
    fh = hashlib.sha256(fund.read_bytes()).hexdigest()
    with make(db=str(db), fund_file="") as c:
        c.post(REQ, json={"amount_zat": 100_000_000})
        time.sleep(4.2)
        c.app.state.backend.store.conn.commit()
        n = c.app.state.backend.store.conn.execute("select count(*) from requests").fetchone()[0]
        assert n == 0  # not even a request row in the real database
    assert hashlib.sha256(fund.read_bytes()).hexdigest() == fh
    assert list(tmp_path.glob("*.png")) == []


def test_sandbox_off_for_a_non_mock_chain_and_by_switch():
    with make(sandbox=False) as c:
        assert c.post(REQ, json={"amount_zat": 100_000_000}).status_code == 403
        m = c.get("/api/meta").json()
        assert m["sandbox"] is False and m["public_demo"] is True
    class NotMock:  # a watch-only wallet stand-in
        viewing_key, birthday = "", None
        def tip_height(self): return 5
        def list_transactions(self, *a, **k): return []
    app = create_app(Settings(db_path=":memory:", public_demo=True, chain="mock"), run_sync_loop=False, chain=NotMock())
    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.post(REQ, json={"amount_zat": 100_000_000}).status_code == 403  # read-only: honest answer
        assert c.get("/api/meta").json()["sandbox"] is False


def test_no_route_besides_the_two_writes_mutates_and_other_methods_stay_closed():
    with make() as c:
        for m, p in [("PUT", REQ), ("DELETE", REQ), ("PATCH", "/api/proposals/1/vote"), ("GET", REQ), ("POST", "/api/campaigns")]:
            assert c.request(m, p, json={}).status_code in (404, 405)
        paths = {r.path for r in c.app.routes if "POST" in getattr(r, "methods", ())}
        assert {p for p in paths if p.startswith("/api/")} == {
            "/api/campaigns/{slug}/request", "/api/lookup", "/api/proposals/{pid}/vote", "/api/voting", "/api/receipt", "/api/qr.svg",
            "/api/campaigns/{slug}/delegate",  # a delegation link: a write route like a vote link (sandbox only)
            "/api/reports", "/api/paid-report/order"}  # HTTP 402: here both answer the labelled sample and write nothing
        r = c.post("/api/reports", json={"campaign": "auyl-mektep", "lang": "en"})
        assert r.status_code == 402 and r.json()["sample"] is True and r.json()["address"] is None


def test_oversized_and_malformed_sandbox_requests():
    with make() as c:
        assert c.post(REQ, content=b"x" * 5000, headers={"content-type": "application/json"}).status_code == 413
        assert c.post(REQ, json={"amount_zat": "1"}).status_code == 422
        assert c.post(REQ, json={"amount_zat": 100_000_000, "extra": 1}).status_code == 422
        assert c.get("/api/campaigns", headers={"Cookie": f"{COOKIE}=../../etc"}).status_code == 200
