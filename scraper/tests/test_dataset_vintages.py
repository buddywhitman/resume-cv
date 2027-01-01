"""#869: a finished dataset day never changes, and says what we believed that day. Real SQL, in a
schema of its own."""
import datetime as dt
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2
import pyarrow.compute as pc
import pyarrow.dataset as pads
import pyarrow.parquet as pq

import datasets as D
import entities
import market_export
from panel_fixture import Market

PANEL = {"company_daily", "company_breakdown", "market_breakdown", "entity_map"}
CO = "Demo 01 Holdings"                       # DEMO01's only employer


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        self.addCleanup(self.conn.close)
        self.m = Market(self.conn, names=6, days=70)
        self.addCleanup(self.m.drop)
        self.m.run("DROP SCHEMA IF EXISTS marketos CASCADE")
        self.m.run("CREATE SCHEMA marketos")
        self.addCleanup(self.m.run, "DROP SCHEMA IF EXISTS marketos CASCADE")
        self.m.run("CREATE TABLE marketos.features (symbol TEXT, asof_ts TIMESTAMPTZ, knowledge_ts TIMESTAMPTZ, "
                   "family TEXT, features JSONB, PRIMARY KEY (symbol, asof_ts, family))")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def day(self, back):
        return self.m.today - dt.timedelta(days=back)

    def row(self, path, co=CO, col="company"):
        return next(r for r in pq.ParquetFile(path).read().to_pylist() if r[col] == co)


class TestMappingAndFiles(Base):
    def setUp(self):
        super().setUp()
        entities.record_versions(self.conn)
        self.m.run("UPDATE company_entity_versions SET knowledge_ts = NOW() - INTERVAL '40 days'")
        self.build = lambda back, **k: D.build(self.conn, self.day(back), None, k.pop("names", PANEL), self.root, **k)

    def rename(self):
        self.m.run("UPDATE company_entities SET ticker = 'RENAMED' WHERE raw_company = %s", CO)
        self.assertEqual(entities.record_versions(self.conn), 1)
        self.assertEqual(entities.record_versions(self.conn), 0)      # nothing new, nothing stored

    def test_a_backfill_changes_no_finished_file(self):
        self.build(20)
        files = {p: sha(p) for p in self.root.rglob("*.parquet")}
        self.assertEqual(len(files), 4)
        self.rename()
        for back in (60, 20):
            self.build(back)
        self.assertEqual({p: sha(p) for p in files}, files)
        for back, late in ((60, True), (20, False)):                  # no mapping was stored 60 days ago
            for name, col in (("company_daily", "company"), ("entity_map", "raw_company")):
                r = self.row(D.file_for(name, self.day(back), self.root), col=col)
                self.assertEqual((r["ticker"], r["reconstructed"]), ("DEMO01", late), (name, back))
        history = self.m.run("SELECT ticker, valid_to IS NULL FROM company_entity_history WHERE raw_company = %s ORDER BY 1", CO)
        self.assertEqual(history, [("DEMO01", False), ("RENAMED", True)])

    def test_a_day_built_late_uses_the_mapping_of_that_day(self):
        self.rename()
        self.build(20)
        self.assertEqual(self.row(D.file_for("company_daily", self.day(20), self.root))["ticker"], "DEMO01")
        self.build(0)
        self.assertEqual(self.row(D.file_for("company_daily", self.day(0), self.root))["ticker"], "RENAMED")

    def test_an_employer_we_had_not_met_is_not_in_a_past_map(self):
        self.m.run("INSERT INTO company_entities (raw_company, canonical, method) VALUES ('Later Ltd', 'Later', 'test')")
        entities.record_versions(self.conn)
        self.build(20, names={"entity_map"})
        names = pq.ParquetFile(D.file_for("entity_map", self.day(20), self.root)).read()["raw_company"].to_pylist()
        self.assertIn(CO, names)
        self.assertNotIn("Later Ltd", names)

    def test_today_may_still_change_and_yesterday_may_not(self):
        self.build(0), self.build(1)
        self.assertFalse(D.is_final("company_daily", self.day(0), self.root))
        self.assertTrue(D.is_final("company_daily", self.day(1), self.root))
        self.m.run("UPDATE company_daily SET open_roles = 1 WHERE company = %s", CO)
        self.build(0), self.build(1)
        self.assertEqual(self.row(D.file_for("company_daily", self.day(0), self.root))["open_roles"], 1)
        self.assertNotEqual(self.row(D.file_for("company_daily", self.day(1), self.root))["open_roles"], 1)

    def test_a_correction_is_a_second_file(self):
        first = self.build(20, names={"company_daily"})[0]
        before = sha(first)
        self.m.run("UPDATE company_daily SET open_roles = 7 WHERE company = %s", CO)
        self.build(20, names={"company_daily"}, revise="the board was read twice")
        self.assertEqual(sha(first), before)
        e = D.write_catalog(self.root)["datasets"]["company_daily"]
        self.assertEqual((len(e["partitions"]), len(e["revisions"])), (1, 1))
        rev = e["revisions"][0]
        self.assertEqual((rev["revision"], rev["reason"]), (1, "the board was read twice"))
        self.assertNotEqual(rev["sha256"], before)
        self.assertEqual(self.row(D.resolve("company_daily", rev["path"], self.root))["open_roles"], 7)
        whole = pads.dataset(self.root / "company_daily", format="parquet", partitioning="hive").to_table()
        self.assertEqual(whole.num_rows, pq.read_metadata(first).num_rows)      # a glob never reads a day twice

    def test_reading_as_of_a_past_moment(self):
        for back in (20, 10):
            at = dt.datetime.combine(self.day(back - 1), dt.time(7), dt.timezone.utc)
            self.build(back, names={"company_daily"}, now=at)
        t = pads.dataset(self.root / "company_daily", format="parquet", partitioning="hive")
        cut = dt.datetime.combine(self.day(12), dt.time(0), dt.timezone.utc)
        got = t.to_table(filter=pc.field("knowledge_ts") <= cut)
        self.assertEqual(set(got["date"].to_pylist()), {self.day(20).isoformat()})
        e = D.write_catalog(self.root)["datasets"]["company_daily"]
        self.assertEqual(e["first_knowledge_date"], self.day(19).isoformat())

    def test_files_from_before_get_their_dates_once(self):
        self.build(20, names={"company_daily"}), self.build(1, names={"company_daily"})
        new, old = (D.file_for("company_daily", self.day(b), self.root) for b in (1, 20))
        bare = pq.ParquetFile(old).read().drop(["knowledge_ts", "reconstructed", "read_state"]).replace_schema_metadata(None)
        pq.write_table(bare, old)
        os.utime(old, (self.m.at(3).timestamp(),) * 2)
        done = D.date_old_files(self.root)
        self.assertEqual(done, [old])
        D.match_columns(done, self.root)
        self.assertEqual(pq.read_schema(old).names, pq.read_schema(new).names)
        r = self.row(old)
        self.assertEqual((r["knowledge_ts"], r["reconstructed"]), (self.m.at(3), True))
        self.assertEqual(r["open_roles"], next(x for x in bare.to_pylist() if x["company"] == CO)["open_roles"])
        self.assertEqual(D.date_old_files(self.root), [])
        self.assertTrue(D.is_final("company_daily", self.day(20), self.root))


class TestTickerRows(Base):
    def shrink(self):
        """DEMO01 reads 40, 12, 6, 0 over the last four days."""
        for back, n in zip((3, 2, 1, 0), (40, 12, 6, 0)):
            self.m.run("UPDATE company_daily SET open_roles = %s, observed = TRUE WHERE company = %s AND snapshot_date = %s",
                       n, CO, self.day(back))

    def rows(self):
        got = self.m.run("SELECT (asof_ts AT TIME ZONE 'UTC')::date, features FROM marketos.features "
                         "WHERE symbol = 'DEMO01' ORDER BY 1")
        return {(self.m.today - d).days: f for d, f in got}

    def test_a_shrinking_ticker_keeps_its_rows(self):
        self.shrink()
        market_export.export_all(self.conn, self.conn, dry_run=False, history=True)
        self.conn.commit()
        rows = self.rows()
        self.assertEqual([rows[b]["open_roles"] for b in (3, 2, 1, 0)], [40, 12, 6, 0])
        self.assertEqual([rows[b].get("below_floor") for b in (3, 2, 1, 0)], [None, None, True, True])
        self.assertIsNone(rows[1]["chg_7d_pct"])
        seen = self.m.run("SELECT COUNT(*) FROM company_daily WHERE company = %s AND observed", CO)[0][0]
        self.assertEqual(len(rows), seen)
        # The daily run keeps it going, and never starts a row for a name that was always small.
        self.m.run("DELETE FROM marketos.features WHERE asof_ts::date >= CURRENT_DATE - 1")
        self.m.run("UPDATE company_daily SET open_roles = 3 WHERE company = 'Demo 02 Holdings'")
        self.m.run("DELETE FROM marketos.features WHERE symbol = 'DEMO02'")
        market_export.export_all(self.conn, self.conn, dry_run=False)
        self.conn.commit()
        self.assertTrue(self.rows()[0]["below_floor"])
        cols, uni = D.build_universe(self.conn, self.m.today, self.conn)
        by = {r[0]: dict(zip(cols, r)) for r in uni}
        self.assertEqual((by["DEMO01"]["status"], by["DEMO01"]["last_open_roles"]), ("below_floor", 0))
        self.assertEqual(by["DEMO04"]["status"], "active")
        self.assertNotIn("DEMO02", by)

    def test_a_ticker_that_stopped_is_still_listed(self):
        market_export.export_all(self.conn, self.conn, dry_run=False)
        self.conn.commit()
        self.m.run("UPDATE marketos.features SET asof_ts = asof_ts - INTERVAL '9 days' WHERE symbol = 'DEMO04'")
        cols, uni = D.build_universe(self.conn, self.m.today, self.conn)
        by = {r[0]: r[1] for r in uni}
        self.assertEqual((by["DEMO04"], by["DEMO05"]), ("ended", "active"))

    def test_a_settled_row_changes_only_on_purpose(self):
        write = lambda n, back_now, **k: market_export.write_features(self.conn, [market_export.to_rows(   # noqa: E731
            "X", self.day(5), {"open_roles": n}, self.m.at(back_now))], **k)
        read = lambda: self.m.run("SELECT features, knowledge_ts FROM marketos.features WHERE symbol = 'X'")[0]   # noqa: E731
        self.assertEqual([write(1, 5), write(2, 4)], [1, 1])          # its own day, and the morning after
        self.assertEqual(write(3, 3), 0)
        self.conn.commit()
        self.assertEqual((read()[0]["open_roles"], read()[1]), (2, self.m.at(4)))
        self.assertEqual(write(4, 2, revise=True), 1)
        self.conn.commit()
        f, known = read()
        self.assertEqual((f["open_roles"], f["revision"], known), (4, 2, self.m.at(2)))
        self.assertEqual(dt.datetime.fromisoformat(f["first_knowledge_ts"]), self.m.at(4))

    def test_method_changes_are_dated(self):
        import intel
        entities.record_versions(self.conn)
        cols, rows = D.build_method_changes(self.conn, self.m.today, self.conn)
        days = {(r[0].isoformat(), r[1]) for r in rows}
        for d in intel.RETAG_DAYS:
            self.assertIn((d, "retag"), days)
        self.assertIn((self.m.today.isoformat(), "mapping_history"), days)


if __name__ == "__main__":
    unittest.main()
