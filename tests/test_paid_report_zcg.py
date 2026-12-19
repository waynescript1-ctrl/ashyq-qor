"""Paid review of the public ZCG grants replay (memo ``AQ1 ZCG <lang> <nonce>``), offline: MockChain and a fake
model, no network, nothing paid. The facts come from tools/zcg_replay.py; the model only rewords the summary behind
the fact guard and its one retry, else the template; the questions, caveats and sources are verbatim."""

import argparse
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.chain_mock import MockChain, demo_address  # noqa: E402
from core.memo import parse_memo  # noqa: E402
from tools import paidreport as tpr  # noqa: E402
from tools import zcg_replay as z  # noqa: E402

ADDR = demo_address("paid-report")
NONCE = "AB001112CD"
DATA = json.loads(z.DATA.read_text(encoding="utf-8"))


class FakeModel:
    """Stands in for Overpay: answers with a rewording that keeps every fact, or adds a number, or names a grant;
    ``modes`` is one mode per call (the last one repeats)."""

    def __init__(self, *modes):
        self.modes, self.prompts = list(modes or ["good"]), []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        mode = self.modes[min(len(self.prompts), len(self.modes)) - 1]
        text = prompt.split("\n\n", 1)[1]
        answer = {"good": "In short: " + text, "adds": text + " Also 999 ZEC.",
                  "names": text + " " + DATA["grants"][0]["project"] + "."}[mode]
        return answer, {"charged_cents": 0.41, "authorized_cents": 5, "order_id": f"ord{len(self.prompts)}"}

    def backend(self):
        return inf.Backend("overpay", self, "fake model (tests)", remote=True)


def maker(model, tmp_path, **kw):
    return pr.zcg_maker(pr.zcg_source(), model.backend(), {"INFERENCE_DATA_DIR": str(tmp_path)}, **kw)


# --- memo: a new kind, the old ones unchanged ------------------------------------------------------

VECTORS = [  # memo -> parsed (None: not a paid memo)
    (f"AQ1 ZCG ru {NONCE}", {"kind": "zcg", "campaign": "zcg", "proposal": None, "lang": "ru", "nonce": NONCE}),
    (f"  aq1 zcg KK ab0o1il2cd\x00", {"kind": "zcg", "campaign": "zcg", "proposal": None, "lang": "kk", "nonce": NONCE}),
    (f"AQ1\tZCG\ten\t{NONCE}", {"kind": "zcg", "campaign": "zcg", "proposal": None, "lang": "en", "nonce": NONCE}),
    (f"AQ1 ZCG de {NONCE}", None), (f"AQ1 ZCG ru {NONCE[:-1]}", None), (f"AQ1 ZCG ru {NONCE} extra", None),
    (f"AQ1 ZCG auyl-mektep ru {NONCE}", None), (f"AQ1 ZCG ru", None), (f"AQ1|zcg|ZCG|ru|{NONCE}", None),
    (f"AQ1 ZCG ru {NONCE}U", None), (f"AQ1 ZCG ру {NONCE}", None),
]


@pytest.mark.parametrize("memo,want", VECTORS)
def test_zcg_memo_vectors(memo, want):
    assert pr.parse_paid_memo(memo) == want
    assert pr.parse_paid_memo(memo.encode()) == want
    assert pr.parse_report_memo(memo) is None  # an old reader never mistakes it for a campaign report
    assert parse_memo(memo).kind == "foreign"  # never a donation, a vote or a spend of any campaign


def test_zcg_quote_and_the_other_memos_unchanged():
    q = pr.quote("", "ru", ADDR, nonce="ab0o1il2cd", kind="zcg")
    assert q["memo"] == f"AQ1 ZCG ru {NONCE}" and q["kind"] == "zcg" and q["campaign"] == "zcg"
    assert q["amount_zat"] == pr.PRICE_ZAT == 100_000 and "proposal" not in q
    assert q["uri"].startswith(f"zcash:{ADDR}?amount=0.001&memo=")
    assert pr.quote("auyl-mektep", "en", ADDR, nonce=NONCE)["memo"] == f"AQ1 RPT auyl-mektep en {NONCE}"
    assert pr.quote("auyl-mektep", "en", ADDR, nonce=NONCE, proposal=2)["memo"] == f"AQ1 BRF auyl-mektep:P2 en {NONCE}"
    with pytest.raises(ValueError):
        pr.quote("", "ru", ADDR, nonce=NONCE, kind="zcg", proposal=2)
    with pytest.raises(ValueError):
        pr.quote("", "ru", ADDR, nonce=NONCE, kind="other")
    with pytest.raises(ValueError):
        pr.zcg_memo("de", NONCE)


# --- facts: computed by the replay, phrased by the template ------------------------------------------


def test_facts_are_the_replay_totals():
    f = pr.zcg_facts(DATA)
    report = z.render(DATA, z.replay(DATA))  # the same numbers REPORT.md states
    assert f"| Grants | {f['grants']} (" in report
    assert f"| Approved (sum of milestone amounts) | ${f['approved_usd_cents'] / 100:,.0f} |" in report
    assert f"| Milestones | {f['milestones']}, of them paid {f['paid_milestones']} |" in report
    assert f"{f['paid_zec']:,.2f} ZEC disbursed" in report
    assert f"report posts found: {f['report_posts']}, in {f['grants_with_posts']} grants" in report
    assert f"of {f['payouts_checked']} payout days we could check" in report
    assert f"{f['payout_days_no_post']} in {f['grants_no_post']} grants had no report post" in report
    assert (f"{f['overdue_milestones']} unpaid milestones in {f['overdue_grants']} open grants "
            f"(${f['overdue_usd_cents'] / 100:,.0f})") in report
    assert f"{f['early_decisions']} of {f['grants']} decisions came less than 30 days" in report
    assert f"largest {f['largest_zec']:,.1f} ZEC" in report and f"{f['model_misfit']} grants do not fit" in report


@pytest.mark.parametrize("lang", pr.LANGS)
def test_each_language_passes_its_own_guard_and_names_no_one(lang):
    f = pr.zcg_facts(DATA)
    parts = pr.zcg_parts(f, lang)
    text = " ".join(parts["sentences"])
    assert inf.guard(text, text, lang) == (True, []) and inf.outbound_problem(text) is None
    assert not pr._names_in(text + "\n".join(parts["tail"]), f["names"])  # no grant (no person) is named
    for n in (f["grants"], f["milestones"], f["report_posts"], f["payouts_checked"], f["overdue_milestones"], 420000):
        assert re.search(rf"(?<![\d.,]){n}(?![\d])", text), n
    tail = "\n".join(parts["tail"])
    assert "python -m tools zcg-replay" in tail and "docs/zcg_replay/grants.json" in tail and "ZIP 1016" in tail
    assert len(parts["tail"]) == 11 and parts["as_of"] == DATA["as_of"]


def test_the_caveats_are_carried_verbatim():
    tail = "\n".join(pr.zcg_parts(pr.zcg_facts(DATA), "en")["tail"])
    for s in ("is not a missing report", "Dates in the tracker are estimates", "Our rules are a model, not ZCG's process",
              "questions about the process, not findings about any grantee", "Questions to ask, not findings"):
        assert s in tail
    for lang in pr.LANGS:
        for k in ("c1", "c2", "c3", "c4", "q1", "q2", "q3"):
            assert pr.ZCG_T[k][lang] in "\n".join(pr.zcg_parts(pr.zcg_facts(DATA), lang)["tail"])


def test_other_statuses_are_counted_not_lost():
    data = json.loads(json.dumps(DATA))
    data["grants"][0]["status"]["value"] = "Paused"
    text = " ".join(pr.zcg_parts(pr.zcg_facts(data), "en")["sentences"])
    assert ", other 1." in text


# --- the model only rewords: guard, retry, template ---------------------------------------------------


def test_model_text_passes_the_guard_and_the_tail_is_appended(tmp_path):
    m = FakeModel("good")
    out = maker(m, tmp_path)("en")
    assert out["source"] == "model" and out["summary"].startswith("In short: ZCG public grant tracker")
    assert out["text"].startswith(out["summary"] + "\n\nQuestions to ask, not findings:")
    assert out["as_of"] == DATA["as_of"] and out["as_of_height"] is None and len(m.prompts) == 1
    assert "Caveats" not in m.prompts[0] and "forum.zcashcommunity.com" not in m.prompts[0]  # the tail stays here


def test_an_added_number_is_refused_retried_once_then_template(tmp_path):
    m = FakeModel("adds")
    out = maker(m, tmp_path)("ru")
    template = " ".join(pr.zcg_parts(pr.zcg_facts(DATA), "ru")["sentences"])
    assert out["source"] == "template" and out["summary"] == template and len(m.prompts) == 2
    assert any("999" in r for r in out["guard_reasons"]) and out["charge"]["charged_cents"] == 0.82
    m2 = FakeModel("adds", "good")
    out2 = maker(m2, tmp_path)("kk")
    assert out2["source"] == "model_retry" and len(m2.prompts) == 2 and "999" in m2.prompts[1]


def test_a_summary_that_names_a_grant_is_not_published(tmp_path):
    out = maker(FakeModel("names"), tmp_path)("en")
    # the name is no number: the number guard passes, then the name check sends the template
    assert out["source"] == "template" and "named a grant" in out["guard_reasons"]
    assert DATA["grants"][0]["project"] not in out["text"]


def test_the_daily_cap_can_refuse_the_retry(tmp_path):
    m = FakeModel("adds")
    out = maker(m, tmp_path, may_retry=lambda spent: False)("en")
    assert out["source"] == "template" and len(m.prompts) == 1 and "daily AI spend cap" in out["note"]


# --- the book: paid, delivered, duplicate, conflict, books per product -------------------------------


def _tx(chain, memo, amount=pr.PRICE_ZAT):
    chain.add_tx("in", amount, memo, mined=True)
    return chain.list_transactions()


def test_process_delivers_without_a_campaign_and_books_count_per_product(tmp_path):
    chain = MockChain()
    book = pr.empty_book()
    calls = []

    def make_zcg(lang):
        calls.append(lang)
        return {"text": "ZCG review", "source": "model", "backend": "fake", "as_of": DATA["as_of"],
                "as_of_height": None, "charge": {"charged_cents": 0.3}, "attempts": [{"guard": "passed",
                                                                                       "charged_cents": 0.3}]}

    def no_report(slug, lang):
        raise AssertionError("a ZCG payment must not order a campaign report")

    memo = pr.zcg_memo("en", NONCE)
    ev = pr.process(book, _tx(chain, memo), campaigns=set(), make_report=no_report, make_zcg=make_zcg)
    assert [e.kind for e in ev] == ["paid", "delivered"] and calls == ["en"]
    v = pr.public_view(book, NONCE)
    assert v["kind"] == "zcg" and v["campaign"] == "zcg" and v["text"] == "ZCG review" and v["as_of"] == DATA["as_of"]
    ev = pr.process(book, _tx(chain, memo), campaigns=set(), make_report=no_report, make_zcg=make_zcg)
    assert [e.kind for e in ev] == ["duplicate"] and calls == ["en"]
    ev = pr.process(book, _tx(chain, pr.zcg_memo("ru", NONCE)), campaigns=set(), make_report=no_report,
                    make_zcg=make_zcg)
    assert [e.kind for e in ev] == ["conflict"] and "ZCG review en" in ev[0].detail
    slug = chain.campaigns[0].slug
    ev = pr.process(book, _tx(chain, pr.report_memo(slug, "en", "ZZ001112CD")), campaigns={slug},
                    make_report=lambda s, lang: {"text": "report", "source": "template"}, make_zcg=make_zcg)
    assert [e.kind for e in ev] == ["paid", "delivered"]
    b = pr.books(book)
    assert b["reports"] == 2 and b["zcg_reviews"] == 1 and b["briefs"] == 0
    assert b["by_kind"]["zcg"] == {"count": 1, "delivered": 1, "revenue_zat": 300_000, "ai_cost_cents": 0.3}
    assert b["by_kind"]["report"]["count"] == 1 and b["by_kind"]["brief"]["count"] == 0
    assert "by_kind" in pr.books_public(book) and "rows" not in pr.books_public(book)


def test_underpaid_waits_and_the_default_maker_is_the_template_without_a_model(tmp_path, monkeypatch):
    monkeypatch.delenv("INFERENCE_BACKEND", raising=False)
    monkeypatch.setenv("INFERENCE_DATA_DIR", str(tmp_path))
    chain = MockChain()
    book = pr.empty_book()
    memo = pr.zcg_memo("kk", NONCE)
    ev = pr.process(book, _tx(chain, memo, 40_000), campaigns=set(), make_report=None)
    assert [e.kind for e in ev] == ["underpaid"] and pr.public_view(book, NONCE)["missing_zat"] == 60_000
    ev = pr.process(book, _tx(chain, memo, 60_000), campaigns=set(), make_report=None)  # no make_zcg: the default
    assert [e.kind for e in ev] == ["paid", "delivered"]
    v = pr.public_view(book, NONCE)
    assert v["source"] == "template" and v["text"].startswith("ZCG гранттарының ашық трекері")
    assert "Ескертпелер:" in v["text"]


def test_the_cap_holds_a_zcg_review():
    chain = MockChain()
    book = pr.empty_book()
    ev = pr.process(book, _tx(chain, pr.zcg_memo("en", NONCE)), campaigns=set(), make_report=None,
                    can_order=lambda: False, make_zcg=lambda lang: pytest.fail("ordered over the cap"))
    assert [e.kind for e in ev] == ["paid", "held"] and pr.public_view(book, NONCE)["held"] == "daily_cap"


# --- the command line --------------------------------------------------------------------------------


def test_cli_quote_buy_and_books(capsys, monkeypatch, tmp_path):
    monkeypatch.delenv("PAYMENT_ZECD_URL", raising=False)
    monkeypatch.setenv("CHAIN", "mock")
    assert tpr.main(["quote", "--zcg", "--lang", "ru"]) == 0
    out = capsys.readouterr().out
    assert "memo:    AQ1 ZCG ru " in out and "ZCG grants replay" in out
    assert tpr.main(["quote", "auyl-mektep", "--zcg"]) == 2 and "no campaign" in capsys.readouterr().err
    assert tpr.main(["quote"]) == 2 and "--zcg" in capsys.readouterr().err
    assert tpr.main(["buy", "--zcg", "--proposal", "P1", "--wallet-url", "http://127.0.0.1:1/"]) == 2
    capsys.readouterr()

    path = tmp_path / "book.json"
    monkeypatch.setenv("PAID_REPORTS_FILE", str(path))
    book = pr.empty_book()
    pr.process(book, _tx(MockChain(), pr.zcg_memo("en", NONCE)), campaigns=set(), make_report=None,
               make_zcg=lambda lang: {"text": "t", "source": "model", "charge": {"charged_cents": 0.25}})
    pr.save_book(path, book)
    assert tpr.main(["books"]) == 0
    out = capsys.readouterr().out
    assert f"{NONCE} ZCG review en delivered" in out
    assert "product ZCG grants review (AQ1 ZCG): 1 (1 delivered), received 0.001 ZEC, AI cost 0.25 cents" in out
    assert tpr.main(["show", NONCE]) == 0 and "as_of:" not in capsys.readouterr().out  # the stub gave no as_of


def test_cli_demo_zcg(capsys, monkeypatch):
    monkeypatch.delenv("INFERENCE_BACKEND", raising=False)
    assert tpr.main(["demo", "--zcg", "--lang", "en"]) == 0
    out = capsys.readouterr().out
    assert "quote: AQ1 ZCG en " in out and "delivered" in out and "Caveats:" in out and "duplicate" in out


def test_serve_once_orders_a_zcg_review(tmp_path, monkeypatch):
    path = tmp_path / "book.json"
    chain = MockChain()
    backend = tpr.make_backend(chain, ":memory:")
    m = FakeModel("good")
    chain.add_tx("in", pr.PRICE_ZAT, pr.zcg_memo("en", NONCE), mined=True)
    ev = tpr.serve_once(backend, m.backend(), path, min_conf=1, env={"INFERENCE_DATA_DIR": str(tmp_path)})
    assert [e.kind for e in ev] == ["paid", "delivered"] and len(m.prompts) == 1
    v = pr.public_view(pr.load_book(path), NONCE)
    assert v["source"] == "model" and "Caveats:" in v["text"] and v["kind"] == "zcg"


def test_cli_args_parse():
    ns = argparse.Namespace(slug=None, proposal=None, zcg=True)
    assert tpr._product(ns) is None
    assert tpr._product(argparse.Namespace(slug="x", proposal=None, zcg=False)) is None
