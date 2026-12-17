"""X-Forwarded-For is believed only from proxies named in TRUSTED_PROXIES (api/clientip.py)."""

import pytest
from fastapi.testclient import TestClient

from api.backend import Settings
from api.clientip import client_ip, parse_trusted
from api.main import create_app
from core.chain_mock import MockChain

T = parse_trusted("127.0.0.1, 10.0.0.0/8, ::1")


def test_without_trusted_proxies_the_header_is_ignored():
    assert client_ip("203.0.113.7", ["1.2.3.4"], ()) == "203.0.113.7"
    assert client_ip(None, ["1.2.3.4"], ()) == "?"


def test_a_visitor_cannot_choose_a_bucket_by_sending_the_header():
    # the peer is not a proxy: whatever it writes is ignored
    assert client_ip("203.0.113.7", ["198.51.100.1"], T) == "203.0.113.7"


def test_behind_a_trusted_proxy_the_rightmost_untrusted_hop_is_the_client():
    assert client_ip("127.0.0.1", ["203.0.113.7"], T) == "203.0.113.7"
    # the client prepended a fake address; the proxy appended the real one
    assert client_ip("127.0.0.1", ["6.6.6.6, 203.0.113.7"], T) == "203.0.113.7"
    # two proxies in a row, several header lines
    assert client_ip("10.0.0.2", ["6.6.6.6", "203.0.113.7, 10.0.0.9"], T) == "203.0.113.7"
    assert client_ip("::1", ["2001:db8::5"], T) == "2001:db8::5"
    assert client_ip("127.0.0.1", ["203.0.113.7:4711"], T) == "203.0.113.7"
    assert client_ip("127.0.0.1", ["[2001:db8::5]:443"], T) == "2001:db8::5"


def test_bad_or_missing_hops_fall_back_to_the_proxy():
    assert client_ip("127.0.0.1", [], T) == "127.0.0.1"
    assert client_ip("127.0.0.1", ["6.6.6.6, not-an-ip"], T) == "127.0.0.1"
    assert client_ip("127.0.0.1", ["10.0.0.3"], T) == "10.0.0.3"  # only proxies: the leftmost


def test_long_chains_are_cut():
    hops = ", ".join(f"6.6.6.{i % 250}" for i in range(10_000))
    assert client_ip("127.0.0.1", [hops], T) == "6.6.6.249"


@pytest.mark.parametrize("bad", ["*", "localhost", "10.0.0.0/33", "1.2.3"])
def test_config_is_explicit(bad):
    with pytest.raises(ValueError):
        parse_trusted(bad)


def test_empty_config_trusts_nobody():
    assert parse_trusted("") == () and parse_trusted(None) == ()


def _app(tmp_path, trusted=""):
    return create_app(Settings(chain="mock", db_path=str(tmp_path / "a.sqlite"), trusted_proxies=trusted),
                      run_sync_loop=False, chain=MockChain())


def _hit_until_limited(c, xff):
    for i in range(200):
        r = c.post("/api/lookup", json={"donor_code": "ZZZZZZZZ"}, headers={"x-forwarded-for": xff})
        if r.status_code == 429:
            return i
    return None


def test_spoofed_header_does_not_reset_the_rate_limit(tmp_path):
    with TestClient(_app(tmp_path)) as c:  # TestClient's peer is "testclient", not a proxy
        assert _hit_until_limited(c, "1.1.1.1") is not None
        r = c.post("/api/lookup", json={"donor_code": "ZZZZZZZZ"}, headers={"x-forwarded-for": "9.9.9.9"})
        assert r.status_code == 429


def test_settings_read_trusted_proxies_and_refuse_a_wildcard(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", "10.0.0.1")
    assert Settings.from_env().trusted_proxies == "10.0.0.1"
    monkeypatch.delenv("TRUSTED_PROXIES")
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1")
    assert Settings.from_env().trusted_proxies == "127.0.0.1"
    with pytest.raises(ValueError):
        _app(tmp_path, "*")
