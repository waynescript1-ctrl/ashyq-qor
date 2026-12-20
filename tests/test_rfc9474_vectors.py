"""RSABSSA (RFC 9474) in core/blindsig.py: the RFC's four test vectors byte for byte, and the protocol's own checks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import blindsig as bs

VECTORS = json.loads((Path(__file__).parent / "data" / "rfc9474_vectors.json").read_text())["vectors"]
IDS = [v["name"] for v in VECTORS]


def _key(v):
    h = lambda k: int(v[k], 16)  # noqa: E731
    return bs.PrivateKey(h("n"), h("e"), h("d"), h("p"), h("q"))


def test_four_vectors_present():
    assert IDS == ["RSABSSA-SHA384-PSS-Randomized", "RSABSSA-SHA384-PSSZERO-Randomized",
                   "RSABSSA-SHA384-PSS-Deterministic", "RSABSSA-SHA384-PSSZERO-Deterministic"]


@pytest.mark.parametrize("v", VECTORS, ids=IDS)
def test_rfc9474_vector(v):
    sk = _key(v)
    pk = sk.public
    assert sk.p * sk.q == sk.n
    msg, prefix = bytes.fromhex(v["msg"]), bytes.fromhex(v["msg_prefix"])
    prepared = bs.prepare(msg, prefix) if prefix else msg
    assert prepared.hex() == v["prepared_msg"]
    salt = bytes.fromhex(v["salt"])
    assert bs.emsa_pss_encode(prepared, pk.n.bit_length() - 1, salt).hex() == v["encoded_msg"]
    inv = int(v["inv"], 16)
    r = pow(inv, -1, pk.n)  # the vectors give inv = r^-1 mod n
    blinded, inv2 = bs.blind(pk, prepared, salt=salt, r=r, salt_len=len(salt))
    assert inv2 == inv
    assert blinded.hex() == v["blinded_msg"]
    blind_sig = bs.blind_sign(sk, blinded)
    assert blind_sig.hex() == v["blind_sig"]
    sig = bs.finalize(pk, prepared, blind_sig, inv, salt_len=len(salt))
    assert sig.hex() == v["sig"]
    assert bs.verify(pk, prepared, sig, len(salt))
    assert not bs.verify(pk, prepared + b"x", sig, len(salt))


def test_blind_sign_without_crt_gives_the_same_signature():
    v = VECTORS[0]
    sk = _key(v)
    plain = bs.PrivateKey(sk.n, sk.e, sk.d)
    blinded = bytes.fromhex(v["blinded_msg"])
    assert bs.blind_sign(plain, blinded) == bs.blind_sign(sk, blinded)


@pytest.fixture(scope="module")
def small_key():
    return bs.generate(1024)


def test_round_trip_random_and_unlinkable(small_key):
    pk = small_key.public
    m = bs.prepare(b"token")
    b1, inv1 = bs.blind(pk, m)
    b2, inv2 = bs.blind(pk, m)
    assert b1 != b2  # the same message blinds to unrelated values
    s1 = bs.finalize(pk, m, bs.blind_sign(small_key, b1), inv1)
    s2 = bs.finalize(pk, m, bs.blind_sign(small_key, b2), inv2)
    assert bs.verify(pk, m, s1) and bs.verify(pk, m, s2)
    assert s1 != s2  # randomized salt


def test_finalize_rejects_a_wrong_blind_signature(small_key):
    pk = small_key.public
    m = bs.prepare(b"token")
    b, inv = bs.blind(pk, m)
    other = bs.generate(1024)
    with pytest.raises(bs.BlindSigError):
        bs.finalize(pk, m, bs.blind_sign(other, b), inv)


def test_forged_and_tampered_signatures_fail(small_key):
    pk = small_key.public
    m = bs.prepare(b"token")
    b, inv = bs.blind(pk, m)
    sig = bs.finalize(pk, m, bs.blind_sign(small_key, b), inv)
    bad = bytearray(sig)
    bad[-1] ^= 1
    assert not bs.verify(pk, m, bytes(bad))
    assert not bs.verify(pk, m, b"\x00" * pk.modulus_len)
    assert not bs.verify(pk, m, sig[:-1])
    assert not bs.verify(pk, m, bs.i2osp(pk.n, pk.modulus_len))  # out of range
    # a raw RSA signature over the message (no PSS encoding) is not a valid signature
    raw = bs.i2osp(pow(bs.os2ip(m[:16]), small_key.d, pk.n), pk.modulus_len)
    assert not bs.verify(pk, m, raw)


def test_key_serialisation(small_key):
    pk = small_key.public
    assert bs.PublicKey.from_dict(pk.to_dict()) == pk
    assert bs.PrivateKey.from_dict(small_key.to_dict()) == small_key
    assert len(pk.key_id()) == 64
    with pytest.raises(bs.BlindSigError):
        bs.PublicKey.from_dict({**pk.to_dict(), "variant": "RSA-FDH"})


def test_bad_inputs(small_key):
    pk = small_key.public
    with pytest.raises(bs.BlindSigError):
        bs.prepare(b"x", b"short")
    with pytest.raises(bs.BlindSigError):
        bs.blind_sign(small_key, b"\x01" * 3)
    with pytest.raises(bs.BlindSigError):
        bs.blind_sign(small_key, bs.i2osp(pk.n, pk.modulus_len))
    with pytest.raises(bs.BlindSigError):
        bs.generate(512)
