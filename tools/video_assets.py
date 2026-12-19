"""python -m tools video-assets: subtitles, a voice check and an ffmpeg draft of the videos.

    video-assets                 write SRT (en, kk, ru) of the main video and the Unstoppable video to docs/video/, check the rules
    video-assets --voices        edge-tts: list voices, confirm en/ru/kk, write a 10 s sample of each (dist/voice); only the narration text goes out
    video-assets --voiced main --langs en,kk,ru   voice every beat (edge-tts), fit the pictures to the voice, mix, burn in the
                                 captions of that language: dist/video/ashyq-qor-main-<lang>.mp4, then the output check and 6 frames
    video-assets --verify-outputs  duration, resolution, codecs and loudness of every dist/video/ashyq-qor-*.mp4, 6 frames each
    video-assets --assemble unstoppable   silent draft of the Unstoppable video (pending cards; --assemble main = --voiced main --langs en)
    video-assets --check         only check the rules (what the tests run)

Rules for a cue: at most 2 lines, 42 characters a line, reading speed up to 17 characters a second, at least 1 s on screen.
The kk text is a first draft and needs a native reader before it is published. Speech is never sped up: a beat lasts as
long as its voice, the pictures are trimmed or hold their last frame.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

from . import video_cues as V

ROOT = Path(__file__).resolve().parent.parent
SRT_DIR = ROOT / "docs" / "video"
DIST = ROOT / "dist"
CAPTURE = DIST / "capture"
# Narration and intro footage live outside the repo; point ASHYQ_VIDEO_ASSETS (or --assets) at them.
DEFAULT_ASSETS = Path(os.environ.get("ASHYQ_VIDEO_ASSETS") or (ROOT.parent / "VIDEO_INTRO"))
MAX_LINE, MAX_LINES, MAX_CPS, MIN_DUR = 42, 2, 17.0, 1.0
LEAD_IN, TAIL = 0.2, 0.3  # silence at the start and end of a slot
LANGS = {"en": 0, "kk": 1, "ru": 2}
VIDEOS = {"main": (V.MAIN, 180.0, "main"), "unstoppable": (V.UNSTOPPABLE, 90.0, "unstoppable")}
VOICES = {"en": "en-US-AndrewNeural", "ru": "ru-RU-DmitryNeural", "kk": "kk-KZ-DauletNeural"}
PENDING_TITLE = "pending: wallet and testnet beats"


def wrap(text: str) -> list[str]:
    return textwrap.wrap(text, MAX_LINE, break_long_words=False)


def cues(beats, lang: str, weight: str = "en") -> list[tuple[float, float, str]]:
    """(start, end, text) for one language. Inside a slot the time is shared by the length of the ``weight`` language's
    text: English for the committed tracks (all languages share its timing), the voiced language for a voiced variant."""
    out, i, w = [], LANGS[lang], LANGS[weight]
    for _, a, b, items in beats:
        t0, t1 = a + LEAD_IN, b - TAIL
        total = sum(len(c[w]) for c in items)
        t = t0
        for c in items:
            d = (t1 - t0) * len(c[w]) / total
            out.append((round(t, 3), round(t + d, 3), c[i]))
            t += d
    return out


def problems(beats, lang: str, weight: str = "en") -> list[str]:
    bad = []
    for s, e, text in cues(beats, lang, weight):
        lines, d = wrap(text), e - s
        if len(lines) > MAX_LINES:
            bad.append(f"[{lang}] {s:.1f}s needs {len(lines)} lines (max {MAX_LINES}): {text!r}")
        if d < MIN_DUR:
            bad.append(f"[{lang}] {s:.1f}s shown {d:.2f}s (min {MIN_DUR}s): {text!r}")
        elif len(text) / d > MAX_CPS:
            bad.append(f"[{lang}] {s:.1f}s too fast: {len(text) / d:.1f} chars/s (max {MAX_CPS:g}): {text!r}")
    return bad


def stamp(t: float) -> str:
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def srt(beats, lang: str, weight: str = "en") -> str:
    rows = [f"{n}\n{stamp(s)} --> {stamp(e)}\n" + "\n".join(wrap(t)) + "\n" for n, (s, e, t) in enumerate(cues(beats, lang, weight), 1)]
    return "\n".join(rows)


def narration_check(beats, path: Path) -> list[str]:
    norm = lambda s: re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", "", s)).strip()
    want = norm(path.read_text(encoding="utf-8"))
    got = norm(" ".join(c[0] for _, _, _, items in beats for c in items))
    return [] if want == got else [f"English cues differ from {path.name}"]


def write_srt(narration_dir: Path | None = None) -> int:
    bad = []
    for name, (beats, limit, _) in VIDEOS.items():
        for lang in LANGS:
            bad += problems(beats, lang)
        if narration_dir:
            f = narration_dir / f"narration_{'main' if name == 'main' else 'unstoppable'}_en.txt"
            if f.exists():
                bad += narration_check(beats, f)
        if beats[-1][2] > limit:
            bad.append(f"{name}: last slot ends at {beats[-1][2]}s, over the {limit:g}s limit")
    if bad:
        print("\n".join(sorted(set(bad))), file=sys.stderr)
        print(f"FAIL: {len(set(bad))} subtitle problem(s); shorten the text or lengthen the slot in tools/video_cues.py", file=sys.stderr)
        return 1
    SRT_DIR.mkdir(parents=True, exist_ok=True)
    for name, (beats, _, stem) in VIDEOS.items():
        for lang in LANGS:
            (SRT_DIR / f"{stem}.{lang}.srt").write_text(srt(beats, lang), encoding="utf-8", newline="\n")
    print(f"wrote {len(VIDEOS) * len(LANGS)} SRT files to docs/video; kk NEEDS NATIVE REVIEW before it is published")
    return 0


# ---- voices (edge-tts: the only place that touches the network) ----

def parse_voices(listing: str) -> set[str]:
    return {l.split()[0] for l in listing.splitlines() if re.match(r"^[a-z]{2,3}-[A-Z]{2}-\w+Neural\s", l)}


def voice_check(run=subprocess.run, out: Path | None = None) -> int:
    exe = shutil.which("edge-tts")
    if not exe:
        print("edge-tts is not installed (pip install edge-tts)", file=sys.stderr)
        return 1
    r = run([exe, "--list-voices"], capture_output=True, text=True, encoding="utf-8", timeout=60)
    have = parse_voices(r.stdout or "")
    missing = [v for v in VOICES.values() if v not in have]
    for lang, v in VOICES.items():
        print(f"{lang}: {v} {'found' if v in have else 'MISSING'}")
    if missing:
        print(f"FAIL: voices not offered: {', '.join(missing)}", file=sys.stderr)
        return 1
    out = out or DIST / "voice"
    out.mkdir(parents=True, exist_ok=True)
    for lang, v in VOICES.items():
        text = " ".join(c[LANGS[lang]] for c in V.MAIN[0][3])  # beat B1, the project's own text
        raw, mp3 = out / f"{lang}_full.mp3", out / f"{lang}_sample.mp3"
        r = run([exe, "--voice", v, "--text", text, "--write-media", str(raw)], capture_output=True, text=True, timeout=120)
        if r.returncode:
            print(f"FAIL: synthesis for {lang} failed: {(r.stderr or '')[-200:]}", file=sys.stderr)
            return 1
        ff = shutil.which("ffmpeg")
        if ff:
            run([ff, "-y", "-v", "error", "-i", str(raw), "-t", "10", str(mp3)], check=True)
            raw.unlink()
        else:
            raw.replace(mp3)
        print(f"{lang}: sample written to dist/voice/{mp3.name}")
    return 0


# ---- ffmpeg draft ----

def _font() -> Path | None:
    for f in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(f).exists():
            return Path(f)
    return None


def _card(text1: str, text2: str, secs: float, out: Path) -> list[str]:
    """Text goes through files in the work folder (run there): colons and quotes in a filter string break on Windows."""
    key = out.stem
    work = out.parent
    work.mkdir(parents=True, exist_ok=True)
    font = _font()
    if font:
        shutil.copyfile(font, work / "font.ttf")
    f = "fontfile=font.ttf:" if font else ""
    dt = lambda n, t, y, size: (work / f"{key}_{n}.txt").write_text(t, encoding="utf-8") > 0 and \
        f"drawtext={f}textfile={key}_{n}.txt:fontcolor=white:fontsize={size}:x=(w-text_w)/2:y={y}"
    vf = f"{dt(1, text1, '(h/2)-60', 64)},{dt(2, text2, '(h/2)+30', 36)}"
    return ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x20242c:s=1920x1080:r=30:d={secs}", "-vf", vf,
            "-t", f"{secs}", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]


def _clip(src: Path, take: float, secs: float, out: Path) -> list[str]:
    vf = f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,tpad=stop_mode=clone:stop_duration={secs},setsar=1"
    return ["ffmpeg", "-y", "-v", "error", "-t", f"{take}", "-i", str(src), "-vf", vf, "-t", f"{secs}", "-an",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)]


def plan(name: str, assets: Path, theme: str = "light", capture: Path | None = None) -> list[tuple[list[str], Path]]:
    """Silent draft (used for the Unstoppable video): segment commands in order; the last entry is the concat + burnt-in subtitles."""
    beats = VIDEOS[name][0]
    capture = capture or (CAPTURE if (CAPTURE / theme).exists() else assets / "final" / "clips")
    work = DIST / "video" / f"{name}_parts"
    segs, cmds = [], []
    for bid, a, b, _ in beats:
        parts = V.CLIPS.get(bid)
        have = [(c, t) for c, t in (parts or []) if (capture / theme / f"{c}.mp4").exists()] if parts else []
        if parts and len(have) == len(parts):
            for c, t in parts:
                p = work / f"{bid}_{c}.mp4"
                cmds.append((_clip(capture / theme / f"{c}.mp4", t, t, p), p))
                segs.append(p)
        else:
            p = work / f"{bid}_pending.mp4"
            cmds.append((_card(PENDING_TITLE, V.PENDING_NOTE.get(bid, bid), b - a, p), p))
            segs.append(p)
    vdir = DIST / "video"
    final = vdir / f"{name}_draft.mp4"
    cmds.append((["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", f"{name}_parts/list.txt",
                  "-vf", f"subtitles={name}.en.srt:force_style='Fontsize=11,Outline=1,MarginV=14,WrapStyle=2'", "-c:v", "libx264",
                  "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(final)], final))
    return cmds


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def assemble(name: str, assets: Path, theme: str) -> int:
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found", file=sys.stderr)
        return 1
    beats, limit, _ = VIDEOS[name]
    vdir = DIST / "video"
    work = vdir / f"{name}_parts"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SRT_DIR / f"{name}.en.srt", vdir / f"{name}.en.srt")
    cmds = plan(name, assets, theme)
    (work / "list.txt").write_text("".join(f"file '{p.name}'\n" for _, p in cmds[:-1]), encoding="utf-8")
    script = vdir / f"assemble_{name}.sh"
    script.write_text("#!/bin/sh\n# run from this folder; rebuilds the draft\n" + "\n".join(subprocess.list2cmdline(c) for c, _ in cmds) + "\n", encoding="utf-8")
    for i, (cmd, out) in enumerate(cmds):
        cwd = vdir if i == len(cmds) - 1 else work
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
        if r.returncode:
            print(f"FAIL: ffmpeg step {out.name}: {r.stderr[-300:]}", file=sys.stderr)
            return 1
    final = cmds[-1][1]
    d = duration(final)
    print(f"{name} draft: {final.relative_to(ROOT).as_posix()} real duration {d:.2f}s ({int(d // 60)}:{d % 60:05.2f}), limit {limit:g}s")
    if d > limit:
        print(f"FAIL: draft is longer than {limit:g}s", file=sys.stderr)
        return 1
    return 0


# ---- voiced build: voice per beat, pictures fitted to it, captions burnt in ----

OUT_STEM = "ashyq-qor-main"
LUFS_RANGE = (-18.0, -14.0)   # integrated loudness accepted by the check (target -16 LUFS, web video)
PEAK_MAX = -1.0               # dBTP
BED_GAIN = 0.006              # quiet generated tone under the voice (three sines, about -45 dBFS); --no-bed turns it off
SUB_STYLE = "FontName=Arial,Fontsize=13,Outline=1,Shadow=0,BorderStyle=3,BackColour=&H90000000,MarginV=18,WrapStyle=2"


def beat_text(text, bid: str, lang: str) -> str:
    return " ".join(c[LANGS[lang]] for b, items in text if b == bid for c in items)


def synth(text: str, voice: str, out_dir: Path, run=subprocess.run) -> Path:
    """One edge-tts call per text, cached by voice and text (only the narration text is sent)."""
    import hashlib

    out_dir.mkdir(parents=True, exist_ok=True)
    mp3 = out_dir / f"{voice}-{hashlib.sha1((voice + text).encode()).hexdigest()[:12]}.mp3"
    if not mp3.exists() or mp3.stat().st_size < 1000:
        import time

        exe = shutil.which("edge-tts") or "edge-tts"
        for wait in (0, 10, 30, 60):  # the service rate-limits bursts: back off and try again
            time.sleep(wait)
            r = run([exe, "--voice", voice, "--text", text, "--write-media", str(mp3)], capture_output=True, text=True, timeout=180)
            if not r.returncode:
                break
        else:
            raise RuntimeError(f"edge-tts failed for {voice}: {(r.stderr or '')[-200:]}")
    return mp3


def voice_beats(lang: str, out_dir: Path) -> dict[str, tuple[Path, float]]:
    return {bid: (mp3, duration(mp3)) for bid, _ in V.MAIN_TEXT
            for mp3 in [synth(beat_text(V.MAIN_TEXT, bid, lang), VOICES[lang], out_dir)]}


def find_clip(name: str, theme: str, assets: Path) -> Path | None:
    for p in (CAPTURE / theme / f"{name}.mp4", CAPTURE / "extra" / f"{name}.mp4", assets / "final" / "clips" / theme / f"{name}.mp4"):
        if p.exists():
            return p
    return None


def card_png(key: str, out: Path) -> Path:
    """A light card in the style of the intro. A PLACEHOLDER badge marks what the final video takes from the emulator."""
    from PIL import Image, ImageDraw

    from .demo_capture import _sans

    badge, title, lines = V.CARDS[key]
    W, H = 1920, 1080
    im = Image.new("RGB", (W, H), (246, 244, 239))
    d = ImageDraw.Draw(im)
    y = 300 if len(lines) <= 3 else 230
    if badge:
        bf = _sans(30, True)
        bw = d.textlength(badge, font=bf) + 48
        col = (196, 120, 10) if badge == "PLACEHOLDER" else (60, 90, 140)
        d.rounded_rectangle(((W - bw) / 2, y - 120, (W + bw) / 2, y - 66), 27, outline=col, width=3)
        d.text((W / 2, y - 93), badge, font=bf, fill=col, anchor="mm")
    d.text((W / 2, y), title, font=_sans(78 if key == "final" else 62, True), fill=(30, 34, 40), anchor="mm")
    f = _sans(40)
    for k, l in enumerate(lines):
        d.text((W / 2, y + 120 + k * 64), l, font=f, fill=(70, 74, 82) if k or key != "final" else (30, 34, 40), anchor="mm")
    im.save(out)
    return out


def _frames(secs: float) -> int:
    return max(1, round(secs * V.FPS))


MOCK_TAG = "demo page on the built-in mock chain"  # web clips are recorded on the mock chain; the run-2 facts are on the explorer and in the audit


def _seg_clip(src: Path, frames: int, out: Path, tag: str | None = None) -> list[str]:
    """``tag``: a text file in the work folder drawn in the top-right corner (the mock-chain label of web clips)."""
    secs = frames / V.FPS
    vf = (f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps={V.FPS},"
          f"tpad=stop_mode=clone:stop_duration={secs + 1:.3f},setsar=1")
    if tag:
        vf += (f",drawtext=fontfile=arial.ttf:textfile={tag}:fontsize=26:fontcolor=white:box=1:boxcolor=0x1e2228@0.8:boxborderw=12:"
               "x=w-text_w-36:y=30")
    return ["ffmpeg", "-y", "-v", "error", "-t", f"{secs + 0.5:.3f}", "-i", str(src), "-vf", vf, "-frames:v", str(frames), "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(V.FPS), str(out)]


def _seg_card(png: Path, frames: int, out: Path) -> list[str]:
    return ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(V.FPS), "-i", str(png), "-vf", "setsar=1,format=yuv420p",
            "-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-r", str(V.FPS), str(out)]


def split_frames(total: int, weights: list[float]) -> list[int]:
    """Whole frames per part, in proportion to the weights, summing exactly to ``total``."""
    raw = [total * w / sum(weights) for w in weights]
    out = [int(x) for x in raw]
    for i in sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)[: total - sum(out)]:
        out[i] += 1
    return out


def picture_plan(beats, theme: str, assets: Path, work: Path) -> tuple[list[tuple[list[str], Path]], list[str]]:
    """ffmpeg commands for every picture segment in order (intro, beats, closing hold) and notes on what is a placeholder."""
    cmds, notes = [], []
    intro = assets / "v7" / "intro_light_2d.mp4"
    cmds.append((_seg_clip(intro, _frames(V.INTRO), work / "000_intro.mp4"), work / "000_intro.mp4"))
    n = 1
    for bid, a, b, _ in beats:
        parts = V.VISUALS[bid]
        for (src, _), fr in zip(parts, split_frames(round((b - a) * V.FPS), [w for _, w in parts])):
            out = work / f"{n:03}_{bid}_{src.replace(':', '-')}.mp4"
            n += 1
            if src.startswith("card:"):
                key = src[5:]
                png = card_png(key, work / f"card_{key}.png")
                cmds.append((_seg_card(png, fr, out), out))
                if V.CARDS[key][0] == "PLACEHOLDER":
                    notes.append(f"{bid}: placeholder card '{V.CARDS[key][1]}'")
            else:
                clip = find_clip(src, theme, assets)
                if clip is None:
                    png = work / f"missing_{src}.png"
                    V.CARDS[f"missing_{src}"] = ("PLACEHOLDER", f"clip not recorded: {src}", ["run python -m tools demo-capture first"])
                    card_png(f"missing_{src}", png)
                    cmds.append((_seg_card(png, fr, out), out))
                    notes.append(f"{bid}: clip {src} missing, card instead")
                else:
                    web = clip.parent.name != "extra"
                    if web and not (work / "mock_tag.txt").exists():
                        (work / "mock_tag.txt").write_text(MOCK_TAG, encoding="utf-8")
                        shutil.copyfile(_font() or "C:/Windows/Fonts/arial.ttf", work / "arial.ttf")
                    cmds.append((_seg_clip(clip, fr, out, "mock_tag.txt" if web else None), out))
    out = work / f"{n:03}_final_hold.mp4"
    cmds.append((_seg_card(card_png("final", work / "card_final.png"), _frames(V.FINAL_HOLD), out), out))
    return cmds, notes


def audio_cmd(beats, voice: dict[str, tuple[Path, float]], intro: Path, total: float, out: Path, bed: bool) -> list[str]:
    """One mix: the intro's own sound, each beat's voice placed at its slot + LEAD, an optional quiet tone, then loudness to -16 LUFS."""
    ins = ["-i", str(intro)]
    parts = [f"[0:a]atrim=0:{V.INTRO},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,afade=t=out:st={V.INTRO - 1}:d=1[a0]"]
    labels = ["[a0]"]
    for k, (bid, a, _, _) in enumerate(beats, 1):
        ins += ["-i", str(voice[bid][0])]
        ms = round((a + V.LEAD) * 1000)
        parts.append(f"[{k}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[a{k}]")
        labels.append(f"[a{k}]")
    if bed:
        k = len(beats) + 1
        d = total - V.INTRO
        ins += ["-f", "lavfi", "-i", f"sine=f=110:d={d:.2f}:r=48000", "-f", "lavfi", "-i", f"sine=f=164.81:d={d:.2f}:r=48000",
                "-f", "lavfi", "-i", f"sine=f=220:d={d:.2f}:r=48000"]
        ms = round(V.INTRO * 1000)
        parts.append(f"[{k}:a][{k + 1}:a][{k + 2}:a]amix=inputs=3:normalize=0,volume={BED_GAIN},tremolo=f=0.1:d=0.5,"
                     f"afade=t=in:d=3,afade=t=out:st={d - 3:.2f}:d=3,aformat=channel_layouts=stereo,adelay={ms}|{ms}[bed]")
        labels.append("[bed]")
    parts.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad,atrim=0:{total:.3f},"
                 "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[out]")
    return ["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", ";".join(parts), "-map", "[out]", "-ac", "2", "-ar", "48000",
            "-c:a", "pcm_s16le", str(out)]


def voiced(lang: str, assets: Path, theme: str = "light", bed: bool = True) -> int:
    """Build dist/video/ashyq-qor-main-<lang>.mp4: 1920x1080 H.264 + AAC, captions of ``lang`` burnt in."""
    for tool in ("ffmpeg", "edge-tts"):
        if not shutil.which(tool):
            print(f"{tool} not found", file=sys.stderr)
            return 1
    if not (assets / "v7" / "intro_light_2d.mp4").exists():
        print(f"intro not found under {assets} (use --assets)", file=sys.stderr)
        return 1
    vdir = DIST / "video"
    work = vdir / f"main_{lang}_parts"
    work.mkdir(parents=True, exist_ok=True)
    voice = voice_beats(lang, vdir / "voice")
    secs = {bid: round(d, 2) for bid, (_, d) in voice.items()}
    print(f"[{lang}] voice per beat (s): " + ", ".join(f"{b} {d:.2f}" for b, d in secs.items()))
    beats = V.timed(V.MAIN_TEXT, secs)
    total = beats[-1][2] + _frames(V.FINAL_HOLD) / V.FPS
    if total > 180:
        print(f"FAIL: [{lang}] {total:.1f}s is over 3:00; shorten the text in tools/video_cues.py (speech is never sped up)", file=sys.stderr)
        return 1
    if lang == "en" and any(abs(secs[b] - V.EN_SECONDS[b]) > 0.05 for b in secs):
        print("note: English voice lengths differ from EN_SECONDS in tools/video_cues.py; paste the line above there and rerun "
              "python -m tools video-assets so the committed SRT follow the voice")
    for p in problems(beats, lang, weight=lang):
        print(f"warning: {p}")
    (work / f"main.{lang}.srt").write_text(srt(beats, lang, weight=lang), encoding="utf-8", newline="\n")
    shutil.copyfile(work / f"main.{lang}.srt", vdir / f"{OUT_STEM}-{lang}.srt")
    cmds, notes = picture_plan(beats, theme, assets, work)
    cmds.append((audio_cmd(beats, voice, assets / "v7" / "intro_light_2d.mp4", total, work / "mix.wav", bed), work / "mix.wav"))
    (work / "list.txt").write_text("".join(f"file '{p.name}'\n" for _, p in cmds[:-1]), encoding="utf-8")
    final = vdir / f"{OUT_STEM}-{lang}.mp4"
    cmds.append((["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt", "-i", "mix.wav",
                  "-vf", f"subtitles=main.{lang}.srt:force_style='{SUB_STYLE}'", "-map", "0:v", "-map", "1:a",
                  "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(V.FPS),
                  "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(final)], final))
    (work / "build.sh").write_text("#!/bin/sh\n# run from this folder; rebuilds the video from the parts\n" +
                                   "\n".join(subprocess.list2cmdline(c) for c, _ in cmds) + "\n", encoding="utf-8")
    for cmd, out in cmds:
        r = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
        if r.returncode:
            print(f"FAIL: ffmpeg step {out.name}: {r.stderr[-400:]}", file=sys.stderr)
            return 1
    for n in notes:
        print(f"[{lang}] {n}")
    print(f"[{lang}] {final.relative_to(ROOT).as_posix()} planned {total:.2f}s")
    return 0


def probe(path: Path) -> dict:
    import json

    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height",
                        "-of", "json", str(path)], capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), {})
    return {"duration": float(j["format"]["duration"]), "width": v.get("width"), "height": v.get("height"),
            "vcodec": v.get("codec_name"), "acodec": a.get("codec_name")}


def loudness(path: Path) -> tuple[float | None, float | None]:
    """Integrated loudness (LUFS) and true peak (dBTP) from ffmpeg's EBU R128 meter."""
    r = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-map", "0:a:0", "-filter:a", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True)
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    pk = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    return (float(i.group(1)) if i else None, float(pk.group(1)) if pk and pk.group(1) != "-inf" else None)


def output_problems(info: dict, lufs: float | None, peak: float | None, limit: float = 180.0) -> list[str]:
    bad = []
    if info["duration"] > limit:
        bad.append(f"longer than {limit:g}s")
    if (info["width"], info["height"]) != (1920, 1080):
        bad.append(f"resolution {info['width']}x{info['height']}")
    if info["vcodec"] != "h264" or info["acodec"] != "aac":
        bad.append(f"codecs {info['vcodec']}/{info['acodec']}")
    if lufs is None or not LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]:
        bad.append(f"loudness {lufs} LUFS outside {LUFS_RANGE}")
    if peak is not None and peak > PEAK_MAX:
        bad.append(f"true peak {peak} dBTP over {PEAK_MAX}")
    return bad


def extract_frames(path: Path, out_dir: Path, n: int = 6) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    d = probe(path)["duration"]
    stem = path.stem.replace(OUT_STEM + "-", "main_")
    files = []
    for k in range(n):
        t = d * (k + 0.5) / n
        f = out_dir / f"{stem}_{k + 1}_{int(t // 60)}m{t % 60:04.1f}s.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", str(f)], check=True)
        files.append(f)
    return files


def verify_outputs(paths: list[Path] | None = None) -> int:
    paths = paths or sorted((DIST / "video").glob(f"{OUT_STEM}-*.mp4"))
    if not paths:
        print("no outputs in dist/video (run --voiced first)", file=sys.stderr)
        return 1
    rc = 0
    for p in paths:
        info, (lufs, peak) = probe(p), loudness(p)
        bad = output_problems(info, lufs, peak)
        d = info["duration"]
        print(f"{p.name}: {d:.2f}s ({int(d // 60)}:{d % 60:05.2f}), {info['width']}x{info['height']} {info['vcodec']}/{info['acodec']}, "
              f"loudness {lufs} LUFS, true peak {peak} dBTP -> {'OK' if not bad else 'FAIL: ' + '; '.join(bad)}")
        rc |= bool(bad)
        frames = extract_frames(p, DIST / "video" / "frames")
        print(f"  {len(frames)} frames in dist/video/frames: " + ", ".join(f.name for f in frames))
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools video-assets", description=__doc__.split("\n\n")[0])
    ap.add_argument("--voices", action="store_true", help="edge-tts voice check and 10 s samples (network)")
    ap.add_argument("--assemble", choices=["main", "unstoppable", "all"], help="draft mp4 (main = the voiced English video)")
    ap.add_argument("--voiced", choices=["main"], help="voiced video with burnt-in captions, one per language in --langs")
    ap.add_argument("--langs", default="en", help="comma-separated, of en,kk,ru (with --voiced)")
    ap.add_argument("--no-bed", action="store_true", help="no quiet tone under the voice")
    ap.add_argument("--verify-outputs", action="store_true", help="check every dist/video/ashyq-qor-*.mp4 and extract frames")
    ap.add_argument("--check", action="store_true", help="only check the cue rules")
    ap.add_argument("--assets", type=Path, default=DEFAULT_ASSETS, help="folder with v7/intro_light_2d.mp4 and final/ (narration)")
    ap.add_argument("--theme", default="light", choices=["light", "dark"])
    a = ap.parse_args(argv)
    narr = a.assets / "final"
    if a.check:
        bad = [p for beats, _, _ in VIDEOS.values() for l in LANGS for p in problems(beats, l)]
        print("\n".join(bad) or "subtitle rules: ok")
        return 1 if bad else 0
    if a.voices:
        return voice_check()
    if a.verify_outputs:
        return verify_outputs()
    rc = write_srt(narr if narr.exists() else None)
    if rc:
        return rc
    langs = [x for x in a.langs.split(",") if x]
    if any(x not in LANGS for x in langs):
        print(f"unknown language in {a.langs}", file=sys.stderr)
        return 2
    if a.assemble in ("main", "all") and not a.voiced:
        a.voiced, langs = "main", ["en"]
    if a.assemble in ("unstoppable", "all"):
        rc = assemble("unstoppable", a.assets, a.theme)
    if a.voiced and not rc:
        for lang in langs:
            rc = rc or voiced(lang, a.assets, a.theme, not a.no_bed)
        rc = rc or verify_outputs([DIST / "video" / f"{OUT_STEM}-{l}.mp4" for l in langs])
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
