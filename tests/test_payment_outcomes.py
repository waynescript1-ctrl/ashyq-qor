"""Every way a payment to the paid-report service can arrive, and what the service does with it, with no person
in the loop: exact, underpaid then topped up, overpaid, paid again, unknown campaign, a memo that is not an order,
no memo, mined after the quote expired, two orders in one block, two orders in ONE transaction, and a restart:
a new book never delivers again what an earlier book served, and a crash between two deliveries never orders the
first one twice (docs/runs/autopilot-x10-2026-12-20.txt is the same on the public testnet)."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import paid_report as pr  # noqa: E402
from core.chain_zecd import entries_to_ledger, entries_to_payments  # noqa: E402
from core.models import LedgerTx  # noqa: E402
from tools import autopilot as A  # noqa: E402

SLUG = "auyl-mektep"
P = pr.PRICE_ZAT


def tx(n: int, memo: str, amount: int = P, height: int | None = 100, conf: int = 3) -> LedgerTx:
    return LedgerTx(txid=f"{n:064x}", campaign_slug=None, direction="in", amount_zat=amount, memo_raw=memo,
                    donor_code=None, note="", block_height=height, confirmations=conf if height else 0,
                    seen_at="2026-12-20T00:00:00+00:00")


def memo(nonce: str, slug: str = SLUG, lang: str = "ru") -> str:
    return pr.report_memo(slug, lang, nonce) if slug == SLUG else f"AQ1 RPT {slug} {lang} {nonce}"


class Maker:
    def __init__(self, crash_on: int | None = None):
        self.calls: list[tuple[str, str]] = []
        self.crash_on = crash_on

    def __call__(self, slug: str, lang: str) -> dict:
        self.calls.append((slug, lang))
        if self.crash_on is not None and len(self.calls) == self.crash_on:
            raise KeyboardInterrupt  # the process is killed mid-pass (not an error the service catches)
        return {"text": f"report {slug} {lang}", "source": "template"}


def run(book, txs, maker=None, **kw):
    maker = maker or Maker()
    return [(e.kind, e.nonce) for e in pr.process(book, txs, campaigns={SLUG}, make_report=maker, **kw)], maker


def test_each_outcome_once():
    book = pr.empty_book()
    txs = [tx(1, memo("EXACT00001")),
           tx(2, memo("VNDER00001"), 60_000),
           tx(3, memo("XVER000001"), 150_000),
           tx(4, memo("N0CAMPA1GN", "no-such-fund", "en")),
           tx(5, "AQ1 RPT auyl-mektep ru NOT-A-NONCE"),
           tx(6, ""),
           tx(7, "AQ1|auyl-mektep|D|ABCD"),            # a donation memo: not the service's business, not recorded
           tx(8, memo("RATE000001"), height=120),     # mined after its quote expired at block 110
           tx(9, memo("SAME0BK001"), height=130), tx(10, memo("SAME0BK002", lang="en"), height=130)]
    quotes = {"RATE000001": {"expires_height": 110}, "SAME0BK001": {"expires_height": 140}}
    ev, maker = run(book, txs, quotes=quotes)
    kinds = [k for k, _ in ev]
    assert ("paid", "EXACT00001") in ev and ("underpaid", "VNDER00001") in ev and ("overpaid", "XVER000001") in ev
    assert ("unknown_campaign", "N0CAMPA1GN") in ev and ("expired", "RATE000001") in ev
    assert kinds.count("bad_memo") == 1 and kinds.count("no_memo") == 1
    assert sorted(n for k, n in ev if k == "delivered") == ["EXACT00001", "SAME0BK001", "SAME0BK002", "XVER000001"]
    assert len(maker.calls) == 4  # no model order for the underpaid, unknown, expired, bad or empty ones
    r = book["reports"]
    assert r["XVER000001"]["over_zat"] == 50_000 and r["XVER000001"]["status"] == "delivered"
    assert r["RATE000001"]["status"] == "expired" and r["RATE000001"]["paid_zat"] == P
    assert pr.public_view(book, "RATE000001")["expires_height"] == 110
    assert pr.public_view(book, "XVER000001")["over_zat"] == 50_000
    assert book["payments"][f"{5:064x}"]["status"] == "bad_memo" and book["payments"][f"{6:064x}"]["status"] == "no_memo"
    assert f"{7:064x}" not in book["payments"]
    # every TAZ received for an order is revenue, the expired one included; bad/no memo are not orders
    assert pr.books(book)["revenue_zat"] == P + 60_000 + 150_000 + P + P + P + P

    # the next pass: top-up, the same order paid again; nothing read twice
    ev, maker = run(book, txs + [tx(11, memo("VNDER00001"), 40_000, height=131),
                                  tx(12, memo("EXACT00001"), height=131),
                                  tx(13, memo("RATE000001"), height=131)], quotes=quotes)
    assert ev == [("paid", "VNDER00001"), ("duplicate", "EXACT00001"), ("expired", "RATE000001"),
                  ("delivered", "VNDER00001")]
    assert len(maker.calls) == 1


def test_unconfirmed_bad_or_empty_memo_waits_for_a_confirmation():
    book = pr.empty_book()
    ev, _ = run(book, [tx(1, "", height=None), tx(2, "AQ1 RPT x", height=None)])
    assert ev == [] and book["payments"] == {}


def test_a_new_book_does_not_deliver_what_an_older_book_served():
    """The bug: the autopilot opened a new book and delivered four orders paid (and delivered) the day before."""
    old = [tx(1, memo("X0D0000001"), height=90), tx(2, memo("X0D0000002"), height=95), tx(3, "", height=96)]
    first = pr.empty_book()
    assert [k for k, _ in run(first, old)[0]].count("delivered") == 2

    book = pr.empty_book()  # a new book, opened when the wallet is at block 100
    ev, maker = run(book, old, new_book_from=100)
    assert ev == [("before_book", "X0D0000001"), ("before_book", "X0D0000002")] and maker.calls == []
    assert book["start_height"] == 100 and book["reports"] == {}
    ev, maker = run(book, old + [tx(4, memo("NEW0000001"), height=101)], new_book_from=150)
    assert ev == [("paid", "NEW0000001"), ("delivered", "NEW0000001")] and len(maker.calls) == 1
    assert book["start_height"] == 100  # a book keeps the block it started from


def test_an_existing_book_without_a_start_is_read_as_before():
    book = pr.empty_book()
    run(book, [tx(1, memo("X0D0000001"), height=90)])
    ev, maker = run(book, [tx(1, memo("X0D0000001"), height=90), tx(2, memo("X0D0000002"), height=91)],
                    new_book_from=100)
    assert "start_height" not in book and ev == [("paid", "X0D0000002"), ("delivered", "X0D0000002")]


def test_a_restart_between_two_deliveries_orders_nothing_twice(tmp_path):
    path = tmp_path / "book.json"
    txs = [tx(1, memo("F1RST00001")), tx(2, memo("SEC0ND0001", lang="en"))]
    book = pr.load_book(path)
    crash = Maker(crash_on=2)
    with pytest.raises(KeyboardInterrupt):
        pr.process(book, txs, campaigns={SLUG}, make_report=crash, checkpoint=lambda: pr.save_book(path, book))
    on_disk = pr.load_book(path)  # what the restarted service reads
    assert on_disk["reports"]["F1RST00001"]["status"] == "delivered"
    assert on_disk["reports"]["SEC0ND0001"]["status"] == "paid"
    again = Maker()
    ev = pr.process(on_disk, txs, campaigns={SLUG}, make_report=again,
                    checkpoint=lambda: pr.save_book(path, on_disk))
    assert [(e.kind, e.nonce) for e in ev] == [("delivered", "SEC0ND0001")] and again.calls == [(SLUG, "en")]
    ev = pr.process(pr.load_book(path), txs, campaigns={SLUG}, make_report=again)
    assert ev == [] and len(again.calls) == 1  # and a third start: nothing


def _entry(txid, out, amount, memo_text, cat="receive", height=200):
    return {"txid": txid, "category": cat, "pool": "orchard", "outindex": out, "amountZat": amount,
            "memoStr": memo_text, "blockheight": height, "confirmations": 2, "blocktime": 1797750000}


def test_one_transaction_paying_several_orders_is_one_payment_per_output():
    t = "ef" * 32
    es = [_entry(t, 0, P, memo("BATCH00001")), _entry(t, 1, P, memo("BATCH00002", lang="en")),
          _entry(t, 2, 60_000, memo("BATCH00003", lang="kk")), _entry("aa" * 32, 0, P, memo("S1NGHE0001"))]
    assert len(entries_to_ledger(es)) == 2  # the fund's audit: one row per transaction, as before
    rows = entries_to_payments(es)
    assert [r.txid for r in rows] == [f"{t}#o0", f"{t}#o1", f"{t}#o2", "aa" * 32]
    book = pr.empty_book()
    ev, maker = run(book, rows)
    assert sorted(n for k, n in ev if k == "delivered") == ["BATCH00001", "BATCH00002", "S1NGHE0001"]
    assert ("underpaid", "BATCH00003") in ev and len(maker.calls) == 3
    assert book["reports"]["BATCH00001"]["txids"] == [f"{t}#o0"]
    assert run(book, rows)[0] == []  # read once, output by output


def test_a_transaction_with_one_memo_stays_one_row():
    t = "ab" * 32
    es = [_entry(t, 0, P, memo("XNE0000001")), _entry(t, 1, 5000, "")]
    assert [r.txid for r in entries_to_payments(es)] == [t]


def test_the_autopilot_line_names_every_outcome():
    book = pr.empty_book()
    events = pr.process(book, [tx(1, memo("XVER000001"), 150_000), tx(2, ""), tx(3, memo("VNDER00001"), 1)],
                        campaigns={SLUG}, make_report=Maker())
    line = A.order_summary(events, book)
    assert "overpaid XVER000001 tx 000000000000: 150000 zat, 50000 over the price" in line
    assert "no_memo - tx" in line and "underpaid VNDER00001" in line and "XVER000001 tx 000000000000: text template" in line
    assert A.book_line({"start_height": 7, "price_zat": 10}) == ", book starts after block 7, price 10 zat"
    assert A.book_line(pr.empty_book()).startswith(", new book")
    assert A.book_line(book) == ""


def test_committed_testnet_run_shows_every_outcome_and_no_redelivery():
    import re

    text = (ROOT / "docs" / "runs" / "autopilot-x10-2026-12-20.txt").read_text(encoding="utf-8")
    links = set(re.findall(r"https://testnet\.cipherscan\.app/tx/([0-9a-f]{64})", text))
    assert len(links) == 15
    for kind in ("underpaid 8QWAC64CN0", "overpaid DFYBVNGMGF", "duplicate X93ZB2D926", "unknown_campaign 2CVRABH4M9",
                 "expired HCJ9XWYHPK", "bad_memo -", "no_memo -", "before_book 7", "before_book 17"):
        assert f"{kind}" in text, kind
    delivered = sum(int(n) for n in re.findall(r"orders   ok   model overpay: delivered (\d+)", text))
    assert delivered == 86  # 6 + 80 reports, each once: the restart (phase 2) delivered only the 3 new orders
    assert "upstream_unavailable" in text and "18282" not in text
    assert not re.search(r"(?i)password|secret|api[_-]?key|seed", text)
