# Video assets: subtitles, voices, draft assembly

`python -m tools video-assets` prepares and builds the two videos (main, at most 3:00; Unstoppable, 90 s). The text lives in `tools/video_cues.py`. The main video tells run 2 on public testnet (19 Dec 2026, [LIVE_RUN.md](LIVE_RUN.md)): donations 0.03 and 0.02 TAZ, anchor at 4760906, votes yes 0.03 / no 0.02, spend 0.03 at 4761184 after finality at 4761181, AUDIT PASS 8/8 with zero flagged spends, crosscheck MATCH 6 of 6. It names run 1's early spend in one sentence.

## Subtitles

```
python -m tools video-assets
```

Writes `docs/video/main.{en,kk,ru}.srt` and `docs/video/unstoppable.{en,kk,ru}.srt`. English is the source (the narration); kk and ru follow it cue by cue and share its timing. Rules, enforced with a clear message: at most 2 lines, 42 characters a line, 17 characters a second, 1 s on screen at least. A cue that is too fast fails the command: shorten the text or lengthen the slot.

The Kazakh text is a plain first draft and **needs a native reader** before it is published (`docs/video/KK_NEEDS_NATIVE_REVIEW.txt`). Russian and Kazakh are short and literal, not literary.

## Voice check

```
python -m tools video-assets --voices
```

Runs `edge-tts --list-voices`, confirms `en-US-AndrewNeural`, `ru-RU-DmitryNeural` and `kk-KZ-DauletNeural`, and writes a 10-second sample of each to the git-ignored `dist` folder (`dist/voice`). The only thing sent to the TTS service is the project's own narration text. The kk voice reads the draft kk text: the kk video is a draft until a native reader checks it.

## Voiced video (main)

```
python -m tools demo-capture --reset --themes light     # web clips, mock chain (includes #/verify)
python -m tools demo-capture --explorer --terminal      # CipherScan pages of run 2 + terminal replays
python -m tools video-assets --voiced main --langs en,kk,ru
python -m tools video-assets --verify-outputs
```

Needs `ffmpeg`, `edge-tts` and Pillow. For each language it voices every beat with edge-tts (`en-US-AndrewNeural`, `kk-KZ-DauletNeural`, `ru-RU-DmitryNeural`; only the narration text is sent), measures each beat's voice, and gives the beat that length plus 0.5 s before and 0.7 s after. Speech is never sped up: the pictures of a beat share its length by weight (`VISUALS` in `tools/video_cues.py`) and each clip is trimmed or holds its last frame. Lengths are whole frames at 30 fps, so voice, picture and captions stay on one clock. The mix is the intro's own sound, the voice, and a quiet generated tone (three sines about -45 dBFS; `--no-bed` turns it off), normalised to -16 LUFS. Captions of that language are burnt in.

Output (git-ignored): `dist/video/ashyq-qor-main-<lang>.mp4` (1920x1080 H.264, AAC 48 kHz) and its `.srt`; the parts and an exact `build.sh` in `dist/video/main_<lang>_parts`. A video over 3:00 fails with a message to shorten the text.

`--verify-outputs` prints each output's real duration, resolution, codecs, integrated loudness and true peak (accepted: -18 to -14 LUFS, peak at most -1 dBTP; anything else fails) and writes 6 frames of each to `dist/video/frames/`.

The committed `docs/video/main.*.srt` are timed on the English voice (`EN_SECONDS` in `tools/video_cues.py`; the build prints new lengths if the voice changes). kk and ru there are soft tracks for the English video; the kk and ru videos get their own timing from their own voice.

### What is in the picture

| Beat | Picture | Source |
|---|---|---|
| B1, B2, B9 | fund page, donate flow and privacy hint, Ask helper | web clips, mock chain |
| B3 | **placeholder card** (donor wallet send), then the CipherScan page of the first donation | card; CipherScan, public page |
| B4 | CipherScan page of the anchor (block 4760906), then the vote flow | CipherScan; web clip |
| B5 | CipherScan page of the spend (block 4761184) | CipherScan, public page |
| B6 | "Check the fund yourself" section, then the audit output of run 2 typed out | web clip; replay of `docs/LIVE_RUN.md` |
| B7 | `#/verify`: sample pack passes, tampered sample fails; then the crosscheck output typed out | web clip; replay of `docs/INDEPENDENT_VERIFICATION.md` |
| B8 | **placeholder card** (Unstoppable fork memo journal) | card |
| B10, B11 | limits card, closing card | cards |

The two placeholder cards say "recorded on the emulator in the challenge video": wallet and phone screens are not made here. The terminal beats are drawn from the committed text, not run live, and say so in their title bar. Explorer pages are opened headless, read-only, with scrolling only; if a page does not load or no longer shows its txid, a clean card with the txid and the link replaces it and the capture prints FALLBACK.

## Unstoppable draft

```
python -m tools video-assets --assemble unstoppable
```

Builds the silent `dist/video/unstoppable_draft.mp4` (90 s, English subtitles burnt in). Nothing of it is recorded yet, so every beat shows the card "pending: wallet and testnet beats" with the beat name. The exact ffmpeg commands are saved as `assemble_unstoppable.sh` next to the draft. `--assemble main` builds the voiced English video.

Nothing here is committed except the SRT files and the code.
