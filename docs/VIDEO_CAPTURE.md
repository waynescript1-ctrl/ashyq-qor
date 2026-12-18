# Recording the web clips for the video

`python -m tools demo-capture` records the parts of the walkthrough that can be shown from the web page. It is headless (no window), runs the app on the **mock chain** with a fresh temporary database and publishes nothing. Needs `pip install playwright`, `python -m playwright install chromium`; `ffmpeg` is optional (adds mp4, cuts the load lead-in).

## Record everything

```
python -m tools demo-capture --reset
```

Output: `dist/capture/<dark|light>/<beat>.webm` (+ `.mp4`) and `dist/capture/manifest.json` with each clip's length. `dist/` is git-ignored. The clips are 1920x1080, 30 fps, English, page zoom 125 %, smooth scrolling, a soft cursor dot, no watermark. Pauses follow the storyboard slots (`BEATS` in `tools/demo_capture.py`) so the narrator can speak over them.

## Beats

| Beat | Slot | Shows |
|---|---|---|
| `fund` | 16 s | raised / spent / left, striped strip, "Donors decide" |
| `donate` | 21 s | amount, payment link, QR, "Enter it by hand" |
| `privacy` | 8 s | what the note and region reveal, similar-gifts hint |
| `vote` | 15 s | vote key, weight, "Yes, approve", QR |
| `audit` | 22 s | "Check the fund yourself", viewing key, start block |
| `ask` | 11 s | Ask helper: sourced answer, then an honest "I do not know" |

Not recorded here (listed as `manual` in the manifest): intro card, wallet scan, explorer txid, live-run terminal, audit terminal, Unstoppable app, README limits, final card.

## Re-record one beat

```
python -m tools demo-capture --beats vote --themes light
```

The other clips stay, the manifest keeps their entries. To change timing or steps edit the beat function and its slot in `tools/demo_capture.py`.

## Checks

- `python -m tools demo-capture --check`: no video, fails on any console error (page error, failed request).
- `--fast`: almost no pauses, for tests and a quick look; clips are far shorter than the slots.
- Donor keys made in the browser are fixed per clip, so donor codes repeat between runs. The vote flow uses a public demo fixture key.
- Reset: `--reset` deletes `dist/capture` before recording.
- Then look at every clip once before it goes into the edit.
