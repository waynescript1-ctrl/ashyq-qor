from dataclasses import replace

import pytest

from core.chain import ChainAdapter
from core.chain_mock import BASE_HEIGHT, DEMO_CAMPAIGNS, DEMO_TIP, MockChain, demo_txid, seed_demo
from core.models import LedgerTx
from core.store import Store
from core.sync import classify_tx, sync

ZEC = 100_000_000
N_FIXTURE = 37  # rows in the MockChain demo fixture (3 of them proposal anchors)


def test_mock_is_a_chain_adapter(chain):
    assert isinstance(chain, ChainAdapter)


def test_mock_is_deterministic():
    a, b = MockChain(), MockChain()
    assert a.list_transactions() == b.list_transactions()
    assert [c.address for c in a.campaigns] == [c.address for c in DEMO_CAMPAIGNS]


def test_fixture_has_three_languages_and_edge_cases(chain):
    for c in chain.campaigns:
        assert c.title_kk and c.title_ru and c.title_en
    txs = chain.list_transactions()
    assert any(t.block_height is None for t in txs)  # unconfirmed
    assert sum(t.direction == "out" for t in txs) >= 3
    assert any("??BAD" in t.memo_raw for t in txs)


def test_first_sync_totals(seeded):
    store, chain = seeded
    r = sync(chain, store, now="2026-12-19T12:00:00+00:00")
    assert (r.inserted, r.updated, r.unchanged, r.reorg) == (N_FIXTURE, 0, 0, False)
    assert r.since_height is None
    assert store.last_sync() == "2026-12-19T12:00:00+00:00"
    assert store.get_cursor() == DEMO_TIP == store.get_tip()

    t = store.totals("baspana-almaty")
    # 0.5 + 1.25 + 0.12345678 + 0.2 (malformed code but campaign known)
    # + voters 0.6 + 0.35 + 1 + 0.15, + 13 confirmed votes of 0.0001 each
    assert t["raised_zat"] == 207_345_678 + 210_000_000 + 13 * 10_000
    assert t["votes_zat"] == 13 * 10_000
    assert t["spent_zat"] == int(0.9 * ZEC) + 3 * 10_000  # + the fees of the three proposal anchors
    assert t["balance_zat"] == t["raised_zat"] - t["spent_zat"]
    assert t["donations"] == 8
    assert t["pending_in_zat"] == 10_000  # a vote still in the mempool

    t = store.totals("auyl-mektep")
    assert t["raised_zat"] == int(1.3 * ZEC)
    assert t["pending_in_zat"] == int(0.8 * ZEC)

    fund = store.totals()
    camp_sum = sum(store.totals(c.slug)["raised_zat"] for c in chain.campaigns)
    unassigned = sum(t.amount_zat for t in store.list_ledger(unassigned=True, direction="in"))
    assert fund["raised_zat"] == camp_sum + unassigned


def test_unknown_campaign_and_foreign_memos(seeded):
    store, chain = seeded
    sync(chain, store)
    un = {t.txid: t for t in store.list_ledger(unassigned=True)}
    notes = sorted(t.note for t in un.values())
    assert any(n.startswith("unknown campaign 'zhol-zhondeu'") for n in notes)
    assert "memo not in AQ1 format" in notes
    bad = store.get_tx(demo_txid(11))
    assert bad.campaign_slug == "baspana-almaty" and bad.donor_code is None
    assert "invalid donor code" in bad.note


def test_spend_receipts_are_notes(seeded):
    store, chain = seeded
    sync(chain, store)
    outs = [t for t in store.list_ledger("baspana-almaty", "out") if t.kind != "anchor"]
    assert len(outs) == 1 and outs[0].note.startswith("Чек №4471")
    assert outs[0].donor_code is None


def test_resync_is_idempotent_and_duplicate_tx(seeded):
    store, chain = seeded
    sync(chain, store)
    before = store.totals()
    r = sync(chain, store)
    assert r.inserted == 0 and r.updated == 0
    assert r.since_height == DEMO_TIP - 10
    assert store.totals() == before
    # adapter returns the same tx twice in one batch
    dup = chain.list_transactions()[0]
    store.upsert_many([dup, dup])
    assert len(store.list_ledger()) == N_FIXTURE


def test_lookup_by_donor_code(seeded):
    store, chain = seeded
    sync(chain, store)
    [t] = store.lookup_donor("7kq2-m9xd")
    assert t.amount_zat == 50_000_000 and t.campaign_slug == "baspana-almaty"
    assert t.note == "Мысықтарға сәлем!"
    assert store.find_by_donor_code("ZZZZZZZZ") is None
    assert store.lookup_donor("not a code") == []


def test_mempool_tx_confirms_after_mining(seeded):
    store, chain = seeded
    sync(chain, store)
    pending = store.lookup_donor("N7A3E1WD")[0]
    assert pending.block_height is None and pending.confirmations == 0
    chain.mine(3)
    r = sync(chain, store)
    assert r.updated >= 1
    t = store.lookup_donor("N7A3E1WD")[0]
    assert t.block_height == DEMO_TIP + 1 and t.confirmations == 3
    assert store.totals("auyl-mektep")["pending_in_zat"] == 0
    # old rows get their confirmations refreshed too
    first = store.get_tx(demo_txid(0))
    assert first.confirmations == DEMO_TIP + 3 - (BASE_HEIGHT + 10) + 1


def test_new_donation_and_spend_flow(seeded):
    store, chain = seeded
    sync(chain, store)
    chain.add_donation("baspana-almaty", "ABCD1234", 2 * ZEC, "Kazakh: Рақмет")
    chain.add_spend("baspana-almaty", ZEC, "Вет-клиника, чек 77")
    before = store.totals("baspana-almaty")
    r = sync(chain, store)
    assert r.inserted == 2
    assert store.totals("baspana-almaty")["pending_in_zat"] == before["pending_in_zat"] + 2 * ZEC
    chain.mine()
    sync(chain, store)
    t = store.totals("baspana-almaty")
    assert t["raised_zat"] == before["raised_zat"] + before["pending_in_zat"] + 2 * ZEC
    assert t["spent_zat"] == before["spent_zat"] + ZEC


def test_reorg_height_decrease(seeded):
    store, chain = seeded
    sync(chain, store)
    before = store.totals("balalar-aurukhana")
    chain.rewind(BASE_HEIGHT + 100)  # spend at +110 goes back to mempool
    r = sync(chain, store)
    assert r.reorg and r.rolled_back >= 1
    assert r.since_height == BASE_HEIGHT + 90
    after = store.totals("balalar-aurukhana")
    assert after["spent_zat"] == before["spent_zat"] - int(1.5 * ZEC)
    assert after["pending_out_zat"] == int(1.5 * ZEC)
    chain.mine(2)
    sync(chain, store)
    assert store.totals("balalar-aurukhana")["spent_zat"] == before["spent_zat"]


def test_adapter_height_above_tip_is_treated_as_unmined(store):
    class Weird:
        def tip_height(self):
            return 100

        def list_transactions(self, since_height=None):
            return [LedgerTx("t1", None, "in", 5, "", None, "", 150, 1, "2026-01-01T00:00:00+00:00")]

    sync(Weird(), store)
    t = store.get_tx("t1")
    assert t.block_height is None and t.confirmations == 0


def test_prune_dropped_mempool_tx(seeded):
    store, chain = seeded
    sync(chain, store)
    pending = store.lookup_donor("N7A3E1WD")[0]
    chain.drop(pending.txid)
    r = sync(chain, store, prune_unmined=True)
    assert r.dropped == 1
    assert store.lookup_donor("N7A3E1WD") == []


def test_classify_direction_mismatch():
    base = LedgerTx("x", None, "out", 1, "AQ1|a|7KQ2M9XD|hi", None, "", 1, 1, "t")
    t = classify_tx(base, {"a"})
    assert t.campaign_slug == "a" and t.donor_code is None and "does not match" in t.note
    t = classify_tx(replace(base, direction="in", memo_raw="AQ1|a|OUT|r"), {"a"})
    assert t.campaign_slug == "a" and "does not match" in t.note
    t = classify_tx(replace(base, direction="in", memo_raw="", campaign_slug="a", note="adapter"), {"a"})
    assert (t.campaign_slug, t.note) == ("a", "adapter")


def test_store_campaign_crud_and_meta(tmp_path):
    with Store(tmp_path / "d" / "a.sqlite") as s:
        seed_demo(s)
        seed_demo(s)
        assert [c.slug for c in s.list_campaigns()] == [c.slug for c in DEMO_CAMPAIGNS]
        c = replace(DEMO_CAMPAIGNS[0], goal_zat=7)
        s.upsert_campaign(c)
        assert s.get_campaign(c.slug).goal_zat == 7
        assert s.get_campaign("nope") is None
        assert s.get_cursor() is None and s.get_tip() is None and s.last_sync() is None
        s.set_cursor(5)
        assert s.get_cursor() == 5
        s.set_cursor(None)
        assert s.get_cursor() is None
    # persisted on disk
    with Store(tmp_path / "d" / "a.sqlite") as s:
        assert len(s.list_campaigns()) == 3


def test_upsert_validation_and_rollback(store):
    good = LedgerTx("a", None, "in", 1, "", None, "", None, 0, "t")
    with pytest.raises(ValueError, match="direction"):
        store.upsert_tx(replace(good, direction="sideways"))
    with pytest.raises(ValueError, match="negative"):
        store.upsert_tx(replace(good, amount_zat=-1))
    with pytest.raises(ValueError):
        store.upsert_many([good, replace(good, txid="b", amount_zat=-5)])
    assert store.get_tx("a") is None  # whole batch rolled back


def test_in_and_out_same_txid_are_separate_rows(store):
    tx = LedgerTx("same", None, "in", 1, "", None, "", 1, 1, "t")
    assert store.upsert_tx(tx) == "inserted"
    assert store.upsert_tx(replace(tx, direction="out")) == "inserted"
    assert store.upsert_tx(tx) == "unchanged"
    assert store.upsert_tx(replace(tx, amount_zat=2)) == "updated"
    assert store.get_tx("same", "in").amount_zat == 2


def test_reorg_at_the_same_height_drops_a_vanished_donation(seeded):
    """A shallow reorg replaces the last block with one that lacks a donation, and the new chain
    ends higher than before: the tip never drops, yet the donation is gone from the chain. It must
    stop counting as raised (it may come back later if a new block carries it)."""
    store, chain = seeded
    sync(chain, store)
    gift = chain.add_donation("baspana-almaty", "ABCD1234", 2 * ZEC, "hi")
    mined_at = chain.mine()
    sync(chain, store)
    before = store.totals("baspana-almaty")
    chain.rewind(mined_at - 1)
    chain.drop(gift)         # the replacing block does not carry it
    chain.mine(3)            # and the new chain is longer than the old one
    r = sync(chain, store)
    assert not r.reorg       # the tip moved up, so the old "tip dropped" check alone cannot see it
    assert store.totals("baspana-almaty")["raised_zat"] == before["raised_zat"] - 2 * ZEC
    row = next(x for x in store.list_ledger("baspana-almaty", "in") if x.txid == gift)
    assert row.block_height is None and row.confirmations == 0


def test_plain_resyncs_never_unconfirm_anything(seeded):
    """Without a reorg, syncing again and again (with and without new blocks) rolls nothing back."""
    store, chain = seeded
    sync(chain, store)
    before = {c: store.totals(c)["raised_zat"] for c in store.campaign_slugs()}
    for blocks in (0, 1, 0, 5, 12, 0):
        if blocks:
            chain.mine(blocks)
        assert sync(chain, store).rolled_back == 0
    assert {c: store.totals(c)["raised_zat"] for c in store.campaign_slugs()} == before | {
        c: store.totals(c)["raised_zat"] for c in before}  # unmined rows may confirm, nothing drops
    assert all(store.totals(c)["raised_zat"] >= before[c] for c in before)
