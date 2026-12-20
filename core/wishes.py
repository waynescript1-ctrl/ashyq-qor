"""Donor wishes: what a donor would like the money spent on, next to what the fund actually spent it on.

The fund decides. A donor may say, in the note of a donation, which of the fund's categories (food,
medicine, treatment, ...) they would like the money to go to; the fund sees the summary ("60 % of the
money asked for medicine") and spends as it judges best. The report then shows both side by side:
what donors wished for and what was spent, per category. Nothing here votes or blocks a payout.

Memo (the donation memo of core/memo.py, unchanged; the wish is the first word of its free text):

    AQ1|<slug>|<donor_code>|#<category>[ <text>]
    AQ1|<slug>|<donor_code>|[kz:ALA] #<category>[ <text>]      (after the optional region tag, core/regions.py)

A spend names the category it was for the same way, as the first word of its receipt
(after the ``M<n>|`` milestone label, if any):

    AQ1|<slug>|OUT|#<category> <receipt text>

Every existing memo keeps its meaning: a note that does not start with ``#`` is a donation without a wish,
exactly as before, and ``parse_memo`` reads these memos as it always did (the wish is part of the text).

Campaign settings in the fund file (``FUND_FILE``):

    "mode": "report" | "vote"      default "report": donors see what came in and what went out, no voting;
                                   "vote" turns on proposals and donor voting (core/governance.py).
                                   A campaign without "mode" whose fund file publishes proposals for it is read
                                   as "vote", so fund files written before this setting keep working.
    "categories": [{"code": "med", "title_kk": ..., "title_ru": ..., "title_en": ...}, ...]
                                   at most 12; code 2-12 characters a-z, 0-9.

Weight of a wish = the amount the chain says the fund received in that confirmed donation (never a number
written in the memo). Only incoming rows with a donation memo for this campaign count as wishes; only outgoing
rows with a spend memo count as spends. A ``#word`` that is not one of the campaign's categories (a typo, a
category the fund removed, a look-alike Unicode letter) is counted as "unknown", never as a category.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Literal

from .memo import parse_memo
from .models import LedgerTx

MODES = ("report", "vote")
DEFAULT_MODE = "report"
MAX_CATEGORIES = 12
WISH_MARK = "#"
CODE_RE = re.compile(r"^[a-z0-9]{2,12}$")
_REGION_RE = re.compile(r"^\[kz:[A-Z]{3}\] ?")
_MILESTONE_RE = re.compile(r"^[Mm][1-9][0-9]?[ \t]*\|[ \t]*")
_TITLE_MAX = 60

WishStatus = Literal["wish", "none", "unknown"]


@dataclass(frozen=True)
class Category:
    code: str
    title_kk: str
    title_ru: str
    title_en: str

    def title(self, lang: str = "kk") -> str:
        return {"kk": self.title_kk, "ru": self.title_ru, "en": self.title_en}.get(lang) or self.title_en or self.code

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "title_kk": self.title_kk, "title_ru": self.title_ru, "title_en": self.title_en}


def _title(c: dict[str, Any], key: str, code: str) -> str:
    v = c.get(key, "")
    if not isinstance(v, str) or len(v) > _TITLE_MAX:
        raise ValueError(f"category {code!r}: {key} must be a string of at most {_TITLE_MAX} characters")
    return " ".join(v.split())


def check_categories(value: Any) -> list[Category]:
    """The fund file's ``categories`` list, checked (ValueError otherwise). ``None`` is no categories."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_CATEGORIES:
        raise ValueError(f"categories must be a list of at most {MAX_CATEGORIES}")
    out: list[Category] = []
    for c in value:
        if not isinstance(c, dict):
            raise ValueError("a category must be an object {code, title_kk, title_ru, title_en}")
        code = c.get("code")
        if not isinstance(code, str) or not CODE_RE.match(code):
            raise ValueError(f"category code {code!r} must be 2-12 characters a-z, 0-9")
        if any(x.code == code for x in out):
            raise ValueError(f"category code {code!r} is listed twice")
        extra = set(c) - {"code", "title_kk", "title_ru", "title_en"}
        if extra:
            raise ValueError(f"category {code!r}: unknown fields {sorted(extra)}")
        out.append(Category(code, _title(c, "title_kk", code), _title(c, "title_ru", code), _title(c, "title_en", code)))
    return out


def check_mode(value: Any, *, has_proposals: bool = False) -> str:
    """``report`` or ``vote``; absent: ``vote`` when the fund already publishes proposals for the campaign."""
    if value is None:
        return "vote" if has_proposals else DEFAULT_MODE
    if value not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    if value == "report" and has_proposals:
        raise ValueError("mode 'report' has no voting: remove the campaign's proposals or set mode 'vote'")
    return value


# --- the word in the memo --------------------------------------------------


def wish_word(code: str) -> str:
    """``#med``; ValueError for a code outside the grammar."""
    c = str(code).strip().lower()
    if not CODE_RE.match(c):
        raise ValueError(f"category code {code!r} must be 2-12 characters a-z, 0-9")
    return WISH_MARK + c


def with_wish(code: str | None, text: str = "") -> str:
    """The donation note with the wish in front (after a region tag, if the note starts with one)."""
    text = " ".join(str(text or "").split())
    if not code:
        return text
    word = wish_word(code)
    m = _REGION_RE.match(text)
    if m:
        rest = text[m.end():].strip()
        return f"{m.group(0).strip()} {word}" + (f" {rest}" if rest else "")
    return word + (f" {text}" if text else "")


def _first_word(text: str) -> str:
    s = _REGION_RE.sub("", (text or "").strip(), count=1).strip()
    return s.split(None, 1)[0] if s else ""


def read_word(text: str) -> tuple[WishStatus, str | None]:
    """``("wish", code)`` when the note's first word is ``#<code>`` in the grammar (plain ASCII, any case),
    ``("unknown", None)`` when it starts with ``#`` but is not a valid code, ``("none", None)`` otherwise."""
    w = _first_word(text)
    if not w:
        return "none", None
    w = unicodedata.normalize("NFC", w)
    if not (w.startswith(WISH_MARK) or w.startswith("\uff03")):  # full-width ＃ is a look-alike, not a wish
        return "none", None
    body = w[1:]
    if w[0] == WISH_MARK and body.isascii() and CODE_RE.match(body.lower()):
        return "wish", body.lower()
    return "unknown", None


def donation_wish(tx: LedgerTx, slug: str, categories: Iterable[Category] | Iterable[str]) -> tuple[WishStatus, str | None]:
    """The wish of one ledger row for campaign ``slug``: re-read from the chain memo, never from the stored note.

    Only an incoming row whose memo is a donation to ``slug`` carries a wish; a code that is not one of the
    campaign's categories is ``unknown``."""
    pm = parse_memo(tx.memo_raw)
    if tx.direction != "in" or pm.kind != "donation" or pm.campaign_slug != slug:
        return "none", None
    status, code = read_word(pm.text)
    known = {c.code if isinstance(c, Category) else str(c) for c in categories}
    if status == "wish" and code not in known:
        return "unknown", None
    return status, code


def spend_category(tx: LedgerTx, slug: str, categories: Iterable[Category] | Iterable[str]) -> tuple[WishStatus, str | None]:
    """The category an outgoing spend of ``slug`` names (first word of its receipt), same statuses."""
    pm = parse_memo(tx.memo_raw)
    if tx.direction != "out" or pm.kind != "spend" or pm.campaign_slug != slug:
        return "none", None
    status, code = read_word(_MILESTONE_RE.sub("", pm.text, count=1))
    known = {c.code if isinstance(c, Category) else str(c) for c in categories}
    if status == "wish" and code not in known:
        return "unknown", None
    return status, code


# --- the summary -----------------------------------------------------------


def _bps(part: int, whole: int) -> int:
    return (part * 10_000 + whole // 2) // whole if whole else 0


def summarize(ledger: Iterable[LedgerTx], slug: str, categories: list[Category], *,
              min_confirmations: int = 1) -> dict[str, Any]:
    """What donors wished for and what was spent, per category, from confirmed chain rows only.

    ``share_bps`` of a category is its part of all confirmed donations (wish or not), in basis points;
    spends count their chain amount (outputs + fee, as everywhere in the ledger)."""
    rows = [t for t in ledger if t.block_height is not None and t.confirmations >= min_confirmations]
    codes = [c.code for c in categories]
    wished = {c: 0 for c in codes}
    donors = {c: 0 for c in codes}
    spent = {c: 0 for c in codes}
    raised = no_wish = unknown = 0
    spent_total = spent_none = spent_unknown = 0
    n_donations = n_wish = 0
    for t in rows:
        if t.direction == "in":
            pm = parse_memo(t.memo_raw)
            if pm.kind != "donation" or pm.campaign_slug != slug:
                continue
            raised += t.amount_zat
            n_donations += 1
            status, code = donation_wish(t, slug, codes)
            if status == "wish" and code is not None:
                wished[code] += t.amount_zat
                donors[code] += 1
                n_wish += 1
            elif status == "unknown":
                unknown += t.amount_zat
            else:
                no_wish += t.amount_zat
        else:
            pm = parse_memo(t.memo_raw)
            if pm.kind != "spend" or pm.campaign_slug != slug:
                continue
            spent_total += t.amount_zat
            status, code = spend_category(t, slug, codes)
            if status == "wish" and code is not None:
                spent[code] += t.amount_zat
            elif status == "unknown":
                spent_unknown += t.amount_zat
            else:
                spent_none += t.amount_zat
    with_wish_zat = sum(wished.values())
    return {
        "campaign": slug,
        "raised_zat": raised,
        "donations": n_donations,
        "donations_with_wish": n_wish,
        "no_wish_zat": no_wish,
        "unknown_zat": unknown,
        "spent_zat": spent_total,
        "spent_uncategorized_zat": spent_none,
        "spent_unknown_zat": spent_unknown,
        "categories": [{
            **c.to_dict(),
            "wished_zat": wished[c.code],
            "donors": donors[c.code],
            "share_bps": _bps(wished[c.code], raised),
            "share_of_wishes_bps": _bps(wished[c.code], with_wish_zat),
            "spent_zat": spent[c.code],
            "spent_share_bps": _bps(spent[c.code], spent_total),
        } for c in categories],
    }


def lines(summary: dict[str, Any], lang: str = "en") -> list[str]:
    """The summary as plain text lines (for the command line and the run record)."""
    from .zip321 import zat_to_zec_str as zec

    head = {"en": ("category", "wished ZEC", "share", "donations", "spent ZEC"),
            "ru": ("категория", "пожелали ZEC", "доля", "пожертвований", "потрачено ZEC"),
            "kk": ("санат", "қалағаны ZEC", "үлесі", "қайырмалдық", "жұмсалды ZEC")}.get(lang)
    head = head or ("category", "wished ZEC", "share", "donations", "spent ZEC")
    out = [f"{head[0]:<24} {head[1]:>12} {head[2]:>7} {head[3]:>13} {head[4]:>13}"]
    for c in summary["categories"]:
        name = f"#{c['code']} {Category(c['code'], c['title_kk'], c['title_ru'], c['title_en']).title(lang)}"
        out.append(f"{name[:24]:<24} {zec(c['wished_zat']):>12} {c['share_bps'] / 100:>6.1f}% {c['donors']:>13} "
                   f"{zec(c['spent_zat']):>13}")
    out.append(f"{'(no wish)':<24} {zec(summary['no_wish_zat']):>12} "
               f"{_bps(summary['no_wish_zat'], summary['raised_zat']) / 100:>6.1f}%")
    out.append(f"{'(unknown #word)':<24} {zec(summary['unknown_zat']):>12} "
               f"{_bps(summary['unknown_zat'], summary['raised_zat']) / 100:>6.1f}%")
    out.append(f"raised {zec(summary['raised_zat'])} ZEC in {summary['donations']} donations, "
               f"{summary['donations_with_wish']} with a wish; spent {zec(summary['spent_zat'])} ZEC "
               f"({zec(summary['spent_uncategorized_zat'])} without a category)")
    return out
