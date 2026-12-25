"""memos.py page rendering: no database, no browser. Creation, access and expiry are in test_private_markets_db."""
import datetime as dt
import unittest

import memos

LINE = [{"d": f"2026-12-{i:02d}", "level": None if i == 5 else 40 + i, "index": 100.0} for i in range(1, 26)]
POST = {"title": "head of <sales>", "url": "https://x.test/1", "location": "Austin", "first_seen": "2026-12-01", "days_open": 24}


def memo(**over):
    ch = {"change": None, "flag": "new_board", "before": None, "after": None, "since": "2026-11-25", "as_of": "2026-12-25"}
    snap = {"company": "Acme", "roles": 44, "listed": "unknown", "ticker": None, "sector": None, "funding_stage": None,
            "reading_since": "2026-09-13", "last_read": "2026-12-25", "change_30d": ch, "change_90d": ch,
            "days_open": {"median": None, "closed": 12, "withheld": "rotates"}, "line": LINE, "source_marks": [],
            "mix_shift": {"shifts": []}, "peers": [], "stuck": {"withheld": "rotates", "over_60d": None, "rows": []},
            "events": [{"type": "mass_removal", "date": "2026-12-20", "confidence": "high", "basis": {"closed_7d": 9, "opened_7d": 1, "open_roles_start": 30}}],
            "newest": {"total": 1, "rows": [POST]}, "leadership": {"total": 1, "rows": [dict(POST, url="javascript:alert(1)")]}, "method": "", **over}
    return {"slug": "memo-abcdef1234", "title": "Acme", "spec": {"kind": "company", "note": ""}, "snapshot": snap,
            "created_at": dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc), "expires_at": None}


class MemoPage(unittest.TestCase):
    def test_blanks_say_why_and_removals_are_never_layoffs(self):
        page = memos.render(memo())[2]
        self.assertIn("a board new to us", page)
        self.assertIn("feed drops and re-adds postings", page)
        self.assertIn("9 of 30 postings gone in 7 days, 1 opened", page)
        self.assertNotIn("layoff", page.lower())
        self.assertIn("As of 25 Dec 2026", page)          # the day the figures are for, not the day it was made

    def test_scraped_text_is_escaped_and_only_http_links(self):
        page = memos.render(memo())[2]
        self.assertIn("Head Of &lt;Sales&gt;", page)
        self.assertIn("href='https://x.test/1'", page)
        self.assertNotIn("javascript:", page)

    def test_an_unread_day_breaks_the_line(self):
        self.assertEqual(memos._svg(LINE, []).split("<path d='")[1].split("'")[0].count("M"), 2)

    def test_it_prints_on_one_a4_page(self):
        self.assertIn("@page{size:A4 portrait", memos.CSS)          # the page count is measured in test_private_markets_e2e


if __name__ == "__main__":
    unittest.main()
