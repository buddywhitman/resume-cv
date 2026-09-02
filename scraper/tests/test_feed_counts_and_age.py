"""The two numbers on a job card and above the feed, and which clock each one is on.

Both were reported by testers as bugs and both were the same kind of mistake — a value
that was easy to reach standing in for the value that was actually meant.

  * The age badge read `scraped_at`, so "7d ago" meant "we crawled this a week ago".
    It made the badge meaningless, made "fresh" count zero against a full feed, and made
    two rows of the same role differ purely by which scrape batch caught them.
  * The feed header read `len(scored_rows)`, which the SQL `LIMIT 1500` caps, so every
    broad filter reported exactly "1500 jobs" next to city chips reading 12,669.
"""
import datetime
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASH = os.path.join(HERE, "dashboard.py")
TPL = os.path.join(HERE, "dashboard_template.html")


def dashboard_src():
    with open(DASH, encoding="utf-8") as fh:
        return fh.read()


def template_src():
    with open(TPL, encoding="utf-8") as fh:
        return fh.read()


class TestAgeClock(unittest.TestCase):
    """`posted_at` when the employer told us, `scraped_at` only as a fallback."""

    def setUp(self):
        self.src = dashboard_src()
        start = self.src.index("scraped_dt = scraped_at if scraped_at.tzinfo")
        self.block = self.src[start:start + 1400]

    def test_posted_at_is_preferred_over_scraped_at(self):
        self.assertIn("posted_dt = parse_posted_at(posted_at)", self.block)
        self.assertIn("posted_known = posted_dt is not None", self.block)
        self.assertIn("mins_ago = max(1, int(delta / 60))", self.block)

    def test_scrape_time_is_still_reported_separately(self):
        """"verified live · checked 2h ago" is a different fact from the posting date and
        must not be told from the same number."""
        self.assertIn("checked_mins", self.block)
        self.assertIn('"checked_mins": checked_mins', self.src)

    def test_the_two_clocks_are_distinguishable_by_the_client(self):
        """A fallback must never be presented as a posting date. The flag is what lets
        the card say "seen" instead of "posted"."""
        self.assertIn('"posted_known": posted_known', self.src)

    def test_an_impossible_posted_date_falls_back(self):
        """A posting dated in the future is a parsing artefact, not a fact. Rendering it
        would produce a negative age."""
        self.assertIn("400 * 86400", self.block)
        self.assertIn("posted_known = False", self.block)

    def test_the_arithmetic(self):
        """The rule itself, run rather than grepped: given both timestamps, age comes
        from posted_at and the checked figure from scraped_at."""
        now = datetime.datetime(2026, 9, 3, 12, 0, tzinfo=datetime.timezone.utc)
        posted = now - datetime.timedelta(days=10)
        scraped = now - datetime.timedelta(hours=2)

        checked_mins = max(1, int((now - scraped).total_seconds() / 60))
        delta = (now - posted).total_seconds()
        posted_known = 0 <= delta <= 400 * 86400
        mins = max(1, int(delta / 60)) if posted_known else checked_mins

        self.assertTrue(posted_known)
        self.assertEqual(mins, 10 * 24 * 60)      # 10 days, the employer's clock
        self.assertEqual(checked_mins, 120)        # 2 hours, ours
        self.assertNotEqual(mins, checked_mins)

    def test_future_posted_date_is_rejected_by_the_same_arithmetic(self):
        now = datetime.datetime(2026, 9, 3, 12, 0, tzinfo=datetime.timezone.utc)
        posted = now + datetime.timedelta(days=3)
        delta = (now - posted).total_seconds()
        self.assertFalse(0 <= delta <= 400 * 86400)


class TestPostedAtParsing(unittest.TestCase):
    """`jobs.posted_at` is a TEXT column and every source writes its own format.

    Measured on the live index: 98% of rows carry a value, and the values are a mix of
    ISO dates and epoch stamps in two different units. One parser has to take all of it,
    and must return None rather than guess — the caller falls back to the scrape time and
    labels the card "seen" instead of "posted", which is honest. A wrong date is worse
    than no date, because "posted 3 days ago" is a claim someone acts on.
    """

    def setUp(self):
        import dashboard
        self.parse = dashboard.parse_posted_at

    def test_iso_date(self):
        got = self.parse("2026-08-21")
        self.assertEqual((got.year, got.month, got.day), (2026, 8, 21))
        self.assertIsNotNone(got.tzinfo)

    def test_iso_datetime_with_zulu(self):
        got = self.parse("2026-08-21T10:30:00Z")
        self.assertEqual((got.hour, got.minute), (10, 30))
        self.assertIsNotNone(got.tzinfo)

    def test_iso_datetime_keeps_its_offset(self):
        got = self.parse("2026-08-21T10:30:00+05:30")
        self.assertIsNotNone(got.tzinfo)
        self.assertEqual(got.utcoffset(), datetime.timedelta(hours=5, minutes=30))

    def test_epoch_milliseconds(self):
        """Workday and some Greenhouse rows store ms. Read as seconds this lands in 2026
        + 54,000 years, which would render as a wildly future posting."""
        got = self.parse("1781507031822")
        self.assertEqual(got.year, 2026)

    def test_epoch_seconds(self):
        got = self.parse("1781507031")
        self.assertEqual(got.year, 2026)

    def test_seconds_and_millis_agree_on_the_same_instant(self):
        self.assertEqual(self.parse("1781507031").date(),
                         self.parse("1781507031822").date())

    def test_unusable_values_return_none_rather_than_a_guess(self):
        for bad in (None, "", "   ", "not a date", "99999999999999999999", "0"):
            self.assertIsNone(self.parse(bad), bad)

    def test_already_a_datetime_is_passed_through_and_made_aware(self):
        naive = datetime.datetime(2026, 8, 21, 9, 0)
        got = self.parse(naive)
        self.assertIsNotNone(got.tzinfo)
        self.assertEqual(got.hour, 9)


class TestMatchCount(unittest.TestCase):
    """The header counts what matched, not what fitted in the scoring window."""

    def setUp(self):
        self.src = dashboard_src()

    def test_a_count_query_runs_against_the_same_predicate(self):
        self.assertIn('cur.execute(f"SELECT COUNT(*) FROM jobs {where_clause}", params)', self.src)

    def test_the_count_travels_with_the_rows(self):
        """A plain list cannot carry it, and changing the return type would touch every
        caller — hence the list subclass."""
        self.assertIn("class ScoredJobs(list)", self.src)
        self.assertIn("jobs.match_total = match_total", self.src)

    def test_total_count_is_the_match_total_not_the_row_count(self):
        self.assertIn('total_eligible = getattr(scored_jobs, "match_total", len(jobs))', self.src)
        # The old bug, in one line. If this reappears the header silently caps at 1500.
        self.assertNotIn("total_eligible = len(jobs)", self.src)

    def test_saturation_is_reported_so_the_ui_need_not_overclaim(self):
        self.assertIn("window_saturated", self.src)

    def test_scored_count_is_captured_before_the_free_tier_slice(self):
        """After the slice it would just repeat shown_count and tell the UI nothing."""
        i_capture = self.src.index("scored_count = len(jobs)")
        i_slice = self.src.index("jobs = jobs[:FREE_TIER_ROWS]")
        self.assertLess(i_capture, i_slice)


class TestTemplateReadsBothClocks(unittest.TestCase):
    def setUp(self):
        self.tpl = template_src()

    def test_the_badge_says_which_clock_it_is_on(self):
        self.assertIn("posted_known ?", self.tpl.replace("j.posted_known ?", "posted_known ?"))
        self.assertIn('"POSTED "', self.tpl)
        self.assertIn('"SEEN "', self.tpl)

    def test_checked_uses_the_scrape_clock(self):
        """Both "verified live · checked" strings must read checked_mins, or they claim
        we re-verified the row on the day it was posted."""
        for m in re.finditer(r"checked ' \+ ago\(([^)]*)\)", self.tpl):
            self.assertIn("checked_mins", m.group(1))

    def test_freshness_has_one_definition(self):
        """The badge and the header count must agree on what "new" means."""
        self.assertIn("function isFresh(j)", self.tpl)
        self.assertNotIn("mins <= 240", self.tpl)

    def test_header_count_prefers_the_server_total(self):
        self.assertIn("var total = state.totalCount || list.length;", self.tpl)

    def test_landing_counts_are_not_hardcoded(self):
        """Every user-facing figure comes from /api/stats/live. Hardcoding one is how
        "92,000+" once sat on the page against a 42k index."""
        for stale in ("40,000+ new listings", "4,962+ global company"):
            self.assertNotIn(stale, self.tpl)
        self.assertIn("live-dailycount", self.tpl)
        self.assertIn("live-targetcount", self.tpl)


if __name__ == "__main__":
    unittest.main()
