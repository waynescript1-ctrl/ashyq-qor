"""core/audit.py: totals and tallies from chain rows only, reports that reproduce byte for byte, receipts."""

import csv
import io
import json
from dataclasses import replace

import pytest

from core import audit as A
from core.auditor import AuditorError, docker_run_args, read_ufvk, wait_synced
from core.chain_mock import DEMO_CAMPAIGNS, DEMO_TIP, MockChain, demo_voter_code
from core.chain_zecd import ZecdError
from core.memo import donation_memo

SLUGS = [c.slug for c in DEMO_CAMPAIGNS]


def run(chain=None, as_of=None):
    chain = chain or MockChain()
    return A.audit(chain.list_transactions(), SLUGS, chain.proposals, as_of or chain.tip_height())


def test_demo_chain_passes_every_invariant():
    a = run()
    assert a.ok, [c for c in a.checks if not c[1]]
    assert a.fund.balance_zat == a.fund.raised_zat - a.fund.spent_zat
    assert {pid: t["status"] for pid, t in a.tallies.items()} == {1: "approved", 2: "open", 3: "rejected"}


def test_totals_match_the_app_store(seeded):
    from core.sync import sync

    store, chain = seeded
    sync(chain, store)
    a = run(chain)
    for slug in SLUGS:
        st = store.totals(slug)
        mine = a.campaigns[slug]
        assert (mine.raised_zat, mine.spent_zat, mine.balance_zat, mine.donations, mine.votes_zat) == (
            st["raised_zat"], st["spent_zat"], st["balance_zat"], st["donations"], st["votes_zat"])
    assert a.fund.raised_zat == store.totals()["raised_zat"]


def test_verify_cli_passes_on_demo(capsys):
    assert A.main(["verify", "--mock"]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and out.strip().endswith("checks") and "PASS:" in out


def test_compare_catches_a_tampered_app():
    a = run()
    summaries, props = A.inprocess_snapshot(SLUGS)
    assert all(ok for _, ok, _ in A.compare_with_api(a, summaries, props))
    summaries["baspana-almaty"]["raised_zat"] += 1
    summaries["auyl-mektep"]["in"] = [t for t in summaries["auyl-mektep"]["in"] if t["block_height"] is None][:1] + [t for t in summaries["auyl-mektep"]["in"] if t["block_height"] is not None][1:]  # a hidden donation
    props[0]["yes_zat"] -= 5
    bad = [name for name, ok, _ in A.compare_with_api(a, summaries, props) if not ok]
    assert "baspana-almaty: raised" in bad and "auyl-mektep: same rows" in bad and "P1: yes" in bad


def test_rows_above_as_of_are_pending():
    full, early = run(), run(as_of=DEMO_TIP - 60)
    assert early.fund.raised_zat < full.fund.raised_zat
    assert all(r.block_height is None or r.block_height <= DEMO_TIP - 60 for r in early.rows)


def test_report_is_deterministic_and_hashed():
    f1 = A.report_files(run())
    f2 = A.report_files(run())
    assert f1 == f2
    sums = f1["SHA256SUMS"].decode().splitlines()
    assert sums == [f"{A.sha256_hex(f1[n])}  {n}" for n in ("report.csv", "report.json")]
    doc = json.loads(f1["report.json"])
    assert doc["format"] == A.REPORT_FORMAT and doc["as_of_height"] == DEMO_TIP
    rows = list(csv.DictReader(io.StringIO(f1["report.csv"].decode())))
    assert len(rows) == doc["rows"] and [int(r["block_height"]) for r in rows] == sorted(int(r["block_height"]) for r in rows)


def test_report_neutralises_spreadsheet_formulas():
    chain = MockChain()
    chain.add_tx("in", 1000, "=HYPERLINK(\"http://x\",\"click\")", mined=True)
    chain.add_tx("in", 1000, "@SUM(A1)", mined=True)
    rows = list(csv.reader(io.StringIO(A.report_csv(run(chain)).decode())))
    memos = [r[A.CSV_COLUMNS.index("memo")] for r in rows[1:]]
    assert "'=HYPERLINK(\"http://x\",\"click\")" in memos and "'@SUM(A1)" in memos
    assert not any(cell.startswith(("=", "+", "@")) for r in rows for cell in r)


def test_month_heights_and_period():
    a = run()
    lo, hi = A.month_heights(a.rows, "2026-12")
    assert lo <= hi <= DEMO_TIP
    assert A.month_heights(a.rows, "2025-01") is None


def test_receipt_proves_inclusion_and_vote():
    a = run()
    code = demo_voter_code("dana")
    r = A.receipt(a, code)
    assert r["donor_code"] == code and r["donations"][0]["in_total"]
    p1 = next(p for p in r["proposals"] if p["id"] == 1)
    assert p1["counted_as"] == "yes" and p1["counted_weight_zat"] == 100_000_000
    assert [v["status"] for v in p1["votes"]] == ["replaced", "counted"]  # she changed her mind
    body = {k: v for k, v in r.items() if k != "sha256"}
    assert r["sha256"] == A.sha256_hex(A.canonical_json(body))


def test_receipt_unknown_or_malformed_code_is_none():
    a = run()
    assert A.receipt(a, "ZZZZZZZZ") is None
    assert A.receipt(a, "<script>") is None


def test_receipt_shows_pending_gift_not_in_total():
    chain = MockChain()
    chain.add_tx("in", 5000, donation_memo("auyl-mektep", "PPPPPPPP"))
    r = A.receipt(run(chain), "PPPPPPPP")
    assert r["donations"][0]["in_total"] is False


# --- the throwaway auditor wallet (no docker needed for these) -------------------------


def test_read_ufvk_refuses_non_viewing_keys(tmp_path):
    with pytest.raises(AuditorError):
        read_ufvk("abandon " * 23 + "art")
    with pytest.raises(AuditorError):
        read_ufvk("secret-extended-key-test1qqqq")
    f = tmp_path / "k.txt"
    f.write_text("uviewtest1abc\n", encoding="ascii")
    assert read_ufvk(str(f)) == "uviewtest1abc"
    assert read_ufvk(" uviewtest1 abc ") == "uviewtest1abc"


def test_throwaway_container_is_local_and_read_only(tmp_path):
    args = docker_run_args("aq-audit-x", 40123, tmp_path, "pw", "zecrocks")
    assert "127.0.0.1:40123:18252" in args
    assert all(v.endswith(":ro") for i, v in enumerate(args) if args[i - 1] == "-v")
    assert "--rm" in args


def test_wait_synced_waits_for_a_calm_tip():
    heights = iter([None, 100, 5000, 9000, 9001, 9001, 9002, 9002])

    class Fake:
        def tip_height(self):
            h = next(heights)
            if h is None:
                raise ZecdError("starting")
            return h

    t = [0.0]
    assert wait_synced(Fake(), 50, 100, poll=1, log=lambda *_: None, clock=lambda: t[0],
                       sleep=lambda s: t.__setitem__(0, t[0] + s)) == 9002


def test_wait_synced_times_out():
    class Stuck:
        def tip_height(self):
            raise ZecdError("down")

    t = [0.0]
    with pytest.raises(AuditorError):
        wait_synced(Stuck(), 1, 10, poll=1, log=lambda *_: None, clock=lambda: t[0],
                    sleep=lambda s: t.__setitem__(0, t[0] + s))


def test_classification_ignores_what_the_adapter_claims():
    chain = MockChain()
    rows = [replace(t, campaign_slug="auyl-mektep", kind="donation") for t in chain.list_transactions()]
    a = A.audit(rows, SLUGS, chain.proposals, chain.tip_height())
    assert a.campaigns["auyl-mektep"].raised_zat == run().campaigns["auyl-mektep"].raised_zat


def test_address_checks_use_the_auditors_wallet():
    class Rpc:
        def call(self, method, addr):
            assert method == "z_validateaddress"
            return {"isvalid": True, "ismine": addr == "utest1mine"}

    class Chain:
        rpc = Rpc()

    lines = A.address_checks(Chain(), {"a": "utest1mine", "b": "utest1other"})
    assert [(n, ok) for n, ok, _ in lines] == [("a: address belongs to the viewing key", True),
                                              ("b: address belongs to the viewing key", False)]
    assert A.address_checks(MockChain(), {"a": "x"}) == []  # no wallet to ask: no claim


def test_address_check_reports_an_old_zecd():
    class Rpc:
        def call(self, *_):
            raise ZecdError("Method not found")

    class Chain:
        rpc = Rpc()

    [(name, ok, detail)] = A.address_checks(Chain(), {"a": "utest1x"})
    assert not ok and "cannot check" in detail


def test_fingerprint_ignores_whitespace():
    assert A.ufvk_fingerprint("uviewtest1 abc\n") == A.ufvk_fingerprint("uviewtest1abc") == A.sha256_hex(b"uviewtest1abc")


def test_report_links_every_txid_to_the_explorer_of_its_network():
    from core.explorer import tx_template, tx_url

    a = run()
    test = list(csv.DictReader(io.StringIO(A.report_csv(a, 0, "testnet").decode())))
    assert test and all(r["explorer"] == f"https://testnet.cipherscan.app/tx/{r['txid']}" for r in test)
    demo = list(csv.DictReader(io.StringIO(A.report_csv(a, 0, "demo (MockChain)").decode())))
    assert all(r["explorer"] == "" for r in demo)  # demo txids exist nowhere: no link
    assert json.loads(A.report_files(a, 0, "mainnet")["report.json"])["explorer_tx"] == "https://cipherscan.app/tx/{txid}"
    assert tx_template("regtest") is None and tx_template("testnet", "off") is None
    assert tx_url("not-a-txid", tx_template("testnet")) == ""
    assert tx_url("<script>", "https://x.example/tx/{txid}") == ""
    for bad in ("http://x.example/{txid}", "https://x.example/tx/", "javascript:{txid}"):
        try:
            tx_template("testnet", bad)
        except ValueError:
            continue
        raise AssertionError(bad)


# --- the "text pinned on chain" line follows REQUIRE_ANCHOR -------------------------------------


def _without_anchors(chain):
    from core.memo import parse_memo

    return [t for t in chain.list_transactions() if parse_memo(t.memo_raw).kind != "anchor"]


def _pinned_lines(a):
    return {name: (ok, detail) for name, ok, detail in a.checks if name.endswith("text pinned on chain")}


def test_missing_anchor_is_a_flag_not_a_failure_by_default():
    chain = MockChain()
    a = A.audit(_without_anchors(chain), SLUGS, chain.proposals, chain.tip_height())
    lines = _pinned_lines(a)
    assert lines and all(ok and detail.startswith("WARNING no anchor") for ok, detail in lines.values())
    assert a.ok, [c for c in a.checks if not c[1]]
    assert all("not_anchored" in t["flags"] for t in a.tallies.values())


def test_missing_anchor_fails_when_anchors_are_required():
    chain = MockChain()
    a = A.audit(_without_anchors(chain), SLUGS, chain.proposals, chain.tip_height(), require_anchor=True)
    assert not a.ok
    assert all(not ok and "required" in detail for ok, detail in _pinned_lines(a).values())


@pytest.mark.parametrize("required", [False, True])
def test_anchor_for_another_text_always_fails(required):
    chain = MockChain()
    props = [replace(p, title_en=p.title_en + " (edited after the votes)") for p in chain.proposals]
    a = A.audit(chain.list_transactions(), SLUGS, props, chain.tip_height(), require_anchor=required)
    lines = _pinned_lines(a)
    assert lines and all(not ok and "does not match" in detail for ok, detail in lines.values())
    assert not a.ok
