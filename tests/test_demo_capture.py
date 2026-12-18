"""demo-capture: beats match the storyboard list, the dry check passes on the mock chain without network (fast mode)."""
import json

import pytest

from tools import demo_capture, shots


def test_every_beat_has_a_runner_and_a_budget():
    assert set(demo_capture.RUNNERS) == set(demo_capture.BEATS)
    assert all(v[0] > 0 for v in demo_capture.BEATS.values())
    assert set(demo_capture.THEMES) == {"dark", "light"}


def test_wallet_and_live_beats_are_manual_only():
    assert {"wallet_scan", "explorer_tx", "live_run_terminal", "unstoppable_app"} <= set(demo_capture.MANUAL)
    assert not set(demo_capture.MANUAL) & set(demo_capture.BEATS)


def test_unknown_beat_is_refused(capsys):
    assert demo_capture.main(["--beats", "nope"]) == 2


@pytest.mark.skipif(shots.playwright_available() is not None, reason="Playwright/Chromium not installed")
def test_fast_dry_check_has_no_console_errors(tmp_path, capsys):
    assert demo_capture.main(["--check", "--fast", "--themes", "dark", "--beats", "fund,donate,ask", "--out", str(tmp_path)]) == 0
    assert "no console errors" in capsys.readouterr().out


@pytest.mark.skipif(shots.playwright_available() is not None, reason="Playwright/Chromium not installed")
def test_fast_record_writes_a_clip_and_manifest(tmp_path):
    assert demo_capture.main(["--fast", "--themes", "light", "--beats", "ask", "--out", str(tmp_path)]) == 0
    m = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert m["chain"] == "mock" and m["beats"][0]["beat"] == "ask" and not m["console_errors"]
    assert (tmp_path / "light" / "ask.webm").stat().st_size > 1000
    assert {x["status"] for x in m["manual"]} == {"manual"}
