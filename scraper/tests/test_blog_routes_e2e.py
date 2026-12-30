"""Integration tests for blog delivery endpoints in scraper/dashboard.py.

Spawns dashboard.py on a scratch port and tests:
  - GET /blogs, /blogs/
  - GET /blogs/tag/<tag>
  - GET /blogs/<slug> (HTML + schema.org JSON-LD + ToC + E-E-A-T)
  - GET /blogs/<slug>.md (raw Markdown with CORS)
  - Content negotiation on /blogs/<slug> (Accept: text/markdown)
  - GET /blogs/feed.xml (RSS 2.0 / Atom)
  - GET /blogs/index.json (Machine readable JSON)
  - GET /robots.txt (Allow: /blogs/)
  - GET /sitemap.xml (dynamic with <lastmod>)
  - GET /llms.txt, /llms-full.txt
  - GET /<INDEXNOW_KEY>.txt
  - 404 on invalid blog slug
"""
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

PORT = 8104
BASE = f"http://127.0.0.1:{PORT}"
SCRAPER_DIR = Path(__file__).resolve().parent.parent
if str(SCRAPER_DIR) not in sys.path:
    sys.path.insert(0, str(SCRAPER_DIR))
DASHBOARD_PY = SCRAPER_DIR / "dashboard.py"

try:
    from blog_data import BLOG_SLUGS, BLOG_POSTS
except ImportError:
    from scraper.blog_data import BLOG_SLUGS, BLOG_POSTS
INDEXNOW_KEY = os.getenv("INDEXNOW_KEY", "employed-indexnow-4a8b792c68f1418e9508bf0304d44549")


def http_get(path, headers=None):
    req = urllib.request.Request(BASE + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "ignore")


class TestBlogRoutesE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = os.environ.copy()
        env["SKIP_DB_POOL"] = "1"
        env["TESTING"] = "1"
        cls.proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env)
        # Wait for server to bind
        for _ in range(30):
            time.sleep(0.3)
            try:
                with urllib.request.urlopen(f"{BASE}/healthz", timeout=2):
                    break
            except urllib.error.HTTPError as e:
                if e.code in (200, 503):
                    break
            except Exception:
                pass

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    def test_blog_hub_index(self):
        status, headers, body = http_get("/blogs")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn("Engineering &amp; Labor Market Intelligence", body)
        self.assertIn("/blogs/feed.xml", body)
        self.assertIn("/blogs/index.json", body)
        # Every post is linked in the page; those after the first 24 open with the button.
        cards, more = body.count('class="blog-card'), body.count('class="blog-card more"')
        cards -= body.count('class="blog-card-')
        self.assertGreater(cards, 100)
        self.assertEqual(cards - more, 24)
        self.assertIn(f"Show all {cards} posts", body)

        status_slash, _, body_slash = http_get("/blogs/")
        self.assertEqual(status_slash, 200)

    def test_blog_tag_filtering(self):
        status, headers, body = http_get("/blogs/tag/greenhouse")
        self.assertEqual(status, 200)
        self.assertIn("Posts tagged #greenhouse", body)
        self.assertIn("state-of-ats-ingestion-460k-jobs", body)

    def test_blog_post_html_and_structured_data(self):
        slug = "state-of-ats-ingestion-460k-jobs"
        status, headers, body = http_get(f"/blogs/{slug}")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn("State of ATS Ingestion", body)

        # Action bar buttons
        self.assertNotIn("LinkedIn post", body)
        self.assertNotIn("Reddit post", body)
        self.assertNotIn("Copy as Markdown", body)
        self.assertNotIn("Download .md", body)
        self.assertIn("chatgpt.com", body)
        self.assertIn("claude.ai", body)

        # ToC and anchors
        self.assertIn('class="heading-anchor"', body)
        self.assertIn('id="executive-summary-audit-methodology"', body)
        self.assertIn('Table of Contents', body)
        self.assertIn("scroll-margin-top:96px", body)

        # Author E-E-A-T card
        self.assertIn("Pulkit Kumar", body)
        self.assertIn("Lead Systems Architect", body)
        self.assertIn('class="author-avatar-mark"', body)
        self.assertNotIn("Read Public API Docs", body)

        # Structured Data Schema.org
        self.assertIn('application/ld+json', body)
        self.assertIn('"@type": "BlogPosting"', body)
        self.assertIn('"@type": "BreadcrumbList"', body)
        self.assertIn('"@type": "FAQPage"', body)

        # Discovery tags
        self.assertIn(f'<link rel="alternate" type="text/markdown" href="https://jobs.guaqai.me/blogs/{slug}.md">', body)
        self.assertIn('<link rel="describedby" href="https://jobs.guaqai.me/llms.txt">', body)

    def test_blog_post_raw_markdown(self):
        slug = "state-of-ats-ingestion-460k-jobs"
        status, headers, body = http_get(f"/blogs/{slug}.md")
        self.assertEqual(status, 200)
        self.assertIn("text/markdown", headers.get("Content-Type", ""))
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("title: \"State of ATS Ingestion", body)
        self.assertIn("## Executive Summary", body)

    def test_content_negotiation_markdown(self):
        slug = "state-of-ats-ingestion-460k-jobs"
        status, headers, body = http_get(
            f"/blogs/{slug}",
            headers={"Accept": "text/markdown"}
        )
        self.assertEqual(status, 200)
        self.assertIn("text/markdown", headers.get("Content-Type", ""))
        self.assertIn("## Executive Summary", body)

    def test_feed_rss_xml(self):
        status, headers, body = http_get("/blogs/feed.xml")
        self.assertEqual(status, 200)
        self.assertIn("application/rss+xml", headers.get("Content-Type", ""))
        self.assertIn("<rss version=\"2.0\"", body)
        self.assertIn("<channel>", body)
        self.assertIn("state-of-ats-ingestion-460k-jobs", body)

    def test_blog_index_json(self):
        status, headers, body = http_get("/blogs/index.json")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        data = json.loads(body)
        self.assertIn("total_posts", data)
        self.assertGreaterEqual(data["total_posts"], 2)
        self.assertIn("posts", data)
        self.assertEqual(data["posts"][0]["slug"], BLOG_SLUGS[0])

    def test_robots_txt_contains_blogs(self):
        status, _, body = http_get("/robots.txt")
        self.assertEqual(status, 200)
        self.assertIn("Allow: /blogs/", body)
        self.assertIn("Sitemap:", body)

    def test_sitemap_xml_contains_blogs_and_lastmod(self):
        status, _, body = http_get("/sitemap.xml")
        self.assertEqual(status, 200)
        self.assertIn("<loc>https://jobs.guaqai.me/blogs</loc>", body)
        self.assertIn("<loc>https://jobs.guaqai.me/blogs/state-of-ats-ingestion-460k-jobs</loc>", body)
        self.assertIn("<lastmod>", body)

    def test_llms_txt_and_full(self):
        status, _, body = http_get("/llms.txt")
        self.assertEqual(status, 200)
        self.assertIn("## Research & Blog Reports", body)
        self.assertIn("/blogs", body)

        status_full, _, body_full = http_get("/llms-full.txt")
        self.assertEqual(status_full, 200)
        self.assertIn("# Research & Blog Reports", body_full)
        self.assertIn("state-of-ats-ingestion-460k-jobs", body_full)

    def test_indexnow_key_verification_file(self):
        status, _, body = http_get(f"/{INDEXNOW_KEY}.txt")
        self.assertEqual(status, 200)
        self.assertEqual(body.strip(), INDEXNOW_KEY)

    def test_invalid_blog_slug_returns_404(self):
        status, _, body = http_get("/blogs/definitely-non-existent-slug-xyz")
        self.assertEqual(status, 404)

        status_md, _, _ = http_get("/blogs/definitely-non-existent-slug-xyz.md")
        self.assertEqual(status_md, 404)


if __name__ == "__main__":
    unittest.main()
