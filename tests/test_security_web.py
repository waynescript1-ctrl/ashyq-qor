"""Security review of the public page (web/): stored XSS from memos and fund texts, CSP fitness, URL leaks.

Memos are written by anyone who sends coins to the fund and are public to every viewing-key holder,
so every string from the API is treated as hostile here.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
NODE = shutil.which("node")

P = "<img src=x onerror=alert(1)>"
A = '"><svg onload=alert(2)>'
Q = "' onmouseover='alert(3)"
BAD = ("<img src=x", "<svg onload", "onmouseover='alert", 'onmouseover="alert')


def _campaign(slug="evil-camp"):
    tx_in = {"txid": A + "00000000000000", "campaign_slug": slug, "direction": "in", "amount_zat": 5,
             "memo_raw": "AQ1|x|AAAAAAAA|" + P, "donor_code": Q + "AAAA", "note": P, "block_height": 1,
             "confirmations": 1, "seen_at": P, "kind": "donation"}
    tx_other = dict(tx_in, kind="other", note=A, txid="b" * 64)
    tx_out = dict(tx_in, direction="out", memo_raw="AQ1|x|OUT|P1|" + P, note=P, txid=A + "11111111111111",
                  donor_code=None, kind="spend")
    proposal = {
        "proposal": {"id": 1, "campaign_slug": slug, "title_kk": P, "title_ru": P, "title_en": P + A,
                     "amount_zat": 7, "recipient": A + Q, "deadline_height": 10, "created_at": "",
                     "digest": A + "0123456789abcdef"},
        "status": "open" + A, "blocks_left": 3, "tip_height": 7, "yes_zat": 1, "no_zat": 1, "yes_voters": 1,
        "no_voters": 1, "eligible_zat": 3,
        "votes": [{"txid": A, "donor_code": Q, "choice": "yes", "level": 1, "block_height": 1, "weight_zat": 1,
                   "status": A, "proposal_id": 1}],
        "spends": [{"txid": A, "amount_zat": 1, "block_height": 2, "confirmations": 1, "note": P, "flag": A}],
        "spent_zat": 0, "flags": [A, "over_amount"], "anchor": None,
    }
    camp = {"slug": slug, "title_kk": P, "title_ru": P, "title_en": P + A, "address": A, "goal_zat": 100,
            "created_at": ""}
    return {
        "campaign": camp, "raised_zat": 5, "spent_zat": 5, "balance_zat": 0, "pending_in_zat": 0,
        "pending_out_zat": 0, "votes_zat": 0, "in": [tx_in, tx_other], "out": [tx_out], "proposals": [proposal],
        "viewing_key": P + A, "viewing_key_birthday": A, "tip_height": 7,
    }


def _render(tmp_path, hash_, payload) -> list[str]:
    f = tmp_path / "payload.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(WEB), str(f), hash_],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["html"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_campaign_page_escapes_hostile_api_strings(tmp_path):
    html = _render(tmp_path, "#/c/evil-camp", {
        "/api/meta": {"zec_kzt": None, "network": "testnet"},
        "/api/campaigns/evil-camp": _campaign(),
    })
    page = "\n".join(html)
    assert "evil-camp" in page or "&lt;img" in page, "the campaign page did not render"
    for bad in BAD:
        assert bad not in page, bad


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_campaign_list_escapes_hostile_api_strings(tmp_path):
    camp = _campaign()["campaign"] | {"slug": 'x"><img src=x onerror=alert(4)>'}
    html = _render(tmp_path, "#/", {
        "/api/meta": {"zec_kzt": None, "network": "testnet"},
        "/api/campaigns": [{"campaign": camp, "raised_zat": 1, "spent_zat": 0, "balance_zat": 1, "pending_in_zat": 0,
                            "donations": P, "spends": A, "in_amounts": [1], "out_amounts": [],
                            "proposals": 0, "proposals_open": 0}],
    })
    page = "\n".join(html)
    assert "camp-list" in page
    for bad in BAD:
        assert bad not in page, bad


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_anchor_rows_are_labelled_not_shown_as_raw_hashes(tmp_path):
    """A proposal anchor (fund pays itself) is labelled as such; a hostile anchor-looking memo is escaped."""
    data = _campaign()
    digest = "874c7df694f1696b8071221809b0a35ccb992a01156bba5be27d41b8a1d1c809"
    anchor = dict(data["out"][0], kind="anchor", memo_raw=f"AQ1|evil-camp|PROP|P2|{digest}",
                  note=f"P2 sha256 {digest}", txid="c" * 64)
    hostile = dict(anchor, memo_raw="AQ1|x|PROP|P3|" + P, note=P, txid="d" * 64)
    data["out"] = [anchor, hostile]
    page = "\n".join(_render(tmp_path, "#/c/evil-camp", {
        "/api/meta": {"zec_kzt": None, "network": "testnet"},
        "/api/campaigns/evil-camp": data,
    }))
    assert 'data-goto-prop="2"' in page
    assert digest not in page and digest[:12] in page
    for bad in BAD:
        assert bad not in page, bad


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_audit_page_escapes_hostile_report(tmp_path):
    """The report manifest and file come from the app: every string is escaped on the audit page."""
    manifest = {"month": A, "months": [P, A], "from_height": 1, "as_of_height": 2, "network": P,
                "files": {"report.csv": {"sha256": A, "bytes": 1}, "report.json": {"sha256": P, "bytes": 2}},
                "command": "python -m core.audit " + P}
    doc = {"period": {"fund": {"in_zat": 1, "out_zat": 1, "rows": 1}}, "closing": {"fund": {"balance_zat": 0}}}
    page = "\n".join(_render(tmp_path, "#/audit", {
        "/api/meta": {"zec_kzt": None, "network": "testnet", "chain": "mock", "viewing_key_birthday": A},
        "/api/report": manifest, "/api/report/report.json": doc, "/api/campaigns": [],
    }))
    assert "rep-month" in page and "rc-form" in page, "the audit page did not render"
    for bad in BAD:
        assert bad not in page, bad


def test_page_works_under_strict_csp():
    """No inline <script>, no inline event handlers, no style="" (style-src 'self' would drop them)."""
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", index)
    assert not re.search(r"\son[a-z]+\s*=", index)
    for name in ("index.html", "app.js"):
        text = (WEB / name).read_text(encoding="utf-8")
        assert not re.search(r"""\sstyle\s*=\s*["'$]""", text), name
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert "eval(" not in app and "new Function" not in app and "document.write" not in app


def test_donor_codes_and_payment_links_stay_out_of_urls():
    """Codes in a path or query end up in proxy logs, browser history and Referer headers."""
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert "/api/lookup/${" not in app
    assert "/api/voting/${" not in app
    assert "qr.svg?data=" not in app
    assert "/api/lookup" in app and "/api/voting" in app


def test_t_fallback_escapes_unknown_keys():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    body = app.split("function t(key, vars)", 1)[1].split("\n  }", 1)[0]
    assert "esc(key)" in body


def test_find_input_fits_a_pasted_vote_key():
    # a 16-character vote key (or one with dashes) must not be cut short, or the "that is your vote key" hint never fires
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "web" / "app.js").read_text(encoding="utf-8")
    import re
    m = re.search(r'id="code-in"[^>]*maxlength="(\d+)"', js)
    assert m and int(m.group(1)) >= 19
