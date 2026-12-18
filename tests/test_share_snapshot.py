"""tools share (dry run only: nothing is started or published) and tools snapshot (static fallback)."""

import hashlib
import json
import re

import pytest

from tools import share, snapshot
from tools.__main__ import main as tools_main


def test_share_dry_run_prints_the_tunnel_command_and_starts_nothing(capsys, monkeypatch):
    monkeypatch.setattr(share.subprocess, "Popen", lambda *a, **k: pytest.fail("a process was started"))
    assert tools_main(["share", "--dry-run", "--port", "9123"]) == 0
    out = capsys.readouterr().out
    assert "tunnel --url http://127.0.0.1:9123" in out and "cloudflared" in out
    assert "not run without --yes-publish" in out and "nothing started" in out


def test_share_env_is_public_demo_bound_to_loopback(tmp_path):
    env = share.demo_env(tmp_path / "d.sqlite", "mock", 8787)
    assert env["PUBLIC_DEMO"] == "1" and env["HOST"] == "127.0.0.1" and env["MOCK_AUTOPAY"] == ""
    assert share.tunnel_command(8787, "cf") == ["cf", "tunnel", "--url", "http://127.0.0.1:8787"]


def test_share_publish_needs_the_explicit_flag(capsys):
    # the tunnel exists only behind --yes-publish; the flag is documented in the module and the warning is loud
    assert "--yes-publish" in share.__doc__ and "exposes the demo to the whole internet" in share.WARNING


@pytest.fixture(scope="module")
def snap(tmp_path_factory):
    out = tmp_path_factory.mktemp("snap")
    data = snapshot.build(out)
    return out, data


def test_snapshot_is_self_contained(snap):
    out, data = snap
    html = (out / "index.html").read_text(encoding="utf-8")
    assert html.index("snapshot-data.js") < html.index("snapshot-shim.js") < html.index("app.js")
    for f in re.findall(r'(?:src|href)="([^"#:]+)"', html):
        assert (out / f).is_file(), f
    app = (out / "app.js").read_text(encoding="utf-8")
    assert 'href="/api' not in app and not re.search(r'(?:src|href)="/', html)  # nothing that needs a server root
    assert location_is_hash_routed(app)
    assert "/api/meta" in data and json.loads(data["/api/meta"]["body"])["snapshot"] is True
    assert (out / "snapshot-data.json").is_file() and (out / "api" / "report" / "report.json").is_file()


def location_is_hash_routed(app: str) -> bool:
    return "location.hash" in app and "pushState" not in app


def test_snapshot_audit_files_match_their_manifest(snap):
    out, data = snap
    manifest = json.loads(data["/api/report"]["body"])
    for name, meta in manifest["files"].items():
        raw = (out / "api" / "report" / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == meta["sha256"], name


def test_snapshot_has_every_campaign_with_ledger_and_refuses_writes(snap):
    _, data = snap
    camps = json.loads(data["/api/campaigns"]["body"])
    assert camps
    for c in camps:
        slug = c["campaign"]["slug"]
        assert f"/api/campaigns/{slug}" in data and f"/api/proposals?campaign={slug}" in data
        assert all(f"/api/campaigns/{slug}/explain?lang={lang}" in data for lang in ("kk", "ru", "en"))
    shim = (snap[0] / "snapshot-shim.js").read_text(encoding="utf-8")
    assert "demo_read_only" in shim and "method === \"GET\"" in shim
