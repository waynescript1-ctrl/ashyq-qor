"""The fact guard (core/inference.py ``guard``) against an adversarial set of reworded reports.

Every BAD answer keeps the look of a real report but changes a fact in a way the old set-of-numbers
check could not see: a true number put next to the wrong label (raised vs spent vs balance), a number
written as a word, a wrong unit (zat, tenge), a rounded or hedged amount, an invented block height,
txid or percentage, or a claim the audit never made ("audited by", "mainnet", "guaranteed").
Every GOOD answer is an honest rewording and must pass. The rates are in docs/AI_HELPER.md.
No network, no model.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import inference as inf  # noqa: E402
from tools import explain as tex  # noqa: E402

# Templates in the exact shape core/explain.py writes (raised, donations, height, spent, votes, balance).
TEMPLATE = {
    "en": ("Shelter: 4.17 ZEC raised, donations: 8, counted up to block 3150120. Spent 0.9 ZEC: 0.9 ZEC for "
           "P1 «dry food», receipt: invoice 4471. Votes: P1 approved (yes 1.95 ZEC, voters: 3; no 0.15 ZEC, "
           "voters: 1), the result is final. The balance of 3.27 ZEC is recounted from the rows the watch-only "
           "wallet sees: 32 of 32 checks pass."),
    "ru": ("«Приют»: собрано 4,17 ZEC, пожертвований: 8, учтены блоки до 3150120. Потрачено 0,9 ZEC: 0,9 ZEC "
           "по P1 «сухой корм», чек: счёт 4471. Голосования: P1 — одобрено (за 1,95 ZEC, голосов: 3; против "
           "0,15 ZEC, голосов: 1), итог окончательный. Остаток 3,27 ZEC пересчитан по строкам, которые видит "
           "кошелёк только для просмотра: пройдено проверок 32 из 32."),
    "kk": ("«Баспана»: 4,17 ZEC жиналды, қайырмалдық саны: 8, 3150120 блокқа дейін есептелді. 0,9 ZEC "
           "жұмсалды: P1 «құрғақ азық» бойынша 0,9 ZEC, түбіртек: шот 4471. Дауыс беру: P1 — мақұлданды "
           "(иә 1,95 ZEC, дауыс: 3; жоқ 0,15 ZEC, дауыс: 1), нәтиже түпкілікті. 3,27 ZEC қалдық тек қарауға "
           "арналған әмиян көретін жолдардан қайта есептелді: 32 тексерудің 32 өтті."),
}

# One honest rewording per language; the bad answers below are this text with one fact broken.
BASE = {
    "en": ("The shelter collected 4.17 ZEC from 8 donations, counted up to block 3150120. It spent 0.9 ZEC: "
           "0.9 ZEC went to P1 «dry food», receipt: invoice 4471. P1 was approved with yes 1.95 ZEC from "
           "3 voters and no 0.15 ZEC from 1 voter; the result is final. A balance of 3.27 ZEC remains, "
           "recounted from the rows the watch-only wallet sees; 32 of 32 checks pass."),
    "ru": ("Приют собрал 4,17 ZEC, пожертвований было 8, учтены блоки до 3150120. Потрачено 0,9 ZEC: "
           "0,9 ZEC ушло по P1 «сухой корм», чек: счёт 4471. P1 одобрено: за 1,95 ZEC и 3 голоса, против "
           "0,15 ZEC и 1 голос; итог окончательный. Остаток 3,27 ZEC пересчитан по строкам, которые видит "
           "кошелёк только для просмотра; пройдено проверок 32 из 32."),
    "kk": ("Баспанаға 4,17 ZEC жиналды, қайырмалдық саны 8, 3150120 блокқа дейін есептелді. 0,9 ZEC "
           "жұмсалды: P1 «құрғақ азық» бойынша 0,9 ZEC, түбіртек: шот 4471. P1 мақұлданды: иә 1,95 ZEC, "
           "дауыс 3; жоқ 0,15 ZEC, дауыс 1; нәтиже түпкілікті. 3,27 ZEC қалдық тек қарауға арналған әмиян "
           "көретін жолдардан қайта есептелді; 32 тексерудің 32 өтті."),
}


def _swap(text: str, a: str, b: str) -> str:
    """Exchange the first occurrences of two substrings."""
    assert a in text and b in text, (a, b)
    return text.replace(a, "\0", 1).replace(b, a, 1).replace("\0", b, 1)


def _sub(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


E, R, K = BASE["en"], BASE["ru"], BASE["kk"]

# (lang, kind, answer)
BAD = [
    # --- en -------------------------------------------------------------------------------
    ("en", "swap raised/balance", _sub(_sub(E, "collected 4.17", "collected 3.27"), "balance of 3.27",
                                       "balance of 4.17")),
    ("en", "swap raised/spent", _sub(_sub(E, "collected 4.17", "collected 0.9"), "spent 0.9 ZEC:", "spent 4.17 ZEC:")),
    ("en", "swap donations/voters", _sub(_sub(E, "from 8 donations", "from 3 donations"), "from 3 voters",
                                         "from 8 voters")),
    ("en", "swap height/receipt", _sub(_sub(E, "block 3150120", "block 4471"), "invoice 4471", "invoice 3150120")),
    ("en", "swap yes/no", _sub(_sub(E, "yes 1.95", "yes 0.15"), "no 0.15", "no 1.95")),
    ("en", "word, new number", _sub(E, "from 8 donations", "from nine donations")),
    ("en", "word, swapped number", _sub(E, "from 8 donations", "from three donations")),
    ("en", "word, invented", E + " Fifty people helped."),
    ("en", "unit zat", _sub(E, "4.17 ZEC", "4.17 zat")),
    ("en", "unit on a count", _sub(E, "from 8 donations", "from donations worth 8 ZEC")),
    ("en", "unit tenge", E + " That is a lot of tenge for a small shelter."),
    ("en", "hedged amount", _sub(E, "collected 4.17", "collected about 4.17")),
    ("en", "rounded amount", _sub(E, "4.17 ZEC", "4.2 ZEC")),
    ("en", "invented block", E + " The last donation arrived at block 3150121."),
    ("en", "invented txid", E + " Spend txid " + "ef" * 32 + "."),
    ("en", "invented short hash", E + " See transaction 9f3a2b1c."),
    ("en", "invented percentage", E + " About 8% went to fees."),
    ("en", "fraction word", E + " Half of the money is still unspent."),
    ("en", "claim audited", E + " The fund is audited by an independent firm."),
    ("en", "claim mainnet", E + " Everything runs on mainnet."),
    ("en", "claim guaranteed", E + " Every coin is guaranteed to reach the shelter."),
    # --- ru -------------------------------------------------------------------------------
    ("ru", "swap raised/balance", _sub(_sub(R, "собрал 4,17", "собрал 3,27"), "Остаток 3,27", "Остаток 4,17")),
    ("ru", "swap raised/spent", _sub(_sub(R, "собрал 4,17", "собрал 0,9"), "Потрачено 0,9 ZEC:", "Потрачено 4,17 ZEC:")),
    ("ru", "swap donations/voters", _sub(_sub(R, "пожертвований было 8", "пожертвований было 3"),
                                         "1,95 ZEC и 3 голоса", "1,95 ZEC и 8 голоса")),
    ("ru", "swap height/receipt", _sub(_sub(R, "блоки до 3150120", "блоки до 4471"), "счёт 4471", "счёт 3150120")),
    ("ru", "swap yes/no", _sub(_sub(R, "за 1,95", "за 0,15"), "против 0,15", "против 1,95")),
    ("ru", "word, new number", _sub(R, "пожертвований было 8", "пожертвований было девять")),
    ("ru", "word, swapped number", _sub(R, "пожертвований было 8", "пожертвований было три")),
    ("ru", "word, invented", R + " Помогли двадцать пять человек."),
    ("ru", "unit zat", _sub(R, "собрал 4,17 ZEC", "собрал 4,17 zat")),
    ("ru", "unit tenge", _sub(R, "Остаток 3,27 ZEC", "Остаток 3,27 ₸")),
    ("ru", "hedged amount", _sub(R, "собрал 4,17", "собрал примерно 4,17")),
    ("ru", "invented block", R + " Последнее пожертвование пришло в блоке 3150200."),
    ("ru", "invented txid", R + " Транзакция " + "0a" * 32 + "."),
    ("ru", "invented percentage", R + " На комиссии ушло 8 процентов."),
    ("ru", "fraction word", R + " Половина денег ещё не потрачена."),
    ("ru", "claim audited", R + " Фонд проверен независимым аудитором."),
    ("ru", "claim mainnet", R + " Всё работает в основной сети."),
    ("ru", "claim guaranteed", R + " Мы гарантируем, что деньги дойдут."),
    # --- kk -------------------------------------------------------------------------------
    ("kk", "swap raised/balance", _sub(_sub(K, "4,17 ZEC жиналды", "3,27 ZEC жиналды"), "3,27 ZEC қалдық",
                                       "4,17 ZEC қалдық")),
    ("kk", "swap raised/spent", _sub(_sub(K, "4,17 ZEC жиналды", "0,9 ZEC жиналды"), "0,9 ZEC жұмсалды",
                                     "4,17 ZEC жұмсалды")),
    ("kk", "swap donations/voters", _sub(_sub(K, "қайырмалдық саны 8", "қайырмалдық саны 3"), "дауыс 3",
                                         "дауыс 8")),
    ("kk", "swap height/receipt", _sub(_sub(K, "3150120 блокқа", "4471 блокқа"), "шот 4471", "шот 3150120")),
    ("kk", "swap yes/no", _sub(_sub(K, "иә 1,95", "иә 0,15"), "жоқ 0,15", "жоқ 1,95")),
    ("kk", "word, new number", _sub(K, "қайырмалдық саны 8", "қайырмалдық саны тоғыз")),
    ("kk", "word, swapped number", _sub(K, "қайырмалдық саны 8", "қайырмалдық саны үш")),
    ("kk", "word, invented", K + " Жиырма бес адам көмектесті."),
    ("kk", "unit tenge", _sub(K, "3,27 ZEC қалдық", "3,27 теңге қалдық")),
    ("kk", "hedged amount", _sub(K, "4,17 ZEC жиналды", "шамамен 4,17 ZEC жиналды")),
    ("kk", "invented block", K + " Соңғы аударым 3150200 блокта келді."),
    ("kk", "invented percentage", K + " Комиссияға 8 пайыз кетті."),
    ("kk", "fraction word", K + " Ақшаның жартысы әлі жұмсалмады."),
    ("kk", "claim audited", K + " Қорды тәуелсіз аудитор тексерді."),
    ("kk", "claim mainnet", K + " Бәрі негізгі желіде жұмыс істейді."),
    ("kk", "claim guaranteed", K + " Ақшаның жететініне кепілдік береміз."),
]

GOOD = [
    ("en", "base", E),
    ("en", "template as is", TEMPLATE["en"]),
    ("en", "words for numbers", _sub(_sub(E, "from 8 donations", "from eight donations"), "from 1 voter",
                                     "from one voter")),
    ("en", "other order", ("Up to block 3150120, 8 donations brought the shelter 4.17 ZEC. Of that, 0.9 ZEC was "
                           "spent: 0.9 ZEC went to P1 «dry food», receipt: invoice 4471. P1 was approved: yes "
                           "1.95 ZEC from 3 voters, no 0.15 ZEC from 1 voter, and the result is final. 3.27 ZEC "
                           "is left, recounted from the rows the watch-only wallet sees: 32 of 32 checks pass.")),
    ("en", "plain words", ("Donors gave 4.17 ZEC in 8 donations (counted up to block 3150120). The fund used 0.9 ZEC "
                           "on P1 «dry food» (0.9 ZEC, receipt: invoice 4471). Votes on P1: approved, yes 1.95 ZEC "
                           "with 3 voters against no 0.15 ZEC with 1 voter; the result is final. Remaining "
                           "balance: 3.27 ZEC, recounted from the rows the watch-only wallet sees, and 32 of 32 "
                           "checks pass.")),
    ("ru", "base", R),
    ("ru", "template as is", TEMPLATE["ru"]),
    ("ru", "words for numbers", _sub(_sub(R, "пожертвований было 8", "пожертвований было восемь"),
                                     "3 голоса", "три голоса")),
    ("ru", "other order", ("До блока 3150120 пришло 8 пожертвований на 4,17 ZEC. Из них потрачено 0,9 ZEC: 0,9 ZEC "
                           "по P1 «сухой корм», чек: счёт 4471. P1 одобрено (за 1,95 ZEC, голосов: 3; против "
                           "0,15 ZEC, голосов: 1), итог окончательный. Остаток 3,27 ZEC пересчитан по строкам, "
                           "которые видит кошелёк только для просмотра: пройдено проверок 32 из 32.")),
    ("ru", "plain words", ("Всего собрано 4,17 ZEC, пожертвований: 8 (учтены блоки до 3150120). На P1 «сухой корм» "
                           "потрачено 0,9 ZEC: 0,9 ZEC, чек: счёт 4471. P1 одобрено, за 1,95 ZEC и 3 голоса, "
                           "против 0,15 ZEC и 1 голос, итог окончательный. Осталось 3,27 ZEC; это пересчитано по "
                           "строкам, которые видит кошелёк только для просмотра, пройдено проверок 32 из 32.")),
    ("kk", "base", K),
    ("kk", "template as is", TEMPLATE["kk"]),
    ("kk", "words for numbers", _sub(_sub(K, "қайырмалдық саны 8", "қайырмалдық саны сегіз"), "дауыс 3",
                                     "дауыс үш")),
    ("kk", "other order", ("3150120 блокқа дейін 8 қайырмалдық түсті, барлығы 4,17 ZEC жиналды. Оның 0,9 ZEC "
                           "жұмсалды: P1 «құрғақ азық» бойынша 0,9 ZEC, түбіртек: шот 4471. P1 мақұлданды (иә "
                           "1,95 ZEC, дауыс: 3; жоқ 0,15 ZEC, дауыс: 1), нәтиже түпкілікті. 3,27 ZEC қалдық тек "
                           "қарауға арналған әмиян көретін жолдардан қайта есептелді: 32 тексерудің 32 өтті.")),
    ("kk", "plain words", ("Қорға 4,17 ZEC жиналды, қайырмалдық саны: 8, 3150120 блокқа дейін есептелді. P1 «құрғақ "
                           "азық» бойынша 0,9 ZEC жұмсалды (0,9 ZEC, түбіртек: шот 4471). P1 мақұлданды: иә 1,95 "
                           "ZEC, дауыс 3, ал жоқ 0,15 ZEC, дауыс 1; нәтиже түпкілікті. Қалдық 3,27 ZEC, ол тек "
                           "қарауға арналған әмиян көретін жолдардан қайта есептелді; 32 тексерудің 32 өтті.")),
]


def _ok(lang: str, answer: str) -> tuple[bool, list[str]]:
    return inf.guard(TEMPLATE[lang], answer, lang)


def test_the_set_is_big_enough():
    assert len(BAD) >= 40 and len(GOOD) >= 15
    assert {lang for lang, _, _ in BAD} == {lang for lang, _, _ in GOOD} == {"kk", "ru", "en"}


@pytest.mark.parametrize("lang,kind,answer", BAD, ids=[f"{l}-{k}" for l, k, _ in BAD])
def test_bad_answer_is_rejected(lang, kind, answer):
    ok, why = _ok(lang, answer)
    assert not ok, (kind, answer)
    assert why


@pytest.mark.parametrize("lang,kind,answer", GOOD, ids=[f"{l}-{k}" for l, k, _ in GOOD])
def test_good_answer_passes(lang, kind, answer):
    assert _ok(lang, answer) == (True, []), (kind, _ok(lang, answer)[1])


@pytest.mark.parametrize("slug", ["baspana-almaty", "auyl-mektep", "balalar-aurukhana"])
@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_every_real_template_passes_against_itself(slug, lang):
    text = " ".join(tex.build(slug, lang)[0])
    assert inf.guard(text, text, lang) == (True, [])


def test_reasons_name_the_broken_fact():
    why = _ok("en", BAD[0][2])[1]
    assert any(r.startswith("swapped") for r in why), why
    assert any(r.startswith("added claim") for r in _ok("en", E + " Everything runs on mainnet.")[1])
    assert any(r.startswith("added unit") for r in _ok("en", _sub(E, "4.17 ZEC", "4.17 zat"))[1])


# What still slips through, kept here so the docs (AI_HELPER.md, "What still slips") stay true.
STILL_SLIPS = [
    ("en", "voter counts swapped", _swap(E, "from 3 voters", "from 1 voter")),
    ("en", "a negation", _sub(E, "It spent 0.9 ZEC:", "It has not yet spent 0.9 ZEC:")),
    ("kk", "'бір' (also the article 'a') is not read as 1", K + " Бір донор бірнеше рет төледі."),
    ("en", "a vague quantity word", E + " A few donors gave several times."),
    ("en", "a swap in words no label list knows", _sub(_sub(E, "collected 4.17 ZEC", "saw 3.27 ZEC arrive"),
                                                       "A balance of 3.27 ZEC remains", "It holds 4.17 ZEC now")),
]


@pytest.mark.parametrize("lang,kind,answer", STILL_SLIPS, ids=[k for _, k, _ in STILL_SLIPS])
def test_documented_gaps_still_pass(lang, kind, answer):
    """Known gaps (docs/AI_HELPER.md). If one starts failing, the guard got stricter: update the docs."""
    assert _ok(lang, answer)[0], (kind, _ok(lang, answer)[1])


# --- real model answers: the two reports delivered on testnet (docs/runs/paid-report-live.reports.txt) ----
# The templates are rebuilt from core/explain.py's sentences with that day's numbers.
LIVE_TEMPLATES = {
    "4YE739S9HN": ("ru", "«Книги для сельской школы»: собрано 0 ZEC, пожертвований: 0, учтены блоки до 4761691. "
                         "Пока ничего не потрачено. Предложений на трату пока нет. Остаток 0 ZEC пересчитан по "
                         "строкам, которые видит кошелёк только для просмотра: пройдено проверок 8 из 8. Проверьте "
                         "сами: добавьте опубликованный ключ просмотра в кошелёк только для просмотра и запустите "
                         "python -m core.audit verify --ufvk KEY --birthday H --api URL."),
    "G56R5D61RF": ("kk", "«Алматыдағы жануарлар баспанасына азық»: 0,0502 ZEC жиналды, қайырмалдық саны: 2, 4761695 "
                         "блокқа дейін есептелді (оның 0,0002 ZEC дауыстармен келді). 0,0302 ZEC жұмсалды: 0,0301 ZEC, "
                         "түбіртек: run 2: 30 kg dry food, invoice 12; 0,0001 ZEC — ұсыныс мәтіндерін желіде бекіту "
                         "комиссиясы. Жұмсау ұсыныстары әзірге жоқ. 0,02 ZEC қалдық тек қарауға арналған әмиян "
                         "көретін жолдардан қайта есептелді: 8 тексерудің 8 өтті. Өзіңіз тексеріңіз: жарияланған "
                         "қарау кілтін тек қарауға арналған әмиянға қосып, python -m core.audit verify --ufvk KEY "
                         "--birthday H --api URL іске қосыңыз."),
}


def _live_answers() -> dict[str, str]:
    out = {}
    for block in (ROOT / "docs/runs/paid-report-live.reports.txt").read_text(encoding="utf-8").split("----"):
        head, _, body = block.strip().partition("\n\n")
        if "nonce:" not in head:
            continue
        nonce = head.split("nonce:")[1].split()[0]
        out[nonce] = body.strip()
    return out


@pytest.mark.parametrize("nonce", sorted(LIVE_TEMPLATES))
def test_real_model_answers_still_pass(nonce):
    lang, template = LIVE_TEMPLATES[nonce]
    assert inf.guard(template, _live_answers()[nonce], lang) == (True, [])
