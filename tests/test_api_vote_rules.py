"""The app applies a campaign's optional vote rules (core.governance.VoteRule) the way the library does.

for / against / abstain (abstain only where the rule counts it), conflicted codes flagged or excluded, and
one-level revocable delegation through DELEG memos: the API builds the links, sync files DELEG rows as
"deleg", the tallies and the audit use the same ``tally_all`` with the same rules. A campaign without a rule
answers exactly as before.
"""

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
from core import votekey  # noqa: E402
from core.governance import VoteRule, tally_all  # noqa: E402
from core.memo import parse_memo  # noqa: E402
from core.models import LedgerTx  # noqa: E402
from core.sync import classify_tx  # noqa: E402

GIFT_A, GIFT_B = 30_000_000, 20_000_000
SEED_A, SEED_B, SEED_C = "0123456789ABCDEF", "1123456789ABCDEF", "2123456789ABCDEF"
CODE_A, CODE_B, CODE_C = (votekey.donor_code_for_seed(s) for s in (SEED_A, SEED_B, SEED_C))


def settle(c, rounds=3):
    for _ in range(rounds):
        c.app.state.backend.sync()


def app():
    return TestClient(create_app(Settings(db_path=":memory:", mock_autopay=0, rate_limit=False), run_sync_loop=False))


def open_prop(c):
    return next(p for p in c.get("/api/proposals").json() if p["status"] == "open")


def donate(c, slug, seed, amount):
    code = votekey.donor_code_for_seed(seed)
    assert c.post(f"/api/campaigns/{slug}/request", json={"amount_zat": amount, "donor_code": code}).status_code == 200
    settle(c)
    return code


def key_body(c, seed, **extra):
    code = votekey.donor_code_for_seed(seed)
    lvl = c.post("/api/voting", json={"donor_code": code}).json()["next_level"]
    return {"vote_key": votekey.key_at(seed, lvl), "level": lvl, **extra}


# --- default: nothing changes ------------------------------------------------------------------


def test_without_a_rule_the_answers_keep_their_keys_and_abstain_and_delegation_are_refused():
    with app() as c:
        settle(c)
        p = open_prop(c)
        slug, pid = p["proposal"]["campaign_slug"], p["proposal"]["id"]
        assert not {"vote_rule", "abstain_zat", "conflicts", "delegation"} & set(p)
        assert "vote_rule" not in c.get(f"/api/campaigns/{slug}").json()
        donate(c, slug, SEED_A, GIFT_A)
        r = c.post(f"/api/proposals/{pid}/vote", json=key_body(c, SEED_A, choice="abstain"))
        assert (r.status_code, r.json()["detail"]) == (409, "abstain_off")
        r = c.post(f"/api/campaigns/{slug}/delegate", json=key_body(c, SEED_A, delegate_code=CODE_B))
        assert (r.status_code, r.json()["detail"]) == (409, "delegation_off")
        # "for" / "against" are words of the memo readers, not of this API: the page sends yes / no
        assert c.post(f"/api/proposals/{pid}/vote", json=key_body(c, SEED_A, choice="for")).status_code == 422


# --- with the rule ------------------------------------------------------------------------------


def test_abstain_conflict_and_delegation_through_the_api_match_the_library_and_the_audit():
    with app() as c:
        settle(c)
        be = c.app.state.backend
        p = open_prop(c)
        slug, pid = p["proposal"]["campaign_slug"], p["proposal"]["id"]
        rule = VoteRule(abstain=True, exclude_conflicted=True, delegation=True)
        be.set_rules({slug: rule}, {pid: {"conflicted_codes": [CODE_C]}})
        for seed, gift in ((SEED_A, GIFT_A), (SEED_B, GIFT_B), (SEED_C, GIFT_A)):
            donate(c, slug, seed, gift)
        assert c.get(f"/api/campaigns/{slug}").json()["vote_rule"] == rule.to_dict()

        # A hands its weight to B: the link carries a DELEG memo with A's next key, never the seed
        d = c.post(f"/api/campaigns/{slug}/delegate", json=key_body(c, SEED_A, delegate_code=CODE_B))
        assert d.status_code == 200, d.text
        dj = d.json()
        assert dj["memo"].startswith(f"AQ1|{slug}|DELEG|{CODE_A}|{CODE_B}|") and SEED_A not in d.text
        assert dj["uri"].startswith("zcash:") and dj["weight_zat"] == GIFT_A
        settle(c)
        row = next(x for x in c.get(f"/api/campaigns/{slug}").json()["in"] if x["memo_raw"] == dj["memo"])
        assert (row["kind"], row["donor_code"], row["note"]) == ("deleg", CODE_A, f"DELEG to {CODE_B}")
        # a lookup of A's code still finds its donation, not the delegation
        assert c.post("/api/lookup", json={"donor_code": CODE_A}).json()["kind"] == "donation"

        # B abstains (A's weight goes with it), C is conflicted and excluded
        v = c.post(f"/api/proposals/{pid}/vote", json=key_body(c, SEED_B, choice="abstain"))
        assert v.status_code == 200, v.text
        assert v.json()["choice"] == "abstain" and f"|P{pid}|{CODE_B}|abstain|" in v.json()["memo"]
        assert parse_memo(v.json()["memo"]).choice == "abstain"
        assert c.post(f"/api/proposals/{pid}/vote", json=key_body(c, SEED_C, choice="yes")).status_code == 200
        settle(c)
        t = c.get(f"/api/proposals/{pid}").json()
        mine = tally_all(be._proposals(), be.store.list_ledger(), be.store.get_tip(), vote_rules={slug: rule})[pid]
        assert t == mine.to_dict()  # the API's answer is the library's, byte for byte
        assert (t["abstain_zat"], t["abstain_voters"], t["yes_zat"] - p["yes_zat"]) == (GIFT_A + GIFT_B, 1, 0)
        assert t["conflicts"]["excluded"] is True and t["conflicts"]["yes_zat"] == GIFT_A
        assert [(e["from"], e["to"], e["status"]) for e in t["delegation"]["entries"]] == [(CODE_A, CODE_B, "used")]
        by_code = {v["donor_code"]: v for v in t["votes"]}
        assert by_code[CODE_C]["status"] == "conflict" and by_code[CODE_B]["delegated_zat"] == GIFT_A

        # the audit uses the same rules: every invariant holds, and the app's numbers match it
        a = be._audit()
        # declaring conflicted codes after the anchor changes the pinned text: the audit says so, rightly
        assert [x[0] for x in a.checks if not x[1]] == [f"P{pid} text pinned on chain"]
        assert any(n == f"P{pid} tally = sum of counted votes" and "abstain" in d for n, _, d in a.checks)
        sums = {s: c.get(f"/api/campaigns/{s}").json() for s in a.slugs}
        extra = A.compare_with_api(a, sums, c.get("/api/proposals").json())
        assert [x for x in extra if not x[1]] == [] and any(n == f"P{pid}: abstain" for n, _, _ in extra)

        # revoke: a "none" memo with the next level
        r = c.post(f"/api/campaigns/{slug}/delegate", json=key_body(c, SEED_A, delegate_code=None))
        assert r.status_code == 200 and f"|DELEG|{CODE_A}|none|" in r.json()["memo"]


def test_delegate_link_refusals_never_echo_the_input():
    with app() as c:
        settle(c)
        be = c.app.state.backend
        slug = open_prop(c)["proposal"]["campaign_slug"]
        be.set_rules({slug: VoteRule(delegation=True)})
        donate(c, slug, SEED_A, GIFT_A)
        hostile = '<img src=x onerror=alert(1)>'
        cases = [
            ({"delegate_code": "<script>", **key_body(c, SEED_A)}, 422, "bad_delegate"),
            ({"delegate_code": CODE_A, **key_body(c, SEED_A)}, 422, "self_delegation"),
            ({"delegate_code": CODE_B, "vote_key": "ZZZZ", "level": 0}, 422, "bad_key"),
            ({"delegate_code": CODE_B, **key_body(c, SEED_C)}, 422, "no_weight"),  # never donated
            ({"delegate_code": hostile[:12], **key_body(c, SEED_A)}, 422, "bad_delegate"),
        ]
        for body, status, detail in cases:
            r = c.post(f"/api/campaigns/{slug}/delegate", json=body)
            assert (r.status_code, r.json()["detail"]) == (status, detail)
            assert "<" not in r.text
        r = c.post(f"/api/campaigns/{slug}/delegate", json={"delegate_code": hostile, "vote_key": "x", "level": 0})
        assert r.status_code == 422 and hostile not in r.text  # too long: a validation error without the value
        assert c.post("/api/campaigns/nope/delegate", json=key_body(c, SEED_A, delegate_code=CODE_B)).status_code == 404
        assert c.post(f"/api/campaigns/{slug}/delegate", json={**key_body(c, SEED_A, delegate_code=CODE_B),
                                                                "extra": 1}).status_code == 422
        # a key already revealed on chain cannot be shown again
        ok = c.post(f"/api/campaigns/{slug}/delegate", json=key_body(c, SEED_A, delegate_code=CODE_B)).json()
        settle(c)
        again = c.post(f"/api/campaigns/{slug}/delegate", json={"delegate_code": CODE_B,
                                                                 "vote_key": votekey.key_at(SEED_A, ok["level"]),
                                                                 "level": ok["level"]})
        assert (again.status_code, again.json()["detail"]) == (409, "stale_level")


def test_public_demo_without_sandbox_refuses_the_delegate_route():
    a = create_app(Settings(db_path=":memory:", public_demo=True, sandbox=False), run_sync_loop=False)
    with TestClient(a) as c:
        r = c.post("/api/campaigns/x/delegate", json={})
        assert (r.status_code, r.json()["detail"]) == (403, "demo_read_only")


# --- the fund file and the audit CLI --------------------------------------------------------------


def test_vote_rule_from_dict_takes_known_switches_only():
    assert A.vote_rule_from_dict(None) is None
    assert A.vote_rule_from_dict({}) is None  # every switch off: the default rules
    assert A.vote_rule_from_dict({"abstain": True, "delegation": True}) == VoteRule(abstain=True, delegation=True)
    for bad in ([], {"abstain": 1}, {"vote": True}, {"weight_cap_zat": -1}, {"weight_cap_zat": True},
                {"abstain_in_quorum": True}, {"__class__": True}):
        with pytest.raises(ValueError):
            A.vote_rule_from_dict(bad)


def test_fund_file_rules_and_conflicted_codes_reach_the_tally(tmp_path):
    with app() as c:
        settle(c)
        be = c.app.state.backend
        p = open_prop(c)["proposal"]
        camp = be.store.get_campaign(p["campaign_slug"]).to_dict()
        fund = {"campaigns": [{**camp, "vote_rule": {"abstain": True, "exclude_conflicted": True}}],
                "proposals": [{**{k: v for k, v in p.items() if k != "digest"}, "conflicted_codes": [CODE_C]}]}
        f = tmp_path / "fund.json"
        f.write_text(json.dumps(fund), encoding="utf-8")
        be.load_fund_file(f)
        assert be.vote_rules == {camp["slug"]: VoteRule(abstain=True, exclude_conflicted=True)}
        t = c.get(f"/api/proposals/{p['id']}").json()
        assert t["vote_rule"]["exclude_conflicted"] is True and t["conflicts"]["conflicted_codes"] == 1
        assert t["proposal"]["conflicted_codes"] == [CODE_C]  # pinned in the digest like the rest of the text
        assert A.load_vote_rules(f) == be.vote_rules
        fund["campaigns"][0]["vote_rule"] = {"abstain": "yes"}
        f.write_text(json.dumps(fund), encoding="utf-8")
        with pytest.raises(ValueError):
            be.load_fund_file(f)


def test_export_carries_the_rules_and_verify_applies_them(tmp_path, capsys):
    with app() as c:
        settle(c)
        be = c.app.state.backend
        p = open_prop(c)
        slug, pid = p["proposal"]["campaign_slug"], p["proposal"]["id"]
        rule = VoteRule(abstain=True, delegation=True)
        be.set_rules({slug: rule})
        donate(c, slug, SEED_A, GIFT_A)
        donate(c, slug, SEED_B, GIFT_B)
        c.post(f"/api/campaigns/{slug}/delegate", json=key_body(c, SEED_A, delegate_code=CODE_B))
        settle(c)
        c.post(f"/api/proposals/{pid}/vote", json=key_body(c, SEED_B, choice="abstain"))
        settle(c)
        slugs = [x.slug for x in be.store.list_campaigns()]
        doc = A.export_doc(be.chain.list_transactions(), be.store.get_tip(), slugs, be._proposals(), "demo",
                           vote_rules=be.vote_rules)
        assert doc["vote_rules"] == {slug: rule.to_dict()}
        assert "vote_rules" not in A.export_doc([], 1, slugs, [], "demo")  # none: the old bytes
    out = tmp_path / "x.json"
    out.write_bytes(A.canonical_json(doc))
    assert A.main(["verify", "--from-export", str(out)]) == 0
    text = capsys.readouterr().out
    assert f"P{pid} tally = sum of counted votes: yes" in text and "abstain 50000000 zat" in text


def test_sync_files_deleg_rows_and_a_deleg_going_out_is_not_one():
    key = votekey.key_at(SEED_A, 0)
    memo = f"AQ1|demo|DELEG|{CODE_A}|none|0.{key}"

    def row(direction):
        return LedgerTx(txid="a" * 64, campaign_slug=None, direction=direction, amount_zat=10_000, memo_raw=memo,
                        donor_code=None, note="", block_height=5, confirmations=1, seen_at="")

    r = classify_tx(row("in"), {"demo"})
    assert (r.kind, r.campaign_slug, r.donor_code, r.note) == ("deleg", "demo", CODE_A, "DELEG revoked")
    o = classify_tx(row("out"), {"demo"})
    assert o.kind == "spend" and "does not match direction" in o.note
    u = classify_tx(row("in"), {"other"})
    assert (u.kind, u.campaign_slug) == ("other", None) and u.note.startswith("unknown campaign 'demo'")
