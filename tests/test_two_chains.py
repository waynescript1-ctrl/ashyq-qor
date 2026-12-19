"""Two chains (docs/MAINNET.md): the report describes the testnet fund, the price is paid in mainnet ZEC.

PAYMENT_NETWORK=main + PAYMENT_ZECD_URL read payments from a wallet of their own; ZCASH_NETWORK=test and
ZECD_URL stay the fund's. Both wallets are fakes that fail the test on any method that is not a read.
Offline: no wallet, no model, no network.
"""

import json
import socket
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
from tools import paidreport as tpr  # noqa: E402

SLUG = "baspana-almaty"
MAIN_UA = bech32.encode("u", bytes(range(1, 61)), bech32.Encoding.BECH32M)
MAIN_UFVK = bech32.encode("uview", bytes(range(200)), bech32.Encoding.BECH32M)
TEST_UFVK = bech32.encode("uviewtest", bytes(range(200)), bech32.Encoding.BECH32M)
TEST_UA = demo_address("two-chains")
SECRETS = ("rpc-data-SECRET-77", "rpc-pay-SECRET-77")
TIP = 3_700_000


class FakeWallet:
    """A watch-only zecd wallet on ``chain``: answers the reads, fails the test on anything else."""

    def __init__(self, chain: str, address: str, *, private_keys: bool = False):
        self.chain, self.address, self.private_keys = chain, address, private_keys
        self.calls: list[str] = []
        self.entries: list[dict] = []

    def pay(self, memo: str, zat: int = pr.PRICE_ZAT, conf: int = 1) -> str:
        txid = f"{len(self.entries) + 1:064x}"
        self.entries.append({"txid": txid, "status": "mined", "confirmations": conf, "time": 1797000000,
                             "pool": "orchard", "category": "receive", "amount": zat / 1e8, "amountZat": zat,
                             "address": self.address, "outindex": 0, "memoStr": memo,
                             "blockheight": TIP - conf + 1, "blocktime": 1797000075})
        return txid

    def call(self, method, *params):
        self.calls.append(method)
        if method not in pr.READ_RPCS:
            raise AssertionError(f"the receive-only service called {method}")
        return {"getblockcount": TIP, "getnewaddress": self.address,
                "getblockchaininfo": {"chain": self.chain, "blocks": TIP},
                "getwalletinfo": {"private_keys_enabled": self.private_keys},
                "z_listtransactions": self.entries if not params or params[1] == 0 else []}.get(method)


@pytest.fixture(autouse=True)
def no_sockets(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a socket was opened")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def split_env(tmp_path) -> dict:
    fund = tmp_path / "fund.json"
    fund.write_text(json.dumps({"campaigns": [{"slug": SLUG, "title_kk": "a", "title_ru": "b", "title_en": "c",
                                               "address": "auto", "goal_zat": 10**8}], "proposals": []}),
                    encoding="utf-8")
    return {"ZCASH_NETWORK": "test", "CHAIN": "zecd", "ZECD_URL": "http://127.0.0.1:18272/",
            "ZECD_RPC_PASSWORD": SECRETS[0], "VIEWING_KEY": TEST_UFVK,
            "PAYMENT_NETWORK": "main", "PAYMENT_ZECD_URL": "http://127.0.0.1:18282/",
            "PAYMENT_ZECD_RPC_PASSWORD": SECRETS[1], "PAYMENT_VIEWING_KEY": MAIN_UFVK,
            "PAYMENT_VIEWING_KEY_BIRTHDAY": "3692861",
            "FUND_FILE": str(fund), "PAID_REPORTS_FILE": str(tmp_path / "paid_reports.main.json"),
            "PAID_REPORT_DB": ":memory:", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none",
            "PAID_REPORTS_DAILY_CAP_CENTS": "20"}


@pytest.fixture
def two(tmp_path, monkeypatch):
    for k, v in split_env(tmp_path).items():
        monkeypatch.setenv(k, v)
    data, pay = FakeWallet("test", TEST_UA), FakeWallet("main", MAIN_UA)
    monkeypatch.setattr(ZecdChain, "from_env", classmethod(lambda cls, env_file=None: cls(data)))
    seen = {}

    def payment_rpc(url, user, pw):
        seen["url"], seen["pw"] = url, pw
        return pay

    monkeypatch.setattr(tpr, "_payment_rpc", payment_rpc)

    def no_send(*a, **k):
        raise AssertionError("send_with_memo called by the receive-only service")

    monkeypatch.setattr(chain_zecd, "send_with_memo", no_send)
    return data, pay, tmp_path / "paid_reports.main.json", seen


def test_payment_network_defaults_to_the_fund_network():
    assert pr.payment_network({}) == "test"
    assert pr.payment_network({"ZCASH_NETWORK": "main"}) == "main"
    assert pr.payment_network({"ZCASH_NETWORK": "test", "PAYMENT_NETWORK": "mainnet"}) == "main"
    with pytest.raises(pr.NetworkError, match="PAYMENT_NETWORK"):
        pr.payment_network({"PAYMENT_NETWORK": "moon"})


def test_mainnet_payment_buys_the_testnet_fund_report(two, capsys):
    data, pay, book, seen = two
    assert tpr.main(["quote", SLUG, "--lang", "ru"]) == 0
    out = capsys.readouterr().out
    assert "network: mainnet" in out and f"address: {MAIN_UA}" in out and "0.001 ZEC" in out
    memo = next(line.split(None, 1)[1] for line in out.splitlines() if line.startswith("memo:"))
    pay.pay(memo)
    assert tpr.main(["serve", "--once"]) == 0
    out = capsys.readouterr().out
    assert "mainnet" in out and "receive-only" in out and "two chains" in out and "testnet fund" in out
    assert "delivered" in out
    b = pr.load_book(book)
    assert b["network"] == "main"
    (r,) = b["reports"].values()
    assert r["status"] == "delivered" and r["campaign"] == SLUG and r["paid_zat"] == pr.PRICE_ZAT
    assert r["text"].startswith("Этот отчёт описывает открытый фонд в сети Zcash testnet")  # said first, verbatim
    assert "TAZ" in r["text"].split("\n")[0] and "mainnet" in r["text"].split("\n")[0]
    assert seen == {"url": "http://127.0.0.1:18282/", "pw": SECRETS[1]}
    for w in (data, pay):
        assert w.calls and set(w.calls) <= pr.READ_RPCS
    assert "getwalletinfo" in pay.calls  # the watch-only check is made on the wallet money arrives at
    assert not any(s in out for s in SECRETS) and not any(s in book.read_text(encoding="utf-8") for s in SECRETS)


def test_a_payment_to_the_testnet_fund_wallet_is_not_a_sale(two, capsys):
    data, pay, book, _ = two
    data.pay(pr.report_memo(SLUG, "en", "ABCDEFGHJK"))  # TAZ to the fund: not read as a mainnet payment
    assert tpr.main(["serve", "--once"]) == 0
    assert pr.load_book(book)["reports"] == {}


@pytest.mark.parametrize("change, why", [
    ({"pay_chain": "test"}, "wallet is on testnet"),
    ({"pay_keys": True}, "spending keys"),
    ({"data_chain": "main"}, "wallet is on mainnet"),
    ({"PAYMENT_VIEWING_KEY": TEST_UFVK}, "viewing key is for testnet"),
    ({"VIEWING_KEY": MAIN_UFVK}, "viewing key is for mainnet"),
    ({"PAYMENT_ZECD_RPC_PASSWORD": ""}, "PAYMENT_ZECD_RPC_PASSWORD"),
    ({"PAID_REPORTS_DAILY_CAP_CENTS": ""}, "daily AI spend cap"),
])
def test_serve_refuses_any_disagreement(two, monkeypatch, capsys, change, why):
    data, pay, book, _ = two
    pay.chain = change.pop("pay_chain", "main")
    pay.private_keys = change.pop("pay_keys", False)
    data.chain = change.pop("data_chain", "test")
    for k, v in change.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(chain_zecd, "INFRA_DIR", Path(book).parent)  # no infra env file to fall back on
    assert tpr.main(["serve", "--once"]) == 2
    err = capsys.readouterr().err
    assert "refused to start" in err and why in err
    assert "z_listtransactions" not in pay.calls and not book.exists()


def test_without_a_payment_wallet_a_different_payment_network_is_refused(two, monkeypatch, capsys):
    data, pay, book, _ = two
    monkeypatch.delenv("PAYMENT_ZECD_URL")
    assert tpr.main(["serve", "--once"]) == 2  # payments would be read from the testnet fund wallet
    assert "refused to start" in capsys.readouterr().err and not pay.calls


def test_pay_and_buy_stay_refused(two, capsys):
    memo = pr.report_memo(SLUG, "en", "ABCDEFGHJK")
    assert tpr.main(["pay", "--wallet-url", "http://127.0.0.1:1/", "--to", MAIN_UA, "--memo", memo]) == 2
    assert tpr.main(["buy", SLUG, "--wallet-url", "http://127.0.0.1:1/"]) == 2
    assert capsys.readouterr().err.count("refused") == 2


# --- preflight -------------------------------------------------------------------------------


def bad(rows):
    return {name: status for status, name, _ in rows if status in ("MISSING", "WRONG")}


@pytest.fixture
def infra(tmp_path):
    d = tmp_path / "infra"
    d.mkdir()
    return d


def test_preflight_split_is_ready(tmp_path, infra):
    rows = tpr.preflight("main", split_env(tmp_path) | {"INFERENCE_BACKEND": "overpay", "OVERPAY_API_KEY": "k"},
                         infra)
    assert bad(rows) == {}
    text = json.dumps(rows)
    assert "the fund the reports describe" in text and not any(s in text for s in SECRETS)


@pytest.mark.parametrize("change, name", [
    ({"PAYMENT_NETWORK": ""}, "PAYMENT_NETWORK"),
    ({"PAYMENT_NETWORK": "test"}, "PAYMENT_NETWORK"),
    ({"PAYMENT_VIEWING_KEY": TEST_UFVK}, "PAYMENT_VIEWING_KEY"),
    ({"PAYMENT_VIEWING_KEY": ""}, "PAYMENT_VIEWING_KEY"),
    ({"PAYMENT_VIEWING_KEY_BIRTHDAY": "1000"}, "PAYMENT_VIEWING_KEY_BIRTHDAY"),
    ({"PAYMENT_ZECD_RPC_PASSWORD": ""}, "PAYMENT_ZECD_RPC_PASSWORD"),
    ({"VIEWING_KEY": MAIN_UFVK}, "VIEWING_KEY"),
    ({"PAYMENT_ZECD_URL": ""}, "PAYMENT_ZECD_URL"),
])
def test_preflight_names_each_wrong_split_setting(tmp_path, infra, change, name):
    env = split_env(tmp_path) | {"INFERENCE_BACKEND": "overpay", "OVERPAY_API_KEY": "k"} | change
    assert name in bad(tpr.preflight("main", env, infra))
