"""SEO landing attribution: hub and blog CTAs carry utm_source=seo, hub views are tracked,
and the template re-registers landing utm_* after the router has rewritten the URL."""
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


class SeoAttribution(unittest.TestCase):
    def test_hub_cta_has_utm(self):
        # The hub's sign-up link keeps search attribution (and, since D3, the hub's own intent).
        import job_hubs
        sc = next(iter(job_hubs.PLACES))
        link = job_hubs._cta_link({"kind": "place", "scope": sc})
        self.assertTrue(link.startswith("/?utm_source=seo&utm_medium=hub&utm_campaign=jobs"), link)
        self.assertIn('href="{_e(_cta_link(spec))}" data-carry', (HERE / "job_hubs.py").read_text(encoding="utf-8"))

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
