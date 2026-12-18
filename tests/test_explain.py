"""core.explain: plain sentences from the audit, the number guard, the CLI and the API endpoint."""

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import audit as A  # noqa: E402
from core import explain as ex  # noqa: E402
from core.chain_mock import DEMO_CAMPAIGNS, MockChain  # noqa: E402

SLUGS = [c.slug for c in DEMO_CAMPAIGNS]


@pytest.fixture(scope="module")
def demo_audit():
    chain = MockChain()
    return A.audit(chain.list_transactions(), SLUGS, list(chain.proposals), chain.tip_height())


def _title(slug, lang):
    return next(c for c in DEMO_CAMPAIGNS if c.slug == slug).title(lang)


EXPECTED = {  # baspana-almaty on the demo chain: P1 approved and paid with a receipt, P2 open, P3 rejected
    "en": ["4.17475678 ZEC raised, donations: 8, counted up to block 3150120 (0.0013 ZEC of it came with votes)",
           "Spent 0.9003 ZEC: 0.9 ZEC for P1", "receipt: Чек №4471",
           "0.0003 ZEC network fees for pinning proposal texts on chain",
           "P1 approved (yes 1.95 ZEC, voters: 3; no 0.15 ZEC, voters: 1), the result is final",
           "P2 open", "voting is open, blocks left: 80", "P3 rejected",
           "The balance of 3.27445678 ZEC is recounted from the rows the watch-only wallet sees", "python -m core.audit verify"],
    "ru": ["собрано 4,17475678 ZEC, пожертвований: 8, учтены блоки до 3150120", "Потрачено 0,9003 ZEC: 0,9 ZEC по P1",
           "P1 — одобрено (за 1,95 ZEC, голосов: 3; против 0,15 ZEC, голосов: 1), итог окончательный",
           "P3 — отклонено", "Остаток 3,27445678 ZEC пересчитан по строкам, которые видит кошелёк только для просмотра", "Проверьте сами"],
    "kk": ["4,17475678 ZEC жиналды, қайырмалдық саны: 8, 3150120 блокқа дейін есептелді",
           "0,9003 ZEC жұмсалды: P1", "P1 — мақұлданды (иә 1,95 ZEC, дауыс: 3; жоқ 0,15 ZEC, дауыс: 1), нәтиже түпкілікті",
           "P3 — қабылданбады", "3,27445678 ZEC қалдық тек қарауға арналған әмиян көретін жолдардан қайта есептелді", "Өзіңіз тексеріңіз"],
}


@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_template_for_demo_chain(demo_audit, lang):
    s = ex.explain(demo_audit, "baspana-almaty", lang, title=_title("baspana-almaty", lang))
    assert 4 <= len(s) <= 6
    text = " ".join(s)
    for part in EXPECTED[lang]:
        assert part in text, (lang, part)
    assert _title("baspana-almaty", lang) in s[0]


@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_numbers_come_from_the_audit(demo_audit, lang):
    """Every amount the text states is one of the audit's own amounts (fund rows, totals, tallies)."""
    c = demo_audit.campaigns["auyl-mektep"]
    s = ex.explain(demo_audit, "auyl-mektep", lang)
    assert ex.zec(c.raised_zat, lang) in s[0] and ex.zec(c.balance_zat, lang) in s[3]
    assert str(c.donations) in s[0] and str(demo_audit.as_of) in s[0]


def test_failed_check_is_named(demo_audit):
    bad = [("auyl-mektep: balance", False, "chain 70000000 app 1"), ("baspana-almaty: raised", False, "other campaign")]
    s = ex.explain(demo_audit, "auyl-mektep", "en", extra_checks=bad)
    assert "Warning: 1 of" in s[3] and "auyl-mektep: balance" in s[3] and "baspana-almaty" not in s[3]


def test_unknown_lang_and_slug(demo_audit):
    with pytest.raises(ValueError):
        ex.explain(demo_audit, "auyl-mektep", "de")
    with pytest.raises(KeyError):
        ex.explain(demo_audit, "no-such", "en")


# --- the number guard ------------------------------------------------------------

TEMPLATE = "Raised 1,3 ZEC, donations: 3, up to block 3150120. Balance 0,7 ZEC: 7 of 7 checks pass."


def fake(out):
    return lambda prompt: out


def test_guard_accepts_reworded_text_with_the_same_numbers():
    out = "People gave 1,3 ZEC in 3 donations (block 3150120). 0,7 ZEC is left; all 7 of 7 checks are fine."
    r = ex.rephrase(TEMPLATE, "en", fake(out))
    assert r["source"] == "llm" and r["text"] == out


def test_guard_rejects_a_missing_number():
    out = "People gave 1,3 ZEC in 3 donations. 0,7 ZEC is left and all checks pass."
    r = ex.rephrase(TEMPLATE, "en", fake(out))
    assert r["source"] == "template" and r["text"] == TEMPLATE and "lost 3150120" in r["note"]


def test_guard_rejects_an_invented_number():
    out = "People gave 1,3 ZEC in 3 donations (block 3150120), about 2 ZEC soon. 0,7 ZEC left: 7 of 7 checks pass."
    r = ex.rephrase(TEMPLATE, "en", fake(out))
    assert r["source"] == "template" and "invented 2" in r["note"]


def test_guard_rejects_a_reformatted_number():
    ok, missing, invented = ex.number_guard(TEMPLATE, TEMPLATE.replace("1,3", "1.30"))
    assert not ok and missing == ["1,3"] and invented == ["1.30"]


def test_guard_handles_model_failure_and_no_runtime():
    def boom(prompt):
        raise TimeoutError
    assert ex.rephrase(TEMPLATE, "ru", boom)["source"] == "template"
    r = ex.rephrase(TEMPLATE, "ru", None, why_none="no local model")
    assert r == {"text": TEMPLATE, "source": "template", "note": "no local model"}


def test_find_runtime_without_model(tmp_path):
    runtime, why = ex.find_runtime({"EXPLAIN_LLM_MODEL": str(tmp_path / "absent.gguf")})
    assert runtime is None and "no local model" in why


def test_cli_llm_falls_back_with_a_message(capsys, monkeypatch, tmp_path):
    from tools import explain as cli

    monkeypatch.setattr(cli, "build", lambda slug, lang, fe=None: (["One 1.", "Two 2."], "demo"))
    monkeypatch.setenv("EXPLAIN_LLM_MODEL", str(tmp_path / "absent.gguf"))
    monkeypatch.delenv("EXPLAIN_LLM_URL", raising=False)
    assert cli.main(["auyl-mektep", "--lang", "en", "--llm"]) == 0
    out, err = capsys.readouterr()
    assert out.strip() == "One 1. Two 2." and "Using the template text" in err


# --- API and bot -------------------------------------------------------------------


def test_explain_endpoint():
    with TestClient(create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False,
                               chain=MockChain())) as c:
        r = c.get("/api/campaigns/baspana-almaty/explain?lang=ru")
        assert r.status_code == 200
        d = r.json()
        assert d["source"] == "template" and d["lang"] == "ru" and 4 <= len(d["sentences"]) <= 6
        assert "4,17475678 ZEC" in d["text"] and d["checks"]["failed"] == [] and d["checks"]["total"] > 0
        assert c.get("/api/campaigns/no-such/explain").status_code == 404
        assert c.get("/api/campaigns/baspana-almaty/explain?lang=de").status_code == 422


def test_demo_bot_backend_explain():
    from bot.backend import DemoBackend

    d = asyncio.run(DemoBackend().explain("auyl-mektep", "en"))
    assert d and "1.3 ZEC raised" in d["text"]
    assert asyncio.run(DemoBackend().explain("no-such", "en")) is None


@pytest.mark.parametrize("lang", ["kk", "ru", "en"])
def test_never_claims_a_wallet_balance_match(demo_audit, lang):
    """The audit recounts the wallet's rows; it never reads the wallet's own balance, so it must not say they match."""
    text = " ".join(ex.explain(demo_audit, "baspana-almaty", lang))
    for claim in ("matches the watch-only wallet", "сходится с кошельком", "әмиянмен сәйкес"):
        assert claim not in text
