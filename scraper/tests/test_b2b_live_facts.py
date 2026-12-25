"""The B2B pages' live-countable figures come from the database once a day and fall back to the dated ones."""
import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import b2b_pages  # noqa: E402
import dashboard  # noqa: E402
import public_numbers  # noqa: E402

LIVE = {"as_of": "2026-12-09", "live_postings": 700_001, "employers": 22_001, "boards": 13_901,
        "location_scopes": 180, "panel_days": 86}


class Cur:
    """Answers build_b2b's queries in order: jobs counts (with live boards), ATS families,
    countries, boards, snapshot days, roles first seen in 24 hours."""
    def __init__(self):
        self.rows = iter([(700_001, 22_001, 5, 13_901), (4,), (180,), (13_901,), (86,), (17_115,)])

    def execute(self, sql, *a):
        pass

    def fetchone(self):
        return next(self.rows)


class LiveFacts(unittest.TestCase):
    def setUp(self):
        self.saved, self.js = copy.deepcopy(b2b_pages.FACTS), b2b_pages.DAYS_JS
        dashboard._b2b_live_day = None
        dashboard._b2b_retry_at = 0.0
        dashboard._render_b2b_page.cache_clear()

    def tearDown(self):
        b2b_pages.FACTS.clear(); b2b_pages.FACTS.update(self.saved); b2b_pages.DAYS_JS = self.js
        dashboard._b2b_live_day = None
        dashboard._b2b_retry_at = 0.0
        dashboard._render_b2b_page.cache_clear()

    def test_build_b2b_reads_the_five_figures(self):
        out = public_numbers.build_b2b(Cur())
        self.assertEqual({k: out[k] for k in b2b_pages.LIVE_KEYS}, {k: LIVE[k] for k in b2b_pages.LIVE_KEYS})
        self.assertEqual(out["new_24h"], 17_115)

    def test_live_figures_replace_the_dated_ones_and_the_date_follows(self):
        self.assertTrue(b2b_pages.apply_live(LIVE))
        self.assertEqual(b2b_pages.FACTS["as_of"], "2026-12-09")
        self.assertEqual(b2b_pages.FACTS["ledger_as_of"], self.saved["ledger_as_of"])
        for slug in (None, "markets"):
            h = dashboard._render_b2b_page(slug, __import__("datetime").date(2026, 12, 9))
            self.assertIn("13,901", h)
            self.assertIn("2026-12-09", h)
            self.assertNotIn("{BOARDS}", h)
        self.assertIn(self.saved["ledger_as_of"], dashboard._render_b2b_page(None, __import__("datetime").date(2026, 12, 9)))
        self.assertIn("86,", b2b_pages.DAYS_JS.replace("base=", "") + ",")

    def test_failed_or_partial_read_keeps_the_dated_figures(self):
        self.assertFalse(b2b_pages.apply_live(None))
        self.assertFalse(b2b_pages.apply_live({**LIVE, "boards": None}))
        self.assertEqual(b2b_pages.FACTS, self.saved)

    def test_refresh_reads_once_a_day_and_sitemap_lastmod_follows(self):
        pool = mock.MagicMock()
        with mock.patch.object(dashboard, "db_pool", pool), \
                mock.patch.object(public_numbers, "build_b2b", return_value=LIVE) as b:
            dashboard.refresh_b2b_facts(__import__("datetime").date(2026, 12, 9))
            dashboard.refresh_b2b_facts(__import__("datetime").date(2026, 12, 9))
            self.assertEqual(b.call_count, 1)
            self.assertIn("<loc>%s/intel</loc><lastmod>2026-12-09</lastmod>" % dashboard.PUBLIC_BASE_URL,
                          dashboard.generate_sitemap_xml())

    def test_database_error_is_not_cached_and_changes_nothing(self):
        with mock.patch.object(dashboard, "db_pool", mock.MagicMock()), \
                mock.patch.object(public_numbers, "build_b2b", side_effect=RuntimeError("down")):
            dashboard.refresh_b2b_facts()
        self.assertIsNone(dashboard._b2b_live_day)
        with mock.patch.object(dashboard, "db_pool", mock.MagicMock()) as pool:
            dashboard.refresh_b2b_facts()  # inside the 60 s back-off: no new read
            pool.getconn.assert_not_called()
        self.assertEqual(b2b_pages.FACTS, self.saved)


if __name__ == "__main__":
    unittest.main()
