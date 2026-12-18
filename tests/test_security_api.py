"""Security review of the HTTP API (findings in docs/SECURITY_REVIEW.md)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import votekey  # noqa: E402
from core.chain_mock import DEMO_VOTERS, MockChain, demo_voter_code  # noqa: E402

ZEC = 100_000_000
REQ = "/api/campaigns/auyl-mektep/request"


def make_client(chain=None, **kw) -> TestClient:
    return TestClient(create_app(Settings(db_path=":memory:", **kw), run_sync_loop=False, chain=chain))


@pytest.fixture
def client():
    with make_client() as c:
        yield c


# --- F-01 security headers / CSP ---------------------------------------------


@pytest.mark.parametrize("path", ["/", "/app.js", "/api/campaigns", "/api/campaigns/nope"])
def test_security_headers_everywhere(client, path):
    h = client.get(path).headers
    csp = h["content-security-policy"]
    directives = dict((d.strip().split(" ", 1) + [""])[:2] for d in csp.split(";") if d.strip())
    assert directives["default-src"] == "'none'"
    assert directives["script-src"] == "'self'"  # no inline script, no eval
    assert "unsafe-inline" not in directives["style-src"]
    assert directives["frame-ancestors"] == "'none'" and directives["base-uri"] == "'none'"
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["x-frame-options"] == "DENY"
    assert "geolocation=()" in h["permissions-policy"]
    assert h["cross-origin-opener-policy"] == "same-origin"


def test_private_answers_are_not_cached(client):
    r = client.post("/api/lookup", json={"donor_code": "7KQ2M9XD"})
    assert r.headers["cache-control"] == "no-store"
    assert client.post(REQ, json={"amount_zat": ZEC}).headers["cache-control"] == "no-store"


def test_swagger_ui_pulling_cdn_scripts_is_off(client):
    assert client.get("/api/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/api/openapi.json").status_code == 200


# --- F-02 input validation ------------------------------------------------------


@pytest.mark.parametrize("body", [
    {"amount_zat": "100000000"},  # string
    {"amount_zat": 100000000.0},  # float
    {"amount_zat": True},  # bool
    {"amount_zat": ZEC, "note": 5},
    {"amount_zat": ZEC, "is_admin": True},  # unknown field
    {"amount_zat": ZEC, "donor_code": ["7KQ2M9XD"]},
    {"amount_zat": 10 ** 30},
])
def test_request_json_types_are_strict(client, body):
    assert client.post(REQ, json=body).status_code == 422


@pytest.mark.parametrize("raw", ['{"amount_zat": NaN}', '{"amount_zat": Infinity}', '{"amount_zat": 1e8}', "[1]",
                                 '{"amount_zat": 100000000, "amount_zat": 1}'])
def test_request_rejects_json_tricks(client, raw):
    r = client.post(REQ, content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_cross_site_form_post_is_not_parsed_as_json(client):
    r = client.post(REQ, content='{"amount_zat": 100000000}', headers={"Content-Type": "text/plain"})
    assert r.status_code in (415, 422)


def test_oversized_body_is_refused_before_parsing(client):
    big = '{"amount_zat": 100000000, "note": "' + "x" * 200_000 + '"}'
    r = client.post(REQ, content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_validation_errors_do_not_echo_secrets(client):
    secret = "SECRETVOTEKEY0123456789XYZ"  # 26 chars: over the limit  # gitleaks:allow (test value)
    r = client.post("/api/proposals/2/vote", json={"choice": "yes", "vote_key": secret, "level": 1})
    assert r.status_code == 422 and secret not in r.text
    assert r.json()["detail"] == "invalid_request"


@pytest.mark.parametrize("path", [
    "/api/proposals/99999999999999999999999999",
    "/api/proposals/-1",
    "/api/proposals/0",
])
def test_out_of_range_ids_are_404_not_500(client, path):
    assert client.get(path).status_code in (404, 422)


def test_vote_on_huge_proposal_id_is_not_500(client):
    r = client.post("/api/proposals/99999999999999999999999/vote", json={"choice": "yes", "vote_key": "0" * 16, "level": 0})
    assert r.status_code in (404, 422)


@pytest.mark.parametrize("slug", ["x' OR '1'='1", "baspana-almaty'--", "../../etc/passwd", "a" * 300, "%00"])
def test_slug_injection(client, slug):
    assert client.get(f"/api/campaigns/{slug}").status_code == 404
    # 405: the HTTP client already collapsed "../" and the path landed on the static files
    assert client.post(f"/api/campaigns/{slug}/request", json={"amount_zat": ZEC}).status_code in (404, 405)
    r = client.get("/api/proposals", params={"campaign": slug})
    assert r.status_code == 200 and r.json() == []


@pytest.mark.parametrize("path", ["/..%2fapi%2fmain.py", "/%2e%2e/api/main.py", "/web/../api/main.py",
                                  "/../README.md", "/fonts/..%2f..%2fapi%2fmain.py", "/.git/config"])
def test_static_files_do_not_escape_web_dir(client, path):
    r = client.get(path)
    assert r.status_code == 404 or "create_app" not in r.text
    assert "[core]" not in r.text


@pytest.mark.parametrize("method", ["PUT", "DELETE", "PATCH", "TRACE"])
def test_unexpected_methods(client, method):
    assert client.request(method, "/api/campaigns").status_code == 405


def test_health_does_not_leak_internal_errors(client):
    class Broken:
        def list_transactions(self, since_height=None):
            raise ConnectionError("zecd unreachable at http://10.1.2.3:18252/ password=hunter2")

        def tip_height(self):
            raise ConnectionError("zecd unreachable at http://10.1.2.3:18252/ password=hunter2")

    client.app.state.backend.chain = Broken()
    client.app.state.backend.sync()
    err = client.get("/api/health").json()["error"]
    assert err and "10.1.2.3" not in err and "hunter2" not in err


# --- F-03 donor codes: enumeration, rate limits, codes out of URLs ----------------


def test_lookup_answers_are_constant_for_missing_pending_and_malformed(client):
    code = client.post(REQ, json={"amount_zat": ZEC}).json()["donor_code"]
    answers = []
    for c in (code, "ZZZZZZZZ", "short"):
        r = client.post("/api/lookup", json={"donor_code": c})
        answers.append((r.status_code, r.json()))
        g = client.get(f"/api/lookup/{c}")
        answers.append((g.status_code, g.json()))
    assert len({str(a) for a in answers}) == 1 and answers[0][0] == 404


def test_lookup_by_post_body(client):
    r = client.post("/api/lookup", json={"donor_code": "7kq2-m9xd"})
    assert r.status_code == 200 and r.json()["donor_code"] == "7KQ2M9XD"


def test_voting_info_by_post_body(client):
    code = demo_voter_code("dana")
    r = client.post("/api/voting", json={"donor_code": code})
    assert r.status_code == 200 and r.json()["next_level"] == 4


def test_qr_by_post_body(client):
    r = client.post("/api/qr.svg", json={"data": "zcash:utest1abc?amount=1"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert client.post("/api/qr.svg", json={"data": "javascript:alert(1)"}).status_code == 422


def test_lookup_is_rate_limited_per_client(client):
    codes = [s for s in ("%08d" % i for i in range(200))]
    statuses = [client.post("/api/lookup", json={"donor_code": c}).status_code for c in codes]
    assert 429 in statuses
    r = client.post("/api/lookup", json={"donor_code": "7KQ2M9XD"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_rate_limiter_buckets_are_per_client_and_refill():
    from api.ratelimit import RateLimiter

    rl = RateLimiter({"lookup": (3, 60.0)})
    now = 1000.0
    assert [rl.check("lookup", "a", now) for _ in range(4)][-1] > 0  # 4th is refused: retry-after > 0
    assert rl.check("lookup", "b", now) == 0  # another client has its own bucket
    assert rl.check("lookup", "a", now + 20.0) == 0  # one token back after 20 s
    rl.forget_idle(now + 10_000)
    assert len(rl) == 0  # idle buckets (client addresses) are not kept


def test_requests_and_votes_are_rate_limited(client):
    statuses = [client.post(REQ, json={"amount_zat": ZEC}).status_code for _ in range(60)]
    assert statuses[0] == 200 and 429 in statuses
    statuses = [client.post("/api/proposals/2/vote", json={"choice": "yes", "vote_key": votekey.generate_seed(), "level": 0}).status_code
                for _ in range(40)]
    assert 429 in statuses


def test_rate_limits_can_be_disabled_for_trusted_setups():
    with make_client(rate_limit=False) as c:
        assert all(c.post("/api/lookup", json={"donor_code": "ZZZZZZZZ"}).status_code == 404 for _ in range(150))


# --- F-07 expensive endpoints -----------------------------------------------------


def test_tally_is_computed_once_per_ledger_change(monkeypatch):
    import api.backend as backend_mod

    calls = []
    real = backend_mod.tally_all
    monkeypatch.setattr(backend_mod, "tally_all", lambda *a, **k: calls.append(1) or real(*a, **k))
    chain = MockChain()
    with make_client(chain=chain) as c:
        for _ in range(5):
            c.get("/api/campaigns")
            c.get("/api/campaigns/baspana-almaty")
            c.get("/api/proposals/2")
        n = len(calls)
        assert n <= 1
        chain.add_tx("in", ZEC, "AQ1|baspana-almaty|7KQ2M9XD|again", mined=True)
        chain.mine()
        c.app.state.backend.sync()
        c.get("/api/proposals/2")
        c.get("/api/campaigns")
        assert len(calls) == n + 1


def test_vote_with_revealed_key_via_post_voting(client):
    seed, code = DEMO_VOTERS["dana"], demo_voter_code("dana")
    lvl = client.post("/api/voting", json={"donor_code": code}).json()["next_level"]
    r = client.post("/api/proposals/2/vote", json={"choice": "yes", "vote_key": votekey.key_at(seed, lvl), "level": lvl})
    assert r.status_code == 200
