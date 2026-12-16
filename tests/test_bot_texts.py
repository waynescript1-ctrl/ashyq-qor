import re
import string

import bot_support  # noqa: F401  (puts repo root on sys.path)
import pytest

from bot.common import format_seed, norm_code, qr_png_bytes, zat_to_zec_str, zec_to_zat
from bot.texts import LANGS, T


@pytest.mark.parametrize(
    "typed,expected",
    [("7k3q-x9md", "7K3QX9MD"), (" 7K3Q X9MD ", "7K3QX9MD"), ("O1IL0000", "01110000")],
)
def test_normalize_accepts_human_input(typed, expected):
    assert norm_code(typed) == expected


@pytest.mark.parametrize("bad", ["", "1234567", "UUUUUUUU", "привет12"])
def test_normalize_rejects(bad):
    assert norm_code(bad) is None


@pytest.mark.parametrize(
    "zat,text",
    [(0, "0"), (1, "0.00000001"), (100_000_000, "1"), (12_345_000, "0.12345"), (250_000_000, "2.5")],
)
def test_zat_formatting_roundtrip(zat, text):
    assert zat_to_zec_str(zat) == text
    assert zec_to_zat(text) == zat


def test_zec_parsing_comma_and_precision():
    assert zec_to_zat("0,25") == 25_000_000
    assert zec_to_zat(" 1.5 ") == 150_000_000
    for bad in ("0.000000001", "abc", "-1", "1e3"):
        with pytest.raises(ValueError):
            zec_to_zat(bad)


def test_seed_is_shown_in_groups():
    assert re.fullmatch(r"[0-9A-Z]{4}(-[0-9A-Z]{4}){3}", format_seed("0123456789abcdef"))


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
