"""Retiring listings a board has stopped returning.

`DB.purge_stale_target_listings` existed for a long time with **no caller anywhere in the
repo** — the same shape of bug as `skill_syncer` (dead until wired) and the device-session
limiter (never once ran). Nothing had ever deactivated a posting that vanished from its
board, so closed roles stayed in the feed for ever.

Measured on production before the fix:
  * 117,239 active rows had not been seen in 14 days; 9,929 not in 30.
  * a stratified probe of 1,117 live apply links found **8.4% already dead** — a 404/410
    or a "this position has been filled" page served at a 200.
  * concentrated exactly where an unrun purge predicts: jibe_api 57.5% dead, lever_api
    35%, icims_api 17.5%, talentbrew_api 15%.
That is the "clicked apply and got a 404 / not accepting applications" report.

The guard is the whole feature, and these tests exist mostly to protect it: purging on a
run that returned nothing would deactivate an employer's entire catalogue the first time
their board rate-limited us, converting a transient upstream blip into total, silent
coverage loss for that company.
"""
import os
import re
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCRAPER_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "scraper.py")
SRC = open(SCRAPER_PY, encoding="utf-8").read()


class _Cur:
    def __init__(self, rowcount=0, boom=None):
        self.rowcount, self.boom, self.sql, self.params = rowcount, boom, None, None

    def execute(self, sql, params=None):
        if self.boom:
            raise self.boom
        self.sql, self.params = sql, params

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Conn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur


def _db(cur):
    import scraper as S
    db = S.DB.__new__(S.DB)          # no connection, no schema work
    db.conn = _Conn(cur)
    return db


class TestThePurgeIsActuallyWired(unittest.TestCase):
    """It was dead code. The point of this file is that it stops being dead code."""

    def test_it_has_a_caller(self):
        calls = re.findall(r"db\.purge_stale_target_listings\(", SRC)
        self.assertTrue(calls, "purge_stale_target_listings is dead code again")

    def test_the_caller_passes_a_scan_start_stamped_before_the_scrape(self):
        i = SRC.index("async def _scrape_one(target):")
        j = SRC.index("jobs = await asyncio.wait_for(", i)
        self.assertIn("scan_start_time = datetime.now()", SRC[i:j],
                      "the timestamp must be taken BEFORE the first request, or rows "
                      "re-confirmed during the scrape sort before it and get retired")


class TestTheGuardThatStopsItWipingAnEmployer(unittest.TestCase):
    def _call_site(self):
        i = SRC.index("db.purge_stale_target_listings(")
        return SRC[max(0, i - 700):i + 200]

    def test_it_only_runs_on_a_mechanically_successful_scrape(self):
        self.assertIn('target_status == "ok"', self._call_site())

    def test_it_only_runs_when_rows_survived_the_quality_gate(self):
        """`len(jobs) > 0` would not be enough: a source can return rows that the
        data-quality gate then discards entirely, which is not a good read of the board."""
        self.assertIn("jobs_kept_count > 0", self._call_site())

    def test_it_never_runs_in_dry_run(self):
        self.assertIn("not dry_run", self._call_site())

    def test_a_zero_row_scrape_cannot_reach_the_purge(self):
        """The catastrophic case, stated as an assertion rather than a comment: an empty
        or failed run must not be able to satisfy the guard."""
        site = self._call_site()
        m = re.search(r"if (not dry_run[^\n:]*):", site)
        self.assertIsNotNone(m, "guard condition not found")
        cond = m.group(1)
        for dry_run, target_status, jobs_kept_count in [
            (False, "ok", 0),        # scraper returned nothing usable
            (False, "empty", 0),     # board genuinely empty this pass
            (False, "error", 0),     # scraper threw
            (False, "timeout", 0),   # board too slow
            (False, "error", 5),     # rows found but the run is not trustworthy
            (True,  "ok", 5),        # dry run
        ]:
            self.assertFalse(eval(cond, {}, dict(dry_run=dry_run,
                                                 target_status=target_status,
                                                 jobs_kept_count=jobs_kept_count)),
                             f"guard admitted status={target_status} "
                             f"kept={jobs_kept_count} dry_run={dry_run}")

    def test_a_good_read_of_the_board_does_reach_the_purge(self):
        site = self._call_site()
        cond = re.search(r"if (not dry_run[^\n:]*):", site).group(1)
        self.assertTrue(eval(cond, {}, dict(dry_run=False, target_status="ok",
                                            jobs_kept_count=12)))


class TestThePurgeSqlItself(unittest.TestCase):
    def test_it_scopes_to_one_target_and_to_rows_older_than_the_scan(self):
        cur = _Cur(rowcount=7)
        n = _db(cur).purge_stale_target_listings("acme", datetime(2026, 9, 10, 8, 0, 0))
        self.assertEqual(n, 7)
        sql = " ".join(cur.sql.split())
        self.assertIn("UPDATE jobs SET is_active = FALSE", sql)
        self.assertIn("WHERE target_id = %s AND last_seen_at < %s", sql)
        self.assertEqual(cur.params, ("acme", datetime(2026, 9, 10, 8, 0, 0)))

    def test_it_soft_deletes_rather_than_deleting(self):
        """Same mechanism as every other retirement here: the row stays, so a board that
        re-lists the posting revives it and nothing is unrecoverable."""
        cur = _Cur(rowcount=1)
        _db(cur).purge_stale_target_listings("acme", datetime(2026, 9, 10))
        self.assertNotIn("DELETE", cur.sql.upper())

    def test_a_database_error_returns_zero_rather_than_failing_the_scrape(self):
        cur = _Cur(boom=RuntimeError("connection reset"))
        self.assertEqual(_db(cur).purge_stale_target_listings("acme", datetime(2026, 9, 10)), 0)


if __name__ == "__main__":
    unittest.main()
