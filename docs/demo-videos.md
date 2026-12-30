---
type: note
title: "demo videos"
---

# Demo videos for the B2B audience pages

Code: `scraper/demo_videos.py`, wired in `scraper/dashboard.py`. Tests: `scraper/tests/test_demo_videos.py`.

## Storage

Video files are **not in git** (the repository is public and the files are large). They live in
`DEMO_VIDEOS_DIR` (default `scraper/demo_store/`, gitignored). On the edge host the app directory is
bind-mounted into the container, so no compose change is needed.

| Audience page | Folder |
|---|---|
| `/intel/universities` | `edu` |
| `/intel/government` | `gov` |
| `/intel/investors` | `vc` |
| `/intel/markets` | `quant` |

## The short film on each landing page

`teaser.mp4` + `teaser.jpg` (poster) + `teaser.vtt` (transcript and optional captions) in a folder put
a player on that page: `edu` `/intel/universities`, `gov` `/intel/government`, `vc` `/intel/investors`,
`quant` `/intel/markets`, `saas` `/intel/adopters`, `all` `/intel`. Nothing downloads until play
(`preload="none"`). The page also gets `VideoObject` JSON-LD with the transcript, `og:video` tags, a
video entry on its sitemap URL and a line in `llms.txt`.

Web encode (from `docs/demos/gtm.py` output; captions are burned into the picture):

```bash
ffmpeg -i film.mp4 -c:v libx264 -preset veryslow -crf 28 -pix_fmt yuv420p -c:a aac -b:a 64k -movflags +faststart teaser.mp4
ffmpeg -ss 9 -i film.mp4 -frames:v 1 -vf scale=1280:-2 -q:v 6 teaser.jpg
```

Each folder may hold `main.mp4`, `teaser.mp4`, `hero.mp4`, `hero.webm`, `poster.jpg`, `captions.vtt`
and `chapters.json` (`[{"t": seconds, "title": "..."}]`). Only these names are served. A missing file
hides its feature; nothing errors.

## Upload

From the folder that holds `edu/ gov/ vc/ quant/`:

```bash
ssh buddywhitman@192.168.1.200 'mkdir -p ~/guaq-ai/employed/scraper/demo_store'
scp -r edu gov vc quant saas all buddywhitman@192.168.1.200:~/guaq-ai/employed/scraper/demo_store/
```

Beta has its own app directory; upload there too to preview before promotion. No restart is needed:
file modification times are part of the page cache key and the media URL.

## Routes

- `/intel/<slug>/demo`: player, captions, chapter buttons that seek (`?t=42` deep link), teaser link,
  share button. 404 until `main.mp4` exists.
- `/media/demo/<slug>/<file>`: HTTP Range (206/416), `HEAD`, ETag/304. URLs with `?v=<mtime>` cache for a
  year as immutable; bare URLs for one hour.
- Landing pages `/intel/<slug>`: muted looping hero with dark overlay and poster fallback, a "Watch the
  demo" button, and reveal-on-scroll. With `prefers-reduced-motion`, data saver or a 2G/3G connection
  the video is not loaded and the poster shows. On narrow screens it loads after the page is idle.

## Discovery

The demo page carries Open Graph video tags, a Twitter title and description, a canonical URL, and
`VideoObject` (with `Clip` chapters) plus breadcrumb JSON-LD. `sitemap.xml` adds a video entry and
`llms.txt` / `llms-full.txt` add a line for every audience that has a `main.mp4`.

On the beta channel the folder is `~/guaq-ai/beta/scraper/demo_store/`. The beta deploy moves it into each new code tree.
