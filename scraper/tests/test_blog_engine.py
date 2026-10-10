import json
import re
import sys
import unittest
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parent.parent
if str(SCRAPER_DIR) not in sys.path:
    sys.path.insert(0, str(SCRAPER_DIR))

try:
    from scripts.maintenance.build_blogs import (
        BLOGS_DIR,
        OUTPUT_FILE,
        compile_all_blogs,
        compile_markdown_to_html,
        inline_format,
        slugify,
    )
except ImportError:
    from scraper.scripts.maintenance.build_blogs import (
        BLOGS_DIR,
        OUTPUT_FILE,
        compile_all_blogs,
        compile_markdown_to_html,
        inline_format,
        slugify,
    )

try:
    import blog_data
except ImportError:
    from scraper import blog_data


class TestBlogEngine(unittest.TestCase):
    def test_on_disk_blog_data_matches_in_memory_recompile_verbatim(self):
        """Invariant: build_blogs.py must be deterministic and committed blog_data.py
        must match in-memory recompile verbatim.
        """
        disk_content = OUTPUT_FILE.read_text(encoding="utf-8")
        memory_content = compile_all_blogs(BLOGS_DIR, as_of=blog_data.BLOG_AS_OF)
        self.assertEqual(
            disk_content,
            memory_content,
            "blog_data.py on disk is out of date or non-deterministic! Run 'python scraper/scripts/maintenance/build_blogs.py'."
        )

    def test_future_dated_post_is_withheld_until_due_but_live_posts_stay(self):
        import tempfile
        from pathlib import Path
        src = sorted(BLOGS_DIR.glob("*.md"))[0].read_text(encoding="utf-8")
        def post(slug, when):
            body = re.sub(r"^slug: .*$", f"slug: {slug}", src, count=1, flags=re.M)
            return re.sub(r'^published_at: .*$', f'published_at: "{when}"', body, count=1, flags=re.M)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.md").write_text(post("past-post", "2026-01-01T00:00:00Z"), encoding="utf-8")
            (Path(d) / "b.md").write_text(post("future-post", "2026-12-01T00:00:00Z"), encoding="utf-8")
            early = compile_all_blogs(Path(d), as_of="2026-06-01T00:00:00Z", live_slugs=set())
            self.assertIn("'past-post'", early)
            self.assertNotIn("future-post'", early.split("BLOG_POSTS")[0].split("BLOG_SLUGS")[1])
            self.assertIn("future-post", early.split("BLOG_SLUGS")[0])  # listed in BLOG_SCHEDULED
            due = compile_all_blogs(Path(d), as_of="2026-12-02T00:00:00Z", live_slugs=set())
            self.assertIn("'future-post'", due.split("BLOG_POSTS")[0])
            kept = compile_all_blogs(Path(d), as_of="2026-06-01T00:00:00Z", live_slugs={"future-post"})
            self.assertIn("'future-post'", kept.split("BLOG_POSTS")[0])

    def test_heading_slugification_and_anchor_generation(self):
        self.assertEqual(slugify("Hello World! 123"), "hello-world-123")
        self.assertEqual(slugify("ATS & Pipeline: The Future?"), "ats-pipeline-the-future")

        md = "## Executive Summary\nText\n### Sub Section\nMore"
        html_out, toc, _ = compile_markdown_to_html(md)
        self.assertIn('id="executive-summary"', html_out)
        self.assertIn('id="sub-section"', html_out)
        self.assertEqual(len(toc), 2)
        self.assertEqual(toc[0]["id"], "executive-summary")
        self.assertEqual(toc[0]["level"], 2)
        self.assertEqual(toc[1]["id"], "sub-section")
        self.assertEqual(toc[1]["level"], 3)

    def test_table_compilation(self):
        md = "| Platform | Count |\n| --- | --- |\n| Workday | 100 |"
        html_out, _, _ = compile_markdown_to_html(md)
        self.assertIn('<table class="reftable">', html_out)
        self.assertIn('<th>Platform</th>', html_out)
        self.assertIn('<td>Workday</td>', html_out)

    def test_callout_compilation(self):
        md = "> [!NOTE]\n> This is an important note."
        html_out, _, _ = compile_markdown_to_html(md)
        self.assertIn('class="callout callout-note"', html_out)
        self.assertIn('This is an important note.', html_out)

        md_tip = "> [!TIP]\n> Helpful tip here."
        html_tip, _, _ = compile_markdown_to_html(md_tip)
        self.assertIn('class="callout callout-tip"', html_tip)

    def test_blog_data_exports_have_expected_structures(self):
        self.assertTrue(hasattr(blog_data, "BLOG_SLUGS"))
        self.assertTrue(hasattr(blog_data, "BLOG_POSTS"))
        self.assertTrue(hasattr(blog_data, "BLOG_TAGS"))
        self.assertTrue(hasattr(blog_data, "BLOG_CATEGORIES"))
        self.assertTrue(hasattr(blog_data, "BLOG_RAW_MARKDOWN"))
        self.assertTrue(hasattr(blog_data, "BLOG_INDEX_JSON"))
        self.assertTrue(hasattr(blog_data, "BLOG_FEED_XML"))

        manifest = json.loads(blog_data.BLOG_INDEX_JSON)
        self.assertEqual(manifest["total_posts"], len(blog_data.BLOG_SLUGS))
        self.assertEqual(len(manifest["posts"]), len(blog_data.BLOG_SLUGS))

        self.assertIn("<rss version=\"2.0\"", blog_data.BLOG_FEED_XML)
        self.assertIn("<channel>", blog_data.BLOG_FEED_XML)


if __name__ == "__main__":
    unittest.main()
