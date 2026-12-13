import unittest

import hiring_index as hx


def snap():
    pts = [{"d": f"2026-12-{i:02d}", "index": 100 + i * 0.1, "level": 1000 + i} for i in range(1, 13)]
    mv = {"surges": [{"group": "Acme", "key": "Acme", "before": 100, "after": 150, "pct": 50.0}],
          "declines": [{"group": "Beta", "key": "Beta", "before": 200, "after": 120, "pct": -40.0}]}
    sk = {"emerging": [{"skill": "rust", "share_now_pct": 1.2, "share_change_pts": 0.3}],
          "declining": [{"skill": "jquery", "share_now_pct": 0.4, "share_change_pts": -0.2}], "new": []}
    return {"as_of": "2026-12-12", "index": 101.2, "level": 1012, "chg": {"7": 0.8, "30": None, "90": None},
            "series": pts, "method": "Same-store.",
            "companies_movers": {"7": mv, "30": mv},
            "countries": {"7": mv, "30": {"surges": [{"key": "India", "before": 10, "after": 12, "pct": 20.0}], "declines": []}},
            "cities": {}, "skills": {"7": sk, "30": sk}, "sectors": [], "vendors": {}}


class HiringIndexTests(unittest.TestCase):
    def test_commentary_never_says_layoff_as_fact(self):
        text = " ".join(hx.commentary(snap()))
        self.assertIn("Acme", text)
        self.assertIn("not a layoff", text)
        self.assertNotIn("predict", text.lower())

    def test_render_seo_shape(self):
        page = hx.render(snap(), "https://jobs.guaqai.me")
        self.assertLessEqual(len(page["title"]), 60)
        self.assertTrue(25 <= len(page["description"]) <= 160)
        self.assertEqual(page["body"].count("<h1"), 1)
        self.assertEqual(page["canonical"], "https://jobs.guaqai.me/index")
        self.assertEqual(sorted(b["@type"] for b in page["jsonld"]), ["BreadcrumbList", "Dataset", "FAQPage"])

    def test_missing_change_renders_na(self):
        self.assertIn("n/a", hx.render(snap(), "https://x")["body"])

    def test_feeds(self):
        import json
        self.assertEqual(json.loads(hx.to_json(snap()))["as_of"], "2026-12-12")
        self.assertIn("Employed Hiring Index", hx.to_markdown(snap()))

    def test_rss_and_llms(self):
        self.assertIn("<rss", hx.to_rss(snap(), "https://x"))
        self.assertIn("/index.md", hx.llms_lines("https://x"))

    def test_country_scope_is_named(self):
        self.assertEqual(hx.place("us"), "United States")
        self.assertEqual(hx.place("Atlantis"), "Atlantis")
        self.assertIn("United States", hx.render(
            {**snap(), "countries": {"7": snap()["countries"]["7"], "30": {"surges": [{"key": "us", "before": 5, "after": 6, "pct": 20.0}], "declines": []}}},
            "https://x")["body"])

    def test_teaser_links_to_the_index(self):
        h = hx.teaser(snap())
        self.assertIn('href="/index"', h)
        self.assertIn("101.2", h)


if __name__ == "__main__":
    unittest.main()
