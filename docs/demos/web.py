"""Web-ready assets per audience -> .agent/demo-web/<aud>/ (git-ignored; large files are served from the edge, not the repo).

main.mp4 (1280p CRF 27), teaser.mp4 (the ~60 s GTM film, 1080p), hero.mp4/.webm (muted 12 s loop, no captions, no audio), poster.jpg,
captions.vtt, chapters.json.  Run: python docs/demos/web.py [aud ...]
"""
import json, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / ".agent" / "demo-videos"
DST = ROOT / ".agent" / "demo-web"
HERO_AT = {"edu": 70, "gov": 60, "vc": 20, "quant": 40}   # a clean, calm product shot after the title card


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, a)], check=True)


def main(auds):
    for a in auds:
        d = DST / a
        d.mkdir(parents=True, exist_ok=True)
        full = SRC / f"employed-{a}-demo.mp4"
        ff("-i", full, "-vf", "scale=1280:-2", "-c:v", "libx264", "-crf", "27", "-preset", "slow", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", d / "main.mp4")
        film = SRC / f"employed-{a}-gtm.mp4"       # the GTM film is the teaser; the 30 s cut of the demo is the fallback
        ff("-i", film if film.exists() else SRC / f"employed-{a}-demo-30s.mp4", "-c:v", "libx264", "-crf", "24", "-preset", "slow",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", d / "teaser.mp4")
        t = HERO_AT[a]
        clean = SRC / a / "tmp" / "body.mp4"   # the master before captions are burnt in (left by `demo.py build`)
        loop = SRC / "gtm" / a / "hero.mp4"     # animated product scenes (`gtm.py --hero`); else 12 s of the demo itself
        ff(*(("-i", loop) if loop.exists() else ("-ss", t, "-t", 12, "-i", clean)), "-an", "-vf", "scale=1280:-2,fade=t=in:d=0.6,fade=t=out:st=11.4:d=0.6", "-c:v", "libx264",
           "-crf", "30", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", d / "hero.mp4")
        ff("-i", d / "hero.mp4", "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-an", d / "hero.webm")
        ff("-ss", 3, "-i", clean, "-frames:v", 1, "-vf", "scale=1280:-2", "-q:v", 3, d / "poster.jpg")
        (d / "captions.vtt").write_bytes((SRC / f"employed-{a}-demo.vtt").read_bytes())
        ch = []
        for line in (SRC / f"employed-{a}-chapters.txt").read_text(encoding="utf-8").splitlines():
            m = re.match(r"(\d+):(\d+)\s+(.*)", line)
            if m:
                ch.append({"t": int(m[1]) * 60 + int(m[2]), "title": m[3]})
        (d / "chapters.json").write_text(json.dumps(ch, indent=1), encoding="utf-8")
        print(a, {p.name: p.stat().st_size for p in d.iterdir()})


if __name__ == "__main__":
    main(sys.argv[1:] or ["edu", "gov", "vc", "quant"])
