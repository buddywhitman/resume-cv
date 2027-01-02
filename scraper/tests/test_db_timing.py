"""db_timing: the per-request query count behind the Server-Timing db entry, the statement
shape used to dedupe the CI query capture, and the cursor wrapping that has to cover every
cursor class a route asks for. No database needed: the cursor is exercised through a
subclass whose execute() is stubbed."""
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import psycopg2.extensions  # noqa: E402
import psycopg2.extras  # noqa: E402

import db_timing  # noqa: E402


class _StubBase:
    query = None

    def execute(self, query, vars=None):
        self.query = query
        return None

    def executemany(self, query, vars_list):
        return None


class _Stub(db_timing._TimedMixin, _StubBase):
    pass


class DbTiming(unittest.TestCase):
    def setUp(self):
        db_timing.begin("/api/x?y=1")

    def tearDown(self):
        db_timing.end()

    def test_shape_replaces_literals_and_whitespace(self):
        a = db_timing.shape("SELECT * FROM jobs  WHERE id = 5 AND company = 'Acme'")
        b = db_timing.shape("SELECT * FROM jobs WHERE id = 912 AND company = 'O''Brien'")
        self.assertEqual(a, b)
        self.assertEqual(a, "SELECT * FROM jobs WHERE id = ? AND company = ?")

    def test_counts_statements_for_this_request_only(self):
        c = _Stub()
        c.execute("SELECT 1")
        c.execute("SELECT 2")
        n, ms = db_timing.stats()
        self.assertEqual(n, 2)
        self.assertGreaterEqual(ms, 0)
        self.assertRegex(db_timing.server_timing(), r'^db;dur=[\d.]+;desc="2 queries"$')
        seen = []
        t = threading.Thread(target=lambda: seen.append(db_timing.stats()))
        t.start()
        t.join()
        self.assertEqual(seen[0][0], 0, "another thread's request must not see this one's count")

    def test_no_queries_no_header_entry(self):
        self.assertEqual(db_timing.server_timing(), "")

    def test_singular_wording(self):
        _Stub().execute("SELECT 1")
        self.assertIn('desc="1 query"', db_timing.server_timing())

    def test_every_cursor_class_is_wrapped_once(self):
        for cls in (psycopg2.extensions.cursor, psycopg2.extras.RealDictCursor, psycopg2.extras.DictCursor):
            sub = db_timing._timed(cls)
            self.assertTrue(issubclass(sub, cls))
            self.assertTrue(issubclass(sub, db_timing._TimedMixin))
            self.assertIs(db_timing._timed(cls), sub)
            self.assertIs(db_timing._timed(sub), sub)

    def test_capture_writes_each_shape_once_with_its_route(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "q.jsonl")
            with mock.patch.object(db_timing, "CAPTURE_PATH", path), mock.patch.object(db_timing, "_captured", set()):
                c = _Stub()
                c.execute("SELECT * FROM jobs WHERE id = 1")
                c.execute("SELECT * FROM jobs WHERE id = 2")
                c.execute("SELECT * FROM users WHERE id = 1")
            rows = [json.loads(line) for line in open(path)]
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["route"] for r in rows}, {"/api/x"})

    def test_many_statements_in_one_request_are_recorded(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "q.jsonl")
            with mock.patch.object(db_timing, "CAPTURE_PATH", path), mock.patch.object(db_timing, "MANY", 3), \
                    mock.patch.object(db_timing, "_captured", set()):
                c = _Stub()
                for i in range(5):
                    c.execute("SELECT 1")
                db_timing.server_timing()
            rows = [json.loads(line) for line in open(path)]
        self.assertTrue(any(r.get("queries") == 5 and r["route"] == "/api/x" for r in rows))

    def test_slow_statement_is_logged_without_its_literals(self):
        with mock.patch.object(db_timing, "SLOW_MS", -1.0), self.assertLogs("job_scraper.db", "WARNING") as logs:
            _Stub().execute("SELECT * FROM users WHERE email = 'someone@example.com'")
        self.assertIn("/api/x", logs.output[0])
        self.assertNotIn("someone@example.com", logs.output[0])


class RequestEvent(unittest.TestCase):
    def test_it_says_where_the_time_went(self):
        import time
        from email.message import Message
        from unittest import mock
        import axiom_sink
        import dashboard
        h = object.__new__(dashboard.DashboardHandler)
        h.path, h.command, h.headers, h.client_address = "/api/jobs?x=1", "GET", Message(), ("127.0.0.1", 0)
        h._req_start_time, h._req_cpu = time.perf_counter(), time.thread_time()
        db_timing.begin(h.path)
        db_timing._record(None, "SELECT 1", 12.5)
        with mock.patch.object(axiom_sink, "send_event") as sent:
            h.log_message('"%s" %s %s', "GET /api/jobs HTTP/1.1", "200", "-")
        event = sent.call_args[0][1]
        self.assertEqual((event["db_ms"], event["db_queries"], event["route"]), (12.5, 1, "/api/jobs"))
        self.assertGreaterEqual(event["cpu_ms"], 0)


if __name__ == "__main__":
    unittest.main()
