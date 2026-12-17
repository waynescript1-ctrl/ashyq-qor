"""Offline tests for core.zns: the transport is faked, reply shapes follow the live testnet resolver."""

import json

import pytest

from core.zns import ZnsClient, ZnsNameError, normalize, zns_binding

FUND = "utest1md9mv7nmlyfkg8qxj234gpqjgg563d2quanma76wv9hy5mjuk5x0lx2e2un39ce7pul3xlwd5n49rzm5dv3z0efmj9k8pcga2u3u5ncr"
OTHER = "utest1ckcpt69fcy8y6mx8v5pc8mee0zlczumd43g3n6ezpgn27g7em5zey4ygckapyma8uvwm2zts965vamu8wagq6qw8979lz9pngsvvu8m8"


def record(address=FUND, **over):
    return {"name": "baspana", "address": address, "txid": "ae" * 32, "height": 4619166,
            "last_action": "claim", "expires_at": "1825968020", **over}


def client(result=None, *, raw=None, exc=None, calls=None):
    def transport(url, body, timeout):
        req = json.loads(body)
        if calls is not None:
            calls.append((url, req, timeout))
        if exc is not None:
            raise exc
        if raw is not None:
            return raw
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()
    return ZnsClient("https://zns.test", timeout=2, transport=transport)


def bind(c, name="baspana.zec"):
    return zns_binding(name, FUND, c.resolve(name))


def test_match_and_request_format():
    calls = []
    c = client(record(), calls=calls)
    res = c.resolve(" Baspana.ZEC ")
    assert (res.status, res.address, res.height, res.expires_at) == ("found", FUND, 4619166, 1825968020)
    assert calls == [("https://zns.test", {"jsonrpc": "2.0", "id": 1, "method": "resolve",
                                           "params": {"query": "baspana"}}, 2)]
    assert zns_binding("baspana.zec", FUND, res).status == "match"


def test_mismatch_when_name_points_elsewhere():
    b = bind(client(record(OTHER)))
    assert b.status == "mismatch" and OTHER in b.detail


def test_unregistered_name_is_a_mismatch():
    c = client(None)
    assert c.resolve("baspana").status == "not_found"
    assert bind(c).status == "mismatch"


@pytest.mark.parametrize("exc", [TimeoutError("timed out"), ConnectionRefusedError("refused")])
def test_network_failure_is_unavailable(exc):
    assert bind(client(exc=exc)).status == "unavailable"


@pytest.mark.parametrize("name", [None, "", "  "])
def test_not_configured(name):
    assert zns_binding(name, FUND, None).status == "not_configured"


@pytest.mark.parametrize("raw", [
    b"", b"<html>502</html>", b"[]", b'{"id":1}', b'{"id":7,"result":null}',
    b'{"id":1,"error":{"code":-32603,"message":"x"}}', b'{"id":1,"result":[]}', b" " * 70_000,
], ids=["empty", "html", "not-object", "no-result", "wrong-id", "rpc-error", "result-list", "too-large"])
def test_malformed_reply_is_unavailable(raw):
    assert bind(client(raw=raw)).status == "unavailable"


@pytest.mark.parametrize("over", [
    {"name": "someoneelse"}, {"address": None}, {"address": FUND[:-1] + "q"},
    {"address": "t1Hsc1LR8yKnbbe3twRp88p6vFfC5t7DLbs"}, {"height": "abc"}, {"expires_at": True},
])
def test_malformed_record_is_unavailable(over):
    assert bind(client(record(**over))).status == "unavailable"


def test_answer_for_another_name_never_matches():
    res = client(record()).resolve("baspana")
    assert zns_binding("other", FUND, res).status == "unavailable"
    assert zns_binding("baspana", FUND, None).status == "unavailable"


def test_name_rules():
    assert normalize("Baspana.zcash") == "baspana"
    for bad in ("", ".zec", "bas-pana", "b\u0430spana", "a" * 63):
        with pytest.raises(ZnsNameError):
            normalize(bad)


KEY = "uviewtest1registrykey"
NOW = 1_800_000_000  # before the record's expires_at (1825968020)


def registry_client(rec, key=KEY, *, status_exc=None):
    def transport(url, body, timeout):
        req = json.loads(body)
        if req["method"] == "status":
            if status_exc:
                raise status_exc
            result = {"synced": True, "viewing_key": key}
        else:
            result = rec
        return json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()
    return ZnsClient("https://zns.test", transport=transport, check_registry=True)


def bound(rec, *, key=KEY, now=NOW, status_exc=None):
    res = registry_client(rec, key, status_exc=status_exc).resolve("baspana")
    return zns_binding("baspana", FUND, res, registry_key=KEY, now=now)


def test_valid_name_with_pinned_registry_key():
    assert bound(record()).status == "match"


def test_expired_name_is_a_mismatch():
    b = bound(record(), now=1825968020)  # exactly at expiry: no longer valid
    assert b.status == "mismatch" and "expired" in b.detail
    assert bound(record(expires_at="1000")).status == "mismatch"


def test_name_without_expiry_is_not_rejected():
    assert bound(record(expires_at=None)).status == "match"


def test_wrong_registry_key_is_a_mismatch():
    b = bound(record(), key="uviewtest1someoneelse")
    assert b.status == "mismatch" and "registry key" in b.detail


def test_registry_key_unreadable_is_unavailable():
    assert bound(record(), status_exc=TimeoutError("t")).status == "unavailable"
    # key pinned but the resolution never read it
    assert zns_binding("baspana", FUND, client(record()).resolve("baspana"),
                       registry_key=KEY, now=NOW).status == "unavailable"


# --- payment link by name -----------------------------------------------------

from core.audit import zns_checks  # noqa: E402
from core.zip321 import parse_uri  # noqa: E402
from core.zns import ZnsPayError, name_payment_uri  # noqa: E402


def test_payment_link_for_a_name():
    uri = name_payment_uri(client(record()), "Baspana.zec", 150_000_000, "AQ1|baspana|X7K2", expected_address=FUND)
    p = parse_uri(uri)[0]
    assert (p.address, p.amount_zat, p.memo_text) == (FUND, 150_000_000, "AQ1|baspana|X7K2")


def test_payment_link_refused_for_unsafe_names():
    with pytest.raises(ZnsPayError, match="another address"):
        name_payment_uri(client(record(OTHER)), "baspana", expected_address=FUND)
    with pytest.raises(ZnsPayError, match="not registered"):
        name_payment_uri(client(None), "baspana")
    with pytest.raises(ZnsPayError, match="expired"):
        name_payment_uri(client(record()), "baspana", now=1_900_000_000)
    with pytest.raises(ZnsPayError, match="not checked"):
        name_payment_uri(client(exc=TimeoutError("t")), "baspana")
    with pytest.raises(ZnsPayError, match="invalid ZNS name"):
        name_payment_uri(client(record()), "bad name!")


# --- audit lines ---------------------------------------------------------------


def test_audit_lines_pass_fail_and_warn_never_pass_when_down():
    names, addrs = {"c1": "baspana"}, {"c1": FUND}
    ok = zns_checks(names, addrs, client=client(record()), now=NOW)
    assert ok == [("c1: name resolves to the published fund address", "PASS", "baspana.zec points to the fund's address")]
    assert zns_checks(names, addrs, client=client(record(OTHER)), now=NOW)[0][1] == "FAIL"
    down = zns_checks(names, addrs, client=client(exc=TimeoutError("t")), now=NOW)
    assert down[0][1] == "WARN"
    assert zns_checks(names, {}, client=client(record()))[0][1] == "WARN"
    assert zns_checks({}, addrs, client=client(record())) == []  # no name: no line


def test_fund_file_zns_fields_are_optional(tmp_path):
    from core.audit import load_zns
    f = tmp_path / "fund.json"
    f.write_text(json.dumps({"zns_registry_key": KEY, "campaigns": [
        {"slug": "a", "address": FUND, "zns_name": "baspana"}, {"slug": "b", "address": "auto"}]}))
    assert load_zns(f) == ({"a": "baspana"}, {"a": FUND}, KEY)
