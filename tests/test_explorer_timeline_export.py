"""Explorer links, the campaign timeline and the offline audit (python -m core.audit --from-export)."""

import json
import socket

import pytest
from fastapi.testclient import TestClient

from test_security_web import BAD, NODE, _campaign, _render

from api.backend import Settings
from api.main import create_app
from core import audit as A
from core.chain_mock import MockChain

TPL = "https://testnet.cipherscan.app/tx/{txid}"
GOOD = "a" * 64


# --- explorer links ------------------------------------------------------------------------


def _meta(tmp_path, **kw):
    app = create_app(Settings(chain="mock", db_path=str(tmp_path / "m.sqlite"), **kw), run_sync_loop=False, chain=MockChain())
    with TestClient(app) as c:
        m = c.get("/api/meta").json()
    app.state.backend.store.close()
    return m


def test_meta_has_no_explorer_on_the_demo_chain_unless_set(tmp_path):
    assert _meta(tmp_path)["explorer_tx"] is None  # demo txids exist nowhere
    assert _meta(tmp_path, explorer_tx=TPL)["explorer_tx"] == TPL
    with pytest.raises(ValueError):
        _meta(tmp_path, explorer_tx="javascript:alert({txid})")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_every_real_txid_on_the_page_gets_an_explorer_link(tmp_path):
    data = _campaign()
    data["in"][0]["txid"] = GOOD
    data["out"][0]["txid"] = "c" * 64
    page = "\n".join(_render(tmp_path, "#/c/evil-camp", {
        "/api/meta": {"zec_kzt": None, "network": "testnet", "explorer_tx": TPL},
        "/api/campaigns/evil-camp": data,
    }))
    assert f'href="https://testnet.cipherscan.app/tx/{GOOD}"' in page
    assert 'href="https://testnet.cipherscan.app/tx/' + "c" * 64 + '"' in page
    assert 'rel="noopener noreferrer"' in page
    assert "cipherscan.app/tx/\"" not in page and "tx/%22" not in page  # hostile txids get no link
    for bad in BAD:
        assert bad not in page, bad


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_hostile_explorer_template_is_ignored(tmp_path):
    data = _campaign()
    data["in"][0]["txid"] = GOOD
    for tpl in ("javascript:alert(1)//{txid}", 'https://x.example/"><img src=x>{txid}'):
        page = "\n".join(_render(tmp_path, "#/c/evil-camp", {
            "/api/meta": {"zec_kzt": None, "network": "testnet", "explorer_tx": tpl},
            "/api/campaigns/evil-camp": data,
        }))
        assert "javascript:" not in page
        for bad in BAD:
            assert bad not in page, bad


# --- timeline ------------------------------------------------------------------------------


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_timeline_lists_every_kind_in_block_order_and_escapes(tmp_path):
    data = _campaign()
    page = "\n".join(_render(tmp_path, "#/c/evil-camp/timeline", {
        "/api/meta": {"zec_kzt": None, "network": "testnet"},
        "/api/campaigns/evil-camp": data,
    }))
    assert 'class="timeline"' in page
    for kind in ("donation", "other", "spend", "proposal", "vote", "decision"):
        assert f"tl-{kind}" in page, kind
    for bad in BAD:
        assert bad not in page, bad


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_timeline_of_the_demo_campaign_is_chronological(tmp_path):
    app = create_app(Settings(chain="mock", db_path=str(tmp_path / "t.sqlite"), rate_limit=False),
                     run_sync_loop=False, chain=MockChain())
    with TestClient(app) as c:
        camp, meta = c.get("/api/campaigns/baspana-almaty").json(), c.get("/api/meta").json()
    app.state.backend.store.close()
    page = "\n".join(_render(tmp_path, "#/c/baspana-almaty/timeline",
                             {"/api/meta": meta, "/api/campaigns/baspana-almaty": camp}))
    import re

    tl = page[page.rindex('class="timeline"'):]
    heights = [int(h.replace(",", "")) for h in re.findall(r"block ([\d,]+)</span>", tl)]
    assert len(heights) > 20 and heights == sorted(heights)


# --- offline audit -------------------------------------------------------------------------


def cut_network(monkeypatch):
    """From here on any outgoing connection fails the test."""
    def refuse(*a, **k):
        raise AssertionError("the offline audit opened a network connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


def _export(tmp_path, *extra):
    out = tmp_path / "snap.json"
    assert A.main(["export", "--mock", "--out", str(out), *extra]) == 0
    return out


def test_export_then_verify_with_no_network(tmp_path, capsys, monkeypatch):
    f = _export(tmp_path)
    cut_network(monkeypatch)
    doc = json.loads(f.read_text(encoding="utf-8"))
    assert doc["format"] == A.EXPORT_FORMAT and doc["app"] and len(doc["rows"]) > 30
    assert set(doc["rows"][0]) == {"txid", "direction", "amount_zat", "memo_raw", "block_height", "seen_at"}
    capsys.readouterr()
    assert A.main(["verify", "--from-export", str(f)]) == 0
    out = capsys.readouterr().out
    assert "offline: export of demo (MockChain)" in out and "PASS: 40/40 checks" in out


def test_export_gives_the_same_numbers_as_the_live_audit(tmp_path, capsys):
    f = _export(tmp_path)
    capsys.readouterr()
    A.main(["verify", "--mock"])
    live = capsys.readouterr().out
    A.main(["verify", "--from-export", str(f)])
    offline = capsys.readouterr().out
    pick = lambda s: [ln for ln in s.splitlines() if ln.startswith(("  fund:", "  P", "  baspana"))]  # noqa: E731
    assert pick(live) == pick(offline) and pick(live)


def test_an_edited_export_is_refused(tmp_path, capsys):
    f = _export(tmp_path)
    doc = json.loads(f.read_text(encoding="utf-8"))
    doc["rows"][0]["amount_zat"] += 1
    f.write_text(json.dumps(doc), encoding="utf-8")
    assert A.main(["verify", "--from-export", str(f)]) == 2
    assert "rows_sha256 does not match" in capsys.readouterr().err


def test_rows_that_disagree_with_the_stored_app_answers_fail(tmp_path, capsys):
    f = _export(tmp_path)
    doc = json.loads(f.read_text(encoding="utf-8"))
    i = next(i for i, r in enumerate(doc["rows"]) if r["direction"] == "in" and "|VOTE|" not in r["memo_raw"]
             and r["block_height"] is not None and r["memo_raw"].startswith("AQ1|baspana-almaty|"))
    doc["rows"][i]["amount_zat"] += 1  # an auditor's rows that differ from what the app published
    doc["rows_sha256"] = A.sha256_hex(A.canonical_json(doc["rows"]))
    f.write_text(json.dumps(doc), encoding="utf-8")
    capsys.readouterr()
    assert A.main(["verify", "--from-export", str(f)]) == 1
    assert "FAIL  baspana-almaty: raised" in capsys.readouterr().out


def test_receipt_and_report_work_from_an_export(tmp_path, capsys, monkeypatch):
    f = _export(tmp_path)
    cut_network(monkeypatch)
    capsys.readouterr()
    assert A.main(["receipt", "--from-export", str(f), "EM0XNZNH"]) == 0
    assert json.loads(capsys.readouterr().out)["donor_code"] == "EM0XNZNH"
    assert A.main(["report", "--from-export", str(f), "--out", str(tmp_path / "rep")]) == 0
    assert (tmp_path / "rep" / "SHA256SUMS").is_file()


@pytest.mark.parametrize("junk", [{"format": "other"}, [], {"format": A.EXPORT_FORMAT, "rows": [], "rows_sha256": "x"}])
def test_junk_files_are_refused(tmp_path, junk, capsys):
    f = tmp_path / "j.json"
    f.write_text(json.dumps(junk), encoding="utf-8")
    assert A.main(["verify", "--from-export", str(f)]) == 2
