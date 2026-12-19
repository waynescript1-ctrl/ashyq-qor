"""Deterministic checks on a reworded report, on top of the token sets of core/inference.py ``guard``.

The set check sees which numbers a text holds, not what they are attached to. This module adds, for
kk / ru / en, with plain regular expressions and no model:

* **number words** ("eight", "восемь", "сегіз", up to 20 plus tens, hundreds, thousands and the
  collective forms "трое", "үшеу") are read as digits before any check, so "nine donations" counts as
  a new number and "eight donations" as the template's 8;
* **labels**: in each clause the number nearest to a key word (raised, donations, spent, balance,
  block height, yes, no) must be one the template puts next to that same key word. A number of the
  template moved to another label ("4.17 ZEC spent" when 4.17 was raised) is a swap;
* **units**: a number followed by ZEC/TAZ, zat, tenge or dollars must carry that unit in the template;
  a currency the template never names (₸, тенге, USD) is refused even without a number;
* **hedges, fractions, percentages**: "about", "примерно", "шамамен" before or after a number, "half",
  "половина", "жартысы", and "%", "процент", "пайыз" are refused unless the template has them;
* **claims**: "audited by", "mainnet", "guaranteed", "certified", "insured", "official" and their
  ru / kk forms are refused unless the template has them;
* **hash-like tokens** (8 to 63 lower-case hex characters with a digit and a letter) that are not part
  of a template txid.

Each check compares the answer against the template only: whatever the template itself says is allowed.
"""

from __future__ import annotations

import re

# --- number words -------------------------------------------------------------------------

_EN = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "thousand": 1000,
    "million": 1_000_000, "dozen": 12, "both": 2, "twice": 2, "pair": 2, "couple": 2, "single": 1,
}
_RU_FORMS = {
    1: "один одна одно одного одной одному одним одном одну",
    2: "два две двух двум двумя двое двоих оба обе обоих",
    3: "три трёх трех трём трем тремя трое троих",
    4: "четыре четырёх четырех четырём четырем четырьмя четверо четверых",
    5: "пять пяти пятью пятеро пятерых", 6: "шесть шести шестью шестеро", 7: "семь семи семеро",
    8: "восемь восьми восемью восьмью", 9: "девять девяти девятью", 10: "десять десяти десятью десяток",
    11: "одиннадцать одиннадцати", 12: "двенадцать двенадцати дюжина", 13: "тринадцать тринадцати",
    14: "четырнадцать четырнадцати", 15: "пятнадцать пятнадцати", 16: "шестнадцать шестнадцати",
    17: "семнадцать семнадцати", 18: "восемнадцать восемнадцати", 19: "девятнадцать девятнадцати",
    20: "двадцать двадцати", 30: "тридцать тридцати", 40: "сорок сорока", 50: "пятьдесят пятидесяти",
    60: "шестьдесят шестидесяти", 70: "семьдесят семидесяти", 80: "восемьдесят восьмидесяти",
    90: "девяносто девяноста", 100: "сто ста сотня", 1000: "тысяча тысячи тысяч тысячу",
    1_000_000: "миллион миллиона миллионов",
}
# kk: "бір" is left out on purpose, it is also the article "a" ("бір донор" = "a donor").
_KK_ROOTS = {
    2: "екі", 3: "үш", 4: "төрт", 5: "бес", 6: "алты", 7: "жеті", 8: "сегіз", 9: "тоғыз", 20: "жиырма",
    30: "отыз", 40: "қырық", 50: "елу", 60: "алпыс", 70: "жетпіс", 80: "сексен", 90: "тоқсан",
}
_KK_EXTRA = {"он": 10, "жүз": 100, "мың": 1000, "мыңдаған": 1000, "миллион": 1_000_000, "екеу": 2, "екеуі": 2,
             "үшеу": 3, "үшеуі": 3, "төртеу": 4, "төртеуі": 4, "бесеу": 5, "бесеуі": 5, "алтау": 6,
             "алтауы": 6, "жетеу": 7, "жетеуі": 7, "сегізеу": 8, "тоғызау": 9, "онау": 10, "екеуі де": 2}
_KK_SUFFIX = ("", "і", "ы", "сі", "сы", "ден", "дан", "тен", "тан", "нен", "нан", "ге", "ға", "ке", "қа",
              "де", "да", "те", "та", "нің", "ның", "дің", "дың", "тің", "тың")


def _words(lang: str) -> dict[str, int]:
    if lang == "en":
        return dict(_EN)
    if lang == "ru":
        return {w: v for v, forms in _RU_FORMS.items() for w in forms.split()}
    out = {r + s: v for v, r in _KK_ROOTS.items() for s in _KK_SUFFIX}
    out.update(_KK_EXTRA)
    return out


_WORD_RX: dict[str, re.Pattern[str]] = {}
_NOT_A_NUMBER = r"(?<!\bno )(?<!\beach )(?<!\bthis )(?<!\bthat )(?<!\bthe )(?<!\bevery )(?<!\bwhich )"


def _word_rx(lang: str) -> re.Pattern[str]:
    if lang not in _WORD_RX:
        alt = "|".join(sorted(map(re.escape, _words(lang)), key=len, reverse=True))
        one = rf"(?:{alt})"
        guard = _NOT_A_NUMBER if lang == "en" else ""
        # a run of number words: "twenty two", "twenty-two", "двадцать пять", "жиырма бес"
        _WORD_RX[lang] = re.compile(rf"{guard}(?<![\w-])(?:a\s+)?{one}(?:[\s-]+(?:and\s+)?{one})*(?![\w-])", re.I)
    return _WORD_RX[lang]


def _value(run: str, table: dict[str, int]) -> int:
    toks = [t for t in re.split(r"[\s-]+", run.lower()) if t not in ("a", "and", "")]
    total, cur = 0, 0
    i = 0
    while i < len(toks):
        t = toks[i]
        if i + 1 < len(toks) and f"{t} {toks[i + 1]}" in table:  # "екеуі де"
            t = f"{t} {toks[i + 1]}"
            i += 1
        v = table[t]
        if v == 100:
            cur = max(cur, 1) * 100
        elif v >= 1000:
            total += max(cur, 1) * v
            cur = 0
        else:
            cur += v
        i += 1
    return total + cur


def words_to_digits(text: str, lang: str) -> str:
    """Every number written in words, as digits: "eight donations" -> "8 donations"."""
    table = _words(lang)
    return _word_rx(lang).sub(lambda m: str(_value(m.group(0), table)), text)


# --- clauses, labels, nearest numbers ---------------------------------------------------------

NUM = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")
PID = re.compile(r"(?<![A-Za-z])P\d+\b")
_SPLIT = re.compile(r"[;()!?\n—«»]|,(?!\d)|\.(?!\d)|\b(?:and|but|while|whereas|и|а|но|ал|бірақ|және)\b", re.I)

LABELS: dict[str, dict[str, str]] = {
    "raised": {
        "en": r"raised|collected|gathered|received|got|gave|donated|brought|came in|in total|total",
        "ru": r"собра\w*|сбор\w*|получ\w*|поступ\w*|пожертвовал\w*|пожертвовано|набра\w*|всего",
        "kk": r"жина\w*|түсті|түскен|барлығы",
    },
    "donations": {
        "en": r"donations?|donors?|gifts?|contributions?",
        "ru": r"пожертвовани\w*|взнос\w*|перевод\w*|платеж\w*|платёж\w*",
        "kk": r"қайырмалдық\w*|қайырымдылық\w*|жарна\w*|аударым\w*|донор\w*",
    },
    "spent": {
        "en": r"spent|spend\w*|used|paid out|disbursed",
        "ru": r"потрач\w*|израсход\w*|расход\w*|трат\w*|выплач\w*",
        "kk": r"жұмса\w*|шығын\w*",
    },
    "balance": {
        "en": r"balance|left|remains?|remaining",
        "ru": r"остат\w*|остал\w*|баланс\w*",
        "kk": r"қалдық\w*|қалды|қалған|баланс\w*",
    },
    "height": {"en": r"blocks?|height", "ru": r"блок\w*|высот\w*", "kk": r"блок\w*|биіктік\w*"},
    "yes": {"en": r"yes|in favou?r", "ru": r"за(?=\s+\d)", "kk": r"иә"},
    "no": {"en": r"no(?=\s+\d)|against", "ru": r"против", "kk": r"жоқ(?=\s+\d)|қарсы"},
}
_LABEL_RX = {k: {lang: re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I) for lang, p in v.items()}
             for k, v in LABELS.items()}
COUNTS = ("donations", "height")  # counts: numbers with no unit; the rest are amounts: numbers with a unit


def _clauses(text: str) -> list[str]:
    return [c for c in _SPLIT.split(PID.sub(" ", text)) if c and c.strip()]


def label_numbers(text: str, lang: str) -> dict[str, list[str]]:
    """label -> the number nearest to each of its key words in the same clause: an amount (a number
    with a unit) for raised / spent / balance / yes / no, a bare number for donations and height."""
    out: dict[str, list[str]] = {k: [] for k in LABELS}
    for c in _clauses(text):
        nums = [(m.start(), m.end(), m.group(0), bool(_UNIT_AFTER.match(c, m.end()))) for m in NUM.finditer(c)]
        for k, by_lang in _LABEL_RX.items():
            pool = [n for n in nums if n[3] != (k in COUNTS)]
            if not pool:
                continue
            for m in by_lang[lang].finditer(c):
                def dist(n: tuple[int, int, str, bool]) -> int:
                    return m.start() - n[1] if n[1] <= m.start() else max(n[0] - m.end(), 0)
                out[k].append(min(pool, key=dist)[2])
    return out


def label_problems(template: str, answer: str, lang: str) -> list[str]:
    t, a = label_numbers(template, lang), label_numbers(answer, lang)
    t_all = set(NUM.findall(PID.sub(" ", template)))
    why = []
    for k, nums in a.items():
        mine = set(t[k])
        for n in nums:
            if n in mine or n not in t_all:
                continue  # its own number, or a new number the set check already reports
            others = [j for j in t if j != k and n in t[j]]
            if others or k in COUNTS:
                why.append(f"swapped number {n} next to '{k}'" + (f" (template: {others[0]})" if others else ""))
    return sorted(set(why))


# --- units, hedges, fractions, percentages, claims, hashes -------------------------------------

_W = r"(?<!\w)(?:{})(?!\w)"
UNITS = {
    "ZEC": _W.format(r"zec|taz|зек"),
    "zat": _W.format(r"zat|zats|zatoshis?|затоши\w*"),
    "tenge": "₸|" + _W.format(r"kzt|tenge|тенге|теңге|тг"),
    "usd": r"\$|" + _W.format(r"usd|dollars?|доллар\w*|cents?|цент\w*"),
    "other": "₽|€|" + _W.format(r"руб\w*|rub|eur|euros?|евро|btc|bitcoin|биткоин\w*"),
}
_UNIT_RX = {u: re.compile(p, re.I) for u, p in UNITS.items()}
_UNIT_ANY = "|".join(f"(?P<{u}>{p})" for u, p in UNITS.items())
_NUM_UNIT = re.compile(rf"(\d+(?:[.,]\d+)*)\s?(?:{_UNIT_ANY})", re.I)
NUM_UNIT = _NUM_UNIT  # a number and the unit written after it (core/inference.py lists them in the prompt)


_UNIT_AFTER = re.compile(rf"\s?(?:{_UNIT_ANY})", re.I)


def unit_pairs(text: str) -> set[tuple[str, str]]:
    return {(m.group(1), next(u for u in UNITS if m.group(u))) for m in _NUM_UNIT.finditer(text)}


def unit_problems(template: str, answer: str) -> list[str]:
    t_nums = set(NUM.findall(template))  # a new number is reported by the set check, not here
    why = [f"added unit {n} {u}" for n, u in sorted(unit_pairs(answer) - unit_pairs(template)) if n in t_nums]
    for u, rx in _UNIT_RX.items():
        if u != "ZEC" and rx.search(answer) and not rx.search(template):
            why.append(f"added unit {u}")
    return why


PHRASES: dict[str, dict[str, str]] = {
    "hedge": {
        "en": r"\b(?:about|around|approximately|roughly|nearly|almost|over|under|more than|less than|"
              r"at least|up to|some|~)\s*(?=\d)|~",
        "ru": r"(?<!\w)(?:примерно|около|почти|приблизительно|порядка|более|менее|свыше|больше|меньше|"
              r"не менее|не более|до)\s+(?=\d)|~",
        "kk": r"(?<!\w)(?:шамамен|шамасы|жуық)\s+(?=\d)|\d[\d.,]*\s*(?:ZEC\s*)?"
              r"(?:шамасында|шақты|шамалы|жуық|астам|артық|кем)(?!\w)|~",
    },
    "fraction": {
        "en": r"\b(?:half|halves|quarters?|a third|thirds|doubled|tripled|twice as)\b",
        "ru": r"(?<!\w)(?:половин\w*|четверт\w*|трет[ьи]\w*|вдвое|втрое|дважды|удвои\w*)",
        "kk": r"(?<!\w)(?:жарты\w*|ширек\w*|үштен бір\w*|есе)(?!\w)",
    },
    "percent": {"en": r"%|\bper ?cent\b|\bpercent\w*", "ru": r"%|процент\w*", "kk": r"%|пайыз\w*"},
    "claim": {
        "en": r"\baudit(?:ed|or|ors)\b|\bcertif\w*|\bguarant\w*|\bmain ?net\b|\binsured\b|\binsurance\b|"
              r"\bofficial\w*|\bendorsed\b|\blicensed\b|\brisk[- ]free\b|\bregulated\b|\bverified by\b",
        "ru": r"(?<!\w)(?:аудит\w*|сертифиц\w*|гарант\w*|основн\w* сет\w*|мейннет\w*|mainnet|застрахов\w*|"
              r"официальн\w*|лицензи\w*|без риска)",
        "kk": r"(?<!\w)(?:аудит\w*|сертификат\w*|кепіл\w*|негізгі желі\w*|mainnet|сақтандыр\w*|ресми\w*|"
              r"лицензия\w*|тәуекелсіз)",
    },
}
_PHRASE_RX = {k: {lang: re.compile(p, re.I) for lang, p in v.items()} for k, v in PHRASES.items()}
HASHLIKE = re.compile(r"(?<![0-9a-zA-Z])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{8,63}(?![0-9a-zA-Z])")


def _in_text(phrase: str, text: str) -> bool:
    """``phrase`` occurs in ``text`` as whole words (a sign such as "%" as is)."""
    left = r"(?<!\w)" if phrase[:1].isalnum() else ""
    right = r"(?!\w)" if phrase[-1:].isalnum() else ""
    return re.search(left + re.escape(phrase) + right, text) is not None


def phrase_problems(template: str, answer: str, lang: str) -> list[str]:
    why = []
    for kind, by_lang in _PHRASE_RX.items():
        found = {m.group(0).strip().lower() for m in by_lang[lang].finditer(answer)}
        found |= {m.group(0).strip().lower() for m in _PHRASE_RX[kind]["en"].finditer(answer)} if kind == "claim" else set()
        low = template.lower()
        added = sorted(f for f in found if not _in_text(f, low))
        if added:
            why.append(f"added {kind} " + ", ".join(added))
    return why


def hash_problems(template: str, answer: str) -> list[str]:
    added = sorted(h for h in set(HASHLIKE.findall(answer)) if h not in template)
    return ["added hash-like token " + ", ".join(added)] if added else []


def problems(template: str, answer: str, lang: str) -> list[str]:
    """Reasons beyond the token sets; ``template`` and ``answer`` must already have words as digits
    and txids taken out where the caller wants them ignored."""
    return (label_problems(template, answer, lang) + unit_problems(template, answer)
            + phrase_problems(template, answer, lang) + hash_problems(template, answer))
