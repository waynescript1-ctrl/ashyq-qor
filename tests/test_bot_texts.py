import base64
import re
import string

import bot_support  # noqa: F401  (puts repo root on sys.path)
import pytest

from bot._compat import (
    CROCKFORD,
    build_memo,
    build_uri,
    new_donor_code,
    normalize_donor_code,
    qr_png_bytes,
    zat_to_zec_str,
    zec_str_to_zat,
)
from bot.texts import LANGS, T


def test_donor_code_is_random_crockford():
    codes = {new_donor_code() for _ in range(500)}
    assert len(codes) == 500
    assert all(len(c) == 8 and set(c) <= set(CROCKFORD) for c in codes)


@pytest.mark.parametrize(
    "typed,expected",
    [("7k3q-x9md", "7K3QX9MD"), (" 7K3Q X9MD ", "7K3QX9MD"), ("O1IL0000", "01110000")],
)
def test_normalize_accepts_human_input(typed, expected):
    assert normalize_donor_code(typed) == expected


@pytest.mark.parametrize("bad", ["", "1234567", "123456789", "UUUUUUUU", "привет12"])
def test_normalize_rejects(bad):
    assert normalize_donor_code(bad) is None


def test_memo_format_and_limit():
    assert build_memo("shelter-food", "7K3QX9MD") == "AQ1|shelter-food|7K3QX9MD"
    assert build_memo("s", "7K3QX9MD", "рақмет") == "AQ1|s|7K3QX9MD|рақмет"
    with pytest.raises(ValueError):
        build_memo("s", "7K3QX9MD", "x" * 600)


def test_uri_is_zip321_with_base64url_memo():
    memo = "AQ1|shelter-food|7K3QX9MD|қор"
    uri = build_uri("utest1abc", 5_000_000, memo)
    m = re.fullmatch(r"zcash:utest1abc\?amount=0\.05&memo=([A-Za-z0-9_-]+)", uri)
    assert m, uri
    b64 = m.group(1)
    assert "=" not in b64
    decoded = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-8")
    assert decoded == memo


@pytest.mark.parametrize(
    "zat,text",
    [(0, "0"), (1, "0.00000001"), (100_000_000, "1"), (12_345_000, "0.12345"), (250_000_000, "2.5")],
)
def test_zat_formatting_roundtrip(zat, text):
    assert zat_to_zec_str(zat) == text
    assert zec_str_to_zat(text) == zat


def test_zec_parsing_comma_and_precision():
    assert zec_str_to_zat("0,25") == 25_000_000
    with pytest.raises(ValueError):
        zec_str_to_zat("0.000000001")


def test_qr_is_png():
    assert qr_png_bytes("zcash:utest1abc?amount=1").startswith(b"\x89PNG")


def test_every_text_has_all_languages_and_same_placeholders():
    fmt = string.Formatter()
    for key, entry in T.items():
        assert set(entry) == set(LANGS), key
        fields = {lang: {f for _, f, _, _ in fmt.parse(v) if f} for lang, v in entry.items()}
        assert len({frozenset(v) for v in fields.values()}) == 1, key


def test_kazakh_copy_uses_kazakh_letters():
    kk = " ".join(entry["kk"] for entry in T.values())
    for letter in "әғқңөұүі":
        assert letter in kk, letter
