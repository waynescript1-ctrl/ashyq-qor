"""Orchard and Ironwood are both the fund's incoming shielded value; unknown pool names are flagged, not dropped."""

import csv
import io
import json

import pytest

from core import audit as A
from core.chain_mock import DEMO_CAMPAIGNS, MockChain
from core.chain_zecd import entries_to_ledger
from core.models import POOL_NOTE, join_pools, pool_is_unknown
from core.store import Store
from core.sync import sync

from tests.test_chain_zecd import FUND, entry

SLUGS = [c.slug for c in DEMO_CAMPAIGNS]


@pytest.mark.parametrize("pool", ["orchard", "ironwood"])
def test_zecd_incoming_in_either_pool_is_a_donation(pool):
    [tx] = entries_to_ledger([entry("a" * 64, "receive", 5_000_000, pool=pool)])
    assert (tx.direction, tx.amount_zat, tx.pool, tx.pool_warning) == ("in", 5_000_000, pool, False)


def test_zecd_unknown_pool_is_kept_with_a_warning():
    [tx] = entries_to_ledger([entry("b" * 64, "receive", 7, pool="quantumwood")])
    assert tx.amount_zat == 7 and tx.pool == "quantumwood" and tx.pool_warning


def test_zecd_one_tx_paying_two_pools_is_one_row_with_both_names():
    [tx] = entries_to_ledger([entry("c" * 64, "receive", 3, outindex=0, pool="orchard"),
                              entry("c" * 64, "receive", 4, outindex=1, pool="ironwood")])
    assert (tx.amount_zat, tx.pool, tx.pool_warning) == (7, "ironwood+orchard", False)


def test_pool_helpers():
    assert join_pools(["Ironwood", None, "", "orchard"]) == "ironwood+orchard"
    assert not pool_is_unknown("") and not pool_is_unknown("orchard+ironwood")
    assert pool_is_unknown("sapling") and pool_is_unknown("orchard+sapling")


def test_mock_chain_emits_both_pool_names_and_unknown_ones():
    c = MockChain()
    ids = {p: c.add_donation(SLUGS[0], "7KQ2M9XD", 100, mined=True, pool=p) for p in ("orchard", "ironwood", "weird")}
    by = {t.txid: t for t in c.list_transactions()}
    assert {p: by[i].pool for p, i in ids.items()} == {"orchard": "orchard", "ironwood": "ironwood", "weird": "weird"}


def test_pool_survives_the_store_and_sync():
    c = MockChain(fixtures=False)
    t1 = c.add_donation("any", "7KQ2M9XD", 100, mined=True, pool="ironwood")
    s = Store(":memory:")
    sync(c, s)
    assert s.get_tx(t1).pool == "ironwood"


def test_audit_counts_every_pool_never_fails_and_reports_them():
    c = MockChain()
    base = A.audit(c.list_transactions(), SLUGS, c.proposals, c.tip_height())
    for p in ("orchard", "ironwood", "weird"):
        c.add_donation(SLUGS[0], "7KQ2M9XD", 1000, mined=True, pool=p)
    a = A.audit(c.list_transactions(), SLUGS, c.proposals, c.tip_height())
    assert a.ok, [x for x in a.checks if not x[1]]
    assert a.fund.raised_zat == base.fund.raised_zat + 3000  # no pool is dropped
    line = next(d for n, ok, d in a.checks if n.startswith("incoming pools"))
    assert "WARNING" in line and "weird" in line
    doc = A.report_doc(a)
    assert doc["pools"]["unknown"] == ["weird"] and doc["pools"]["in_zat"]["ironwood"] == 1000
    assert set(doc["pool_note"]) == {"kk", "ru", "en"} and doc["pool_note"] == POOL_NOTE
    rows = list(csv.reader(io.StringIO(A.report_csv(a).decode())))
    assert rows[0][-1] == "pool" and {r[-1] for r in rows[1:]} >= {"orchard", "ironwood", "weird"}


def test_export_keeps_the_pool_when_set():
    c = MockChain()
    c.add_donation(SLUGS[0], "7KQ2M9XD", 1000, mined=True, pool="ironwood")
    doc = A.export_doc(c.list_transactions(), c.tip_height(), SLUGS, c.proposals, "testnet")
    assert any(r.get("pool") == "ironwood" for r in doc["rows"])
    back = json.loads(json.dumps(doc))
    assert any(t.pool == "ironwood" for t in A.ExportChain(back).list_transactions())
