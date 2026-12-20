"""The buyer's second guard: zip321-kit's ``guard`` on the quoted ZIP 321 link (tools/buyer.py --guard).

With the kit next to this checkout (or ZIP321_KIT_DIR) the guard ALLOWs the request the live service quoted
and DENYs another payee, an amount over the cap and a mainnet address on a testnet policy; nothing is paid on
DENY. Without the kit the buyer says so and runs on its own checks. The kit is imported, never copied."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from core import paid_report as pr  # noqa: E402
from core.treasury import find_zip321_kit  # noqa: E402
from core.zip321 import payment_uri  # noqa: E402
from test_buyer import LANG, SLUG, Fake, agent, server  # noqa: E402,F401 - server is a fixture
from tools import buyer as B  # noqa: E402
from tools.buyer import Refused  # noqa: E402

# the address the live service quoted on 20 Dec 2026 (docs/runs/buyer-agent-testnet.json): a real testnet UA
SELLER = ("utest1kg2xycle20afgp9ejk5gqyxyrq7cr4znycxqfgf8vrjnqwnl20nn3skdnh4wlnpcywtarq5jr7fne6495mhvlujl630986"
          "pkuqmemqd9")
# another real testnet UA: the payee of zip321-kit's docs/guard/cafe-policy.json
SOMEONE = ("utest179hywkq2nhwwu5mjkx4gmvuy0sml3hx6uykmn4mzjn2p7tnmqpjdggc9h3k9qjyg29a3h2az9eu6ryf9nhpzkz3dxy3hx8y5j"
           "y4wvkfa")
# a mainnet UA from zip321-kit's test vectors
MAINNET = ("u1pg2aaph7jp8rpf6yhsza25722sg5fcn3vaca6ze27hqjw7jvvhhuxkpcg0ge9xh6drsgdkda8qjq5chpehkcpxf87rnjryjqwymdh"
           "eptpvnljqqrjqzjwkc2ma6hcq666kgwfytxwac8eyex6ndgr6ezte66706e3vaqrd25dzvzkc69kw0jgywtd0cmq52q5lkw6uh7hyvzjse8ksx")
MEMO = "AQ1 RPT baspana-almaty ru 4BCJA9FVBJ"


@pytest.fixture
def kit():
    path = find_zip321_kit()
    if path is None or not (path / "zip321" / "guard.py").is_file():
        pytest.skip("zip321-kit is not next to this checkout (set ZIP321_KIT_DIR)")
    before = {k for k in sys.modules if k == "zip321" or k.startswith("zip321.")}
    saved = list(sys.path)
    sys.path.insert(0, str(path))
    try:
        from zip321 import guard
    except ImportError:
        sys.path[:] = saved
        pytest.skip("zip321-kit does not import")
    yield guard
    # leave the process as it was (tests/test_treasury.py checks that the kit is not left imported)
    sys.path[:] = saved
    for k in [k for k in sys.modules if (k == "zip321" or k.startswith("zip321.")) and k not in before]:
        del sys.modules[k]


def payment(address=SELLER, amount=pr.PRICE_ZAT, memo=MEMO) -> dict:
    return {"nonce": "4BCJA9FVBJ", "address": address, "amount_zat": amount, "memo": memo}


def test_policy_amounts_are_exact_zec_strings():
    assert B.zec(100_000) == "0.001" and B.zec(100_000_000) == "1" and B.zec(1) == "0.00000001"
    pol = B.kit_policy("test", 100_000, [SELLER])
    assert pol["limits"]["max_per_payment"] == "0.001" and pol["limits"]["max_recipients"] == 1


def test_guard_allows_the_real_request(kit):
    p = payment()
    g = B.make_kit_guard(kit, network="test", cap_zat=pr.PRICE_ZAT, payees=[SELLER])
    v = g(payment_uri(SELLER, pr.PRICE_ZAT, MEMO), p, False)
    assert v["verdict"] == "ALLOW" and v["reasons"] == [] and v["policy"] == "--payee allowlist"
    # without --payee the quoted address is the one payee
    v2 = B.make_kit_guard(kit, network="test", cap_zat=pr.PRICE_ZAT)(payment_uri(SELLER, pr.PRICE_ZAT, MEMO), p, False)
    assert v2["verdict"] == "ALLOW" and v2["policy"] == "the quoted address (no --payee)"


@pytest.mark.parametrize("uri_address, amount, cap, payees, code", [
    (SELLER, pr.PRICE_ZAT, pr.PRICE_ZAT, [SOMEONE], "NOT_ALLOWLISTED"),       # the seller is not allowed
    (SELLER, pr.PRICE_ZAT, pr.PRICE_ZAT // 2, [SELLER], "OVER_PAYMENT_LIMIT"),  # over the buyer's cap
    (MAINNET, pr.PRICE_ZAT, pr.PRICE_ZAT, [SELLER], "WRONG_NETWORK"),         # mainnet address, testnet buyer
])
def test_guard_refuses(kit, uri_address, amount, cap, payees, code):
    g = B.make_kit_guard(kit, network="test", cap_zat=cap, payees=payees)
    with pytest.raises(Refused) as e:
        g(payment_uri(uri_address, amount, MEMO), payment(uri_address, amount), False)
    assert "zip321-kit guard: DENY" in str(e.value) and code in str(e.value)


def test_guard_refuses_a_seed_phrase_in_the_memo(kit):
    seed = " ".join(["abandon"] * 11 + ["about"])
    g = B.make_kit_guard(kit, network="test", cap_zat=pr.PRICE_ZAT, payees=[SELLER])
    with pytest.raises(Refused, match="MEMO_SEED_PHRASE"):
        g(payment_uri(SELLER, pr.PRICE_ZAT, seed), payment(memo=seed), False)


def test_agent_pays_after_allow_and_nothing_after_deny(kit, server):
    fake = Fake(address=SELLER)
    sent: list = []
    ok = B.make_kit_guard(kit, network="test", cap_zat=pr.PRICE_ZAT, payees=[SELLER])
    rec = agent(server(fake), fake, sent, guard=ok).buy(SLUG, LANG)
    assert rec["result"] == "verified" and len(sent) == 1 and rec["kit_guard"]["verdict"] == "ALLOW"
    assert rec["kit_guard"]["recorded"] is True  # a real payment is remembered by the guard

    fake2 = Fake(address=SELLER)
    sent2: list = []
    deny = B.make_kit_guard(kit, network="test", cap_zat=pr.PRICE_ZAT, payees=[SOMEONE])
    with pytest.raises(Refused, match="NOT_ALLOWLISTED"):
        agent(server(fake2), fake2, sent2, guard=deny).buy(SLUG, LANG)
    assert sent2 == [] and fake2.paid == set()


def test_main_with_kit_denies_and_exits_nonzero(kit, server, capsys):
    url = server(Fake(address=SELLER))
    rc = B.main(["--url", url, "--campaign", SLUG, "--dry-run", "--guard", "on", "--payee", SOMEONE])
    out = capsys.readouterr()
    assert rc == 3 and "guard: own checks, then zip321-kit" in out.out
    assert "refused, nothing paid: zip321-kit guard: DENY" in out.err and "NOT_ALLOWLISTED" in out.err
    rc = B.main(["--url", url, "--campaign", SLUG, "--dry-run", "--guard", "on", "--payee", SELLER])
    out = capsys.readouterr()
    assert rc == 0 and "zip321-kit guard: ALLOW" in out.out


def test_without_the_kit_the_buyer_falls_back(monkeypatch, server, capsys):
    monkeypatch.setattr(B, "load_kit", lambda: None)
    url = server(Fake())
    assert B.main(["--url", url, "--campaign", SLUG, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "guard: own checks only (zip321-kit not installed" in out and "guard passed" in out
    assert "zip321-kit guard:" not in out
    # asked for the kit explicitly: nothing is quoted or paid without it
    assert B.main(["--url", url, "--campaign", SLUG, "--dry-run", "--guard", "on"]) == 2
    assert "zip321-kit is not installed, nothing paid" in capsys.readouterr().err
