"""/index/vs/<a>-vs-<b>: product head-to-head pages built from the daily index snapshot."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hiring_index as hx  # noqa: E402


def row(skill, now, chg, mentions):
    return {"skill": skill, "share_now_pct": now, "share_then_pct": now - chg, "share_change_pts": chg,
            "share_index": 100.0, "mentions_now": mentions, "mentions_then": mentions}


SNAP = {"as_of": "2026-12-19", "vendors": {
    "data_platform": [row("snowflake", 31.2, 0.8, 4000), row("databricks", 28.4, 1.6, 3600),
                      row("bigquery", 12.0, -0.4, 900), row("tiny", 1.0, 0.1, 12)],
    "language": [row("c++", 9.0, 0.2, 700), row("c#", 8.0, -0.3, 650)]}}


class VsPairs(unittest.TestCase):
    def test_pairs_need_volume_and_lead_with_the_larger_share(self):
        slugs = [p[0] for p in hx.vs_pairs(SNAP)]
        self.assertIn("snowflake-vs-databricks", slugs)
        self.assertIn("databricks-vs-bigquery", slugs)
        self.assertNotIn("databricks-vs-snowflake", slugs)
        self.assertFalse(any("tiny" in s for s in slugs))
        self.assertIn("cpp-vs-csharp", slugs)

    def test_lookup_accepts_either_order_and_returns_the_canonical_slug(self):
        self.assertEqual(hx.vs_lookup(SNAP, "databricks-vs-snowflake")[0], "snowflake-vs-databricks")
        self.assertIsNone(hx.vs_lookup(SNAP, "snowflake-vs-oracle"))
        self.assertIsNone(hx.vs_lookup(SNAP, "snowflake-vs-tiny"))

    def test_urls_join_the_sitemap_list(self):
        self.assertIn("/index/vs/snowflake-vs-databricks", hx.vs_urls(SNAP))
        self.assertIn("/index/vs/snowflake-vs-databricks", hx.issue_urls(SNAP))


class VsPage(unittest.TestCase):
    def setUp(self):
        self.page = hx.render_vs(SNAP, "snowflake-vs-databricks", "https://jobs.guaqai.me")

    def test_answer_states_both_shares_and_moves(self):
        b = self.page["body"]
        for needle in ("31.2%", "28.4%", "gap of 2.8 points", "+0.80", "+1.60", "Share of hiring demand, not of revenue"):
            self.assertIn(needle, b)
        self.assertIn("/index/vs/snowflake-vs-bigquery", b)

    def test_metadata_and_structured_data(self):
        p = self.page
        self.assertEqual(p["canonical"], "https://jobs.guaqai.me/index/vs/snowflake-vs-databricks")
        self.assertLessEqual(len(p["title"]), 70)
        kinds = [j["@type"] for j in p["jsonld"]]
        self.assertEqual(kinds, ["BreadcrumbList", "FAQPage"])
        json.dumps(p["jsonld"])

    def test_unknown_pair_is_none(self):
        self.assertIsNone(hx.render_vs(SNAP, "a-vs-b", "https://x"))

    def test_vendors_section_links_to_comparisons(self):
        sec = hx.render_section(SNAP, "vendors", "https://x")
        self.assertIn('href="/index/vs/snowflake-vs-databricks"', sec["body"])


if __name__ == "__main__":
    unittest.main()
