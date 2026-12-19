"""2-of-3 FROST authorization of payouts (core/frost_auth.py, tools/frost, docs/FROST.md).

The first part needs no Rust: the pure-Python RedPallas check against FIXTURE, an authorization the Rust
signer made (public data only; its shares were in a temporary folder and are gone). Regenerate it with
``Treasurers(build_signer())``: ``sign(spend, [1, 3])`` and ``lone(spend, 2)`` over FIXTURE's spend.

The second part builds and runs the signer (``cargo build --release --locked`` in tools/frost) and skips when
cargo is not installed.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import frost_auth as fa

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "frost" / "authorization.json"


@pytest.fixture(scope="module")
def fx():
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return doc, fa.Spend(**doc["spend"])


def test_pallas_basepoint_and_encoding_round_trip():
    assert fa.BASE is not None and fa.encode_point(fa.BASE) == fa.SPENDAUTH_BASEPOINT
    two = fa._add(fa.BASE, fa.BASE)
    assert fa.decode_point(fa.encode_point(two)) == two
    assert fa._mul(fa.Q, fa.BASE) is None  # prime order
    with pytest.raises(ValueError):
        fa.decode_point(b"\xff" * 32)


def test_fixture_holds_no_secret_share(fx):
    doc, _ = fx
    text = FIXTURE.read_text(encoding="utf-8")
    assert "secret_share" not in text and set(doc["group"]) >= {"group_vk", "threshold", "n", "verifying_shares"}
    assert (doc["group"]["threshold"], doc["group"]["n"], doc["group"]["keygen"]) == (2, 3, "dkg")


def test_rust_frost_signature_verifies_in_python(fx):
    doc, sp = fx
    a = doc["auth_2_of_3"]
    rk = fa.randomize_key(bytes.fromhex(a["group_vk"]), bytes.fromhex(a["randomizer"]))
    assert rk.hex() == a["randomized_vk"]
    assert fa.verify_redpallas(rk, sp.message(), bytes.fromhex(a["signature"]))
    chk = fa.check_authorization(a, doc["group"], sp)
    assert chk.ok and chk.signers == [1, 3] and chk.label() == "authorized by 2 of 3 treasurers (1, 3)"


def test_one_signer_is_refused_even_if_it_claims_two(fx):
    doc, sp = fx
    lone = doc["auth_one_share"]
    assert not fa.check_authorization(lone, doc["group"], sp).ok
    forged = dict(lone, signers=[1, 2])  # the list is a claim; the signature is the proof
    chk = fa.check_authorization(forged, doc["group"], sp)
    assert not chk.ok and chk.reasons == ["the signature does not verify under the group key"]


@pytest.mark.parametrize("change, word", [
    ({"amount_zat": 3_000_001}, "amount_zat 3000000 != 3000001"),
    ({"recipient": "utest1-someone-else"}, "recipient utest1-fixture-recipient != utest1-someone-else"),
    ({"proposal_id": 2}, "proposal P1 != P2"),
    ({"milestone": 2}, "milestone M1 != M2"),
    ({"fund": "other-fund"}, "fund student-club != other-fund"),
    ({"network": "mainnet"}, "network testnet != mainnet"),
    ({"decision": "1" * 64}, "decision 000000000000… != 111111111111…"),
])
def test_any_other_spend_is_refused(fx, change, word):
    doc, sp = fx
    other = fa.Spend(**{**doc["spend"], **change})
    chk = fa.check_authorization(doc["auth_2_of_3"], doc["group"], other)
    assert not chk.ok and word in chk.reasons[0]
    assert "the signature does not verify under the group key" in chk.reasons


def test_other_group_key_and_reuse_are_refused(fx):
    doc, sp = fx
    a = doc["auth_2_of_3"]
    other = dict(doc["group"], group_vk=fa.encode_point(fa.BASE).hex())
    assert "signed under another group key than the fund publishes" in fa.check_authorization(a, other, sp).reasons
    chk = fa.check_authorization(a, doc["group"], sp, used=[fa.auth_id(a)])
    assert chk.reasons == [f"authorization {fa.auth_id(a)} already paid a payout"]
    assert fa.check_authorization(None, doc["group"], sp).reasons == ["no FROST authorization"]
    bad_sig = dict(a, signature=a["signature"][:-2] + ("00" if a["signature"][-2:] != "00" else "01"))
    assert not fa.check_authorization(bad_sig, doc["group"], sp).ok


def _tally(status="approved", finalized=True):
    p = SimpleNamespace(id=1, campaign_slug="student-club", deadline_height=100, recipient="grantee-1")
    t = SimpleNamespace(status=status, finalized=finalized, yes_zat=5, no_zat=1, abstain_zat=0,
                        anchor={"txid": "ab" * 32}, proposal=p)
    return p, t


def test_gate_refuses_a_proposal_that_did_not_pass(fx, monkeypatch):
    doc, _ = fx
    monkeypatch.setattr("core.governance.proposal_digest", lambda p: "d" * 64)
    for status, final, why in (("rejected", True, "P1 is rejected, not approved"),
                               ("approved", False, "P1 is approved but not final"),
                               ("vetoed", True, "P1 is vetoed, not approved")):
        p, t = _tally(status, final)
        with pytest.raises(fa.PayoutRefused) as e:
            fa.require_payout_authorization(doc["auth_2_of_3"], doc["group"], network="testnet", proposal=p,
                                            tally=t, amount_zat=1, recipient="x", milestone=None)
        assert e.value.reasons[0] == why


def test_decision_digest_changes_with_the_tally(monkeypatch):
    monkeypatch.setattr("core.governance.proposal_digest", lambda p: "d" * 64)
    p, t = _tally()
    d = fa.decision_digest(p, t)
    assert len(d) == 64 and d == fa.decision_digest(p, t)
    assert d != fa.decision_digest(p, SimpleNamespace(**{**vars(t), "yes_zat": 6}))
    assert d != fa.decision_digest(p, SimpleNamespace(**{**vars(t), "status": "vetoed"}))


def test_auth_word_in_a_receipt():
    a = {"signature": "00" * 64}
    w = fa.auth_word(a)
    assert w == "FROST:" + hashlib.sha256(bytes(64)).hexdigest()[:16]
    assert fa.parse_auth_word(f"grant P1 M1 {w}") == fa.auth_id(a)
    assert fa.parse_auth_word(f"M1|{w}") == fa.auth_id(a)
    assert fa.parse_auth_word(f"grant {w}x") is None and fa.parse_auth_word("grant P1") is None


def test_message_is_one_line_per_field():
    sp = fa.Spend("testnet", "f", 1, 5, "addr", "e" * 64)
    assert sp.message().decode().splitlines() == [
        "ashyq-qor payout authorization v1", "network: testnet", "fund: f", "proposal: P1", "milestone: -",
        "amount_zat: 5", "recipient: addr", f"decision: {'e' * 64}"]
    with pytest.raises(ValueError):
        fa.Spend("testnet", "f", 1, 5, "addr\nx", "e" * 64).message()


def test_cargo_lock_pins_the_zf_crates():
    lock = (ROOT / "tools" / "frost" / "Cargo.lock").read_text(encoding="utf-8")
    for name, ver in (("reddsa", "0.5.1"), ("frost-core", "0.6.0"), ("frost-rerandomized", "0.6.0")):
        assert f'name = "{name}"\nversion = "{ver}"' in lock.replace("\r\n", "\n")


# ---- with the Rust signer -------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def signer():
    if fa.signer_binary() is None and fa.find_cargo() is None:
        pytest.skip("cargo not installed: the FROST signer in tools/frost is not built")
    return fa.build_signer()


@pytest.fixture(scope="module")
def ccf_round(signer):
    from tools.club import CcfRound

    lines: list[str] = []
    with fa.Treasurers(signer) as tr:
        r = CcfRound("en", lines.append, tr)
        res = r.run()
        from tools.frost_cmd import attempts

        yield r, res, lines, attempts(r)


def test_keygen_writes_one_share_per_treasurer_and_a_public_group(signer, tmp_path):
    r = subprocess.run([str(signer), "keygen", "--dir", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in tmp_path.iterdir()) == ["group.json", "share-1.json", "share-2.json", "share-3.json"]
    g = json.loads((tmp_path / "group.json").read_text())
    assert "secret" not in json.dumps(g) and (g["threshold"], g["n"], g["keygen"]) == (2, 3, "dkg")
    shares = [json.loads((tmp_path / f"share-{i}.json").read_text()) for i in (1, 2, 3)]
    assert len({s["secret_share"] for s in shares}) == 3 and {s["group_vk"] for s in shares} == {g["group_vk"]}


def test_rust_and_python_agree(signer, tmp_path):
    with fa.Treasurers(signer) as tr:
        sp = fa.Spend("testnet", "f", 7, 12345, "utest1x", secrets.token_hex(32), 2)
        a = tr.sign(sp, [2, 3])
        assert fa.check_authorization(a, tr.public_group(), sp).ok
        (tmp_path / "a.json").write_text(json.dumps(a))
        for msg, want in ((sp.message(), 0), (sp.message() + b" ", 1)):
            (tmp_path / "m").write_bytes(msg)
            r = subprocess.run([str(signer), "verify", "--auth", str(tmp_path / "a.json"), "--message-file",
                                str(tmp_path / "m")], capture_output=True, text=True)
            assert r.returncode == want and json.loads(r.stdout)["randomized_vk"] == a["randomized_vk"]
        with pytest.raises(fa.PayoutRefused, match="1 signer"):
            tr.sign(sp, [1])
        assert basepoint(signer) == fa.SPENDAUTH_BASEPOINT.hex()


def basepoint(signer) -> str:
    return subprocess.run([str(signer), "basepoint"], capture_output=True, text=True).stdout.strip()


def test_ccf_round_pays_only_with_two_of_three(ccf_round):
    r, res, lines, _ = ccf_round
    assert res["ok"] and res["passed"] == res["checks"] == 24
    rows = res["frost"]
    assert [(x["proposal_id"], x["milestone"], x["ok"]) for x in rows] == [(1, 1, True), (1, 2, True), (4, 1, True)]
    assert [x["signers"] for x in rows] == [[1, 2], [2, 3], [1, 3]]
    assert all(len(x["auth_id"]) == 16 for x in rows)
    text = "\n".join(lines)
    assert "FROST 3/3" in text and "signed by the fund's one key" in text
    notes = [s["note"] for t in r.tallies().values() for s in t.spends]
    assert all(fa.parse_auth_word(n) for n in notes)


def test_payout_check_refuses_every_wrong_attempt(ccf_round):
    *_, tried = ccf_round
    got = {what: allowed for what, allowed, _ in tried}
    assert got == {
        "one treasurer asks the signer": False,
        "one treasurer signs alone": False,
        "2 of 3 signed, the payout is 0.01 ZEC more": False,
        "2 of 3 signed, another recipient": False,
        "P4's authorization presented for P1": False,
        "P1 M1's authorization used a second time": False,
        "2 of 3 signed P2, but P2 was vetoed": False,
        "2 of 3 signed exactly P4 M2": True,
    }


def test_audit_flags_a_payout_without_authorization(ccf_round):
    r, *_ = ccf_round
    tallies = r.tallies()
    group = {"threshold": 2, "n": 3, "group_vk": r.auths[0]["group_vk"]}
    rows = fa.audit_payouts(tallies, r.auths[:1], group, network="mock")
    assert [x["ok"] for x in rows] == [True, False, False]
    assert rows[1]["reasons"][0].startswith("FROST:") and "no such authorization" in rows[1]["reasons"][0]
    # one authorization pays once: the same one listed twice still covers only its own payout
    assert [x["ok"] for x in fa.audit_payouts(tallies, r.auths[:1] * 2, group, network="mock")] == [True, False, False]


def test_key_folder_is_deleted_after_the_run(signer):
    with fa.Treasurers(signer) as tr:
        folder = tr.dir
        assert (folder / "share-1.json").exists()
    assert not folder.exists()


def test_no_key_material_is_tracked():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert not [p for p in tracked if Path(p).name.startswith("share-") and p.endswith(".json")]
    assert not [p for p in tracked if p.startswith("tools/frost/target/")]
