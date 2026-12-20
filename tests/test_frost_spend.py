"""The committed testnet spends signed 2 of 3 with FROST (docs/FROST.md), checked offline."""

import json

import pytest

from core.frost_spend import check_all, check_receipt, raw_for, receipts


def _load(p):
    return json.loads(p.read_text(encoding="utf-8")), bytes.fromhex(raw_for(p).read_text(encoding="ascii").strip())


def test_committed_spends_are_signed_by_the_group():
    assert receipts(), "no committed FROST spend receipt"
    good, total, _ = check_all()
    assert total >= 1 and good == total


def test_two_different_signer_pairs():
    by_group: dict[str, list[tuple]] = {}
    for p in receipts():
        r = json.loads(p.read_text(encoding="utf-8"))
        by_group.setdefault(r["group_key_ak"], []).append(tuple(r["signers"]))
    for pairs in by_group.values():
        assert all(len(s) == 2 for s in pairs)
        assert len(set(pairs)) == len(pairs)  # within one group, each spend by a different pair
    assert any(len(pairs) >= 2 for pairs in by_group.values())


@pytest.mark.parametrize("field", ["alpha", "signature", "sighash"])
def test_a_changed_byte_fails(field):
    r, raw = _load(receipts()[0])
    sp = r["spends"][0]
    b = bytearray.fromhex(sp[field])
    b[1] ^= 1
    sp[field] = b.hex()
    assert not any(ok for ok, _ in check_receipt(r, raw))


def test_another_group_key_fails():
    from core.frost_auth import SPENDAUTH_BASEPOINT

    r, raw = _load(receipts()[0])
    r["group_key_ak"] = SPENDAUTH_BASEPOINT.hex()  # a valid key that is not the treasurers' group key
    assert not any(ok for ok, _ in check_receipt(r, raw))


def test_signature_must_be_in_the_mined_transaction():
    r, raw = _load(receipts()[0])
    sig = bytes.fromhex(r["spends"][0]["signature"])
    assert not any(ok for ok, _ in check_receipt(r, raw.replace(sig, bytes(64))))


def test_no_spend_is_no_pass():
    r, raw = _load(receipts()[0])
    r["spends"] = []
    assert check_receipt(r, raw) == [(False, "the receipt lists no spend")]


def test_receipts_hold_no_secret():
    for p in receipts():
        text = p.read_text(encoding="utf-8")
        for word in ("key_package", "signing_share", "viewing_seed", "secret"):
            assert word not in text, f"{p.name} contains {word}"
