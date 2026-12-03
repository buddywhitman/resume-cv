"""The market panel's correctness properties, which are the product.

An investment-signal panel is only worth anything if a backtest over it would have been
tradeable. Three properties carry that, and all three are easy to break with an
innocent-looking change, so they are pinned here rather than left to review:

  1. A gap is not a zero. `observed = FALSE` means "we did not look"; `open_roles = 0`
     with `observed = TRUE` means "we looked, they had none". Collapsing them
     manufactures hiring freezes - the exact event a fund would trade.
  2. History is not revised. A row states what we believed on that date. Restating it
     later lets a backtest see knowledge the trader could not have had.
  3. A partial run never becomes the day's record, or every company the subset didn't
     reach shows a fabricated collapse.
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import market_panel
from db_schema import MARKET_PANEL_SQL, JOBS_FULL_SCHEMA_SQL


class TestPanelSchemaContract(unittest.TestCase):
    def test_observed_is_not_nullable_and_defaults_true(self):
        """A NULL third state would quietly become "falsy" at every call site."""
        self.assertIn("observed        BOOLEAN NOT NULL DEFAULT TRUE", MARKET_PANEL_SQL)

    def test_panel_is_part_of_the_full_schema(self):
        """Both entrypoints apply JOBS_FULL_SCHEMA_SQL; a panel table that only exists
        where somebody remembered to create it is not a panel."""
        self.assertIn("company_daily", JOBS_FULL_SCHEMA_SQL)
        self.assertIn("panel_coverage", JOBS_FULL_SCHEMA_SQL)

    def test_primary_key_is_one_row_per_company_per_day(self):
        self.assertIn("PRIMARY KEY (snapshot_date, company)", MARKET_PANEL_SQL)

    def test_company_series_index_exists(self):
        """'Give me this company's last 400 days' is the whole access pattern; without a
        (company, date) index it degrades to a scan of the entire panel."""
        self.assertIn("idx_company_daily_company", MARKET_PANEL_SQL)

    def test_coverage_is_recorded_per_day(self):
        """A series that cannot distinguish a hiring freeze from a broken scraper is not
        sellable to anyone who will act on it."""
        for col in ("targets_total", "targets_ok", "coverage_ratio", "companies_observed"):
            self.assertIn(col, MARKET_PANEL_SQL)


class TestObservedNeverDowngrades(unittest.TestCase):
    def test_upsert_ors_observed_rather_than_overwriting(self):
        """A second, partial run on the same day must not turn a day we genuinely
        measured into a gap. The upsert ORs instead of assigning."""
        self.assertIn("observed        = company_daily.observed OR EXCLUDED.observed",
                      market_panel._SNAPSHOT_SQL)

    def test_coverage_upsert_keeps_the_best_reading_of_the_day(self):
        """Same reasoning for coverage: two runs in one day should record the better
        coverage, not whichever happened to finish last."""
        self.assertIn("GREATEST(panel_coverage.targets_ok, EXCLUDED.targets_ok)",
                      market_panel._COVERAGE_SQL)


class TestPartialRunsDoNotWriteThePanel(unittest.TestCase):
    def test_snapshot_is_gated_on_a_full_run(self):
        """--target/--methods/--sample touch a slice of the catalogue. Writing that as
        the day's panel records a fake collapse for everyone not reached."""
        src = (Path(__file__).parent.parent / "scraper.py").read_text(encoding="utf-8")
        i = src.rindex("write_daily_snapshot")
        guard = src[max(0, i - 900):i]
        for flag in ("only_target", "only_methods", "sample_n", "targets_file"):
            self.assertIn(flag, guard,
                          f"panel snapshot not gated on {flag} - a partial run would "
                          f"overwrite the day's record")
        self.assertIn("not dry_run", guard)

    def test_snapshot_failure_cannot_fail_a_scrape(self):
        """Ingestion is worth more than analytics: a panel bug must never cost a crawl."""
        src = (Path(__file__).parent.parent / "scraper.py").read_text(encoding="utf-8")
        i = src.rindex("write_daily_snapshot")
        self.assertIn("except Exception", src[i:i + 600])


class TestConsumersSeeTheGapFlag(unittest.TestCase):
    def test_company_series_returns_observed(self):
        """If the accessor drops `observed`, every downstream chart silently plots gaps
        as zeros - the failure this whole table exists to prevent."""
        import inspect
        src = inspect.getsource(market_panel.company_series)
        self.assertIn("observed", src)

    def test_median_age_is_rounded_not_truncated_to_int(self):
        """Tightness moves in fractions of a day; an int column would flatten it."""
        self.assertIn("median_age_days NUMERIC(6,1)", MARKET_PANEL_SQL)


class TestLatestDayIsAMeasuredDay(unittest.TestCase):
    """The daily maintenance backstop writes today's row for every employer before today's
    crawl, all with observed = FALSE. A view that takes MAX(snapshot_date) as "today" then
    compares a day nobody measured: on prod 2026-12-03 movers, sectors and the investor
    screener were empty every morning until a scrape landed."""

    ROOT = Path(__file__).parent.parent

    def src(self, name):
        return (self.ROOT / name).read_text(encoding="utf-8")

    def test_latest_day_sql_requires_a_well_measured_day(self):
        import intel
        sql = intel.LATEST_OBSERVED_SQL
        self.assertIn("companies_observed >= 0.4 *", sql)
        self.assertIn("FROM company_daily WHERE observed", sql)

    def test_no_view_picks_an_unmeasured_latest_day(self):
        for name in ("intel.py", "labour_market.py"):
            s = self.src(name)
            self.assertNotIn('"SELECT MAX(snapshot_date) FROM company_daily;"', s, name)
            self.assertNotIn("FROM company_daily WHERE snapshot_date <= %s::date - %s", s, name)

    def test_comparison_bases_are_index_lookups_on_measured_days(self):
        import re
        s = self.src("intel.py")
        body = s[s.index("def _window_days"):s.index("def _coverage_excluded")]
        self.assertEqual(len(re.findall(r"WHERE observed AND snapshot_date <=", body)), 2)
        self.assertNotIn("FILTER (WHERE", body)

    def test_coverage_banner_names_the_measured_day(self):
        s = self.src("dashboard_template.html")
        body = s[s.index("function renderCoverage"):s.index("function barRows")]
        self.assertIn("companies_observed >= 0.4 * best", body)
        self.assertIn("is not measured yet", body)


if __name__ == "__main__":
    unittest.main()
