"""Credits from earned ZEC (core/treasury.py, tools/treasury.py): caps, idempotency, never more than earned,
txid replay, offline confirm marked unverified, the ZIP 321 link equal to zip321-kit's. No network."""

from __future__ import annotations

import json

import pytest

from core import treasury as tr
from core.models import LedgerTx
from core.zip321 import parse_uri

# the ZIP 321 spec's own example unified address (mainnet, memo-capable)
ADDR = ("u1pg2aaph7jp8rpf6yhsza25722sg5fcn3vaca6ze27hqjw7jvvhhuxkpcg0ge9xh6drsgdkda8qjq5chpehkcpxf87rnjryjqwymdh"
        "eptpvnljqqrjqzjwkc2ma6hcq666kgwfytxwac8eyex6ndgr6ezte66706e3vaqrd25dzvzkc69kw0jgywtd0cmq52q5lkw6uh7hyvzjse8ksx")
DAY = "2026-12-20"
ZEC = 100_000_000


def book(*amounts_by_day: tuple[str, int], network: str = "main") -> dict:
    pays = {f"{i:064x}": {"amount_zat": z, "seen_at": f"{d}T10:00:00+00:00", "status": "counted"}
            for i, (d, z) in enumerate(amounts_by_day, start=1)}
    reports = {"N1": {"nonce": "N1", "status": "delivered", "delivered_at": f"{DAY}T10:01:00+00:00",
                      "charged_cents": 0.5, "paid_zat": 0, "extra_zat": 0}}
    return {"network": network, "payments": pays, "reports": reports, "waiting": {}}


def run(b, ledger, *, balance=100.0, policy=None, today=DAY, rate=None, address=ADDR, network="main"):
    return tr.decide(b, ledger, network=network, policy=policy or tr.Policy(), balance_cents=balance,
                     balance_source="test", address=address, today=today, usd_per_zec=rate, now=f"{today}T12:00:00+00:00")


def pay(ledger, d, txid, **kw):
    assert tr.record_request(ledger, d)
    return tr.confirm(ledger, txid, now=f"{d.request['day']}T13:00:00+00:00", **kw)


def test_request_written_with_link_and_memo():
    b, led = book((DAY, 2 * ZEC)), tr.empty_ledger("main")
    d = run(b, led)
    assert d.action == "request" and d.request["amount_zat"] == tr.Policy().reload_zat
    assert d.request["memo"] == f"AQ1 RELOAD {d.request['id']}"
    p = parse_uri(d.request["uri"])[0]
    assert (p.address, p.amount_zat, p.memo_text) == (ADDR, d.request["amount_zat"], d.request["memo"])
    assert tr.record_request(led, d) and tr.requests(led)[0]["kind"] == "reload_requested"


def test_above_threshold_and_unknown_balance_ask_nothing():
    b, led = book((DAY, ZEC)), tr.empty_ledger("main")
    assert run(b, led, balance=250).action == "none"
    d = run(b, led, balance=None)
    assert d.action == "none" and "unknown" in d.reasons[0]


def test_idempotent_same_day_same_amount():
    b, led = book((DAY, ZEC)), tr.empty_ledger("main")
    d1 = run(b, led)
    assert tr.record_request(led, d1)
    d2 = run(b, led)
    assert d2.action == "existing" and d2.request["id"] == d1.request["id"]
    assert not tr.record_request(led, d2) and len(tr.requests(led)) == 1
    assert tr.request_id("main", DAY, 5_000_000, ADDR) == d1.request["id"]
    assert tr.request_id("main", "2026-12-21", 5_000_000, ADDR) != d1.request["id"]


def test_never_more_than_earned():
    b, led = book((DAY, 3_000_000)), tr.empty_ledger("main")  # 0.03 earned, policy asks 0.05
    d = run(b, led)
    assert d.request["amount_zat"] == 3_000_000
    pay(led, d, "aa" * 32)
    d2 = run(b, led, today="2026-12-21")
    assert d2.action == "none" and "nothing earned left" in d2.reasons[0]
    assert tr.committed_zat(led) <= tr.earned_zat(b)


def test_more_earnings_later_allow_only_the_new_part():
    led = tr.empty_ledger("main")
    d = run(book((DAY, 3_000_000)), led)
    pay(led, d, "bb" * 32)
    b2 = book((DAY, 3_000_000), ("2026-12-21", 1_000_000))
    d2 = run(b2, led, today="2026-12-21")
    assert d2.action == "request" and d2.request["amount_zat"] == 1_000_000
    assert tr.committed_zat(led) + d2.request["amount_zat"] == tr.earned_zat(b2)


def test_open_request_blocks_a_second_one():
    b, led = book((DAY, 10 * ZEC)), tr.empty_ledger("main")
    tr.record_request(led, run(b, led))
    d = run(b, led, today="2026-12-21")
    assert d.action == "existing" and "not paid yet" in d.reasons[0]


def test_daily_caps_count_and_zec():
    b, led = book((DAY, 10 * ZEC)), tr.empty_ledger("main")
    pay(led, run(b, led), "cc" * 32)
    d = run(b, led)
    assert d.action == "none" and "1 of 1 requests" in d.reasons[0]
    pol = tr.Policy(reload_zat=6_000_000, day_cap_zat=8_000_000, day_cap_count=5)
    led2 = tr.empty_ledger("main")
    d1 = run(b, led2, policy=pol)
    assert d1.request["amount_zat"] == 6_000_000
    pay(led2, d1, "dd" * 32)
    d2 = run(b, led2, policy=pol)
    assert d2.request["amount_zat"] == 2_000_000  # only what is left of the day's ZEC cap
    pay(led2, d2, "ee" * 32)
    assert "daily cap" in run(b, led2, policy=pol).reasons[0]


def test_overpay_minimum_and_testnet_write_nothing():
    led = tr.empty_ledger("main")
    d = run(book((DAY, 100_000)), led, rate=40.0)  # 0.001 ZEC = $0.04
    assert d.action == "none" and "$1 minimum" in d.reasons[0]
    d = run(book((DAY, ZEC), network="test"), tr.empty_ledger("test"), network="test")
    assert d.action == "none" and "buy no Overpay credits" in d.reasons[0] and d.request is None


def test_bad_deposit_address_refused():
    with pytest.raises(tr.TreasuryError):
        run(book((DAY, ZEC)), tr.empty_ledger("main"), address="t1Rv4exT7bqhZqi2j7xz8bUHDMxwosrjADU")


def test_replay_of_a_txid_refused():
    b, led = book((DAY, 10 * ZEC)), tr.empty_ledger("main")
    pol = tr.Policy(day_cap_count=3, day_cap_zat=ZEC)
    pay(led, run(b, led, policy=pol), "ab" * 32)
    tr.record_request(led, run(b, led, policy=pol))
    with pytest.raises(tr.TreasuryError, match="replay"):
        tr.confirm(led, "ab" * 32)
    with pytest.raises(tr.TreasuryError, match="incoming sale"):
        tr.confirm(led, f"{1:064x}", book=b)
    with pytest.raises(tr.TreasuryError, match="64 hex"):
        tr.confirm(led, "nothex")


def test_confirm_without_open_request_refused():
    with pytest.raises(tr.TreasuryError, match="no open"):
        tr.confirm(tr.empty_ledger("main"), "12" * 32)


def test_offline_confirm_is_unverified():
    b, led = book((DAY, ZEC)), tr.empty_ledger("main")
    row = pay(led, run(b, led), "cd" * 32)
    assert row["verified"] is False and "offline" in row["why"]
    assert tr.public_credits(led)["last"]["status"] == "paid_unverified"


class FakeChain:
    def __init__(self, txs):
        self.txs = txs

    def list_transactions(self, since_height=None):
        return self.txs


def tx(txid, *, direction="out", amount=5_010_000, memo="", conf=3):
    return LedgerTx(txid=txid, campaign_slug=None, direction=direction, amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=100 if conf > 0 else None, confirmations=conf,
                    seen_at=f"{DAY}T13:00:00+00:00")


def test_confirm_on_chain_checks_direction_amount_memo_confirmations():
    b = book((DAY, ZEC))
    for bad, why in ((dict(direction="in"), "not a payment out"), (dict(amount=4_000_000), "moved"),
                     (dict(memo="AQ1 RELOAD WRONGWRONG"), "memo"), (dict(conf=0), "confirmations")):
        led = tr.empty_ledger("main")
        d = run(b, led)
        tr.record_request(led, d)
        kw = {"memo": d.request["memo"]} | bad
        with pytest.raises(tr.TreasuryError, match=why):
            tr.confirm(led, "ef" * 32, chain=FakeChain([tx("ef" * 32, **kw)]))
        assert not tr.paid_rows(led)
    led = tr.empty_ledger("main")
    d = run(b, led)
    tr.record_request(led, d)
    row = tr.confirm(led, "ef" * 32, chain=FakeChain([tx("ef" * 32, memo=d.request["memo"])]))
    assert row["verified"] is True and row["height"] == 100
    assert tr.public_credits(led, balance_source="overpay") == {
        "balance_source": "overpay", "requests": 1, "paid": 1,
        "last": {"day": DAY, "amount_zat": 5_000_000, "status": "paid_verified", "txid": "ef" * 32}}


def test_tx_the_wallet_does_not_see_is_unverified():
    b, led = book((DAY, ZEC)), tr.empty_ledger("main")
    tr.record_request(led, run(b, led))
    row = tr.confirm(led, "fa" * 32, chain=FakeChain([]))
    assert row["verified"] is False and "another wallet" in row["why"]


def test_estimated_balance_from_books():
    led = tr.empty_ledger("main")
    assert tr.estimated_balance(led, book())[0] is None
    tr.record_balance(led, 300.0, f"{DAY}T09:00:00+00:00")
    cents, why = tr.estimated_balance(led, book())
    assert cents == 299.5 and "minus" in why


def test_ledger_network_is_claimed():
    led = tr.empty_ledger("test")
    with pytest.raises(tr.TreasuryError):
        tr.claim_ledger(led, "main")


@pytest.mark.parametrize("amount,memo", [(5_000_000, "AQ1 RELOAD X8K7YH0KZR"), (1, "AQ1 RELOAD 0000000000"),
                                         (123_456_789, "AQ1 RELOAD ZZZZZZZZZZ")])
def test_link_equals_zip321_kit(amount, memo):
    theirs = tr.kit_uri(ADDR, amount, memo)
    if theirs is None:
        pytest.skip("zip321-kit is not next to this checkout")
    assert theirs == tr.own_uri(ADDR, amount, memo)
    uri, builder = tr.build_uri(ADDR, amount, memo)
    assert uri == theirs and builder.startswith("zip321-kit")


def test_kit_import_leaves_the_process_unchanged():
    import sys

    tr.kit_uri(ADDR, 1, "x")
    assert not any(k == "zip321" or k.startswith("zip321.") for k in sys.modules)
    assert not any(p.endswith("zip321-kit") for p in sys.path)


def test_cli_request_then_idempotent_then_confirm_offline(tmp_path, capsys, monkeypatch):
    from tools import treasury as cli

    monkeypatch.setattr(tr, "decide", _fixed_day(tr.decide))
    bp, lp = tmp_path / "book.json", tmp_path / "treasury.json"
    bp.write_text(json.dumps(book((DAY, ZEC))), encoding="utf-8")
    base = ["--book", str(bp), "--ledger", str(lp), "--balance-cents", "50", "--deposit-address", ADDR]
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert "reload_requested" in out and "(new)" in out and "zcash:" + ADDR in out
    assert cli.main(base) == 0
    assert "already in the ledger" in capsys.readouterr().out
    assert len(tr.requests(tr.load_ledger(lp))) == 1
    assert cli.main(["--book", str(bp), "--ledger", str(lp), "--confirm", "9" * 64, "--offline"]) == 0
    assert "UNVERIFIED" in capsys.readouterr().out
    assert cli.main(["--book", str(bp), "--ledger", str(lp), "--confirm", "9" * 64, "--offline"]) == 1
    assert "replay" in capsys.readouterr().err
    assert cli.main(["--book", str(bp), "--ledger", str(lp), "--public"]) == 0
    pub = json.loads(capsys.readouterr().out)
    assert pub["last"]["status"] == "paid_unverified" and ADDR not in json.dumps(pub)


def test_cli_dry_run_writes_nothing(tmp_path, capsys):
    from tools import treasury as cli

    bp, lp = tmp_path / "book.json", tmp_path / "treasury.json"
    bp.write_text(json.dumps(book((DAY, ZEC))), encoding="utf-8")
    assert cli.main(["--book", str(bp), "--ledger", str(lp), "--balance-cents", "50", "--deposit-address", ADDR,
                     "--dry-run"]) == 0
    assert "dry run, not written" in capsys.readouterr().out and not lp.exists()


def _fixed_day(decide):
    def wrapped(*a, **kw):
        return decide(*a, **(kw | {"today": DAY}))
    return wrapped
