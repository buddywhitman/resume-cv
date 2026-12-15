# B2B demo videos

One narrated, captioned demo per audience: universities (`edu`), government (`gov`), private markets (`vc`) and public markets (`quant`). Each has a chaptered main video, a 30 s teaser, `.srt`/`.vtt` captions and a chapter index.

## Run

```bash
python docs/demos/demo.py warm edu            # cache the API answers once
python docs/demos/demo.py record edu          # desktop pass
python docs/demos/demo.py record edu mobile   # phone pass
python docs/demos/demo.py build edu           # MP4s, captions, chapter index
python docs/demos/gen_docs.py                 # refresh narration.md, shotlist.md, features.md
python docs/demos/captions.py                 # self-check of the caption aligner
```

- Outputs go to `.agent/demo-videos/` (git-ignored): `employed-<aud>-demo.mp4`, `-30s.mp4`, `.srt`, `.vtt`, `-chapters.txt`.
- Set `PYTHONUTF8=1` on Windows.
- `DEMO_OVERLAY=<path>` applies UI from another worktree that is not merged yet. The current videos use the workspace shell from PR #691, so they show UI that production does not have until that PR merges.
- Requirements: `pip install playwright pillow faster-whisper`, the Kokoro-82M model files in `~/kokoro`, ffmpeg, and ssh to the edge node. Demo-seat sign-in tickets are minted there, held in memory and never printed.

## How it works

- `engine.py` records and builds. Narration drives the timeline: each step lasts as long as its spoken line.
- Narration is Kokoro-82M (`af_heart`, speed 0.92), written in the `say=` strings of `scenes_<aud>.py`.
- `captions.py` makes captions from the narration text itself, word for word. faster-whisper supplies only the timing of each word. The current word is highlighted.
- Desktop records at 1920x1146 and is cropped to 1080 lines; phone records at 390x844.
- `acts.py` holds click, scroll and pick helpers; `common.py` signs in the demo seats; `cache.py` replays cached API answers; `overlay.py` serves the unmerged UI.

## Notes

- Use demo accounts only. Name no customers or prospects.
- The panel history is about 80 days; the narration says so.
- Production can be slow on first load: run `warm` before `record`.
- The header workspace `<select>` is inside `#view-org`; use `pick()`, which skips it.
