"""What the daily panel counts as read, and as closed, against a real Postgres.

Every row here is named 'Panelread ...' and removed afterwards; nothing else is touched. The
snapshot itself covers the whole table, so run it on a scratch database (CI does)."""
import datetime as dt
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2

import db_schema
import hiring_signals
import intel
import market_panel

NOW = dt.datetime.now(dt.timezone.utc)
YESTERDAY = NOW - dt.timedelta(hours=26)


class PanelReads(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        with self.conn.cursor() as cur:
            cur.execute(db_schema.JOBS_FULL_SCHEMA_SQL)
            cur.execute("SELECT CURRENT_DATE")
            self.today = cur.fetchone()[0]
        self.conn.commit()
        self.wipe()
        self.n = 0

    def tearDown(self):
        self.conn.rollback()
        self.wipe()
        self.conn.close()

    def wipe(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE company LIKE 'Panelread%'")
            cur.execute("DELETE FROM company_daily WHERE company LIKE 'Panelread%'")
            cur.execute("DELETE FROM target_health WHERE target_id LIKE 'panelread%'")
        self.conn.commit()

    def board(self, tid, status, at=NOW):
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO target_health (target_id, name, scrape_method, last_run_at, status) VALUES (%s,%s,'x',%s,%s) "
                        "ON CONFLICT (target_id) DO UPDATE SET last_run_at = EXCLUDED.last_run_at, status = EXCLUDED.status",
                        ("panelread-" + tid, tid, at, status))

    def roles(self, co, tid, n, active=True, seen=NOW, closed=None, reason=None, title="Field Engineer"):
        with self.conn.cursor() as cur:
            for _ in range(n):
                self.n += 1
                cur.execute("INSERT INTO jobs (fingerprint, target_id, company, title, url, location, scraped_at, is_active, "
                            "last_seen_at, closed_at, closed_reason) VALUES (%s,%s,%s,%s,%s,'Pune',%s,%s,%s,%s,%s)",
                            (f"panelread-{self.n}", "panelread-" + tid, "Panelread " + co, title,
                             f"https://example.com/panelread/{self.n}", NOW - dt.timedelta(days=20), active, seen, closed, reason))

    def snap(self):
        self.conn.commit()
        market_panel.write_daily_snapshot(self.conn)
        with self.conn.cursor() as cur:
            cur.execute("SELECT company, open_roles, closed, observed, read_state FROM company_daily "
                        "WHERE snapshot_date = %s AND company LIKE 'Panelread%%'", (self.today,))
            return {r[0][10:]: r[1:] for r in cur.fetchall()}

    def test_how_a_board_ended_decides_the_read_state(self):
        for co, st in (("Err", "error"), ("Deg", "degraded"), ("Ok", "ok"), ("Old", "ok")):
            self.board(co, st, at=NOW - dt.timedelta(days=3) if co == "Old" else NOW)
            self.roles(co, co, 5, seen=YESTERDAY)
        self.board("Emp", "empty")
        self.roles("Emp", "Emp", 5, active=False, seen=YESTERDAY)
        got = self.snap()
        self.assertEqual({k: v[2:] for k, v in got.items()},
                         {"Err": (False, "failed"), "Deg": (False, "partial"), "Ok": (True, "complete"),
                          "Emp": (True, "complete"), "Old": (False, "not_read")})

    def test_an_empty_read_that_contradicts_open_roles_is_not_a_reading(self):
        self.board("Emp", "empty")
        self.roles("Emp", "Emp", 5, seen=YESTERDAY)
        self.assertEqual(self.snap()["Emp"][2:], (False, "partial"))

    def test_an_employer_is_complete_only_when_every_board_is(self):
        self.board("a", "ok"), self.board("b", "error"), self.board("c", "ok")
        self.roles("Two", "a", 5), self.roles("Two", "b", 5, seen=YESTERDAY)
        self.roles("Both", "a", 5), self.roles("Both", "c", 5)
        # A board left behind long ago does not hold the employer back.
        self.roles("Moved", "a", 5), self.roles("Moved", "b", 5, active=False, seen=NOW - dt.timedelta(days=90))
        got = self.snap()
        self.assertEqual(got["Two"][2:], (True, "partial"))
        self.assertEqual(got["Both"][2:], (True, "complete"))
        self.assertEqual(got["Moved"][2:], (True, "complete"))

    def test_a_role_seen_yesterday_and_closed_today_counts_once_today(self):
        self.board("a", "ok")
        self.roles("Real", "a", 60)
        self.roles("Real", "a", 30, active=False, seen=YESTERDAY, closed=NOW, reason="board_diff")
        self.roles("Real", "a", 10, active=False, seen=YESTERDAY, closed=NOW, reason="http_404_confirmed")
        self.roles("Real", "a", 7, active=False, seen=YESTERDAY, closed=YESTERDAY - dt.timedelta(days=1), reason="board_diff")
        self.assertEqual(self.snap()["Real"][:2], (60, 40))
        self.assertEqual(self.snap()["Real"][1], 40)

    def test_our_own_cleanups_are_not_closes(self):
        self.board("a", "ok")
        self.roles("Ours", "a", 60)
        for reason in ("cleanup:duplicate", "cleanup:junk", "unconfirmed_quiet", None):
            self.roles("Ours", "a", 10, active=False, closed=NOW, reason=reason)
        self.assertEqual(self.snap()["Ours"][:2], (60, 0))

    def test_the_cleanup_scripts_write_that_reason(self):
        self.board("a", "ok")
        self.roles("Script", "a", 3)
        self.roles("Script", "a", 1, title="Click here to apply")
        with self.conn.cursor() as cur:       # two rows for one posting
            cur.execute("UPDATE jobs SET url = 'https://example.com/panelread/same' WHERE company = 'Panelread Script' "
                        "AND id IN (SELECT id FROM jobs WHERE company = 'Panelread Script' ORDER BY id LIMIT 2)")
        self.conn.commit()
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name in ("dedupe_by_url.py", "purge_junk_listings.py"):
                # Run a copy: both scripts write their undo file beside themselves.
                code = (f"import sys, runpy, pathlib; sys.path.insert(0, {os.path.dirname(HERE)!r}); "
                        f"src = open({os.path.join(os.path.dirname(HERE), name)!r}).read(); "
                        f"p = pathlib.Path({d!r}) / {name!r}; p.write_text(src); "
                        f"sys.argv = [{name!r}, '--apply', '--dsn', {os.environ['DATABASE_URL']!r}]; runpy.run_path(str(p), run_name='__main__')")
                r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr[-1500:])
        with self.conn.cursor() as cur:
            cur.execute("SELECT closed_reason, COUNT(*), BOOL_AND(closed_at IS NOT NULL) FROM jobs "
                        "WHERE company = 'Panelread Script' AND NOT is_active GROUP BY 1 ORDER BY 1")
            self.assertEqual(cur.fetchall(), [("cleanup:duplicate", 1, True), ("cleanup:junk", 1, True)])
        self.assertEqual(self.snap()["Script"][1], 0)

    def test_a_later_failed_run_cannot_undo_a_complete_day(self):
        self.board("a", "ok")
        self.roles("Day", "a", 5)
        self.assertEqual(self.snap()["Day"][2:], (True, "complete"))
        self.board("a", "error")
        self.assertEqual(self.snap()["Day"][2:], (True, "complete"))

    def test_a_better_read_later_the_same_day_does_count(self):
        self.board("a", "error")
        self.roles("Day", "a", 5)
        self.assertEqual(self.snap()["Day"][2:], (False, "failed"))
        self.board("a", "ok")
        self.assertEqual(self.snap()["Day"][2:], (True, "complete"))
        self.assertEqual(market_panel.reads_recorded_since(self.conn), self.today)

    def test_a_week_of_failed_reads_is_not_a_freeze(self):
        """Twelve steady employers; one board errors for a week, then answers again."""
        names = [f"Panelread P{k}" for k in range(12)]
        with self.conn.cursor() as cur:
            for k, co in enumerate(names):
                for i in range(80):
                    day, failed = self.today - dt.timedelta(days=79 - i), k == 0 and 72 <= i < 79
                    cur.execute("INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed, observed, read_state) "
                                "VALUES (%s, %s, 200, %s, %s, %s, %s)",
                                (day, co, 0 if failed else 2 + i % 3, 0 if failed else 2 + i % 3, not failed, "failed" if failed else "complete"))
        self.conn.commit()
        ser = intel.series(self.conn, names[:1], 60)["series"]
        self.assertEqual(sum(1 for p in ser if p["level"] is None), 7)
        for back in range(8):
            last = self.today - dt.timedelta(days=back)
            panel = intel.load_panel(self.conn, names, 90, last)
            w = hiring_signals.weekly(panel, {c: [c] for c in names}, {}, last)
            self.assertEqual(w["events"][names[0]], [])
        while last.weekday() != hiring_signals.WEEKDAY:      # a control: the same week, read, with nothing opened
            last -= dt.timedelta(days=1)
        with self.conn.cursor() as cur:
            cur.execute("UPDATE company_daily SET opened = 0, observed = TRUE WHERE company = %s AND snapshot_date > %s",
                        (names[0], last - dt.timedelta(days=14)))
        self.conn.commit()
        w = hiring_signals.weekly(intel.load_panel(self.conn, names, 90, last), {c: [c] for c in names}, {}, last)
        self.assertEqual([e["type"] for e in w["events"][names[0]]], ["freeze"])


if __name__ == "__main__":
    unittest.main()
