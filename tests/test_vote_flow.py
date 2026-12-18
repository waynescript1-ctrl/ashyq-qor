"""The donor path end to end on the demo chain, the way the page walks it (docs/UX_BACKLOG.md, item 1).

The browser makes the vote key seed and sends only the donor code; the (mock) wallet pays; the
donation confirms; the page asks for the next key level and reveals only that key; the vote is
paid; the tally counts it with the donation as its weight; a second vote of the same code needs
the next level, and the last valid vote counts. No step sends the seed to the server.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import votekey  # noqa: E402

GIFT = 50_000_000  # 0.5 ZEC


def settle(client, rounds=3):
    """Let the mock wallet pay what was asked and mine it: a few sync rounds of the demo backend."""
    for _ in range(rounds):
        client.app.state.backend.sync()


def open_proposal(client):
    props = client.get("/api/proposals").json()
    return next(p for p in props if p["status"] == "open")


def test_donate_confirm_vote_and_be_counted():
    app = create_app(Settings(db_path=":memory:", mock_autopay=0, rate_limit=False), run_sync_loop=False)
    with TestClient(app) as client:
        settle(client)
        p = open_proposal(client)
        pid, slug = p["proposal"]["id"], p["proposal"]["campaign_slug"]
        yes_before = p["yes_zat"]

        # 1. donate: the seed stays here, the server sees the code only
        seed = votekey.generate_seed()
        code = votekey.donor_code_for_seed(seed)
        req = client.post(f"/api/campaigns/{slug}/request", json={"amount_zat": GIFT, "donor_code": code})
        assert req.status_code == 200 and req.json()["donor_code"] == code
        assert seed not in req.text
        settle(client)
        found = client.post("/api/lookup", json={"donor_code": code}).json()
        assert found["amount_zat"] == GIFT and found["confirmations"] > 0

        # 2. vote: next level from the app, the key for that level made here
        info = client.post("/api/voting", json={"donor_code": code}).json()
        assert info["next_level"] == 0 and info["weights"][slug] == GIFT
        level = info["next_level"]
        body = {"choice": "yes", "vote_key": votekey.key_at(seed, level), "level": level}
        v = client.post(f"/api/proposals/{pid}/vote", json=body)
        assert v.status_code == 200, v.text
        assert v.json()["weight_zat"] == GIFT and seed not in v.text
        settle(client)

        t = client.get(f"/api/proposals/{pid}").json()
        mine = [x for x in t["votes"] if x["donor_code"] == code]
        assert [(x["choice"], x["status"], x["weight_zat"]) for x in mine] == [("yes", "counted", GIFT)]
        assert t["yes_zat"] == yes_before + GIFT

        # 3. change of mind: the same level again is stale, the next level replaces the vote
        again = client.post(f"/api/proposals/{pid}/vote", json={**body, "choice": "no"})
        assert again.status_code == 409 and again.json()["detail"] == "stale_level"
        nxt = client.post("/api/voting", json={"donor_code": code}).json()["next_level"]
        assert nxt == level + 1
        v2 = client.post(f"/api/proposals/{pid}/vote",
                         json={"choice": "no", "vote_key": votekey.key_at(seed, nxt), "level": nxt})
        assert v2.status_code == 200, v2.text
        settle(client)
        t = client.get(f"/api/proposals/{pid}").json()
        counted = [x for x in t["votes"] if x["donor_code"] == code and x["status"] == "counted"]
        assert [(x["choice"], x["weight_zat"]) for x in counted] == [("no", GIFT)]
        assert t["yes_zat"] == yes_before


def test_a_key_from_another_seed_carries_no_weight():
    """The vote request names no donor code: the key decides it. A key from any other seed maps to a code
    that gave nothing, so knowing someone's public code does not let you vote with their weight."""
    app = create_app(Settings(db_path=":memory:", mock_autopay=0, rate_limit=False), run_sync_loop=False)
    with TestClient(app) as client:
        settle(client)
        p = open_proposal(client)
        pid, slug = p["proposal"]["id"], p["proposal"]["campaign_slug"]
        seed = votekey.generate_seed()
        code = votekey.donor_code_for_seed(seed)
        client.post(f"/api/campaigns/{slug}/request", json={"amount_zat": GIFT, "donor_code": code})
        settle(client)
        forged = client.post(f"/api/proposals/{pid}/vote",
                             json={"choice": "no", "vote_key": votekey.key_at(votekey.generate_seed(), 0), "level": 0})
        assert forged.status_code == 422 and forged.json()["detail"] == "no_weight"
