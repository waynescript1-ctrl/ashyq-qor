"""video-assets: SRT timing and length rules, no network, no ffmpeg."""
import re

import pytest

from tools import video_assets as va
from tools import video_cues as V

ALL = [("main", V.MAIN), ("unstoppable", V.UNSTOPPABLE)]


@pytest.mark.parametrize("name,beats", ALL)
@pytest.mark.parametrize("lang", ["en", "kk", "ru"])
def test_cue_rules_hold(name, beats, lang):
    assert va.problems(beats, lang) == []
    for s, e, text in va.cues(beats, lang):
        lines = va.wrap(text)
        assert len(lines) <= 2 and all(len(l) <= 42 for l in lines)
        assert e - s >= 1.0 and len(text) / (e - s) <= 17


@pytest.mark.parametrize("name,beats", ALL)
def test_slots_are_in_order_and_within_the_limit(name, beats):
    ends = [b for _, _, b, _ in beats]
    starts = [a for _, a, _, _ in beats]
    assert starts[1:] == ends[:-1] and ends[-1] <= va.VIDEOS[name][1]


@pytest.mark.parametrize("name,beats", ALL)
def test_timing_is_shared_and_monotonic(name, beats):
    en = [(s, e) for s, e, _ in va.cues(beats, "en")]
    assert en == [(s, e) for s, e, _ in va.cues(beats, "kk")] == [(s, e) for s, e, _ in va.cues(beats, "ru")]
    assert all(a[1] <= b[0] + 1e-6 for a, b in zip(en, en[1:]))


def test_too_fast_cue_is_refused_with_a_clear_message():
    beats = [("X", 0, 3, [("word " * 20, "а", "б")])]
    msg = " ".join(va.problems(beats, "en"))
    assert "too fast" in msg and "chars/s" in msg


def test_srt_format():
    text = va.srt(V.UNSTOPPABLE, "en")
    first = text.split("\n\n")[0].split("\n")
    assert first[0] == "1" and re.fullmatch(r"\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}", first[1])
    assert va.stamp(61.5) == "00:01:01,500"


def test_committed_srt_files_match_the_cues():
    for name, (beats, _, stem) in va.VIDEOS.items():
        for lang in va.LANGS:
            assert (va.SRT_DIR / f"{stem}.{lang}.srt").read_text(encoding="utf-8") == va.srt(beats, lang)


def test_voice_listing_parse_and_check_without_network(tmp_path, monkeypatch, capsys):
    listing = "Name Gender\n" + "\n".join(f"{v}   Male   General" for v in va.VOICES.values())
    assert set(va.VOICES.values()) <= va.parse_voices(listing)
    monkeypatch.setattr(va.shutil, "which", lambda n: None if n == "ffmpeg" else "edge-tts")
    calls = []

    class R:
        returncode, stdout, stderr = 0, listing, ""

    def fake(cmd, **kw):
        calls.append(cmd)
        if "--write-media" in cmd:
            open(cmd[cmd.index("--write-media") + 1], "wb").write(b"x")
        return R()

    assert va.voice_check(run=fake, out=tmp_path) == 0
    assert len(list(tmp_path.glob("*_sample.mp3"))) == 3
    texts = [c[c.index("--text") + 1] for c in calls if "--text" in c]
    assert all(t.startswith(p) for t, p in zip(texts, ["Charity", "Сборам", "Қайырымдылық"]))


def test_missing_voice_fails(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(va.shutil, "which", lambda n: "edge-tts")

    class R:
        returncode, stdout, stderr = 0, "en-US-AndrewNeural Male", ""

    assert va.voice_check(run=lambda *a, **k: R(), out=tmp_path) == 1
    assert "MISSING" in capsys.readouterr().out


def test_plan_has_pending_cards_for_unrecorded_beats(tmp_path):
    cmds = va.plan("unstoppable", tmp_path, capture=tmp_path / "none")
    names = [p.name for _, p in cmds]
    assert names[-1] == "unstoppable_draft.mp4" and "U1_pending.mp4" in names
    assert va.PENDING_TITLE == "pending: wallet and testnet beats"


def test_slots_follow_the_voice_in_whole_frames():
    sl = V.slots({b: 2.0 for b, _ in V.MAIN_TEXT})
    assert sl[0][1] == V.INTRO
    assert all(abs((b - a) - (V.LEAD + 2.0 + V.GAP)) < 1 / V.FPS for _, a, b in sl)
    assert all(abs(x * V.FPS - round(x * V.FPS)) < 1e-6 for _, a, b in sl for x in (a, b))
    assert V.MAIN[-1][2] + V.FINAL_HOLD <= 180


def test_every_beat_has_a_picture_and_placeholders_say_so():
    assert [b for b, _ in V.MAIN_TEXT] == list(V.VISUALS)
    for parts in V.VISUALS.values():
        for src, w in parts:
            assert w > 0 and (not src.startswith("card:") or src[5:] in V.CARDS)
    for key in ("wallet", "unstoppable"):
        badge, _, lines = V.CARDS[key]
        assert badge == "PLACEHOLDER" and "recorded on the emulator in the challenge video" in lines


def test_main_text_carries_the_run_2_numbers():
    en = " ".join(c[0] for _, items in V.MAIN_TEXT for c in items)
    for s in ("0.03 and 0.02 TAZ", "yes 0.03, no 0.02", "eight of eight", "zero flagged", "six of six", "first run", "testnet",
              "self-reviewed"):
        assert s in en
    live = (va.ROOT / "docs" / "LIVE_RUN.md").read_text(encoding="utf-8")
    assert "PASS: 8/8 checks" in live and "yes 0.03000000 / no 0.02000000" in live


def test_split_frames_is_exact():
    assert va.split_frames(100, [13, 8]) == [62, 38] and sum(va.split_frames(451, [5, 6, 1])) == 451


def test_audio_mix_places_each_voice_at_its_slot(tmp_path):
    beats = V.timed(V.MAIN_TEXT, {b: 3.0 for b, _ in V.MAIN_TEXT})
    voice = {b: (tmp_path / f"{b}.mp3", 3.0) for b, _ in V.MAIN_TEXT}
    cmd = va.audio_cmd(beats, voice, tmp_path / "intro.mp4", beats[-1][2] + 4, tmp_path / "mix.wav", bed=False)
    graph = cmd[cmd.index("-filter_complex") + 1]
    first = round((beats[0][1] + V.LEAD) * 1000)
    assert f"adelay={first}|{first}" in graph and "loudnorm=I=-16" in graph and "sine" not in " ".join(cmd)
    assert "sine=f=110" in " ".join(va.audio_cmd(beats, voice, tmp_path / "i.mp4", 200, tmp_path / "m.wav", bed=True))


def test_output_check_flags_length_size_and_loudness():
    ok = {"duration": 170.0, "width": 1920, "height": 1080, "vcodec": "h264", "acodec": "aac"}
    assert va.output_problems(ok, -16.0, -2.0) == []
    bad = va.output_problems({**ok, "duration": 181.0, "width": 1280}, -25.0, -0.2)
    assert len(bad) == 4
