"""python -m tools paidreport preflight --network main: what is missing, from env and local files only."""

import json
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import bech32  # noqa: E402
from tools import paidreport as tpr  # noqa: E402

MAIN_UFVK = bech32.encode("uview", bytes(range(200)), bech32.Encoding.BECH32M)
TEST_UFVK = bech32.encode("uviewtest", bytes(range(200)), bech32.Encoding.BECH32M)
SECRETS = ("rpc-SECRET-pw-31", "op-SECRET-key-31")
KEYS = ("ZCASH_NETWORK", "CHAIN", "ZECD_URL", "ZECD_RPC_PASSWORD", "VIEWING_KEY", "VIEWING_KEY_BIRTHDAY",
        "FUND_FILE", "PAID_REPORTS_FILE", "PAID_REPORTS", "PAID_REPORTS_DAILY_CAP_CENTS", "INFERENCE_BACKEND",
        "OVERPAY_API_KEY")


@pytest.fixture
def infra(tmp_path):
    """A stand-in infra folder: the testnet UFVK file, no env file (as with the real one moved aside)."""
    d = tmp_path / "infra"
    d.mkdir()
    (d / "fund.ufvk.txt").write_text(TEST_UFVK, encoding="ascii")
    return d


def full_env(tmp_path) -> dict:
    fund = tmp_path / "fund.json"
    fund.write_text((ROOT / "infra" / "fund.mainnet.example.json").read_text(encoding="utf-8"), encoding="utf-8")
    return {"ZCASH_NETWORK": "mainnet", "CHAIN": "zecd", "ZECD_URL": "http://127.0.0.1:18282/",
            "ZECD_RPC_PASSWORD": SECRETS[0], "VIEWING_KEY": MAIN_UFVK, "VIEWING_KEY_BIRTHDAY": "3150000",
            "FUND_FILE": str(fund), "PAID_REPORTS_FILE": str(tmp_path / "paid_reports.main.json"),
            "PAID_REPORTS": "1", "PAID_REPORTS_DAILY_CAP_CENTS": "50", "INFERENCE_BACKEND": "overpay",
            "OVERPAY_API_KEY": SECRETS[1]}


def bad(rows):
    return {name: status for status, name, _ in rows if status in ("MISSING", "WRONG")}


@pytest.fixture(autouse=True)
def no_sockets(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("preflight opened a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def test_complete_mainnet_config_is_ready(tmp_path, infra):
    rows = tpr.preflight("main", full_env(tmp_path), infra)
    assert bad(rows) == {}
    text = json.dumps(rows)
    assert not any(s in text for s in SECRETS)  # secrets are reported as set, never shown
    assert "0.001 ZEC (100000 zat)" in text and "receive-only" in text


def test_an_empty_mainnet_config_lists_what_is_missing(infra, tmp_path, monkeypatch):
    # the default book path points into data/, which may hold a local testnet book: use an empty one
    monkeypatch.setattr(tpr.pr, "book_path", lambda env=None: tmp_path / "paid_reports.json")
    got = bad(tpr.preflight("main", {}, infra))
    assert got["ZCASH_NETWORK"] == "MISSING" and got["CHAIN"] == "MISSING" and got["ZECD_URL"] == "MISSING"
    assert got["VIEWING_KEY"] == "WRONG"  # falls back to the testnet key file: never accepted on mainnet
    for k in ("VIEWING_KEY_BIRTHDAY", "FUND_FILE", "PAID_REPORTS_FILE", "INFERENCE_BACKEND",
              "PAID_REPORTS_DAILY_CAP_CENTS"):
        assert got[k] == "MISSING", k


@pytest.mark.parametrize("change, name", [
    ({"ZCASH_NETWORK": "test"}, "ZCASH_NETWORK"),
    ({"VIEWING_KEY": TEST_UFVK}, "VIEWING_KEY"),
    ({"VIEWING_KEY_BIRTHDAY": "1000"}, "VIEWING_KEY_BIRTHDAY"),
    ({"OVERPAY_API_KEY": ""}, "OVERPAY_API_KEY"),
    ({"ZECD_RPC_PASSWORD": ""}, "ZECD_RPC_PASSWORD"),
    ({"ZECD_URL": ""}, "ZECD_URL"),
])
def test_each_wrong_setting_is_named(tmp_path, infra, change, name):
    env = full_env(tmp_path) | change
    assert name in bad(tpr.preflight("main", env, infra))


def test_a_testnet_address_in_the_fund_file_is_wrong(tmp_path, infra):
    env = full_env(tmp_path)
    doc = json.loads(Path(env["FUND_FILE"]).read_text(encoding="utf-8"))
    doc["campaigns"][0]["address"] = "utest1md9mv7nmlyfkg8qxj234gpqjgg563d2quanma76wv9hy5mjuk5x0lx2e2un39ce7pul3xlwd5n49rzm5dv3z0efmj9k8pcga2u3u5ncr"
    Path(env["FUND_FILE"]).write_text(json.dumps(doc), encoding="utf-8")
    assert bad(tpr.preflight("main", env, infra)) == {"FUND_FILE": "WRONG"}


def test_a_testnet_book_is_wrong_on_mainnet(tmp_path, infra):
    env = full_env(tmp_path)
    Path(env["PAID_REPORTS_FILE"]).write_text(json.dumps(
        {"version": 1, "reports": {"ABCDEFGHJK": {}}, "payments": {}, "waiting": {}}), encoding="utf-8")
    assert bad(tpr.preflight("main", env, infra)) == {"PAID_REPORTS_FILE": "WRONG"}


def test_a_spending_key_in_the_environment_is_wrong(tmp_path, infra):
    env = full_env(tmp_path) | {"SOME_SEED": "secret-extended-key-main1" + "q" * 40}
    rows = tpr.preflight("main", env, infra)
    assert bad(rows) == {"no spending key": "MISSING"} and "SOME_SEED" in json.dumps(rows)


def test_the_cli_prints_and_exits(tmp_path, infra, monkeypatch, capsys):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(tpr, "ROOT", infra.parent)
    monkeypatch.setenv("INFERENCE_DATA_DIR", str(tmp_path))
    assert tpr.main(["preflight", "--network", "main"]) == 1
    out = capsys.readouterr().out
    assert "not ready" in out and "MISSING" in out and "docs/MAINNET.md" in out
    for k, v in full_env(tmp_path).items():
        monkeypatch.setenv(k, v)
    assert tpr.main(["preflight", "--network", "mainnet"]) == 0
    out = capsys.readouterr().out
    assert out.rstrip().splitlines()[-1].startswith("ready") and not any(s in out for s in SECRETS)


def test_testnet_defaults_stay_ready(tmp_path, infra, monkeypatch):
    rows = tpr.preflight("test", {"PAID_REPORTS_FILE": str(tmp_path / "b.json")}, infra)
    assert bad(rows) == {}
    assert any("0.001 TAZ" in d for _, _, d in rows)
