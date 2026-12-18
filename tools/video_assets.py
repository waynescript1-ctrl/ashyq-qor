"""python -m tools video-assets: subtitles, a voice check and an ffmpeg draft of the videos.

    video-assets                 write SRT (en, kk, ru) of the main video and the Unstoppable video to docs/video/, check the rules
    video-assets --voices        edge-tts: list voices, confirm en/ru/kk, write a 10 s sample of each (dist/voice); only the narration text goes out
    video-assets --assemble main|unstoppable|all   build the draft mp4 (dist/video) from the clips with English subtitles burnt in
    video-assets --check         only check the rules (what the tests run)

Rules for a cue: at most 2 lines, 42 characters a line, reading speed up to 17 characters a second, at least 1 s on screen.
The kk text is a first draft and needs a native reader before it is published. Drafts have no sound.
"""
from __future__ import annotations

import argparse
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
DEFAULT_ASSETS = Path(r"C:\Users\wayne\Desktop\funpay лоты и заработок\ХАКАТОН\ZCASH\VIDEO_INTRO")
MAX_LINE, MAX_LINES, MAX_CPS, MIN_DUR = 42, 2, 17.0, 1.0
LEAD_IN, TAIL = 0.2, 0.3  # silence at the start and end of a slot
LANGS = {"en": 0, "kk": 1, "ru": 2}
VIDEOS = {"main": (V.MAIN, 180.0, "main"), "unstoppable": (V.UNSTOPPABLE, 90.0, "unstoppable")}
VOICES = {"en": "en-US-AndrewNeural", "ru": "ru-RU-DmitryNeural", "kk": "kk-KZ-DauletNeural"}
PENDING_TITLE = "pending: wallet and testnet beats"
FINAL_CARD = (170.0, 175.0)  # main video: closing card after the last beat


def wrap(text: str) -> list[str]:
    return textwrap.wrap(text, MAX_LINE, break_long_words=False)


def cues(beats, lang: str) -> list[tuple[float, float, str]]:
    """(start, end, text) for one language; timing comes from the English text length, so all languages share it."""
    out, i = [], LANGS[lang]
    for _, a, b, items in beats:
        t0, t1 = a + LEAD_IN, b - TAIL
        total = sum(len(c[0]) for c in items)
        t = t0
        for c in items:
            d = (t1 - t0) * len(c[0]) / total
            out.append((round(t, 3), round(t + d, 3), c[i]))
            t += d
    return out


def problems(beats, lang: str) -> list[str]:
    bad = []
    for s, e, text in cues(beats, lang):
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


def srt(beats, lang: str) -> str:
    rows = [f"{n}\n{stamp(s)} --> {stamp(e)}\n" + "\n".join(wrap(t)) + "\n" for n, (s, e, t) in enumerate(cues(beats, lang), 1)]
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
    """Segment commands in order; the last entry is the concat + burnt-in subtitles."""
    beats = VIDEOS[name][0]
    capture = capture or (CAPTURE if (CAPTURE / theme).exists() else assets / "final" / "clips")
    work = DIST / "video" / f"{name}_parts"
    segs, cmds = [], []
    if name == "main":
        intro = assets / "v7" / "intro_light_2d.mp4"
        p = work / "00_intro.mp4"
        cmds.append((_clip(intro, 10, 10, p), p))
        segs.append(p)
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
    if name == "main":
        p = work / "99_final.mp4"
        cmds.append((_card("Ashyq Qor", "pending: final card with live demo link", FINAL_CARD[1] - FINAL_CARD[0], p), p))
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
    if name == "main" and not (assets / "v7" / "intro_light_2d.mp4").exists():
        print(f"intro not found under {assets} (use --assets)", file=sys.stderr)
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools video-assets", description=__doc__.split("\n\n")[0])
    ap.add_argument("--voices", action="store_true", help="edge-tts voice check and 10 s samples (network)")
    ap.add_argument("--assemble", choices=["main", "unstoppable", "all"], help="build the draft mp4")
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
    rc = write_srt(narr if narr.exists() else None)
    if rc or not a.assemble:
        return rc
    for n in (VIDEOS if a.assemble == "all" else [a.assemble]):
        rc = rc or assemble(n, a.assets, a.theme)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
