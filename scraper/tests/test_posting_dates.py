"""A posting date we do not have must be ABSENT, not today's date.

`parse_posted_date` returned `str(date.today())` for a missing or unparseable value. That
one default wrote a scrape-clock value into an employer-clock column on **234,628 live
rows — 47% of the index** — and every one rendered as "POSTED today", because
`posted_known` is true whenever the column is non-null.

It is the same class of error as the fabricated `pay` and `cgpa` fields already stripped
from the job cards, and it defeats the distinction the age badge was rebuilt around: the
badge is on the employer's clock, `checked_mins` is on ours, and the card must never blur
them.

Note the one case that is NOT a fallback: a posting that literally says "today" or "just
now" IS today. That stays.
"""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S  # noqa: E402


class TestSilenceIsNotADate(unittest.TestCase):
    def test_missing_yields_none(self):
        for v in (None, "", "   ", "\t"):
            self.assertIsNone(S.parse_posted_date(v), repr(v))

    def test_unparseable_yields_none(self):
        """Previously these all became today, silently."""
        for v in ("not a date", "Posted recently", "N/A", "-", "coming soon"):
            self.assertIsNone(S.parse_posted_date(v), repr(v))

    def test_a_posting_that_says_today_really_is_today(self):
        """The one legitimate use of today's date in this function — it is a parse, not a
        fallback, and removing it would lose real information."""
        for v in ("today", "Just now", "Posted today"):
            self.assertEqual(S.parse_posted_date(v), str(date.today()), repr(v))


class TestRealDatesStillParse(unittest.TestCase):
    def test_iso_forms(self):
        self.assertEqual(S.parse_posted_date("2026-07-15"), "2026-07-15")
        self.assertEqual(S.parse_posted_date("2026-07-15T10:00:00Z"), "2026-07-15")

    def test_rfc2822(self):
        self.assertEqual(S.parse_posted_date("Wed, 15 Jul 2026 10:00:00 GMT"), "2026-07-15")

    def test_relative(self):
        from datetime import timedelta
        self.assertEqual(S.parse_posted_date("yesterday"),
                         str(date.today() - timedelta(days=1)))


class TestTheRowReflectsIt(unittest.TestCase):
    def test_a_dateless_posting_stores_no_date(self):
        p = S.JobPosting(target_id="t", company="C", title="Software Engineer",
                         url="https://boards.greenhouse.io/c/jobs/1", location="London")
        self.assertIsNone(p.posted_at,
                          "a dateless source must not claim the employer posted today")

    def test_a_dated_posting_keeps_its_date(self):
        p = S.JobPosting(target_id="t", company="C", title="Software Engineer",
                         url="https://boards.greenhouse.io/c/jobs/2", location="London",
                         posted_at="2026-07-15")
        self.assertEqual(p.posted_at, "2026-07-15")

    def test_no_caller_assumes_a_string_came_back(self):
        """Every call site assigns to `posted_at`, which is Optional[str]. If a future one
        does arithmetic on the result it must handle None."""
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scraper.py"), encoding="utf-8").read()
        self.assertIn("def parse_posted_date(posted_str: Optional[str]) -> Optional[str]:", src)
        self.assertNotIn("default_str", src,
                         "the today's-date fallback is back")


if __name__ == "__main__":
    unittest.main()
