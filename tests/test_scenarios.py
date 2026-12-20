"""The sceptic's questions (docs/SCENARIOS.md, python -m tools scenarios): the tests no other file had,
and the checks that keep the scenario list honest (every named test exists, the doc is the list)."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from core import audit as A  # noqa: E402
from core.memo import parse_memo, vote_memo  # noqa: E402
from test_security_claims import (H0, SEED_A, SEED_B, SLUG, TIP, ZEC, anchor, code, donation, prop,  # noqa: E402
                                  status_of, tally, tx, vote, votekey)
from tools import scenarios as S  # noqa: E402


# --- 3. a vote under someone else's donor code ---------------------------------------------------------


def test_a_vote_under_another_members_code_with_ones_own_key_is_bad_key():
    """B has donated and holds a valid key chain, and sends a vote naming A's code: the key is not A's chain,
    so it is `bad_key`, carries no weight, and A's own later vote still counts."""
    p = prop()
    foreign = tx(4, "in", 10_000, vote_memo(SLUG, 1, code(SEED_A), "no", 0, votekey.key_at(SEED_B, 0)), H0 + 10)
    guessed = tx(5, "in", 10_000, vote_memo(SLUG, 1, code(SEED_A), "no", 0, "0" * 16), H0 + 11)
    base = [donation(1, SEED_A), donation(2, SEED_B), anchor(3, p)]
    r = tally(p, base + [foreign, guessed], TIP)
    assert status_of(r, 4) == ["bad_key"] and status_of(r, 5) == ["bad_key"]
    assert (r.yes_zat, r.no_zat, r.status) == (0, 0, "no_votes")
    r = tally(p, base + [foreign, guessed, vote(6, SEED_A, "yes", 0, H0 + 12)], TIP)
    assert status_of(r, 6) == ["counted"] and (r.yes_zat, r.no_zat) == (ZEC, 0)


# --- 6. an amount written in the memo ------------------------------------------------------------------


def test_an_amount_written_in_the_memo_moves_nothing():
    """The donation memo has no amount field: a note saying "100 ZEC" is text. Weight, the fund's total and
    the audit all take the amount the chain carries (0.001 ZEC here)."""
    p = prop()
    small = 100_000
    memo = f"AQ1|{SLUG}|{code(SEED_A)}|100 ZEC amount=10000000000"
    pm = parse_memo(memo)
    assert pm.kind == "donation" and pm.text.startswith("100 ZEC") and not hasattr(pm, "amount_zat")
    gift = tx(1, "in", small, memo)
    r = tally(p, [gift, vote(2, SEED_A, "yes", 0), anchor(3, p)], TIP)
    assert (r.yes_zat, r.eligible_zat) == (small, small) and [v.weight_zat for v in r.votes] == [small]
    rows = A.classify_all([gift], {SLUG})
    t = A.totals(rows, SLUG)
    assert (t.raised_zat, t.donations, t.balance_zat) == (small, 1, small)


# --- 7. a donation without confirmations ---------------------------------------------------------------


def test_an_unconfirmed_donation_is_pending_and_gives_no_weight():
    """A transaction in the mempool (no block, 0 confirmations) is shown as pending: it is not in the raised
    total or the balance, and a vote backed only by it has no weight. Mined, it counts."""
    p = prop()
    pending = tx(1, "in", 5 * ZEC, f"AQ1|{SLUG}|{code(SEED_A)}|", None)
    t = A.totals(A.classify_all([pending], {SLUG}), SLUG)
    assert (t.raised_zat, t.balance_zat, t.pending_in_zat) == (0, 0, 5 * ZEC)
    r = tally(p, [pending, vote(2, SEED_A, "yes", 0), anchor(3, p)], TIP)
    assert status_of(r, 2) == ["no_weight"] and r.yes_zat == 0
    mined = tx(1, "in", 5 * ZEC, pending.memo_raw, H0)
    assert tally(p, [mined, vote(2, SEED_A, "yes", 0), anchor(3, p)], TIP).yes_zat == 5 * ZEC


# --- 19. report mode: no proposal or tally anywhere in the API ------------------------------------------


def test_report_mode_hides_proposals_from_the_proposal_endpoints_too(tmp_path):
    """The campaign page hid a report-mode campaign's proposals, but /api/proposals and /api/proposals/<id>
    still served them with their tallies (found writing docs/SCENARIOS.md, fixed in api/backend.py)."""
    from test_wishes import SLUG as WSLUG, client, fund_file  # noqa: PLC0415

    from core.chain_mock import DEMO_TIP  # noqa: PLC0415
    from core.models import Proposal  # noqa: PLC0415

    with client(fund_file(tmp_path)) as c:
        b = c.app.state.backend
        b.store.upsert_proposal(Proposal(id=4, campaign_slug=WSLUG, title_kk="a", title_ru="a", title_en="a",
                                         amount_zat=10**7, recipient="x", deadline_height=DEMO_TIP + 50,
                                         created_at="2026-12-20T00:00:00+00:00"))
        b.modes[WSLUG] = "vote"
        b.set_rules()
        assert [t["proposal"]["id"] for t in c.get("/api/proposals").json()] == [4]
        assert c.get("/api/proposals/4").status_code == 200
        b.modes[WSLUG] = "report"
        b.set_rules()
        assert c.get("/api/proposals").json() == []
        assert c.get(f"/api/proposals?campaign={WSLUG}").json() == []
        assert c.get("/api/proposals/4").status_code == 404


# --- the list itself -----------------------------------------------------------------------------------


def _test_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_twenty_scenarios_each_with_a_command_and_existing_tests():
    assert len(S.SCENARIOS) == 20 and len({s.key for s in S.SCENARIOS}) == 20
    for s in S.SCENARIOS:
        assert s.question and s.answer and s.command.startswith("python -m ")
        assert s.tests, s.key
        for node in s.tests + s.optional:
            file, _, name = node.partition("::")
            path = ROOT / file
            assert path.is_file(), node
            assert name.split("[")[0] in _test_names(path), node


def test_the_doc_is_the_list():
    assert (ROOT / "docs" / "SCENARIOS.md").read_text(encoding="utf-8") == S.render_doc()


def test_registered_in_python_m_tools():
    src = (ROOT / "tools" / "__main__.py").read_text(encoding="utf-8")
    assert 'cmd == "scenarios"' in src and "  scenarios " in src
