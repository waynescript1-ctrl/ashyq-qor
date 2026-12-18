# Video assets: subtitles, voices, draft assembly

`python -m tools video-assets` prepares what the two videos (main, at most 3:00; Unstoppable, 90 s) need before anything is recorded. Slots and texts follow the storyboard; the text lives in `tools/video_cues.py`.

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

Runs `edge-tts --list-voices`, confirms `en-US-AndrewNeural`, `ru-RU-DmitryNeural` and `kk-KZ-DauletNeural`, and writes a 10-second sample of each to the git-ignored `dist` folder (`dist/voice`). The only thing sent to the TTS service is the project's own narration text of beat B1.

## Draft assembly

```
python -m tools video-assets --assemble all
```

Needs `ffmpeg`. Builds `dist/video/main_draft.mp4` (intro, one clip per beat, English subtitles burnt in; 2:55) and `dist/video/unstoppable_draft.mp4` (90 s), 1920x1080 H.264, no sound. The real duration is printed and a draft over its limit fails. Beats that are not recorded yet (wallet, explorer, spend, README, Unstoppable fork) show the card "pending: wallet and testnet beats" with the beat name. Clips come from the `demo-capture` output (see [VIDEO_CAPTURE.md](VIDEO_CAPTURE.md)) or, if that is missing, from `final/clips` under `--assets`. The exact ffmpeg commands are saved as `assemble_<name>.sh` next to the draft.

Draft notes: B2 uses 13 s of `donate` and 8 s of `privacy`; kk and ru are soft tracks, added at the final render. Nothing here is committed except the SRT files and the code.
