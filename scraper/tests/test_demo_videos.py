"""Demo videos: Range serving, cache headers, landing hero, watch page JSON-LD, sitemap, llms.txt.
Files live outside git (DEMO_VIDEOS_DIR); every test uses a temp dir with tiny fake files."""
import io
import json
import os
import re
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path

os.environ.setdefault("SKIP_DB_POOL", "true")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import b2b_pages  # noqa: E402
import dashboard  # noqa: E402
import demo_videos  # noqa: E402

BASE = "https://jobs.guaqai.me"


class Fake:
    """Minimal handler: records status, headers and body."""
    def __init__(self, path="/media/demo/universities/main.mp4", headers=None, command="GET"):
        self.path, self.command, self.wfile = path, command, io.BytesIO()
        self.headers = Message()
        for k, v in (headers or {}).items():
            self.headers[k] = v
        self.status, self.out, self.json = None, {}, None

    def send_response(self, c): self.status = c
    def send_header(self, k, v): self.out[k] = v
    def end_headers(self): pass
    def send_json(self, d, status=200): self.status, self.json = status, d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._root = demo_videos.ROOT
        demo_videos.ROOT = Path(self.tmp.name)
        dashboard._render_b2b_page.cache_clear()

    def tearDown(self):
        demo_videos.ROOT = self._root
        self.tmp.cleanup()
        dashboard._render_b2b_page.cache_clear()

    def put(self, folder, name, data=b"0123456789"):
        p = Path(self.tmp.name) / folder
        p.mkdir(exist_ok=True)
        (p / name).write_bytes(data)

    def upload_all(self, folder="edu"):
        for n, d in (("main.mp4", b"m" * 100), ("hero.webm", b"h" * 50), ("hero.mp4", b"h" * 50),
                     ("teaser.mp4", b"t" * 50), ("poster.jpg", b"p" * 20),
                     ("captions.vtt", b"WEBVTT\n\n00:00.000 --> 00:02.000\nHi\n"),
                     ("chapters.json", json.dumps([{"t": 0, "title": "Start"}, {"t": 65, "title": "Panel"}]).encode())):
            self.put(folder, n, d)


class Films(Base):
    def upload(self, folder):
        self.put(folder, "teaser.mp4", b"t" * 50)
        self.put(folder, "teaser.jpg", b"j" * 20)
        self.put(folder, "teaser.vtt", b"WEBVTT\n\n00:00.400 --> 00:03.000\nThe demo request\ncomes late.\n\n00:05.000 --> 00:06.000\nThe job posting doesn't.\n")

    def test_transcript_drops_cue_timings(self):
        self.upload("edu")
        self.assertEqual(demo_videos.transcript("universities"), "The demo request comes late. The job posting doesn't.")

    def test_every_page_has_a_player_that_loads_nothing_until_played(self):
        for slug in demo_videos.FILMS:
            self.assertEqual(demo_videos.film_html(slug), "")
            self.upload(demo_videos.FOLDERS[slug])
        dashboard._render_b2b_page.cache_clear()
        for slug, (page, _t, _d) in demo_videos.FILMS.items():
            html_ = (dashboard.render_adopters_page(None)[0] if slug == "adopters"
                     else dashboard.render_b2b_page(None if slug == "all" else slug))
            self.assertIn('<video controls preload="none"', html_, page)
            self.assertNotIn("autoplay", html_.split('class="film"')[1].split("</section>")[0], page)
            self.assertIn(f"/media/demo/{slug}/teaser.jpg?v=", html_, page)
            self.assertIn('"VideoObject"', html_, page)
            self.assertIn('property="og:video"', html_, page)
            self.assertIn("The job posting doesn&#x27;t.", html_, page)

    def test_sitemap_adds_video_to_the_existing_url_and_llms_lists_it(self):
        for slug in demo_videos.FILMS:
            self.upload(demo_videos.FOLDERS[slug])
        xml = demo_videos.film_sitemap(dashboard.generate_sitemap_xml(), dashboard.PUBLIC_BASE_URL)
        for page, title, _d in demo_videos.FILMS.values():
            self.assertEqual(xml.count(f"<loc>{dashboard.PUBLIC_BASE_URL}{page}</loc>"), 1)
            entry = xml.split(f"<loc>{dashboard.PUBLIC_BASE_URL}{page}</loc>")[1].split("</url>")[0]
            self.assertIn("<video:content_loc>", entry)
            self.assertIn(title, demo_videos.llms_lines(BASE, b2b_pages.AUDIENCES))


class RangeParsing(unittest.TestCase):
    def test_variants(self):
        p = demo_videos.parse_range
        self.assertEqual(p(None, 100), (0, 99, False))
        self.assertEqual(p("bytes=0-9", 100), (0, 9, True))
        self.assertEqual(p("bytes=90-", 100), (90, 99, True))
        self.assertEqual(p("bytes=-10", 100), (90, 99, True))
        self.assertEqual(p("bytes=50-500", 100), (50, 99, True))
        self.assertIsNone(p("bytes=100-", 100))
        self.assertIsNone(p("bytes=9-3", 100))
        self.assertIsNone(p("bytes=-0", 100))
        self.assertEqual(p("bytes=0-1,5-6", 100), (0, 99, False))   # multi-range: whole file
        self.assertEqual(p("junk", 100), (0, 99, False))


class Serve(Base):
    def test_404_unknown_or_missing(self):
        for slug, name in (("universities", "main.mp4"), ("nope", "main.mp4"), ("universities", "../x"),
                           ("universities", "secret.txt")):
            f = Fake()
            demo_videos.serve(f, slug, name)
            self.assertEqual(f.status, 404, (slug, name))

    def test_full_and_partial(self):
        self.put("edu", "main.mp4", b"0123456789")
        f = Fake()
        demo_videos.serve(f, "universities", "main.mp4")
        self.assertEqual((f.status, f.wfile.getvalue()), (200, b"0123456789"))
        self.assertEqual(f.out["Accept-Ranges"], "bytes")
        self.assertEqual(f.out["Content-Type"], "video/mp4")
        self.assertEqual(f.out["X-Content-Type-Options"], "nosniff")
        f = Fake(headers={"Range": "bytes=2-4"})
        demo_videos.serve(f, "universities", "main.mp4")
        self.assertEqual((f.status, f.wfile.getvalue()), (206, b"234"))
        self.assertEqual(f.out["Content-Range"], "bytes 2-4/10")
        self.assertEqual(f.out["Content-Length"], "3")

    def test_416_and_head(self):
        self.put("edu", "main.mp4")
        f = Fake(headers={"Range": "bytes=50-"})
        demo_videos.serve(f, "universities", "main.mp4")
        self.assertEqual((f.status, f.out["Content-Range"]), (416, "bytes */10"))
        f = Fake(command="HEAD")
        demo_videos.serve(f, "universities", "main.mp4")
        self.assertEqual((f.status, f.wfile.getvalue()), (200, b""))
        self.assertEqual(f.out["Content-Length"], "10")

    def test_cache_headers_and_304(self):
        self.put("edu", "hero.webm")
        f = Fake("/media/demo/universities/hero.webm?v=123")
        demo_videos.serve(f, "universities", "hero.webm")
        self.assertIn("immutable", f.out["Cache-Control"])
        self.assertIn("max-age=31536000", f.out["Cache-Control"])
        f2 = Fake("/media/demo/universities/hero.webm")
        demo_videos.serve(f2, "universities", "hero.webm")
        self.assertEqual(f2.out["Cache-Control"], "public, max-age=3600")
        f3 = Fake(headers={"If-None-Match": f.out["ETag"]})
        demo_videos.serve(f3, "universities", "hero.webm")
        self.assertEqual((f3.status, f3.wfile.getvalue()), (304, b""))


class Landing(Base):
    def test_markers_exist_in_source(self):
        # fails loudly if b2b_pages is edited and a marker lost
        for a in b2b_pages.AUDIENCES:
            body = b2b_pages.audience_page(a, BASE)[2]
            for m in ("<!--vh-open-->", "<!--vh-close-->", "<!--vh-cta-->"):
                self.assertEqual(body.count(m), 1, (a, m))

    def test_hero_is_the_blurred_workspace_screenshot_not_a_video(self):
        # Owner, 2026-12-24: the background films went; a screenshot, blurred, keeps the headline readable.
        for a in b2b_pages.AUDIENCES:
            html = dashboard.render_b2b_page(a)
            self.assertNotIn("<!--vh", html)
            self.assertIn(f"/assets/workspace-{a}.jpg?v=", html)
            self.assertIn("filter:blur(", html)
            self.assertNotIn("<video class=\"vh-v\"", html)
            self.assertNotIn(f"/intel/{a}/demo", html)

    def test_demo_button_and_film_with_files(self):
        self.upload_all()
        html = dashboard.render_b2b_page("universities")
        self.assertIn("/intel/universities/demo", html)
        self.assertNotIn("/media/demo/universities/hero.webm", html)

    def test_universities_pages_lead_with_the_campus_demo(self):
        self.upload_all()
        link = '<a class="btn primary" href="/campus">View live demo</a>'
        page = dashboard.render_b2b_page("universities")
        hero = page[page.index('class="b-cta-row"'):page.index('class="b-asof"')]
        self.assertIn(link, hero)
        self.assertIn('href="/intel/universities/demo">Walkthrough</a>', hero)
        self.assertIn('href="/intel#contact">Start with a free trial</a>', hero)
        self.assertNotIn("mailto:", hero)
        self.assertIn('id="contact"', dashboard.render_b2b_page())
        self.assertIn(link, demo_videos.watch_page("universities", "Universities", "Short.", BASE)[2])
        self.assertNotIn("View live demo", dashboard.render_b2b_page("government"))

    def test_films_start_once_in_view_and_respect_the_visitor(self):
        for needle in ("IntersectionObserver", "prefers-reduced-motion", "saveData", "v.muted=true", "stopped"):
            self.assertIn(needle, demo_videos.FILM_JS)


class Watch(Base):
    def page(self):
        return demo_videos.watch_page("universities", "Universities", "Short.", BASE)

    def test_none_without_main(self):
        self.assertIsNone(self.page())
        self.assertIsNone(dashboard.render_demo_page("universities"))

    def test_jsonld_and_meta(self):
        self.upload_all()
        title, desc, body, ld, head, og = self.page()
        vo = next(x for x in (ld if isinstance(ld, list) else [ld]) if x.get("@type") == "VideoObject")
        self.assertEqual(vo["contentUrl"].split("?")[0], f"{BASE}/media/demo/universities/main.mp4")
        self.assertEqual([c["name"] for c in vo["hasPart"]], ["Start", "Panel"])
        self.assertEqual(vo["hasPart"][1]["startOffset"], 65)
        self.assertIn("og:video", head)
        self.assertIn("twitter:title", head)
        self.assertTrue(og.startswith(BASE) or og.startswith("/"))
        self.assertIn('<track', body)
        self.assertIn("captions.vtt", body)
        self.assertIn("Panel", body)
        self.assertIn("teaser.mp4", body)

    def test_full_page_canonical(self):
        self.upload_all()
        html = dashboard.render_demo_page("universities")
        self.assertIn(f'rel="canonical" href="{BASE}/intel/universities/demo"', html)
        self.assertIn("VideoObject", html)
        self.assertIn("og:type", html)


class Discovery(Base):
    def test_sitemap_llms_robots(self):
        self.assertNotIn("/intel/universities/demo", demo_videos.sitemap_entries(BASE, b2b_pages.AUDIENCE_SLUGS))
        self.upload_all()
        sm = dashboard.sitemap_xml()
        self.assertIn("xmlns:video", sm)
        self.assertIn(f"<loc>{BASE}/intel/universities/demo</loc>", sm)
        self.assertEqual(sm.count("</urlset>"), 1)
        ll = demo_videos.llms_lines(BASE, b2b_pages.AUDIENCES)
        self.assertIn(f"{BASE}/intel/universities/demo", ll)
        self.assertIn("/media/demo/", dashboard._ROBOTS_ALLOW)
        self.assertIn(f"{BASE}/intel/universities/demo", dashboard.llms_txt())


if __name__ == "__main__":
    unittest.main()
