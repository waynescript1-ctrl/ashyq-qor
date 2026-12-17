"""The crowd estimate counts public ledger rows and nothing else."""

from datetime import datetime, timedelta, timezone

from core.crowd import crowd_estimate
from core.models import LedgerTx

NOW = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
ZEC = 100_000_000


def tx(i, amount=ZEC, code=None, days=1, kind="donation", direction="in", conf=3):
    seen = (NOW - timedelta(days=days)).isoformat()
    return LedgerTx(f"t{i}", "c", direction, amount, "", code or f"CODE{i:04d}", "", 10 if conf else None, conf, seen, kind=kind)


def est(rows, amount=None, own=None):
    return crowd_estimate(rows, amount, own, NOW)


def test_empty_ledger():
    assert est([], ZEC) == {"days": 30, "donors": 0, "gifts": 0, "similar": 0, "blends": False}
    assert est([])["similar"] is None


def test_one_donor():
    r = est([tx(1)], ZEC)
    assert (r["donors"], r["gifts"], r["similar"], r["blends"]) == (1, 1, 1, False)


def test_same_code_counts_once_as_donor():
    r = est([tx(1, code="AAAA0000"), tx(2, code="AAAA0000")])
    assert (r["donors"], r["gifts"]) == (1, 2)


def test_many_identical_amounts_blend():
    r = est([tx(i) for i in range(10)], ZEC)
    assert (r["donors"], r["similar"], r["blends"]) == (10, 10, True)


def test_own_code_not_counted_as_similar():
    r = est([tx(i, code="OWN00000" if i == 0 else None) for i in range(3)], ZEC, own="OWN00000")
    assert r["similar"] == 2 and not r["blends"]


def test_similarity_band_is_twenty_percent():
    rows = [tx(1, amount=int(1.2 * ZEC)), tx(2, amount=int(0.8 * ZEC)), tx(3, amount=int(1.21 * ZEC)), tx(4, amount=ZEC * 3)]
    assert est(rows, ZEC)["similar"] == 2


def test_old_unconfirmed_votes_and_spends_ignored():
    rows = [tx(1, days=31), tx(2, conf=0), tx(3, kind="vote"), tx(4, direction="out"), tx(5, days=29)]
    assert est(rows, ZEC)["gifts"] == 1


def test_bad_time_is_skipped():
    bad = tx(1)
    bad.seen_at = "yesterday"
    assert est([bad])["gifts"] == 0
