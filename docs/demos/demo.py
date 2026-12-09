"""CLI: python docs/demos/demo.py record|build <edu|gov|vc|quant> [mobile]"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import engine
from common import BASE, USERS, sign_in, tickets
from playwright.sync_api import sync_playwright


def record(aud, what=None):
    import scenes
    base = engine.OUT / aud
    (base / "shots").mkdir(parents=True, exist_ok=True)
    engine.SHOTS = base / "shots"
    mf = base / "marks.json"
    marks = json.loads(mf.read_text()) if mf.exists() else {}
    for st in scenes.SCENES[aud]["mobile" if what == "mobile" else "desktop"]:
        if st.say:
            engine.tts(st.say)          # before Playwright starts (its event loop blocks asyncio.run)
    T = tickets([aud])
    with sync_playwright() as p:
        b = p.chromium.launch()
        mobile = what == "mobile"
        sub = "mobile" if mobile else "desktop"
        import shutil
        shutil.rmtree(base / "raw" / sub, ignore_errors=True)
        size = (390, 844) if mobile else (1440, 810)
        ctx, pg, t0 = sign_in(b, aud, T[aud], video_dir=base / "raw" / sub, size=size, mobile=mobile)
        steps = scenes.SCENES[aud]["mobile" if mobile else "desktop"]
        log = []
        engine.run_steps(pg, steps, t0, aud, log)
        ctx.close()
        vid = sorted((base / "raw" / sub).glob("*.webm"))[-1]
        marks[sub] = log
        marks.setdefault("offset", 0.35)
        marks[sub + "_file"] = str(vid)
        mf.write_text(json.dumps(marks, indent=1))
        b.close()


def build(aud):
    import scenes
    engine.build(aud, scenes.SCENES[aud]["meta"])


if __name__ == "__main__":
    cmd, aud = sys.argv[1], sys.argv[2]
    record(aud, *sys.argv[3:]) if cmd == "record" else build(aud)
