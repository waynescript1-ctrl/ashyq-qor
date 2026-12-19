import base64
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import votekey  # noqa: E402
from core.chain_mock import DEMO_TIP, DEMO_VOTERS, MockChain, demo_voter_code  # noqa: E402
from core.memo import CROCKFORD, parse_memo  # noqa: E402

ZEC = 100_000_000


def make_client(chain=None, **kw) -> TestClient:
    s = Settings(db_path=":memory:", **kw)
    return TestClient(create_app(s, run_sync_loop=False, chain=chain))


@pytest.fixture
def client():
    with make_client() as c:
        yield c


def test_campaign_list_totals(client):
    r = client.get("/api/campaigns")
    assert r.status_code == 200
    slugs = [c["campaign"]["slug"] for c in r.json()]
    assert slugs == ["baspana-almaty", "auyl-mektep", "balalar-aurukhana"]
    shelter = r.json()[0]
    assert shelter["balance_zat"] == shelter["raised_zat"] - shelter["spent_zat"]
    assert sum(shelter["in_amounts"]) == shelter["raised_zat"]
    assert (shelter["proposals"], shelter["proposals_open"]) == (3, 1)


def test_campaign_detail_matches_contract(client):
    d = client.get("/api/campaigns/baspana-almaty").json()
    assert set(d) >= {"campaign", "raised_zat", "spent_zat", "balance_zat", "in", "out", "viewing_key",
                      "viewing_key_birthday", "proposals", "tip_height"}
    assert d["raised_zat"] == sum(t["amount_zat"] for t in d["in"] if t["confirmations"] > 0)
    assert d["spent_zat"] == sum(t["amount_zat"] for t in d["out"] if t["confirmations"] > 0)
    assert all(t["direction"] == "out" and t["donor_code"] is None for t in d["out"])
    assert {t["kind"] for t in d["in"]} == {"donation", "vote", "other"}  # other: AQ1 memo with a broken code
    assert d["viewing_key"].startswith("DEMO-ONLY") and d["viewing_key_birthday"] == 3_150_000
    tx_fields = {"txid", "campaign_slug", "direction", "amount_zat", "memo_raw", "donor_code",
                 "note", "block_height", "confirmations", "seen_at", "kind", "pool"}
    assert set(d["in"][0]) == tx_fields


def test_unknown_campaign_404(client):
    assert client.get("/api/campaigns/nope").status_code == 404
    assert client.post("/api/campaigns/nope/request", json={"amount_zat": ZEC}).status_code == 404


def test_payment_request_builds_zip321(client):
    r = client.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": 25_000_000, "note": "сәттілік|x"})
    assert r.status_code == 200
    req = r.json()
    code = req["donor_code"]
    assert len(code) == 8 and set(code) <= set(CROCKFORD)
    assert req["memo"] == f"AQ1|auyl-mektep|{code}|сәттілік/x"  # separator stripped from user text
    assert votekey.donor_code_for_seed(req["vote_key"]) == code
    u = urlparse(req["uri"])
    assert u.scheme == "zcash" and u.path == req["address"]
    q = parse_qs(u.query)
    assert q["amount"] == ["0.25"]
    memo = base64.urlsafe_b64decode(q["memo"][0] + "=" * (-len(q["memo"][0]) % 4)).decode()
    assert memo == req["memo"]


def test_payment_request_with_browser_derived_code(client):
    seed = votekey.generate_seed()
    code = votekey.donor_code_for_seed(seed)
    r = client.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC, "donor_code": code.lower()})
    assert r.status_code == 200 and r.json()["donor_code"] == code and r.json()["vote_key"] is None
    again = client.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC, "donor_code": code})
    assert again.status_code == 409
    bad = client.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC, "donor_code": "nope"})
    assert bad.status_code == 422


def test_payment_request_race_on_one_code_is_409_not_500(monkeypatch):
    """Two requests for one code that both pass the "is it free" check: the second gets 409."""
    from core.store import Store

    monkeypatch.setattr(Store, "donor_code_exists", lambda self, code: False)  # both requests see the code free
    code = votekey.donor_code_for_seed(votekey.generate_seed())
    with TestClient(create_app(Settings(db_path=":memory:"), run_sync_loop=False),
                    raise_server_exceptions=False) as c:
        first = c.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC, "donor_code": code})
        assert first.status_code == 200
        second = c.post("/api/campaigns/baspana-almaty/request", json={"amount_zat": ZEC, "donor_code": code})
        assert second.status_code == 409 and second.json()["detail"] == "donor code already used"


def test_sync_purges_old_unpaid_payment_requests():
    from core.requests import REQUEST_RETENTION_DAYS

    with make_client() as c:
        code = c.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC}).json()["donor_code"]
        fresh = c.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC}).json()["donor_code"]
        store = c.app.state.backend.store
        store.conn.execute("UPDATE requests SET created_at = '2020-01-01T00:00:00+00:00' WHERE donor_code = ?",
                           (code,))
        assert REQUEST_RETENTION_DAYS >= 30
        c.app.state.backend.sync()
        assert store.get_request(code) is None and store.get_request(fresh) is not None


@pytest.mark.parametrize("amount", [0, -5, 9_999, 21_000_001 * ZEC])
def test_payment_request_rejects_bad_amount(client, amount):
    assert client.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": amount}).status_code == 422


def test_lookup_found_normalized_with_reconciliation(client):
    r = client.get("/api/lookup/7kq2-m9xd")
    assert r.status_code == 200
    assert r.json()["donor_code"] == "7KQ2M9XD"
    assert r.json()["amount_zat"] == 50_000_000
    assert r.json()["reconciliation"]["status"] == "unrequested"


def test_lookup_unpaid_and_missing_look_the_same(client):
    # whether a code was requested is off-chain metadata: unpaid, unknown and malformed answer alike
    code = client.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": 10_000_000}).json()["donor_code"]
    r = client.post("/api/lookup", json={"donor_code": code})
    assert r.status_code == 404 and r.json()["detail"] == "not_found"
    r = client.get("/api/lookup/ZZZZZZZZ")
    assert r.status_code == 404 and r.json()["detail"] == "not_found"
    assert client.get("/api/lookup/short").json() == {"detail": "not_found"}


def test_underpayment_reported_by_lookup():
    chain = MockChain()
    with make_client(chain=chain) as c:
        req = c.post("/api/campaigns/auyl-mektep/request", json={"amount_zat": ZEC}).json()
        chain.add_donation("auyl-mektep", req["donor_code"], ZEC // 4, mined=True)
        chain.mine()
        c.app.state.backend.sync()
        rec = c.get(f"/api/lookup/{req['donor_code']}").json()["reconciliation"]
        assert (rec["status"], rec["received_zat"], rec["delta_zat"]) == ("underpaid", ZEC // 4, -3 * ZEC // 4)


def test_mock_autopay_delivers_request():
    with make_client(mock_autopay=0.0) as c:
        req = c.post("/api/campaigns/balalar-aurukhana/request", json={"amount_zat": 50_000_000}).json()
        b = c.app.state.backend
        b.sync()
        tx = c.get(f"/api/lookup/{req['donor_code']}").json()
        assert tx["amount_zat"] == 50_000_000 and tx["confirmations"] == 0
        b.sync()
        tx = c.get(f"/api/lookup/{req['donor_code']}").json()
        assert tx["confirmations"] == 1 and tx["reconciliation"]["status"] == "paid"


def test_sync_is_idempotent(client):
    before = client.get("/api/campaigns/baspana-almaty").json()
    client.app.state.backend.sync()
    client.app.state.backend.sync()
    after = client.get("/api/campaigns/baspana-almaty").json()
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
    assert h["tip_height"] == DEMO_TIP and h["error"] == "ConnectionError"  # last known tip; no internals
    assert client.get("/api/campaigns/baspana-almaty").status_code == 200


def test_health_and_meta():
    with make_client(zec_kzt=200000.0) as c:
        h = c.get("/api/health").json()
        assert h["tip_height"] == DEMO_TIP and h["last_sync"] and h["chain"] == "mock"
        assert c.get("/api/meta").json()["zec_kzt"] == 200000.0


def test_qr_only_for_zcash_uris(client):
    r = client.get("/api/qr.svg", params={"data": "zcash:utest1abc?amount=1"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in r.content
    assert client.get("/api/qr.svg", params={"data": "https://evil.example"}).status_code == 422


def test_static_page_local_assets_no_cors(client):
    r = client.get("/")
    assert r.status_code == 200 and "Ашық қор" in r.text
    # nothing is loaded from another origin: no CDN, no analytics
    for name in ("index.html", "app.js", "style.css", "i18n.js"):
        text = (ROOT / "web" / name).read_text(encoding="utf-8")
        # not loads, so allowed: the link-preview tags name this site's own address (crawlers need it absolute),
        # and #/ecosystem links to the tools' repositories on GitHub
        text = re.sub(r'<meta property="og:(?:url|image)" content="https://ashyq-qor\.pages\.dev/[\w.-]*">', "", text)
        text = text.replace('const ECO_GH = "https://github.com/";', "")
        assert "http://" not in text.replace("http://www.w3.org", "") and "https://" not in text, name
    r = client.get("/api/campaigns", headers={"Origin": "https://other.example"})
    assert "access-control-allow-origin" not in r.headers


def test_kazakh_strings_present():
    text = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    for ch in "әғқңөұүі":
        assert ch in text


# --- governance ---------------------------------------------------------------


def test_proposals_list_and_detail(client):
    ps = client.get("/api/proposals", params={"campaign": "baspana-almaty"}).json()
    assert [(p["proposal"]["id"], p["status"]) for p in ps] == [(1, "approved"), (2, "open"), (3, "rejected")]
    d = client.get("/api/proposals/1").json()
    assert d["yes_zat"] == int(1.95 * ZEC) and d["spent_zat"] == 90_000_000
    assert len(d["proposal"]["digest"]) == 64
    assert client.get("/api/proposals/99").status_code == 404
    camp = client.get("/api/campaigns/baspana-almaty").json()
    assert [p["proposal"]["id"] for p in camp["proposals"]] == [1, 2, 3]


def test_voting_info(client):
    code = demo_voter_code("dana")
    v = client.get(f"/api/voting/{code.lower()}").json()
    assert v["next_level"] == 4 and v["weights"] == {"baspana-almaty": ZEC}
    assert client.get("/api/voting/xx").status_code == 404


def test_vote_with_browser_derived_key_then_tally_moves():
    chain = MockChain()
    with make_client(chain=chain) as c:
        seed, code = DEMO_VOTERS["dana"], demo_voter_code("dana")
        lvl = c.get(f"/api/voting/{code}").json()["next_level"]
        r = c.post("/api/proposals/2/vote", json={"choice": "yes", "vote_key": votekey.key_at(seed, lvl),
                                                  "level": lvl})
        assert r.status_code == 200, r.text
        v = r.json()
        assert v["donor_code"] == code and v["weight_zat"] == ZEC and v["amount_zat"] == 10_000
        pm = parse_memo(v["memo"])
        assert (pm.kind, pm.proposal_id, pm.choice, pm.vote_level) == ("vote", 2, "yes", lvl)
        q = parse_qs(urlparse(v["uri"]).query)
        assert q["amount"] == ["0.0001"]
        before = c.get("/api/proposals/2").json()
        chain.add_tx("in", v["amount_zat"], v["memo"], mined=True)
        chain.mine()
        c.app.state.backend.sync()
        after = c.get("/api/proposals/2").json()
        assert after["no_zat"] == before["no_zat"] - ZEC
        assert after["yes_zat"] == before["yes_zat"] + ZEC + int(0.35 * ZEC)  # bolat's pending vote mined too
        # the same key cannot be used twice
        r = c.post("/api/proposals/2/vote", json={"choice": "no", "vote_key": votekey.key_at(seed, lvl),
                                                  "level": lvl})
        assert r.status_code == 409 and r.json()["detail"] == "stale_level"


def _key_body(client, seed, choice):
    """What the page sends: the next level and the one key it reveals, computed from the seed locally."""
    code = votekey.donor_code_for_seed(seed)
    r = client.post("/api/voting", json={"donor_code": code})
    level = r.json()["next_level"] if r.status_code == 200 else 0
    return {"choice": choice, "vote_key": votekey.key_at(seed, level), "level": level}


def test_vote_errors(client):
    seed = DEMO_VOTERS["aigerim"]
    assert client.post("/api/proposals/1/vote", json=_key_body(client, seed, "yes")).status_code == 409
    r = client.post("/api/proposals/2/vote", json=_key_body(client, votekey.generate_seed(), "yes"))
    assert r.status_code == 422 and r.json()["detail"] == "no_weight"
    assert client.post("/api/proposals/2/vote", json=_key_body(client, seed, "maybe")).status_code == 422
    assert client.post("/api/proposals/2/vote", json={"choice": "yes"}).status_code == 422
    assert client.post("/api/proposals/9/vote", json=_key_body(client, seed, "yes")).status_code == 404


def test_vote_never_accepts_a_seed(client):
    """CONTRACT.md: the seed is never accepted; a body that carries one is refused and not echoed."""
    seed = DEMO_VOTERS["aigerim"]
    r = client.post("/api/proposals/2/vote", json={"choice": "yes", "seed": seed})
    assert r.status_code == 422 and seed not in r.text
    ok = _key_body(client, seed, "yes")
    r = client.post("/api/proposals/2/vote", json={**ok, "seed": seed})
    assert r.status_code == 422 and seed not in r.text


def test_fund_file_with_auto_address(tmp_path):
    class Watch(MockChain):
        def new_address(self):
            from core.chain_mock import demo_address
            return demo_address("from-watch-wallet")

    doc = {
        "campaigns": [{"slug": "su-auyl", "title_kk": "Су", "title_ru": "Вода", "title_en": "Water",
                       "address": "auto", "goal_zat": 2 * ZEC}],
        "proposals": [{"id": 7, "campaign_slug": "su-auyl", "title_kk": "Құбыр", "title_ru": "Труба",
                       "title_en": "Pipe", "amount_zat": ZEC, "recipient": "ЖШС Су", "deadline_height": DEMO_TIP + 50}],
    }
    f = tmp_path / "fund.json"
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    with make_client(chain=Watch(fixtures=False, tip=DEMO_TIP), fund_file=str(f)) as c:
        d = c.get("/api/campaigns/su-auyl").json()
        assert d["campaign"]["address"].startswith("utest1")
        assert d["proposals"][0]["status"] == "open" and d["proposals"][0]["blocks_left"] == 50


def test_fund_file_is_reloaded_when_it_changes(tmp_path):
    import os

    from core.chain_mock import demo_address

    class Watch(MockChain):
        def new_address(self):
            return demo_address("from-watch-wallet")

    doc = {"campaigns": [{"slug": "su-auyl", "title_kk": "Су", "title_ru": "Вода", "title_en": "Water",
                          "address": "auto", "goal_zat": 2 * ZEC}], "proposals": []}
    f = tmp_path / "fund.json"
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    with make_client(chain=Watch(fixtures=False, tip=DEMO_TIP), fund_file=str(f)) as c:
        assert c.get("/api/proposals").json() == []
        doc["proposals"].append({"id": 3, "campaign_slug": "su-auyl", "title_kk": "Құбыр", "title_ru": "Труба",
                                 "title_en": "Pipe", "amount_zat": ZEC, "recipient": "ЖШС Су",
                                 "deadline_height": DEMO_TIP + 30})
        f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        st = f.stat()
        os.utime(f, (st.st_atime, st.st_mtime + 5))
        c.app.state.backend.sync()
        [t] = c.get("/api/proposals").json()
        assert t["proposal"]["id"] == 3 and t["blocks_left"] == 30
        addr = c.get("/api/campaigns/su-auyl").json()["campaign"]["address"]
        os.utime(f, (st.st_atime, st.st_mtime + 10))
        c.app.state.backend.sync()  # reload keeps the campaign's address
        assert c.get("/api/campaigns/su-auyl").json()["campaign"]["address"] == addr


def test_crowd_estimate_in_summary_and_request(client):
    d = client.get("/api/campaigns/baspana-almaty").json()
    c = d["crowd"]
    assert set(c) == {"days", "donors", "gifts", "similar", "blends"} and c["similar"] is None
    assert c["donors"] <= len({t["donor_code"] for t in d["in"] if t["kind"] == "donation"})
    r = client.post("/api/campaigns/baspana-almaty/request", json={"amount_zat": 25_000_000}).json()
    assert set(r["crowd"]) == set(c) and isinstance(r["crowd"]["similar"], int)
    assert r["crowd"]["donors"] == c["donors"]


def test_regions_show_only_groups_of_three(client):
    r = client.get("/api/regions?lang=en")
    assert r.status_code == 200
    d = r.json()
    assert d["min_donors"] == 3 and len(d["regions"]) == 20
    shown = {x["code"]: x["donors"] for x in d["regions"] if "donors" in x}
    assert shown and all(n >= 3 for n in shown.values())  # the demo has Almaty and Astana lit, Karaganda and Turkistan hidden
    assert d["hidden_donors"] >= 1 and d["untagged_donors"] >= 1
    kk = client.get("/api/regions?lang=kk").json()
    assert [x["code"] for x in kk["regions"]] == [x["code"] for x in d["regions"]]
    assert client.get("/api/regions?lang=xx").status_code == 422
