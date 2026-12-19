"""python -m tools preflight with mocks: no network, no docker, nothing sent."""

import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from fake_zecd import World, wallets  # noqa: E402
from tools.preflight import Preflight, main  # noqa: E402

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def make_root(tmp_path, secrets=True):
    infra = tmp_path / "infra"
    (infra / "secrets").mkdir(parents=True)
    # the committed fund.json, not the working copy a live run may have changed
    try:
        committed = subprocess.run(["git", "show", "HEAD:infra/fund.json"], cwd=ROOT, check=True,
                                   capture_output=True).stdout
        (infra / "fund.json").write_bytes(committed)
    except (OSError, subprocess.CalledProcessError):
        shutil.copy(ROOT / "infra" / "fund.json", infra / "fund.json")
    (infra / "fund.ufvk.txt").write_text("uviewtest1x")
    if secrets:
        (infra / ".env").write_text("ZECD_RPC_PASSWORD=hunter2hunter2")
        for n in ("fund", "donor"):
            (infra / "secrets" / f"{n}.init.txt").write_text("abandon " * 24)
    return tmp_path


def pre(tmp_path, world, secrets=True, tcp=None, get=None, git=None):
    return Preflight(root=make_root(tmp_path, secrets), rpcs=wallets(world),
                     tcp=tcp or (lambda h, p: True),
                     get=get or (lambda u: (200, {"ready": True, "payout": "0.125"})),
                     run_git=git or (lambda *a: "abc1234" if a[0] == "rev-parse" else ""),
                     now=lambda: NOW)


def by_name(checks):
    return {c.name: c for c in checks}


def test_ready_machine_passes_and_never_prints_secrets(tmp_path, capsys):
    w = World()
    p = pre(tmp_path, w)
    rc = main([], pre=p)
    out = capsys.readouterr().out
    assert "hunter2" not in out and "abandon" not in out
    assert "Next command: python infra/live.py run --phase 1" in out
    c = by_name(p.checks)
    assert c["secret files (names only)"].status == "PASS"
    assert "tip" in c["light-wallet server"].detail
    assert "no claim" in c["organizers' faucet"].detail
    assert "HEAD abc1234, clean" in c["git state"].detail
    assert "planned" in c["finality timeline"].detail
    assert rc == 0


def test_missing_secrets_fail_and_unreachable_services_warn_or_fail(tmp_path, capsys):
    def down(*a):
        raise OSError("down")
    p = pre(tmp_path, World(), secrets=False, tcp=down, get=down, git=lambda *a: "x\ny" if a[0] == "status" else "abc")
    rc = main([], pre=p)
    c = by_name(p.checks)
    assert rc == 1 and c["secret files (names only)"].status == "FAIL"
    assert c["light-wallet server"].status == "FAIL"
    assert c["organizers' faucet"].status == "WARN"
    assert c["git state"].status == "WARN"
    assert "fix the FAIL" in capsys.readouterr().out


def test_empty_donor_needs_a_faucet_claim(tmp_path):
    p = pre(tmp_path, World())
    p.run()
    d = by_name(p.checks)["donor balance"]
    assert d.status == "WARN" and "faucet claim" in d.detail


def test_published_unanchored_proposal_suggests_replace(tmp_path):
    w = World()
    p = pre(tmp_path, w)
    f = tmp_path / "infra" / "fund.json"
    doc = json.loads(f.read_text(encoding="utf-8"))
    draft = doc["drafts"][0]
    doc["proposals"] = [{**draft, "deadline_height": w.height + 300, "created_at": "2026-12-18T00:00:00+00:00"}]
    f.write_text(json.dumps(doc), encoding="utf-8")
    p.run()
    c = by_name(p.checks)
    assert "anchor no" in c["proposal P1"].detail
    assert p.next_cmd == "python infra/live.py propose --draft 1 --replace"
    assert "about 2026-12-18" in c["finality timeline"].detail


def test_refused_message_names_the_next_command():
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_m", ROOT / "infra" / "live.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules["live_m"] = m
    spec.loader.exec_module(m)
    doc = {"proposals": [{"id": 1}], "drafts": [{"id": 1}, {"id": 2}]}
    msg = m.propose_hint(doc, 1, "fund.json")
    assert "propose --draft 1 --replace" in msg and "propose --draft 2" in msg


def test_run2_set_checks_its_own_files_and_names_its_command(tmp_path, capsys):
    root = make_root(tmp_path)
    shutil.copy(ROOT / "infra" / "fund2.json", root / "infra" / "fund2.json")
    p = Preflight(root=root, rpcs=wallets(World()), tcp=lambda h, p: True, get=lambda u: (200, {"ready": True, "payout": "0.125"}),
                  run_git=lambda *a: "", now=lambda: NOW, wallet_set="run2")
    p.run()
    names = {c.name: c for c in p.checks}
    assert names["secret files (names only)"].status == "FAIL"  # fund2.init.txt is not there
    assert "fund2" in names["secret files (names only)"].detail
    assert names["public viewing key file"].status == "FAIL" and "fund2.ufvk.txt" in names["public viewing key file"].detail
    assert p.next_cmd == "python infra/live.py --wallet-set run2 run --phase 1"
    assert names["fund.json"].status == "PASS" and "no published proposals" in names["fund.json"].detail
