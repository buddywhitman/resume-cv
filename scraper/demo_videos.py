"""Demo videos for the four B2B audience pages (docs/demo-videos.md).

Files never live in git. They sit in DEMO_VIDEOS_DIR (default scraper/demo_store/,
gitignored, on the edge host's bind-mounted app dir), one folder per audience:
    <DEMO_VIDEOS_DIR>/<edu|gov|vc|quant>/{main.mp4,teaser.mp4,hero.mp4,hero.webm,
                                          poster.jpg,captions.vtt,chapters.json}
Everything here degrades to "no video": a missing file hides its feature, never errors.

Pure helpers only; dashboard.py wires the routes (/intel/<slug>/demo, /media/demo/<slug>/<file>).
"""
import datetime
import functools
import html
import json
import os
import re
import struct
from pathlib import Path

ROOT = Path(os.getenv("DEMO_VIDEOS_DIR") or Path(__file__).parent / "demo_store")

# audience page slug (b2b_pages.AUDIENCES) -> storage folder
FOLDERS = {"universities": "edu", "government": "gov", "investors": "vc", "markets": "quant",
           # not audiences: the films on /intel/adopters and on /intel itself
           "adopters": "saas", "all": "all"}

FILES = {
    "main.mp4": "video/mp4", "teaser.mp4": "video/mp4", "hero.mp4": "video/mp4",
    "hero.webm": "video/webm", "poster.jpg": "image/jpeg",
    "captions.vtt": "text/vtt; charset=utf-8", "chapters.json": "application/json",
    "teaser.jpg": "image/jpeg", "teaser.vtt": "text/vtt; charset=utf-8",
}
WIDTH, HEIGHT = 1280, 720   # main.mp4 is recorded 1280x720; used for og:video only


def path_for(slug: str, name: str):
    """The file for (audience slug, whitelisted name), or None if unknown or not uploaded."""
    folder = FOLDERS.get(slug)
    if not folder or name not in FILES:
        return None
    p = ROOT / folder / name
    return p if p.is_file() else None


def media_url(slug: str, name: str, versioned: bool = True) -> str:
    u = f"/media/demo/{slug}/{name}"
    p = path_for(slug, name) if versioned else None
    return f"{u}?v={int(p.stat().st_mtime)}" if p else u


def state(slug: str) -> tuple:
    """Cache key: changes when any file is added, replaced or removed."""
    out = []
    for n in FILES:
        p = path_for(slug, n)
        if p:
            st = p.stat()
            out.append((n, int(st.st_mtime), st.st_size))
    return tuple(out)


def has_demo(slug: str) -> bool:
    return path_for(slug, "main.mp4") is not None


# ---- ranges --------------------------------------------------------------------------

def parse_range(header: str | None, size: int):
    """(start, end, partial) for a Range header, or None when unsatisfiable (416).
    Missing, malformed or multi-range headers get the whole file (RFC 9110 allows it)."""
    full = (0, size - 1, False)
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return full
    a, b = m.groups()
    if a == "":                      # suffix: last N bytes
        n = int(b)
        if n == 0:
            return None
        return (max(size - n, 0), size - 1, True)
    start = int(a)
    end = min(int(b), size - 1) if b else size - 1
    if start >= size or end < start:
        return None
    return (start, end, True)


def serve(h, slug: str, name: str):
    """Send one file with Range support. `h` is the request handler."""
    p = path_for(slug, name)
    if not p:
        h.send_json({"error": "Not found"}, status=404)
        return
    st = p.stat()
    size = st.st_size
    etag = f'"{int(st.st_mtime):x}-{size:x}"'
    # URLs carry ?v=<mtime>, so a versioned one never changes; a bare one revalidates hourly.
    cc = ("public, max-age=31536000, immutable" if "v=" in (h.path or "").partition("?")[2]
          else "public, max-age=3600")
    if etag in (h.headers.get("If-None-Match") or ""):
        h.send_response(304)
        h.send_header("ETag", etag)
        h.send_header("Cache-Control", cc)
        h.end_headers()
        return
    r = parse_range(h.headers.get("Range"), size)
    if r is None:
        h.send_response(416)
        h.send_header("Content-Range", f"bytes */{size}")
        h.send_header("Content-Length", "0")
        h.end_headers()
        return
    start, end, partial = r
    h.send_response(206 if partial else 200)
    h.send_header("Content-Type", FILES[name])
    h.send_header("Accept-Ranges", "bytes")
    h.send_header("Cache-Control", cc)
    h.send_header("ETag", etag)
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Content-Length", str(end - start + 1))
    if partial:
        h.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    h.end_headers()
    if getattr(h, "command", "GET") == "HEAD":
        return
    left = end - start + 1
    with open(p, "rb") as f:
        f.seek(start)
        while left > 0:
            chunk = f.read(min(65536, left))
            if not chunk:
                break
            h.wfile.write(chunk)
            left -= len(chunk)


# ---- metadata ------------------------------------------------------------------------

@functools.lru_cache(maxsize=32)
def _mp4_seconds(path: str, mtime: int) -> int | None:
    """Duration from the moov/mvhd box (moov may sit at the end of the file)."""
    try:
        with open(path, "rb") as f:
            pos = 0
            while True:
                f.seek(pos)
                head = f.read(8)
                if len(head) < 8:
                    return None
                size, kind = struct.unpack(">I4s", head)
                if size == 1:
                    size = struct.unpack(">Q", f.read(8))[0]
                if kind == b"moov":
                    data = f.read(min(size, 4 << 20))
                    i = data.find(b"mvhd")
                    if i < 0:
                        return None
                    v = data[i + 4]
                    if v == 1:
                        ts, dur = struct.unpack(">IQ", data[i + 24:i + 36])
                    else:
                        ts, dur = struct.unpack(">II", data[i + 16:i + 24])
                    return round(dur / ts) if ts else None
                if size < 8:
                    return None
                pos += size
    except (OSError, struct.error):
        return None


def duration_seconds(slug: str) -> int | None:
    p = path_for(slug, "main.mp4")
    return _mp4_seconds(str(p), int(p.stat().st_mtime)) if p else None


def iso_duration(sec: int) -> str:
    return f"PT{sec // 60}M{sec % 60}S" if sec >= 60 else f"PT{sec}S"


def chapters(slug: str) -> list:
    """[{t: seconds, title}] sorted, from chapters.json; [] if absent or malformed."""
    p = path_for(slug, "chapters.json")
    if not p:
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        out = [{"t": float(c["t"]), "title": str(c["title"])[:120]} for c in raw]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return sorted(out, key=lambda c: c["t"])


def _day(mtime: float) -> str:
    return datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d")


def uploaded_day(slug: str) -> str:
    p = path_for(slug, "main.mp4")
    return _day(p.stat().st_mtime) if p else ""


def _stamp(t: float) -> str:
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


# ---- the short film on each landing page (teaser.mp4, teaser.jpg, teaser.vtt) ----------

# media slug -> (public page, film title, one-line description)
FILMS = {
    "all": ("/intel", "Hiring intelligence in one minute",
            "A job posting is a public, dated record of what an employer is about to do."),
    "universities": ("/intel/universities", "Hiring intelligence for universities: the film",
                     "Teach what employers are asking for this term."),
    "government": ("/intel/government", "Hiring intelligence for government: the film",
                   "Labour demand read from employers' own job boards, while surveys are still being answered."),
    "investors": ("/intel/investors", "Hiring intelligence for private-market investors: the film",
                  "See hiring at portfolio and target companies before the update arrives."),
    "markets": ("/intel/markets", "Hiring intelligence for public markets: the film",
                "A same-store hiring panel mapped to listed tickers."),
    "adopters": ("/intel/adopters", "Who just started hiring for a tool: the film",
                 "A role that asks for a tool is a budget already spent on it."),
}

FILM_CSS = """
.film{margin:22px auto 26px;max-width:860px}
.film video{display:block;width:100%;height:auto;aspect-ratio:16/9;background:#14110F;border-radius:14px}
.film details{margin-top:10px}.film summary{cursor:pointer;font-weight:700}
.film details p{line-height:1.6;overflow-wrap:anywhere}
"""


def transcript(slug: str) -> str:
    """The words of the film, from its WebVTT cues."""
    p = path_for(slug, "teaser.vtt")
    if not p:
        return ""
    try:
        blocks = re.split(r"\n\s*\n", p.read_text(encoding="utf-8-sig").replace("\r\n", "\n"))
    except (OSError, UnicodeDecodeError):
        return ""
    words = []
    for block in blocks:
        lines = block.strip().split("\n")
        at = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if at is not None:
            words += [line.strip() for line in lines[at + 1:]]
    return " ".join(w for w in words if w)


def film_html(slug: str) -> str:
    """Player plus transcript, or "" until teaser.mp4 is uploaded. No video bytes before play."""
    if not path_for(slug, "teaser.mp4"):
        return ""
    e = html.escape
    title = FILMS[slug][1]
    poster = f' poster="{e(media_url(slug, "teaser.jpg"))}"' if path_for(slug, "teaser.jpg") else ""
    # not "default": the films have their captions in the picture already
    track = (f'<track kind="captions" srclang="en" label="English" src="{e(media_url(slug, "teaser.vtt"))}">'
             if path_for(slug, "teaser.vtt") else "")
    text = transcript(slug)
    more = f"<details><summary>Transcript</summary><p>{e(text)}</p></details>" if text else ""
    return (f'<style>{FILM_CSS}</style><section class="film" aria-label="{e(title)}">'
            f'<video controls preload="none" playsinline width="1920" height="1080"{poster} aria-label="{e(title)}">'
            f'<source src="{e(media_url(slug, "teaser.mp4"))}" type="video/mp4">{track}</video>{more}</section>')


def film_meta(slug: str, base: str):
    """(json-ld blocks, head meta, og:image url or None) for the landing page that holds the film."""
    p = path_for(slug, "teaser.mp4")
    if not p:
        return [], "", None
    e = html.escape
    page, title, desc = FILMS[slug]
    video = base + media_url(slug, "teaser.mp4", False)
    image = base + media_url(slug, "teaser.jpg") if path_for(slug, "teaser.jpg") else None
    mtime = int(p.stat().st_mtime)
    ld = {"@context": "https://schema.org", "@type": "VideoObject", "name": title, "description": desc,
          "uploadDate": _day(mtime), "contentUrl": video, "embedUrl": base + page, "inLanguage": "en",
          "publisher": {"@type": "Organization", "name": "Guaq AI Private Limited",
                        "logo": {"@type": "ImageObject", "url": base + "/assets/brand/logo-square-512.png"}}}
    if image:
        ld["thumbnailUrl"] = [image]
    secs = _mp4_seconds(str(p), mtime)
    if secs:
        ld["duration"] = iso_duration(secs)
    text = transcript(slug)
    if text:
        ld["transcript"] = text
    v = e(video)
    head = (f'<meta property="og:video" content="{v}"><meta property="og:video:secure_url" content="{v}">'
            '<meta property="og:video:type" content="video/mp4"><meta property="og:video:width" content="1920">'
            '<meta property="og:video:height" content="1080">')
    return [ld], head, image


def film_sitemap(xml: str, base: str) -> str:
    """Add a video:video block to the <url> each film's page already has in the sitemap."""
    e = html.escape
    for slug, (page, title, desc) in FILMS.items():
        p = path_for(slug, "teaser.mp4")
        at = xml.find(f"<loc>{base}{page}</loc>")
        end = xml.find("</url>", at)
        if not p or at < 0 or end < 0:
            continue
        mtime = int(p.stat().st_mtime)
        secs = _mp4_seconds(str(p), mtime)
        thumb = base + media_url(slug, "teaser.jpg" if path_for(slug, "teaser.jpg") else "poster.jpg", False)
        block = (f"<video:video><video:thumbnail_loc>{e(thumb)}</video:thumbnail_loc>"
                 f"<video:title>{e(title)}</video:title><video:description>{e(desc)}</video:description>"
                 f"<video:content_loc>{e(base + media_url(slug, 'teaser.mp4', False))}</video:content_loc>"
                 + (f"<video:duration>{secs}</video:duration>" if secs else "")
                 + f"<video:publication_date>{_day(mtime)}T00:00:00+05:30</video:publication_date></video:video>")
        xml = xml[:end] + block + xml[end:]
    return xml


# ---- landing page: cinematic hero + reveal on scroll ----------------------------------

LANDING_CSS = """
.vh{position:relative;overflow:hidden;border-radius:18px;margin:8px 0 0;isolation:isolate;background:#14110F}
.vh-bg{position:absolute;inset:0;z-index:-2;background-size:cover;background-position:center}
.vh-v{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:0;transition:opacity 1.2s ease}
.vh-v.on{opacity:1}
.vh-shade{position:absolute;inset:0;z-index:-1;background:linear-gradient(90deg,rgba(10,8,7,.88),rgba(10,8,7,.55) 60%,rgba(10,8,7,.72))}
.vh-in{padding:clamp(20px,4vw,44px)}
.vh .b-hero{padding-top:0!important}
.b2b .vh h1,.b2b .vh .b-lede,.b2b .vh .b-asof{color:#fff}
.b2b .vh .b-lede{color:rgba(255,255,255,.86)}
.b2b .vh .b-asof{color:rgba(255,255,255,.7)}
.b2b .vh .btn:not(.primary){background:rgba(255,255,255,.12);color:#fff;border-color:rgba(255,255,255,.6)}
@media (prefers-reduced-motion:reduce){.vh-v{display:none}}
.rv-on .rv{opacity:0;transform:translateY(18px);transition:opacity .7s ease,transform .7s ease;transition-delay:var(--rvd,0s)}
.rv-on .rv.in{opacity:1;transform:none}
@media (prefers-reduced-motion:reduce){.rv-on .rv{opacity:1;transform:none;transition:none}}
@media print{.rv-on .rv{opacity:1!important;transform:none!important}.vh-v{display:none}}
"""

REVEAL_JS = """(function(){var rm=matchMedia('(prefers-reduced-motion: reduce)').matches;
if(rm||!('IntersectionObserver' in window))return;
var els=document.querySelectorAll('.b2b-wrap section>h2,.b2b-wrap section>p,.b-uc article,.b-limits>div,.b2b-wrap details,.vh-in h1,.vh-in .b-lede,.vh-in .b-cta-row,.vh-in .b-asof');
var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('in');io.unobserve(e.target)}})},{threshold:.12,rootMargin:'0px 0px -6% 0px'});
var n=0,last=null;els.forEach(function(el){var p=el.parentNode;if(p!==last){n=0;last=p}
el.classList.add('rv');el.style.setProperty('--rvd',Math.min(n++,6)*.07+'s');io.observe(el)});
document.documentElement.classList.add('rv-on')})();"""

HERO_JS = """(function(){var box=document.querySelector('.vh'),v=box&&box.querySelector('.vh-v');if(!v)return;
var c=navigator.connection||{};
if(matchMedia('(prefers-reduced-motion: reduce)').matches||c.saveData||/(^|-)2g$/.test(c.effectiveType||''))return;
function go(){if(v.dataset.go)return;v.dataset.go=1;
var s=v.canPlayType('video/webm')&&v.dataset.webm?v.dataset.webm:v.dataset.mp4;if(!s)return;
v.src=s;v.addEventListener('playing',function(){v.classList.add('on')});var p=v.play();if(p&&p.catch)p.catch(function(){})}
function start(){if(innerWidth<768&&!/(^|-)3g$/.test(c.effectiveType||'')){var f=function(){(window.requestIdleCallback||setTimeout)(go)};
document.readyState==='complete'?f():addEventListener('load',f)}else if(!/(^|-)3g$/.test(c.effectiveType||''))go()}
new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){start();if(v.dataset.go)v.play&&v.play().catch(function(){})}else if(v.dataset.go){v.pause()}})}).observe(box)})();"""


def decorate_landing(body: str, slug: str) -> str:
    """Fill the <!--vh-open-->, <!--vh-close-->, <!--vh-cta--> markers of b2b_pages.audience_page
    and add the reveal-on-scroll layer. Hero and CTA appear only for files that exist."""
    e = html.escape
    hero = path_for(slug, "hero.webm") or path_for(slug, "hero.mp4")
    poster = path_for(slug, "poster.jpg")
    opening = closing = cta = ""
    if hero:
        bg = f' style="background-image:url({e(media_url(slug, "poster.jpg"))})"' if poster else ""
        mp4 = f' data-mp4="{e(media_url(slug, "hero.mp4"))}"' if path_for(slug, "hero.mp4") else ""
        webm = f' data-webm="{e(media_url(slug, "hero.webm"))}"' if path_for(slug, "hero.webm") else ""
        opening = (f'<section class="vh" aria-label="Product demo background"><div class="vh-bg"{bg}>'
                   f'<video class="vh-v" muted loop playsinline preload="none" aria-hidden="true" '
                   f'tabindex="-1"{mp4}{webm}></video></div><div class="vh-shade"></div><div class="vh-in">')
        closing = "</div></section>"
    if has_demo(slug):
        cta = f'<a class="btn" href="/intel/{slug}/demo">Watch the demo</a>'
    body = (body.replace("<!--vh-open-->", opening).replace("<!--vh-close-->", closing + film_html(slug))
            .replace("<!--vh-cta-->", cta))
    js = (HERO_JS if hero else "") + REVEAL_JS
    return body + f"<style>{LANDING_CSS}</style><script>{js}</script>"


# ---- watch page ----------------------------------------------------------------------

WATCH_CSS = """
.dv-wrap{padding-top:24px}
.dv-vid{width:100%;height:auto;aspect-ratio:16/9;background:#14110F;border-radius:14px;display:block}
.dv-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:24px;margin-top:18px}
@media (min-width:900px){.dv-grid{grid-template-columns:minmax(0,2fr) minmax(0,1fr)}}
.dv-ch{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.dv-ch button{all:unset;box-sizing:border-box;display:flex;gap:10px;width:100%;padding:9px 12px;cursor:pointer;
  border:1.5px solid currentColor;border-radius:10px;opacity:.78;overflow-wrap:anywhere}
.dv-ch button:hover,.dv-ch button.on{opacity:1;background:rgba(127,127,127,.16)}
.dv-ch button:focus-visible{outline:3px solid var(--violet,#7c5cff);outline-offset:2px}
.dv-ch time{font-variant-numeric:tabular-nums;font-weight:800;flex:none}
.dv-row{display:flex;flex-wrap:wrap;gap:12px;margin-top:16px}
"""

WATCH_JS = """(function(){var v=document.getElementById('dvVid');if(!v)return;
var bs=[].slice.call(document.querySelectorAll('.dv-ch button'));
function seek(t){v.currentTime=t;var p=v.play();if(p&&p.catch)p.catch(function(){})}
bs.forEach(function(b){b.addEventListener('click',function(){seek(+b.dataset.t);history.replaceState(null,'','?t='+Math.floor(+b.dataset.t))})});
v.addEventListener('timeupdate',function(){var a=null;bs.forEach(function(b){if(+b.dataset.t<=v.currentTime+.25)a=b});bs.forEach(function(b){b.classList.toggle('on',b===a)})});
var m=/[?&]t=(\\d+)/.exec(location.search)||/#t=(\\d+)/.exec(location.hash);
if(m)v.addEventListener('loadedmetadata',function(){v.currentTime=+m[1]},{once:true});
var sh=document.getElementById('dvShare');if(sh)sh.addEventListener('click',function(){var u=location.origin+location.pathname;
if(navigator.share){navigator.share({title:document.title,url:u}).catch(function(){})}else if(navigator.clipboard){navigator.clipboard.writeText(u).then(function(){sh.textContent='Link copied'})}})})();"""


def watch_page(slug: str, nav: str, short: str, base: str):
    """(title, description, body, jsonld, head_extra, og_image) for /intel/<slug>/demo, or None."""
    if not has_demo(slug):
        return None
    e = html.escape
    abs_ = lambda u: base + u  # noqa: E731
    url = f"{base}/intel/{slug}/demo"
    name = f"{nav}: product demo"
    desc = f"Watch a walkthrough of the {nav.lower()} workspace. {short}"
    poster = path_for(slug, "poster.jpg")
    vtt = path_for(slug, "captions.vtt")
    secs = duration_seconds(slug)
    chs = chapters(slug)
    vid = (f'<video id="dvVid" class="dv-vid" controls preload="metadata" playsinline'
           + (f' poster="{e(media_url(slug, "poster.jpg"))}"' if poster else "")
           + f' aria-label="{e(name)}"><source src="{e(media_url(slug, "main.mp4"))}" type="video/mp4">'
           + (f'<track kind="captions" srclang="en" label="English" default src="{e(media_url(slug, "captions.vtt"))}">'
              if vtt else "")
           + "</video>")
    chap_html = ""
    if chs:
        items = "".join(f'<li><button type="button" data-t="{c["t"]:g}"><time>{_stamp(c["t"])}</time>'
                        f'<span>{e(c["title"])}</span></button></li>' for c in chs)
        chap_html = f'<aside aria-labelledby="dvCh"><h2 id="dvCh">Chapters</h2><ol class="dv-ch">{items}</ol></aside>'
    teaser = (f'<a class="btn" href="{e(media_url(slug, "teaser.mp4"))}">Watch the short film</a>'
              if path_for(slug, "teaser.mp4") else "")
    body = (f'<div class="b2b-wrap dv-wrap"><p class="b-crumb"><a class="u" href="/intel">Hiring intelligence</a> / '
            f'<a class="u" href="/intel/{slug}">{e(nav)}</a> / Demo</p>'
            f'<h1>{e(name)}</h1><p class="b-lede">{e(desc)}</p>'
            f'<div class="dv-grid"><div>{vid}</div>{chap_html}</div>'
            f'<div class="dv-row"><a class="btn primary" href="/intel/{slug}">About this workspace</a>{teaser}'
            f'<button type="button" class="btn" id="dvShare">Share this demo</button></div></div>'
            f'<script>{WATCH_JS}</script>')
    ld = {"@context": "https://schema.org", "@type": "VideoObject", "name": name, "description": desc,
          "thumbnailUrl": [abs_(media_url(slug, "poster.jpg", False))] if poster else [],
          "uploadDate": uploaded_day(slug), "contentUrl": abs_(media_url(slug, "main.mp4", False)),
          "embedUrl": url, "inLanguage": "en",
          "publisher": {"@type": "Organization", "name": "Guaq AI Private Limited",
                        "logo": {"@type": "ImageObject", "url": abs_("/assets/brand/logo-square-512.png")}}}
    if secs:
        ld["duration"] = iso_duration(secs)
    if vtt:
        ld["caption"] = abs_(media_url(slug, "captions.vtt", False))
    if chs:
        ld["hasPart"] = [{"@type": "Clip", "name": c["title"], "startOffset": int(c["t"]),
                          "endOffset": int(chs[i + 1]["t"]) if i + 1 < len(chs) else (secs or int(c["t"]) + 1),
                          "url": f"{url}?t={int(c['t'])}"} for i, c in enumerate(chs)]
    ld = {k: v for k, v in ld.items() if v not in ([], "")}
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Hiring intelligence", "item": f"{base}/intel"},
        {"@type": "ListItem", "position": 2, "name": nav, "item": f"{base}/intel/{slug}"},
        {"@type": "ListItem", "position": 3, "name": "Demo", "item": url}]}
    vurl = e(abs_(media_url(slug, "main.mp4", False)))
    head = (f'<meta property="og:video" content="{vurl}"><meta property="og:video:secure_url" content="{vurl}">'
            f'<meta property="og:video:type" content="video/mp4"><meta property="og:video:width" content="{WIDTH}">'
            f'<meta property="og:video:height" content="{HEIGHT}">'
            f'<meta name="twitter:title" content="{e(name)}"><meta name="twitter:description" content="{e(desc)}">')
    og_image = abs_(media_url(slug, "poster.jpg", False)) if poster else None
    return name, desc, body, [ld, crumbs], head, og_image


# ---- discovery ------------------------------------------------------------------------

def sitemap_entries(base: str, slugs) -> str:
    """<url> blocks (with video:video) for every audience that has a main.mp4."""
    e = html.escape
    out = ""
    for s in slugs:
        if not has_demo(s):
            continue
        poster = path_for(s, "poster.jpg")
        secs = duration_seconds(s)
        out += (f"  <url><loc>{base}/intel/{s}/demo</loc><lastmod>{uploaded_day(s)}</lastmod>"
                f"<changefreq>monthly</changefreq><priority>0.6</priority><video:video>"
                + (f"<video:thumbnail_loc>{e(base + media_url(s, 'poster.jpg', False))}</video:thumbnail_loc>" if poster else "")
                + f"<video:title>{e(s.title())} workspace demo</video:title>"
                f"<video:description>{e(s.title())} workspace walkthrough</video:description>"
                f"<video:content_loc>{e(base + media_url(s, 'main.mp4', False))}</video:content_loc>"
                + (f"<video:duration>{secs}</video:duration>" if secs else "")
                + f"<video:publication_date>{uploaded_day(s)}T00:00:00+05:30</video:publication_date>"
                "</video:video></url>\n")
    return out


def llms_lines(base: str, audiences: dict) -> str:
    films = "".join(f"- [{title}]({base}{page}): {desc} Video with a full transcript on the page.\n"
                    for s, (page, title, desc) in FILMS.items() if path_for(s, "teaser.mp4"))
    return films + "".join(f"- [{a['nav']}: product demo video]({base}/intel/{s}/demo): walkthrough with captions and chapters\n"
                           for s, a in audiences.items() if has_demo(s))
