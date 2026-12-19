"""infra/live.py: one zip1016 round on fake wallets (propose with a rule, veto, milestone spend, report),
and the quarterly report over it with the rule on one campaign only."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from core.chain_zecd import ZecdChain  # noqa: E402
from core.governance import Zip1016Rule, load_proposal, tally_all  # noqa: E402
from core.memo import parse_memo  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402
from tools import quarterly as qmod  # noqa: E402

spec = importlib.util.spec_from_file_location("live_round_mod", ROOT / "infra" / "live.py")
lm = importlib.util.module_from_spec(spec)
sys.modules["live_round_mod"] = lm
spec.loader.exec_module(lm)

ZEC = 100_000_000


def make(tmp_path, world):
    fund = tmp_path / "fund.json"
    shutil.copy(ROOT / "infra" / "fund.json", fund)
    doc = json.loads(fund.read_text(encoding="utf-8"))
    slug = doc["drafts"][1]["campaign_slug"]
    doc["drafts"] = [
        dict(doc["drafts"][1], id=2, amount_zat=1_200_000, milestones=[
            {"title_kk": "a", "title_ru": "a", "title_en": "a", "amount_zat": 600_000, "due_height": 99_000_000},
            {"title_kk": "b", "title_ru": "b", "title_en": "b", "amount_zat": 600_000}]),
        dict(doc["drafts"][1], id=3, amount_zat=800_000),
    ]
    fund.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = []
    lv = lm.Live(wallets(world), lm.NETS["testnet"], fund_file=fund, state_file=tmp_path / "secrets" / "s.json",
                 record_file=tmp_path / "R.md", api=None, mine=world.mine, out=out.append, sleep=lambda s: None,
                 poll=0, timeout=3)
    return lv, out, slug


def run(lv, *argv):
    return lm.main(list(argv), live=lv)


def test_zip1016_round_veto_milestone_spend_and_report(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    lv, out, slug = make(tmp_path, world)
    assert run(lv, "donate", "--donor", "C", "--amount", "0.01", "--slug", slug) == 0
    assert run(lv, "donate", "--donor", "D", "--amount", "0.004", "--slug", slug) == 0
    world.mine(10)
    tip = world.height
    dl, rv = tip + 20, tip + 5
    assert run(lv, "propose", "--draft", "2", "--deadline-height", str(dl), "--review-until", str(tip)) == 2
    assert run(lv, "propose", "--draft", "2", "--deadline-height", str(dl), "--review-until", str(rv)) == 2
    for d in ("2", "3"):
        assert run(lv, "propose", "--draft", d, "--deadline-height", str(dl), "--review-until", str(rv),
                   "--quorum-zat", "500000") == 0
    st = json.loads((tmp_path / "secrets" / "s.json").read_text(encoding="utf-8"))
    assert [s["rule"] for s in st["steps"] if s["step"] == "anchor"] == [
        {"name": "zip1016", "quorum_zat": 500000, "review_until": rv, "abstain": True}] * 2
    assert run(lv, "vote", "--donor", "D", "--proposal", "2", "--choice", "yes") == 0  # inside the review window
    world.mine(rv - world.height + 1)
    assert run(lv, "vote", "--donor", "C", "--proposal", "2", "--choice", "yes") == 0
    assert run(lv, "vote", "--donor", "D", "--proposal", "2", "--choice", "no") == 0
    assert run(lv, "vote", "--donor", "C", "--proposal", "3", "--choice", "yes") == 0
    assert run(lv, "veto", "--proposal", "3", "--reason", "duplicate of a donated whiteboard") == 0
    assert run(lv, "veto", "--proposal", "3", "--reason", "again") == 2  # the first veto counts
    world.mine(dl + 10 - world.height)
    rule = f"500000:{rv}"
    out.clear()
    assert run(lv, "spend", "--proposal", "3", "--receipt", "x", "--amount-zat", "100000", "--zip1016", rule) == 2
    assert any("status is vetoed" in x for x in out), out
    assert run(lv, "spend", "--proposal", "2", "--receipt", "x", "--milestone", "3", "--amount-zat", "1000",
               "--zip1016", rule) == 2
    assert run(lv, "spend", "--proposal", "2", "--receipt", "x", "--milestone", "1", "--amount-zat", "700000",
               "--zip1016", rule) == 2  # over the milestone
    assert run(lv, "spend", "--proposal", "2", "--receipt", "invoice 7, 2 books", "--milestone", "1",
               "--amount-zat", "500000", "--zip1016", rule) == 0
    assert run(lv, "report", "--proposal", "2", "--milestone", "5", "--report", "r") == 2
    assert run(lv, "report", "--proposal", "2", "--milestone", "1", "--report", "2 books delivered") == 0
    assert run(lv, "report", "--proposal", "2", "--milestone", "1", "--report", "again") == 2

    st = json.loads((tmp_path / "secrets" / "s.json").read_text(encoding="utf-8"))
    kinds = [parse_memo(s["memo"]).kind for s in st["steps"]]
    assert kinds == ["donation", "donation", "anchor", "anchor", "vote", "vote", "vote", "vote", "veto", "spend",
                     "report"]
    led = ZecdChain(wallets(world)["watch"]).list_transactions()
    props = [load_proposal(p) for p in json.loads(lv.fund_file.read_text(encoding="utf-8"))["proposals"]]
    rules = {slug: Zip1016Rule(quorum_zat=500_000, review_until=rv)}
    r = tally_all(props, led, world.height, rules=rules)
    assert r[2].status == "approved" and r[2].yes_zat == 1_000_000 and r[2].no_zat == 400_000
    assert 500_000 <= r[2].spent_zat <= 600_000 and not r[2].milestones[0].get("overdue") and r[2].milestones[0]["report"]
    assert "voted_before_review_end" in r[2].flags
    assert r[3].status == "vetoed" and r[3].veto

    q = qmod.quarterly(led, lv.slugs(), props, world.height, 0, world.height, rules)
    assert q["ok"], [c for c in q["checks"] if not c[1]]
    assert {d["proposal"]: d["status"] for d in q["decisions"]} == {2: "approved", 3: "vetoed"}
    assert [m["milestone"] for m in q["milestones"]] == [1]


def test_quarterly_rule_on_one_campaign(tmp_path):
    a = qmod.argparse.Namespace(from_export=None, mock=True, fund=None, zip1016="1000:5:baspana-almaty")
    *_, rules, _src = qmod._source(a)
    assert list(rules) == ["baspana-almaty"] and rules["baspana-almaty"].review_until == 5
    a.zip1016 = "1000:5"
    *_, rules, _src = qmod._source(a)
    assert len(rules) > 1
