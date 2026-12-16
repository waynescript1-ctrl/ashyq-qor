import pytest

from core.memo import (
    CROCKFORD,
    MEMO_MAX_BYTES,
    MemoError,
    check_symbol,
    donation_memo,
    generate_donor_code,
    is_donor_code,
    memo_to_text,
    normalize_donor_code,
    parse_memo,
    spend_memo,
    validate_slug,
)


def test_generate_donor_code_shape_and_randomness():
    codes = {generate_donor_code() for _ in range(2000)}
    assert len(codes) == 2000
    for c in codes:
        assert len(c) == 8 and all(ch in CROCKFORD for ch in c)
        assert normalize_donor_code(c) == c


def test_normalize_donor_code():
    assert normalize_donor_code(" 7kq2-m9xd ") == "7KQ2M9XD"
    assert normalize_donor_code("ilo00000") == "11000000"
    with pytest.raises(MemoError):
        normalize_donor_code("7KQ2M9X")
    with pytest.raises(MemoError):
        normalize_donor_code("7KQ2M9XU")  # U is not Crockford
    with pytest.raises(MemoError):
        normalize_donor_code(12345678)  # type: ignore[arg-type]
    assert not is_donor_code("short")
    assert is_donor_code("7KQ2M9XD")


def test_check_symbol():
    code = "7KQ2M9XD"
    sym = check_symbol(code)
    assert normalize_donor_code(code + sym) == code
    wrong = next(s for s in CROCKFORD if s != sym)
    with pytest.raises(MemoError, match="check symbol"):
        normalize_donor_code(code + wrong)
    with pytest.raises(MemoError, match="invalid characters"):
        normalize_donor_code("??", strict=False)


def test_donation_memo_roundtrip_kazakh():
    m = donation_memo("baspana-almaty", "7kq2m9xd", "  Мысықтарға   сәлем! ӘәҒғҚқҢңӨөҰұҮүҺһІі  ")
    assert m == "AQ1|baspana-almaty|7KQ2M9XD|Мысықтарға сәлем! ӘәҒғҚқҢңӨөҰұҮүҺһІі"
    p = parse_memo(m)
    assert (p.kind, p.campaign_slug, p.donor_code) == ("donation", "baspana-almaty", "7KQ2M9XD")
    assert p.text.startswith("Мысықтарға")
    # also from a 512-byte zero padded memo field
    field = m.encode("utf-8").ljust(512, b"\x00")
    assert parse_memo(field) == parse_memo(m)


def test_text_may_contain_pipes():
    m = donation_memo("a", "7KQ2M9XD", "a|b|c")
    assert parse_memo(m).text == "a|b|c"


def test_spend_memo():
    m = spend_memo("auyl-mektep", "Шот-фактура 118\n40 кітап")
    assert m == "AQ1|auyl-mektep|OUT|Шот-фактура 118 40 кітап"
    p = parse_memo(m)
    assert (p.kind, p.campaign_slug, p.donor_code, p.text) == ("spend", "auyl-mektep", None, "Шот-фактура 118 40 кітап")
    with pytest.raises(MemoError, match="receipt"):
        spend_memo("auyl-mektep", "   ")


def test_memo_too_long_and_truncation_on_utf8_boundary():
    text = "ә" * 300  # 600 bytes
    with pytest.raises(MemoError, match="512"):
        donation_memo("a", "7KQ2M9XD", text)
    m = donation_memo("a", "7KQ2M9XD", text, truncate=True)
    assert len(m.encode("utf-8")) <= MEMO_MAX_BYTES
    assert m.encode("utf-8").decode("utf-8") == m
    assert parse_memo(m).kind == "donation"
    assert len(spend_memo("a", "x" * 1000, truncate=True).encode()) == MEMO_MAX_BYTES


@pytest.mark.parametrize("slug", ["", "A", "-a", "a-", "a_b", "a" * 49, "қор"])
def test_bad_slugs(slug):
    with pytest.raises(MemoError):
        validate_slug(slug)
    with pytest.raises(MemoError):
        donation_memo(slug, "7KQ2M9XD")


def test_slug_bounds():
    assert validate_slug("a") == "a"
    assert validate_slug("a" * 48) == "a" * 48


@pytest.mark.parametrize(
    "memo,kind",
    [
        (None, "empty"),
        ("", "empty"),
        ("   ", "empty"),
        (b"", "empty"),
        (b"\xf6" + b"\x00" * 511, "empty"),  # ZIP 302 "no memo"
        (b"\xff binary", "empty"),
        ("hello", "foreign"),
        ("AQ1|only-two", "foreign"),
        ("AQ2|slug|7KQ2M9XD|", "foreign"),
        ("AQ1|Bad Slug!|7KQ2M9XD|", "foreign"),
        ("AQ1|slug|??BAD|", "foreign"),
        (b"\xc3\x28 invalid utf8", "foreign"),
        (12345, "empty"),
        ("aq1|Slug|7kq2m9xd", "donation"),
        ("AQ1|slug|out|receipt", "spend"),
    ],
)
def test_parse_memo_never_crashes(memo, kind):
    assert parse_memo(memo).kind == kind


def test_malformed_code_keeps_slug():
    p = parse_memo("AQ1|baspana-almaty|??BAD-CODE|")
    assert p.kind == "foreign" and p.campaign_slug == "baspana-almaty" and p.donor_code is None


def test_memo_to_text_variants():
    assert memo_to_text(bytearray(b"hi\x00\x00")) == "hi"
    assert memo_to_text("hi\x00") == "hi"
