"""Where help comes from: an opt-in region tag in a donation note, counted only in groups of three or more.

A donor may start the note of a donation with a region tag, for example ``[kz:ALA] Good luck``
(Almaty). The page offers a list and adds the tag; nothing is added unless the donor picks a
region. The tag is part of the memo, so it is on chain and anyone with the viewing key reads it,
like the rest of the note (PRIVACY.md says so next to the choice).

The map counts confirmed donations per region by distinct donor codes, and shows a region only
when at least ``MIN_DONORS`` different codes named it; smaller groups are summed into one hidden
count, so the map does not single out a lone donor from a small place. This is not a privacy
guarantee: the tag stays readable in the ledger next to the note, which is why choosing a region
is optional and the page says so. The codes are this project's own
three-letter names for Kazakhstan's 17 regions and 3 cities of national significance, not an
official standard. ``lat``/``lon`` are each region's administrative centre: the page puts a light
there on an outline of the country; it draws no inner borders.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from .models import LedgerTx

MIN_DONORS = 3
TAG = re.compile(r"^\[kz:([A-Z]{3})\] ?")

# code: (lat, lon of the regional centre, kk, ru, en, then short labels kk, ru, en)
REGIONS: dict[str, tuple[float, float, str, str, str, str, str, str]] = {
    "WKO": (51.23, 51.37, "Батыс Қазақстан облысы", "Западно-Казахстанская область", "West Kazakhstan Region", "БҚО", "ЗКО", "W Kaz"),
    "KUS": (53.21, 63.62, "Қостанай облысы", "Костанайская область", "Kostanay Region", "Қостанай", "Костанай", "Kostanay"),
    "NKO": (54.87, 69.15, "Солтүстік Қазақстан облысы", "Северо-Казахстанская область", "North Kazakhstan Region", "СҚО", "СКО", "N Kaz"),
    "PAV": (52.29, 76.95, "Павлодар облысы", "Павлодарская область", "Pavlodar Region", "Павлодар", "Павлодар", "Pavlodar"),
    "ATY": (47.1, 51.92, "Атырау облысы", "Атырауская область", "Atyrau Region", "Атырау", "Атырау", "Atyrau"),
    "AKT": (50.28, 57.17, "Ақтөбе облысы", "Актюбинская область", "Aktobe Region", "Ақтөбе", "Актобе", "Aktobe"),
    "AKM": (53.28, 69.39, "Ақмола облысы", "Акмолинская область", "Akmola Region", "Ақмола", "Акмола", "Akmola"),
    "AST": (51.17, 71.45, "Астана", "Астана", "Astana", "Астана", "Астана", "Astana"),
    "ABA": (50.41, 80.25, "Абай облысы", "Область Абай", "Abai Region", "Абай", "Абай", "Abai"),
    "EKO": (49.95, 82.61, "Шығыс Қазақстан облысы", "Восточно-Казахстанская область", "East Kazakhstan Region", "ШҚО", "ВКО", "E Kaz"),
    "MAN": (43.65, 51.17, "Маңғыстау облысы", "Мангистауская область", "Mangystau Region", "Маңғыстау", "Мангистау", "Mangystau"),
    "ULY": (47.78, 67.71, "Ұлытау облысы", "Область Улытау", "Ulytau Region", "Ұлытау", "Улытау", "Ulytau"),
    "KAR": (49.8, 73.1, "Қарағанды облысы", "Карагандинская область", "Karaganda Region", "Қарағанды", "Караганда", "Karaganda"),
    "ZHE": (45.02, 78.37, "Жетісу облысы", "Область Жетысу", "Zhetysu Region", "Жетісу", "Жетысу", "Zhetysu"),
    "KZY": (44.85, 65.51, "Қызылорда облысы", "Кызылординская область", "Kyzylorda Region", "Қызылорда", "Кызылорда", "Kyzylorda"),
    "TUR": (43.3, 68.25, "Түркістан облысы", "Туркестанская область", "Turkistan Region", "Түркістан", "Туркестан", "Turkistan"),
    "SHY": (42.32, 69.6, "Шымкент", "Шымкент", "Shymkent", "Шымкент", "Шымкент", "Shymkent"),
    "ZHA": (42.9, 71.37, "Жамбыл облысы", "Жамбылская область", "Zhambyl Region", "Жамбыл", "Жамбыл", "Zhambyl"),
    "ALM": (43.87, 77.07, "Алматы облысы", "Алматинская область", "Almaty Region", "Алматы обл.", "Алм. обл.", "Almaty Reg"),
    "ALA": (43.24, 76.95, "Алматы", "Алматы", "Almaty", "Алматы", "Алматы", "Almaty"),
}
LANG_COL = {"kk": 2, "ru": 3, "en": 4}
CITIES = {"AST", "ALA", "SHY"}  # cities of national significance, outside any region


def tag(code: str) -> str:
    """The note prefix for a region code; ValueError for an unknown one."""
    if code not in REGIONS:
        raise ValueError(f"unknown region {code!r}")
    return f"[kz:{code}] "


def region_of(note: str | None) -> str | None:
    """The region a note starts with, or None (no tag, or a tag for no known region)."""
    m = TAG.match(note or "")
    return m.group(1) if m and m.group(1) in REGIONS else None


def strip_tag(note: str | None) -> str:
    """The note without a known region tag (an unknown tag is left as written)."""
    return TAG.sub("", note or "", count=1) if region_of(note) else (note or "")


def names(lang: str = "en") -> list[dict[str, Any]]:
    i = LANG_COL.get(lang, 4)
    return [{"code": c, "lat": v[0], "lon": v[1], "name": v[i], "short": v[i + 3], "city": c in CITIES}
            for c, v in REGIONS.items()]


def summary(rows: Iterable[LedgerTx], lang: str = "en", min_donors: int = MIN_DONORS) -> dict[str, Any]:
    """Confirmed donations per region by distinct donor codes; regions under ``min_donors`` stay hidden."""
    codes: dict[str, set[str]] = {}
    zat: dict[str, int] = {}
    tagged, untagged = set(), set()
    for r in rows:
        if r.direction != "in" or r.kind != "donation" or not r.donor_code or not r.confirmed:
            continue
        reg = region_of(r.note)
        if reg is None:
            untagged.add(r.donor_code)
            continue
        tagged.add(r.donor_code)
        codes.setdefault(reg, set()).add(r.donor_code)
        zat[reg] = zat.get(reg, 0) + r.amount_zat
    shown = {reg for reg, s in codes.items() if len(s) >= min_donors}
    hidden = set().union(*(s for reg, s in codes.items() if reg not in shown)) if codes else set()
    regions = []
    for item in names(lang):
        c = item["code"]
        if c in shown:
            item.update(donors=len(codes[c]), raised_zat=zat[c])
        regions.append(item)
    return {"min_donors": min_donors, "regions": regions, "tagged_donors": len(tagged),
            "hidden_donors": len(hidden), "untagged_donors": len(untagged - tagged)}
