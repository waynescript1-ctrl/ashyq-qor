"""The "Brief a proposal" option on the AI page (#/ai in web/app.js), driven in Node by tests/ai_page_harness.js:
the proposal list, the quote body, the brief's view (summary plus verbatim facts), and the texts in kk/ru/en."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import paid_report as pr  # noqa: E402

NODE = shutil.which("node")
SLUG = "baspana-almaty"
NONCE = "AB12CD34EF"
X = "<img src=x onerror=alert(1)>"
CAMPS = [{"campaign": {"slug": SLUG, "title_kk": "Баспана", "title_ru": "Баспана", "title_en": "Shelter",
                       "address": "x", "goal_zat": 1}, "raised_zat": 0, "spent_zat": 0, "balance_zat": 0,
          "pending_in_zat": 0, "donations": 0, "spends": 0, "in_amounts": [], "out_amounts": [], "proposals": 1,
          "proposals_open": 1}]
PROPS = [{"proposal": {"id": 2, "campaign_slug": SLUG, "title_kk": "Екпе", "title_ru": "Прививки",
                       "title_en": "Vaccines " + X}, "status": "open"}]
OFFER = {"enabled": True, "demo": True, "price_zat": 100_000, "cap_reached": False, "min_conf": 1,
         "kinds": ["report", "brief"]}
QUOTE = {"nonce": NONCE, "campaign": SLUG, "lang": "en", "amount_zat": 100_000, "address": "utest1demo",
         "memo": f"AQ1 BRF {SLUG}:P2 en {NONCE}", "uri": "zcash:utest1demo?amount=0.001&memo=QVEx", "demo": True,
         "expires_in_s": 3600, "min_conf": 1, "kind": "brief", "proposal": 2}
TEXT = ("In short: P2 asks for 1.1 ZEC. " + X + "\n\nRecipient: Dostar clinic " + X
        + "\nCheck it yourself:\n  recount: python -m core.governance proposals.json")
DELIVERED = {"nonce": NONCE, "status": "delivered", "campaign": SLUG, "lang": "en", "kind": "brief", "proposal": 2,
             "text": TEXT, "source": "model", "backend": "overpay", "note": "guard passed", "as_of_height": 3_150_120,
             "charged_cents": 0.41, "demo": True, "confirmations": 1, "needs_confirmations": 1}


def drive(tmp_path, payload, lang="en"):
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "ai_page_harness.js"), str(ROOT / "web"), str(f), lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_page_offers_briefs_and_sends_the_proposal(tmp_path):
    r = drive(tmp_path, {
        "/api/meta": {"network": "testnet", "chain": "mock"}, "/api/paid-reports/offer": OFFER,
        "/api/campaigns": CAMPS, "/api/proposals": PROPS, "/api/paid-reports/books": {"reports": 0, "delivered": 0},
        "/api/paid-reports/quote": QUOTE, "/api/paid-reports/status": {"__seq": [DELIVERED]},
        "__campaign": f"{SLUG}:P2", "__lang": "en", "__steps": ["submit", "poll"],
    })
    page = "\n".join(r["html"])
    assert '<optgroup label="Brief a proposal (before you vote)">' in page
    assert f'<option value="{SLUG}:P2">P2 · Vaccines &lt;img' in page and "Same price." in page
    assert "Pay for the brief: P2, Shelter, English" in page and QUOTE["memo"] in page
    body = [json.loads(s["body"]) for s in r["sent"] if s["url"] == "/api/paid-reports/quote"]
    assert body == [{"campaign": SLUG, "lang": "en", "proposal": 2}]
    assert "Brief: P2 «Vaccines &lt;img" in page and "Facts as computed, not reworded" in page
    assert '<p class="ai-text" lang="en">In short: P2 asks for 1.1 ZEC.' in page
    assert "<li>Recipient: Dostar clinic &lt;img" in page
    assert "<li><code>recount: python -m core.governance proposals.json</code></li>" in page
    assert "<img src=x" not in page  # every API string is escaped
    assert r["polling"] is False


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_report_quote_is_unchanged_and_no_proposals_means_no_group(tmp_path):
    r = drive(tmp_path, {
        "/api/meta": {}, "/api/paid-reports/offer": OFFER, "/api/campaigns": CAMPS, "/api/proposals": [],
        "/api/paid-reports/books": {"reports": 0, "delivered": 0},
        "/api/paid-reports/quote": dict(QUOTE, kind="report", memo=f"AQ1 RPT {SLUG} ru {NONCE}", proposal=None),
        "/api/paid-reports/status": {"nonce": NONCE, "status": "unknown_proposal", "demo": True},
        "__campaign": SLUG, "__steps": ["submit", "poll"],
    }, lang="ru")
    page = "\n".join(r["html"])
    assert "<optgroup" not in page and "Отчёт по сбору или справка по предложению" in page
    body = [json.loads(s["body"]) for s in r["sent"] if s["url"] == "/api/paid-reports/quote"]
    assert body == [{"campaign": SLUG, "lang": "ru"}]
    assert any("предложения, которого нет" in x for x in r["texts"]) and r["polling"] is False


def test_brief_texts_exist_in_every_language():
    from tools.i18n_check import parse_web_i18n

    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    table = parse_web_i18n((ROOT / "web" / "i18n.js").read_text(encoding="utf-8"))
    keys = set(re.findall(r't\("(ai_(?:brief|pay_brief|st_unknown_p)[a-z_]*)"', app))
    assert keys >= {"ai_brief_group", "ai_brief_opt", "ai_brief_lead", "ai_pay_brief_h", "ai_brief_h",
                    "ai_brief_facts", "ai_st_unknown_p"}
    for lang in pr.LANGS:
        assert all(table[lang].get(k) for k in keys), lang
