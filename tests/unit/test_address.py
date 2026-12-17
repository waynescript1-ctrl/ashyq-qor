import pytest

from core import bech32
from core.address import (
    AddressError,
    b58check_encode,
    classify,
    classify_viewing_key,
    is_valid,
    require_memo_capable,
)
from core.chain_mock import demo_address
from tests.unit.conftest import SAPLING_TEST, T_TEST


def test_sapling_testnet_from_zip321():
    info = classify(SAPLING_TEST)
    assert (info.kind, info.network, info.supports_memo) == ("sapling", "test", True)


def test_transparent_testnet_from_zip321():
    info = classify(T_TEST)
    assert (info.kind, info.network, info.supports_memo, info.detail) == ("transparent", "test", False, "p2pkh")


@pytest.mark.parametrize(
    "prefix,network,script",
    [("1cb8", "main", "p2pkh"), ("1cbd", "main", "p2sh"), ("1d25", "test", "p2pkh"), ("1cba", "test", "p2sh")],
)
def test_transparent_prefixes(prefix, network, script):
    a = b58check_encode(bytes.fromhex(prefix) + bytes(range(20)))
    info = classify(a)
    assert (info.network, info.detail) == (network, script)
    assert a[:2] in ("t1", "t3", "tm", "t2")


def test_transparent_bad_checksum():
    bad = T_TEST[:-1] + ("A" if T_TEST[-1] != "A" else "B")
    with pytest.raises(AddressError, match="checksum"):
        classify(bad)


def test_transparent_wrong_length_and_prefix():
    with pytest.raises(AddressError, match="20 bytes"):
        classify(b58check_encode(bytes.fromhex("1d25") + bytes(19)))
    with pytest.raises(AddressError, match="prefix"):
        classify(b58check_encode(bytes.fromhex("1d26") + bytes(20)))


def test_sprout_rejected():
    with pytest.raises(AddressError, match="Sprout"):
        classify(b58check_encode(bytes.fromhex("169a") + bytes(64)))
    with pytest.raises(AddressError, match="Sprout"):
        classify(b58check_encode(bytes.fromhex("16b6") + bytes(64)))


def test_unified_roundtrip_and_networks():
    for hrp, net in [("u", "main"), ("utest", "test"), ("uregtest", "regtest")]:
        a = bech32.encode(hrp, bytes(range(64)), bech32.Encoding.BECH32M)
        info = classify(a)
        assert (info.kind, info.network, info.supports_memo) == ("unified", net, True)
    assert classify(demo_address("x")).kind == "unified"


def test_unified_uppercase_accepted():
    a = demo_address("x").upper()
    assert classify(a).kind == "unified"


def test_unified_wrong_variant_and_short():
    with pytest.raises(AddressError, match="variant"):
        classify(bech32.encode("utest", bytes(64), bech32.Encoding.BECH32))
    with pytest.raises(AddressError, match="length"):
        classify(bech32.encode("utest", bytes(10), bech32.Encoding.BECH32M))


def test_unified_example_from_zip321_has_bad_checksum():
    # the illustrative UAs in ZIP 321 are not real; we must not accept them
    fake = "utest1qpsw0d7s6e5t7dv8x8yyw5e4v4jh8p5kux6g5v4kthh0nngwh2c5ue2x8p3wxy7qs" + "q" * 66 + "7egr7p"
    assert not is_valid(fake)


def test_sapling_wrong_length():
    with pytest.raises(AddressError, match="43 bytes"):
        classify(bech32.encode("ztestsapling", bytes(42), bech32.Encoding.BECH32))


def test_tex_address_no_memo():
    a = bech32.encode("textest", bytes(20), bech32.Encoding.BECH32M)
    info = classify(a)
    assert info.kind == "tex" and not info.supports_memo
    with pytest.raises(AddressError, match="cannot receive memos"):
        require_memo_capable(a)
    with pytest.raises(AddressError, match="20 bytes"):
        classify(bech32.encode("tex", bytes(21), bech32.Encoding.BECH32M))


def test_require_memo_capable():
    assert require_memo_capable(SAPLING_TEST, "test").kind == "sapling"
    with pytest.raises(AddressError, match="cannot receive memos"):
        require_memo_capable(T_TEST)
    with pytest.raises(AddressError, match="expected mainnet"):
        require_memo_capable(SAPLING_TEST, "main")


@pytest.mark.parametrize(
    "bad,msg",
    [
        ("", "empty"),
        (" " + T_TEST, "whitespace"),
        ("zs1-abc", "letters and digits"),
        ("ąbc", "letters and digits"),
        ("x" * 9000, "too long"),
        ("hello123", "unrecognised"),
        (SAPLING_TEST[:-1] + "q", "checksum"),
    ],
)
def test_invalid_addresses(bad, msg):
    with pytest.raises(AddressError, match=msg):
        classify(bad)
    assert not is_valid(bad)


def test_is_valid_network_filter():
    assert is_valid(SAPLING_TEST)
    assert is_valid(SAPLING_TEST, "test")
    assert not is_valid(SAPLING_TEST, "main")


def test_viewing_keys():
    k = bech32.encode("uviewtest", bytes(100), bech32.Encoding.BECH32M)
    vk = classify_viewing_key(k)
    assert (vk.kind, vk.network) == ("ufvk", "test")
    with pytest.raises(AddressError, match="viewing key"):
        classify(k)
    with pytest.raises(AddressError, match="unknown viewing key prefix"):
        classify_viewing_key(demo_address("x"))
    with pytest.raises(AddressError, match="invalid viewing key"):
        classify_viewing_key(k[:-1] + "q")
    with pytest.raises(AddressError, match="empty"):
        classify_viewing_key("")


def test_bech32_errors():
    with pytest.raises(bech32.Bech32Error, match="mixed case"):
        bech32.decode("Utest1qqqqqqqq")
    with pytest.raises(bech32.Bech32Error, match="invalid character"):
        bech32.decode("a b1qqqqqq")
    with pytest.raises(bech32.Bech32Error, match="separator"):
        bech32.decode("qqqqqqqqq")
    with pytest.raises(bech32.Bech32Error, match="data character"):
        bech32.decode("a1qqqqqqb")
    with pytest.raises(bech32.Bech32Error, match="too long"):
        bech32.decode("a1" + "q" * 100, max_length=90)
    with pytest.raises(bech32.Bech32Error, match="invalid value"):
        bech32.convertbits([256], 8, 5)


def test_bech32_bip350_vectors():
    # valid Bech32m test vectors from BIP-350
    for s in ["A1LQFN3A", "a1lqfn3a", "abcdef1l7aum6echk45nj3s0wdvt2fg8x9yrzpqzd3ryx"]:
        _, _, enc = bech32.decode(s)
        assert enc is bech32.Encoding.BECH32M
    # valid Bech32 vector from BIP-173
    assert bech32.decode("A12UEL5L")[2] is bech32.Encoding.BECH32


def test_fund_use_warnings_warn_for_sapling_and_transparent_but_not_unified():
    from core.address import fund_use_warnings

    assert any("Sapling" in w for w in fund_use_warnings(SAPLING_TEST))
    assert any("transparent" in w for w in fund_use_warnings(T_TEST))
    assert fund_use_warnings(demo_address("baspana-almaty")) == []
    assert fund_use_warnings("not an address") == []  # validation errors are reported elsewhere
