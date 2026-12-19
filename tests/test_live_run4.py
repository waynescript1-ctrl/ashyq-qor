"""infra/live.py: the run-4 commands on fake wallets: sealed donor votes under the campaign rule secret_ballot.
Donors commit (vcommit) before the deadline and open it (vreveal) in the reveal window; a plain vote and a reveal
that opens nothing reach the chain only with --force, and the audit (core.audit) lists them, counts neither and
passes."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from core import audit as core_audit  # noqa: E402
from core.audit import ballot_rules_of  # noqa: E402
from core.ballot import commitment  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402

spec = importlib.util.spec_from_file_location("live_run4_mod", ROOT / "infra" / "live.py")
lm = importlib.util.module_from_spec(spec)
sys.modules["live_run4_mod"] = lm
spec.loader.exec_module(lm)

ZEC = 100_000_000
SLUG = "oqu-zaly-r4"


def make(tmp_path, world, reveal_blocks=12):
    fund = tmp_path / "fund.json"
    shutil.copy(ROOT / "infra" / "fund2.json", fund)
    doc = json.loads(fund.read_text(encoding="utf-8"))
    doc["campaigns"].append({"slug": SLUG, "title_kk": "k", "title_ru": "r", "title_en": "e", "address": "auto",
                             "goal_zat": 1_000_000, "secret_ballot": {"reveal_blocks": reveal_blocks}})
    doc["drafts"].append({"id": 5, "campaign_slug": SLUG, "title_kk": "t", "title_ru": "t", "title_en": "t",
                          "amount_zat": 200_000, "recipient": "r"})
    fund.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out: list[str] = []
    lv = lm.Live(wallets(world), lm.NETS["testnet"], fund_file=fund, state_file=tmp_path / "secrets" / "s.json",
                 record_file=tmp_path / "R.md", api=None, mine=world.mine, out=out.append, sleep=lambda s: None,
                 poll=0, timeout=3)
    return lv, out, fund


def run(lv, *argv):
    return lm.main(list(argv), live=lv)


def state(lv):
    return json.loads(lv.state_file.read_text(encoding="utf-8"))


def test_run4_sealed_votes_hostile_cases_payout_and_audit(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out, fund = make(tmp_path, world)
    for d, amt in (("A", "0.003"), ("B", "0.002"), ("C", "0.001")):
        assert run(lv, "donate", "--donor", d, "--amount", amt, "--slug", SLUG) == 0
    world.mine(10)
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "yes") == 1  # not published
    assert run(lv, "propose", "--draft", "5", "--blocks", "20") == 0
    p = lv.proposal(5)
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "yes") == 0
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "no") == 2  # once, unless --replace
    assert run(lv, "vcommit", "--donor", "B", "--proposal", "5", "--choice", "no") == 0
    # the salt is in the state file only; the memo carries the hash and a key, never the choice
    ballots = state(lv)["ballots"]
    memos = [s["memo"] for s in state(lv)["steps"] if s["step"] == "vcommit"]
    assert len(memos) == 2 and all("|yes|" not in m and "|no|" not in m for m in memos)
    for key, c in ballots.items():
        code = key.split(":")[1]
        assert commitment(SLUG, 5, code, c["choice"], c["salt"]) == c["digest"]
        assert c["salt"] not in "".join(memos)
    # a plain vote is refused under the rule, sent only with --force (the hostile case: it shows its choice)
    out.clear()
    assert run(lv, "vote", "--donor", "C", "--proposal", "5", "--choice", "yes") == 2
    assert any("secret_ballot" in x for x in out)
    assert run(lv, "vote", "--donor", "C", "--proposal", "5", "--choice", "yes", "--force") == 0
    # before the deadline nobody can reveal
    assert run(lv, "vreveal", "--donor", "A", "--proposal", "5") == 2
    world.mine(p.deadline_height - world.height)
    assert run(lv, "vcommit", "--donor", "C", "--proposal", "5", "--choice", "yes") == 2  # late
    # a reveal of B's code that opens nothing (flipped choice, a guessed salt): refused, then forced
    assert run(lv, "vreveal", "--donor", "B", "--proposal", "5", "--choice", "yes", "--salt", "new") == 2
    assert run(lv, "vreveal", "--donor", "B", "--proposal", "5", "--choice", "yes", "--salt", "new", "--force") == 0
    assert run(lv, "vreveal", "--donor", "C", "--proposal", "5") == 2  # C never committed
    assert run(lv, "vreveal", "--donor", "A", "--proposal", "5") == 0
    assert run(lv, "vreveal", "--donor", "B", "--proposal", "5") == 0
    # the result waits for the reveal window, then for finality
    out.clear()
    assert run(lv, "spend", "--proposal", "5", "--receipt", "invoice 41", "--amount-zat", "150000") == 2
    assert any("until the vote closes" in x for x in out), out
    until = p.deadline_height + 12
    world.mine(until + 10 - world.height)
    assert run(lv, "vreveal", "--donor", "A", "--proposal", "5") == 2  # window closed
    assert run(lv, "spend", "--proposal", "5", "--receipt", "invoice 41", "--amount-zat", "150000") == 0
    world.mine(1)
    doc = json.loads(fund.read_text(encoding="utf-8"))
    br = ballot_rules_of(doc["campaigns"])
    res = core_audit.audit(lv.ledger(), lv.slugs(), lv.proposals(), lv.tip(), require_anchor=True, ballot_rules=br)
    lines = {name: (ok, detail) for name, ok, detail in res.checks}
    assert res.ok, [x for x in res.checks if not x[1]]
    t = res.tallies[5]
    assert t["status"] == "approved" and t["yes_zat"] == 300_000 and t["no_zat"] == 200_000
    assert {v["status"] for v in t["votes"]} == {"counted", "unsealed"}
    assert sorted(x["status"] for x in t["ballot"]["reveals"]) == ["reveal_mismatch", "revealed", "revealed"]
    hidden = lines["P5 sealed ballots: no choice public before the deadline"]
    assert hidden[0] and "2 sealed, 2 revealed" in hidden[1] and "unsealed" in hidden[1], hidden
    opens = lines["P5 counted ballots open their commitments"]
    assert opens[0] and "2 counted" in opens[1] and "reveal_mismatch 1" in opens[1], opens
    assert t["spent_zat"] == 150_000 + 10_000


def test_commit_key_levels_follow_the_chain_and_replace_binds_the_last(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out, fund = make(tmp_path, world)
    assert run(lv, "donate", "--donor", "A", "--amount", "0.003", "--slug", SLUG) == 0
    world.mine(10)
    assert run(lv, "propose", "--draft", "5", "--blocks", "15") == 0
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "no") == 0
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "yes", "--replace") == 0
    memos = [s["memo"] for s in state(lv)["steps"] if s["step"] == "vcommit"]
    assert [m.split("|")[-1].split(".")[0] for m in memos] == ["0", "1"]  # one key chain, levels go up
    assert state(lv)["ballots"]  # the last salt is the one kept
    world.mine(lv.proposal(5).deadline_height - world.height)
    assert run(lv, "vreveal", "--donor", "A", "--proposal", "5") == 0
    res = lm.tally_all(lv.proposals(), lv.ledger(), lv.tip() + 12,
                       ballot_rules=ballot_rules_of(json.loads(fund.read_text(encoding="utf-8"))["campaigns"]))[5]
    assert res.yes_zat == 300_000 and res.no_zat == 0
    assert sorted(v.status for v in res.votes) == ["counted", "replaced"]


def test_vcommit_refuses_without_the_rule_or_without_weight(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out, fund = make(tmp_path, world)
    assert run(lv, "donate", "--donor", "A", "--amount", "0.003", "--slug", "baspana-almaty") == 0
    world.mine(10)
    assert run(lv, "propose", "--draft", "5", "--blocks", "15") == 0
    out.clear()
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "yes") == 2  # gave to another campaign
    assert any("no mined donation" in x for x in out), out
    doc = json.loads(fund.read_text(encoding="utf-8"))
    doc["campaigns"][-1].pop("secret_ballot")
    fund.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out.clear()
    assert run(lv, "vcommit", "--donor", "A", "--proposal", "5", "--choice", "yes") == 2
    assert any("no secret_ballot rule" in x for x in out), out
