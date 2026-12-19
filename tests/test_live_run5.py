"""infra/live.py: the run-5 commands on fake wallets: votes the tally must not count, and a proposal whose majority
says yes but whose quorum is not met. Each hostile vote is refused by `vote` and reaches the chain only with --force
(or `replay --force`); the tally gives it the status named in docs/RULES_MAP.md, and the audit (core.audit) lists the
proposal as no_quorum and passes."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from core import audit as core_audit  # noqa: E402
from core.governance import key_levels, tally_all  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402

spec = importlib.util.spec_from_file_location("live_run5_mod", ROOT / "infra" / "live.py")
lm = importlib.util.module_from_spec(spec)
sys.modules["live_run5_mod"] = lm
spec.loader.exec_module(lm)

ZEC = 100_000_000
SLUG = "sport-zaly-r5"
OTHER = "kitaphana-r3"


def make(tmp_path, world):
    fund = tmp_path / "fund.json"
    shutil.copy(ROOT / "infra" / "fund2.json", fund)
    doc = json.loads(fund.read_text(encoding="utf-8"))
    for slug in (OTHER, SLUG):
        if not any(c["slug"] == slug for c in doc["campaigns"]):
            doc["campaigns"].append({"slug": slug, "title_kk": "k", "title_ru": "r", "title_en": "e",
                                     "address": "auto", "goal_zat": 1_000_000})
    doc["drafts"].append({"id": 6, "campaign_slug": SLUG, "title_kk": "t", "title_ru": "t", "title_en": "t",
                          "amount_zat": 300_000, "recipient": "r", "quorum_bps": 8000})
    fund.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out: list[str] = []
    lv = lm.Live(wallets(world), lm.NETS["testnet"], fund_file=fund, state_file=tmp_path / "secrets" / "s.json",
                 record_file=tmp_path / "R.md", api=None, mine=world.mine, out=out.append, sleep=lambda s: None,
                 poll=0, timeout=3)
    return lv, out


def run(lv, *argv):
    return lm.main(list(argv), live=lv)


def steps(lv, step):
    return [s for s in json.loads(lv.state_file.read_text(encoding="utf-8"))["steps"] if s["step"] == step]


def status_of(lv, txid):
    r = tally_all(lv.proposals(), lv.ledger(), lv.tip())[6]
    return next(v.status for v in r.votes if v.txid == txid)


def test_run5_hostile_votes_and_a_quorum_that_is_not_met(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out = make(tmp_path, world)
    for d, amt in (("A", "0.002"), ("B", "0.001"), ("C", "0.001")):
        assert run(lv, "donate", "--donor", d, "--amount", amt, "--slug", SLUG) == 0
    assert run(lv, "member", "--label", "X") == 0  # a code that never donates
    world.mine(10)
    assert run(lv, "propose", "--draft", "6", "--blocks", "30") == 0
    p = lv.proposal(6)
    assert p.quorum_bps == 8000

    # ordinary votes; B changes its mind in a later block: the first vote is replaced
    assert run(lv, "vote", "--donor", "A", "--proposal", "6", "--choice", "yes") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "6", "--choice", "yes") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "6", "--choice", "no") == 0
    a_vote, b_first, b_second = (s["txid"] for s in steps(lv, "vote"))
    assert status_of(lv, b_first) == "replaced" and status_of(lv, b_second) == "counted"

    # stale_key: A's vote memo copied into a new transaction
    assert run(lv, "replay", "--txid", a_vote) == 2
    assert run(lv, "replay", "--txid", a_vote, "--force") == 0
    copy = steps(lv, "replay")[0]
    assert copy["memo"] == next(t.memo_raw for t in lv.ledger() if t.txid == a_vote)
    assert status_of(lv, copy["txid"]) == "stale_key" and status_of(lv, a_vote) == "counted"

    # no_weight: X never donated
    out.clear()
    assert run(lv, "vote", "--donor", "X", "--proposal", "6", "--choice", "no") == 2
    assert any("no_weight" in x for x in out)
    assert run(lv, "vote", "--donor", "X", "--proposal", "6", "--choice", "no", "--force") == 0
    assert status_of(lv, steps(lv, "vote")[-1]["txid"]) == "no_weight"

    # bad_key: C's code with a key of X's chain
    assert run(lv, "vote", "--donor", "C", "--key-of", "X", "--proposal", "6", "--choice", "no") == 2
    assert run(lv, "vote", "--donor", "C", "--key-of", "X", "--proposal", "6", "--choice", "no", "--force") == 0
    assert status_of(lv, steps(lv, "vote")[-1]["txid"]) == "bad_key"
    code_c = lv.key_owner("C")[1]
    assert code_c not in key_levels(lv.ledger())  # a key that does not verify raises nothing

    # unknown_proposal: C votes on P99, never published; the key level is used up
    assert run(lv, "vote", "--donor", "C", "--proposal", "99", "--slug", SLUG, "--choice", "yes") == 2
    assert run(lv, "vote", "--donor", "C", "--proposal", "99", "--slug", SLUG, "--choice", "yes", "--force") == 0
    assert key_levels(lv.ledger())[code_c] == 0
    ghost = steps(lv, "vote")[-1]["txid"]
    assert all(v.txid != ghost for r in tally_all(lv.proposals(), lv.ledger(), lv.tip()).values() for v in r.votes)

    # wrong_campaign: C's vote on P6 names another campaign of the fund
    assert run(lv, "vote", "--donor", "C", "--proposal", "6", "--slug", OTHER, "--choice", "yes") == 2
    assert run(lv, "vote", "--donor", "C", "--proposal", "6", "--slug", OTHER, "--choice", "yes", "--force") == 0
    assert status_of(lv, steps(lv, "vote")[-1]["txid"]) == "wrong_campaign"
    assert key_levels(lv.ledger())[code_c] == 1

    # late: after the deadline
    world.mine(max(0, p.deadline_height - lv.tip()))
    assert run(lv, "vote", "--donor", "C", "--proposal", "6", "--choice", "yes") == 2
    assert run(lv, "vote", "--donor", "C", "--proposal", "6", "--choice", "yes", "--force") == 0
    late = steps(lv, "vote")[-1]
    assert int(late["memo"].rsplit("|", 1)[1].split(".")[0]) == 2
    assert status_of(lv, late["txid"]) == "late"

    out.clear()
    assert run(lv, "votes", "--proposal", "99") == 0
    assert any("unknown_proposal" in x and "used up" in x for x in out)

    # yes 0.002 against no 0.001, but 0.003 of the 0.004 eligible is below the 80 % quorum (0.0032): no decision
    world.mine(12)
    r = tally_all(lv.proposals(), lv.ledger(), lv.tip())[6]
    assert (r.yes_zat, r.no_zat, r.eligible_zat, r.quorum_zat) == (200_000, 100_000, 400_000, 320_000)
    assert r.status == "no_quorum"
    out.clear()
    assert run(lv, "spend", "--proposal", "6", "--receipt", "x", "--amount-zat", "100000") == 2
    assert any("no_quorum" in x and "quorum not met" in x for x in out)
    assert not steps(lv, "spend")

    a = core_audit.audit(lv.ledger(), lv.slugs(), lv.proposals(), lv.tip(), require_anchor=True)
    assert a.ok and a.tallies[6]["status"] == "no_quorum"
