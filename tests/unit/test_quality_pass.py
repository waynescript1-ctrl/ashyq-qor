"""Branches the coverage run showed untested: refusals in the vote builder, fund-file readers,
the auditor's HTTP source, the governance command line and what the API says when it fails."""

import json
import urllib.error

import pytest
from fastapi.testclient import TestClient

from api.backend import Settings
from api.main import create_app
from core import audit as A
from core import governance as G
from core import votekey
from core.chain_mock import DEMO_CAMPAIGNS, DEMO_PROPOSALS, DEMO_TIP, DEMO_VOTERS, MockChain
from core.governance import VoteError, build_vote, build_vote_from_seed, check_code


def _prop_and_campaign():
    p = next(x for x in DEMO_PROPOSALS if x.deadline_height > DEMO_TIP)
    c = next(x for x in DEMO_CAMPAIGNS if x.slug == p.campaign_slug)
    return p, c


def test_vote_refused_for_bad_key_and_exhausted_chain():
    p, c = _prop_and_campaign()
    ledger = MockChain().list_transactions()
    with pytest.raises(VoteError, match="bad_key"):
        build_vote(p, c, ledger, DEMO_TIP, "yes", vote_key="not-a-key", level=0)
    key = votekey.key_at(DEMO_VOTERS["dana"], 1)
    with pytest.raises(VoteError, match="vote_keys_used_up"):
        build_vote(p, c, ledger, DEMO_TIP, "yes", vote_key=key, level=votekey.CHAIN_LEN + 1)
    with pytest.raises(VoteError, match="bad_choice"):
        build_vote(p, c, ledger, DEMO_TIP, "maybe", vote_key=key, level=1)


def test_vote_from_seed_with_garbage_seed_and_bad_code():
    p, c = _prop_and_campaign()
    with pytest.raises(VoteError, match="bad_key"):
        build_vote_from_seed(p, c, [], DEMO_TIP, "yes", "garbage")
    with pytest.raises(VoteError, match="bad_code"):
        check_code("l0l0-!")


def test_governance_cli_prints_a_line_per_proposal(tmp_path, capsys):
    f = tmp_path / "proposals.json"
    f.write_text(json.dumps([p.__dict__ for p in DEMO_PROPOSALS], default=str), encoding="utf-8")
    assert G._main([str(f), "--mock"]) == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("P")]
    assert len(lines) == len(DEMO_PROPOSALS)
    assert any("[" in ln and "zat" in ln for ln in lines)


def test_load_zns_reads_names_addresses_and_ignores_auto(tmp_path):
    f = tmp_path / "fund.json"
    f.write_text(json.dumps({"zns_registry_key": "KEY", "campaigns": [
        {"slug": "a", "zns_name": "a.zec", "address": "auto"},
        {"slug": "b", "address": "u1abc"},
        {"slug": "c"}]}), encoding="utf-8")
    names, addrs, key = A.load_zns(f)
    assert names == {"a": "a.zec"} and addrs == {"b": "u1abc"} and key == "KEY"
    f.write_text(json.dumps({"zns_registry_key": "", "campaigns": []}), encoding="utf-8")
    assert A.load_zns(f)[2] is None


def test_api_snapshot_marks_an_unpublished_campaign_instead_of_failing(monkeypatch):
    def fake(url):
        if url.endswith("/api/proposals"):
            return []
        if url.endswith("/gone"):
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        return {"ok": True}

    monkeypatch.setattr(A, "_get_json", fake)
    camps, props = A.api_snapshot("http://x/", ["here", "gone"])
    assert camps == {"here": {"ok": True}, "gone": None} and props == []


def test_export_with_a_malformed_row_is_refused_without_the_raw_row():
    good = {"txid": "ab" * 32, "direction": "in", "amount_zat": 5, "memo_raw": "", "block_height": 10, "seen_at": ""}
    for bad in ({"direction": "sideways"}, {"amount_zat": -1}, {"amount_zat": "5"}, {"block_height": "x"}):
        rows = [good | bad]
        doc = {"format": A.EXPORT_FORMAT, "slugs": [], "proposals": [], "network": "t",
               "tip_height": 1, "rows": rows, "rows_sha256": A.sha256_hex(A.canonical_json(rows))}
        with pytest.raises(Exception) as e:
            A.ExportChain(doc).list_transactions()
        assert "bad row" in str(e.value) and "Traceback" not in str(e.value)


def test_public_demo_failure_answers_hide_internals(monkeypatch):
    app = create_app(Settings(db_path=":memory:", public_demo=True), run_sync_loop=False)

    def boom(*a, **k):
        raise RuntimeError("secret path C:\\Users\\x\\data.sqlite")

    app.state.backend.campaigns = boom
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/api/campaigns")
        assert r.status_code == 500 and r.json() == {"detail": "server_error"}
        assert "secret" not in r.text and "Traceback" not in r.text
        r = c.post("/api/campaigns/x/request", content=b"{" , headers={"content-type": "application/json"})
        assert r.status_code in (404, 413, 422) and "Traceback" not in r.text and "line" not in r.text
        r = c.post("/api/proposals/2/vote", content=b"x" * 70_000, headers={"content-type": "application/json"})
        assert r.status_code == 413 and r.json() == {"detail": "body_too_large"}


def test_static_page_is_gzipped_and_cached_but_api_is_neither():
    with TestClient(create_app(Settings(db_path=":memory:"), run_sync_loop=False)) as c:
        js = c.get("/app.js", headers={"accept-encoding": "gzip"})
        assert js.headers["content-encoding"] == "gzip" and js.headers["cache-control"] == "no-cache"
        font = c.get("/fonts/golos-text.woff2")
        assert font.headers["cache-control"] == "public, max-age=604800"
        api = c.get("/api/campaigns", headers={"accept-encoding": "gzip"})
        assert "content-encoding" not in api.headers and api.headers["cache-control"] == "no-store"
