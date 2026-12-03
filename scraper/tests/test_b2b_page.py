"""The public /hiring-intelligence page: renders, is in robots/sitemap/llms.txt, carries
dated figures, and does not make claims the code cannot back (docs/compliance/)."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import b2b_pages  # noqa: E402
import dashboard  # noqa: E402
import organizations  # noqa: E402


class TestB2BPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = dashboard.render_b2b_page()
        main = cls.html.split('<main class="b2b"')[1].split("</main>")[0]
        main = re.sub(r"<(script|style)[ >].*?</\1>", " ", main, flags=re.S)
        cls.text = re.sub(r"<[^>]+>", " ", main)

    def test_renders_in_site_shell_with_seo_basics(self):
        h = self.html
        self.assertIn('<main class="b2b" id="legal-main">', h)
        self.assertIn('<link rel="canonical" href="%s/hiring-intelligence">' % dashboard.PUBLIC_BASE_URL, h)
        self.assertIn('"@type": "FAQPage"', h)
        self.assertIn("meta name=\"description\"", h)
        self.assertEqual(h.count("<h1>"), 1)

    def test_every_figure_is_dated_and_matches_facts(self):
        f = b2b_pages.FACTS
        self.assertIn(f["as_of"], self.text)
        self.assertIn(f"{f['live_postings']:,}", self.text)
        self.assertIn(f"{f['tickers']:,}", self.text)

    def test_sales_contact_is_the_landing_card_contact(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "dashboard_template.html"), encoding="utf-8") as fh:
            tpl = fh.read()
        self.assertIn("mailto:hello@guaqai.me", self.html)
        self.assertIn("tel:+919003037804", self.html)
        self.assertIn("mailto:hello@guaqai.me", tpl)
        self.assertIn("tel:+919003037804", tpl)
        self.assertIn('href="/hiring-intelligence"', tpl)

    def test_no_checkout_and_no_unbacked_claims(self):
        low = self.text.lower()
        for banned in ("robots.txt", "user agent", "user-agent", "99.9", "market share", "alpha",
                       "predicts prices", "guaranteed", "fully compliant", "funding stage:"):
            self.assertNotIn(banned, low.replace("we never call it market share", "")
                             .replace("does the data predict prices", ""), banned)
        self.assertIn("formsubmit.co/ajax/hello@guaqai.me", self.html)
        self.assertIn('name="_honey"', self.html)
        self.assertNotIn("openClerkAuth('sign-in')", self.html)
        self.assertIn("get in touch", low)

    def test_plans_match_enforced_entitlements(self):
        for t in b2b_pages.TIERS:
            ent = organizations.TIERS[t["id"]]
            self.assertEqual(t["seats"], str(ent["seats"]), t["id"])
            calls = ent["api_calls_per_day"]
            self.assertEqual(t["calls"], "Unlimited" if calls is None else f"{calls:,}", t["id"])
            self.assertEqual(t["datasets"] == "Yes", bool(ent["datasets"]), t["id"])
            self.assertEqual(t["history"] == "30 days", ent["intel_history_days"] == 30, t["id"])

    def test_discovery_surfaces(self):
        self.assertIn("/hiring-intelligence", dashboard.ROBOTS_TXT)
        self.assertIn("/hiring-intelligence</loc>", dashboard.SITEMAP_XML)
        self.assertIn("/hiring-intelligence", dashboard.llms_txt())
        self.assertIn("Hiring intelligence for research desks", dashboard.llms_txt())

    def test_no_friction_copy_and_no_s3_claim(self):
        for w in ("rolling out", "s3", "do not have", "not available", "funding stage"):
            self.assertNotIn(w, self.text.lower(), w)

    def test_light_is_the_default_theme(self):
        self.assertIn('setAttribute("data-theme","light")', self.html)


if __name__ == "__main__":
    unittest.main()
