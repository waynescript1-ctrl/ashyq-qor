"""The anonymous round end to end on files: tools/anonvote.py page vs tools/retally.py anon (separate code), the
committed live round of 20 Dec 2026, the API route and the page."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from core import anonvote as av
from core import blindsig as bs
from core import votekey
from core.governance import load_proposal, proposal_digest
from core.memo import anchor_memo, donation_memo
from tools import anonvote as tav
from tools import retally

ROOT = Path(__file__).resolve().parent.parent
SLUG = "klub-anon"


def _tx(s):
    return hashlib.sha256(s.encode()).hexdigest()


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("anon")
    sk = bs.generate(2048)
    rnd = av.Round(1, SLUG, [10], sk.public, votes_from=120)
    prop = {"id": 10, "campaign_slug": SLUG, "title_kk": "a", "title_ru": "a", "title_en": "a", "amount_zat": 200_000,
            "recipient": "shop", "deadline_height": 200, "created_at": "2026-12-20T00:00:00+00:00",
            "disclosure_en": rnd.pin_text()}
    rows = [{"txid": _tx("pin"), "direction": "out", "block_height": 101, "amount_zat": 10_000,
             "memo_raw": anchor_memo(SLUG, 10, proposal_digest(load_proposal(prop)))}]
    ms = []
    for i in range(8):
        seed = votekey.generate_seed()
        ms.append({"seed": seed, "code": votekey.donor_code_for_seed(seed)})
        rows.append({"txid": _tx(f"d{i}"), "direction": "in", "block_height": 102 + i, "amount_zat": 100_000,
                     "memo_raw": donation_memo(SLUG, ms[-1]["code"], "dues")})
    for m in ms:
        p = av.request_token(rnd)
        bsig, e = av.issue(rnd, sk, code=m["code"], level=1, key=votekey.key_at(m["seed"], 1), blinded=p.blinded,
                           rows=rows, tip=115)
        rnd.issued.append(e)
        m["token"] = av.finish_token(rnd, p, bsig)
    ballots = [(130 + i, av.ballot_memo(rnd, 10, "yes" if i < 5 else "no", m["token"])) for i, m in enumerate(ms[:7])]
    ballots += [(118, av.ballot_memo(rnd, 10, "yes", ms[7]["token"])), (150, av.ballot_memo(rnd, 10, "no", ms[0]["token"])),
                (151, av.ballot_memo(rnd, 10, "no", {"t": av.b64e(bytes(64)), "s": av.b64e(bytes(256))})),
                (152, av.ballot_memo(rnd, 10, "no", ms[7]["token"])[:300]), (205, av.ballot_memo(rnd, 10, "no", ms[7]["token"]))]
    rows += [{"txid": _tx(f"b{i}"), "direction": "in", "block_height": h, "amount_zat": 10_000, "memo_raw": mm}
             for i, (h, mm) in enumerate(ballots)]
    export = {"format": 1, "network": "testnet", "tip_height": 210, "proposals": [prop], "rows": rows,
              "slugs": [SLUG], "rows_sha256": retally.rows_digest(rows)}
    fund = {"campaigns": [{"slug": SLUG, "title_kk": "k", "title_ru": "r", "title_en": "e"}], "proposals": [prop],
            "anon_rounds": [rnd.to_dict()]}
    (d / "export.json").write_text(json.dumps(export))
    (d / "fund.json").write_text(json.dumps(fund))
    page = tav.page_json(d / "fund.json", d / "export.json")
    (d / "anon.json").write_text(json.dumps(page))
    return d, page


def test_page_counts(files):
    _, page = files
    r = page["rounds"][0]
    assert r["counted"] == 7 and r["tokens_issued"] == 8 and r["issuance_problems"] == []
    assert r["proposals"][0]["yes"] == 5 and r["proposals"][0]["no"] == 2
    assert r["proposals"][0]["status"] == "approved" and r["proposals"][0]["pinned"] is True
    assert page["rejected"]["too_early"] == 1 and page["rejected"]["double_vote"] == 1
    assert page["rejected"]["bad_signature"] == 1 and page["rejected"]["late"] == 1


def test_separate_recount_agrees(files, capsys):
    d, _ = files
    rc = retally.main(["anon", "--export", str(d / "export.json"), "--fund-file", str(d / "fund.json"),
                       "--published", str(d / "anon.json")])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "RETALLY ANON PASS" in out


def test_separate_recount_catches_a_changed_result(files, capsys):
    d, page = files
    bad = json.loads(json.dumps(page))
    bad["rounds"][0]["proposals"][0]["yes"] += 1
    (d / "bad.json").write_text(json.dumps(bad))
    assert retally.main(["anon", "--export", str(d / "export.json"), "--fund-file", str(d / "fund.json"),
                         "--published", str(d / "bad.json")]) == 1
    bad = json.loads(json.dumps(page))
    bad["ballots"][0]["status"] = "counted" if bad["ballots"][0]["status"] != "counted" else "late"
    (d / "bad.json").write_text(json.dumps(bad))
    assert retally.main(["anon", "--export", str(d / "export.json"), "--fund-file", str(d / "fund.json"),
                         "--published", str(d / "bad.json")]) == 1
    capsys.readouterr()


def test_separate_pss_verify_matches_rfc_vector():
    v = json.loads((ROOT / "tests" / "data" / "rfc9474_vectors.json").read_text())["vectors"][0]
    msg = bytes.fromhex(v["prepared_msg"])
    assert retally.pss_verify(int(v["n"], 16), int(v["e"], 16), msg, bytes.fromhex(v["sig"]))
    assert not retally.pss_verify(int(v["n"], 16), int(v["e"], 16), msg + b"x", bytes.fromhex(v["sig"]))


def test_retally_imports_nothing_from_the_project():
    import ast

    tree = ast.parse((ROOT / "tools" / "retally.py").read_text(encoding="utf-8"))
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {("." * n.level) + (n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not {m for m in mods if m.split(".")[0] in ("core", "tools", "api", "bot", "") or m.startswith(".")}


def test_ufvk_path_reads_the_chain_with_its_own_wallet(files, monkeypatch, capsys):
    """--ufvk runs python -m core.audit export --ufvk (a throwaway watch-only wallet, needs Docker) and recounts
    that export; here the subprocess is replaced by a copy of the same export."""
    import shutil
    import subprocess

    d, _ = files
    calls = []

    def fake_call(cmd, cwd=None):
        calls.append(cmd)
        shutil.copyfile(d / "export.json", cmd[cmd.index("--out") + 1])
        return 0

    monkeypatch.setattr(subprocess, "call", fake_call)
    (d / "k.ufvk.txt").write_text("uviewtest1x\n")
    (d / "k.birthday.txt").write_text("4760773\n")
    rc = retally.main(["anon", "--ufvk", str(d / "k.ufvk.txt"), "--fund-file", str(d / "fund.json"),
                       "--published", str(d / "anon.json")])
    assert rc == 0, capsys.readouterr().out
    [cmd] = calls
    assert cmd[1:5] == ["-m", "core.audit", "export", "--ufvk"] and cmd[cmd.index("--birthday") + 1] == "4760773"


def test_demo_runs_offline(capsys):
    assert tav.main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "DEMO DATA" in out and "too_early" in out and "double_vote" in out and "bad_signature" in out
    assert "approved" in out
