from dataclasses import replace

import pytest

from core.chain_mock import DEMO_CAMPAIGNS, MockChain, seed_demo
from core.memo import parse_memo
from core.models import MAX_MONEY_ZAT
from core.requests import MIN_DONATION_ZAT, RequestError, check_amount, create_payment_request
from core.sync import sync
from core.zip321 import parse_uri
from tests.unit.conftest import SAPLING_TEST, T_TEST

CAMP = DEMO_CAMPAIGNS[0]


def test_request_uri_memo_and_parse_back():
    r = create_payment_request(CAMP, 50_000_000, text="Қайырлы күн!", lang="ru")
    [p] = parse_uri(r.uri)
    assert p.address == CAMP.address and p.amount_zat == 50_000_000
    assert p.memo_text == r.memo
    assert p.label == CAMP.title_ru
    pm = parse_memo(r.memo)
    assert (pm.kind, pm.campaign_slug, pm.donor_code, pm.text) == ("donation", CAMP.slug, r.donor_code, "Қайырлы күн!")
    assert r.qr_png_path is None
    assert r.to_dict()["donor_code"] == r.donor_code


def test_request_code_is_derived_from_vote_key():
    from core import votekey

    r = create_payment_request(CAMP, 50_000_000)
    assert votekey.donor_code_for_seed(r.vote_key) == r.donor_code
    r2 = create_payment_request(CAMP, 50_000_000, donor_code=r.donor_code)
    assert r2.vote_key is None and r2.donor_code == r.donor_code


def test_request_rejects_reused_code(store):
    seed_demo(store)
    r = create_payment_request(CAMP, 50_000_000, store=store)
    with pytest.raises(RequestError, match="already used"):
        create_payment_request(CAMP, 50_000_000, store=store, donor_code=r.donor_code)


def test_request_without_amount():
    r = create_payment_request(CAMP, None)
    assert "amount=" not in r.uri
    assert parse_uri(r.uri)[0].amount_zat is None


def test_request_with_qr_and_store(tmp_path, store):
    seed_demo(store)
    r = create_payment_request(CAMP, MIN_DONATION_ZAT, qr_dir=tmp_path, store=store)
    assert r.qr_png_path.endswith(f"{r.donor_code}.png")
    assert (tmp_path / f"{r.donor_code}.png").read_bytes().startswith(b"\x89PNG")
    from dataclasses import replace as _r
    assert r.vote_key and len(r.vote_key) == 16  # returned once to the donor...
    assert store.get_request(r.donor_code.lower()) == _r(r, vote_key=None)  # ...never stored
    assert store.get_request("bad") is None
    assert store.donor_code_exists(r.donor_code)


def test_long_text_is_truncated_to_fit_memo():
    r = create_payment_request(CAMP, 100_000, text="ә" * 400)
    assert len(r.memo.encode("utf-8")) <= 512


@pytest.mark.parametrize("amount", [0, MIN_DONATION_ZAT - 1, -5, MAX_MONEY_ZAT + 1, 1.5, True, "100"])
def test_bad_amounts(amount):
    with pytest.raises(RequestError):
        create_payment_request(CAMP, amount)


def test_custom_bounds():
    check_amount(5, min_zat=1, max_zat=10)
    with pytest.raises(RequestError, match="maximum"):
        check_amount(11, min_zat=1, max_zat=10)


def test_transparent_campaign_address_rejected():
    with pytest.raises(RequestError, match="cannot receive memos"):
        create_payment_request(replace(CAMP, address=T_TEST), 100_000)


def test_sapling_campaign_ok_and_fixed_code():
    r = create_payment_request(replace(CAMP, address=SAPLING_TEST), 100_000, donor_code="7kq2m9xd")
    assert r.donor_code == "7KQ2M9XD"
    with pytest.raises(RequestError):
        create_payment_request(CAMP, 100_000, donor_code="bad")


def test_end_to_end_request_pay_sync_lookup(store):
    chain = MockChain()
    seed_demo(store, chain)
    sync(chain, store)
    r = create_payment_request(store.get_campaign("auyl-mektep"), 25_000_000, text="Рақмет", store=store)
    [p] = parse_uri(r.uri)
    # the donor's wallet pays exactly what the URI says
    chain.add_tx("in", p.amount_zat, p.memo_text)
    chain.mine()
    sync(chain, store)
    [found] = store.lookup_donor(r.donor_code)
    assert found.amount_zat == 25_000_000 and found.campaign_slug == "auyl-mektep" and found.confirmations == 1
    assert found.note == "Рақмет"


def test_old_unpaid_requests_are_purged_paid_and_recent_ones_stay(seeded):
    from datetime import datetime, timedelta, timezone

    from core.requests import REQUEST_RETENTION_DAYS, purge_old_unpaid_requests

    store, chain = seeded
    sync(chain, store)
    now = datetime(2027, 6, 1, tzinfo=timezone.utc)
    old = (now - timedelta(days=REQUEST_RETENTION_DAYS + 1)).replace(microsecond=0).isoformat()
    recent = (now - timedelta(days=REQUEST_RETENTION_DAYS - 1)).replace(microsecond=0).isoformat()
    paid_code = next(tx.donor_code for tx in store.list_ledger(None, "in") if tx.donor_code)

    old_unpaid = create_payment_request(CAMP, 50_000_000)
    old_paid = replace(create_payment_request(CAMP, 50_000_000), donor_code=paid_code)
    recent_unpaid = create_payment_request(CAMP, 50_000_000)
    store.save_request(old_unpaid, created_at=old)
    store.save_request(old_paid, created_at=old)
    store.save_request(recent_unpaid, created_at=recent)

    assert purge_old_unpaid_requests(store, now=now) == 1
    assert store.get_request(old_unpaid.donor_code) is None
    # a paid code keeps its request: /lookup still compares the amount asked with the amount received
    assert store.get_request(paid_code) is not None
    assert store.get_request(recent_unpaid.donor_code) is not None
    # the paid code is still "used" (the ledger alone says so); nothing else was touched
    assert store.donor_code_exists(paid_code)
    assert purge_old_unpaid_requests(store, now=now) == 0
