"""demo-capture: beats match the storyboard list, the dry check passes on the mock chain without network (fast mode)."""
import json

import pytest

from tools import demo_capture, shots


def test_every_beat_has_a_runner_and_a_budget():
    assert set(demo_capture.RUNNERS) == set(demo_capture.BEATS)
    assert all(v[0] > 0 for v in demo_capture.BEATS.values())
    assert set(demo_capture.THEMES) == {"dark", "light"}


def test_wallet_beats_are_manual_only():
    assert {"wallet_scan", "unstoppable_app"} <= set(demo_capture.MANUAL)
    assert not set(demo_capture.MANUAL) & set(demo_capture.BEATS)
    assert not set(demo_capture.EXTRA) & (set(demo_capture.BEATS) | set(demo_capture.MANUAL))


def test_explorer_txids_come_from_the_committed_run():
    rows = demo_capture.run_rows()
    assert rows["spend"] == [("f9a88a82f5b941848f844fbb0e7063976889e974ea8494a018d5613a142b7c48", "4761184")]
    assert rows["anchor"][0][1] == "4760906" and len(rows["donation"]) == 2
    assert set(demo_capture.EXPLORER_STEPS.values()) <= set(rows)
    assert "block 4761184" in demo_capture.explorer_label(*rows["spend"][0], "spend")


def test_terminal_replays_use_the_committed_output():
    audit = demo_capture.code_block(demo_capture.ROOT / "docs" / "LIVE_RUN.md", "AUDIT PASS", "$ python -m tools verify")
    assert audit[0].startswith("$ python -m tools verify") and audit[-2:] == ["PASS: 8/8 checks", "AUDIT PASS"]
    cc = demo_capture.code_block(demo_capture.ROOT / "docs" / "INDEPENDENT_VERIFICATION.md", "MATCH: 6 of 6", "$ python -m tools crosscheck")
    assert sum(l.startswith("MATCH ") for l in cc) == 6
    frames = list(demo_capture.terminal_frames(audit, "replay"))
    assert frames[-1][0].size == (1920, 1080) and sum(n for _, n in frames) > demo_capture.FPS * 3


def test_explorer_fallback_card(tmp_path):
    import shutil as sh
    if not sh.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    p = demo_capture.explorer_fallback("cs_spend", "ab" * 32, "4761184", "spend", "TimeoutError", tmp_path)
    assert p.exists() and (tmp_path / "cs_spend.png").exists()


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
