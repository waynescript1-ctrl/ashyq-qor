"""core/regions.py: opt-in region tags in donation notes, counted only in groups of three or more."""

import re
import time
from pathlib import Path

import pytest

from core import regions as R
from core.models import LedgerTx

ROOT = Path(__file__).resolve().parents[2]


def gift(code, note, *, amount=10_000_000, kind="donation", direction="in", height=10, conf=3):
    return LedgerTx(f"t-{code}-{note}-{amount}", "s", direction, amount, "", code, note, height, conf, time.time(), kind=kind)


def test_twenty_parts_of_the_country_in_three_languages():
    assert len(R.REGIONS) == 20 and R.CITIES <= set(R.REGIONS)
    for lang in ("kk", "ru", "en"):
        names = R.names(lang)
        assert len({n["name"] for n in names}) == 20 and all(n["short"] for n in names)
        assert all(40 < n["lat"] < 56 and 46 < n["lon"] < 88 for n in names)  # inside Kazakhstan's bounding box


def test_tag_parse_and_strip():
    assert R.tag("ALA") == "[kz:ALA] "
    with pytest.raises(ValueError):
        R.tag("XXX")
    assert R.region_of("[kz:ALA] for the shelter") == "ALA"
    assert R.region_of("[kz:ALA]") == "ALA"
    assert R.region_of("for the shelter [kz:ALA]") is None  # only at the start
    assert R.region_of("[kz:XYZ] hi") is None and R.strip_tag("[kz:XYZ] hi") == "[kz:XYZ] hi"
    assert R.region_of("[KZ:ALA] hi") is None and R.region_of(None) is None
    assert R.strip_tag("[kz:AST] Сауығып кетсін") == "Сауығып кетсін"


def test_a_region_shows_only_from_three_distinct_donors():
    rows = [gift("AAAAAAAA", "[kz:ALA] a"), gift("AAAAAAAA", "[kz:ALA] again", amount=5),
            gift("BBBBBBBB", "[kz:ALA]"), gift("CCCCCCCC", "[kz:SHY] solo")]
    s = R.summary(rows, "en")
    ala = next(r for r in s["regions"] if r["code"] == "ALA")
    assert "donors" not in ala  # two codes, three gifts: still hidden
    assert s["hidden_donors"] == 3 and s["tagged_donors"] == 3
    rows.append(gift("DDDDDDDD", "[kz:ALA] third"))
    s = R.summary(rows, "en")
    ala = next(r for r in s["regions"] if r["code"] == "ALA")
    assert ala["donors"] == 3 and ala["raised_zat"] == 30_000_005
    assert s["hidden_donors"] == 1  # the lone Shymkent donor stays hidden


def test_only_confirmed_donations_count():
    rows = [gift(c, "[kz:AST]") for c in ("A1111111", "B2222222")]
    rows += [gift("C3333333", "[kz:AST]", conf=0, height=None),          # not mined yet
             gift("D4444444", "[kz:AST]", kind="vote"),                   # a vote is not a gift
             gift("E5555555", "[kz:AST]", kind="other"),                  # a row for an unknown campaign
             gift("F6666666", "[kz:AST]", direction="out", kind="spend")]
    s = R.summary(rows)
    assert all("donors" not in r for r in s["regions"]) and s["hidden_donors"] == 2
    rows.append(gift("G7777777", "[kz:AST] yes"))
    assert next(r for r in R.summary(rows)["regions"] if r["code"] == "AST")["donors"] == 3


def test_untagged_donors_are_counted_apart():
    s = R.summary([gift("A1111111", "hello"), gift("B2222222", ""), gift("C3333333", "[kz:KAR]")])
    assert s["untagged_donors"] == 2 and s["tagged_donors"] == 1


def test_the_page_reads_the_same_tag():
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    m = re.search(r"const REGION_TAG = /(.+)/;", js)
    assert m and re.compile(m.group(1).replace("\\\\", "\\")).pattern == R.TAG.pattern
    assert "[kz:${region}]" in js  # what the donate form puts in front of the note
