"""infra/live.py run: the resumable two-phase live run on fake wallets (no network)."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_zecd import World, wallets  # noqa: E402

spec = importlib.util.spec_from_file_location("live_run_mod", ROOT / "infra" / "live.py")
lm = importlib.util.module_from_spec(spec)
sys.modules["live_run_mod"] = lm
spec.loader.exec_module(lm)

ZEC = 100_000_000


def setup(tmp_path, credit=ZEC, faucet="ok", numbers=False):
    world = World()
    if credit:
        world.credit("donor", credit)
    shutil.copy(ROOT / "infra" / "fund.json", tmp_path / "fund.json")

    http = lm.FakeFaucetHttp(lambda: world.credit("donor", lm.FAUCET_PAYOUT_ZAT), ready=faucet != "fail")

    root = None
    if numbers:
        root = tmp_path / "repo"
        (root / "docs").mkdir(parents=True)
        (root / "README.md").write_text("x <!--n:live2_status-->not run yet<!--/n--> y\n", encoding="utf-8")
        (root / "docs" / "numbers.json").write_text(json.dumps({"live2_status": {"text": "not run yet", "source": "s"}}), encoding="utf-8")
    lines = []
    lv = lm.Live(wallets(world), lm.NETS["testnet"], fund_file=tmp_path / "fund.json",
                 state_file=tmp_path / "secrets" / "live2.json", record_file=tmp_path / "LIVE_RUN.md",
                 mine=world.mine, out=lines.append, sleep=lambda s: None, poll=0, timeout=3,
                 faucet=lm.Faucet("x://f", http, sleep=lambda s: None) if faucet else None, numbers_root=root)
    return world, lv, lines


def phase(lv, n, **kw):
    import argparse
    a = argparse.Namespace(phase=n, hours=2.0, blocks=None, receipt="invoice 12", wait=False, wait_max=60.0, **kw)
    tp = lm.TwoPhase(lv, a)
    try:
        return tp.phase1() if n == 1 else tp.phase2()
    except lm.Refused as e:
        lv.out(f"REFUSED {e}")
        return 2
    except lm.Failed as e:
        lv.out(f"FAILED {e}")
        return 1


def test_two_phases_end_to_end_and_resume(tmp_path):
    world, lv, out = setup(tmp_path, credit=0, numbers=True)  # faucet funds the donor
    assert phase(lv, 1) == 0
    st = json.loads((tmp_path / "secrets" / "live2.json").read_text(encoding="utf-8"))
    run = st["run"]
    assert [s["step"] for s in st["steps"]] == ["donation", "donation", "anchor", "vote", "vote"]
    assert run["allowed_height"] == run["deadline_height"] + 10
    assert len({d["code"] for d in st["donors"].values()}) == 2  # distinct donor codes
    assert any(f"allowed at height {run['allowed_height']}" in x for x in out)
    assert phase(lv, 1) == 0 and len(lv.load_state()["steps"]) == 5  # re-run changes nothing

    assert phase(lv, 2) == 3  # not yet: chain height < allowed
    assert any("NOT YET" in x and str(run["allowed_height"]) in x for x in out)
    assert not (tmp_path / "LIVE_RUN.md").exists()
    world.mine(run["allowed_height"] - world.height)
    out.clear()
    assert phase(lv, 2) == 0, out
    assert out[-2:] == ["wrote " + str(tmp_path / "LIVE_RUN.md"), out[-1]] and "AUDIT PASS" in "\n".join(out)
    rec = (tmp_path / "LIVE_RUN.md").read_text(encoding="utf-8")
    st = json.loads((tmp_path / "secrets" / "live2.json").read_text(encoding="utf-8"))
    assert st["steps"][-1]["step"] == "spend" and st["run"]["spend_height"] > run["allowed_height"]
    for s in st["steps"]:
        assert s["txid"][:16] in rec
    assert "Rules applied" in rec and "AUDIT PASS" in rec and "flagged spends: 0" in rec
    for d in st["donors"].values():
        assert d["seed"] not in rec and d["seed"] not in "\n".join(out)
    readme = (tmp_path / "repo" / "README.md").read_text(encoding="utf-8")
    assert "AUDIT PASS" in readme and "not run yet" not in readme
    assert phase(lv, 2) == 0 and len(lv.load_state()["steps"]) == 6  # already done


def test_phase2_waits_with_wait_flag(tmp_path):
    world, lv, out = setup(tmp_path)
    assert phase(lv, 1) == 0
    assert phase(lv, 2) == 3
    import argparse
    tp = lm.TwoPhase(lv, argparse.Namespace(phase=2, wait=True, wait_max=60.0, receipt="r"))
    assert tp.phase2() == 0  # mines to the allowed height itself on the fake chain


def test_faucet_failure_and_insufficient_balance(tmp_path):
    world, lv, out = setup(tmp_path, credit=0, faucet="fail")
    assert phase(lv, 1) == 1 and any("not ready" in x for x in out)
    assert not lv.load_state()["steps"] and not lv.load_state()["run"].get("phase1_done")
    (tmp_path / "b").mkdir()
    world, lv, out = setup(tmp_path / "b", credit=0, faucet=None)
    assert phase(lv, 1) == 2 and any("insufficient balance" in x for x in out)
    (tmp_path / "c").mkdir()
    world, lv, out = setup(tmp_path / "c", credit=1_000_000)  # a little: the faucet tops up
    assert phase(lv, 1) == 0


def test_reorg_aborts_phase_2_before_spending(tmp_path):
    world, lv, out = setup(tmp_path)
    assert phase(lv, 1) == 0
    run = lv.load_state()["run"]
    world.mine(run["allowed_height"] - world.height)
    anchor = next(s for s in lv.load_state()["steps"] if s["step"] == "anchor")
    for t in world.txs:
        if t["txid"] == anchor["txid"]:
            t["height"] = None  # rolled back, unconfirmed again
    assert phase(lv, 2) == 1 and any("reorg" in x for x in out)
    assert not any(s["step"] == "spend" for s in lv.load_state()["steps"])


def test_audit_fail_writes_nothing(tmp_path):
    world, lv, out = setup(tmp_path)
    assert phase(lv, 1) == 0
    world.mine(lv.load_state()["run"]["allowed_height"] - world.height)
    lv.external_verify = lambda: (1, "FAIL: 1/2 checks")
    assert phase(lv, 2) == 1 and "AUDIT FAIL" in "\n".join(out)
    assert not (tmp_path / "LIVE_RUN.md").exists()
    lv.external_verify = lambda: (0, "PASS: 2/2 checks")
    assert phase(lv, 2) == 0 and (tmp_path / "LIVE_RUN.md").exists()  # resumes without a second spend
    assert sum(s["step"] == "spend" for s in lv.load_state()["steps"]) == 1


def test_phase2_without_phase1_and_secrets_stay_ignored(tmp_path):
    world, lv, out = setup(tmp_path)
    assert phase(lv, 2) == 2
    assert "infra/secrets/" in (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert lm.build_live  # default state path is infra/secrets/live2-<net>.json (see build_live)


def test_dry_run_cli(tmp_path, capsys):
    assert lm.main(["run", "--dry-run"]) == 0
    assert "DRY RUN OK" in capsys.readouterr().out


def fx(**kw):
    credited = []
    http = lm.FakeFaucetHttp(lambda: credited.append(1), **kw)
    return lm.Faucet("https://f.test", http, sleep=lambda s: None), http, credited


def test_faucet_202_then_polls_to_sent():
    f, http, credited = fx()
    assert f.claim("utest1x") == "e" * 64 and credited == [1]
    assert [m for m, _ in http.calls][:2] == ["GET", "POST"] and http.calls[2][1].startswith("api/claim/")


def test_faucet_429_names_retry_seconds():
    f, _, credited = fx(limited=3600)
    with pytest.raises(lm.Failed, match="3600"):
        f.claim("utest1x")
    assert not credited


def test_faucet_not_ready_and_failed_and_timeout():
    with pytest.raises(lm.Failed, match="not ready"):
        fx(ready=False)[0].claim("a")
    with pytest.raises(lm.Failed, match="review"):
        fx(final="review")[0].claim("a")
    f, http, _ = fx(polls=10**6)  # never ends
    with pytest.raises(lm.Failed, match="not final after 900"):
        f.claim("a")
    assert len(http.calls) == 2 + 361  # 900 s / 2.5 s polls, plus the first


def test_run_needs_less_than_one_claim():
    need = sum(lm.to_zat(d[1]) for d in lm.DONATIONS) + 2 * lm.VOTE_AMOUNT_ZAT + 5 * lm.FEE_EST_ZAT
    assert need <= lm.FAUCET_PAYOUT_ZAT and lm.SPEND_ZAT + 2 * lm.FEE_EST_ZAT <= sum(lm.to_zat(d[1]) for d in lm.DONATIONS)


def test_wallet_set_run2_uses_fresh_ports_state_and_fund_file():
    n1, n2 = lm.net_for("testnet"), lm.net_for("testnet", "run2")
    assert n1.ports == {"fund": 18232, "donor": 18242, "watch": 18252}
    assert n2.ports == {"fund": 18262, "donor": 18242, "watch": 18272}  # the donor wallet is shared
    assert lm.NETS["testnet"].ports == n1.ports  # not mutated
    assert lm.net_for("regtest", "run2").ports == lm.NETS["regtest"].ports
    a = lm.parser().parse_args(["--wallet-set", "run2", "run", "--phase", "1"])
    assert a.wallet_set == "run2" and lm.WALLET_SETS["run2"]["state"].endswith("live3-testnet.json")
    assert lm.parser().parse_args(["status"]).wallet_set == "run1"


def test_fund2_json_is_fund_json_with_no_proposals():
    f1 = json.loads((ROOT / "infra" / "fund.json").read_text(encoding="utf-8"))
    f2 = json.loads((ROOT / "infra" / "fund2.json").read_text(encoding="utf-8"))
    assert f2["proposals"] == []  # P1 is free again in the fresh fund
    assert f2["campaigns"] == f1["campaigns"] and f2["drafts"] == f1["drafts"]


def test_propose_refuses_an_id_already_anchored_after_the_fund_file_was_reset(tmp_path):
    import argparse
    world, lv, out = setup(tmp_path)
    assert phase(lv, 1) == 0  # anchors a proposal on chain
    pid = lv.load_fund()["proposals"][0]["id"]
    shutil.copy(ROOT / "infra" / "fund.json", tmp_path / "fund.json")  # the file forgets it
    a = argparse.Namespace(draft=pid, hours=2.0, blocks=30, replace=False, dry_run=True, no_wait=True)
    with pytest.raises(lm.Refused, match=f"P{pid} is already anchored on chain"):
        lv.cmd_propose(a)
