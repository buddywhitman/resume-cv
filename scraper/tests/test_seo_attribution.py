"""SEO landing attribution: hub and blog CTAs carry utm_source=seo, hub views are tracked,
and the template re-registers landing utm_* after the router has rewritten the URL."""
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


class SeoAttribution(unittest.TestCase):
    def test_hub_cta_has_utm(self):
        self.assertIn("utm_source=seo&amp;utm_medium=hub", (HERE / "job_hubs.py").read_text(encoding="utf-8"))

    def test_blog_cta_has_utm_and_hub_tracked(self):
        s = (HERE / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("/feed?utm_source=seo&utm_medium=blog&utm_campaign={_esc(slug)}", s)
        self.assertIn('event="hub_view"', s)

    def test_template_keeps_landing_utm(self):
        t = (HERE / "dashboard_template.html").read_text(encoding="utf-8")
        self.assertIn("var LANDING_QS = location.search;", t)
        self.assertIn("ph.register_once(lp)", t)


if __name__ == "__main__":
    unittest.main()
