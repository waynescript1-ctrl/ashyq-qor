"""infra/live.py against a fake zecd RPC (tests/fake_zecd.py), with and without the real API."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core.chain_zecd import ZecdChain  # noqa: E402
from core.governance import proposal_digest, load_proposal  # noqa: E402
from core.memo import parse_memo  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402

spec = importlib.util.spec_from_file_location("live", ROOT / "infra" / "live.py")
live_mod = importlib.util.module_from_spec(spec)
sys.modules["live"] = live_mod
spec.loader.exec_module(live_mod)

ZEC = 100_000_000


class ApiViaTestClient:
    """live.Api over FastAPI's TestClient; the app syncs before every request."""

    def __init__(self, client, tamper=None):
        self.c = client
        self.tamper = tamper

    def _sync(self):
        self.c.app.state.backend.sync()

    def get(self, path):
        self._sync()
        r = self.c.get(path)
        doc = r.json()
        if self.tamper:
            doc = self.tamper(path, doc)
        return r.status_code, doc

    def post(self, path, body):
        self._sync()
        r = self.c.post(path, json=body)
        return r.status_code, r.json()


@pytest.fixture
def world():
    w = World()
    return w


def make_live(tmp_path, world, api=None):
    fund = tmp_path / "fund.json"
    if not fund.exists():
        shutil.copy(ROOT / "infra" / "fund.json", fund)
    lines = []
    lv = live_mod.Live(wallets(world), live_mod.NETS["testnet"], fund_file=fund,
                       state_file=tmp_path / "secrets" / "live.json", record_file=tmp_path / "LIVE_RUN.md",
                       api=api, mine=world.mine, out=lines.append, sleep=lambda s: None, poll=0, timeout=3)
    return lv, lines


def run(lv, *argv):
    return live_mod.main(list(argv), live=lv)


@pytest.fixture
def app_client(tmp_path, world):
    shutil.copy(ROOT / "infra" / "fund.json", tmp_path / "fund.json")
    s = Settings(chain="zecd", db_path=":memory:", fund_file=str(tmp_path / "fund.json"), network="test",
                 rate_limit=False)
    with TestClient(create_app(s, run_sync_loop=False, chain=ZecdChain(wallets(world)["watch"]))) as c:
        yield c


def test_fund_json_ships_drafts_not_fixed_deadlines():
    doc = json.loads((ROOT / "infra" / "fund.json").read_text(encoding="utf-8"))
    assert doc["proposals"] == []
    assert all("deadline_height" not in d for d in doc["drafts"])


def test_full_scenario_through_the_api(tmp_path, world, app_client):
    world.credit("donor", 1 * ZEC)
    lv, out = make_live(tmp_path, world, ApiViaTestClient(app_client))
    assert run(lv, "status") == 0
    assert any("block time 24.0 s" in x and "300 blocks" in x for x in out)

    assert run(lv, "donate", "--donor", "A", "--amount", "0.25", "--note", "hello") == 0
    assert run(lv, "donate", "--donor", "B", "--amount", "0.05") == 0
    assert run(lv, "donate", "--donor", "A", "--amount", "0.1") == 2  # label reused
    world.mine(10)  # coins become spendable for the anchor fee

    tip = world.height
    assert run(lv, "propose", "--draft", "1") == 0  # 2 h at the measured 24 s/block
    doc = json.loads((tmp_path / "fund.json").read_text(encoding="utf-8"))
    [p] = doc["proposals"]
    assert p["deadline_height"] == tip + 300
    assert run(lv, "propose", "--draft", "1", "--replace") == 2  # anchored: cannot change any more
    app_client.app.state.backend.sync()
    t = app_client.get("/api/proposals/1").json()  # the app reloaded the rewritten fund file
    assert t["status"] == "open" and t["anchor"]["matches"] is True
    assert t["proposal"]["digest"] == proposal_digest(load_proposal(p))

    assert run(lv, "vote", "--donor", "A", "--proposal", "1", "--choice", "yes") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "1", "--choice", "no") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "1", "--choice", "yes") == 0  # changes her mind
    out.clear()
    assert run(lv, "spend", "--proposal", "1", "--receipt", "invoice 12") == 2
    assert any("status is open" in x for x in out)

    world.mine(p["deadline_height"] - world.height + 11)
    assert run(lv, "spend", "--proposal", "1", "--receipt", "invoice 12, 120 kg") == 0
    app_client.app.state.backend.sync()
    t = app_client.get("/api/proposals/1").json()
    assert t["status"] == "approved" and t["yes_zat"] == 30_000_000 and t["no_zat"] == 0
    assert t["flags"] == [] and t["spent_zat"] == 19_950_000 + 10_000
    assert sorted(v["status"] for v in t["votes"]) == ["counted", "counted", "replaced"]

    out.clear()
    assert run(lv, "audit") == 0, out
    assert out[-1] == "AUDIT PASS"

    assert run(lv, "record", "--note", "test run") == 0
    rec = (tmp_path / "LIVE_RUN.md").read_text(encoding="utf-8")
    st = json.loads((tmp_path / "secrets" / "live.json").read_text(encoding="utf-8"))
    assert [s["step"] for s in st["steps"]] == ["donation", "donation", "anchor", "vote", "vote", "vote", "spend"]
    for s in st["steps"]:
        assert f"https://testnet.cipherscan.app/tx/{s['txid']}" in rec
        assert parse_memo(s["memo"]).kind in ("donation", "anchor", "vote", "spend")
    for d in st["donors"].values():  # seeds stay in the state file
        assert d["seed"] not in rec
    assert "**approved**" in rec
    assert run(lv, "record") == 0 and out[-1] == "nothing new to record"


def test_audit_fails_when_the_app_reports_other_numbers(tmp_path, world, app_client):
    world.credit("donor", ZEC)
    lv, out = make_live(tmp_path, world, ApiViaTestClient(app_client))
    assert run(lv, "donate", "--donor", "A", "--amount", "0.2") == 0
    assert run(lv, "audit") == 0

    def tamper(path, doc):
        if path == "/api/campaigns":
            doc[0]["raised_zat"] += 1
        return doc

    lv.api = ApiViaTestClient(app_client, tamper)
    out.clear()
    assert run(lv, "audit") == 1
    assert out[-1] == "AUDIT FAIL" and any(x.startswith("  FAIL") and "raised/spent/balance" in x for x in out), out


def test_local_mode_and_spend_refusals(tmp_path, world):
    world.credit("donor", ZEC)
    lv, out = make_live(tmp_path, world, api=None)
    assert run(lv, "spend", "--proposal", "1", "--receipt", "x") == 1  # not published yet
    assert run(lv, "donate", "--donor", "A", "--amount", "0.3", "--slug", "baspana-almaty") == 0
    world.mine(10)
    assert run(lv, "propose", "--draft", "1", "--blocks", "20", "--dry-run") == 0
    assert json.loads((tmp_path / "fund.json").read_text(encoding="utf-8"))["proposals"] == []
    assert run(lv, "propose", "--draft", "1", "--blocks", "20") == 0
    assert run(lv, "propose", "--draft", "2", "--blocks", "20") == 0
    assert run(lv, "vote", "--donor", "A", "--proposal", "1", "--choice", "no") == 0
    assert run(lv, "vote", "--donor", "A", "--proposal", "2", "--choice", "yes") == 2  # no weight there
    world.mine(25)
    out.clear()
    assert run(lv, "spend", "--proposal", "1", "--receipt", "x") == 2
    assert any("status is rejected" in x for x in out)
    assert run(lv, "spend", "--proposal", "2", "--receipt", "x") == 2  # no_votes
    assert run(lv, "spend", "--proposal", "2", "--receipt", "books", "--force") == 0
    led = ZecdChain(wallets(world)["watch"]).list_transactions()
    from core.governance import tally_all
    props = [load_proposal(p) for p in json.loads((tmp_path / "fund.json").read_text(encoding="utf-8"))["proposals"]]
    r = tally_all(props, led, world.height)
    assert r[1].status == "rejected" and r[2].status == "no_votes"
    assert "not_approved" in r[2].flags  # the forced spend is visible to everyone
    assert run(lv, "audit") == 1  # needs the app


def test_spend_respects_amount_and_quorum(tmp_path, world):
    world.credit("donor", ZEC)
    lv, out = make_live(tmp_path, world, api=None)
    doc = json.loads((tmp_path / "fund.json").read_text(encoding="utf-8"))
    doc["drafts"][0]["quorum_bps"] = 9000
    (tmp_path / "fund.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    assert run(lv, "donate", "--donor", "A", "--amount", "0.3") == 0
    assert run(lv, "donate", "--donor", "B", "--amount", "0.1") == 0
    world.mine(10)
    assert run(lv, "propose", "--draft", "1", "--blocks", "15") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "1", "--choice", "yes") == 0
    world.mine(20)
    out.clear()
    assert run(lv, "spend", "--proposal", "1", "--receipt", "x") == 2  # 0.1 of 0.4 voted < 90 %
    assert any("no_quorum" in x for x in out)


def test_spend_refused_until_the_result_is_final(tmp_path, world):
    """The first testnet run spent 3 blocks after the deadline, before finality: refuse that now."""
    world.credit("donor", ZEC)
    lv, out = make_live(tmp_path, world, api=None)
    assert run(lv, "donate", "--donor", "A", "--amount", "0.3") == 0
    world.mine(10)
    assert run(lv, "propose", "--draft", "1", "--blocks", "15") == 0
    assert run(lv, "vote", "--donor", "A", "--proposal", "1", "--choice", "yes") == 0
    p = json.loads((tmp_path / "fund.json").read_text(encoding="utf-8"))["proposals"][0]
    final_at = p["deadline_height"] + 10
    world.mine(p["deadline_height"] - world.height + 3)  # approved, 3 blocks past the deadline
    out.clear()
    assert run(lv, "spend", "--proposal", "1", "--receipt", "x") == 2
    assert any("not final" in x and str(final_at) in x for x in out), out
    world.mine(final_at - world.height - 1)  # one block short
    assert run(lv, "spend", "--proposal", "1", "--receipt", "x") == 2
    world.mine(1)  # tip = deadline + 10: the next block is past the finality window
    out.clear()
    assert run(lv, "spend", "--proposal", "1", "--receipt", "invoice 12") == 0, out
    led = ZecdChain(wallets(world)["watch"]).list_transactions()
    from core.governance import tally_all
    r = tally_all([load_proposal(p)], led, world.height)[1]
    assert r.status == "approved" and r.flags == [] and r.spent_zat > 0, (r.flags, r.spends)


def test_status_without_headers_and_unreachable_wallet(tmp_path, world):
    lv, out = make_live(tmp_path, world)
    world.height = 10  # too short for any window
    del lv.rpcs["donor"]
    lv.rpcs["donor"] = None
    assert run(lv, "status") == 0
    assert any("not measurable" in x for x in out)
    assert any(x.startswith("donor  unreachable") for x in out)
    assert run(lv, "propose", "--draft", "1") == 1  # cannot pick a deadline without a block time


def test_mine_is_regtest_only(tmp_path, world):
    lv, out = make_live(tmp_path, world)
    lv.mine = None
    assert run(lv, "mine", "3") == 2
