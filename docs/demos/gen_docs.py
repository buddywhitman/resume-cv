"""Generate narration scripts, shot lists and chapter lists from scenes_*.py so docs never drift from the videos.

    python docs/demos/gen_docs.py   # writes docs/demos/<aud>/narration.md, shotlist.md and docs/demos/features.md
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import scenes

HERE = pathlib.Path(__file__).parent
NAMES = {"edu": "Universities", "gov": "Government", "vc": "Private markets", "quant": "Public markets"}
feat = ["# Master list of features shown\n\nGenerated from the chapter scripts. Every chapter and tab shown in each video.\n"]
for aud, sc in scenes.SCENES.items():
    d = HERE / aud
    d.mkdir(exist_ok=True)
    steps = sc["desktop"] + sc["mobile"]
    nar = [f"# {NAMES[aud]}: narration script\n\nHook: {sc['meta']['hook']}\n"]
    shot = [f"# {NAMES[aud]}: shot list\n\n| # | Step | Caption | Screen | Zoom ring |\n|---|---|---|---|---|"]
    feat.append(f"\n## {NAMES[aud]}\n")
    n = 0
    for s in steps:
        if s.chapter:
            nar.append(f"\n## {s.chapter}\n")
            feat.append(f"- **{s.chapter}**" + (f" ({', '.join(s.stories)})" if s.stories else ""))
        if s.say:
            nar.append(s.say + "\n")
            n += 1
            shot.append(f"| {n} | {s.id} | {s.cap or ''} | {'silent setup, then narrated' if s.prep else 'narrated'} | {'yes' if s.focus else ''} |")
            if s.cap and not s.chapter:
                feat.append(f"  - {s.cap}" + (f" ({', '.join(s.stories)})" if s.stories else ""))
    nar.append(f"\n## Closing\n\n{sc['meta']['cta']}\n")
    (d / "narration.md").write_text("\n".join(nar), encoding="utf-8")
    (d / "shotlist.md").write_text("\n".join(shot) + "\n", encoding="utf-8")
(HERE / "features.md").write_text("\n".join(feat) + "\n", encoding="utf-8")
print("ok")
