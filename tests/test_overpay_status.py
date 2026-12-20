"""python -m tools overpay-status: one probe through core.inference._overpay_backend, written to
docs/runs/overpay-status.json and shown on #/ai; no network here (the HTTP layer or the backend is replaced), and
the key is never printed or written."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from core import autoreload as ar
from core import inference as inf
from tools import overpay_status as S

ROOT = Path(__file__).resolve().parent.parent
KEY = "sk_live_" + "Q7" * 20  # a made-up key: must appear nowhere but the Authorization header
NODE = shutil.which("node")


def _overpay_rejects_everything(monkeypatch, seen: list) -> None:
    """Overpay as it answered on 20 Dec 2026: every order rejected with upstream_unavailable, 0 cents."""
    def fake(opener, url, key, timeout, body=None, headers=None):
        seen.append({"url": url, "key": key, "body": body, "headers": headers})
        n = len(seen)
        return {"data": {"id": f"ord-{n}", "fulfillment_status": "rejected", "captured_cents": 0,
                         "rejection": {"reason_code": "upstream_unavailable",
                                       "message": "The model provider could not serve this request"}}}

    monkeypatch.setattr(inf, "_json_request", fake)


def test_rejected_probe_is_written_as_it_is(monkeypatch, tmp_path, capsys):
    seen: list = []
    _overpay_rejects_everything(monkeypatch, seen)
    monkeypatch.setattr(ar, "read_key", lambda name, root=None: KEY)
    monkeypatch.delenv("OVERPAY_MODELS", raising=False)
    monkeypatch.delenv("OVERPAY_MODEL", raising=False)
    out = tmp_path / "overpay-status.json"
    assert S.main(["--out", str(out)]) == 1
    shown = capsys.readouterr().out
    text = out.read_text(encoding="utf-8")
    assert KEY not in shown and KEY not in text
    assert all(s["key"] == KEY for s in seen)  # the real backend code ran and sent the key in the header only
    assert all(KEY not in json.dumps(s["body"]) for s in seen)
    d = json.loads(text)
    assert d["outcome"] == "rejected" and d["model"] is None
    assert d["models_tried"] == list(inf.OVERPAY_MODELS)
    assert {a["reason_code"] for a in d["attempts"]} == {"upstream_unavailable"} == set(d["reason_codes"])
    assert d["charged_cents"] == 0
    assert d["answer"] == "Overpay rejected: upstream_unavailable on 5 models, 0 cents charged"
    assert d["history"][0]["outcome"] == "rejected"
    assert "rejected" in shown and "0 cents" in shown


class _Delivers:
    name, why, remote = "overpay", "fake", True

    def call(self, prompt):
        assert "python -m core.audit verify" in prompt  # the fixed public sentence went out
        return ("Reworded.", {"model": "deepseek/deepseek-chat", "charged_cents": 0.4761, "order_id": "o-9",
                              "rejections": [{"model": "openai/gpt-5-mini", "reason_code": "upstream_unavailable",
                                              "order_id": "o-8", "charged_cents": 0.0}]})


def test_delivered_probe_and_history(tmp_path, capsys):
    out = tmp_path / "s.json"
    for _ in range(S.HISTORY + 3):
        assert S.main(["--out", str(out)], backend=_Delivers()) == 0
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["outcome"] == "delivered" and d["model"] == "deepseek/deepseek-chat" and d["answer"] == "Reworded."
    assert d["charged_cents"] == 0.4761 and [a["outcome"] for a in d["attempts"]] == ["rejected", "delivered"]
    assert len(d["history"]) == S.HISTORY
    assert S.main(["--out", str(out), "--check"]) == 0
    assert "delivered on deepseek/deepseek-chat" in capsys.readouterr().out


def test_transport_error_keeps_only_the_type(tmp_path):
    class Broken:
        name, why, remote = "overpay", "x", True

        def call(self, prompt):
            raise ConnectionError("POST https://overpay.com Authorization: Bearer " + KEY)

    out = tmp_path / "s.json"
    assert S.main(["--out", str(out)], backend=Broken()) == 1
    text = out.read_text(encoding="utf-8")
    assert KEY not in text and json.loads(text)["answer"] == "ConnectionError before any answer"


def test_no_key_writes_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ar, "read_key", lambda name, root=None: "")
    monkeypatch.delenv("OVERPAY_API_KEY", raising=False)
    out = tmp_path / "s.json"
    assert S.main(["--out", str(out)]) == 2
    assert not out.exists() and "no Overpay key" in capsys.readouterr().out


def test_write_refuses_a_key_in_the_file(tmp_path):
    with pytest.raises(RuntimeError):
        S.write({"probed_at": "t", "outcome": "error", "answer": "leak " + KEY}, tmp_path / "s.json", KEY)
    assert not (tmp_path / "s.json").exists()


def test_committed_status_is_a_real_probe():
    """The last probe (20 Dec 2026, 17:15 UTC) delivered; the two before it are the outage, kept in the history."""
    d = json.loads(S.OUT.read_text(encoding="utf-8"))
    assert d["service"] == "Overpay AI Inference" and d["probed_at"].startswith("2026-12-20")
    assert d["outcome"] == "delivered" and d["model"] == inf.OVERPAY_MODELS[0] and d["charged_cents"] == 0.5176
    assert d["reason_codes"] == [] and len(d["attempts"]) == 1
    assert all(len(a["order_id"]) >= 8 for a in d["attempts"])
    earlier = d["history"][1:]
    assert earlier and all(h["outcome"] == "rejected" and h["reason_codes"] == ["upstream_unavailable"]
                           and h["charged_cents"] == 0 for h in earlier)


def test_api_serves_only_the_listed_fields(tmp_path):
    from api.main import overpay_status_page

    f = tmp_path / "s.json"
    f.write_text(json.dumps({"probed_at": "2026-12-20T06:42:01Z", "outcome": "rejected", "answer": "a",
                             "attempts": [{"model": "m", "outcome": "rejected", "idempotency_key": "k"}],
                             "secret": "x"}), encoding="utf-8")
    d = overpay_status_page(f)
    assert "secret" not in d and "idempotency_key" not in d["attempts"][0]
    assert overpay_status_page(tmp_path / "none.json") is None


def test_api_route_and_snapshot(tmp_path):
    from fastapi.testclient import TestClient

    from api.backend import Settings
    from api.main import create_app
    from tools import snapshot

    with TestClient(create_app(Settings(db_path=":memory:", chain="mock", rate_limit=False), run_sync_loop=False,
                               paid_env={})) as c:
        r = c.get("/api/overpay-status")
    assert r.status_code == 200 and r.json()["outcome"] == "delivered"
    data = snapshot.build(tmp_path / "s", "replay")
    assert json.loads(data["/api/overpay-status"]["body"]) == r.json()


EVIL = "<img src=x onerror=alert(1)>"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("lang, head", [("en", "Overpay: last check"), ("ru", "Overpay: последняя проверка"),
                                        ("kk", "Overpay: соңғы тексеру")])
def test_page_shows_the_last_probe(tmp_path, lang, head):
    from api.main import overpay_status_page

    probe = overpay_status_page()
    probe["attempts"][0]["model"] = EVIL
    payload = {"/api/meta": {"network": "testnet"}, "/api/paid-reports/offer": {"enabled": False, "why_off": "off"},
               "/api/overpay-status": probe}
    f = tmp_path / "p.json"
    f.write_text(json.dumps(payload), encoding="utf-8")
    out = subprocess.run([NODE, str(ROOT / "tests" / "web_render_harness.js"), str(ROOT / "web"), str(f), "#/ai", lang],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    html = "\n".join(json.loads(out.stdout)["html"])
    assert head in html and "python -m tools overpay-status" in html
    assert EVIL not in html and "&lt;img" in html
