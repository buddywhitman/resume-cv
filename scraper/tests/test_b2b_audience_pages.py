"""The four audience pages under /intel: render (no DB), JSON-LD parses,
canonicals, internal links resolve, discovery surfaces list them, no unbacked claims."""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import b2b_pages  # noqa: E402
import dashboard  # noqa: E402

BASE = dashboard.PUBLIC_BASE_URL
VALID = {"/intel", "/intel/adopters"} | {f"/intel/{s}" for s in b2b_pages.AUDIENCE_SLUGS}


class TestAudiencePages(unittest.TestCase):
    def test_four_audiences(self):
        self.assertEqual(set(b2b_pages.AUDIENCE_SLUGS), {"universities", "government", "investors", "markets"})

    def test_each_page(self):
        for slug in b2b_pages.AUDIENCE_SLUGS:
            with self.subTest(slug=slug):
                h = dashboard.render_b2b_page(slug)
                self.assertIn(f'<link rel="canonical" href="{BASE}/intel/{slug}">', h)
                self.assertIn('property="og:title"', h)
                self.assertIn('name="description"', h)
                self.assertEqual(h.count("<h1>"), 1)
                self.assertIn(b2b_pages.FACTS["as_of"], h)
                self.assertIn(f"{b2b_pages.FACTS['boards']:,}", h)
                self.assertIn("mailto:hello@guaqai.me", h)
                self.assertIn("How it is measured", h)
                self.assertIn("first saw it", h)
                self.assertGreaterEqual(h.count("<article>"), 5)
                lds = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]
                types = {x["@type"] for x in lds}
                self.assertTrue({"FAQPage", "BreadcrumbList"} <= types, types)
                crumb = next(x for x in lds if x["@type"] == "BreadcrumbList")
                self.assertEqual(crumb["itemListElement"][-1]["item"], f"{BASE}/intel/{slug}")
                for href in re.findall(r'href="(/[^"#]*)', h):
                    if href.startswith(("/assets", "/docs", "/blogs", "/jobs", "/app", "/connectors", "/support")) or href == "/":
                        continue
                    if href.startswith("/intel"):
                        self.assertIn(href, VALID, href)

    def test_no_unbacked_claims(self):
        for slug in b2b_pages.AUDIENCE_SLUGS:
            low = re.sub(r"<[^>]+>", " ", dashboard.render_b2b_page(slug)).lower()
            for banned in ("99.9", "robots.txt", "crawl the whole", "guaranteed", "market share", "outperform"):
                self.assertNotIn(banned, low, (slug, banned))

    def test_hub_links_all_four(self):
        h = dashboard.render_b2b_page()
        for p in VALID - {"/intel", "/intel/adopters"}:
            self.assertIn(f'href="{p}"', h)

    def test_every_organisation_page_carries_the_same_section_nav(self):
        # Owner, 2026-12-24: /adopters had drifted from the audience pages. Later the same day /campus
        # left the section nav: the universities page links it as its main button.
        def nav(h):
            found = re.search(r'<nav class="b-sub".*?</nav>', h, re.S)
            self.assertIsNotNone(found, "no section nav")
            return re.findall(r'href="([^"]+)"', found.group(0))
        expected = nav(dashboard.render_b2b_page("universities"))
        self.assertNotIn("/campus", expected)
        self.assertIn("/intel/adopters", expected)
        pages = {"hub": dashboard.render_b2b_page(), "campus": dashboard.render_campus_page(),
                 "adopters": dashboard.render_adopters_page()[0], "help": dashboard.render_help_page()}
        pages.update({a: dashboard.render_b2b_page(a) for a in b2b_pages.AUDIENCE_SLUGS})
        for name, html in pages.items():
            self.assertEqual(nav(html), expected, name)

    def test_sitemap_llms_robots(self):
        site = dashboard.generate_sitemap_xml()
        txt = dashboard.llms_txt()
        for s in b2b_pages.AUDIENCE_SLUGS:
            self.assertIn(f"{BASE}/intel/{s}</loc>", site)
            self.assertIn(f"{BASE}/intel/{s}", txt)
        self.assertIn("Allow: /intel", dashboard.ROBOTS_TXT)

    def test_b2b_prices_are_not_public(self):
        """Owner decision 2026-12-09: no public B2B pricing or plans table."""
        for a in ("universities", "investors"):
            h = dashboard.render_b2b_page(a)
            self.assertNotIn("US$", h)
            self.assertNotIn('href="#plans"', h)
        self.assertNotIn("US$", dashboard.llms_txt())


class TestInvestorPageMatchesTheProduct(unittest.TestCase):
    def test_every_capability_names_a_tab_an_investor_seat_can_open(self):
        import audience_access
        import help_content
        import labour_market
        mine = {t for t in labour_market.PERSONA_TABS["vc"]} | {t for t, (aud, _l, _d) in help_content.TABS.items() if aud is None}
        labels = {help_content.TABS[t][1] for t in mine}
        for title, _text, where in b2b_pages.AUDIENCES["investors"]["cases"]:
            self.assertIn(where, labels, title)
        self.assertTrue(audience_access.allowed("private_markets", "lm_screener"))

    def test_no_claim_about_funding_rounds_to_come(self):
        import re
        text = " ".join(str(v) for v in b2b_pages.AUDIENCES["investors"].values()).lower()
        self.assertIsNone(re.search(r"before (a|the|its|their) (next )?(round|raise)", text))

if __name__ == "__main__":
    unittest.main()
