"""/intel as the data-engine front door: live index strip, product movers, team doors, job-seeker link."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import b2b_pages  # noqa: E402


def row(skill, chg, mentions):
    return {"skill": skill, "share_now_pct": 20.0, "share_change_pts": chg, "mentions_now": mentions}


SNAP = {"as_of": "2026-12-21", "index": 105.1, "chg": {"7": 1.2, "30": 6.9},
        "vendors": {"llm_api": [row("anthropic", 3.99, 900), row("openai", -2.1, 1500), row("tiny", 9.0, 10)],
                    "security": [row("crowdstrike", 2.46, 400), row("okta", -0.3, 300)]}}


class FrontDoor(unittest.TestCase):
    def test_movers_are_the_largest_moves_with_enough_mentions(self):
        names = [r["skill"] for _c, r in b2b_pages.movers(SNAP)]
        self.assertEqual(names, ["anthropic", "crowdstrike", "openai"])   # "tiny" has 10 mentions
        self.assertEqual(b2b_pages.movers(None), [])

    def test_page_leads_with_live_numbers_and_both_doors(self):
        _t, _d, body, _ld = b2b_pages.page("https://jobs.guaqai.me", SNAP)
        self.assertIn("105.1", body)
        self.assertIn("+6.9% in 30 days", body)
        self.assertIn("+3.99 pts", body)
        self.assertIn('href="/index"', body)
        self.assertIn("Looking for a job?", body)
        self.assertIn('id="audiences"', body)
        self.assertIn('id="why"', body)
        self.assertEqual(body.count("<h1"), 1)

    def test_without_a_snapshot_no_index_figure_is_shown(self):
        _t, _d, body, _ld = b2b_pages.page("https://jobs.guaqai.me", None)
        self.assertNotIn("Hiring Index</span>", body)
        self.assertIn("Live roles", body)

    def test_new_24h_shows_only_when_read(self):
        saved = dict(b2b_pages.FACTS)
        try:
            b2b_pages.FACTS.pop("new_24h", None)
            self.assertNotIn("New in 24 hours", b2b_pages.page("https://x", SNAP)[2])
            b2b_pages.FACTS["new_24h"] = 17115
            self.assertIn("17,115", b2b_pages.page("https://x", SNAP)[2])
        finally:
            b2b_pages.FACTS.clear()
            b2b_pages.FACTS.update(saved)


class CategoryLabels(unittest.TestCase):
    def test_every_vendor_category_has_a_reading_label(self):
        import vendors
        self.assertEqual(set(vendors.CATEGORY_LABEL), set(vendors.VENDOR_CATEGORY.values()))
        self.assertEqual(vendors.category_label("bi"), "BI")


if __name__ == "__main__":
    unittest.main()
