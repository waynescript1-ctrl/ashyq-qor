"""Live run 6 on fake wallets (docs/LIVE_RUN_6.md): a club of four members with equal dues votes one member one vote on
three budget lines, ``python -m tools club live`` splits the budget from the chain rows, and the funded line is paid
only with a 2-of-3 FROST authorization of exactly that payout (infra/live.py frost-keygen, frost-sign, spend --frost).

The treasurers here are a pure-Python stand-in for tools/frost (one RedPallas key, signed in Python), so the gate in
infra/live.py and the audit lines are tested without Rust; tests/test_frost_auth.py checks the real signer. The last
tests check the committed record of the live run itself (export, fund file, docs/club/live.json)."""

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from core import audit as core_audit  # noqa: E402
from core import frost_auth as fa  # noqa: E402
from core.governance import tally_all  # noqa: E402
from fake_zecd import World, wallets  # noqa: E402

spec = importlib.util.spec_from_file_location("live_run6_mod", ROOT / "infra" / "live.py")
lm = importlib.util.module_from_spec(spec)
sys.modules["live_run6_mod"] = lm
spec.loader.exec_module(lm)

ZEC = 100_000_000
SLUG = "klub-r6"
LINES = ((7, 200_000), (8, 150_000), (9, 100_000))
VOTES = {7: "yes yes yes yes", 8: "yes yes yes no", 9: "yes no no no"}


# --- a stand-in for the Rust signer: one RedPallas key, the same authorization format ---------------------------------

def _sign(sk: int, msg: bytes, nonce_seed: bytes) -> bytes:
    """RedPallas SpendAuth signature under vk = sk*B (the verification core/frost_auth.py does)."""
    vk = fa.encode_point(fa._mul(sk, fa.BASE))
    r = int.from_bytes(hashlib.sha512(nonce_seed + msg).digest(), "little") % fa.Q
    big_r = fa.encode_point(fa._mul(r, fa.BASE))
    c = int.from_bytes(hashlib.blake2b(big_r + vk + msg, digest_size=64, person=fa.PERSONAL).digest(), "little") % fa.Q
    return big_r + ((r + c * sk) % fa.Q).to_bytes(32, "little")


class FakeTreasurers:
    """Shares are not split here: the folder holds one test key (only the fake does this, and only in tmp_path)."""

    def __init__(self, binary, n=3, t=2, folder=None):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        g = self.dir / "group.json"
        if not g.exists():
            sk = int.from_bytes(hashlib.sha256(str(self.dir).encode()).digest(), "little") % fa.Q
            g.write_text(json.dumps({"format": "ashyq-frost-group/1", "ciphersuite": "FROST(Pallas, BLAKE2b-512)",
                                     "keygen": "fake", "threshold": t, "n": n,
                                     "group_vk": fa.encode_point(fa._mul(sk, fa.BASE)).hex(), "verifying_shares": {},
                                     "test_only_sk": sk}))
            for i in range(1, n + 1):
                (self.dir / f"share-{i}.json").write_text("{}")
        self.group = json.loads(g.read_text())

    def public_group(self):
        return {k: self.group[k] for k in ("format", "ciphersuite", "keygen", "threshold", "n", "group_vk",
                                            "verifying_shares")}

    def _auth(self, sk, spend, signers):
        alpha = int.from_bytes(hashlib.sha256(b"alpha" + spend.message()).digest(), "little") % fa.Q
        sig = _sign((sk + alpha) % fa.Q, spend.message(), b"nonce")
        return {"format": fa.AUTH_FORMAT, "group_vk": self.group["group_vk"], "signers": list(signers),
                "message_hex": spend.message().hex(), "randomizer": alpha.to_bytes(32, "little").hex(),
                "signature": sig.hex()}

    def sign(self, spend, signers):
        signers = list(signers)
        if len(signers) < self.group["threshold"]:
            raise fa.PayoutRefused([f"{len(signers)} signers, {self.group['threshold']} needed"])
        return self._auth(self.group["test_only_sk"], spend, signers)

    def lone(self, spend, signer):  # one share alone: a key that is not the group key
        return self._auth(self.group["test_only_sk"] + signer, spend, [signer])

    def close(self):
        pass


@pytest.fixture
def fake_signer(monkeypatch):
    monkeypatch.setattr(fa, "Treasurers", FakeTreasurers)
    monkeypatch.setattr(fa, "build_signer", lambda quiet=True: Path("fake-signer"))


# --- the run on fake wallets ----------------------------------------------------------------------------------------

def make(tmp_path, world):
    fund = tmp_path / "fund.json"
    shutil.copy(ROOT / "infra" / "fund2.json", fund)
    doc = json.loads(fund.read_text(encoding="utf-8"))
    doc["campaigns"].append({"slug": SLUG, "title_kk": "k", "title_ru": "r", "title_en": "Club", "address": "auto",
                             "goal_zat": 1_000_000})
    doc["drafts"] = [{"id": pid, "campaign_slug": SLUG, "title_kk": f"t{pid}", "title_ru": f"t{pid}",
                      "title_en": f"line {pid}", "amount_zat": amt, "recipient": f"shop {pid}"} for pid, amt in LINES]
    doc["club"] = {"slug": SLUG, "budget_bps": 7500, "members": {}}
    fund.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out: list[str] = []
    lv = lm.Live(wallets(world), lm.NETS["testnet"], fund_file=fund, state_file=tmp_path / "secrets" / "s.json",
                 record_file=tmp_path / "R.md", api=None, mine=world.mine, out=out.append, sleep=lambda s: None,
                 poll=0, timeout=3)
    return lv, out


def run(lv, *argv):
    return lm.main(list(argv), live=lv)


def spends(lv):
    return [t for t in lv.ledger() if t.direction == "out" and "|OUT|" in t.memo_raw]


def club_round(tmp_path):
    world = World()
    world.credit("donor", ZEC)
    world.credit("fund", ZEC // 10)
    lv, out = make(tmp_path, world)
    for d in "ABCD":
        assert run(lv, "donate", "--donor", d, "--amount", "0.001", "--slug", SLUG) == 0
    world.mine(10)
    for pid, _ in LINES:
        assert run(lv, "propose", "--draft", str(pid), "--blocks", "60") == 0
    for pid, choices in VOTES.items():
        for d, c in zip("ABCD", choices.split()):
            assert run(lv, "vote", "--donor", d, "--proposal", str(pid), "--choice", c) == 0
    return world, lv, out


def test_payout_needs_two_of_three_and_refusals_send_nothing(tmp_path, fake_signer):
    world, lv, out = club_round(tmp_path)
    folder = tmp_path / "secrets" / "frost"
    assert run(lv, "frost-keygen", "--dir", str(folder), "--campaign", SLUG) == 0
    rec = lv.load_fund()["frost"]
    assert rec["campaigns"] == [SLUG] and rec["authorizations"] == [] and "test_only_sk" not in rec["group"]
    assert run(lv, "frost-keygen", "--dir", str(folder), "--campaign", SLUG) == 2  # one group per fund file
    a12 = tmp_path / "a12.json"

    # treasurers sign only an approved, final proposal
    out.clear()
    assert run(lv, "frost-sign", "--proposal", "7", "--signers", "1,2", "--dir", str(folder), "--out", str(a12)) == 2
    assert any("approved, final" in x for x in out) and not a12.exists()
    world.mine(max(0, lv.proposal(9).deadline_height - lv.tip()) + 11)

    # without an authorization, and with --force, nothing is sent
    for extra in ((), ("--force",)):
        out.clear()
        assert run(lv, "spend", "--proposal", "7", "--receipt", "invoice 61", *extra) == 2
        assert any("no FROST authorization" in x for x in out)
    # one treasurer: the signer refuses; what one share signs alone is refused by spend
    assert run(lv, "frost-sign", "--proposal", "7", "--signers", "1", "--dir", str(folder), "--out", str(a12)) == 2
    lone = tmp_path / "lone.json"
    assert run(lv, "frost-sign", "--proposal", "7", "--signers", "1", "--lone", "--dir", str(folder),
               "--out", str(lone)) == 0
    out.clear()
    assert run(lv, "spend", "--proposal", "7", "--receipt", "invoice 61", "--frost", str(lone)) == 2
    assert any("signed by 1 of 3 treasurers, 2 needed" in x and "does not verify" in x for x in out)
    # two treasurers sign 150000 zat; a spend of another amount is refused
    assert run(lv, "frost-sign", "--proposal", "7", "--signers", "1,2", "--dir", str(folder), "--out", str(a12)) == 0
    out.clear()
    assert run(lv, "spend", "--proposal", "7", "--receipt", "invoice 61", "--amount-zat", "140000",
               "--frost", str(a12)) == 2
    assert any("amount_zat 150000 != 140000" in x for x in out)
    # an authorization of P7 does not pay P8
    out.clear()
    assert run(lv, "spend", "--proposal", "8", "--receipt", "x", "--amount-zat", "100000", "--frost", str(a12)) == 2
    assert any("proposal P7 != P8" in x for x in out)
    assert not spends(lv)

    # the payout: exactly the authorized amount, the receipt names the authorization, the record keeps it
    assert run(lv, "spend", "--proposal", "7", "--receipt", "invoice 61", "--frost", str(a12)) == 0
    [paid] = spends(lv)
    auth = json.loads(a12.read_text())
    [step] = [x for x in json.loads(lv.state_file.read_text(encoding="utf-8"))["steps"] if x["step"] == "spend"]
    assert step["amount_zat"] == 150_000 and step["frost"] == fa.auth_id(auth)
    assert paid.memo_raw.endswith(f"invoice 61 {fa.auth_word(auth)}")
    assert [fa.auth_id(x) for x in lv.load_fund()["frost"]["authorizations"]] == [fa.auth_id(auth)]
    # the same authorization pays once
    out.clear()
    assert run(lv, "spend", "--proposal", "7", "--receipt", "again", "--amount-zat", "30000", "--frost", str(a12)) == 2
    assert any("already paid a payout" in x for x in out) and len(spends(lv)) == 1

    # the audit puts the authorization next to the payout txid
    fr = lv.load_fund()["frost"]
    lines = fa.audit_lines(lv.ledger(), lv.slugs(), lv.proposals(), lv.tip(), fr, network="testnet")
    [(name, ok, detail)] = lines
    assert ok and paid.txid in detail and fa.auth_word(auth) in detail and "by 2 of 3 treasurers (1, 2)" in detail
    assert "150000 zat + fee 10000" in detail  # the chain row is the payment plus the fee
    bad = fa.audit_lines(lv.ledger(), lv.slugs(), lv.proposals(), lv.tip(), {**fr, "authorizations": []},
                         network="testnet")
    assert not bad[0][1] and "no such authorization was published" in bad[0][2]
    assert core_audit.audit(lv.ledger(), lv.slugs(), lv.proposals(), lv.tip(), require_anchor=True).ok


def test_spend_without_a_frost_record_is_unchanged(tmp_path):
    world, lv, out = club_round(tmp_path)
    world.mine(max(0, lv.proposal(9).deadline_height - lv.tip()) + 11)
    assert run(lv, "spend", "--proposal", "7", "--receipt", "x", "--frost", str(tmp_path / "none.json")) == 2
    assert run(lv, "spend", "--proposal", "7", "--receipt", "invoice 61") == 0
    assert "FROST" not in spends(lv)[0].memo_raw


def test_shares_never_go_into_the_repository(tmp_path, fake_signer):
    world, lv, out = club_round(tmp_path)
    out.clear()
    assert run(lv, "frost-keygen", "--dir", str(ROOT / "docs" / "frost-shares"), "--campaign", SLUG) == 2
    assert any("infra/secrets" in x for x in out) and not (ROOT / "docs" / "frost-shares").exists()


def test_club_live_splits_the_budget_from_the_chain(tmp_path, fake_signer):
    from tools.club import live_json

    world, lv, out = club_round(tmp_path)
    folder = tmp_path / "secrets" / "frost"
    assert run(lv, "frost-keygen", "--dir", str(folder), "--campaign", SLUG) == 0
    world.mine(max(0, lv.proposal(9).deadline_height - lv.tip()) + 11)
    a12 = tmp_path / "a.json"
    assert run(lv, "frost-sign", "--proposal", "7", "--signers", "2,3", "--dir", str(folder), "--out", str(a12)) == 0
    assert run(lv, "spend", "--proposal", "7", "--receipt", "invoice 61", "--frost", str(a12)) == 0
    world.mine(2)
    export = tmp_path / "export.json"
    export.write_bytes(core_audit.canonical_json(core_audit.export_doc(lv.ledger(), lv.tip(), lv.slugs(),
                                                                       lv.proposals(), "testnet")))
    d = live_json(lv.fund_file, export)
    assert d["demo"] is False and d["equal_dues"] and d["raised_zat"] == 400_000 and d["budget_zat"] == 300_000
    assert [(p["id"], p["yes_heads"], p["no_heads"], p["status"], p["heads_status"]) for p in d["proposals"]] == [
        (7, 4, 0, "approved", "approved"), (8, 3, 1, "approved", "approved"), (9, 1, 3, "rejected", "rejected")]
    res = {r["id"]: r["result"] for r in d["allocation_heads"]["rows"]}
    assert res == {7: "funded", 8: "does_not_fit", 9: "not_approved"}
    assert {r["id"]: r["result"] for r in d["allocation"]["rows"]} == res  # equal dues: both counts agree
    [po] = d["payouts"]
    assert po["proposal"] == 7 and po["frost"]["ok"] and po["frost"]["signers"] == [2, 3]
    assert len(d["ballots"]) == 12 and all(b["status"] == "counted" and len(b["txid"]) == 64 for b in d["ballots"])
    assert d["audit"]["passed"] == d["audit"]["checks"]


def test_api_serves_the_live_round_first_and_keeps_the_demo(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as am
    from api.backend import Settings

    live = tmp_path / "live.json"
    live.write_text(json.dumps({"demo": False, "run": "live run 6"}), encoding="utf-8")
    monkeypatch.setattr(am, "CLUB_LIVE", live)
    with TestClient(am.create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False),
                                  run_sync_loop=False)) as c:
        assert c.get("/api/club").json()["demo"] is False
        assert c.get("/api/club/demo").json()["demo"] is True
        monkeypatch.setattr(am, "CLUB_LIVE", tmp_path / "missing.json")
        assert c.get("/api/club").json()["demo"] is True


# --- the committed record of the live run ---------------------------------------------------------------------------

RUN_FUND = ROOT / "docs" / "runs" / "live-run-6.fund.json"
RUN_EXPORT = ROOT / "docs" / "runs" / "live-run-6.export.json"
needs_run = pytest.mark.skipif(not RUN_EXPORT.exists(), reason="live run 6 export not committed yet")


@needs_run
def test_live_page_is_recomputed_from_the_committed_export():
    from tools.club import LIVE_PAGE, live_json

    d = live_json(RUN_FUND, RUN_EXPORT)
    assert json.loads(LIVE_PAGE.read_text(encoding="utf-8")) == d
    assert d["equal_dues"] and len(d["members"]) == 4 and d["audit"]["passed"] == d["audit"]["checks"]
    assert [p["frost"]["ok"] for p in d["payouts"]] == [True]


@needs_run
def test_committed_audit_passes_with_the_frost_lines(capsys):
    rc = core_audit.main(["verify", "--from-export", str(RUN_EXPORT), "--require-anchor", "--frost", str(RUN_FUND)])
    text = capsys.readouterr().out
    assert rc == 0 and "payout authorized by FROST 2 of 3" in text and "FAIL" not in text


@needs_run
def test_committed_fund_file_holds_no_secret():
    raw = RUN_FUND.read_text(encoding="utf-8")
    assert "test_only_sk" not in raw and "signing_share" not in raw
    group = json.loads(raw)["frost"]["group"]
    assert set(group) == {"format", "ciphersuite", "keygen", "threshold", "n", "group_vk", "verifying_shares"}
