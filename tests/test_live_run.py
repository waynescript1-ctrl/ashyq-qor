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

    def post(url, body):
        if faucet == "fail":
            return 500, {"error": "down"}
        world.credit("donor", ZEC)
        return 200, {"txid": "e" * 64}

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
                 faucet=lm.Faucet("x://f", post) if faucet else None, numbers_root=root)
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
    assert phase(lv, 1) == 1 and any("faucet refused" in x for x in out)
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
