"""CLI: python docs/demos/demo.py record|build <edu|gov|vc|quant> [mobile]"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import engine
from cache import ApiCache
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
        size = (390, 844) if mobile else (1920, 1146)
        cf = base / "api-cache.json"
        cache = ApiCache(cf, warm=False) if cf.exists() else None
        print("  replaying cached API answers" if cache else "  !! no cache: run warm first")
        ctx, pg, t0 = sign_in(b, aud, T[aud], video_dir=base / "raw" / sub, size=size, mobile=mobile, cache=cache)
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


def warm(aud):
    """Visit every step once, unrecorded, so the server's caches are hot before the recorded pass (prod is busy at first load)."""
    import scenes
    T = tickets([aud])
    with sync_playwright() as p:
        b = p.chromium.launch()
        base = engine.OUT / aud
        base.mkdir(parents=True, exist_ok=True)
        cache = ApiCache(base / "api-cache.json", warm=True)
        ctx, pg, _ = sign_in(b, aud, T[aud], cache=cache)
        steps = scenes.SCENES[aud]["desktop"] + scenes.SCENES[aud]["mobile"]
        for st in steps:
            for f in (st.prep, st.show):
                if f:
                    try:
                        f(pg)
                    except Exception as e:
                        print("  warm skip", st.id, str(e)[:60])
                    engine.ready(pg, 500, patience=240)
            cache.save()                   # keep progress if the run is stopped
            print("  warmed", st.id, flush=True)
        cache.save()
        b.close()
    if cache.bad:
        sys.exit(1)                      # chain: warm again, only the failed calls are re-fetched


def build(aud):
    import scenes
    engine.build(aud, scenes.SCENES[aud]["meta"])


if __name__ == "__main__":
    cmd, aud = sys.argv[1], sys.argv[2]
    {"record": lambda: record(aud, *sys.argv[3:]), "build": lambda: build(aud), "warm": lambda: warm(aud)}[cmd]()
