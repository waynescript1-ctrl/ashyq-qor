"""Crash safety: a sync or a vote batch that dies half-way leaves no partial rows.

Each test makes the process "die" (an exception) in the middle of a write, then checks that
the database is exactly what it was before, and that simply running again gives the same
state as a run that never crashed (re-running is idempotent).
"""

from dataclasses import replace

import pytest

from core.chain_mock import DEMO_TIP, MockChain, seed_demo
from core.governance import tally
from core.memo import parse_memo
from core.store import Store
from core.sync import sync

NOW = "2026-12-19T12:00:00+00:00"


class Boom(RuntimeError):
    pass


def snapshot(store: Store) -> tuple:
    rows = store.conn.execute("SELECT * FROM ledger ORDER BY txid, direction").fetchall()
    meta = store.conn.execute("SELECT key, value FROM meta ORDER BY key").fetchall()
    return [tuple(r) for r in rows], [tuple(m) for m in meta]


def tallies(store: Store) -> list:
    ledger = store.list_ledger()
    tip = store.get_tip() or 0
    return [tally(p, ledger, tip) for p in store.list_proposals()]


@pytest.fixture
def clean():
    """The state a run that never crashed reaches."""
    s = Store(":memory:")
    chain = MockChain()
    seed_demo(s, chain)
    sync(chain, s, now=NOW)
    yield snapshot(s), tallies(s)
    s.close()


def test_crash_after_rows_written_rolls_back_everything(seeded, monkeypatch, clean):
    store, chain = seeded
    before = snapshot(store)

    def die(tip):
        raise Boom("killed after upserting, before confirmations and cursor")

    monkeypatch.setattr(store, "refresh_confirmations", die)
    with pytest.raises(Boom):
        sync(chain, store, now=NOW)
    assert snapshot(store) == before  # no ledger rows without a cursor, no half-written meta
    assert store.get_cursor() is None

    monkeypatch.undo()
    sync(chain, store, now=NOW)
    assert snapshot(store) == clean[0]


def test_crash_in_the_middle_of_a_vote_batch(seeded, monkeypatch, clean):
    store, chain = seeded
    votes = [t for t in chain.list_transactions() if parse_memo(t.memo_raw).kind == "vote"]
    assert votes, "the demo chain carries vote memos"
    before = snapshot(store)
    real = store.upsert_tx
    calls = {"n": 0}
    stop_at = len(chain.list_transactions()) // 2

    def flaky(tx):
        calls["n"] += 1
        if calls["n"] == stop_at:
            raise Boom("killed half-way through recording votes")
        return real(tx)

    monkeypatch.setattr(store, "upsert_tx", flaky)
    with pytest.raises(Boom):
        sync(chain, store, now=NOW)
    assert calls["n"] == stop_at > 1  # some rows had been written before the crash...
    assert snapshot(store) == before  # ...and none of them survived it

    monkeypatch.undo()
    sync(chain, store, now=NOW)
    assert snapshot(store) == clean[0]
    assert tallies(store) == clean[1]  # every vote counted once, none lost


def test_rerun_after_success_is_idempotent(seeded, clean):
    store, chain = seeded
    sync(chain, store, now=NOW)
    r = sync(chain, store, now=NOW)
    assert (r.inserted, r.updated) == (0, 0)
    assert snapshot(store) == clean[0]
    assert tallies(store) == clean[1]


def test_chain_failure_during_reorg_leaves_rows_mined(seeded):
    store, chain = seeded
    sync(chain, store, now=NOW)
    before = snapshot(store)

    class Dying(MockChain):
        def tip_height(self) -> int:
            return DEMO_TIP - 8  # looks like a reorg (rows above it exist)

        def list_transactions(self, since_height=None):
            raise Boom("node went away mid-sync")

    with pytest.raises(Boom):
        sync(Dying(), store, now="2026-12-19T13:00:00+00:00")
    assert snapshot(store) == before  # nothing was un-mined on the strength of a failed read


def test_crash_while_a_campaign_row_is_bad(seeded, clean):
    store, chain = seeded
    good = chain.list_transactions()
    bad = replace(good[0], txid="f" * 64, direction="sideways")  # rejected by the store

    class Poisoned(MockChain):
        def list_transactions(self, since_height=None):
            return [*good[:5], bad, *good[5:]]

    with pytest.raises(ValueError):
        sync(Poisoned(), store, now=NOW)
    assert store.list_ledger() == [] and store.get_cursor() is None
    sync(chain, store, now=NOW)
    assert snapshot(store) == clean[0]


def test_nested_transaction_rolls_back_as_one(store):
    with pytest.raises(Boom):
        with store.transaction():
            store.set_meta("a", "1")
            with store.transaction():
                store.set_meta("b", "2")
            raise Boom()
    assert store.get_meta("a") is None and store.get_meta("b") is None
    with store.transaction():
        store.set_meta("a", "1")
    assert store.get_meta("a") == "1"
