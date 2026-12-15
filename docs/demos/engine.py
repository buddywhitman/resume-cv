"""Narration-driven screen recorder and video builder for the B2B demos.

record: runs an audience's steps (scenes.py) in Playwright 1440x810 video. Each step may have a silent
        `prep` (clicks, waits for data) and a narrated `show`. The wall-clock of both is saved to
        marks.json, so the edit can speed the silent parts up and cut audio exactly under the narrated ones.
build:  TTS (edge-tts, one voice) -> per-clip mux -> title/end cards -> burned captions -> mp4, srt, vtt, 30 s cut.

    python docs/demos/demo.py record edu        # -> .agent/demo-videos/edu/raw/*.webm + marks.json
    python docs/demos/demo.py build edu         # -> .agent/demo-videos/employed-edu-demo.mp4 (+ -30s, .srt, .vtt)
"""
import asyncio
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import time

import captions

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / ".agent" / "demo-videos"
VOICE, SPEED = "af_heart", 0.92
W, H = 1920, 1080           # what the viewer sees (1440x874 is recorded; the 64 px app header is cropped off)
VIEW_H, CROP_TOP = 1146, 66
FONT_B = r"C:\Windows\Fonts\arialbd.ttf"
FONT_K = r"C:\Windows\Fonts\ariblk.ttf"
SHOTS = None
CREAM, INK, LIME = (255, 249, 236), (20, 17, 15), (204, 255, 51)


class Step:
    """One beat. say=narration (None = silent), cap=short label (shot list only; burned captions are the narration, word for word), prep=silent action,
    show=action during narration, focus=css/text locator to ring and zoom on, facts=strings that must be on screen,
    cut=short narration for the 30 s cut (None = not in the cut),
    chapter=role chapter title, stories=user-story ids from docs/research/b2b-users that the step answers."""

    def __init__(self, id, say=None, cap=None, prep=None, show=None, focus=None, zoom=0, facts=(), cut=None, cutcap=None, chapter=None, stories=()):
        self.__dict__.update(locals())


# ---------- TTS ----------
KOKORO = pathlib.Path.home() / "kokoro"
_K = None


def tts(text):
    """Kokoro-82M (open source, runs offline on CPU). One voice for every video."""
    global _K
    OUT.mkdir(parents=True, exist_ok=True)
    d = OUT / "tts"
    d.mkdir(exist_ok=True)
    f = d / (hashlib.sha1(f"kokoro{VOICE}{SPEED}{text}".encode()).hexdigest()[:16] + ".wav")
    if not f.exists():
        import soundfile as sf
        from kokoro_onnx import Kokoro
        _K = _K or Kokoro(str(KOKORO / "kokoro-v1.0.onnx"), str(KOKORO / "voices-v1.0.bin"))
        samples, sr = _K.create(text, voice=VOICE, speed=SPEED, lang="en-us")
        sf.write(str(f), samples, sr)
    return f


def dur(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                                capture_output=True, text=True, check=True).stdout)


# ---------- record ----------
def ring(pg, target):
    """Draw a ring round the element, return its box as fractions of the viewport (for the zoom)."""
    loc = pg.locator(target).first if isinstance(target, str) else target
    loc.scroll_into_view_if_needed(timeout=4000)
    pg.wait_for_timeout(350)
    b = loc.bounding_box()
    if not b:
        return None
    pg.evaluate("""b => { document.getElementById('__ring')?.remove(); const r = document.createElement('div'); r.id='__ring';
        Object.assign(r.style,{position:'fixed',left:(b.x-8)+'px',top:(b.y-8)+'px',width:(b.width+16)+'px',height:(b.height+16)+'px',
        border:'3px solid #111',borderRadius:'10px',boxShadow:'0 0 0 4px #d4ff3a, 0 0 0 9999px rgba(0,0,0,.08)',zIndex:2147483000,pointerEvents:'none'});
        document.body.appendChild(r); }""", b)
    return [(b["x"] + b["width"] / 2) / W, (b["y"] + b["height"] / 2 - CROP_TOP) / H, min(b["width"] / W, 1)]


def unring(pg):
    pg.evaluate("document.getElementById('__ring')?.remove()")


BUSY = r"warming up|still building|running right now|Request failed|Retry in a few|Loading"


def ready(pg, extra=1200, patience=150):
    """Wait until the page has real content: no skeleton text, and click Retry when the server says it is busy."""
    try:
        pg.wait_for_load_state("networkidle", timeout=25000)
    except Exception:
        pass
    t_end = time.monotonic() + patience
    while time.monotonic() < t_end:
        try:
            txt = pg.evaluate("() => (document.querySelector('#view-org')||document.body).innerText.slice(0, 20000)")
        except Exception:
            break
        if not re.search(BUSY, txt):
            break
        try:
            for b in pg.locator("#view-org button", has_text=re.compile(r"^\s*Retry\s*$")).all()[:6]:
                if b.is_visible():
                    b.click(timeout=1500)
        except Exception:
            pass
        pg.wait_for_timeout(6000)
    pg.wait_for_timeout(extra)


def run_steps(pg, steps, t0, name, log):
    """Execute steps; append timeline entries to log with times relative to video start (t0)."""
    now = lambda: time.monotonic() - t0
    for s in steps:
        unring(pg)
        a = now()
        if s.prep:
            try:
                s.prep(pg)
            except Exception as e:
                print(f"  !! {s.id}: prep failed {str(e)[:100]}")
        ready(pg, 600 if s.prep else 0)
        if s.facts:
            try:
                pg.wait_for_function("fs => { const t = (document.querySelector('#view-org')||document.body).innerText; return fs.every(f => t.includes(f)); }",
                                     arg=list(s.facts), timeout=12000)
            except Exception:
                pass
        b = now()
        if b - a > 0.3:
            log.append(dict(kind="prep", id=s.id, t0=a, t1=b))
        if not s.say and not s.show:
            continue
        text = pg.evaluate("() => (document.querySelector('#view-org')||document.body).innerText") if s.facts else ""
        miss = [f for f in s.facts if f not in text]
        if miss:
            print(f"  !! {s.id}: not on screen: {miss}")
        zoom = None
        if s.focus:
            try:
                zoom = ring(pg, s.focus(pg) if callable(s.focus) else s.focus)
            except Exception as e:
                print(f"  !! {s.id}: focus failed {str(e)[:60]}")
        c = now()
        d = dur(tts(s.say)) if s.say else 1.5
        if s.show:
            try:
                s.show(pg)
            except Exception as e:
                print(f"  !! {s.id}: show failed {str(e)[:80]}")
        left = c + d + 0.9 - now()
        if left > 0:
            pg.wait_for_timeout(int(left * 1000))
        try:
            if re.search(BUSY, pg.evaluate("() => (document.querySelector('#view-org')||document.body).innerText.slice(0, 20000)")):
                print(f"  !! {s.id}: a card was still loading/failed on screen")
        except Exception:
            pass
        if SHOTS:
            pg.screenshot(path=str(SHOTS / f"{s.id}.png"))
        log.append(dict(kind="say", id=s.id, t0=c, t1=now(), say=s.say, cap=s.cap, zoom=zoom if s.zoom else None,
                        z=s.zoom, cut=s.cut, cutcap=s.cutcap, chapter=s.chapter))
        print(f"  {s.id:<18} prep {b - a:5.1f}s  say {now() - c:5.1f}s")


# ---------- build ----------
def sh(*a):
    for k in range(3):                      # the work tree is on a sync drive; ffmpeg occasionally dies on it
        if subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)]).returncode == 0:
            return
        time.sleep(3)
    raise RuntimeError("ffmpeg failed 3 times: " + " ".join(map(str, a))[:200])


def card(path, kind, title, lines, url="jobs.guaqai.me"):
    """Title/end card rendered in Chromium with the app's own logo CSS and fonts (brand colours from scraper/assets/brand/README.md)."""
    import html
    from playwright.sync_api import sync_playwright
    fd = pathlib.Path.home() / "AppData/Local/Microsoft/Windows/Fonts"
    ff = lambda n, f, w: f"@font-face{{font-family:'{n}';src:url('{(fd / f).as_uri()}');font-weight:{w}}}"
    body = "".join(f"<p>{html.escape(l)}</p>" for l in lines)
    doc = f"""<html><head><style>
{ff('Bricolage Grotesque','BricolageGrotesque-Variable.ttf','200 800')}
{ff('Hanken Grotesk','HankenGrotesk-Variable.ttf','100 900')}
:root{{--ink:#14110F;--cream:#FFF9EC;--lime:#CCFF33}}
*{{box-sizing:border-box;margin:0}}
body{{width:1920px;height:1080px;background:var(--cream);color:var(--ink);font-family:'Hanken Grotesk',sans-serif;padding:110px 120px;position:relative}}
.logo{{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:96px;display:flex;align-items:baseline;letter-spacing:-.04em;white-space:nowrap}}
.emp-box{{background:var(--lime);color:var(--ink);border:8px solid var(--ink);padding:0 20px;box-shadow:8px 8px 0 var(--ink);transform:rotate(-4deg);display:inline-block;margin-right:-4px;line-height:1.1;font-size:104px}}
.emp-text{{text-transform:lowercase;font-size:100px;margin-left:4px}}
.by{{font-family:'Hanken Grotesk',sans-serif;font-size:52px;opacity:.6;font-weight:500;letter-spacing:0;margin-left:32px}}
h1{{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;letter-spacing:-.03em;font-size:{ 108 if kind == 'title' else 96 }px;line-height:1.05;margin-top:{ 150 if kind == 'title' else 120 }px}}
p{{font-size:50px;font-weight:500;line-height:1.35;margin-top:14px;opacity:.85}}
h1+p{{margin-top:44px}}
.url{{position:absolute;left:120px;bottom:90px;background:var(--lime);border:6px solid var(--ink);box-shadow:8px 8px 0 var(--ink);padding:10px 34px;font-size:48px;font-weight:700}}
</style></head><body>
<div class="logo"><span class="emp-box">E</span><span class="emp-text">mployed</span><span class="by">by Guaq AI</span></div>
<h1>{html.escape(title)}</h1>{body}<div class="url">{html.escape(url)}</div></body></html>"""
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": 1920, "height": 1080})
        pg.set_content(doc)
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(500)
        pg.screenshot(path=str(path))
        br.close()


def clip_from_still(png, audio, out, seconds):
    sh("-loop", 1, "-framerate", 30, "-t", seconds, "-i", png, "-i", audio, "-t", seconds, "-vf", "format=yuv420p",
       "-c:v", "libx264", "-crf", 20, "-c:a", "aac", "-ar", 48000, "-ac", 2, "-shortest", out)


def pad_audio(mp3, seconds, out, lead=0.4):
    if mp3 is None:
        sh("-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", seconds, out)
    else:
        sh("-i", mp3, "-af", f"adelay={int(lead * 1000)}:all=1,apad=whole_dur={seconds}", "-t", seconds, "-ar", 48000, "-ac", 2, out)


def srt_time(t, vtt=False):
    h, r = divmod(t, 3600)
    m, s = divmod(r, 60)
    return f"{int(h):02}:{int(m):02}:{s:06.3f}".replace(".", "." if vtt else ",")


def lower_third(path, text):
    """Brand-green tag, top left, for the teaser: names the feature on screen."""
    from PIL import Image, ImageDraw, ImageFont
    fd = pathlib.Path.home() / "AppData/Local/Microsoft/Windows/Fonts/HankenGrotesk-Variable.ttf"
    f = ImageFont.truetype(str(fd), 54)
    try:
        f.set_variation_by_axes([800])
    except Exception:
        pass
    tw = int(f.getlength(text))
    im = Image.new("RGBA", (tw + 80, 104), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, tw + 79, 103), 22, fill=(232, 255, 60, 255))
    d.text((40, 20), text, font=f, fill=(14, 14, 14, 255))
    im.save(path)


def add_music(src, dst, tmp):
    """Self-generated pad (no third-party audio, no licence): A minor chord, slow swell, narration kept on top."""
    m = tmp / "music.wav"
    sh("-f", "lavfi", "-i", "aevalsrc='0.18*(sin(2*PI*110*t)+0.7*sin(2*PI*164.81*t)+0.6*sin(2*PI*220*t)+0.5*sin(2*PI*261.63*t))*(0.75+0.25*sin(2*PI*t/3.2))':s=44100:d=34",
       "-af", "lowpass=f=900,afade=t=in:d=2,afade=t=out:st=29:d=3,volume=0.55", m)
    sh("-i", src, "-i", m, "-filter_complex",
       "[1:a]volume=0.55[m];[m][0:a]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[d];[0:a][d]amix=inputs=2:duration=first:normalize=0[a]",
       "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", dst)


def video_clip(src, a, b, speed, zoom, z, out, audio_wav, portrait=False, tag=None):
    if portrait:
        sc = "scale=-2:1000:flags=lanczos,pad=1920:1080:(ow-iw)/2:40:color=0xFFF9EC"
    else:
        sc = f"crop={W}:{H}:0:{CROP_TOP},scale=1920:1080:flags=lanczos"
    vf = f"trim={a:.3f}:{b:.3f},setpts=(PTS-STARTPTS)/{speed},fps=30,{sc}"
    n = max(1, int((b - a) / speed * 30))
    if zoom and z:
        cx, cy = zoom[0], zoom[1]
        vf += (f",zoompan=z='1+({z}-1)*min(on/24,1)*min(({n}-on)/18,1)':x='max(0,min(iw*{cx:.3f}-iw/zoom/2,iw-iw/zoom))'"
               f":y='max(0,min(ih*{cy:.3f}-ih/zoom/2,ih-ih/zoom))':d=1:s=1920x1080:fps=30")
    T = (b - a) / speed
    if tag:
        fc = (f"[0:v]{vf},format=yuv420p[b];[2:v]format=rgba,fade=t=in:st=0.15:d=0.3:alpha=1,fade=t=out:st={max(0.4, T - 0.4):.2f}:d=0.3:alpha=1[t];"
              f"[b][t]overlay=main_w-overlay_w-60:50:shortest=0,format=yuv420p[v]")
        ins = ("-i", src, "-i", audio_wav, "-loop", 1, "-i", tag)
    else:
        fc = f"[0:v]{vf},format=yuv420p[v]"
        ins = ("-i", src, "-i", audio_wav)
    sh(*ins, "-filter_complex", fc, "-map", "[v]", "-map", 1, "-t", f"{T:.3f}",
       "-c:v", "libx264", "-crf", 20, "-preset", "fast", "-c:a", "aac", "-b:a", "160k", out)


def concat(parts, out):
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{pathlib.Path(p).as_posix()}'\n" for p in parts))
    sh("-f", "concat", "-safe", 0, "-i", lst, "-c", "copy", out)


def build(aud, meta, extra_clips=()):
    """meta: title, hook (say, cap), lines (card text), cta (say, lines). Reads marks.json."""
    base = OUT / aud
    marks = json.loads((base / "marks.json").read_text())
    import shutil
    tmp = base / "tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(exist_ok=True)
    raws = {"desktop": marks["desktop_file"], "mobile": marks.get("mobile_file")}
    parts, spoken = [], []               # spoken: (audio start on the final timeline, wav, script text)
    clock = 0.0

    def add_cards(kind, say, title, lines, name):
        nonlocal clock
        png = tmp / f"{name}.png"
        card(png, kind, title, lines)
        mp3 = tts(say)
        secs = dur(mp3) + 1.2
        wav = tmp / f"{name}.wav"
        pad_audio(mp3, secs, wav, 0.5)
        out = tmp / f"{name}.mp4"
        clip_from_still(png, wav, out, secs)
        parts.append(out)
        spoken.append((clock + 0.5, mp3, say))
        clock += dur(out)

    add_cards("title", meta["hook"], meta["title"], meta["lines"], "00-title")
    n = 0
    chapters = []
    cutpool = []                         # (src, a, text, cap, portrait) candidates for the 30 s teaser
    for m in marks["desktop"] + [dict(x, mobile=True) for x in marks.get("mobile", [])]:
        mob = m.get("mobile", False)
        src = raws["mobile" if mob else "desktop"]
        a, b = m["t0"] + marks["offset"], m["t1"] + marks["offset"]
        if m.get("chapter"):
            chapters.append((clock, m["chapter"]))
            if not mob:
                num, _, rest = m["chapter"].partition(". ")
                who, _, what = rest.partition(": ")
                head, sub = (who, what) if what else (rest, "")
                cpng, cmp4 = tmp / f"{n + 1:02d}-chapter.png", tmp / f"{n + 1:02d}-chapter.mp4"
                card(cpng, "end", head, [sub[:1].upper() + sub[1:]] if sub else [])
                cwav = tmp / f"{n + 1:02d}-chapter.wav"
                pad_audio(None, 2.6, cwav)
                clip_from_still(cpng, cwav, cmp4, 2.6)
                parts.append(cmp4)
                clock += dur(cmp4)
        if m.get("cut") and m["kind"] == "say":
            cutpool.append((src, a, m["cut"], m.get("cutcap") or m["cap"], mob, m.get("zoom"), m.get("z")))
        out = tmp / f"{n + 1:02d}-{m['id']}.mp4"
        if m["kind"] == "prep":
            sp = max(1.0, (b - a) / 3.0)       # silent set-up never lasts more than ~3 s on screen, however long the page took
            wav = tmp / f"{n + 1:02d}.wav"
            pad_audio(None, (b - a) / sp, wav)
            video_clip(src, a, b, sp, None, 0, out, wav, mob)
        else:
            mp3 = tts(m["say"]) if m["say"] else None
            wav = tmp / f"{n + 1:02d}.wav"
            pad_audio(mp3, b - a, wav, 0.3)
            video_clip(src, a, b, 1.0, m["zoom"], m["z"], out, wav, mob)
            if mp3:
                spoken.append((clock + 0.3, mp3, m["say"]))
        clock += dur(out)
        parts.append(out)
        n += 1
    add_cards("end", meta["cta"], "Try it on your own data", meta["cta_lines"], "99-end")
    body = tmp / "body.mp4"
    concat(parts, body)
    cs = captions.cues(spoken, dur)
    write_subs(cs, OUT / f"employed-{aud}-demo")
    burn(body, OUT / f"employed-{aud}-demo.mp4", cs, tmp)
    idx = "".join(f"{int(t // 60)}:{int(t % 60):02d} {title}\n" for t, title in chapters)
    (OUT / f"employed-{aud}-chapters.txt").write_text(f"0:00 Introduction\n{idx}{int(clock // 60)}:{int(clock % 60):02d} Try it\n", encoding="utf-8")
    teaser(aud, meta, cutpool, tmp)
    return cs


def teaser(aud, meta, pool, tmp):
    """30 s cut: short hook card, a few clips each under its own one-line narration, end card."""
    t2 = tmp / "cut"
    t2.mkdir(exist_ok=True)
    parts, spoken, clock = [], [], 0.0
    png = t2 / "t.png"
    card(png, "title", meta["title"], meta["lines"])
    mp3 = tts(meta["cut_hook"])
    secs = dur(mp3) + 0.4
    wav = t2 / "t.wav"
    pad_audio(mp3, secs, wav, 0.2)
    clip_from_still(png, wav, t2 / "t.mp4", secs)
    parts.append(t2 / "t.mp4")
    spoken.append((0.3, mp3, meta["cut_hook"]))
    clock = dur(t2 / "t.mp4")
    budget = 30 - secs - 3.6
    for i, (src, a, text, cap, mob, zoom, z) in enumerate(pool):
        mp3 = tts(text)
        L = dur(mp3) + 0.25
        if L > budget:
            continue
        budget -= L
        wav = t2 / f"{i}.wav"
        pad_audio(mp3, L, wav, 0.1)
        tag = t2 / f"{i}-tag.png"
        lower_third(tag, cap)
        # footage plays 1.35x so more of the product fits; audio length stays L
        video_clip(src, a, a + L * 1.35, 1.35, zoom, z, t2 / f"{i}.mp4", wav, mob, tag)
        parts.append(t2 / f"{i}.mp4")
        spoken.append((clock + 0.2, mp3, text))
        clock += dur(t2 / f"{i}.mp4")
    mp3 = tts(meta["cut_cta"])
    secs = dur(mp3) + 0.6
    png2 = t2 / "e.png"
    card(png2, "end", "Try it on your own data", meta["cta_lines"])
    wav = t2 / "e.wav"
    pad_audio(mp3, secs, wav, 0.3)
    clip_from_still(png2, wav, t2 / "e.mp4", secs)
    parts.append(t2 / "e.mp4")
    spoken.append((clock + 0.3, mp3, meta["cut_cta"]))
    body = t2 / "body.mp4"
    concat(parts, body)
    burn(body, t2 / "burnt.mp4", captions.cues(spoken, dur), t2)
    add_music(t2 / "burnt.mp4", OUT / f"employed-{aud}-demo-30s.mp4", t2)


def write_subs(cs, stem):
    rows = [(*captions.span(cs, i), " ".join(w for w, _, _ in c)) for i, c in enumerate(cs)]
    stem.with_suffix(".srt").write_text("".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(rows, 1)), encoding="utf-8")
    stem.with_suffix(".vtt").write_text("WEBVTT\n\n" + "".join(f"{srt_time(a, True)} --> {srt_time(b, True)}\n{t}\n\n" for a, b, t in rows), encoding="utf-8")


def burn(src, dst, cs, tmp):
    (tmp / "c.ass").write_text(captions.ass(cs), encoding="utf-8")
    fd = pathlib.Path.home() / "AppData/Local/Microsoft/Windows/Fonts"
    for f in ("HankenGrotesk-Variable.ttf",):
        shutil.copy(fd / f, tmp / f)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(pathlib.Path(src).resolve()), "-vf", f"ass=c.ass:fontsdir=.",
                    "-c:v", "libx264", "-crf", "21", "-preset", "medium", "-c:a", "copy", "-movflags", "+faststart",
                    str(pathlib.Path(dst).resolve())], check=True, cwd=tmp)
