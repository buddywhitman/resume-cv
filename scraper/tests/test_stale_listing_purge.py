"""Retiring listings a board has stopped returning.

`DB.purge_stale_target_listings` existed for a long time with **no caller anywhere in the
repo** - the same shape of bug as `skill_syncer` (dead until wired) and the device-session
limiter (never once ran). Nothing had ever deactivated a posting that vanished from its
board, so closed roles stayed in the feed for ever.

Measured on production: a stratified probe of 1,117 live apply links found **8.4%
already dead** - a 404/410, or a "this position has been filled" page served at a 200.
That is the "clicked apply and got a 404 / not accepting applications" report.

There was a second, worse bug underneath, and the story matters because the obvious fix
was the dangerous one. `last_seen_at` looked like it identified stale rows: 117,239
active rows appeared "unseen for 14 days". It did not. The column was written on first
insert and never again, because the ingest loop skips fingerprints already in Postgres
so they never reach the upsert that refreshes it. Probing 220 of those supposedly-stale
rows found **92% still open** - a purge keyed on that column would have deleted ~168,000
live jobs and reported it as cleanup. `DB.touch_seen` fixes the column; only then does
any purge built on it mean anything.

The guards are the whole feature, and these tests exist to protect them: purging on a run
that returned nothing would deactivate an employer's entire catalogue the first time their
board rate-limited us, converting a transient upstream blip into total, silent coverage
loss for that company.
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
    """It was dead code. It now has a caller - behind a default-off flag, because when it
    was switched on it was measured retiring live jobs (see TestThePurgeIsOffByDefault)."""

    def test_it_has_a_caller(self):
        calls = re.findall(r"db\.confirm_board\(", SRC)
        self.assertTrue(calls, "confirm_board is dead code again")

    def test_the_caller_passes_a_scan_start_stamped_before_the_scrape(self):
        i = SRC.index("async def _scrape_one(target):")
        j = SRC.index("jobs = await wait_for_hard(", i)
        self.assertIn("scan_start_time = datetime.now()", SRC[i:j],
                      "the timestamp must be taken BEFORE the first request, or rows "
                      "re-confirmed during the scrape sort before it and get retired")


class TestTheGuardThatStopsItWipingAnEmployer(unittest.TestCase):
    def _call_site(self):
        i = SRC.index("db.confirm_board(")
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
        m = re.search(r"if \((STALE_PURGE_ENABLED[^:]*)\):", site, re.S)
        cond_raw = m.group(1) if m else ""
        self.assertIsNotNone(m, "guard condition not found")
        cond = " ".join(cond_raw.split())
        for dry_run, target_status, jobs_kept_count in [
            (False, "ok", 0),        # scraper returned nothing usable
            (False, "empty", 0),     # board genuinely empty this pass
            (False, "error", 0),     # scraper threw
            (False, "timeout", 0),   # board too slow
            (False, "error", 5),     # rows found but the run is not trustworthy
            (True,  "ok", 5),        # dry run
        ]:
            self.assertFalse(eval(cond, {}, dict(STALE_PURGE_ENABLED=True,
                                                 dry_run=dry_run,
                                                 target_status=target_status,
                                                 jobs_kept_count=jobs_kept_count)),
                             f"guard admitted status={target_status} "
                             f"kept={jobs_kept_count} dry_run={dry_run}")

    def test_a_good_read_of_the_board_does_reach_the_purge(self):
        site = self._call_site()
        cond = " ".join(re.search(r"if \((STALE_PURGE_ENABLED[^:]*)\):", site, re.S).group(1).split())
        self.assertTrue(eval(cond, {}, dict(STALE_PURGE_ENABLED=True, dry_run=False,
                                            target_status="ok", jobs_kept_count=12)))

    def test_the_flag_gates_it(self):
        site = self._call_site()
        cond = " ".join(re.search(r"if \((STALE_PURGE_ENABLED[^:]*)\):", site, re.S).group(1).split())
        self.assertFalse(eval(cond, {}, dict(STALE_PURGE_ENABLED=False, dry_run=False,
                                             target_status="ok", jobs_kept_count=12)))


class TestThePurgeIsEnabledAndWasValidatedCarefully(unittest.TestCase):
    """The first measurement of this purge said it was deleting open roles. It was wrong,
    and how it was wrong is the part worth remembering.

    A real binance scrape retired 423 rows. A random sample of that target's inactive rows
    probed 73% alive - damning, until you notice 287 of binance's URLs are held by TWO OR
    THREE rows each (legacy duplicates predating ADR 020's fingerprint = sha1(url)). The
    sample was mostly duplicates whose live twin was still active, so the probe was
    measuring the twin, not the retirement.

    Restricted to rows that actually left the feed (inactive with no active twin on the
    same URL):
        retired : 82.9% dead (58/70)
        kept    :  0.0% dead (0/60)
    and afterwards the active set matched Lever's live board exactly.

    General rule: while a table still holds duplicate rows per URL, any per-row liveness
    measurement must deduplicate first or it measures the wrong row.
    """

    def test_it_is_enabled_by_default(self):
        import scraper as S
        self.assertTrue(S.STALE_PURGE_ENABLED)

    def test_the_kill_switch_still_exists(self):
        """It is the only mechanism here that removes rows from the feed."""
        self.assertIn('os.getenv("ENABLE_STALE_PURGE"', SRC)

    def test_touch_seen_is_not_gated_by_the_flag(self):
        """The valuable half - making last_seen_at mean last seen - must keep running,
        or staleness cannot even be measured."""
        i = SRC.index('db.touch_seen(target["id"], seen_fps)')
        window = SRC[max(0, i - 260):i]
        self.assertNotIn("STALE_PURGE_ENABLED", window)


class _Recorder(_Conn):
    autocommit = True

    def __init__(self, boom=None):
        self.sql, self.done, self.boom, self.rowcount = [], [], boom, 7
        super().__init__(self)

    def execute(self, sql, params=None):
        if self.boom:
            raise self.boom
        self.sql.append((" ".join(sql.split()), params))

    def commit(self):
        self.done.append("commit")

    def rollback(self):
        self.done.append("rollback")

    __enter__, __exit__ = _Cur.__enter__, _Cur.__exit__


def _db_on(conn):
    import scraper as S
    db = S.DB.__new__(S.DB)
    db._conn = conn
    return db


class TestThePurgeSqlItself(unittest.TestCase):
    """What confirm_board sends. tests/test_board_seen.py runs it on a real database."""
    SCAN = datetime(2026, 9, 10, 8, 0, 0)

    def test_it_scopes_to_one_target_and_to_rows_older_than_the_scan(self):
        conn = _Recorder()
        self.assertEqual(_db_on(conn).confirm_board("acme", ["b", "a", "a"], self.SCAN), 7)
        sql, params = conn.sql[0]
        self.assertIn("SET is_active = FALSE, closed_at = NOW(), closed_reason = 'board_diff'", sql)
        self.assertIn("WHERE j.target_id = %s AND j.is_active AND j.last_seen_at < %s", sql)
        self.assertEqual(params, ("acme", self.SCAN, ["a", "b"]))

    def test_it_closes_then_reopens_then_records_the_read_in_one_transaction(self):
        """The order is load-bearing: a closing row takes the previous read as its last sighting."""
        conn = _Recorder()
        _db_on(conn).confirm_board("acme", ["a"], self.SCAN)
        self.assertEqual([re.search(r"is_active = (FALSE|TRUE)|INSERT INTO board_seen", q).group(0) for q, _ in conn.sql],
                         ["is_active = FALSE", "is_active = TRUE", "INSERT INTO board_seen"])
        self.assertEqual((conn.done, conn.autocommit), (["commit"], True))

    def test_it_soft_deletes_rather_than_deleting(self):
        """Same mechanism as every other retirement here: the row stays, so a board that
        re-lists the posting revives it and nothing is unrecoverable."""
        conn = _Recorder()
        _db_on(conn).confirm_board("acme", ["a"], self.SCAN)
        self.assertNotIn("DELETE", " ".join(q for q, _ in conn.sql).upper())

    def test_a_database_error_returns_zero_rather_than_failing_the_scrape(self):
        conn = _Recorder(boom=RuntimeError("connection reset"))
        db = _db_on(conn)
        self.assertEqual(db.confirm_board("acme", ["a"], self.SCAN), 0)
        self.assertEqual((db.refresh_failed, conn.done, conn.autocommit), (True, ["rollback"], True))

    def test_an_empty_list_never_closes_a_board(self):
        conn = _Recorder()
        self.assertEqual(_db_on(conn).confirm_board("acme", [None, ""], self.SCAN), 0)
        self.assertEqual(conn.sql, [])


class TestLastSeenAtMustActuallyMeanLastSeen(unittest.TestCase):
    """The purge is only as good as the column it reads, and that column was a lie.

    `last_seen_at` was written on first insert and never again: the ingest loop skips any
    fingerprint already in Postgres (`existing_fps`), so a re-confirmed row never reached
    the upsert whose ON CONFLICT sets `last_seen_at = NOW()`. A posting a board listed
    unchanged for months therefore looked untouched for months.

    That is not an academic bug. A live probe of 220 rows that a "board read since, row
    not listed" query proposed retiring found **92% of them still open** - the sweep was
    about to delete ~168,000 live jobs and call it cleanup. The 8.4% dead rate among them
    was no better than the 8.4% baseline across the whole index, which is the tell.
    """

    def test_touch_seen_exists_and_is_called_from_the_ingest_loop(self):
        self.assertIn("def touch_seen(", SRC)
        self.assertIn('db.touch_seen(target["id"], seen_fps)', SRC)

    def test_a_read_either_confirms_the_board_or_stamps_the_rows_it_saw(self):
        """One or the other: a complete read that also stamped each row would write 800,000 of them twice a day."""
        i, j = SRC.index("db.confirm_board("), SRC.index('db.touch_seen(target["id"], seen_fps)')
        self.assertLess(i, j)
        self.assertRegex(SRC[i:j], r"\n\s+else:\n\s+$")

    def test_every_kept_row_is_recorded_as_seen(self):
        """Including ones already in Postgres - those are the entire point, since they
        are exactly the rows the insert path skips."""
        i = SRC.index("jobs_kept_count += 1")
        self.assertIn("seen_fps.append(job.fingerprint)", SRC[i:i + 200])

    def test_touch_seen_revives_a_row_its_board_still_lists(self):
        """Self-healing, the same property record_target_health has for a recovering
        target. It is what makes the purge safe to be wrong about."""
        cur = _Cur(rowcount=3)
        n = _db(cur).touch_seen("acme", ["fp1", "fp2", "fp3"])
        self.assertEqual(n, 3)
        sql = " ".join(cur.sql.split())
        self.assertIn("last_seen_at = NOW()", sql)
        self.assertIn("is_active = TRUE", sql)
        self.assertIn("target_id = %s", sql)

    def test_touch_seen_is_a_no_op_on_an_empty_list(self):
        cur = _Cur(rowcount=0)
        self.assertEqual(_db(cur).touch_seen("acme", []), 0)
        self.assertIsNone(cur.sql, "should not have issued a query")

    def test_touch_seen_survives_a_database_error(self):
        cur = _Cur(boom=RuntimeError("connection reset"))
        self.assertEqual(_db(cur).touch_seen("acme", ["fp1"]), 0)


class TestTheRetroSweepRefusesUntrustworthyData(unittest.TestCase):
    """The retro sweep cannot use a pre-scrape timestamp (it has none), so it infers one
    - and every inference it makes needs a guard that was learned by measurement."""

    def _sql(self):
        import purge_junk_listings as P
        return " ".join(P.STALE_SQL.split())

    def test_it_requires_a_margin_against_last_run_at(self):
        """`last_run_at` is stamped after that run's rows are written, so a bare
        comparison also matches rows re-confirmed seconds ago. Without the margin the
        query proposed retiring 60.8% of the index."""
        self.assertIn("last_seen_at < h.last_run_at - INTERVAL '24 hours'", self._sql())

    def test_it_requires_a_trustworthy_read(self):
        sql = self._sql()
        self.assertIn("h.status = 'ok'", sql)
        self.assertIn("COALESCE(h.jobs_kept, 0) > 0", sql)

    def test_it_requires_proof_that_the_target_gets_its_rows_re_stamped(self):
        """Without this the sweep silently resumes deleting live jobs the moment
        touch_seen regresses - which is precisely how this bug existed unnoticed."""
        sql = self._sql()
        self.assertIn("EXISTS", sql)
        self.assertIn("f.last_seen_at >= h.last_run_at", sql)

    def test_it_soft_deletes_with_an_undo_file(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "purge_junk_listings.py"), encoding="utf-8").read()
        i = src.index("def purge_stale(")
        block = src[i:i + 2000]
        self.assertIn("is_active = FALSE", block)
        self.assertIn("stale_undo_", block)
        self.assertNotIn("DELETE FROM", block.upper())

if __name__ == "__main__":
    unittest.main()
