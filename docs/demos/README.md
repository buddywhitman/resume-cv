# B2B demo videos (WIP)

Recorder + builder for one narrated, captioned demo per audience (universities, government, private markets, public markets).
Status 2026-12-10: pipeline works end to end (Playwright 1440x810 video -> edge-tts `en-IN-NeerjaNeural` narration -> ffmpeg mux, title/end cards, burned captions, .srt/.vtt, chapter index, 30 s teaser, phone segment). Only the **universities** and **government** scripts exist; **vc** and **quant** (private/public markets) are not written yet.

## Run
```
python docs/demos/demo.py record edu            # desktop; then: record edu mobile
python docs/demos/demo.py build edu             # -> .agent/demo-videos/employed-edu-demo.mp4, -30s.mp4, .srt, .vtt, -chapters.txt
```
Needs `pip install edge-tts playwright pillow`, ffmpeg, and ssh to the edge node (demo-seat sign-in tickets are minted there, held in memory, never printed). MP4s stay out of git under `.agent/demo-videos/`.

## Files
- `engine.py` record/build core; `acts.py` click/scroll/pick helpers; `common.py` demo-seat sign-in; `scenes.py` registry; `scenes_<aud>.py` chapters, narration, captions.
- Narration lives in the `say=` strings of each step (plain, no hype; numbers rounded and checked against the page).

## Known issues / next
- Prod is slow and sometimes 502s; recordings need long timeouts. Header workspace `<select>` is inside `#view-org`: always use `pick()` (it skips it).
- Real course plans in `D:/active/academics` were unreadable (cloud placeholders); upload uses `assets/sample-syllabus.txt` (synthetic).
- Re-record after PRs #441 (signals), #483 (map) land; check `gov`/`edu` numbers still match the screen.
- Still to do: `scenes_vc.py`, `scenes_quant.py`, cheat sheets, master feature list, review of the edu recording, mp4 paths here.
