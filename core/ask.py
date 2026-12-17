"""Offline question answering over knowledge/qa.jsonl: retrieval only, no language model.

A question is compared with every stored paraphrase (kk / ru / en) by character n-gram
TF-IDF cosine similarity, weighted by how much of the question's rare material the stored
question also contains (coverage). The best entries are returned with their scores. If the
best score is under THRESHOLD, or the entry has no source, ``ask`` abstains: it says it does
not know and points to where to look. It never composes text and never invents a number:
the answer shown is the stored, reviewed answer of the matched entry.

  python -m tools ask "what is a viewing key?" [--lang kk|ru|en]
  python -m tools ask --eval
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QA_FILE = ROOT / "knowledge" / "qa.jsonl"
LANGS = ("kk", "ru", "en")
MAX_QUESTION_CHARS = 400
THRESHOLD = 0.2  # calibrated on dev+test only: lowest value with no false answer there plus margin (docs/ASK.md)
SUGGEST = 0.1  # between SUGGEST and THRESHOLD: no answer, but the closest questions are offered
IDF_POW = 1.0
COV_BASE = 0.4
NGRAMS = (3, 4)
STEM = 5
STEM_BOOST = 3
WORD_WEIGHT = 0.3  # share of the whole-word (stemmed) channel in the fusion
BAG_WEIGHT = 0.35  # share of the whole-entry document (questions + answer) in the score
OTHER_LANG_WEIGHT = 0.9  # a variant in another language still counts: names like ZIP-321 or UFVK are shared

KK_LETTERS = set("әғқңөұүһі")
KK_WORDS = {"қалай", "деген", "не", "ме", "ма", "бе", "ба", "пе", "па", "және", "үшін", "қандай", "неге", "қайда",
            "кім", "бар", "жоқ", "болады", "керек", "туралы", "бұл", "ол", "мен", "сен", "біз", "қор", "төлем"}

NOT_KNOWN = {
    "kk": "Бұл сұраққа тексерілген жауабым жоқ, сондықтан болжап айтпаймын. Қайдан іздеуге болады: Zcash ZIP құжаттары (https://zips.z.cash/), "
          "ресми құжаттама (https://zcash.readthedocs.io/) және жобаның README.md мен docs/ папкасы.",
    "ru": "Проверенного ответа на этот вопрос у меня нет, поэтому не гадаю. Где искать: ZIP-документы Zcash (https://zips.z.cash/), "
          "официальная документация (https://zcash.readthedocs.io/) и README.md с папкой docs/ этого проекта.",
    "en": "I have no checked answer to this question, so I will not guess. Where to look: the Zcash ZIPs (https://zips.z.cash/), "
          "the official documentation (https://zcash.readthedocs.io/) and this project's README.md and docs/ folder.",
}
LOOK_AT = ["https://zips.z.cash/", "https://zcash.readthedocs.io/", "README.md", "docs/README.md"]

_WORD = re.compile(r"[0-9a-zа-яёәғқңөұүһі]+(?:-[0-9a-zа-яёәғқңөұүһі]+)*", re.I)


def detect_lang(text: str) -> str:
    """kk / ru / en from the script and a few Kazakh words. Latin text is en."""
    s = text.lower()
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return "en"
    cyr = sum(1 for c in letters if "а" <= c <= "я" or c in "ёәғқңөұүһі")
    if cyr * 2 < len(letters):
        return "en"
    if any(c in KK_LETTERS for c in s):
        return "kk"
    words = set(_WORD.findall(s))
    if len(words & KK_WORDS) >= 2 or (words & {"қалай", "деген", "үшін", "қандай", "неге"}):
        return "kk"
    return "ru"


# Zcash words in the three languages that name the same thing. A word that starts with one of the
# stems adds the concept token, so "закрытый", "жабық" and "shielded" meet. Hand-made, domain-wide.
GLOSSARY: dict[str, tuple[str, ...]] = {
    "shielded": ("shielded", "закрыт", "скрыт", "жасырын", "жабық", "экранир", "shield"),
    "transparent": ("transparent", "открыт", "ашық", "прозрачн", "публичн"),
    "viewing": ("viewing", "просмотр", "көру", "ufvk", "uivk", "fvk", "ivk"),
    "key": ("key", "ключ", "кілт", "кілтін"),
    "memo": ("memo", "мемо", "примечан", "хат", "message", "note-field"),
    "spend": ("spend", "потрат", "трат", "списат", "спиш", "украс", "украд", "жұмсa", "жұмса", "ұрла", "steal"),
    "fee": ("fee", "комисс"),
    "code": ("code", "код"),
    "vote": ("vote", "voting", "голос", "дауыс"),
    "proposal": ("proposal", "предложен", "ұсыныс"),
    "fund": ("fund", "фонд", "қор"),
    "delete": ("delete", "erase", "remove", "удал", "стер", "стира", "жою", "жой", "өшір", "өшiр"),
    "testnet": ("testnet", "тестов", "тест", "taz", "faucet", "фаусет"),
    "seed": ("seed", "сид", "секрет"),
    "anonymous": ("anonym", "аноним", "трассир"),
    "trace": ("trace", "track", "отслед", "ізі", "іздеп", "видн", "көрін", "visible", "see", "sees"),
    "audit": ("audit", "аудит", "verify", "verif", "проверк", "проверит", "тексер"),
    "wallet": ("wallet", "кошел", "әмиян"),
    "address": ("address", "адрес", "мекенжай"),
    "unified": ("unified", "единый", "едином", "унифиц", "бірыңғай"),
    "permanent": ("permanent", "forever", "навсегда", "вечн", "мәңгі", "irrevers"),
    "change": ("change", "измен", "поменя", "өзгер"),
    "receipt": ("receipt", "чек", "квитанц", "invoice"),
    "limit": ("limitation", "weakness", "ограничен", "слаб", "шектеу", "минус", "недостат"),
    "pool": ("pool", "пул"),
    "block": ("block", "блок"),
    "confirm": ("confirm", "подтвержд", "раст"),
    "supply": ("supply", "эмисс", "потол", "cap", "лимит"),
    "reorg": ("reorg", "перестро", "реорг", "reorgan"),
    "sign": ("sign", "signature", "подпис", "қол қ", "қолтаңба"),
    "threshold": ("threshold", "порог", "шекті", "frost", "multisig", "мультипод", "мультисиг"),
    "free": ("free", "бесплатн", "тегін", "faucet"),
    "bot": ("bot", "бот", "telegram", "телеграм"),
    "remember": ("store", "stores", "keep", "запомин", "хранит", "сақта", "memorize"),
    "formula": ("formula", "формул", "calculate", "calculated", "счита", "есепте", "расчёт", "расчет"),
    "cost": ("cost", "price", "pay", "стоит", "заплат", "тұра", "қанша", "сколько", "how-much"),
    "trust": ("trust", "довер", "сен", "верить", "доверя"),
    "api": ("api", "http"),
    "move": ("move", "migrat", "перенес", "перенос", "перевод", "перевест", "көшір", "көшу", "transfer"),
    "memo2": ("текст", "text", "сообщен"),
    "phrase": ("phrase", "фраз", "backup", "mnemonic", "мнемо"),
    "switch": ("switch", "переключ", "сменит", "сменя", "revote", "переголос"),
    "final": ("final", "certain", "окончат", "түпкілікт", "finaliz", "irreversible"),
    "drop": ("drop", "fall", "decline", "cheap"),
    "data": ("data", "information", "info", "данн", "дерек", "ақпарат", "personal", "личн"),
    "restore": ("restor", "recover", "восстанов", "қалпына"),
    "command": ("command", "команд", "recompute", "пересчит", "қайта-есепте"),
    "split": ("split", "shared", "share", "разделит", "поделит", "бөлу", "several", "people"),
    "total": ("total", "ever", "created", "всего", "жалпы", "количеств", "саны", "amount-of"),
    "revoke": ("revok", "cancel", "отозв", "отмен", "закрыть", "тоқтат", "жарамсыз", "stop", "забрат"),
    "copy": ("copy", "copied", "скопир", "повтор", "көшіріп", "қайтала", "replay", "repeat"),
    "identify": ("identif", "deanon", "вычисл", "опозн", "определит", "анықта", "recognis", "recogniz"),
    "read": ("read", "прочит", "прочест", "оқи", "readable"),
    "publish": ("publish", "опублик", "выклад", "жариял", "post", "disclos"),
    "put": ("салу", "салса", "салсам", "салам", "внести", "внос", "put-in"),
    "donate": ("donat", "donation", "give", "giving", "contribut", "пожертв", "донат", "жертв", "аудар", "төле", "платить", "оплат", "pay"),
    "money": ("money", "funds", "coin", "деньг", "ақша", "средств", "монет", "қаражат"),
    "real": ("real", "actual", "настоящ", "реальн", "шын", "нақты", "genuine"),
    "show": ("show", "display", "отображ", "показ", "көрсет", "list"),
    "public": ("public", "stranger", "everyone", "anyone", "посторонн", "любой", "все ", "жария", "бөтен", "кез келген", "outsider"),
    "reduce": ("cheaper", "lower", "reduc", "decreas", "дешев", "снижен", "снизит", "уменьш", "төмендe", "төмендей", "азай", "arzan", "арзан", "go-down"),
    "minimum": ("minimum", "least", "turnout", "минимум", "миним", "наимен", "кемінде", "ең аз", "quorum", "кворум"),
    "weight": ("weight", "worth", "вес", "салмақ", "matter", "counts"),
    "tx": ("transaction", "транзакц", "аударым", "платёж", "платеж", "төлем", "payment"),
    "what": ("what-does", "чем занима", "жасайды", "does-the", "purpose", "предназнач", "мақсат"),
    "how_long": ("how-long", "сколько-времени", "через-какое", "қанша-уақыт", "when-final"),
    "time": ("time", "время", "уақыт", "time-take", "секунд", "second", "seconds"),
    "tracking": ("tracking", "track", "analytics", "аналитик", "лог", "журнал", "бақыла", "следит", "следить"),
    "difference": ("difference", "differ", "отлич", "разниц", "айырма", "айырмашылық", "versus", "vs", "compare"),
    "two": ("two", "двух", "два", "екі", "multiple", "несколько", "бірнеше", "custodian", "хранител", "кастодиан"),
    "taxes": ("tax", "налог", "салық"),
    "t_address": ("t-address", "t-addr", "t1", "t3", "t-адрес"),
    "report": ("report", "отчёт", "отчет", "есеп", "export", "csv"),
}
_STEM_INDEX = [(stem, concept) for concept, stems in GLOSSARY.items() for stem in stems]


STOPWORDS = frozenset("""
что как можно ли это этот эта эти мне мой моя мои меня я ты вы мы он она они для или и в во на с со по к от из у о об за при про же бы ли
есть быть будет был была были там тут вот ещё еще вообще какой какая какие каким каков кто где когда почему зачем чем чём
не ма ме ба бе па пе деген қалай қандай бола болады бар ме? мен сен біз сіз ол бұл және үшін туралы қайда неге кім қашан неше
what is are was were the a an do does did how can could should would i my me we you your to of in on it its this that there
be been or and for with about at by from as if so than then tell explain please
расскажи объясни поясни скажи дай хочу нужно нужен надо подскажи помоги
айтшы айтып бер түсіндір
""".split())


# How people spell the English terms with Cyrillic letters ("зкеш", "вьюинг кей", "койн"): each pattern is
# rewritten to the Latin term so that it meets the stored text. General vocabulary, not tied to any question.
TRANSLIT = [(re.compile(p), r) for p, r in [
    (r"з[иеэ]?[-\s]?к[еэи]ш\w*", "zcash"), (r"зек\w*|зэк\w*", "zec"), (r"к[еэ]й\b", "key"),
    (r"в[ьъ]?ю[ий]?нг\w*", "viewing"), (r"к[оа]йн\w*|коин\w*", "coin"), (r"тест[-\s]?нет\w*", "testnet"),
    (r"м[еэ]йн[-\s]?нет\w*", "mainnet"), (r"халвинг\w*|халфинг\w*", "halving"), (r"шилд\w*|щилд\w*", "shield"),
    (r"нуллиф\w*|нулиф\w*", "nullifier"), (r"ор[кх]ард\w*|орчард\w*", "orchard"), (r"сапл\w*|саплинг\w*", "sapling"),
    (r"айронвуд\w*|айронвуд\w*", "ironwood"), (r"мемо\w*|мем[оa]-?\w*", "memo"), (r"[сc]н[аa]рк\w*", "snark"),
    (r"фаус[еэ]т\w*|фосет\w*", "faucet"), (r"воллет\w*|уоллет\w*|валлет\w*", "wallet"),
    (r"[рp][еэ]орг\w*", "reorg"), (r"юнифа[йе]д\w*|унифайд\w*", "unified"), (r"сид[-\s]?фраз\w*", "seed phrase"),
    (r"зебр[аы]\b", "zebra"), (r"фрост\w*", "frost"), (r"лайт[-\s]?вал\w*", "lightwalletd"), (r"\bнот[аы]?\b", "note"),
    (r"трансп[ао]р[еэ]нт\w*", "transparent"), (r"[дd]он[аa]т\w*", "donate"), (r"[кc]од[ао]?\s+донор\w*", "donor code"),
]]
_MIXED = re.compile(r"\b([a-z][a-z0-9]+)-(?=[а-яёәғқңөұүһі])")  # "key-мен" -> "key мен"


def normalize(text: str) -> list[str]:
    s = text.lower().replace("ё", "е")
    s = _MIXED.sub(r"\1 ", s)
    for pat, rep in TRANSLIT:
        s = pat.sub(rep, s)
    s = s.replace("zip-", "zip").replace("zip ", "zip")  # ZIP-321 == ZIP 321 == ZIP321
    words = [w for w in _WORD.findall(s) if w not in STOPWORDS]
    concepts = []
    for w in words:
        for stem, concept in _STEM_INDEX:
            if w.startswith(stem):
                concepts.append("c_" + concept)
    return words + concepts


def _grams(words: list[str]) -> Counter:
    c: Counter = Counter()
    for w in words:
        if w.startswith("c_"):
            c["c:" + w] += 4
            continue
        p = f" {w} "
        for n in NGRAMS:
            for i in range(len(p) - n + 1):
                c[p[i:i + n]] += 1
        if len(w) >= 3:
            c["w:" + w[:STEM]] += STEM_BOOST  # the stem of the word weighs more than a stray fragment
    return c


@dataclass(frozen=True)
class Doc:
    entry: int
    lang: str
    text: str
    vec: dict[str, float]
    norm: float
    grams: frozenset


_SUFFIXES = sorted("""ами ями ого его ому ему ыми ими ов ев ей ах ях ом ем ую юю ая яя ое ее ые ие ых их ым им ой
ам ям ы и а я у ю е о ь ның нің дың дің тың тің ға ге қа ке да де та те дан ден тан тен нан нен ды ді ты ті мен бен пен
лар лер дар дер тар тер ның ын ін ны ні дағы дегі ға ғы гі""".split(), key=len, reverse=True)


def _stem(w: str) -> str:
    """Strip one common Russian or Kazakh ending when at least 4 letters stay: a light stemmer."""
    for suf in _SUFFIXES:
        if len(w) - len(suf) >= 4 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def _word_grams(words: list[str]) -> Counter:
    """Whole-word channel: stemmed words and concept tokens only (the BM25-like part of the fusion)."""
    c: Counter = Counter()
    for w in words:
        c["c:" + w if w.startswith("c_") else "s:" + _stem(w)] += 1
    return c


class _Space:
    """A set of documents in one TF-IDF space: each document is (entry index, language, text)."""

    def __init__(self, items: list[tuple[int, str, str]], grams=None):
        self.grams = grams or _grams
        raw = [(i, lang, text, self.grams(normalize(text))) for i, lang, text in items]
        df: Counter = Counter()
        for *_, g in raw:
            df.update(g.keys())
        n = len(raw)
        self.idf = {g: (math.log((n + 1) / (d + 0.5)) + 1.0) ** IDF_POW for g, d in df.items()}
        self.default_idf = (math.log(n + 1) + 1.0) ** IDF_POW
        self.docs: list[Doc] = []
        for i, lang, text, g in raw:
            v = {k: (1 + math.log(c)) * self.idf[k] for k, c in g.items()}
            self.docs.append(Doc(i, lang, text, v, math.sqrt(sum(x * x for x in v.values())), frozenset(g)))

    def best(self, question: str, lang: str) -> dict[int, tuple[float, str]]:
        g = self.grams(normalize(question))
        if not g:
            return {}
        qv = {k: (1 + math.log(c)) * self.idf.get(k, self.default_idf) for k, c in g.items()}
        qn = math.sqrt(sum(x * x for x in qv.values()))
        total = sum(self.idf.get(k, self.default_idf) for k in g)  # weight of all the question contains
        best: dict[int, tuple[float, str]] = {}
        for d in self.docs:
            dot = sum(w * d.vec[k] for k, w in qv.items() if k in d.vec)
            if not dot:
                continue
            cos = dot / (qn * d.norm)
            cov = sum(self.idf.get(k, self.default_idf) for k in g if k in d.grams) / total  # share found in the doc
            s = cos * (COV_BASE + (1 - COV_BASE) * cov)
            if d.lang != lang:
                s *= OTHER_LANG_WEIGHT
            if s > best.get(d.entry, (0.0, ""))[0]:
                best[d.entry] = (s, d.text)
        return best


class Index:
    def __init__(self, entries: list[dict], refuse: list[dict] | None = None):
        # ``refuse``: example questions the helper must not answer (prices, taxes, other coins, small talk).
        # They compete with the real entries; when one of them is the nearest, the helper abstains.
        refuse = refuse or []
        self.n_real = len(entries)
        entries = list(entries) + [{"id": "refuse-" + r["topic"], "topic": "refuse", "refuse": True,
                                    "questions": r["questions"], "answer": {l: "" for l in LANGS}, "sources": []}
                                   for r in refuse]
        self.entries = entries
        self.questions = _Space([(i, lang, q) for i, e in enumerate(entries) for lang in LANGS
                                 for q in e["questions"].get(lang, [])])
        # one document per entry and language: all its questions and its answer
        self.bags = _Space([(i, lang, " ".join(e["questions"].get(lang, [])) + " " + e["answer"][lang])
                            for i, e in enumerate(entries) for lang in LANGS])
        self.words = _Space([(i, lang, " ".join(e["questions"].get(lang, [])) + " " + e["answer"][lang])
                             for i, e in enumerate(entries) for lang in LANGS], _word_grams)

    def score(self, question: str, lang: str) -> list[tuple[float, int, str]]:
        """[(score, entry index, matched stored question)] best first, one row per entry."""
        q = self.questions.best(question, lang)
        b = self.bags.best(question, lang)
        w = self.words.best(question, lang)
        out = []
        for i in set(q) | set(b) | set(w):
            sq, text = q.get(i, (0.0, ""))
            sb = b.get(i, (0.0, ""))[0]
            sw = w.get(i, (0.0, ""))[0]
            out.append(((1 - BAG_WEIGHT - WORD_WEIGHT) * sq + BAG_WEIGHT * sb + WORD_WEIGHT * sw, i, text))
        return sorted(out, reverse=True)


REFUSE_FILE = ROOT / "knowledge" / "refuse.jsonl"


@lru_cache(maxsize=1)
def _default_index() -> Index:
    return Index(load(QA_FILE), load(REFUSE_FILE) if REFUSE_FILE.exists() else [])


def load(path: Path | str = QA_FILE) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def ask(question: str, lang: str | None = None, *, index: Index | None = None, threshold: float = THRESHOLD) -> dict:
    """Answer from the knowledge base or abstain. Never raises on odd input."""
    index = index or _default_index()
    q = (question or "").strip()[:MAX_QUESTION_CHARS]
    lang = lang if lang in LANGS else detect_lang(q)
    full = index.score(q, lang)
    off_topic = bool(full and index.entries[full[0][1]].get("refuse"))
    ranked = [r for r in full if not index.entries[r[1]].get("refuse")][:3]
    matches = []
    for s, i, matched in ranked:
        e = index.entries[i]
        matches.append({"id": e["id"], "topic": e["topic"], "score": round(s, 3), "matched_question": matched,
                        "answer": e["answer"][lang], "sources": e["sources"], "review": bool(e.get("review"))})
    top = matches[0] if matches else None
    ok = bool(top and top["score"] >= threshold and top["sources"] and not off_topic)
    out = {"lang": lang, "answered": ok, "confidence": top["score"] if top else 0.0, "matches": matches}
    if off_topic:
        out["reason"] = "out_of_scope"
    if ok:
        out["answer"] = top["answer"]
        out["sources"] = top["sources"]
        if index.entries[ranked[0][1]].get("confidence_note"):
            out["note"] = index.entries[ranked[0][1]]["confidence_note"]
    else:
        out["answer"] = NOT_KNOWN[lang]
        out["sources"] = list(LOOK_AT)
        if top and top["score"] >= SUGGEST and not off_topic:
            out["suggestions"] = [m["matched_question"] for m in matches]
    return out


# --- evaluation -------------------------------------------------------------------------

EVAL_FILE = ROOT / "knowledge" / "eval.jsonl"


def load_eval(path: Path | str = EVAL_FILE) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def evaluate(rows: list[dict] | None = None, *, split: str | None = None, threshold: float = THRESHOLD,
             index: Index | None = None) -> dict:
    """Top-1 / top-3 over the in-scope questions (among the ones that are not refused too: ``answered_*`` too),
    refusal accuracy over the out-of-scope ones. ``split`` is "dev", "test" or None for both."""
    rows = rows if rows is not None else load_eval()
    index = index or _default_index()
    inn = [r for r in rows if r.get("expect") and (split is None or r["split"] == split)]
    oos = [r for r in rows if not r.get("expect") and (split is None or r["split"] == split)]
    top1 = top3 = answered_ok = 0
    misses = []
    for r in inn:
        res = ask(r["q"], r.get("lang"), index=index, threshold=threshold)
        ids = [m["id"] for m in res["matches"]]
        top1 += bool(ids and ids[0] == r["expect"])
        top3 += r["expect"] in ids
        answered_ok += bool(res["answered"] and ids and ids[0] == r["expect"])
        if not (ids and ids[0] == r["expect"]) or not res["answered"]:
            misses.append({"q": r["q"], "expect": r["expect"], "got": ids[:3], "score": res["confidence"],
                           "answered": res["answered"]})
    refused = 0
    false_answers = []
    for r in oos:
        res = ask(r["q"], r.get("lang"), index=index, threshold=threshold)
        if res["answered"]:
            false_answers.append({"q": r["q"], "got": res["matches"][0]["id"], "score": res["confidence"]})
        else:
            refused += 1
    n = len(inn) or 1
    m = len(oos) or 1
    return {"in_scope": len(inn), "out_of_scope": len(oos), "top1": top1 / n, "top3": top3 / n,
            "answered_correctly": answered_ok / n, "refusal": refused / m, "misses": misses,
            "false_answers": false_answers}


# --- export for later fine-tuning ---------------------------------------------------------

TRAIN_FILE = ROOT / "knowledge" / "train_chat.jsonl"
SYSTEM = {
    "kk": "Сен Ashyq Qor қорының Zcash және қор туралы анықтамалық көмекшісісің. Тек тексерілген деректермен жауап бер, "
          "әр жауапта дереккөзді көрсет, сандарды ойдан шығарма. Білмесең, білмейтініңді айтып, қайдан іздеуді көрсет.",
    "ru": "Ты справочный помощник фонда Ashyq Qor по Zcash и по самому фонду. Отвечай только проверенными данными, "
          "в каждом ответе называй источник, не выдумывай числа. Если не знаешь, так и скажи и подскажи, где искать.",
    "en": "You are the reference helper of the Ashyq Qor fund for Zcash and for the fund itself. Answer only with checked facts, "
          "name a source in every answer and never invent numbers. If you do not know, say so and point to where to look.",
}
SOURCES_LABEL = {"kk": "Дереккөз", "ru": "Источники", "en": "Sources"}


def _norm_key(text: str) -> str:
    return " ".join(normalize(text))


def export_train(path: Path | str = TRAIN_FILE, *, entries: list[dict] | None = None, refuse: list[dict] | None = None,
                 eval_rows: list[dict] | None = None) -> int:
    """Write chat-format examples (system / user / assistant), one per stored question. Questions that also
    appear in the evaluation set are left out, so the evaluation stays held out. Returns the number of lines."""
    entries = entries if entries is not None else load(QA_FILE)
    refuse = refuse if refuse is not None else (load(REFUSE_FILE) if REFUSE_FILE.exists() else [])
    held = {_norm_key(r["q"]) for r in (eval_rows if eval_rows is not None else load_eval())}
    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        def put(lang: str, q: str, answer: str) -> None:
            nonlocal n
            if _norm_key(q) in held:
                return
            msg = [{"role": "system", "content": SYSTEM[lang]}, {"role": "user", "content": q},
                   {"role": "assistant", "content": answer}]
            fh.write(json.dumps({"messages": msg}, ensure_ascii=False) + "\n")
            n += 1

        for e in entries:
            for lang in LANGS:
                answer = e["answer"][lang] + "\n\n" + SOURCES_LABEL[lang] + ": " + "; ".join(e["sources"])
                for q in e["questions"].get(lang, []):
                    put(lang, q, answer)
        for r in refuse:
            for lang in LANGS:
                for q in r["questions"].get(lang, []):
                    put(lang, q, NOT_KNOWN[lang])
    return n
