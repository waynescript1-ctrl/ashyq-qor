"""Sync health (core/health.py): starting, ok, down, stale tip."""

from datetime import datetime, timedelta, timezone

from core import health

T0 = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def test_nothing_yet_is_starting_and_failures_before_the_first_success_stay_starting():
    assert health.assess({}, sync_interval=20, now=T0)["status"] == "starting"
    st = health.record({}, tip=None, error="ConnectionError", now=T0)
    st = health.record(st, tip=None, error="ConnectionError", now=at(20))
    a = health.assess(st, sync_interval=20, now=at(21))
    assert a["status"] == "starting" and a["fails_in_a_row"] == 2 and a["last_error"] == "ConnectionError"


def test_ok_then_down_after_three_failures_then_back():
    st = health.record({}, tip=100, error=None, now=T0)
    assert health.assess(st, sync_interval=20, now=at(10))["status"] == "ok"
    for i in range(1, 3):
        st = health.record(st, tip=None, error="ConnectionError", now=at(20 * i))
        assert health.assess(st, sync_interval=20, now=at(20 * i))["status"] == "ok"  # quiet retries
    st = health.record(st, tip=None, error="ConnectionError", now=at(60))
    a = health.assess(st, sync_interval=20, now=at(61))
    assert a["status"] == "down" and a["seconds_since_ok"] == 61 and a["tip_height"] == 100
    st = health.record(st, tip=101, error=None, now=at(80))
    assert health.assess(st, sync_interval=20, now=at(81))["status"] == "ok"


def test_down_when_no_attempt_succeeded_for_long():
    st = health.record({}, tip=100, error=None, now=T0)
    assert health.assess(st, sync_interval=20, now=at(119))["status"] == "ok"
    assert health.assess(st, sync_interval=20, now=at(121))["status"] == "down"  # at least 2 min
    assert health.assess(st, sync_interval=60, now=at(299))["status"] == "ok"  # 5 intervals


def test_stale_tip_when_the_chain_stops_moving():
    st = health.record({}, tip=100, error=None, now=T0)
    for i in range(1, 50):
        st = health.record(st, tip=100, error=None, now=at(20 * i))
    a = health.assess(st, sync_interval=20, now=at(20 * 49))
    assert a["status"] == "stale_tip" and a["seconds_since_tip_moved"] == 980
    assert health.assess(st, sync_interval=20, now=at(20 * 49), chain_moves=False)["status"] == "ok"
    st = health.record(st, tip=101, error=None, now=at(1000))
    assert health.assess(st, sync_interval=20, now=at(1000))["status"] == "ok"


def test_state_is_plain_data_without_internals():
    st = health.record({}, tip=5, error=None, now=T0)
    st = health.record(st, tip=None, error="OSError", now=at(1))
    assert set(st) == {"last_attempt", "last_ok", "fails", "last_error", "tip", "tip_changed_at"}
    assert all(isinstance(v, (str, int, type(None))) for v in st.values())
