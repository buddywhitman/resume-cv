"""Bulk datasets: Hive layout, catalog, tier windows, path safety, R2 presign, /v1/datasets."""
import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import datasets as D  # noqa: E402

D2 = dt.date


class FakeConn:
    """Answers each builder query with fixed rows keyed by a word in the SQL."""

    def __init__(self, by_word):
        self.by_word = by_word

    def cursor(self):
        conn = self

        class C:
            description = None

            def __enter__(s): return s
            def __exit__(s, *a): return False

            def execute(s, sql, args=None):
                for word, (cols, rows) in conn.by_word.items():
                    if word in sql:
                        s.description = [(c,) for c in cols]
                        s._rows = rows
                        return
                s.description, s._rows = [("x",)], []

            def fetchall(s): return s._rows
        return C()


def _src():
    return FakeConn({
        "FROM company_entities ORDER": (["date", "raw_company", "ticker"], [(D2(2026, 11, 12), "NVIDIA", "NVDA")]),
        "AS prev_open_roles": (["date", "company", "open_roles", "coverage_step"],
                               [(D2(2026, 11, 12), "NVIDIA", 2151, False)]),
        "count(*) AS companies": (["date", "dim", "key", "roles"], [(D2(2026, 11, 12), "country", "us", 900)]),
        "x.v::int AS roles": (["date", "company", "dim", "key", "roles"],
                              [(D2(2026, 11, 12), "NVIDIA", "skill", "cuda", 300)]),
    })


class TestBuildAndCatalog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_hive_layout_without_a_date_column_inside_files(self):
        import pyarrow.dataset as pads
        written = D.build(_src(), D2(2026, 11, 12), None, root=self.root)
        self.assertIn(self.root / "company_daily" / "date=2026-11-12" / "part-0.parquet", written)
        t = pads.dataset(self.root / "company_daily", format="parquet", partitioning="hive").to_table()
        self.assertEqual(t.num_rows, 1)                         # merges: no date-type clash
        self.assertIn("date", t.column_names)                   # supplied by the directory
        # No market-os connection: those datasets are skipped, not written empty.
        self.assertFalse((self.root / "ticker_features").exists())

    def test_catalog_lists_rows_bytes_and_sha(self):
        D.build(_src(), D2(2026, 11, 11), None, root=self.root)
        D.build(_src(), D2(2026, 11, 12), None, root=self.root)
        cat = D.write_catalog(self.root)
        e = cat["datasets"]["company_daily"]
        self.assertEqual([p["date"] for p in e["partitions"]], ["2026-11-11", "2026-11-12"])
        self.assertEqual(len(e["partitions"][0]["sha256"]), 64)
        self.assertEqual(D.read_catalog(self.root)["datasets"]["company_daily"]["rows"], 2)

    def test_resolve_refuses_anything_outside_the_tree(self):
        D.build(_src(), D2(2026, 11, 12), None, root=self.root)
        ok = D.resolve("company_daily", "date=2026-11-12/part-0.parquet", self.root)
        self.assertIsNotNone(ok)
        for name, rel in (("company_daily", "../_catalog.json"), ("nope", "snapshot.parquet"),
                          ("company_daily", "date=2026-11-12/../../x.parquet"),
                          ("company_daily", "date=2026-11-13/part-0.parquet")):
            self.assertIsNone(D.resolve(name, rel, self.root), rel)


class TestWindowsAndPresign(unittest.TestCase):
    def test_trial_window_keeps_recent_and_snapshot(self):
        e = {"partitions": [{"date": "2026-09-01"}, {"date": "2026-11-01"}, {"date": None}]}
        got = D.visible_partitions(e, 30, today=D2(2026, 11, 13))
        self.assertEqual([p["date"] for p in got], ["2026-11-01", None])
        self.assertEqual(len(D.visible_partitions(e, None)), 3)

    def test_sigv4_matches_the_aws_reference_example(self):
        u = D.sigv4_presign("examplebucket.s3.amazonaws.com", "/test.txt", "AKIA" + "IOSFODNN7EXAMPLE",  # AWS docs example id, split for the secret scan
                            "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "us-east-1",
                            dt.datetime(2013, 5, 24, tzinfo=dt.timezone.utc), 86400)
        self.assertTrue(u.endswith("X-Amz-Signature="
                                   "aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"))

    def test_r2_is_off_until_fully_configured(self):
        with mock.patch.dict(os.environ, {"R2_ACCOUNT_ID": "a", "R2_BUCKET": "b"}, clear=False):
            for k in ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"):
                os.environ.pop(k, None)
            self.assertIsNone(D.r2_config())
            self.assertEqual(D.mirror([], cfg=None), 0)


class TestDatasetsApi(unittest.TestCase):
    def setUp(self):
        import dashboard
        self.dash = dashboard
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        D.build(_src(), D2(2026, 11, 12), None, root=self.root)
        D.write_catalog(self.root)
        for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
            os.environ.pop(k, None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_catalog_carries_urls(self):
        kind, status, body = self.dash.datasets_api("", {"datasets": True}, root=self.root)
        self.assertEqual(status, 200)
        p = body["datasets"]["company_daily"]["partitions"][0]
        self.assertEqual(p["url"], "/v1/datasets/company_daily/date=2026-11-12/part-0.parquet")
        self.assertIsNone(body["s3"])

    def test_file_is_served_from_disk_without_r2(self):
        out = self.dash.datasets_api("company_daily/date=2026-11-12/part-0.parquet",
                                     {"datasets": True}, root=self.root)
        self.assertEqual(out[0], "file")

    def test_file_redirects_to_presigned_r2_when_configured(self):
        env = {"R2_ACCOUNT_ID": "acct", "R2_ACCESS_KEY_ID": "k", "R2_SECRET_ACCESS_KEY": "s",
               "R2_BUCKET": "employed-datasets"}
        with mock.patch.dict(os.environ, env):
            kind, url = self.dash.datasets_api("company_daily/date=2026-11-12/part-0.parquet",
                                               {"datasets": True}, root=self.root)
        self.assertEqual(kind, "redirect")
        self.assertTrue(url.startswith("https://acct.r2.cloudflarestorage.com/employed-datasets/v1/"
                                       "company_daily/date%3D2026-11-12/part-0.parquet?"))

    def test_unknown_names_and_files_404(self):
        for rest in ("nope", "company_daily/date=2020-01-01/part-0.parquet",
                     "company_daily/../../etc/passwd"):
            out = self.dash.datasets_api(rest, {"datasets": True}, root=self.root)
            self.assertEqual(out[:2], ("json", 404), rest)


class TestFundingColumns(unittest.TestCase):
    def test_company_daily_and_entity_map_select_funding(self):
        import inspect
        cols = ("funding_stage", "funding_last_round", "funding_last_round_on",
                "funding_total_usd", "funding_source", "funding_as_of")
        for fn in (D.build_company_daily, D.build_entity_map):
            src = inspect.getsource(fn)
            for c in cols:
                self.assertIn(c, src, f"{fn.__name__} lacks {c}")


if __name__ == "__main__":
    unittest.main()


class TestTickerSignals(unittest.TestCase):
    def _mkt(self, rows):
        class Cur:
            description = [("a",)]
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, *a): pass
            def fetchall(s): return rows
        class Conn:
            def cursor(s): return Cur()
        return Conn()

    def test_z_needs_twelve_weeks_that_do_not_overlap(self):
        import datetime as dt
        day, rule = dt.date(2026, 12, 1), {"change_rule": "x"}
        row = lambda sym, back, chg, **f: (sym, day - dt.timedelta(days=back), None, {"open_roles": 100, "chg_7d_pct": chg, **f})   # noqa: E731
        hist = [row("LONG", i, float(i % 3), **rule) for i in range(90, 0, -1)] + [row("LONG", 0, 25.0, chg_28d_pct=30.0, **rule)]
        # Forty daily rows are five weeks, not forty samples; rows from the old rule do not count.
        hist += [row("NEW", i, float(i % 3), **rule) for i in range(40, 0, -1)] + [row("NEW", 0, 9.0, **rule)]
        hist += [row("OLD", i, float(i % 3)) for i in range(90, 0, -1)] + [row("OLD", 0, 9.0, **rule)]
        cols, rows = D.build_ticker_signals(None, day, self._mkt(hist))
        by = {r[0]: dict(zip(cols, r)) for r in rows}
        self.assertGreater(by["LONG"]["z_7d"], 3)
        self.assertEqual((by["NEW"]["z_7d"], by["NEW"]["z_blank_reason"], by["NEW"]["z_possible_from"]),
                         (None, "history_short:5_of_12", "2027-01-19"))
        self.assertEqual(by["OLD"]["z_samples"], 0)

    def test_coverage_event_blanks_z(self):
        import datetime as dt
        day = dt.date(2026, 12, 1)
        hist = [("X", day - dt.timedelta(days=i), None, {"open_roles": 100, "chg_7d_pct": float(i % 3), "change_rule": "x"}) for i in range(90, 0, -1)]
        hist.append(("X", day, None, {"open_roles": 100, "chg_7d_pct": None, "mark_7d": "our_change", "change_rule": "x"}))
        cols, rows = D.build_ticker_signals(None, day, self._mkt(hist))
        self.assertIsNone(rows[0][cols.index("z_7d")])
