"""What arrived on chain vs what the payment request asked for."""

import pytest

from core.chain_mock import BASE_HEIGHT, DEMO_CAMPAIGNS
from core.reconcile import reconcile
from core.requests import create_payment_request
from core.sync import sync

ZEC = 100_000_000
SHELTER, SCHOOL = DEMO_CAMPAIGNS[0], DEMO_CAMPAIGNS[1]


@pytest.fixture
def env(seeded):
    store, chain = seeded
    sync(chain, store)
    return store, chain


def _rec(store, code):
    return reconcile(code, store.get_request(code), store.lookup_donor(code))


def _request(store, amount=ZEC, camp=SHELTER):
    return create_payment_request(camp, amount, store=store)


def test_unpaid_then_pending_then_paid_uses_chain_amount(env):
    store, chain = env
    r = _request(store)
    assert _rec(store, r.donor_code).status == "unpaid"
    chain.add_donation(SHELTER.slug, r.donor_code, ZEC)
    sync(chain, store)
    rec = _rec(store, r.donor_code)
    assert (rec.status, rec.pending_zat, rec.received_zat) == ("pending", ZEC, 0)
    chain.mine()
    sync(chain, store)
    rec = _rec(store, r.donor_code)
    assert (rec.status, rec.received_zat, rec.delta_zat, rec.payments) == ("paid", ZEC, 0, 1)


@pytest.mark.parametrize("paid,status,delta", [(ZEC // 2, "underpaid", -ZEC // 2), (3 * ZEC, "overpaid", 2 * ZEC)])
def test_under_and_overpayment(env, paid, status, delta):
    """The donor edited the amount in the wallet: the ledger and totals use what actually arrived."""
    store, chain = env
    t0 = store.totals(SHELTER.slug)
    before = t0["raised_zat"] + t0["pending_in_zat"]  # mining also confirms what is in the mempool
    r = _request(store)
    chain.add_donation(SHELTER.slug, r.donor_code, paid, mined=True)
    chain.mine()
    sync(chain, store)
    rec = _rec(store, r.donor_code)
    assert (rec.status, rec.received_zat, rec.delta_zat) == (status, paid, delta)
    assert store.totals(SHELTER.slug)["raised_zat"] == before + paid


def test_repeated_code_sums_payments(env):
    store, chain = env
    r = _request(store, ZEC)
    chain.add_donation(SHELTER.slug, r.donor_code, ZEC // 4, mined=True)
    chain.add_donation(SHELTER.slug, r.donor_code, 3 * ZEC // 4, mined=True)
    chain.mine()
    sync(chain, store)
    rec = _rec(store, r.donor_code)
    assert (rec.status, rec.payments, rec.received_zat) == ("paid", 2, ZEC)


def test_code_used_for_another_campaign(env):
    store, chain = env
    r = _request(store, ZEC, SHELTER)
    chain.add_donation(SCHOOL.slug, r.donor_code, ZEC, mined=True)  # donor hand-edited the memo
    chain.mine()
    sync(chain, store)
    rec = _rec(store, r.donor_code)
    assert (rec.status, rec.other_campaign_zat) == ("unpaid", ZEC)
    assert store.lookup_donor(r.donor_code)[0].campaign_slug == SCHOOL.slug  # money follows the memo


def test_no_amount_request_and_unrequested_code(env):
    store, chain = env
    r = _request(store, None)
    chain.add_donation(SHELTER.slug, r.donor_code, 7_654_321, mined=True)
    chain.mine()
    sync(chain, store)
    assert _rec(store, r.donor_code).status == "received"
    # a code from the fixture that this server never issued
    rec = _rec(store, "7KQ2M9XD")
    assert (rec.status, rec.received_zat, rec.requested_zat) == ("unrequested", 50_000_000, None)


def test_empty_and_foreign_memos_are_kept_for_the_fund(env):
    store, chain = env
    t0 = store.totals()
    fund_before = t0["raised_zat"] + t0["pending_in_zat"]
    chain.add_tx("in", 12_345, "", mined=True)
    chain.add_tx("in", 54_321, "hello from a wallet that ignores memos", mined=True)
    chain.mine()
    sync(chain, store)
    un = store.list_ledger(unassigned=True, direction="in")
    notes = {t.amount_zat: (t.note, t.kind) for t in un}
    assert notes[12_345] == ("no memo", "other")
    assert notes[54_321] == ("memo not in AQ1 format", "other")
    assert store.totals()["raised_zat"] == fund_before + 12_345 + 54_321


def test_height_rollback_unconfirms_then_reconfirms(env):
    store, chain = env
    r = _request(store)
    chain.add_donation(SHELTER.slug, r.donor_code, ZEC, mined=True)
    tip = chain.mine(2)
    sync(chain, store)
    assert _rec(store, r.donor_code).status == "paid"
    chain.rewind(tip - 3)
    sync(chain, store)
    rec = _rec(store, r.donor_code)
    assert (rec.status, rec.pending_zat) == ("pending", ZEC)
    chain.mine()
    sync(chain, store)
    assert _rec(store, r.donor_code).status == "paid"


def test_fixture_rollback_keeps_rows(env):
    store, chain = env
    n = len(store.list_ledger())
    chain.rewind(BASE_HEIGHT + 5)
    sync(chain, store)
    assert len(store.list_ledger()) == n
    assert store.totals()["raised_zat"] == 0
