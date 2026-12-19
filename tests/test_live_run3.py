"""infra/live.py: the run-3 commands on fake wallets: committee members, the reviewer draw from a block hash,
sealed opinions (commit, then reveal), a dispute after a payout that holds the next milestone, and a committee
resolution naming a Mör seal that releases it. The audit (core.audit) over the result passes."""

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from core import audit as core_audit  # noqa: E402
from core.audit import review_rules_of  # noqa: E402
from core.audit_seal import load_mor  # noqa: E402
from core.disputes import rules_of  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402

spec = importlib.util.spec_from_file_location("live_run3_mod", ROOT / "infra" / "live.py")
lm = importlib.util.module_from_spec(spec)
sys.modules["live_run3_mod"] = lm
spec.loader.exec_module(lm)

ZEC = 100_000_000
SLUG = "kitaphana-r3"


def make(tmp_path, world):
    fund = tmp_path / "fund.json"
    shutil.copy(ROOT / "infra" / "fund2.json", fund)
    out: list[str] = []
    lv = lm.Live(wallets(world), lm.NETS["testnet"], fund_file=fund, state_file=tmp_path / "secrets" / "s.json",
                 record_file=tmp_path / "R.md", api=None, mine=world.mine, out=out.append, sleep=lambda s: None,
                 poll=0, timeout=3)
    return lv, out, fund


def run(lv, *argv):
    return lm.main(list(argv), live=lv)


def setup_rules(lv, fund, members):
    codes = [json.loads(lv.state_file.read_text(encoding="utf-8"))["members"][m]["code"] for m in members]
    doc = json.loads(fund.read_text(encoding="utf-8"))
    doc["campaigns"].append({"slug": SLUG, "title_kk": "k", "title_ru": "r", "title_en": "e", "address": "auto",
                             "goal_zat": 1_000_000,
                             "review_draw": {"committee": codes, "k": 2, "delay": 3,
                                             "review_commit_reveal": {"commit_blocks": 20, "reveal_blocks": 20}},
                             "dispute_window": {"blocks": 60, "committee": codes, "threshold_bps": 2000}})
    doc["drafts"].append({"id": 4, "campaign_slug": SLUG, "title_kk": "t", "title_ru": "t", "title_en": "t",
                          "amount_zat": 300_000, "recipient": "r", "milestones": [
                              {"title_kk": "a", "title_ru": "a", "title_en": "a", "amount_zat": 150_000},
                              {"title_kk": "b", "title_ru": "b", "title_en": "b", "amount_zat": 150_000}]})
    fund.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return codes


def fake_seal(tmp_path, world, text: str):
    """A one-leaf Mör batch of ``text`` (RFC 9162 leaf hash as the root), sealed at the current height."""
    commitment = hashlib.sha256(text.encode()).hexdigest()
    root = hashlib.sha256(b"\x00" + bytes.fromhex(commitment)).hexdigest()
    txid = hashlib.sha256(b"seal" + text.encode()).hexdigest()
    memo = f"MOR1|{root}|B1"
    proof = tmp_path / "reasoning.md.mor-proof.json"
    proof.write_text(json.dumps({"format": "mor-proof/1", "file": "reasoning.md", "commitment": commitment,
                                 "index": 0, "size": 1, "path": [], "root": root, "memo": memo, "txid": txid}),
                     encoding="utf-8")
    seals = tmp_path / "seals.json"
    seals.write_text(json.dumps({"format": "mor-seals/1", "network": "test",
                                 "seals": [{"txid": txid, "height": world.height, "memo": memo}]}), encoding="utf-8")
    return proof, seals, txid, commitment


def test_run3_draw_commit_reveal_dispute_hold_and_sealed_resolution(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out, fund = make(tmp_path, world)
    for m in ("R1", "R2", "R3"):
        assert run(lv, "member", "--label", m) == 0
    assert run(lv, "member", "--label", "R1") == 2  # a label is used once
    codes = setup_rules(lv, fund, ("R1", "R2", "R3"))
    assert run(lv, "donate", "--donor", "A", "--amount", "0.004", "--slug", SLUG) == 0
    assert run(lv, "donate", "--donor", "B", "--amount", "0.002", "--slug", SLUG) == 0
    world.mine(10)
    assert run(lv, "draw", "--proposal", "4") == 1  # not published yet
    assert run(lv, "propose", "--draft", "4", "--blocks", "30") == 0
    out.clear()
    assert run(lv, "draw", "--proposal", "4") == lm.EXIT_NOT_YET  # the draw block is not mined yet
    assert any("not mined yet" in x for x in out)
    assert run(lv, "vote", "--donor", "A", "--proposal", "4", "--choice", "yes") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "4", "--choice", "no") == 0
    world.mine(3)
    out.clear()
    assert run(lv, "draw", "--proposal", "4") == 0
    st = json.loads(lv.state_file.read_text(encoding="utf-8"))
    label = {v["code"]: k for k, v in st["members"].items()}
    drawn_line = next(x for x in out if x.strip().startswith("drawn"))
    drawn = [c for c in codes if c in drawn_line]
    assert len(drawn) == 2
    other = next(label[c] for c in codes if c not in drawn)
    r1, r2 = label[drawn[0]], label[drawn[1]]
    assert run(lv, "rcommit", "--member", other, "--proposal", "4", "--opinion", "approve") == 2  # not drawn
    assert run(lv, "rcommit", "--member", r1, "--proposal", "4", "--opinion", "approve") == 0
    assert run(lv, "rreveal", "--member", r1, "--proposal", "4") == 2  # the commit phase is still on
    assert run(lv, "rcommit", "--member", r1, "--proposal", "4", "--opinion", "veto") == 2  # the first binds
    assert run(lv, "rcommit", "--member", r2, "--proposal", "4", "--opinion", "approve") == 0
    world.mine(1)
    assert run(lv, "rreveal", "--member", r1, "--proposal", "4") == 0
    assert run(lv, "rreveal", "--member", r2, "--proposal", "4") == 0
    # the deadline, then finality; M1 is paid
    p = lv.proposal(4)
    world.mine(p.deadline_height + 10 - world.height)
    assert run(lv, "dispute", "--donor", "B", "--proposal", "4", "--reason", "not_delivered") == 2  # no payout
    assert run(lv, "spend", "--proposal", "4", "--receipt", "m1", "--milestone", "1", "--amount-zat", "120000") == 0
    assert run(lv, "dispute", "--donor", "B", "--proposal", "4", "--reason", "not_delivered") == 0
    world.mine(1)
    out.clear()
    assert run(lv, "spend", "--proposal", "4", "--receipt", "m2", "--milestone", "2", "--amount-zat", "120000") == 2
    assert any("paid_during_dispute" in x for x in out), out
    # the committee seals its reasoning and resolves
    proof, seals, seal_txid, commitment = fake_seal(tmp_path, world, "reasoning: books delivered, see invoice")
    world.mine(1)
    assert run(lv, "resolve", "--member", other, "--proposal", "4", "--decision", "uphold", "--proof", str(proof),
               "--mor-proof", str(proof)) == 2  # no seal list
    assert run(lv, "resolve", "--member", other, "--proposal", "4", "--decision", "uphold", "--proof", str(proof),
               "--mor-proof", str(proof), "--mor-seals", str(seals)) == 0
    world.mine(1)
    assert run(lv, "spend", "--proposal", "4", "--receipt", "m2", "--milestone", "2", "--amount-zat", "120000") == 2
    out.clear()
    assert run(lv, "spend", "--proposal", "4", "--receipt", "m2", "--milestone", "2", "--amount-zat", "120000",
               "--mor-proof", str(proof), "--mor-seals", str(seals)) == 0
    # one key chain per code: the resolver's level is above its earlier memos (none here), the reviewers' rose
    steps = json.loads(lv.state_file.read_text(encoding="utf-8"))["steps"]
    assert [s["step"] for s in steps].count("rcommit") == 2 and [s["step"] for s in steps].count("rreveal") == 2
    b_dispute = next(s for s in steps if s["step"] == "dispute")["memo"]
    assert "|DISPUTE|P4|" in b_dispute and b_dispute.split("|")[-1].startswith("1.")  # level 0 was B's vote
    # the audit over the whole run, with the rules of the fund file and the seal evidence: PASS
    world.mine(1)
    doc = json.loads(fund.read_text(encoding="utf-8"))
    ledger, tip = lv.ledger(), lv.tip()
    rr, dr = review_rules_of(doc["campaigns"]), rules_of(doc["campaigns"])
    from core.draw import draw_heights, fetch_block_hashes
    props = lv.proposals()
    hashes = fetch_block_hashes(type("C", (), {"rpc": lv.rpcs["watch"]})(), draw_heights(props, ledger, tip, rr))
    res = core_audit.audit(ledger, lv.slugs(), props, tip, require_anchor=True, review_rules=rr, block_hashes=hashes,
                           dispute_rules=dr, dispute_seal=load_mor([proof], seals))
    lines = {name: (ok, detail) for name, ok, detail in res.checks}
    assert res.ok, [x for x in res.checks if not x[1]]
    assert "upheld at block" in lines["P4 payouts held while disputed"][1]
    assert lines["P4 sealed opinions revealed after the commit phase"][1].startswith("2 committed, 2 revealed")
    assert lines["P4 dispute resolutions sealed"][1].startswith("1 resolution(s), each with a verified seal")
    assert res.tallies[4]["spent_zat"] == 2 * (120_000 + 10_000)


def test_resolve_refuses_a_seal_mined_after_it_and_a_non_committee_member(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out, fund = make(tmp_path, world)
    for m in ("R1", "R2", "X"):
        assert run(lv, "member", "--label", m) == 0
    setup_rules(lv, fund, ("R1", "R2"))
    assert run(lv, "donate", "--donor", "B", "--amount", "0.002", "--slug", SLUG) == 0
    world.mine(10)
    assert run(lv, "propose", "--draft", "4", "--blocks", "5") == 0
    assert run(lv, "vote", "--donor", "B", "--proposal", "4", "--choice", "yes") == 0
    world.mine(lv.proposal(4).deadline_height + 10 - world.height)
    assert run(lv, "spend", "--proposal", "4", "--receipt", "m1", "--milestone", "1", "--amount-zat", "100000") == 0
    assert run(lv, "dispute", "--donor", "B", "--proposal", "4", "--reason", "poor_quality") == 0
    assert run(lv, "dispute", "--donor", "X", "--proposal", "4", "--reason", "poor_quality") == 2  # gave nothing: no weight
    proof, seals, *_ = fake_seal(tmp_path, world, "reasoning")
    s = json.loads(seals.read_text(encoding="utf-8"))
    s["seals"][0]["height"] = world.height + 5  # mined after the resolution would be
    seals.write_text(json.dumps(s), encoding="utf-8")
    out.clear()
    args = ["--proposal", "4", "--decision", "uphold", "--proof", str(proof), "--mor-proof", str(proof),
            "--mor-seals", str(seals)]
    assert run(lv, "resolve", "--member", "R1", *args) == 2
    assert any("sealed_after_payment" in x for x in out), out
    s["seals"][0]["height"] = world.height - 1
    seals.write_text(json.dumps(s), encoding="utf-8")
    assert run(lv, "resolve", "--member", "X", *args) == 2  # not on the committee
    assert run(lv, "resolve", "--member", "R1", *args) == 0
