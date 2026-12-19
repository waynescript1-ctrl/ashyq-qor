"""Auto-reload of Overpay credits (core/autoreload.py, tools/autoreload.py) against a FAKE Overpay endpoint on
127.0.0.1: below threshold -> order; enough credits -> nothing; not enough earnings -> wait; order expiry ->
new order; idempotent; dry run writes nothing; mainnet refuses any automatic signer. No real Overpay order is
created and nothing is spent: the signer here is a stub that returns a made-up txid."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core import autoreload as ar
from core.zip321 import parse_uri
from tools.autoreload import FAKE_LABEL, FakeOverpay

ADDR = "utest1md9mv7nmlyfkg8qxj234gpqjgg563d2quanma76wv9hy5mjuk5x0lx2e2un39ce7pul3xlwd5n49rzm5dv3z0efmj9k8pcga2u3u5ncr"
TADDR = "tm9iNYCVAhLLa4rJtfqqHauR5xL1REdpiDs"
ZEC = 100_000_000
T0 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
RATE = 40.0  # $5 = 0.125 ZEC at 40 USD/ZEC


def book(zat: int) -> dict:
    return {"network": "test", "payments": {f"{1:064x}": {"amount_zat": zat, "seen_at": "2026-12-20T10:00:00+00:00"}},
            "reports": {}, "waiting": {}}


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class StubSigner:
    automatic = True
    name = "stub signer (test, sends nothing)"

    def __init__(self):
        self.paid: list[dict] = []

    def pay(self, order, network):
        self.paid.append(order)
        return f"{len(self.paid):064x}"


@pytest.fixture
def fake():
    clock = Clock()
    f = FakeOverpay(ADDR, usd_per_zec=RATE, balance_cents=150.0, ttl_seconds=900, clock=clock).start()
    f.clock_obj = clock
    yield f
    f.stop()


def tick(f, b, led, *, signer=None, dry=False, now=None, rate=RATE, policy=None, network="test"):
    return ar.tick(b, led, f.client(), network=network, policy=policy or ar.Policy(), now=now or f.clock_obj.now,
                   usd_per_zec=rate, signer=signer, dry_run=dry)


def test_below_threshold_creates_order_with_exact_zip321(fake):
    led = ar.empty_ledger()
    t = tick(fake, book(1 * ZEC), led)
    assert t.action == "existing" or t.action == "ordered"
    o = t.order
    assert o["order_id"] == "fake-0001" and o["amount_zat"] == 12_500_000 and o["address"] == ADDR
    [pay] = parse_uri(o["uri"])
    assert pay.address == ADDR and pay.amount_zat == 12_500_000 and pay.memo.decode() == "AQ1 RELOAD fake-0001"
    assert "below 200" in o["why"] and ar.history(led)[0].split()[1] == "order_created"
    assert fake.posts == 1


def test_enough_credits_nothing(fake):
    fake.balance = 900.0
    led = ar.empty_ledger()
    t = tick(fake, book(1 * ZEC), led)
    assert t.action == "none" and "not below" in t.reasons[0] and led["rows"] == [] and fake.posts == 0


def test_not_enough_earnings_waits(fake):
    led = ar.empty_ledger()
    t = tick(fake, book(100_000), led)  # 0.001 ZEC earned, a $5 load needs 0.125
    assert t.action == "wait" and "waiting for more earnings" in t.reasons[0]
    assert led["rows"] == [] and fake.posts == 0


def test_no_price_waits(fake):
    t = tick(fake, book(1 * ZEC), ar.empty_ledger(), rate=None)
    assert t.action == "wait" and "no ZEC price" in t.reasons[0] and fake.posts == 0


def test_idempotent_open_order_returned_again(fake):
    led, b = ar.empty_ledger(), book(1 * ZEC)
    first = tick(fake, b, led)
    rows = len(led["rows"])
    again = tick(fake, b, led)
    assert again.action == "existing" and again.order["order_id"] == first.order["order_id"]
    assert len(led["rows"]) == rows and fake.posts == 1 and again.written == []


def test_same_idempotency_key_after_a_lost_ledger(fake):
    b = book(1 * ZEC)
    a1 = tick(fake, b, ar.empty_ledger())
    a2 = tick(fake, b, ar.empty_ledger())  # crash before the ledger was saved: the same key, the same order
    assert a1.order["order_id"] == a2.order["order_id"] and len(fake.orders) == 1 and fake.posts == 2


def test_expired_order_replaced_by_a_new_one(fake):
    led, b = ar.empty_ledger(), book(1 * ZEC)
    tick(fake, b, led)
    fake.clock_obj.now = T0 + timedelta(minutes=20)
    t = tick(fake, b, led, now=fake.clock_obj.now)
    assert t.order["order_id"] == "fake-0002"
    kinds = [r["kind"] for r in led["rows"]]
    assert kinds == ["order_created", "order_expired", "order_created"]
    assert "before it was paid" in led["rows"][1]["why"]
    assert ar.committed_zat(led) == 12_500_000  # the expired order's ZEC is free again


def test_automatic_signer_pays_then_waits_for_credit_then_stops(fake):
    led, b, s = ar.empty_ledger(), book(1 * ZEC), StubSigner()
    t = tick(fake, b, led, signer=s)
    assert t.action == "paid" and len(s.paid) == 1
    assert [r["kind"] for r in led["rows"]] == ["order_created", "order_paid"]
    t2 = tick(fake, b, led, signer=s)
    assert t2.action == "wait" and "waiting for Overpay to credit" in t2.reasons[0] and len(s.paid) == 1
    fake.credit("fake-0001")  # 150 + 500
    t3 = tick(fake, b, led, signer=s)
    assert t3.action == "none" and "order_credited" in t3.written and fake.posts == 1


def test_never_more_than_earned_across_reloads(fake):
    led, b, s = ar.empty_ledger(), book(20_000_000), StubSigner()  # 0.2 ZEC: one $5 load (0.125), not two
    tick(fake, b, led, signer=s)
    fake.credit("fake-0001")
    assert "order_credited" in tick(fake, b, led, signer=s).written
    fake.balance = 100.0  # spent down again
    t = tick(fake, b, led, signer=s)
    assert t.action == "wait" and "waiting for more earnings" in t.reasons[-1] and len(s.paid) == 1


def test_order_asking_more_than_earned_is_left_unpaid(fake):
    led, s = ar.empty_ledger(), StubSigner()
    fake.rate = 10.0  # Overpay's own rate: $5 = 0.5 ZEC, our price said 0.125
    t = tick(fake, book(20_000_000), led, signer=s)
    assert t.action == "refused" and "only 0.2 earned" in t.reasons[0] and s.paid == []
    assert [r["kind"] for r in led["rows"]] == ["order_created", "order_refused", "order_expired"]


def test_dry_run_writes_nothing_and_posts_nothing(fake):
    led = ar.empty_ledger()
    t = tick(fake, book(1 * ZEC), led, dry=True, signer=StubSigner())
    assert t.action == "would_order" and "dry run" in t.reasons[0]
    assert led["rows"] == [] and fake.posts == 0 and t.order["amount_zat"] == 12_500_000


def test_mainnet_refuses_an_automatic_signer(fake):
    with pytest.raises(ar.AutoReloadError, match="receive-only"):
        tick(fake, {"network": "main", "payments": {}, "reports": {}}, ar.empty_ledger(), signer=StubSigner(),
             network="main")
    with pytest.raises(ar.AutoReloadError, match="receive-only"):
        ar.ZecdSigner(object(), "http://127.0.0.1:18242/", "main")


def test_signer_never_the_mainnet_watch_port_nor_remote():
    with pytest.raises(ar.AutoReloadError, match="18282"):
        ar.ZecdSigner(object(), "http://127.0.0.1:18282/", "test")
    with pytest.raises(ar.AutoReloadError, match="this machine"):
        ar.ZecdSigner(object(), "http://10.0.0.5:18242/", "test")


def test_order_of_another_network_refused():
    with pytest.raises(ar.AutoReloadError, match="mainnet"):
        ar.parse_order({"data": {"order_id": "x", "address": "t1Hsc1LR8yKnbbe3twRp88p6vFfC5t7DLbs", "amount_zec": "0.1",
                                 "expires_at": "2026-12-20T13:00:00Z"}}, "test")


def test_transparent_order_address_gets_no_memo():
    uri, _ = ar.order_uri(TADDR, 12_500_000, None, "test")
    [p] = parse_uri(uri)
    assert p.memo is None and p.amount_zat == 12_500_000


def test_fake_is_labelled_and_needs_the_key(fake):
    import json
    import urllib.error
    import urllib.request

    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(fake.base + ar.BALANCE_PATH)
    assert e.value.code == 401 and json.loads(e.value.read())["fake"] == FAKE_LABEL
    assert "not overpay.com" in FAKE_LABEL and fake.client().balance_cents() == 150.0


def test_key_is_read_from_infra_secrets_only(tmp_path):
    (tmp_path / "infra" / "secrets").mkdir(parents=True)
    (tmp_path / "infra" / "secrets" / "op.key").write_text("k-123\n", encoding="utf-8")
    assert ar.read_key("op.key", tmp_path) == "k-123"
    assert ar.read_key("missing.key", tmp_path) == ""
    with pytest.raises(ar.AutoReloadError):
        ar.read_key("../op.key", tmp_path)
    assert "k-123" not in repr(ar.HttpCredits("http://127.0.0.1:1", "k-123"))


def test_cli_dry_run_offline_writes_no_ledger(tmp_path, capsys):
    import json

    from tools.autoreload import main

    bk = tmp_path / "book.json"
    bk.write_text(json.dumps(book(1 * ZEC)), encoding="utf-8")
    led = tmp_path / "auto.json"
    rc = main(["--book", str(bk), "--ledger", str(led), "--treasury-ledger", str(tmp_path / "t.json"),
               "--balance-cents", "120", "--usd-per-zec", "40"])
    out = capsys.readouterr().out
    assert rc == 0 and "decision: would_order" in out and "POST /api/v1/merchant_credits/load/zcash" in out
    assert not led.exists()
    assert main(["--book", str(bk), "--ledger", str(led), "--history"]) == 0
    assert "no reloads yet" in capsys.readouterr().out
