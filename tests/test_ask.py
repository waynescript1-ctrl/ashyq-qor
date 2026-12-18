"""The offline helper: the knowledge base is well formed and sourced, retrieval answers or abstains, never invents."""

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import ask as A  # noqa: E402
from tools.docs_check import overclaims  # noqa: E402

KB = A.load()
EVAL = A.load_eval()
LANGS = ("kk", "ru", "en")
URL_HOSTS = ("zips.z.cash", "z.cash", "zcash.readthedocs.io", "zechub.wiki", "www.rfc-editor.org", "github.com",
             "www.zcashnames.com", "zodl.com")


# --- the knowledge base ---------------------------------------------------------------


def test_knowledge_base_size_and_ids():
    assert len(KB) >= 250
    ids = [e["id"] for e in KB]
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", i) for i in ids)


def test_every_entry_has_all_languages_questions_answers_and_sources():
    for e in KB:
        assert set(e["questions"]) == set(LANGS) and set(e["answer"]) == set(LANGS), e["id"]
        for lang in LANGS:
            qs = e["questions"][lang]
            assert 2 <= len(qs) <= 6 and all(q.strip() for q in qs), (e["id"], lang)
            assert e["answer"][lang].strip(), (e["id"], lang)
        assert e["sources"], e["id"]
        assert isinstance(e["review"], bool)


def test_sources_are_zip_urls_official_docs_or_our_own_files():
    for e in KB:
        for s in e["sources"]:
            if s.startswith("https://"):
                assert s.split("/")[2] in URL_HOSTS, (e["id"], s)
            else:
                assert (ROOT / s).is_file(), (e["id"], s)


def test_answers_are_short_and_cite_no_overclaims():
    for e in KB:
        for lang in LANGS:
            a = e["answer"][lang]
            sentences = [x for x in re.split(r"(?<=[.!?])\s+", a.strip()) if x]
            assert 1 <= len(sentences) <= 6, (e["id"], lang, len(sentences))
            assert len(a) < 700, (e["id"], lang)
            assert not overclaims(a), (e["id"], lang, overclaims(a))


def test_answers_in_kazakh_use_kazakh_letters_and_ru_en_do_not_mix_scripts_wildly():
    for e in KB:
        assert any(c in A.KK_LETTERS for c in e["answer"]["kk"].lower()), e["id"]
        assert not re.search(r"[әғқңөұүһі]", e["answer"]["ru"].lower().replace("ашық қор", "")), e["id"]


def test_ids_named_in_eval_exist_and_eval_is_not_in_the_knowledge_base():
    ids = {e["id"] for e in KB}
    stored = {q.lower().strip(" ?.!") for e in KB for lang in LANGS for q in e["questions"][lang]}
    for r in EVAL:
        assert r["expect"] is None or r["expect"] in ids
        assert r["q"].lower().strip(" ?.!") not in stored, r["q"]  # the evaluation is held out
    assert sum(1 for r in EVAL if r["expect"]) >= 80
    assert sum(1 for r in EVAL if not r["expect"]) >= 20


# --- retrieval ----------------------------------------------------------------------


def test_detect_lang():
    assert A.detect_lang("What is a viewing key?") == "en"
    assert A.detect_lang("Что такое ключ просмотра?") == "ru"
    assert A.detect_lang("Көру кілті деген не?") == "kk"
    assert A.detect_lang("қалай төлеймін") == "kk"
    assert A.detect_lang("1234") == "en"


def test_known_question_is_answered_with_sources_in_each_language():
    for q, lang, want in [("what is a viewing key", "en", "viewing-key-what"), ("Что такое ключ просмотра", "ru", "viewing-key-what"),
                          ("Көру кілті деген не", "kk", "viewing-key-what")]:
        r = A.ask(q)
        assert r["answered"] and r["lang"] == lang and r["matches"][0]["id"] == want
        assert r["sources"] and r["answer"] == next(e for e in KB if e["id"] == want)["answer"][lang]
        assert len(r["matches"]) == 3 and r["matches"][0]["score"] >= r["matches"][1]["score"]


def test_lang_override_gives_the_answer_in_that_language():
    r = A.ask("what is a viewing key", "ru")
    assert r["lang"] == "ru" and re.search("[а-я]", r["answer"])


@pytest.mark.parametrize("q", ["How much is ZEC worth today?", "Сколько стоит ZEC", "Расскажи анекдот", "What is the capital of France?",
                               "Should I buy Zcash?", "", "   ", "!!!", "x" * 500])
def test_out_of_scope_or_empty_is_refused_with_places_to_look(q):
    r = A.ask(q)
    assert not r["answered"]
    assert r["answer"] in A.NOT_KNOWN.values() and r["sources"] == A.LOOK_AT


def test_never_answers_without_a_source(monkeypatch):
    entries = [{**KB[0], "sources": []}] + KB[1:]
    r = A.ask("What is Zcash?", index=A.Index(entries))
    assert not (r["answered"] and r["matches"][0]["id"] == KB[0]["id"])


def test_threshold_decides_abstention():
    assert A.ask("what is a viewing key", threshold=0.99)["answered"] is False
    assert A.ask("what is a viewing key", threshold=0.0)["answered"] is True


def test_the_answer_is_the_stored_text_so_numbers_cannot_be_invented():
    stored = {a for e in KB for a in e["answer"].values()}
    for q in ["how big is a memo", "комиссия по ZIP-317", "сколько стоит голос", "ең аз донат қанша"]:
        r = A.ask(q)
        assert r["answer"] in stored or not r["answered"]


def test_evaluation_floor():
    """A guard against regressions, not a claim: the real numbers are in docs/ASK.md."""
    r = A.evaluate(EVAL)
    assert r["top3"] >= 0.85 and r["refusal"] >= 0.9 and r["top1"] >= 0.65
    blind = A.evaluate(EVAL, split="blind2")
    assert blind["top3"] >= 0.75 and blind["refusal"] >= 0.8


# --- export ---------------------------------------------------------------------------


def test_train_export_is_chat_format_and_excludes_evaluation(tmp_path):
    out = tmp_path / "t.jsonl"
    n = A.export_train(out)
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert n == len(rows) > 2000
    held = {A._norm_key(r["q"]) for r in EVAL}
    for r in rows:
        roles = [m["role"] for m in r["messages"]]
        assert roles == ["system", "user", "assistant"]
        assert A._norm_key(r["messages"][1]["content"]) not in held
    answers = [r["messages"][2]["content"] for r in rows]
    assert all(("http" in a or "/" in a or ".md" in a) for a in answers)  # every answer names a source or the places to look
    assert any(A.NOT_KNOWN["en"] == a for a in answers)  # refusal examples are in


def test_committed_train_file_is_current(tmp_path):
    out = tmp_path / "t.jsonl"
    A.export_train(out)
    committed = (ROOT / "knowledge" / "train_chat.jsonl").read_text(encoding="utf-8")
    assert committed == out.read_text(encoding="utf-8"), "run: python -m tools ask --export-train"


# --- CLI, API, bot ----------------------------------------------------------------------


def test_cli(capsys):
    from tools import ask as cli

    assert cli.main(["what", "is", "a", "viewing", "key"]) == 0
    out, err = capsys.readouterr()
    assert "Sources:" in out and "no language model" in err
    assert cli.main(["--lang", "ru", "Сколько стоит ZEC"]) == 0
    out, _ = capsys.readouterr()
    assert "Проверенного ответа" in out
    assert cli.main([]) == 2
    assert cli.main(["--json", "memo size"]) == 0
    assert json.loads(capsys.readouterr().out)["matches"]


def test_cli_eval_prints_the_table(capsys):
    from tools import ask as cli

    assert cli.main(["--eval"]) == 0
    out, _ = capsys.readouterr()
    assert "top-1" in out and "top-3" in out and "blind2" in out and out.rstrip().splitlines()[-3].startswith("all")


def make_client(**kw):
    return TestClient(create_app(Settings(db_path=":memory:", **kw), run_sync_loop=False))


def test_api_ask():
    with make_client(rate_limit=False) as c:
        r = c.get("/api/ask", params={"q": "what is a viewing key"})
        assert r.status_code == 200
        d = r.json()
        assert d["answered"] and d["sources"] and d["lang"] == "en" and len(d["matches"]) == 3
        d = c.get("/api/ask", params={"q": "көру кілті деген не", "lang": "ru"}).json()
        assert d["lang"] == "ru" and re.search("[а-я]", d["answer"])
        d = c.get("/api/ask", params={"q": "Какой курс ZEC к доллару"}).json()
        assert not d["answered"] and d["sources"] == A.LOOK_AT
        assert c.get("/api/ask").status_code == 422
        assert c.get("/api/ask", params={"q": ""}).status_code == 422
        assert c.get("/api/ask", params={"q": "x" * 401}).status_code == 422
        assert c.get("/api/ask", params={"q": "memo", "lang": "de"}).status_code == 422


def test_api_ask_is_rate_limited_and_does_not_echo_the_question():
    with make_client() as c:
        codes = [c.get("/api/ask", params={"q": "memo size"}).status_code for _ in range(40)]
        assert 429 in codes
    with make_client(rate_limit=False) as c:
        r = c.get("/api/ask", params={"q": "x" * 999})
        assert r.status_code == 422 and "xxxx" not in r.text


def test_bot_ask_command():
    from bot_support import Harness

    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        await h.chat.say("/ask")
        assert "/ask &lt;question&gt;" in h.last_text() or "/ask <question>" in h.last_text()
        await h.chat.say("/ask what is a viewing key")
        t = h.last_text()
        assert "read-only access" in t and "Sources" in t and "zechub.wiki" in t
        await h.chat.say("/ask how much is ZEC worth")
        assert "no checked answer" in h.last_text()
        h.store.set_lang(1001, "ru")
        await h.chat.say("/ask что такое ключ просмотра")
        assert "Источники" in h.last_text() and "только на чтение" in h.last_text()

    asyncio.run(go())


def test_bot_ask_shows_the_reliability_note_like_the_page():
    """The page shows the answer's own caution, "a stored, checked text" and the match; the bot too."""
    from bot_support import Harness

    res = A.ask("What is Ironwood?", "en")
    assert res["answered"] and res["note"]

    async def go():
        h = Harness(language_code="en")
        h.store.set_lang(1001, "en")
        await h.chat.say("/ask What is Ironwood?")
        t = h.last_text().lower()
        assert "zip 318 (migration) is still a draft" in t  # the entry's own confidence note
        assert "stored, checked text" in t and f"match {int(res['confidence'] * 100 + 0.5)}%" in t
        h.store.set_lang(1001, "ru")
        await h.chat.say("/ask что такое ключ просмотра")
        t = h.last_text().lower()
        assert "проверенного текста" in t and "совпадение" in t
        await h.chat.say("/ask сколько стоит ZEC в долларах")
        assert "совпадение" not in h.last_text().lower()  # no answer, no match line

    asyncio.run(go())


def test_nonsense_is_refused_in_every_language():
    for q in ("zzzqqq blorf", "asdkjh", "xxxxx yyyyy", "lorem ipsum dolor", "ыыы ййй"):
        for lang in ("kk", "ru", "en"):
            r = A.ask(q, lang)
            assert r["answered"] is False and r["sources"], (q, lang, r["confidence"])
