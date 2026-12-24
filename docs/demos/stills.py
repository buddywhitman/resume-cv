"""2x product stills for the GTM films, from the demo seats, replaying the cached API answers.

python docs/demos/stills.py <aud> [step ...]   ->  .agent/demo-stills/<aud>/<step>.png + .json (card boxes, css px)
"""
import json
import sys

import engine
from cache import ApiCache
from common import sign_in, tickets
from playwright.sync_api import sync_playwright

BOXES = """() => [...document.querySelectorAll('#view-org h1,#view-org h2,#view-org h3,#view-org h4,#view-org table,#view-org svg')]
  .map(n => { const r = n.getBoundingClientRect(); return [n.tagName, (n.innerText||'').slice(0,50).replace(/\\s+/g,' '), Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })
  .filter(b => b[4] > 60 && b[5] > 8 && b[3] < innerHeight && b[3] + b[5] > 0)"""
SIZE = (1600, 1000)


def shoot(aud, only=()):
    import scenes
    out = engine.ROOT / ".agent" / "demo-stills" / aud
    out.mkdir(parents=True, exist_ok=True)
    T = tickets([aud])
    with sync_playwright() as p:
        b = p.chromium.launch()
        cache = ApiCache(engine.OUT / aud / "api-cache.json", warm=False)
        _, pg, _ = sign_in(b, aud, T[aud], size=SIZE, cache=cache, scale=2)
        for s in scenes.SCENES[aud]["desktop"]:
            if only and s.id not in only and s.id != "open":
                continue
            for f in (s.prep, s.show):
                if f:
                    try:
                        f(pg)
                    except Exception as e:
                        print("  !!", s.id, str(e)[:90])
                    engine.ready(pg, 700, patience=90)
            pg.evaluate("() => { if (window.__dot) window.__dot.style.display = 'none'; }")
            pg.screenshot(path=str(out / f"{s.id}.png"))
            (out / f"{s.id}.json").write_text(json.dumps(pg.evaluate(BOXES)), encoding="utf-8")
            print("  shot", s.id, flush=True)
        b.close()


if __name__ == "__main__":
    shoot(sys.argv[1], sys.argv[2:])
