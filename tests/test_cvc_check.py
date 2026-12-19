"""python -m tools cvc-check: published coinholder tallies cross-checked across vote servers (recorded fixtures, no network)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tools import cvc_check as c

ROOT = Path(__file__).resolve().parent.parent
HTTP = json.loads((ROOT / "tests" / "fixtures" / "cvc" / "http-2026-12-19.json").read_text(encoding="utf-8"))["responses"]
RUN = ROOT / "docs" / "runs" / "cvc-check-2026-12-19.json"
RID = "bb9698773f85ba43efdfe6e39e0a52573a323cb50006f5f67ad72b2b3961c61d"


def getter(responses: dict, fail: tuple[str, ...] = ()):
    def get(url: str) -> bytes:
        if any(f in url for f in fail) or url not in responses:
            raise OSError(f"unreachable {url}")
        body = responses[url]
        return (body if isinstance(body, str) else json.dumps(body)).encode()
    return get


def test_recorded_servers_agree_and_key_matches_attestation():
    snap = c.fetch(getter(HTTP), rounds=3, now="2026-12-19T21:25:00Z")
    assert list(snap["rounds"]) == [RID]
    res = c.check(snap)
    assert res["overall"] == "PASS" and res["guide"] == "OK"
    r = res["rounds"][0]
    assert r["servers_answered"] == 3 and r["tally_rows"] == 33 and not r["problems"]


def test_missing_vote_decision_is_option_zero():
    assert c.tally_rows([{"proposal_id": 32, "total_value": 2}, {"proposal_id": 32, "vote_decision": 1, "total_value": 1}]) == [[32, 0, 2], [32, 1, 1]]


def test_one_server_with_a_different_tally_is_a_mismatch():
    http = copy.deepcopy(HTTP)
    http[f"https://zvote.zfnd.org/shielded-vote/v1/tally-results/{RID}"]["results"][0]["total_value"] += 1
    res = c.check(c.fetch(getter(http)))
    assert res["overall"] == "MISMATCH"
    assert "from ZF" in res["rounds"][0]["problems"][0]


def test_key_not_matching_the_attestation_is_a_mismatch():
    http = copy.deepcopy(HTTP)
    http[c.CONFIG_URL]["rounds"][RID]["ea_pk"] = "AAAA"
    res = c.check(c.fetch(getter(http)))
    assert res["overall"] == "MISMATCH"
    assert any("attestation" in p for p in res["rounds"][0]["problems"])


def test_fewer_than_three_servers_is_not_a_pass():
    res = c.check(c.fetch(getter(HTTP, fail=("zvote.zfnd.org",))))
    assert res["overall"] == "TOO_FEW" and res["rounds"][0]["unreachable"] == ["ZF"]


def test_guide_without_the_endpoint_is_reported():
    http = copy.deepcopy(HTTP)
    http[c.GUIDE_URL] = "a different page"
    assert c.check(c.fetch(getter(http)))["guide"] == "GUIDE_CHANGED"


def test_no_server_at_all_raises():
    with pytest.raises(RuntimeError):
        c.fetch(getter(HTTP, fail=("/rounds",)))


def test_dated_live_run_is_committed_and_still_passes(capsys):
    snap = json.loads(RUN.read_text(encoding="utf-8"))
    res = c.check(snap)
    assert res["overall"] == "PASS" and len(res["rounds"]) == 3
    assert all(r["servers_answered"] >= 3 for r in res["rounds"])
    assert c.main(["--snapshot", str(RUN)]) == 0
    text = capsys.readouterr().out
    assert text == (ROOT / "docs" / "runs" / "cvc-check-2026-12-19.txt").read_text(encoding="utf-8")
