"""/api/health reports a stuck or unreachable chain source (core/health.py)."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from api.backend import Settings
from api.main import create_app
from core import health
from core.chain_mock import MockChain


class FlakyNode:
    """A chain source that is not the demo chain (its tip is expected to move) and can fail."""

    def __init__(self):
        self.inner = MockChain()
        self.fail = False
        self.viewing_key, self.birthday = "", None
        self.campaigns, self.proposals = self.inner.campaigns, self.inner.proposals

    def tip_height(self):
        if self.fail:
            raise ConnectionError("http://10.0.0.5:9067 refused (rpc password=hunter2)")
        return self.inner.tip_height()

    def list_transactions(self, since_height=None):
        if self.fail:
            raise ConnectionError("http://10.0.0.5:9067 refused")
        return self.inner.list_transactions(since_height)


def make(tmp_path):
    from core.chain_mock import seed_demo

    node = FlakyNode()
    app = create_app(Settings(chain="custom", db_path=str(tmp_path / "h.sqlite"), rate_limit=False),
                     run_sync_loop=False, chain=node)
    seed_demo(app.state.backend.store, node.inner)
    return app, node


def test_health_ok_on_the_demo_chain_never_stale(tmp_path, monkeypatch):
    app = create_app(Settings(db_path=str(tmp_path / "d.sqlite"), rate_limit=False), run_sync_loop=False,
                     chain=MockChain())
    with TestClient(app) as c:
        later = datetime.now(timezone.utc) + timedelta(hours=5)
        monkeypatch.setattr(health, "_now", lambda: later)
        app.state.backend.sync()
        h = c.get("/api/health").json()
    assert h["status"] == "ok" and h["health"]["thresholds"]["stale_tip_s"] is None


def test_unreachable_node_turns_into_down_without_leaking_details(tmp_path):
    app, node = make(tmp_path)
    with TestClient(app) as c:
        assert c.get("/api/health").json()["status"] == "ok"
        node.fail = True
        for _ in range(3):
            app.state.backend.sync()
        r = c.get("/api/health")
        h = r.json()
    assert h["status"] == "down" and h["health"]["fails_in_a_row"] == 3
    assert h["health"]["last_error"] == "ConnectionError" and h["health"]["tip_height"] == node.inner.tip_height()
    assert "10.0.0.5" not in r.text and "hunter2" not in r.text


def test_stuck_tip_is_reported_and_state_survives_a_restart(tmp_path, monkeypatch):
    app, node = make(tmp_path)
    with TestClient(app) as c:
        later = datetime.now(timezone.utc) + timedelta(minutes=20)
        monkeypatch.setattr(health, "_now", lambda: later)
        app.state.backend.sync()
        h = c.get("/api/health").json()
        assert h["status"] == "stale_tip" and h["health"]["seconds_since_tip_moved"] >= 20 * 60 - 5
    app.state.backend.store.close()
    app2 = create_app(Settings(chain="custom", db_path=str(tmp_path / "h.sqlite"), rate_limit=False),
                      run_sync_loop=False, chain=node)
    assert app2.state.backend.health()["tip_changed_at"] == h["health"]["tip_changed_at"]
    app2.state.backend.store.close()
