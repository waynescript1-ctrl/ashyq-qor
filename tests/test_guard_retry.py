"""The prompt lists the facts the guard checks; a refused answer is retried once with the guard's reasons;
both calls are paid for, counted against the daily cap and kept in the book. Offline: no network."""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402

# the live brief of 19 Dec 2026 (docs/OVERPAY.md): the model dropped the block height 4762020
TALLY = {"proposal": {"id": 1, "campaign_slug": "baspana-almaty", "amount_zat": 20_000_000, "deadline_height": 4_762_100,
                      "title_en": "120 kg of dry food", "recipient": "utest1example"},
         "tip_height": 4_762_020, "status": "open", "blocks_left": 80, "yes_zat": 0, "no_zat": 0, "yes_voters": 0,
         "no_voters": 0, "eligible_zat": 150_000_000, "quorum_zat": 0, "flags": [], "milestones": [], "spent_zat": 0,
         "anchor_memo": "AQ1 X"}
BRIEF = " ".join(pr.brief_parts(TALLY, 5_000_000, "en")["sentences"])


class Model:
    """Answers from a list, one per call; records every prompt; each call costs 0.2 cents."""

    def __init__(self, *answers):
        self.answers, self.prompts = list(answers), []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        text = prompt.split("\n\n", 1)[1]
        a = self.answers.pop(0)
        return (a(text) if callable(a) else a), {"charged_cents": 0.2, "authorized_cents": 5,
                                                  "order_id": f"o{len(self.prompts)}"}

    def backend(self):
        return inf.Backend("overpay", self, "test model", remote=True)


DROP = lambda t: t.replace(" at block 4762020", "")  # noqa: E731  what the live model did
KEEP = lambda t: "In short: " + t  # noqa: E731


def test_prompt_lists_each_required_number_with_its_label_and_ends_with_the_text():
    p = inf.build_prompt(BRIEF, "en")
    assert "- 4762020 (block height)\n" in p and "- 0.05 ZEC (balance)\n" in p and "- 0.2 ZEC\n" in p
    assert p.endswith("Text:\n\n" + BRIEF) and p.index("\n\n") == p.index("Text:\n\n") + 5
    assert len(p.split("Text:")[0].split("\n")[0]) < 300  # the instruction itself stays short
    for lang in ("ru", "kk"):
        s = " ".join(pr.brief_parts(TALLY, 5_000_000, lang)["sentences"])
        q = inf.build_prompt(s, lang)
        assert "- 4762020 (block height)\n" in q and q.endswith("\n\n" + s)


def test_facts_list_unit_as_written_and_verdicts_and_skip_number_words():
    facts = inf.required_facts("Raised 1.5 TAZ, eight donations. P2: approved.", "en")
    assert "- 1.5 TAZ (raised)" in facts and "- 2" in facts and "- «approved»" in facts
    assert not any(f.startswith("- 8") for f in facts)  # a number the text writes as a word stays a word


def test_a_dropped_number_is_retried_with_the_reason_and_the_retry_is_used(tmp_path):
    m = Model(DROP, KEEP)
    r = inf.rephrase_result(BRIEF, "en", m.backend(), usage_file=tmp_path / "u.json")
    assert r["source"] == "model_retry" and r["text"] == "In short: " + BRIEF
    assert len(m.prompts) == 2 and "you dropped 4762020" in m.prompts[1] and "refused" in m.prompts[1]
    assert "you dropped" not in m.prompts[0]
    assert r["guard_reasons"] == ["lost numbers 4762020"] and "second try" in r["note"]
    assert r["charge"] == {"charged_cents": 0.4, "authorized_cents": 10.0, "order_id": "o1,o2"}
    assert [a["guard"] for a in r["attempts"]] == ["rejected", "passed"]
    u = next(iter(inf.load_usage(tmp_path / "u.json")["months"].values()))["overpay"]
    assert (u["calls"], u["accepted"], u["rejected"], u["charged_cents"]) == (2, 1, 1, 0.4)


def test_two_refusals_fall_back_to_the_template_and_both_are_paid(tmp_path):
    m = Model(DROP, lambda t: t.replace("0.05 ZEC", "0.5 ZEC"))
    r = inf.rephrase_result(BRIEF, "en", m.backend(), usage_file=tmp_path / "u.json")
    assert r["source"] == "template" and r["text"] == BRIEF and len(m.prompts) == 2
    assert r["guard_reasons"][0] == "lost numbers 4762020" and "lost numbers 0.05" in r["guard_reasons"]
    assert "on 2 tries" in r["note"] and r["note"].endswith(": template text") and r["charge"]["charged_cents"] == 0.4


def test_first_answer_passing_makes_one_call(tmp_path):
    m = Model(KEEP)
    r = inf.rephrase_result(BRIEF, "en", m.backend(), usage_file=tmp_path / "u.json")
    assert r["source"] == "model" and len(m.prompts) == 1 and r["guard_reasons"] == []


def test_the_cap_can_refuse_the_retry(tmp_path):
    seen = []
    m = Model(DROP, KEEP)
    r = inf.rephrase_result(BRIEF, "en", m.backend(), usage_file=tmp_path / "u.json",
                            may_retry=lambda spent: seen.append(spent) or False)
    assert seen == [0.2] and len(m.prompts) == 1 and r["source"] == "template" and "daily AI spend cap" in r["note"]


def test_a_failed_retry_keeps_the_template(tmp_path):
    def boom(t):
        raise TimeoutError
    r = inf.rephrase_result(BRIEF, "en", Model(DROP, boom).backend(), usage_file=tmp_path / "u.json")
    assert r["source"] == "template" and "the retry failed (TimeoutError)" in r["note"] and r["charge"]["charged_cents"] == 0.2


def test_reasons_with_a_donor_code_are_never_sent_back(tmp_path):
    m = Model(lambda t: t + " Donor K7M2Q9XA.", KEEP)
    r = inf.rephrase_result(BRIEF, "en", m.backend(), usage_file=tmp_path / "u.json")
    assert len(m.prompts) == 1 and r["source"] == "template" and "must not leave the machine" in r["note"]


def _deliver(answers, book_cap=None):
    m = Model(*answers)
    book = pr.empty_book()
    r = {"nonce": "AB001112CD", "campaign": "baspana-almaty", "lang": "en", "status": "paid", "kind": "brief",
         "proposal": 1, "paid_zat": pr.PRICE_ZAT, "extra_zat": 0, "txids": [], "created_at": "2026-12-19T00:00:00+00:00"}
    book["reports"][r["nonce"]] = r
    src = lambda slug, pid, lang: pr.brief_parts(TALLY, 5_000_000, lang)  # noqa: E731
    with tempfile.TemporaryDirectory() as d:
        make = pr.brief_maker(src, m.backend(), {"INFERENCE_DATA_DIR": d}, book_cap)
        ev = pr.process(book, [], campaigns={"baspana-almaty"}, make_report=lambda s, lang: {}, make_brief=make)
    return book, ev, m


def test_the_book_records_source_reasons_and_each_paid_call():
    book, ev, m = _deliver([DROP, KEEP])
    r = book["reports"]["AB001112CD"]
    assert ev[0].kind == "delivered" and "for 2 calls" in ev[0].detail
    assert r["source"] == "model_retry" and r["guard_reasons"] == ["lost numbers 4762020"]
    assert r["charged_cents"] == 0.4 and [a["charged_cents"] for a in r["attempts"]] == [0.2, 0.2]
    assert pr.spent_on(book, pr.utc_day(r["delivered_at"])) == 0.4  # both calls count against the daily cap


def test_books_show_the_share_of_model_and_template_and_the_average_cost():
    book = pr.empty_book()
    for i, (src, cost, calls) in enumerate([("model", 0.2, 1), ("model_retry", 0.4, 2), ("template", 0.4, 2),
                                            ("model", 0.2, 1)]):
        n = f"N{i}"
        book["reports"][n] = {"nonce": n, "campaign": "c", "lang": "en", "status": "delivered", "paid_zat": 100_000,
                              "extra_zat": 0, "charged_cents": cost, "source": src,
                              "attempts": [{"guard": "x", "charged_cents": cost / calls}] * calls}
    b = pr.books(book)
    assert b["by_source"] == {"model": 2, "model_retry": 1, "template": 1}
    assert (b["model_share"], b["avg_cost_cents"], b["avg_calls"]) == (0.75, 0.3, 1.5)
    assert "rows" not in pr.books_public(book) and pr.books_public(book)["model_share"] == 0.75
    assert pr.books(pr.empty_book())["model_share"] is None
