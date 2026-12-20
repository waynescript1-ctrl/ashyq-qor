"""The buyer program (tools/buyer.py) against a fake HTTP 402 server on 127.0.0.1: it pays only a quote it
checked (cap, address, memo), asks for a new quote on 409 or expiry, never pays twice, and checks the delivered
text against the receipt. No wallet, nothing paid: the payer is a recorder."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api.paidreports import receipt  # noqa: E402
from core import bech32  # noqa: E402
from core import paid_report as pr  # noqa: E402
from core.chain_mock import demo_address  # noqa: E402
from core.zip321 import payment_uri  # noqa: E402
from tools.buyer import BuyerAgent, Failed, Refused, sha256_text  # noqa: E402

SLUG, LANG = "baspana-almaty", "ru"
ADDR = demo_address("buyer-test-service")
OTHER = demo_address("buyer-test-somebody-else")
MAIN_UA = bech32.encode("u", bytes(range(60)), bech32.Encoding.BECH32M)
TEXT = "Кампания baspana-almaty: собрано 0.5 TAZ, выплат 0."


class Fake:
    """A paid-report server in a few lines: what it quotes and how it misbehaves is set per test."""

    def __init__(self, *, amount=pr.PRICE_ZAT, link_address=None, address=ADDR, conflicts=0, expired=0,
                 bad_hash=False, change_terms=False):
        self.amount, self.link_address, self.address = amount, link_address, address
        self.conflicts, self.expired, self.bad_hash, self.change_terms = conflicts, expired, bad_hash, change_terms
        self.by_key: dict[str, dict] = {}
        self.quotes: dict[str, dict] = {}
        self.paid: set[str] = set()
        self.polls_after_pay = 0
        self.posts = 0

    def quote(self, key: str, body: dict) -> tuple[int, dict]:
        self.posts += 1
        if self.conflicts:
            self.conflicts -= 1
            return 409, {"detail": "idempotency_key_reused"}
        if key in self.by_key:
            q = dict(self.by_key[key])
            if self.change_terms:
                q["amount_zat"] += 1
            return 402, q
        n = pr.new_nonce()
        memo = pr.report_memo(body["campaign"], body["lang"], n)
        ttl = 0 if self.expired else 3600
        st = "expired" if self.expired else "quoted"
        if self.expired:
            self.expired -= 1
        q = {"detail": "payment_required", "nonce": n, "amount_zat": self.amount, "address": self.address,
             "memo": memo, "zip321": payment_uri(self.link_address or self.address, self.amount, memo),
             "expires_at": "2026-12-20T12:00:00Z", "expires_in_s": ttl, "status": st, "poll": f"/api/reports/{n}",
             "sample": False, "payable": True}
        self.by_key[key] = q
        self.quotes[n] = q
        return 402, q

    def poll(self, n: str) -> tuple[int, dict, dict]:
        q = self.quotes.get(n)
        if q is None:
            return 404, {"detail": "not_found"}, {}
        if n not in self.paid:
            return 402, q, {}
        self.polls_after_pay += 1
        if self.polls_after_pay == 1:
            return 202, {"nonce": n, "status": "waiting"}, {"Retry-After": "1"}
        v = {"nonce": n, "kind": "report", "campaign": SLUG, "lang": LANG, "status": "delivered",
             "paid_zat": q["amount_zat"], "price_zat": q["amount_zat"], "text": TEXT, "as_of_height": 3_700_000,
             "delivered_at": "2026-12-20T06:30:00Z", "source": "template", "backend": "none"}
        rc = receipt(v)
        if self.bad_hash:
            v["text"] = TEXT + " (changed)"
        return 200, v | {"receipt": rc}, {"X-Report-SHA256": rc["text_sha256"]}


@pytest.fixture
def server():
    started = []

    def start(fake: Fake) -> str:
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # quiet
                pass

            def _send(self, code: int, body: dict, headers: dict | None = None):
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self._send(*fake.quote(self.headers.get("Idempotency-Key", ""), body))

            def do_GET(self):
                self._send(*fake.poll(self.path.rsplit("/", 1)[-1]))

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        started.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}"

    yield start
    for s in started:
        s.shutdown()
        s.server_close()


def agent(url: str, fake: Fake, sent: list, **kw) -> BuyerAgent:
    def pay(address: str, amount: int, memo: str) -> str:
        sent.append((address, amount, memo))
        fake.paid.add(pr.parse_paid_memo(memo)["nonce"])
        return "ab" * 32

    return BuyerAgent(url, cap_zat=kw.pop("cap_zat", pr.PRICE_ZAT), pay=pay, sleep=lambda s: None,
                      log=lambda s: None, **kw)


def test_success_pays_once_polls_and_checks_the_receipt(server):
    fake = Fake()
    sent: list = []
    rec = agent(server(fake), fake, sent).buy(SLUG, LANG)
    assert rec["result"] == "verified" and len(sent) == 1
    address, amount, memo = sent[0]
    assert address == ADDR and amount == pr.PRICE_ZAT and memo == f"AQ1 RPT {SLUG} {LANG} {rec['nonce']}"
    assert rec["receipt"]["text_sha256"] == sha256_text(TEXT) and rec["text"] == TEXT
    assert [p["http"] for p in rec["polls"]] == [202, 200]
    assert rec["explorer"] == "https://testnet.cipherscan.app/tx/" + "ab" * 32


def test_amount_over_the_cap_is_never_paid(server):
    fake = Fake(amount=pr.PRICE_ZAT * 5)
    sent: list = []
    with pytest.raises(Refused, match="above the spending cap"):
        agent(server(fake), fake, sent).buy(SLUG, LANG)
    assert sent == [] and fake.paid == set()


def test_link_to_another_address_is_never_paid(server):
    fake = Fake(link_address=OTHER)
    sent: list = []
    with pytest.raises(Refused, match="not the quoted one"):
        agent(server(fake), fake, sent).buy(SLUG, LANG)
    assert sent == []


def test_mainnet_or_changed_terms_are_never_paid(server):
    for fake, why in ((Fake(address=MAIN_UA), "main"), (Fake(change_terms=True), "other terms")):
        sent: list = []
        with pytest.raises(Refused, match=why):
            agent(server(fake), fake, sent).buy(SLUG, LANG)
        assert sent == []


def test_409_and_expiry_get_a_new_quote_not_a_second_payment(server):
    fake = Fake(conflicts=1, expired=1)
    sent: list = []
    rec = agent(server(fake), fake, sent).buy(SLUG, LANG)
    assert rec["result"] == "verified" and len(sent) == 1
    assert [q["status"] for q in rec["quotes"]] == [409, 402, 402]
    assert len({q["key"] for q in rec["quotes"]}) == 3  # a new key each time
    # out of tries: no payment at all
    fake2 = Fake(conflicts=5)
    sent2: list = []
    with pytest.raises(Failed, match="no usable quote"):
        agent(server(fake2), fake2, sent2).buy(SLUG, LANG)
    assert sent2 == []


def test_a_text_that_does_not_match_the_receipt_fails(server):
    fake = Fake(bad_hash=True)
    sent: list = []
    with pytest.raises(Failed, match="sha256"):
        agent(server(fake), fake, sent).buy(SLUG, LANG)
    assert len(sent) == 1  # paid once, and told so; never a second payment


def test_dry_run_checks_and_pays_nothing(server):
    fake = Fake()
    sent: list = []
    rec = agent(server(fake), fake, sent, dry_run=True).buy(SLUG, LANG)
    assert rec["result"] == "dry_run" and sent == []


def test_the_real_server_answers_with_a_receipt(tmp_path):
    """The 200 of api/paidreports carries the receipt the agent checks."""
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app

    app = create_app(Settings(db_path=":memory:", rate_limit=False), run_sync_loop=False,
                     paid_env={"PAID_REPORTS": "1", "INFERENCE_DATA_DIR": str(tmp_path), "INFERENCE_BACKEND": "none"})
    paid = app.state.paid
    with TestClient(app) as c:
        n = c.post("/api/reports", json={"campaign": "auyl-mektep", "lang": "en"}).json()["nonce"]
        paid.simulate(n)
        for _ in range(4):
            paid.run_once()
        r = c.get(f"/api/reports/{n}")
    assert r.status_code == 200
    b = r.json()
    assert b["receipt"]["nonce"] == n and b["receipt"]["text_sha256"] == sha256_text(b["text"])
    assert r.headers["x-report-sha256"] == b["receipt"]["text_sha256"]


def test_payer_refuses_the_mainnet_watch_port_and_other_hosts():
    from tools.buyer import zecd_payer

    with pytest.raises(Refused, match="18282"):
        zecd_payer("http://127.0.0.1:18282/", "test")
    with pytest.raises(Refused, match="this machine"):
        zecd_payer("http://203.0.113.5:18242/", "test")
    with pytest.raises(Refused, match="testnet only"):
        zecd_payer("http://127.0.0.1:18242/", "main")
