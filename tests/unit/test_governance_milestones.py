"""Conflict-of-interest disclosure and milestones on proposals (core/governance.py)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from core import votekey
from core.governance import check_disclosure, check_milestones, load_proposal, proposal_digest, tally
from core.memo import MemoError, anchor_memo, spend_memo
from core.models import LedgerTx, Proposal
from core.store import Store

ZEC = 100_000_000
SLUG = "baspana-almaty"
H0 = 1000
ROOT = Path(__file__).resolve().parents[2]
SEED = "0123456789ABCDEF"


def tx(n, direction, amount, memo, height=H0, tip=H0 + 100):
    return LedgerTx(txid=f"{n:064x}", campaign_slug=None, direction=direction, amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else tip - height + 1, seen_at="2026-12-20T00:00:00+00:00")


def ms(*amounts):
    return [{"title_kk": f"k{i}", "title_ru": f"r{i}", "title_en": f"e{i}", "amount_zat": a}
            for i, a in enumerate(amounts, 1)]


def prop(**kw):
    base = dict(id=1, campaign_slug=SLUG, title_kk="t", title_ru="t", title_en="t", amount_zat=ZEC,
                recipient="r", deadline_height=H0 + 50, created_at="")
    base.update(kw)
    return Proposal(**base)


def approved_ledger(p):
    from core.memo import vote_memo

    code = votekey.donor_code_for_seed(SEED)
    return [tx(1, "in", ZEC, f"AQ1|{SLUG}|{code}|"),
            tx(2, "in", 10_000, vote_memo(SLUG, 1, code, "yes", 0, votekey.key_at(SEED, 0)), H0 + 10),
            tx(3, "out", 10_000, anchor_memo(SLUG, 1, proposal_digest(p)), H0 + 5)]


def test_disclosure_and_milestones_enter_the_digest_only_when_set():
    p = prop()
    assert proposal_digest(p) == proposal_digest(replace(p, disclosure_ru="", milestones=[]))
    with_coi = replace(p, disclosure_en="The recipient is the treasurer's brother.")
    assert proposal_digest(with_coi) != proposal_digest(p)
    # a silent change of the disclosure no longer matches the anchored hash
    assert proposal_digest(replace(with_coi, disclosure_en="None.")) != proposal_digest(with_coi)
    assert proposal_digest(replace(p, milestones=ms(ZEC))) != proposal_digest(p)


def test_run2_proposal_digest_is_unchanged():
    # the run-2 proposal was anchored on testnet before these fields existed: its hash still matches
    doc = json.loads((ROOT / "docs/runs/live-run-2.audit.json").read_text(encoding="utf-8"))
    (p,) = doc["proposals"]
    (anchor,) = [r["memo_raw"] for r in doc["rows"] if "|PROP|" in r["memo_raw"]]
    assert anchor == anchor_memo(p["campaign_slug"], p["id"], proposal_digest(load_proposal(p)))


def test_changed_disclosure_shows_as_anchor_mismatch():
    honest = prop(disclosure_en="Recipient is a board member.")
    ledger = approved_ledger(honest)
    assert tally(honest, ledger, H0 + 100).anchor["matches"] is True
    edited = replace(honest, disclosure_en="")
    r = tally(edited, ledger, H0 + 100)
    assert r.anchor["matches"] is False and "anchor_mismatch" in r.flags


def test_spends_are_counted_per_milestone():
    p = prop(milestones=ms(ZEC // 4, 3 * ZEC // 4))
    ledger = approved_ledger(p) + [
        tx(10, "out", ZEC // 4, spend_memo(SLUG, "first part", proposal_id=1, milestone=1), H0 + 70),
        tx(11, "out", ZEC // 2, spend_memo(SLUG, "second part", proposal_id=1, milestone=2), H0 + 71),
        tx(12, "out", 1000, f"AQ1|{SLUG}|OUT|P1|no milestone", H0 + 72),
    ]
    r = tally(p, ledger, H0 + 100)
    assert r.status == "approved"
    assert [m["spent_zat"] for m in r.milestones] == [ZEC // 4, ZEC // 2]
    assert r.spent_zat == 3 * ZEC // 4 + 1000
    assert [s.get("milestone") for s in r.spends] == [1, 2, None]
    assert r.spends[0]["note"] == "first part"
    assert "over_milestone" not in r.flags
    d = r.to_dict()
    assert d["milestones"][1] == {**ms(ZEC // 4, 3 * ZEC // 4)[1], "n": 2, "spent_zat": ZEC // 2}


def test_over_milestone_and_unknown_milestone():
    p = prop(milestones=ms(ZEC // 4, 3 * ZEC // 4))
    ledger = approved_ledger(p) + [
        tx(10, "out", ZEC // 2, spend_memo(SLUG, "too much", proposal_id=1, milestone=1), H0 + 70),
        tx(11, "out", 5000, spend_memo(SLUG, "no such", proposal_id=1, milestone=3), H0 + 71),
    ]
    r = tally(p, ledger, H0 + 100)
    assert "over_milestone" in r.flags and "unknown_milestone" in r.flags
    assert r.spends[1]["flag"] == "unknown_milestone"
    assert r.spent_zat == ZEC // 2  # the unknown one is not counted
    # a proposal without milestones: a labelled spend is flagged, an old-style one is counted
    q = prop()
    ledger = approved_ledger(q) + [
        tx(10, "out", 100, spend_memo(SLUG, "x", proposal_id=1, milestone=1), H0 + 70),
        tx(11, "out", 200, spend_memo(SLUG, "run 2: 30 kg dry food, invoice 12", proposal_id=1), H0 + 70),
    ]
    r = tally(q, ledger, H0 + 100)
    assert r.spent_zat == 200 and r.milestones == [] and r.spends[0]["flag"] == "unknown_milestone"


def test_spend_memo_milestone_label():
    assert spend_memo(SLUG, "inv 7", proposal_id=3, milestone=2) == f"AQ1|{SLUG}|OUT|P3|M2|inv 7"
    with pytest.raises(MemoError):
        spend_memo(SLUG, "inv 7", milestone=2)  # a milestone needs a proposal
    with pytest.raises(MemoError):
        spend_memo(SLUG, "inv 7", proposal_id=3, milestone=0)


@pytest.mark.parametrize("raw, err", [
    ("x", "list"),
    ([{"title_kk": "a", "title_ru": "a", "title_en": "a", "amount_zat": 0}], "positive"),
    ([{"title_kk": "a", "title_ru": "a", "amount_zat": 5}], "title_en"),
    (ms(1, 2), "add up"),
    (ms(*([1] * 13)), "at most"),
])
def test_check_milestones_rejects(raw, err):
    with pytest.raises(ValueError, match=err):
        check_milestones(raw, 100)


def test_check_milestones_and_disclosure_accept():
    assert check_milestones(None, 5) == [] and check_milestones(ms(2, 3), 5) == ms(2, 3)
    assert check_disclosure(None) == "" and check_disclosure("  none  ") == "none"
    with pytest.raises(ValueError):
        check_disclosure("x" * 601)
    with pytest.raises(ValueError):
        check_disclosure(5)


def test_store_roundtrip_and_old_database(tmp_path):
    db = tmp_path / "a.sqlite"
    s = Store(db)
    p = prop(disclosure_kk="қ", disclosure_ru="р", disclosure_en="e", milestones=ms(ZEC))
    s.upsert_proposal(p)
    assert s.get_proposal(1) == p
    s.upsert_proposal(prop(id=2))
    assert s.get_proposal(2).milestones == [] and s.get_proposal(2).disclosure_en == ""
    s.close()
    # a database made before the new columns: they are added on open
    import sqlite3

    old = tmp_path / "old.sqlite"
    c = sqlite3.connect(old)
    c.executescript("""CREATE TABLE proposals (id INTEGER PRIMARY KEY, campaign_slug TEXT NOT NULL,
        title_kk TEXT NOT NULL, title_ru TEXT NOT NULL, title_en TEXT NOT NULL, amount_zat INTEGER NOT NULL,
        recipient TEXT NOT NULL, deadline_height INTEGER NOT NULL, created_at TEXT NOT NULL);
        INSERT INTO proposals VALUES (1, 'baspana-almaty', 't', 't', 't', 5, 'r', 9, '');""")
    c.commit()
    c.close()
    s = Store(old)
    got = s.get_proposal(1)
    assert got.milestones == [] and got.disclosure_ru == "" and got.quorum_bps == 0
    s.close()


def test_fund_file_parses_and_rejects(tmp_path):
    from api.backend import Backend, Settings

    b = Backend(Settings(chain="mock", db_path=str(tmp_path / "f.sqlite")))
    slug = b.store.list_proposals()[0].campaign_slug if b.store.list_proposals() else SLUG
    good = {"proposals": [{"id": 77, "campaign_slug": slug, "title_kk": "a", "title_ru": "a", "title_en": "a",
                           "amount_zat": 300, "recipient": "r", "deadline_height": 10,
                           "disclosure_ru": "Получатель - родственник казначея.", "milestones": ms(100, 200)}]}
    f = tmp_path / "fund.json"
    f.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
    b.load_fund_file(f)
    got = b.store.get_proposal(77)
    assert got.disclosure_ru.startswith("Получатель") and got.milestones == ms(100, 200)
    good["proposals"][0]["milestones"] = ms(100, 100)
    f.write_text(json.dumps(good), encoding="utf-8")
    with pytest.raises(ValueError, match="add up"):
        b.load_fund_file(f)


@pytest.mark.skipif(__import__("shutil").which("node") is None, reason="node is not installed")
def test_proposal_page_shows_disclosure_and_milestones_escaped(tmp_path):
    import subprocess

    from tests.test_security_web import BAD, P, _campaign

    data = _campaign()
    pr = data["proposals"][0]
    pr["proposal"].update(disclosure_kk=P, disclosure_en=P, milestones=ms(3, 4))
    pr["milestones"] = [dict(m, n=i, spent_zat=1) for i, m in enumerate(ms(3, 4), 1)]
    pr["milestones"][0]["title_kk"] = P
    pr["spends"][0]["milestone"] = 2
    pr["flags"].append("over_milestone")
    f = tmp_path / "payload.json"
    f.write_text(json.dumps({"/api/meta": {"zec_kzt": None, "network": "testnet"},
                             "/api/campaigns/evil-camp": data}), encoding="utf-8")
    out = subprocess.run(["node", str(ROOT / "tests" / "web_render_harness.js"), str(ROOT / "web"), str(f),
                          "#/c/evil-camp"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    page = "\n".join(json.loads(out.stdout)["html"])
    assert "p-coi" in page and "p-milestones" in page and ">M2<" in page
    for bad in BAD:
        assert bad not in page, bad
    # without a disclosure the page says so instead of leaving the row out
    pr["proposal"].update(disclosure_kk="", disclosure_en="")
    pr["milestones"] = []
    f.write_text(json.dumps({"/api/meta": {"zec_kzt": None, "network": "testnet"},
                             "/api/campaigns/evil-camp": data}), encoding="utf-8")
    out = subprocess.run(["node", str(ROOT / "tests" / "web_render_harness.js"), str(ROOT / "web"), str(f),
                          "#/c/evil-camp"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    page = "\n".join(json.loads(out.stdout)["html"])
    assert "p-coi" in page and "p-milestones" not in page
