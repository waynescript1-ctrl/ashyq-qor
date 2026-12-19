"""PUBLIC_DEMO=1 (api/publicdemo.py): nothing a stranger sends changes the books, config or the bot."""

import logging
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402

SLUG = "auyl-mektep"
WRITES = [("POST", f"/api/campaigns/{SLUG}/request", {"amount_zat": 100_000_000}),
          ("POST", "/api/proposals/1/vote", {"choice": "yes"}),
          ("POST", "/api/proposals/2/vote", {"choice": "no", "vote_key": "x" * 16})]
# odd methods and paths a scanner would try
ATTACKS = [("PUT", "/api/campaigns", None), ("DELETE", f"/api/campaigns/{SLUG}", None),
           ("PATCH", "/api/proposals/1", None), ("OPTIONS", "/api/campaigns", None),
           ("POST", "/api/campaigns", {}), ("POST", "/api/health", {}), ("POST", "/", {}),
           ("PUT", "/api/lookup", {"donor_code": "ZZZZZZZZ"}), ("TRACE", "/", None)]


def make(**kw) -> TestClient:
    kw.setdefault("sandbox", False)  # the read-only face; the sandbox has its own tests (test_sandbox.py)
    return TestClient(create_app(Settings(db_path=":memory:", public_demo=True, **kw), run_sync_loop=False),
                      raise_server_exceptions=False)


@pytest.fixture
def client():
    with make() as c:
        yield c


def rows(c: TestClient) -> int:
    db = c.app.state.backend.store.conn
    return sum(db.execute(f"select count(*) from {t}").fetchone()[0] for t in ("requests", "ledger", "proposals", "campaigns"))


@pytest.mark.parametrize("method,path,body", WRITES)
def test_every_write_route_is_refused(client, method, path, body):
    before = rows(client)
    r = client.request(method, path, json=body)
    assert r.status_code == 403 and r.json() == {"detail": "demo_read_only"}
    assert rows(client) == before


@pytest.mark.parametrize("method,path,body", ATTACKS)
def test_other_methods_are_refused(client, method, path, body):
    r = client.request(method, path, json=body) if body is not None else client.request(method, path)
    assert r.status_code == 405 and "access-control-allow-origin" not in r.headers


def test_no_cors_ever(client):
    r = client.get("/api/campaigns", headers={"Origin": "https://evil.example"})
    assert not any(h.startswith("access-control-") for h in r.headers)
    r = client.options("/api/campaigns", headers={"Origin": "https://evil.example",
                                                  "Access-Control-Request-Method": "POST"})
    assert r.status_code == 405 and not any(h.startswith("access-control-") for h in r.headers)


def test_read_only_posts_stay_open_and_answer_constantly(client):
    assert client.post("/api/lookup", json={"donor_code": "ZZZZZZZZ"}).status_code == 404
    assert client.post("/api/voting", json={"donor_code": "ZZZZZZZZ"}).status_code == 200  # constant, empty answer
    assert client.post("/api/receipt", json={"donor_code": "ZZZZZZZZ"}).status_code == 404
    assert client.post("/api/qr.svg", json={"data": "zcash:u1abc"}).status_code == 200
    assert client.get("/api/campaigns").status_code == 200 and client.get("/").status_code == 200
    assert client.get("/healthz").json() == {"status": "ok"}


def test_codes_do_not_belong_in_urls(client):
    assert client.get("/api/lookup/ZZZZZZZZ").status_code == 404
    assert client.get("/api/voting/ZZZZZZZZ").status_code == 404


def test_schema_and_docs_are_off(client):
    for p in ("/api/openapi.json", "/api/docs", "/docs", "/redoc"):
        assert client.get(p).status_code == 404


def test_headers_on_every_answer_including_refusals(client):
    for r in (client.get("/"), client.get("/api/campaigns"), client.get("/nope"),
              client.post(f"/api/campaigns/{SLUG}/request", json={}), client.delete("/")):
        h = r.headers
        assert "default-src 'none'" in h["content-security-policy"]
        assert not re.search(r"https?://", h["content-security-policy"])  # no third-party origin
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer" and "strict-transport-security" in h
        assert "server" not in h


def test_body_and_url_limits(client):
    assert client.post("/api/lookup", content=b"x" * 5000, headers={"content-type": "application/json"}).status_code == 413
    assert client.get("/api/ask?q=" + "a" * 3000).status_code == 414
    assert client.get("/" + "a" * 300).status_code == 414


def test_rate_limit_per_address_and_forwarded_header_is_not_believed():
    with make() as c:
        codes = [c.post("/api/lookup", json={"donor_code": "ZZZZZZZZ"},
                        headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code for i in range(25)]
        assert codes[:20] == [404] * 20 and 429 in codes[20:]  # a spoofed header does not buy a fresh bucket
    with make() as c:
        codes = [c.get("/api/campaigns").status_code for _ in range(260)]
        # the overall budget; the limiter's clock is frozen in conftest.py, so no token refills mid-loop
        assert 429 in codes and codes.index(429) == 240
        assert c.get("/api/campaigns").headers["retry-after"]


def test_no_stack_trace_or_path_in_errors(monkeypatch):
    with make() as c:
        def boom(*a, **k):
            raise RuntimeError(f"secret {ROOT}")
        monkeypatch.setattr(c.app.state.backend, "campaigns", boom)
        r = c.get("/api/campaigns")
        assert r.status_code == 500 and r.json() == {"detail": "server_error"}
        assert "Traceback" not in r.text and str(ROOT) not in r.text and "secret" not in r.text
        bad = c.post("/api/lookup", json={"donor_code": 5, "extra": "SECRETVALUE"})
        assert bad.status_code == 422 and "SECRETVALUE" not in bad.text


def test_no_secrets_in_any_public_answer(monkeypatch):
    secrets_ = {"ZECD_RPC_PASSWORD": "hunter2-rpc", "BOT_TOKEN": "123456:AAFakeTelegramToken", "TELEGRAM_BOT_TOKEN": "654321:BBFake"}
    for k, v in secrets_.items():
        monkeypatch.setenv(k, v)
    with make() as c:
        c.app.state.backend.last_error = "cannot reach http://user:hunter2-rpc@zecd:18252"
        body = "\n".join(c.get(p).text for p in [
            "/", "/app.js", "/api/meta", "/api/health", "/healthz", "/api/campaigns", "/api/proposals", "/api/report",
            "/api/report/report.json", f"/api/campaigns/{SLUG}", f"/api/campaigns/{SLUG}/explain"])
        assert not any(v in body for v in secrets_.values()) and "hunter2" not in body
        assert c.get("/api/health").json()["error"] is None
        assert c.get("/api/meta").json()["public_demo"] is True
        # the fund's *viewing* key is public by design (watch-only); a spending key never is
        assert not re.search(r"secret-extended-key|zxviews|\bspendingkey\b", body, re.I)


def test_log_keeps_no_address_in_clear(client, caplog):
    caplog.set_level(logging.INFO, logger="ashyq.demo")
    client.post(f"/api/campaigns/{SLUG}/request", json={}, headers={"X-Forwarded-For": "198.51.100.77"})
    client.delete("/")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "denied write" in text and "denied method" in text
    assert "testclient" not in text and "198.51.100.77" not in text and "127.0.0.1" not in text
    assert re.search(r"denied write [0-9a-f]{8} POST", text)


def test_ledger_unchanged_after_a_barrage(client):
    before = (client.get("/api/campaigns").text, client.get("/api/proposals").text, client.get("/api/report/report.json").text)
    for _ in range(3):
        for m, p, b in WRITES + ATTACKS:
            client.request(m, p, json=b) if b is not None else client.request(m, p)
    assert (client.get("/api/campaigns").text, client.get("/api/proposals").text,
            client.get("/api/report/report.json").text) == before


def test_normal_mode_is_untouched():
    with TestClient(create_app(Settings(db_path=":memory:"), run_sync_loop=False)) as c:
        assert c.post(f"/api/campaigns/{SLUG}/request", json={"amount_zat": 100_000_000}).status_code == 200
        assert c.get("/api/meta").json()["public_demo"] is False
