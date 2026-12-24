"""Shared helpers for the B2B demo recorder: demo-seat sign-in, visible cursor, highlight ring.

Sign-in tickets come from the edge node (same as .agent/e2e-open.py), live in memory only and are
never printed or written to disk.
"""
import json
import subprocess

import overlay

EDGE = "edge-node"          # ssh alias: LAN first, Tailscale otherwise
BASE = "https://jobs.guaqai.me"
# Demo orgs created for testing (e2e-edu / e2e-gov / e2e-vc / e2e-quant). No customer data.
USERS = {"edu": ("user_3MuARcmY33KHzvyUMx63W4uvwQ1", "edu_home"), "gov": ("user_3MuARu0MEvTTRTtIz9sBd8mVfIh", "gov_home"),
         "vc": ("user_3MuASOMYAXs6UhszEnZm9snYgGm", "vc_home"), "quant": ("user_3MuASgfVBsgQo6Ho1jU2a3lIbu1", "overview")}
REMOTE = '''
import os, json, urllib.request
out = {}
for p, uid in %r:
    req = urllib.request.Request("https://api.clerk.com/v1/sign_in_tokens", method="POST",
        data=json.dumps({"user_id": uid, "expires_in_seconds": 900}).encode(),
        headers={"Authorization": "Bearer " + os.environ["CLERK_SECRET_KEY"], "Content-Type": "application/json", "User-Agent": "guaq-e2e/1.0"})
    out[p] = json.load(urllib.request.urlopen(req))["token"]
print(json.dumps(out))
'''

CURSOR_JS = """
(() => { if (window.__dot) return; const d = document.createElement('div'); window.__dot = d;
 Object.assign(d.style, {position:'fixed', width:'24px', height:'24px', borderRadius:'50%',
  background:'rgba(255,255,255,0)', border:'3px solid #14110F', boxShadow:'0 0 0 2px #CCFF33', zIndex:2147483647, left:'-50px', top:'-50px',
  pointerEvents:'none', transform:'translate(-50%,-50%)', transition:'width .1s,height .1s'});
 document.addEventListener('mousemove', e => { d.style.left = e.clientX+'px'; d.style.top = e.clientY+'px'; }, true);
 document.addEventListener('mousedown', () => { d.style.width = d.style.height = '15px'; }, true);
 document.addEventListener('mouseup', () => { d.style.width = d.style.height = '24px'; }, true);
 const st = document.createElement('style'); st.textContent = '::-webkit-scrollbar{display:none}html{scrollbar-width:none}'; (document.head || document.documentElement).appendChild(st);
 const go = () => document.body && document.body.appendChild(d);
 document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', go) : go(); })();
"""


def tickets(personas):
    r = subprocess.run(["ssh", "-o", "ConnectTimeout=10", EDGE, "docker exec -i -w /app job-scraper-dashboard python -"],
                       input=REMOTE % [(p, USERS[p][0]) for p in personas], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("Could not reach the edge node:\n" + r.stderr[-500:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def sign_in(browser, persona, ticket, *, video_dir=None, size=(1920, 1146), scheme="light", mobile=False, cache=None, scale=1):
    """New context signed in as the demo seat; returns (context, page, t0_monotonic)."""
    import time
    kw = dict(viewport={"width": size[0], "height": size[1]}, locale="en-US", color_scheme=scheme, device_scale_factor=scale)
    if mobile:
        kw.update(is_mobile=True, has_touch=True, device_scale_factor=2)
    ctx = browser.new_context(**kw)
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://jobs.guaqai.me")
    ctx.add_init_script(CURSOR_JS)
    page = ctx.new_page()
    for attempt in range(4):                 # the public path is sometimes slow: retry instead of failing the whole run
        try:
            page.goto(BASE + "/", wait_until="commit", timeout=120000)
            page.wait_for_function("window.Clerk && window.Clerk.loaded", timeout=120000)
            break
        except Exception:
            if attempt == 3:
                raise
            page.wait_for_timeout(5000)
    page.evaluate("""async (t) => { const s = await Clerk.client.signIn.create({strategy:'ticket', ticket:t});
        await Clerk.setActive({session: s.createdSessionId}); }""", ticket)
    state = ctx.storage_state()
    ctx.close()
    kw2 = dict(kw, storage_state=state)
    if video_dir:
        kw2.update(record_video_dir=str(video_dir), record_video_size={"width": size[0], "height": size[1]})
    ctx = browser.new_context(**kw2)
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://jobs.guaqai.me")
    ctx.add_init_script(CURSOR_JS)
    if cache:
        cache.attach(ctx)
    overlay.attach(ctx)
    page = ctx.new_page()
    return ctx, page, time.monotonic()
