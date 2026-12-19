"""Paid pre-vote brief of one proposal (memo ``AQ1 BRF <slug>:P<id> <lang> <nonce>``), offline: MockChain and a
fake model, no network, nothing paid. Facts come from the recomputed tally; the model only rewords the summary,
behind the fact guard, else the template; the recipient, disclosure, milestones, flags and commands are verbatim."""

import argparse
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import inference as inf  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.chain_mock import MockChain, demo_address  # noqa: E402
from core.memo import parse_memo  # noqa: E402
from tools import paidreport as tpr  # noqa: E402

SLUG = "baspana-almaty"  # the MockChain's proposals P1 (approved), P2 (open), P3 (rejected) belong to it
ADDR = demo_address("paid-report")
NONCE = "AB001112CD"


class FakeModel:
    """Stands in for Overpay: counts calls, answers with a rewording that keeps every fact, or one that adds one."""

    def __init__(self, mode="good"):
        self.mode, self.prompts = mode, []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        text = prompt.split("\n\n", 1)[1]
        answer = "In short: " + text if self.mode == "good" else text + " Also 999 ZEC."
        return answer, {"charged_cents": 0.41, "authorized_cents": 5, "order_id": f"ord{len(self.prompts)}"}

    def backend(self):
        return inf.Backend("overpay", self, "fake model (tests)", remote=True)


# --- memo: new kind, old memos unchanged -------------------------------------------------------


def test_brief_memo_round_trip_and_report_memo_unchanged():
    q = pr.quote(SLUG, "ru", ADDR, nonce="ab0o1il2cd", proposal=2)
    assert q["memo"] == f"AQ1 BRF {SLUG}:P2 ru {NONCE}" and q["kind"] == "brief" and q["proposal"] == 2
    assert q["amount_zat"] == pr.PRICE_ZAT and q["uri"].startswith(f"zcash:{ADDR}?amount=0.001&memo=")
    want = {"kind": "brief", "campaign": SLUG, "proposal": 2, "lang": "ru", "nonce": NONCE}
    assert pr.parse_paid_memo(q["memo"]) == want
    assert pr.parse_paid_memo(f"  aq1 brf {SLUG.upper()}:p2 RU ab001112cd\x00") == want
    assert pr.parse_paid_memo(f"AQ1 BRF {SLUG}:2 ru {NONCE}".encode()) == want  # the P is optional
    assert pr.parse_report_memo(q["memo"]) is None  # an old reader never mistakes a brief for a report
    r = pr.quote(SLUG, "en", ADDR, nonce=NONCE)
    assert r["memo"] == f"AQ1 RPT {SLUG} en {NONCE}" and r["kind"] == "report" and "proposal" not in r
    assert pr.parse_report_memo(r["memo"]) == (SLUG, "en", NONCE)
    assert pr.parse_paid_memo(r["memo"])["kind"] == "report"
    p = parse_memo(q["memo"])
    assert p.kind == "foreign" and p.campaign_slug is None  # never a donation or a vote


@pytest.mark.parametrize("memo", [
    f"AQ1 BRF {SLUG} ru {NONCE}", f"AQ1 BRF {SLUG}:P0 ru {NONCE}", f"AQ1 BRF {SLUG}:P ru {NONCE}",
    f"AQ1 BRF {SLUG}:Px ru {NONCE}", f"AQ1 BRF {SLUG}:P1234567890 ru {NONCE}", f"AQ1 BRF :P1 ru {NONCE}",
    f"AQ1 BRF {SLUG}:P1 de {NONCE}", f"AQ1 BRF {SLUG}:P1:P2 ru {NONCE}", f"AQ1 RPT {SLUG}:P1 ru {NONCE}",
    f"AQ1 BRF {SLUG}:P1 ru {NONCE} extra", f"AQ1|{SLUG}|BRF|P1|ru|{NONCE}",
])
def test_bad_brief_memos(memo):
    assert pr.parse_paid_memo(memo) is None


def test_brief_memo_refuses_bad_parts():
    for args in [(SLUG, 0, "ru", NONCE), (SLUG, True, "ru", NONCE), ("-bad-", 1, "ru", NONCE), (SLUG, 1, "de", NONCE)]:
        with pytest.raises(ValueError):
            pr.brief_memo(*args)


# --- the facts ----------------------------------------------------------------------------------


def tally(**kw):
    p = {"id": 7, "campaign_slug": SLUG, "title_en": "Roof repair", "title_ru": "Ремонт крыши", "title_kk": "Шатыр",
         "amount_zat": 500_000_000, "recipient": "Qurylys LLP, account 4471", "deadline_height": 3_150_300,
         "quorum_bps": 2000, "disclosure_en": "The builder is the chair's brother.", "disclosure_ru": "", "disclosure_kk": "",
         "milestones": []}
    t = {"proposal": p, "tip_height": 3_150_120, "status": "open", "blocks_left": 180, "yes_zat": 120_000_000,
         "no_zat": 30_000_000, "yes_voters": 2, "no_voters": 1, "eligible_zat": 400_000_000, "quorum_zat": 80_000_000,
         "spent_zat": 0, "flags": ["not_anchored"], "anchor": None, "finalized": False,
         "anchor_memo": f"AQ1|{SLUG}|PROP|P7|" + "ab" * 32,
         "milestones": [{"n": 1, "title_en": "Materials", "title_ru": "Материалы", "title_kk": "Материал",
                         "amount_zat": 300_000_000, "spent_zat": 0},
                        {"n": 2, "title_en": "Labour", "title_ru": "Работа", "title_kk": "Жұмыс",
                         "amount_zat": 200_000_000, "spent_zat": 0}]}
    t.update(kw)
    return t


def test_brief_facts_are_computed_not_written():
    b = pr.brief_parts(tally(), 327_445_678, "en", require_anchor=True)
    s = " ".join(b["sentences"])
    assert "P7 «Roof repair» asks for 5 ZEC; the campaign balance is 3.27445678 ZEC at block 3150120." in s
    assert "The amount is larger than the balance." in s
    assert "Conflict of interest: declared, quoted below." in s and "Milestones: 2, listed below." in s
    assert "Voting is open until block 3150300, blocks left: 180; results settle at block 3150310." in s
    assert "yes 1.2 ZEC, voters: 2; no 0.3 ZEC, voters: 1; weight that may vote: 4 ZEC" in s
    assert "Quorum: 0.8 ZEC of weight must vote, 1.5 ZEC has voted." in s and "Flags: 2, listed below." in s
    assert b["flags"] == ["amount_over_balance", "not_anchored"] and b["as_of_height"] == 3_150_120
    tail = "\n".join(b["tail"])
    assert "Recipient: Qurylys LLP, account 4471" in tail
    assert "The builder is the chair's brother." in tail  # the disclosure in its own words, never reworded
    assert "M1 Materials: 3 ZEC, spent 0 ZEC" in tail and "M2 Labour: 2 ZEC" in tail
    assert "amount_over_balance:" in tail and "not_anchored:" in tail
    assert f"python -m core.governance proposals.json --require-anchor" in tail and "python -m core.audit verify" in tail
    assert tally()["anchor_memo"] in tail
    # only the summary may leave the machine: no recipient, no disclosure, nothing the outbound check refuses
    assert "Qurylys" not in s and "brother" not in s and inf.outbound_problem(s) is None
    assert inf.guard(s, s, "en") == (True, [])


@pytest.mark.parametrize("lang", pr.LANGS)
def test_every_language_and_status_passes_its_own_guard(lang):
    for t in (tally(), tally(status="approved", finalized=True, blocks_left=0, flags=[], quorum_zat=0),
              tally(status="no_quorum", finalized=False, blocks_left=0, tip_height=3_150_305)):
        b = pr.brief_parts(t, 900_000_000, lang)
        s = " ".join(b["sentences"])
        assert inf.guard(s, s, lang) == (True, []), s
        assert pr.BRIEF_T["h_check"][lang] in "\n".join(b["tail"])


def test_closed_proposal_says_the_verdict_and_finality():
    b = pr.brief_parts(tally(status="rejected", finalized=False, blocks_left=0, tip_height=3_150_305), 900_000_000, "ru")
    s = " ".join(b["sentences"])
    assert "Голосование закрыто на блоке 3150300: отклонено" in s and "через блоков: 5" in s
    assert "Остатка хватает на эту сумму." in s and "amount_over_balance" not in b["flags"]


# --- end to end on the MockChain: pay, confirm, brief, guard, books -------------------------------


@pytest.fixture
def world(tmp_path, monkeypatch):
    book = tmp_path / "paid_reports.json"
    monkeypatch.setenv("PAID_REPORTS_FILE", str(book))
    chain = MockChain()
    backend = tpr.make_backend(chain, ":memory:")
    env = {"INFERENCE_DATA_DIR": str(tmp_path)}

    def run(model, **kw):
        return [(e.kind, e.nonce) for e in tpr.serve_once(backend, model.backend(), book, min_conf=1, env=env, **kw)]

    return chain, run, book


def test_end_to_end_brief_with_a_model_that_keeps_the_facts(world):
    chain, run, book = world
    model = FakeModel("good")
    q = pr.quote(SLUG, "en", ADDR, proposal=2)
    n = q["nonce"]
    chain.add_tx("in", q["amount_zat"], q["memo"])
    assert run(model) == [("waiting", n)] and model.prompts == []  # nothing ordered before a confirmation
    v = pr.public_view(pr.load_book(book), n)
    assert v["status"] == "waiting" and v["kind"] == "brief" and v["proposal"] == 2
    chain.mine()
    assert run(model) == [("paid", n), ("delivered", n)] and len(model.prompts) == 1
    v = pr.public_view(pr.load_book(book), n)
    assert v["status"] == "delivered" and v["source"] == "model" and v["kind"] == "brief" and v["proposal"] == 2
    summary, tail = v["text"].split("\n\n", 1)
    assert summary.startswith("In short: P2 «") and "Voting is open until block 3150200" in summary
    assert "Recipient: " in tail and "Check it yourself:" in tail and "python -m core.governance" in tail
    sent = model.prompts[0]
    assert "Recipient" not in sent and "curl" not in sent and "AQ1|" not in sent  # only the summary went out
    assert v["charged_cents"] == 0.41

    assert run(model) == [] and len(model.prompts) == 1  # a rescan: the txid is read once
    chain.add_tx("in", q["amount_zat"], q["memo"], mined=True)
    assert run(model) == [("duplicate", n)] and len(model.prompts) == 1
    chain.add_tx("in", q["amount_zat"], pr.brief_memo(SLUG, 3, "en", n), mined=True)  # same nonce, other proposal
    assert run(model) == [("conflict", n)]
    chain.add_tx("in", q["amount_zat"], pr.report_memo(SLUG, "en", n), mined=True)  # same nonce, a report
    assert run(model) == [("conflict", n)] and len(model.prompts) == 1

    b = pr.books(pr.load_book(book), usd_per_zec=40.0)
    assert b["reports"] == 1 and b["briefs"] == 1 and b["delivered"] == 1
    assert b["revenue_zat"] == 4 * pr.PRICE_ZAT and b["ai_cost_cents"] == 0.41 and b["self_funding"] == "yes"
    assert b["rows"][0]["kind"] == "brief" and b["rows"][0]["proposal"] == 2


def test_a_model_that_adds_a_fact_is_refused_and_the_template_is_published(world):
    chain, run, book = world
    model = FakeModel("bad")
    q = pr.quote(SLUG, "ru", ADDR, proposal=1)
    chain.add_tx("in", q["amount_zat"], q["memo"], mined=True)
    assert run(model) == [("paid", q["nonce"]), ("delivered", q["nonce"])]
    v = pr.public_view(pr.load_book(book), q["nonce"])
    assert v["source"] == "template" and "rejected by the guard" in v["note"] and "999" not in v["text"]
    assert v["text"].startswith("P1 «") and "одобрено" in v["text"] and "Получатель: " in v["text"]
    # a rejected answer is paid for too, and so is its one retry: both are in the books
    assert v["charged_cents"] == 0.82 and len(model.prompts) == 2 and "999" in model.prompts[1]


def test_unknown_proposal_or_campaign_is_kept_without_a_model_call(world):
    chain, run, book = world
    model = FakeModel()
    wrong = pr.quote("auyl-mektep", "en", ADDR, proposal=2)  # P2 belongs to another campaign
    missing = pr.quote(SLUG, "en", ADDR, proposal=99)
    nowhere = pr.quote("no-such-camp", "en", ADDR, proposal=1)
    for q in (wrong, missing, nowhere):
        chain.add_tx("in", q["amount_zat"], q["memo"], mined=True)
    kinds = dict((n, k) for k, n in run(model))
    assert kinds == {wrong["nonce"]: "unknown_proposal", missing["nonce"]: "unknown_proposal",
                     nowhere["nonce"]: "unknown_campaign"}
    assert model.prompts == []
    assert pr.books(pr.load_book(book))["revenue_zat"] == 3 * pr.PRICE_ZAT  # kept, shown in the books


def test_the_same_daily_cap_holds_briefs(world):
    chain, run, book = world
    model = FakeModel()
    first, second = pr.quote(SLUG, "en", ADDR, proposal=1), pr.quote(SLUG, "kk", ADDR, proposal=2)
    chain.add_tx("in", first["amount_zat"], first["memo"], mined=True)
    assert run(model, cap_cents=0.4)[-1] == ("delivered", first["nonce"])
    chain.add_tx("in", second["amount_zat"], second["memo"], mined=True)
    assert run(model, cap_cents=0.4) == [("paid", second["nonce"]), ("held", second["nonce"])]
    assert len(model.prompts) == 1 and pr.public_view(pr.load_book(book), second["nonce"])["held"] == "daily_cap"


def test_old_book_rows_read_as_reports(tmp_path):
    old = pr.empty_book()
    old["reports"]["ZZZZZZZZZZ"] = {"nonce": "ZZZZZZZZZZ", "campaign": SLUG, "lang": "en", "status": "delivered",
                                    "paid_zat": pr.PRICE_ZAT, "extra_zat": 0, "txids": ["a"], "text": "t",
                                    "created_at": "2026-12-19T00:00:00+00:00"}
    v = pr.public_view(old, "ZZZZZZZZZZ")
    assert v["kind"] == "report" and "proposal" not in v
    assert pr.books(old)["briefs"] == 0 and pr.books(old)["rows"][0]["kind"] == "report"


def test_a_paid_brief_without_a_brief_maker_waits():
    from core.models import LedgerTx

    book = pr.empty_book()
    memo = pr.brief_memo(SLUG, 1, "en", NONCE)
    tx = LedgerTx(txid="b" * 64, campaign_slug=None, direction="in", amount_zat=pr.PRICE_ZAT, memo_raw=memo, donor_code=None, note="",
                  block_height=10, confirmations=1, seen_at="2026-12-19T00:00:00+00:00")
    ev = pr.process(book, [tx], campaigns={SLUG}, proposals={1: SLUG}, make_report=lambda s, l: {})
    assert [e.kind for e in ev] == ["paid", "error"] and book["reports"][NONCE]["status"] == "paid"


# --- the web server: quote, simulate, hands-off delivery ------------------------------------------


def make_app(tmp_path):
    e = {"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none"}
    return create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False, paid_env=e)


def test_api_quote_status_and_books_for_a_brief(tmp_path):
    app = make_app(tmp_path)
    paid, model = app.state.paid, FakeModel()
    paid.ai = model.backend()
    with TestClient(app) as c:
        assert c.get("/api/paid-reports/offer").json()["kinds"] == ["report", "brief"]
        q = c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "kk", "proposal": 2}).json()
        n = q["nonce"]
        assert q["memo"] == f"AQ1 BRF {SLUG}:P2 kk {n}" and q["kind"] == "brief" and q["proposal"] == 2
        v = c.post("/api/paid-reports/status", json={"nonce": n}).json()
        assert v["status"] == "quoted" and v["kind"] == "brief" and v["proposal"] == 2
        for bad, code in [({"campaign": "auyl-mektep", "proposal": 2}, 404), ({"campaign": SLUG, "proposal": 99}, 404),
                          ({"campaign": SLUG, "proposal": 0}, 422), ({"campaign": SLUG, "proposal": "P2"}, 422)]:
            r = c.post("/api/paid-reports/quote", json=bad | {"lang": "en"})
            assert r.status_code == code, (bad, r.status_code)
        assert c.post("/api/paid-reports/quote", json={"campaign": SLUG, "lang": "en"}).json()["kind"] == "report"

        c.post("/api/paid-reports/simulate", json={"nonce": n})
        assert [e.kind for e in paid.run_once()] == ["waiting"]
        assert [e.kind for e in paid.run_once()] == ["paid", "delivered"]
        v = c.post("/api/paid-reports/status", json={"nonce": n}).json()
        assert v["status"] == "delivered" and v["kind"] == "brief" and v["source"] == "model" and v["demo"] is True
        assert "P2 «" in v["text"] and "Алушы: " in v["text"] and "Өзіңіз тексеріңіз:" in v["text"]
        assert c.get(f"/api/reports/{n}").json()["kind"] == "brief"
        b = c.get("/api/paid-reports/books").json()
        assert b["briefs"] == 1 and b["delivered"] == 1 and n not in json.dumps(b)
        assert b["spent_today_cents"] == 0.41  # the same daily spend counter as reports


# --- the CLI -----------------------------------------------------------------------------------------


def test_cli_quote_with_a_proposal(capsys, monkeypatch):
    monkeypatch.delenv("CHAIN", raising=False)
    monkeypatch.delenv("ZCASH_NETWORK", raising=False)
    assert tpr.main(["quote", SLUG, "--proposal", "P2", "--lang", "ru"]) == 0
    out = capsys.readouterr().out
    assert f"memo:    AQ1 BRF {SLUG}:P2 ru " in out and "brief:   P2 of " in out
    with pytest.raises(SystemExit):
        tpr.main(["quote", SLUG, "--proposal", "P0"])


def test_cli_buy_is_refused_on_mainnet(capsys, monkeypatch):
    monkeypatch.setenv("ZCASH_NETWORK", "main")
    assert tpr.main(["buy", SLUG, "--proposal", "1", "--wallet-url", "http://127.0.0.1:1/"]) == 2
    assert "refused" in capsys.readouterr().err


def test_cli_wait_and_show(tmp_path, monkeypatch, capsys):
    book = tmp_path / "b.json"
    monkeypatch.setenv("PAID_REPORTS_FILE", str(book))
    t = [0.0]
    assert tpr.wait_and_show(NONCE, 30, 10, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0]) == 1
    assert "not delivered within 30 s" in capsys.readouterr().err
    b = pr.empty_book()
    b["reports"][NONCE] = {"nonce": NONCE, "campaign": SLUG, "lang": "en", "status": "delivered", "kind": "brief",
                           "proposal": 2, "paid_zat": pr.PRICE_ZAT, "extra_zat": 0, "txids": [], "text": "S\n\nRecipient: x",
                           "created_at": "2026-12-19T00:00:00+00:00", "source": "template"}
    pr.save_book(book, b)
    assert tpr.wait_and_show(NONCE, 30, 10, sleep=lambda s: None) == 0
    out = capsys.readouterr().out
    assert "status: delivered" in out and "kind: brief" in out and "Recipient: x" in out


def test_cli_demo_brief(capsys):
    assert tpr.main(["demo", "--proposal", "P3", "--lang", "en"]) == 0
    out = capsys.readouterr().out
    assert f"AQ1 BRF {SLUG}:P3 en " in out and "delivered" in out and "Check it yourself:" in out


def test_cli_args():
    assert tpr.proposal_id("P12") == 12 and tpr.proposal_id("p3") == 3 and tpr.proposal_id("4") == 4
    for bad in ("P0", "x", "P-1", "1" * 10):
        with pytest.raises(argparse.ArgumentTypeError):
            tpr.proposal_id(bad)
