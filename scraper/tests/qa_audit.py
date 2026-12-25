"""Shared pieces of the site-wide QA suites (test_site_qa_e2e.py, test_perf_budget_e2e.py,
test_ux_paths_e2e.py): which pages to visit, the in-page audit, and a server to run them on.

The audit runs inside the page and returns plain findings, one per real problem a person would
see: the page scrolls sideways, text is cut off at the right edge, text is hard to read against
what is behind it, text is too small, a tap target is too small on a phone, or the header is
crowded on a phone because nothing collapsed into a menu. It never looks at pixels: computed
styles and boxes are cheap, deterministic and say which element is wrong.
"""
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SCRAPER = Path(__file__).resolve().parent.parent
VIEWPORTS = [  # phone, tablet, laptop, wide desktop
    {"name": "390", "width": 390, "height": 844, "mobile": True},
    {"name": "768", "width": 768, "height": 1024, "mobile": True},
    {"name": "1280", "width": 1280, "height": 800, "mobile": False},
    {"name": "1920", "width": 1920, "height": 1080, "mobile": False},
]
THEMES = ("light", "dark")

# Pages that always exist, with or without a database, plus the signed-in app views (the
# dev bypass identity). One page per family is enough: a family shares its template.
FIXED = [
    "/", "/intel", "/blogs", "/docs", "/connectors", "/support", "/help", "/demo", "/bot", "/employers",
    "/privacy-policy", "/terms-of-service",
    "/?e2e_bypass=1", "/feed?e2e_bypass=1", "/settings?e2e_bypass=1", "/profile?e2e_bypass=1",
    "/referrals?e2e_bypass=1",
]
# Interaction states: the same audit after a click, because a menu, drawer or pane that only
# appears on a tap is where layout and contrast bugs hide. Each is tried only where the control
# is visible (a phone-only hamburger is skipped on desktop).
STATES = [
    ("menu", "#bBurger, #landingHamburger, #navHamburger"),
    ("filters", "#filtersToggleBtn"),
]

# Need a database (CI seeds one): included when they answer 200.
DB_PAGES = ["/index", "/jobs", "/map", "/index/archive", "/index/skills"]


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server:
    """dashboard.py on a scratch port, or TEST_BASE_URL when one is given (then nothing starts)."""

    def __init__(self, env_extra=None):
        self.base = os.environ.get("TEST_BASE_URL", "").rstrip("/")
        self.proc = None
        self.env_extra = env_extra or {}

    def __enter__(self):
        if self.base:
            return self
        port = free_port()
        env = dict(os.environ, ENABLE_DEV_BYPASS="true", **self.env_extra)
        self.proc = subprocess.Popen([sys.executable, str(SCRAPER / "dashboard.py"), "--port", str(port)],
                                     cwd=str(SCRAPER), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.base = f"http://127.0.0.1:{port}"
        deadline = time.time() + 150
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.base + "/", timeout=2) as r:
                    if r.status == 200:
                        return self
            except Exception:
                time.sleep(0.5)
        self.__exit__(None, None, None)
        raise RuntimeError("dashboard did not start")

    def __exit__(self, *a):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()


def status(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def pages(base: str, limit_per_family: int = 1) -> list:
    """FIXED, plus database pages that answer, plus one sitemap URL per family not yet covered."""
    out = list(FIXED) + [p for p in DB_PAGES if status(base + p) == 200]
    seen = {re.sub(r"\?.*", "", p).split("/")[1] for p in out}
    try:
        with urllib.request.urlopen(base + "/sitemap.xml", timeout=15) as r:
            locs = re.findall(r"<loc>([^<]+)</loc>", r.read().decode("utf-8", "replace"))
    except Exception:
        locs = []
    counts = {}
    for loc in locs:
        path = re.sub(r"^https?://[^/]+", "", loc) or "/"
        fam = path.split("/")[1] if path != "/" else ""
        depth = path.rstrip("/").count("/")
        key = (fam, depth)
        if fam in seen and depth <= 1:
            continue
        if counts.get(key, 0) >= limit_per_family:
            continue
        counts[key] = counts.get(key, 0) + 1
        out.append(path)
    return list(dict.fromkeys(out))


# Third-party hosts are blocked in the suites: deterministic, fast, and it is what a person with
# an ad blocker or a failed CDN gets, which the page has to survive anyway.
def local_only(base: str):
    host = re.sub(r"^https?://", "", base).split("/")[0]

    async def route(r):
        u = r.request.url
        if u.startswith("data:") or u.startswith("blob:") or re.match(rf"^https?://{re.escape(host)}(/|$)", u):
            await r.continue_()
        else:
            await r.abort()
    return route


async def launch(pw):
    """Chromium for the suites. PW_CHROMIUM points at a preinstalled browser when the pip
    package's own download is missing (a sandbox with a system Chromium)."""
    exe = os.environ.get("PW_CHROMIUM")
    return await pw.chromium.launch(**({"executable_path": exe} if exe else {}))


# Transitions off so a screenshot is not mid-fade, and the toast hidden: it is a timed
# live-region overlay that floats over whatever is under it for three seconds by design
# (CI's seeded feed raised one over /referrals at 390px), not a layout that overlaps.
QUIET_CSS = ("*,*::before,*::after{transition:none!important;animation:none!important;caret-color:transparent!important}"
             "#toast{display:none!important}")


async def set_theme(page, theme: str):
    await page.emulate_media(color_scheme=theme)
    await page.evaluate("""t => { try { localStorage.setItem('theme', t) } catch (e) {}
        document.documentElement.setAttribute('data-theme', t); document.documentElement.style.colorScheme = t; }""", theme)
    await page.wait_for_timeout(60)


# The in-page audit. Returns a list of findings; each has kind, sel (a readable path to the
# element) and details. Kept in one string so every suite runs the same rules.
AUDIT_JS = r"""
(opts) => {
  const vw = document.documentElement.clientWidth, vh = innerHeight, out = [];
  const mobile = vw < 700;
  function path(el){ const parts=[]; for(let e=el; e && e!==document.body && parts.length<4; e=e.parentElement){
      let s=e.tagName.toLowerCase(); if(e.id) { s+='#'+e.id; parts.unshift(s); break; }
      const c=[...e.classList].filter(x=>!/^(on|open|active|show|hidden|js)$/.test(x)).slice(0,2); if(c.length) s+='.'+c.join('.');
      parts.unshift(s);} return parts.join(' > '); }
  const cs = new Map(); function st(e){ let s=cs.get(e); if(!s){ s=getComputedStyle(e); cs.set(e,s);} return s; }
  function shown(el){ for(let e=el; e; e=e.parentElement){ const s=st(e); if(s.display==='none'||s.visibility==='hidden'||+s.opacity===0) return false;
      if(e.getAttribute && e.getAttribute('aria-hidden')==='true') return false; if(e.hidden) return false;
      // A closed <details> keeps layout boxes for its body in Chrome (content-visibility), so
      // anything but its <summary> counts as hidden.
      const d=e.parentElement; if(d && d.tagName==='DETAILS' && !d.open && e.tagName!=='SUMMARY') return false;
      if(typeof e.checkVisibility==='function' && e===el && !e.checkVisibility({contentVisibilityAuto:true})) return false; }
    const r=el.getBoundingClientRect(); return r.width>0 && r.height>0; }
  function srOnly(el){ for(let e=el; e && e!==document.body; e=e.parentElement){ const s=st(e);
      if((s.position==='absolute'||s.position==='fixed') && (s.clip==='rect(0px, 0px, 0px, 0px)' || s.clipPath==='inset(50%)' || (parseFloat(s.width)<=1 && parseFloat(s.height)<=1))) return true; }
    return false; }
  function clippedX(el){ for(let a=el.parentElement; a && a!==document.documentElement; a=a.parentElement){
      const s=st(a); if(/(auto|scroll|hidden|clip)/.test(s.overflowX) && a!==document.body) return true; } return false; }
  function directText(el){ let t=''; for(const n of el.childNodes) if(n.nodeType===3) t+=n.nodeValue; return t.replace(/\s+/g,' ').trim(); }
  function rgba(s){ const m=s.match(/rgba?\(([^)]+)\)/); if(!m) return null; const p=m[1].split(/[ ,\/]+/).filter(Boolean).map(Number);
      return [p[0],p[1],p[2],p.length>3?p[3]:1]; }
  function lum(c){ const f=v=>{v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4)}; return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]); }
  function over(top, bot){ const a=top[3]; return [top[0]*a+bot[0]*(1-a), top[1]*a+bot[1]*(1-a), top[2]*a+bot[2]*(1-a), 1]; }
  function bgOf(el){ const layers=[]; for(let e=el; e; e=e.parentElement){ const s=st(e);
      if(s.backgroundImage && s.backgroundImage!=='none') return null;   // gradient or picture: unknown, skip
      if(s.filter && s.filter!=='none' && /invert|contrast|brightness/.test(s.filter)) return null;
      const c=rgba(s.backgroundColor); if(c && c[3]>0){ layers.push(c); if(c[3]>=0.99) break; } }
    let base=[255,255,255,1]; for(let i=layers.length-1;i>=0;i--) base=over(layers[i], base); return base; }
  function effOpacity(el){ let o=1; for(let e=el; e; e=e.parentElement) o*=+st(e).opacity; return o; }

  // 1. the page scrolls sideways
  const docOver = document.documentElement.scrollWidth - vw;
  if (docOver > 1) out.push({kind:'page-overflow', sel:'html', px:docOver});

  const all = document.body.querySelectorAll('*');
  const reported = new Set();
  for (const el of all) {
    const tag = el.tagName;
    if (tag==='SCRIPT'||tag==='STYLE'||tag==='NOSCRIPT'||tag==='TEMPLATE'||tag==='svg'||el.closest('svg')) continue;
    const r = el.getBoundingClientRect();
    if (r.width===0 || r.height===0) continue;
    const text = directText(el);
    // 2. content cut off at the right edge (partly on screen, partly off), not inside a scroller
    if (r.left < vw-1 && r.right > vw+1 && st(el).position!=='fixed' && !clippedX(el) && shown(el)) {
      let anc=false; for(let a=el.parentElement;a;a=a.parentElement) if(reported.has(a)){anc=true;break;}
      if(!anc){ reported.add(el); out.push({kind:'cut-off', sel:path(el), right:Math.round(r.right), vw}); }
    }
    if (!text || text.length < 2 || r.bottom < 0 || r.top > 30000) continue;
    if (!shown(el) || srOnly(el)) continue;
    const s = st(el), fs = parseFloat(s.fontSize);
    // 3. text too small to read
    if (fs > 0 && fs < (opts.minFont||11) && !/^[\d\s.,%+\-·•|/:]+$/.test(text)) out.push({kind:'tiny-text', sel:path(el), px:fs, text:text.slice(0,40)});
    // 4. contrast (WCAG AA; large text 3:1). Disabled controls and see-through text are exempt.
    if (el.closest('[disabled],[aria-disabled=true]') || effOpacity(el) < 0.95) continue;
    const fg = rgba(s.color); const bg = bgOf(el);
    if (!fg || !bg) continue;
    const f = over(fg, bg); const L1=lum(f), L2=lum(bg); const ratio=(Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
    const large = fs>=24 || (fs>=18.66 && +s.fontWeight>=700);
    if (ratio < (large?3:4.5) - 0.05) out.push({kind:'contrast', sel:path(el), ratio:+ratio.toFixed(2), fg:s.color, bg:'rgb('+bg.slice(0,3).map(Math.round).join(',')+')', text:text.slice(0,40)});
  }
  // 5. text drawn on top of other text (a nav running into the logo, a badge over a title)
  {
    const boxes=[]; const walker=document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const rng=document.createRange();
    for (let n=walker.nextNode(); n && boxes.length<4000; n=walker.nextNode()) {
      if (!n.nodeValue.trim()) continue; const el=n.parentElement; if (!el || el.closest('svg,script,style,noscript,template,select,option')) continue;
      if (!shown(el) || srOnly(el)) continue;
      rng.selectNodeContents(n);
      for (const r of rng.getClientRects()) {   // one box per line, so wrapped text is not one big box
        if (r.width<2 || r.height<2 || r.bottom<0 || r.top>vh*3) continue;
        boxes.push([el, r]);
      }
    }
    boxes.sort((a,b)=>a[1].top-b[1].top);
    const seen=new Set();
    for (let i=0;i<boxes.length;i++) { const [e1,a]=boxes[i];
      for (let j=i+1;j<boxes.length && boxes[j][1].top < a.bottom;j++) { const [e2,b]=boxes[j];
        if (e1===e2 || e1.contains(e2) || e2.contains(e1)) continue;
        const w=Math.min(a.right,b.right)-Math.max(a.left,b.left), h=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
        if (w<=2 || h<=2) continue;
        if (w*h < 0.25*Math.min(a.width*a.height, b.width*b.height)) continue;
        // only when both are actually painted there (not one hidden under an opaque layer)
        const cx=Math.max(a.left,b.left)+w/2, cy=Math.max(a.top,b.top)+h/2;
        if (cy<0 || cy>vh) continue;   // can only judge what is on screen
        const hit=document.elementFromPoint(cx,cy);
        if (!hit) continue;
        const top = (e1===hit||e1.contains(hit)||hit.contains(e1)) ? e1 : (e2===hit||e2.contains(hit)||hit.contains(e2)) ? e2 : null;
        if (!top) continue;
        // the one on top hides the other when anything between it and their common ancestor is opaque
        const under = top===e1 ? e2 : e1; let common=top; while (common && !common.contains(under)) common=common.parentElement;
        let opaque=false; for (let x=hit; x && x!==common; x=x.parentElement) { const c=rgba(st(x).backgroundColor); if ((c && c[3]>0.85) || st(x).backgroundImage!=='none') { opaque=true; break; } }
        if (opaque) continue;
        const k=path(e1)+'|'+path(e2); if (seen.has(k)) continue; seen.add(k);
        out.push({kind:'text-overlap', sel:path(e1), other:path(e2), text:(e1.textContent||'').trim().slice(0,25)+' / '+(e2.textContent||'').trim().slice(0,25)});
      } }
  }
  // 6. tap targets on phones (WCAG 2.5.8: 24 by 24), links inside running text excepted
  if (mobile) {
    const targets=[];
    for (const el of document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=tab]')) {
      if (!shown(el) || srOnly(el)) continue;
      const r = el.getBoundingClientRect(); if (r.bottom<0 || r.top>30000) continue;
      // under an open menu or dialog: not tappable now, so not a target now
      if (r.top>=0 && r.bottom<=vh) { const hit=document.elementFromPoint((r.left+r.right)/2, (r.top+r.bottom)/2);
        if (hit && hit!==el && !el.contains(hit) && !hit.contains(el)) continue; }
      targets.push([el, r]);
    }
    for (const [el, r] of targets) {
      if (Math.min(r.width, r.height) >= 24 - 0.5) continue;
      if (el.tagName==='A') { const p=el.parentElement; if (p && directText(p).length > 0) continue; }
      if (el.type==='checkbox' || el.type==='radio') { const l=el.closest('label'); if (l && l.getBoundingClientRect().height>=24) continue; }
      // WCAG 2.5.8 spacing exception: a 24px square centred on the target touches no other target
      const cx=(r.left+r.right)/2, cy=(r.top+r.bottom)/2, a={l:cx-12,r:cx+12,t:cy-12,b:cy+12};
      let clash=false; for (const [o, q] of targets) { if (o===el || o.contains(el) || el.contains(o)) continue;
        if (q.left < a.r && q.right > a.l && q.top < a.b && q.bottom > a.t) { clash=true; break; } }
      if (!clash) continue;
      out.push({kind:'small-target', sel:path(el), w:Math.round(r.width), h:Math.round(r.height), text:(el.innerText||el.getAttribute('aria-label')||'').trim().slice(0,30)});
    }
    // 7. a crowded phone header: tall, or a row of plain links that never folded into a menu
    const hdr = document.querySelector('header, [role=banner], .topbar, .site-header');
    if (hdr && shown(hdr)) {
      const hr = hdr.getBoundingClientRect();
      if (hr.height > Math.max(120, vh*0.2) && st(hdr).position!=='static') out.push({kind:'tall-header', sel:path(hdr), h:Math.round(hr.height)});
      // links in a row that scrolls sideways are a deliberate pattern (a sub-nav strip), not crowding
      const scrolls=e=>{ for(let a=e.parentElement; a && a!==hdr; a=a.parentElement) if(/(auto|scroll)/.test(st(a).overflowX)) return true; return false; };
      const links=[...hdr.querySelectorAll('nav a, nav button')].filter(e=>shown(e) && !scrolls(e));
      if (links.length > 4) out.push({kind:'crowded-nav', sel:path(hdr), links:links.length});
    }
  }
  return out;
}
"""


async def audit(page, min_font: int = 11) -> list:
    return await page.evaluate(AUDIT_JS, {"minFont": min_font})
