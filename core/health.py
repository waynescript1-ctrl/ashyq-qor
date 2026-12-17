"""Sync health: is the page showing the chain as it is now, or an old picture?

The API records every sync attempt with :func:`record` and publishes :func:`assess` on
``/api/health``; the page shows a banner when the status is not ``ok``.

Status
  ``starting``  no sync has succeeded yet (the watch-only wallet may still be starting)
  ``down``      the chain source failed ``down_after`` times in a row, or the last good sync
                is older than ``stale_sync`` seconds: the numbers are from ``last_ok``
  ``stale_tip`` syncs succeed, but the chain tip has not moved for ``stale_tip`` seconds
                (testnet makes a block every ~75 s; a stuck node or light server looks like this)
  ``ok``        otherwise (one or two failed attempts in a row are retried quietly)

A chain that never moves by design (the offline demo chain) is never ``stale_tip``.
The state is plain data (JSON-friendly) and holds no hosts, ports or error texts: only the
kind of the last failure. Same shape as the source-health monitor of the owner's earlier
event radar: consecutive failures, last good time, a threshold, no alert for what never worked.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

DOWN_AFTER = 3
STALE_TIP_S = 15 * 60
STALE_SYNC_FACTOR = 5  # last good sync older than 5 sync intervals (at least 2 min) -> down


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.replace(microsecond=0).isoformat()


def _age(since: str | None, now: datetime) -> int | None:
    if not since:
        return None
    try:
        return max(0, int((now - datetime.fromisoformat(since)).total_seconds()))
    except ValueError:
        return None


def record(state: dict[str, Any] | None, *, tip: int | None, error: str | None,
           now: datetime | None = None) -> dict[str, Any]:
    """New state after one sync attempt (pure). ``error``: the exception type name, or None."""
    now = now or _now()
    st = {"last_attempt": None, "last_ok": None, "fails": 0, "last_error": None,
          "tip": None, "tip_changed_at": None, **(state or {})}
    st["last_attempt"] = _iso(now)
    if error is not None:
        st["fails"] = int(st["fails"]) + 1
        st["last_error"] = error
        return st
    st.update(fails=0, last_error=None, last_ok=_iso(now))
    if tip is not None and tip != st["tip"]:
        st["tip"], st["tip_changed_at"] = tip, _iso(now)
    return st


def assess(state: dict[str, Any] | None, *, sync_interval: float, chain_moves: bool = True,
           now: datetime | None = None, down_after: int = DOWN_AFTER, stale_tip: int = STALE_TIP_S) -> dict[str, Any]:
    """Public health summary for /api/health and the page banner."""
    now = now or _now()
    st = state or {}
    since_ok = _age(st.get("last_ok"), now)
    since_tip = _age(st.get("tip_changed_at"), now)
    stale_sync = max(120, int(STALE_SYNC_FACTOR * sync_interval))
    if since_ok is None:
        status = "starting"
    elif int(st.get("fails") or 0) >= down_after or since_ok > stale_sync:
        status = "down"
    elif chain_moves and since_tip is not None and since_tip > stale_tip:
        status = "stale_tip"
    else:
        status = "ok"
    return {
        "status": status,
        "last_ok": st.get("last_ok"),
        "seconds_since_ok": since_ok,
        "fails_in_a_row": int(st.get("fails") or 0),
        "last_error": st.get("last_error"),
        "tip_height": st.get("tip"),
        "tip_changed_at": st.get("tip_changed_at"),
        "seconds_since_tip_moved": since_tip,
        "thresholds": {"down_after_fails": down_after, "stale_sync_s": stale_sync,
                       "stale_tip_s": stale_tip if chain_moves else None},
    }
