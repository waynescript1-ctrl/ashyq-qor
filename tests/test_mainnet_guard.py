"""Mainnet, receive-only paid reports (docs/MAINNET.md), offline: no wallet, no network, no money.

The network setting (ZCASH_NETWORK) is checked against every address, viewing key, wallet and book the
service touches, and the service's wallet RPC refuses every method that is not a read. The mainnet
"wallet" here is a fake RPC that fails the test on any send.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import bech32  # noqa: E402
from core import chain_zecd  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.chain_mock import demo_address  # noqa: E402
from core.chain_zecd import ZecdChain  # noqa: E402
from core.models import LedgerTx  # noqa: E402
from tools import paidreport as tpr  # noqa: E402

SLUG = "example-campaign"
MAIN_UA = bech32.encode("u", bytes(range(60)), bech32.Encoding.BECH32M)
MAIN_UA2 = bech32.encode("u", bytes(range(1, 61)), bech32.Encoding.BECH32M)
MAIN_UFVK = bech32.encode("uview", bytes(range(200)), bech32.Encoding.BECH32M)
TEST_UFVK = bech32.encode("uviewtest", bytes(range(200)), bech32.Encoding.BECH32M)
TEST_UA = demo_address("paid-report")
SECRET = "op-test-SECRET-never-printed-55"
TIP = 3_200_000


class FakeMainnetWallet:
    """A mainnet watch-only zecd wallet: answers the reads, fails the test on anything else."""

    def __init__(self, *, chain: str = "main", private_keys: bool = False):
        self.chain, self.private_keys = chain, private_keys
        self.calls: list[str] = []
        self.entries: list[dict] = []

    def pay(self, memo: str, zat: int = pr.PRICE_ZAT, conf: int = 1) -> str:
        txid = f"{len(self.entries) + 1:064x}"
        self.entries.append({"txid": txid, "status": "mined", "confirmations": conf, "time": 1797000000,
                             "pool": "orchard", "category": "receive", "amount": zat / 1e8, "amountZat": zat,
                             "address": MAIN_UA2, "outindex": 0, "memoStr": memo,
                             "blockheight": TIP - conf + 1, "blocktime": 1797000075})
        return txid

    def call(self, method, *params):
        self.calls.append(method)
        if method not in pr.READ_RPCS:
            raise AssertionError(f"the receive-only service called {method}")
        return {"getblockcount": TIP, "getnewaddress": MAIN_UA2,
                "getblockchaininfo": {"chain": self.chain, "blocks": TIP},
                "getwalletinfo": {"private_keys_enabled": self.private_keys},
                "z_listtransactions": self.entries if not params or params[1] == 0 else []}.get(method)


@pytest.fixture
def mainnet(tmp_path, monkeypatch):
    """ZCASH_NETWORK=main, CHAIN=zecd, a fund file and a book of its own; the wallet is the fake above."""
    fund = tmp_path / "fund.json"
    fund.write_text(json.dumps({"campaigns": [{"slug": SLUG, "title_kk": "a", "title_ru": "b", "title_en": "c",
                                               "address": "auto", "goal_zat": 10**8}], "proposals": []}),
                    encoding="utf-8")
    env = {"ZCASH_NETWORK": "main", "CHAIN": "zecd", "ZECD_URL": "http://127.0.0.1:18282/",
           "ZECD_RPC_PASSWORD": SECRET, "VIEWING_KEY": MAIN_UFVK, "VIEWING_KEY_BIRTHDAY": "3100000",
           "FUND_FILE": str(fund), "PAID_REPORTS_FILE": str(tmp_path / "paid_reports.main.json"),
           "PAID_REPORT_DB": ":memory:", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none",
           "PAID_REPORTS_DAILY_CAP_CENTS": "50"}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    wallet = FakeMainnetWallet()
    monkeypatch.setattr(ZecdChain, "from_env", classmethod(lambda cls, env_file=None: cls(wallet)))

    def no_send(*a, **k):
        raise AssertionError("send_with_memo called by the receive-only service")

    monkeypatch.setattr(chain_zecd, "send_with_memo", no_send)
    return wallet, tmp_path / "paid_reports.main.json"


# --- the setting ---------------------------------------------------------------------------


def test_network_setting_defaults_to_test_and_reads_main(monkeypatch):
    monkeypatch.delenv("ZCASH_NETWORK", raising=False)
    assert pr.service_network() == "test"
    for raw in ("main", "mainnet", " MAIN "):
        assert pr.service_network({"ZCASH_NETWORK": raw}) == "main"
    with pytest.raises(pr.NetworkError):
        pr.service_network({"ZCASH_NETWORK": "moon"})
    assert (pr.network_label("main"), pr.coin_name("main")) == ("mainnet", "ZEC")
    assert (pr.network_label("test"), pr.coin_name("test")) == ("testnet", "TAZ")


def test_quote_refuses_an_address_of_the_other_network():
    with pytest.raises(pr.NetworkError, match="testnet"):
        pr.quote(SLUG, "en", TEST_UA, network="main")
    with pytest.raises(pr.NetworkError, match="mainnet"):
        pr.quote(SLUG, "en", MAIN_UA, network="test")
    q = pr.quote(SLUG, "ru", MAIN_UA, network="main")
    assert q["network"] == "main" and q["amount_zat"] == 100_000 and q["uri"].startswith(f"zcash:{MAIN_UA}?amount=0.001&")
    t_addr = "t1" + "x" * 33
    with pytest.raises(ValueError):
        pr.quote(SLUG, "en", t_addr, network="main")


def test_quote_follows_the_setting(monkeypatch):
    monkeypatch.setenv("ZCASH_NETWORK", "main")
    with pytest.raises(pr.NetworkError):
        pr.quote(SLUG, "en", TEST_UA)
    assert pr.quote(SLUG, "en", MAIN_UA)["network"] == "main"


def test_disagreements_are_listed():
    assert pr.network_problems("main", ufvk=MAIN_UFVK, addresses=[MAIN_UA], wallet_network="main") == []
    p = pr.network_problems("main", ufvk=TEST_UFVK, addresses=[TEST_UA], wallet_network="test")
    assert len(p) == 3 and all("testnet" in x for x in p)
    assert pr.network_problems("main", ufvk="secret-extended-key-main1qqqq")  # not a viewing key
    with pytest.raises(pr.NetworkError):
        pr.require_network("test", ufvk=MAIN_UFVK)


def test_a_book_never_crosses_networks():
    old = pr.empty_book()
    assert pr.book_network(old) is None  # fresh: either network may claim it
    old["payments"]["aa"] = {"nonce": "X"}
    assert pr.book_network(old) == "test"  # an older book with entries and no mark is testnet
    with pytest.raises(pr.NetworkError, match="PAID_REPORTS_FILE"):
        pr.process(old, [], campaigns=set(), make_report=lambda s, l: {}, network="main")
    fresh = pr.empty_book()
    pr.process(fresh, [], campaigns=set(), make_report=lambda s, l: {}, network="main")
    assert fresh["network"] == "main" and pr.books(fresh)["network"] == "main"
    with pytest.raises(pr.NetworkError):
        pr.claim_book(fresh, "test")


# --- receive-only --------------------------------------------------------------------------


def test_receive_only_refuses_every_send_before_it_reaches_the_wallet():
    wallet = FakeMainnetWallet()
    chain = pr.receive_only(ZecdChain(wallet))
    assert pr.receive_only(chain) is chain and isinstance(chain.rpc, pr.ReceiveOnlyRpc)  # wrapped once
    for method in ("z_sendmany", "sendtoaddress", "sendmany", "z_shieldcoinbase", "z_mergetoaddress",
                   "sendrawtransaction", "z_sendfromaccount", "Z_SENDMANY", "anything_new"):
        with pytest.raises(pr.SpendRefused):
            chain.rpc.call(method, "u1...", 1)
    with pytest.raises(pr.SpendRefused):
        chain_zecd.send_with_memo(chain.rpc, MAIN_UA, 1000, "hi")
    assert wallet.calls == []  # nothing reached the wallet
    assert chain.tip_height() == TIP and chain.wallet_network() == "main" and chain.can_spend() is False


def test_mainnet_serve_delivers_a_paid_report_with_reads_only(mainnet, capsys):
    wallet, book = mainnet
    q = pr.quote(SLUG, "ru", MAIN_UA2, network="main")
    wallet.pay(q["memo"])
    assert tpr.main(["serve", "--once"]) == 0
    out = capsys.readouterr().out
    assert "mainnet" in out and "receive-only" in out and "delivered" in out
    v = pr.public_view(pr.load_book(book), q["nonce"])
    assert v["status"] == "delivered" and v["paid_zat"] == 100_000
    assert pr.load_book(book)["network"] == "main"
    assert wallet.calls and set(wallet.calls) <= pr.READ_RPCS
    assert not {"z_sendmany", "sendtoaddress"} & set(wallet.calls)
    assert SECRET not in out and SECRET not in book.read_text(encoding="utf-8")


@pytest.mark.parametrize("change, why", [
    ({"wallet": "test"}, "wallet is on testnet"),
    ({"VIEWING_KEY": TEST_UFVK}, "viewing key is for testnet"),
    ({"private_keys": True}, "spending keys"),
    ({"PAID_REPORTS_DAILY_CAP_CENTS": ""}, "daily AI spend cap"),
    ({"ZCASH_NETWORK": "moon"}, "unknown network"),
])
def test_mainnet_serve_refuses_to_start_on_any_disagreement(mainnet, monkeypatch, capsys, change, why):
    wallet, book = mainnet
    wallet.chain = change.pop("wallet", "main")
    wallet.private_keys = change.pop("private_keys", False)
    for k, v in change.items():
        monkeypatch.setenv(k, v)
    assert tpr.main(["serve", "--once"]) == 2
    err = capsys.readouterr().err
    assert "refused to start" in err and why in err
    assert "z_listtransactions" not in wallet.calls and not book.exists()


def test_mainnet_serve_refuses_a_testnet_book(mainnet, capsys):
    wallet, book = mainnet
    old = pr.empty_book()
    old["reports"]["ABCDEFGHJK"] = {"nonce": "ABCDEFGHJK"}
    pr.save_book(book, old)
    assert tpr.main(["serve", "--once"]) == 2
    assert "separate file" in capsys.readouterr().err


def test_mainnet_quote_and_pay(mainnet, capsys):
    wallet, _ = mainnet
    assert tpr.main(["quote", SLUG, "--lang", "kk"]) == 0
    out = capsys.readouterr().out
    assert "network: mainnet" in out and f"address: {MAIN_UA2}" in out and "0.001 ZEC" in out
    assert tpr.main(["quote", SLUG, "--address", TEST_UA]) == 2
    assert "testnet" in capsys.readouterr().err
    wallet.chain = "test"
    assert tpr.main(["quote", SLUG]) == 2
    assert tpr.main(["pay", "--wallet-url", "http://127.0.0.1:1/", "--to", MAIN_UA,
                     "--memo", pr.report_memo(SLUG, "en", "ABCDEFGHJK")]) == 2
    assert "receive-only" in capsys.readouterr().err
    assert set(wallet.calls) <= pr.READ_RPCS


# --- labels ----------------------------------------------------------------------------------


def test_labels_come_from_the_network(mainnet, capsys):
    wallet, book = mainnet
    wallet.pay(pr.quote(SLUG, "en", MAIN_UA2, network="main")["memo"])
    assert tpr.main(["serve", "--once"]) == 0
    capsys.readouterr()
    assert tpr.main(["books", "--usd-per-zec", "40"]) == 0
    out = capsys.readouterr().out
    assert "mainnet" in out and "price 0.001 ZEC" in out
    assert "testnet" not in out.lower() and "TAZ" not in out
    assert "testnet" not in pr.credits_note("main").lower()
    assert "Testnet TAZ cannot load credits" in pr.credits_note("test") == pr.CREDITS_NOTE


def test_testnet_books_still_say_testnet(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PAID_REPORTS_FILE", str(tmp_path / "b.json"))
    monkeypatch.delenv("ZCASH_NETWORK", raising=False)
    book = pr.empty_book()
    pr.process(book, [LedgerTx(txid="ab" * 32, campaign_slug=None, direction="in", amount_zat=pr.PRICE_ZAT,
                               memo_raw=pr.report_memo(SLUG, "en", "ABCDEFGHJK"), donor_code=None, note="",
                               block_height=10, confirmations=1, seen_at="2026-12-19T00:00:00+00:00")],
               campaigns=set(), make_report=lambda s, l: {}, network="test")
    pr.save_book(tmp_path / "b.json", book)
    assert tpr.main(["books", "--usd-per-zec", "40"]) == 0
    out = capsys.readouterr().out
    assert "on testnet" in out and "0.001 TAZ" in out and "TAZ has no market price" in out
