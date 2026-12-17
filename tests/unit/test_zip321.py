import random

import pytest

from core.chain_mock import demo_address
from core.models import MAX_MONEY_ZAT
from core.zip321 import (
    Payment,
    Zip321Error,
    build_uri,
    decode_memo,
    encode_memo,
    parse_uri,
    parse_zec_amount,
    payment_uri,
    zat_to_zec_str,
)
from tests.unit.conftest import SAPLING_TEST, T_TEST

UA = demo_address("test-ua")

# ---- valid examples from ZIP 321 ------------------------------------------


def test_spec_valid_example_1():
    uri = (
        "zcash:" + SAPLING_TEST + "?amount=1&memo=VGhpcyBpcyBhIHNpbXBsZSBtZW1vLg"
        "&message=Thank%20you%20for%20your%20purchase"
    )
    [p] = parse_uri(uri)
    assert p.address == SAPLING_TEST
    assert p.amount_zat == 100_000_000
    assert p.memo == b"This is a simple memo."
    assert p.message == "Thank you for your purchase"
    assert p.label is None


def test_spec_valid_example_2_multi_payment():
    uri = (
        "zcash:?address=" + T_TEST + "&amount=123.456&address.1=" + SAPLING_TEST
        + "&amount.1=0.789&memo.1=VGhpcyBpcyBhIHVuaWNvZGUgbWVtbyDinKjwn6aE8J-PhvCfjok"
    )
    p0, p1 = parse_uri(uri)
    assert (p0.address, p0.amount_zat, p0.memo) == (T_TEST, 12_345_600_000, None)
    assert (p1.address, p1.amount_zat) == (SAPLING_TEST, 78_900_000)
    assert p1.memo_text == "This is a unicode memo ✨🦄🏆🎉"


def test_spec_example_3_custom_asset_is_rejected_clearly():
    uri = "zcash:?address=" + UA + "&req-asset=AEcnAAAAAAAAAADerb7v3q2-796tvu_erb7v3q2-796tvu_erb7v3q2-7xEiM0RVZneImQCqu8zd7v8AESIzRFVmd4iZqrvM3e7_"
    with pytest.raises(Zip321Error, match="req-asset"):
        parse_uri(uri)


# ---- invalid examples from ZIP 321 ----------------------------------------

INVALID = [
    ("zcash:?amount=3491405.05201255&address.1=" + SAPLING_TEST + "&amount.1=5740296.87793245", "no address"),
    ("zcash:?address=" + T_TEST + "&amount=1&amount.1=2&address.2=" + SAPLING_TEST, r"no address\.1"),
    ("zcash:?address.0=" + SAPLING_TEST + "&amount.0=2", "invalid parameter name"),
    ("zcash:?amount=1.234&amount=2.345&address=" + T_TEST, "duplicate"),
    ("zcash:?amount.1=1.234&amount.1=2.345&address.1=" + T_TEST, "duplicate"),
    ("zcash:" + T_TEST + "?amount=1%30", "invalid amount"),
    ("zcash:" + T_TEST + "?%61mount=1", "invalid parameter name"),
    ("zcash:%74mEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU?amount=1", "letters and digits"),
    ("zcash://" + T_TEST + "?amount=1", "zcash://"),
    ("zcash:?address=" + SAPLING_TEST + "&amount=5&req-asset=not@valid!chars", "req-asset"),
]


@pytest.mark.parametrize("uri,msg", INVALID)
def test_spec_invalid_examples(uri, msg):
    with pytest.raises(Zip321Error, match=msg):
        parse_uri(uri)


# ---- amounts ----------------------------------------------------------------


@pytest.mark.parametrize(
    "s,zat",
    [("50.00", 5_000_000_000), ("50", 5_000_000_000), ("050", 5_000_000_000), ("0.5", 50_000_000),
     ("00.500", 50_000_000), ("0.00000001", 1), ("21000000", MAX_MONEY_ZAT), ("0", 0)],
)
def test_amount_valid(s, zat):
    assert parse_zec_amount(s) == zat


@pytest.mark.parametrize(
    "s", ["50,000.00", "50,00", "50.", ".5", "0.123456789", "-1", "1e3", "", " 1", "1 ", "+1", "١", "21000000.00000001"]
)
def test_amount_invalid(s):
    with pytest.raises(Zip321Error):
        parse_zec_amount(s)


def test_amount_non_string():
    with pytest.raises(Zip321Error):
        parse_zec_amount(1.5)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "zat,s", [(0, "0"), (1, "0.00000001"), (50_000_000, "0.5"), (100_000_000, "1"), (12_345_600_000, "123.456")]
)
def test_zat_to_zec(zat, s):
    assert zat_to_zec_str(zat) == s


@pytest.mark.parametrize("bad", [-1, MAX_MONEY_ZAT + 1, 1.5, True, "1"])
def test_zat_to_zec_invalid(bad):
    with pytest.raises(Zip321Error):
        zat_to_zec_str(bad)


def test_amount_roundtrip_property():
    rng = random.Random(321)
    samples = [0, 1, 10, 99_999_999, MAX_MONEY_ZAT] + [rng.randrange(0, MAX_MONEY_ZAT) for _ in range(2000)]
    for z in samples:
        assert parse_zec_amount(zat_to_zec_str(z)) == z


# ---- memo -------------------------------------------------------------------


def test_memo_base64url_no_padding():
    enc = encode_memo("??>")
    assert "=" not in enc and "+" not in enc and "/" not in enc
    assert decode_memo(enc) == b"??>"


@pytest.mark.parametrize("bad", ["ab+c", "ab/c", "YQ==", "a", "Zh"])
def test_memo_rejects_non_base64url(bad):
    with pytest.raises(Zip321Error):
        decode_memo(bad)


def test_memo_too_long():
    with pytest.raises(Zip321Error, match="512"):
        encode_memo(b"x" * 513)
    with pytest.raises(Zip321Error, match="512"):
        decode_memo(encode_memo(b"x" * 512) + "AAAA")
    assert len(decode_memo(encode_memo(b"x" * 512))) == 512


def test_memo_for_transparent_rejected():
    with pytest.raises(Zip321Error, match="transparent"):
        parse_uri("zcash:" + T_TEST + "?memo=" + encode_memo("hi"))
    with pytest.raises(Zip321Error, match="transparent"):
        parse_uri("zcash:" + T_TEST + "?memo=" + encode_memo("hi"), validate_addresses=False)
    with pytest.raises(Zip321Error, match="cannot receive a memo"):
        build_uri(Payment(T_TEST, 1, b"hi"))


def test_empty_memo_value_allowed():
    [p] = parse_uri("zcash:" + SAPLING_TEST + "?memo=")
    assert p.memo == b""


# ---- build / roundtrip --------------------------------------------------------


def test_build_single_uses_hier_part():
    uri = payment_uri(SAPLING_TEST, 150_000_000, "AQ1|x|ABCDEFGH|", label="Қайырымдылық", message="Рақмет & спасибо")
    assert uri.startswith("zcash:" + SAPLING_TEST + "?amount=1.5&memo=")
    assert "&" not in uri.split("message=")[1].replace("%26", "")
    [p] = parse_uri(uri)
    assert p.label == "Қайырымдылық"
    assert p.message == "Рақмет & спасибо"
    assert p.memo_text == "AQ1|x|ABCDEFGH|"


def test_build_address_only():
    assert build_uri(Payment(SAPLING_TEST)) == "zcash:" + SAPLING_TEST


def test_build_multi_roundtrip():
    ps = [Payment(T_TEST, 5), Payment(SAPLING_TEST, 7, b"\x00\xffbin", "a b", "c+d")]
    uri = build_uri(ps)
    assert uri.startswith("zcash:?address=")
    assert "address.1=" in uri
    back = parse_uri(uri)
    assert [(p.address, p.amount_zat, p.memo, p.label, p.message) for p in back] == [
        (T_TEST, 5, None, None, None),
        (SAPLING_TEST, 7, b"\x00\xffbin", "a b", "c+d"),
    ]


def test_roundtrip_property_random_payments():
    rng = random.Random(7)
    alphabet = "abc ЖжҚқӘәҮүІі&=?#%+/😀:@!$'()*,;~"
    for _ in range(300):
        n = rng.randint(1, 4)
        ps = []
        for _ in range(n):
            mem = bytes(rng.randrange(256) for _ in range(rng.randint(0, 512))) if rng.random() < 0.7 else None
            label = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 20))) if rng.random() < 0.5 else None
            msg = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 20))) if rng.random() < 0.5 else None
            amt = rng.randrange(0, MAX_MONEY_ZAT) if rng.random() < 0.8 else None
            ps.append(Payment(rng.choice([SAPLING_TEST, UA]), amt, mem, label, msg))
        back = parse_uri(build_uri(ps))
        assert [(p.address, p.amount_zat, p.memo, p.label, p.message) for p in back] == [
            # an empty label/message is left out (wallets refuse "label=")
            (p.address, p.amount_zat, p.memo, p.label or None, p.message or None) for p in ps
        ]


def test_build_errors():
    with pytest.raises(Zip321Error, match="at least one"):
        build_uri([])
    with pytest.raises(Zip321Error, match="letters and digits"):
        build_uri(Payment("bad addr"))
    with pytest.raises(Zip321Error, match="invalid address"):
        build_uri(Payment("ztestsapling1qqqq"))
    with pytest.raises(Zip321Error, match="extra parameter"):
        build_uri(Payment(SAPLING_TEST, other={"req-foo": "1"}))
    with pytest.raises(Zip321Error, match="too many"):
        build_uri([Payment(SAPLING_TEST)] * 10_001, validate_addresses=False)


def test_build_other_params_roundtrip():
    uri = build_uri(Payment(SAPLING_TEST, other={"x-ref": "a b", "flag": None}))
    [p] = parse_uri(uri)
    assert p.other == {"x-ref": "a b", "flag": None}


def test_build_without_validation_accepts_unknown_address():
    assert build_uri(Payment("abc123"), validate_addresses=False) == "zcash:abc123"


# ---- parser edge cases ----------------------------------------------------------


@pytest.mark.parametrize(
    "uri,msg",
    [
        ("bitcoin:abc", "must start"),
        ("zcash:", "neither"),
        ("zcash:?", "no payments"),
        ("zcash:" + SAPLING_TEST + "#frag", "fragment"),
        ("zcash:" + SAPLING_TEST + "?address=" + SAPLING_TEST, "duplicate"),
        ("zcash:" + SAPLING_TEST + "?amount", "needs a value"),
        ("zcash:" + SAPLING_TEST + "?req-foo=1", "unsupported required"),
        ("zcash:" + SAPLING_TEST + "?label=a b", "percent-encoded"),
        ("zcash:" + SAPLING_TEST + "?message=%FF", "UTF-8"),
        ("zcash:?address=a-b", "letters and digits"),
        ("zcash:?address.10000=" + SAPLING_TEST, "invalid parameter name"),
        ("zcash:" + SAPLING_TEST + "?1abc=2", "invalid parameter name"),
        ("zcash:hello123", "invalid address"),
    ],
)
def test_parse_errors(uri, msg):
    with pytest.raises(Zip321Error, match=msg):
        parse_uri(uri)


def test_parse_non_string():
    with pytest.raises(Zip321Error):
        parse_uri(None)  # type: ignore[arg-type]


def test_parse_ignores_unknown_and_empty_params_and_case_scheme():
    [p] = parse_uri("ZCASH:" + SAPLING_TEST + "?&foo=bar%20baz&&amount=2&bar")
    assert p.amount_zat == 200_000_000
    assert p.other == {"foo": "bar baz", "bar": None}


def test_paramindex_need_not_be_sequential_and_sorted():
    uri = "zcash:?address.9999=" + SAPLING_TEST + "&amount.9999=1&address.3=" + UA + "&amount.3=2"
    ps = parse_uri(uri)
    assert [p.address for p in ps] == [UA, SAPLING_TEST]


def test_parse_without_validation():
    [p] = parse_uri("zcash:abc123?amount=1", validate_addresses=False)
    assert p.address == "abc123"


# ---- what Zodl (Zashi) and Zingo accept (infra/README.md) -------------------


def test_our_links_suit_the_wallets():
    from core.governance import VOTE_AMOUNT_ZAT
    from core.memo import donation_memo, vote_memo
    from core.zip321 import wallet_compat_issues

    memo = donation_memo("baspana-almaty", "05VA0QHP", "Сәлем")
    assert wallet_compat_issues(payment_uri(UA, 25_000_000, memo, label="Баспана")) == []
    vote = vote_memo("baspana-almaty", 1, "05VA0QHP", "yes", 1, "N287TZHAERKN66K9")
    uri = payment_uri(UA, VOTE_AMOUNT_ZAT, vote, label="P1: 120 kg")
    assert wallet_compat_issues(uri) == []
    assert "=" not in uri.split("memo=")[1].split("&")[0]  # base64url without padding
    assert "amount=0.0001&" in uri


def test_empty_label_and_message_are_left_out():
    uri = payment_uri(UA, 1, "x", label="", message="")
    assert "label" not in uri and "message" not in uri


def test_wallet_compat_issues_flag_what_wallets_refuse():
    from core import bech32
    from core.zip321 import wallet_compat_issues

    def has(uri, word):
        return any(word in i for i in wallet_compat_issues(uri))

    multi = build_uri([Payment(UA, 100), Payment(SAPLING_TEST, 200)])
    assert has(multi, "only one recipient") and has(multi, "address= parameter")
    assert has("zcash:" + UA + "?Amount=1", "not lower case")
    assert has("ZCASH:" + UA + "?amount=1", "scheme")
    assert has("zcash:" + UA + "?amount=1&foo=bar", "unknown to Zingo")
    assert has("zcash:" + UA + "?amount=1&label=", "empty value")
    assert has("zcash:" + UA + "?amount=1&req-x=1", "not a valid ZIP 321 URI")
    assert has("zcash:" + UA + "?amount=0", "amount is 0")
    zutest = bech32.encode("zutest", bytes(range(48)), bech32.Encoding.BECH32M)
    assert has("zcash:" + zutest + "?amount=1", "prefix 'zutest'")
    assert has("zcash:" + T_TEST + "?amount=1&memo=QQ", "not a valid ZIP 321 URI")  # memo to transparent


def test_donor_warnings_warn_but_do_not_block():
    from core import zip321
    from core.chain_mock import demo_address
    from tests.unit.conftest import SAPLING_TEST, T_TEST

    sap = f"zcash:{SAPLING_TEST}?amount=1"
    assert zip321.parse_uri(sap)  # still parses: only a warning
    assert any("Sapling" in w for w in zip321.donor_warnings(sap))
    assert any("transparent" in w for w in zip321.donor_warnings(f"zcash:{T_TEST}?amount=1"))
    assert zip321.donor_warnings(f"zcash:{demo_address('x')}?amount=1") == []
    assert zip321.donor_warnings("zcash:") == []
