"""The Data tab's DuckDB and pandas quick starts, run as printed against a small dataset tree."""
import contextlib
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import datasets as D  # noqa: E402

NEWEST = dt.date(2026, 12, 20)


def snippet(lang: str) -> str:
    src = (HERE.parent / "src" / "app.js").read_text(encoding="utf-8")
    return json.loads(re.search(rf'(?m)^    {lang}: (".*"),?$', src).group(1))


def put(root: Path, name: str, day: dt.date, cols: list, rows: list, built=None):
    built = built or dt.datetime.combine(day + dt.timedelta(days=1), dt.time(7), dt.timezone.utc)
    D._atomic_write(D._dated(D._table(cols, rows), built, True), D.file_for(name, day, root))


class TestQuickStarts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        self.root = Path(tmp.name) / "employed"

    def test_duckdb_compares_the_same_employers(self):
        import duckdb
        cols = ["company", "sector", "open_roles", "observed", "coverage_step", "first_seen"]
        put(self.root, "company_daily", NEWEST - dt.timedelta(days=28), cols,
            [("A", "Energy", 100, True, False, False), ("B", "Energy", 50, True, False, False)])
        put(self.root, "company_daily", NEWEST - dt.timedelta(days=5), cols,
            [("B", "Energy", 500, True, True, False)])                    # our reading of B changed
        put(self.root, "company_daily", NEWEST, cols,
            [("A", "Energy", 110, True, False, False), ("B", "Energy", 500, True, False, False),
             ("NEW", "Energy", 900, True, False, False)])                 # a board we added
        self.assertEqual(duckdb.sql(snippet("duckdb")).fetchall(), [("Energy", 100, 110, 10.0)])

    def test_pandas_shows_only_what_was_known(self):
        cols = ["symbol", "open_roles", "chg_7d_pct", "below_floor"]
        put(self.root, "ticker_features", dt.date(2026, 12, 1), cols, [("MSFT", 4100, None, None)])
        put(self.root, "ticker_features", dt.date(2026, 12, 18), cols, [("MSFT", 7777, 1.5, None)])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(snippet("pandas"), {})
        self.assertIn("4100", out.getvalue())
        self.assertNotIn("7777", out.getvalue())


if __name__ == "__main__":
    unittest.main()
