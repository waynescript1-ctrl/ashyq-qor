"""Donor wishes (core/wishes.py): the memo word, the summary next to actual spending, and the report mode.

A wish is the first word ``#<category>`` of a donation's note; the fund decides, the page shows "what donors wished
for" next to "what was spent". Weight comes from the chain amount only, and only real donation / spend rows of the
campaign count. ``mode: report`` (the default for a campaign without proposals) has no voting at all.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.backend import Settings  # noqa: E402
from api.main import create_app  # noqa: E402
from core import wishes as W  # noqa: E402
from core.chain_mock import DEMO_TIP, MockChain, demo_address  # noqa: E402
from core.memo import donation_memo, parse_memo, spend_memo  # noqa: E402
from core.models import LedgerTx  # noqa: E402

SLUG = "paws"
CODE = "05VA0QHP"
CATS = W.check_categories([
    {"code": "food", "title_kk": "Азық", "title_ru": "Корм", "title_en": "Food"},
    {"code": "med", "title_kk": "Дәрі", "title_ru": "Лекарства", "title_en": "Medicine"},
    {"code": "vet", "title_kk": "Емдеу", "title_ru": "Лечение", "title_en": "Treatment"},
])


def row(direction, zat, memo, *, height=100, txid=None):
    row.n = getattr(row, "n", 0) + 1
    return LedgerTx(txid=txid or f"{row.n:064x}", campaign_slug=None, direction=direction, amount_zat=zat,
                    memo_raw=memo, donor_code=None, note="", block_height=height,
                    confirmations=0 if height is None else 5, seen_at="2026-12-20T10:00:00+00:00")


def gift(zat, text="", slug=SLUG, **kw):
    return row("in", zat, donation_memo(slug, CODE, text), **kw)


def cat(summary, code):
    return next(c for c in summary["categories"] if c["code"] == code)


# --- the word in the memo ---------------------------------------------------------------------------------------


def test_wish_word_round_trip_keeps_the_donation_memo():
    memo = donation_memo(SLUG, CODE, W.with_wish("med", "for the cats"))
    assert memo == "AQ1|paws|05VA0QHP|#med for the cats"
    pm = parse_memo(memo)  # an older reader sees an ordinary donation with a note
    assert pm.kind == "donation" and pm.donor_code == CODE and pm.text == "#med for the cats"
    assert W.read_word(pm.text) == ("wish", "med")
    assert W.donation_wish(gift(1, "#MED"), SLUG, CATS) == ("wish", "med")  # any case, like the other fields


def test_wish_after_the_region_tag():
    note = W.with_wish("food", "[kz:ALA] good luck")
    assert note == "[kz:ALA] #food good luck"
    assert W.read_word(note) == ("wish", "food")
    from core import regions

    assert regions.TAG.match(note).group(1) == "ALA"  # the region map still reads its tag


def test_with_wish_refuses_a_code_outside_the_grammar():
    for bad in ("m", "Med!", "лекарства", "a" * 13):
        with pytest.raises(ValueError):
            W.wish_word(bad)


def test_categories_and_mode_are_checked():
    with pytest.raises(ValueError):
        W.check_categories([{"code": "med"}, {"code": "med"}])
    with pytest.raises(ValueError):
        W.check_categories([{"code": "x"}])
    with pytest.raises(ValueError):
        W.check_categories([{"code": f"c{i:02d}"} for i in range(13)])
    with pytest.raises(ValueError):
        W.check_categories([{"code": "med", "amount": 5}])
    assert W.check_mode(None) == "report"
    assert W.check_mode(None, has_proposals=True) == "vote"
    assert W.check_mode("vote") == "vote"
    with pytest.raises(ValueError):
        W.check_mode("report", has_proposals=True)
    with pytest.raises(ValueError):
        W.check_mode("poll")


# --- the summary ------------------------------------------------------------------------------------------------


def test_summary_wishes_next_to_spending():
    rows = [gift(600, "#med"), gift(200, "#food thanks"), gift(100, "#med"), gift(100, "no wish here"),
            row("out", 300, spend_memo(SLUG, "#med pharmacy receipt 12")),
            row("out", 50, spend_memo(SLUG, "rent for the shed"))]
    s = W.summarize(rows, SLUG, CATS)
    assert s["raised_zat"] == 1000 and s["donations"] == 4 and s["donations_with_wish"] == 3
    assert cat(s, "med")["wished_zat"] == 700 and cat(s, "med")["share_bps"] == 7000 and cat(s, "med")["donors"] == 2
    assert cat(s, "food")["share_bps"] == 2000 and cat(s, "vet")["wished_zat"] == 0
    assert s["no_wish_zat"] == 100
    assert s["spent_zat"] == 350 and cat(s, "med")["spent_zat"] == 300 and s["spent_uncategorized_zat"] == 50


def test_donor_without_a_wish():
    s = W.summarize([gift(500), gift(300, "spasibo"), gift(200, "[kz:AST] spasibo")], SLUG, CATS)
    assert s["no_wish_zat"] == 1000 and s["donations_with_wish"] == 0
    assert all(c["wished_zat"] == 0 and c["share_bps"] == 0 for c in s["categories"])
    assert W.read_word("") == ("none", None) and W.read_word("thanks #med") == ("none", None)  # first word only


def test_unknown_category():
    s = W.summarize([gift(400, "#toys"), gift(100, "#med")], SLUG, CATS)
    assert s["unknown_zat"] == 400 and cat(s, "med")["wished_zat"] == 100
    assert W.donation_wish(gift(1, "#toys"), SLUG, CATS) == ("unknown", None)
    # a removed category is not silently moved anywhere: it stays visible as unknown
    assert W.summarize([gift(1, "#vet")], SLUG, CATS[:2])["unknown_zat"] == 1


@pytest.mark.parametrize("text", ["#m\u0435d",  # Cyrillic e
                                  "\uff03med",  # full-width number sign
                                  "#ｍed",  # full-width m
                                  "#med\u200b",  # zero-width space glued to the word
                                  "#"])
def test_look_alike_words_are_unknown_not_a_category(text):
    assert W.donation_wish(gift(1, text), SLUG, CATS) == ("unknown", None)
    assert W.summarize([gift(7, text)], SLUG, CATS)["unknown_zat"] == 7


def test_spoofing_does_not_move_wishes_or_spending():
    rows = [
        gift(100, "#med"),                                           # the one real wish
        gift(1, "#med 1000000 ZEC"),                                 # a number in the memo is not the weight
        row("in", 999, spend_memo(SLUG, "#med fake receipt")),       # incoming "spend": neither wish nor spend
        row("out", 999, donation_memo(SLUG, CODE, "#med")),          # outgoing "donation": no wish
        gift(999, "#med", slug="other-fund"),                         # another campaign's wish
        gift(999, "#med", height=None),                              # not mined yet
        row("in", 999, "AQ1|paws|VOTE|P1|05VA0QHP|yes|1.7NS9NANXQWWV3HWA"),  # a vote is not a donation
        row("in", 999, "#med"),                                       # no AQ1 memo at all
    ]
    s = W.summarize(rows, SLUG, CATS)
    assert cat(s, "med")["wished_zat"] == 101 and s["raised_zat"] == 101 and s["donations"] == 2
    assert s["spent_zat"] == 0 and cat(s, "med")["spent_zat"] == 0
    assert W.spend_category(row("in", 1, spend_memo(SLUG, "#med x")), SLUG, CATS) == ("none", None)


def test_spend_category_after_the_milestone_label():
    t = row("out", 10, spend_memo(SLUG, "#vet clinic bill", proposal_id=2, milestone=1))
    assert parse_memo(t.memo_raw).text.startswith("M1|")
    assert W.spend_category(t, SLUG, CATS) == ("wish", "vet")


# --- the app ----------------------------------------------------------------------------------------------------


class Watch(MockChain):
    def new_address(self):
        return demo_address("wishes-watch")


def fund_file(tmp_path, **camp):
    props = camp.pop("_proposals", [])
    doc = {"campaigns": [{"slug": SLUG, "title_kk": "Мысықтар", "title_ru": "Кошки", "title_en": "Cats",
                          "address": "auto", "goal_zat": 10**8,
                          "categories": [c.to_dict() for c in CATS], **camp}],
           "proposals": props}
    f = tmp_path / "fund.json"
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return f


def client(f, chain=None):
    s = Settings(db_path=":memory:", fund_file=str(f), mock_autopay=0, rate_limit=False)
    return TestClient(create_app(s, run_sync_loop=False, chain=chain or Watch(fixtures=False, tip=DEMO_TIP)))


def test_api_link_carries_the_wish_and_the_page_shows_the_summary(tmp_path):
    with client(fund_file(tmp_path)) as c:
        r = c.post(f"/api/campaigns/{SLUG}/request", json={"amount_zat": 3 * 10**7, "wish": "med", "note": "hi"})
        assert r.status_code == 200
        assert r.json()["memo"].endswith("|#med hi")
        assert c.post(f"/api/campaigns/{SLUG}/request", json={"amount_zat": 10**7}).status_code == 200
        bad = c.post(f"/api/campaigns/{SLUG}/request", json={"amount_zat": 10**7, "wish": "toys"})
        assert bad.status_code == 422 and bad.json()["detail"] == "unknown_category"
        for _ in range(3):
            c.app.state.backend.sync()
            c.app.state.backend.chain.mine(1)
        d = c.get(f"/api/campaigns/{SLUG}").json()
        w = d["wishes"]
        assert d["mode"] == "report" and d["proposals"] == []
        assert w["raised_zat"] == 4 * 10**7 and cat(w, "med")["share_bps"] == 7500 and w["no_wish_zat"] == 10**7


def test_report_mode_hides_voting(tmp_path):
    prop = {"id": 4, "campaign_slug": SLUG, "title_kk": "Дәрі", "title_ru": "Лекарства", "title_en": "Medicine",
            "amount_zat": 10**7, "recipient": "Clinic", "deadline_height": DEMO_TIP + 50}
    with pytest.raises(ValueError, match="report"):  # a report-only campaign cannot publish proposals
        with client(fund_file(tmp_path, mode="report", _proposals=[prop])):
            pass
    # without "mode", a fund file that publishes proposals keeps its voting (older fund files keep working)
    with client(fund_file(tmp_path, _proposals=[prop])) as c:
        d = c.get(f"/api/campaigns/{SLUG}").json()
        assert d["mode"] == "vote" and len(d["proposals"]) == 1
    # report mode: no proposals on the page, the list says so, votes and delegations are refused
    with client(fund_file(tmp_path)) as c:
        b = c.app.state.backend
        from core.models import Proposal

        b.store.upsert_proposal(Proposal(id=4, campaign_slug=SLUG, title_kk="a", title_ru="a", title_en="a",
                                         amount_zat=10**7, recipient="x", deadline_height=DEMO_TIP + 50,
                                         created_at="2026-12-20T00:00:00+00:00"))
        b.modes[SLUG] = "report"
        b.set_rules()
        d = c.get(f"/api/campaigns/{SLUG}").json()
        assert d["mode"] == "report" and d["proposals"] == []
        [row_] = [x for x in c.get("/api/campaigns").json() if x["campaign"]["slug"] == SLUG]
        assert row_["mode"] == "report" and row_["proposals"] == 0
        v = c.post("/api/proposals/4/vote", json={"choice": "yes", "vote_key": "0" * 16, "level": 1})
        assert v.status_code == 409 and v.json()["detail"] == "voting_off"
        dl = c.post(f"/api/campaigns/{SLUG}/delegate", json={"delegate_code": None, "vote_key": "0" * 16, "level": 1})
        assert dl.status_code == 409 and dl.json()["detail"] == "voting_off"


def test_demo_campaigns_with_proposals_still_vote():
    s = Settings(db_path=":memory:", rate_limit=False)
    with TestClient(create_app(s, run_sync_loop=False)) as c:
        voting = [x for x in c.get("/api/campaigns").json() if x["proposals"]]
        assert voting and all(x["mode"] == "vote" for x in voting)


def test_page_has_the_wishes_block_in_three_languages():
    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "wishesHtml(d)" in app and 'id="don-wish"' in app and 'state.camp.mode === "report"' in app
    i18n = (ROOT / "web" / "i18n.js").read_text(encoding="utf-8")
    for key in ("wish_title", "wish_asked", "wish_actual", "wish_label", "mode_report"):
        assert i18n.count(f"    {key}:") == 3, key


# --- the live testnet record ------------------------------------------------------------------------------------


def test_testnet_record_recomputes():
    from tools import wishes as tool

    if not tool.RECORD.exists():
        pytest.skip("no live record yet")
    lines: list[str] = []
    assert tool.check_record(tool.RECORD, "en", lines.append) == 0, "\n".join(lines)
    doc = json.loads(tool.RECORD.read_text(encoding="utf-8"))
    log = tool.LOG.read_text(encoding="utf-8")
    assert all(r["txid"] in log for r in doc["rows"])
    assert sum(1 for r in doc["rows"] if r["direction"] == "in") >= 3
