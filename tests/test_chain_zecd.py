"""Offline tests for core.chain_zecd (no zecd needed: the RPC layer is faked).

The entry shapes follow zecd 0.11 z_listtransactions output (one entry per non-change output).
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.chain import ChainAdapter  # noqa: E402
from core.chain_zecd import (  # noqa: E402
    ZecdChain,
    ZecdError,
    ZecdRpc,
    entries_to_ledger,
    send_with_memo,
)
from core.store import Store  # noqa: E402
from core.sync import sync  # noqa: E402

FUND = "utest1md9mv7nmlyfkg8qxj234gpqjgg563d2quanma76wv9hy5mjuk5x0lx2e2un39ce7pul3xlwd5n49rzm5dv3z0efmj9k8pcga2u3u5ncr"
SHOP = "utest1ckcpt69fcy8y6mx8v5pc8mee0zlczumd43g3n6ezpgn27g7em5zey4ygckapyma8uvwm2zts965vamu8wagq6qw8979lz9pngsvvu8m8"


def memo_hex(text: str) -> str:
    return (text.encode() + b"\x00" * (512 - len(text.encode()))).hex()


def entry(txid, category, amount_zat, *, address=FUND, outindex=0, memo=None, height=4752900,
          conf=3, fee_zat=None, pool="orchard", status="mined"):
    e = {
        "txid": txid, "status": status, "confirmations": conf, "time": 1797000000,
        "walletconflicts": [], "pool": pool, "category": category,
        "amount": amount_zat / 1e8, "amountZat": amount_zat, "address": address,
        "outindex": outindex, "change": False, "outgoing": category == "send",
    }
    if height is not None:
        e.update(blockheight=height, blockhash="00" * 32, blocktime=1797000075)
    if fee_zat is not None:
        e.update(fee=-fee_zat / 1e8, feeZat=-fee_zat)
    if memo is not None:
        e["memo"] = memo_hex(memo)
        e["memoStr"] = memo
    return e


def test_donation_is_in_with_memo():
    [tx] = entries_to_ledger([entry("aa" * 32, "receive", 1_000_000, memo="AQ1|test|ABCD2345|hello")])
    assert tx.direction == "in"
    assert tx.amount_zat == 1_000_000
    assert tx.memo_raw == "AQ1|test|ABCD2345|hello"
    assert tx.block_height == 4752900 and tx.confirmations == 3
    assert tx.seen_at.startswith("2026-")


def test_memo_from_hex_when_no_memostr():
    e = entry("ab" * 32, "receive", 5, memo="AQ1|test|OUT|x")
    del e["memoStr"]
    [tx] = entries_to_ledger([e])
    assert tx.memo_raw == "AQ1|test|OUT|x"


def test_spend_is_out_amount_includes_fee():
    es = [entry("bb" * 32, "send", -2_000_000, address=SHOP, outindex=0,
                memo="AQ1|test|OUT|receipt 12, food", fee_zat=15_000)]
    [tx] = entries_to_ledger(es)
    assert tx.direction == "out"
    assert tx.amount_zat == 2_015_000
    assert tx.memo_raw == "AQ1|test|OUT|receipt 12, food"


def test_self_transfer_is_never_a_donation_but_its_fee_is_spent():
    es = [
        entry("cc" * 32, "send", -100, address=FUND, outindex=1, fee_zat=10_000),
        entry("cc" * 32, "receive", 100, address=FUND, outindex=1),
    ]
    [tx] = entries_to_ledger(es)
    assert (tx.direction, tx.amount_zat) == ("out", 10_000)  # balance = raised - spent stays exact
    # a self-transfer with a donation memo gives the fund no vote weight: it is not an "in" row
    es = [
        entry("cd" * 32, "send", -5 * 10**8, address=FUND, outindex=0, fee_zat=10_000,
              memo="AQ1|test|ABCD2345|"),
        entry("cd" * 32, "receive", 5 * 10**8, address=FUND, outindex=0, memo="AQ1|test|ABCD2345|"),
    ]
    assert [t.direction for t in entries_to_ledger(es)] == ["out"]


def test_unmined_and_expired():
    es = [
        entry("dd" * 32, "receive", 7, height=None, conf=0, status="waiting"),
        entry("ee" * 32, "receive", 9, height=None, conf=0, status="expired"),
    ]
    txs = entries_to_ledger(es)
    assert [t.txid for t in txs] == ["dd" * 32]
    assert txs[0].block_height is None and txs[0].confirmations == 0


class FakeRpc(ZecdRpc):
    def __init__(self, entries, tip=4752910):
        self.entries, self.tip, self.calls = entries, tip, []

    def call(self, method, *params):
        self.calls.append((method, params))
        if method == "getblockcount":
            return self.tip
        if method == "z_listtransactions":
            count, skip = params[0], params[1]
            since = params[3] if len(params) > 3 else None
            es = [e for e in self.entries
                  if since is None or e.get("blockheight") is None or e["blockheight"] >= since]
            return es[skip:skip + count]
        if method == "z_sendmany":
            assert params[1][0]["memo"] == "AQ1|test|OUT|x".encode().hex()
            return "opid-1"
        if method == "z_waitforoperation":
            return {"id": params[0], "finished": True, "status": "success",
                    "result": {"txid": "ff" * 32}}
        raise ZecdError(f"unexpected {method}")


def test_adapter_protocol_and_sync_roundtrip():
    rpc = FakeRpc([
        entry("aa" * 32, "receive", 1_000_000, memo="AQ1|test|ABCD2345|hello", height=4752901),
        entry("bb" * 32, "send", -400_000, address=SHOP, memo="AQ1|test|OUT|food",
              fee_zat=10_000, height=4752905),
    ])
    chain = ZecdChain(rpc)
    assert isinstance(chain, ChainAdapter)
    assert chain.tip_height() == 4752910
    assert len(chain.list_transactions(4752903)) == 1

    from core.models import Campaign
    store = Store(":memory:")
    store.upsert_campaign(Campaign("test", "t", "t", "t", FUND, 10**8, "2026-12-16T00:00:00+00:00"))
    sync(chain, store)
    ins = [t for t in store.list_ledger() if t.direction == "in"]
    outs = [t for t in store.list_ledger() if t.direction == "out"]
    assert ins[0].donor_code == "ABCD2345" and ins[0].campaign_slug == "test"
    assert outs[0].campaign_slug == "test" and outs[0].note == "food"
    store.close()


def test_pagination():
    es = [entry(f"{i:064x}", "receive", 1, height=4752900 + i) for i in range(1203)]
    assert len(ZecdChain(FakeRpc(es)).list_transactions()) == 1203


def test_send_with_memo():
    assert send_with_memo(FakeRpc([]), SHOP, 1000, "AQ1|test|OUT|x") == "ff" * 32


def test_unreachable_raises():
    rpc = ZecdRpc("http://127.0.0.1:9/", "zec", "x", timeout=1)
    with pytest.raises(ZecdError):
        ZecdChain(rpc).tip_height()
